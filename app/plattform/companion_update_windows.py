"""Install authenticated Runbook upgrades from a separate Windows process."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import mkdtemp
from threading import Lock
from time import monotonic, sleep

from plattform import windows_profile_dir
from poe2_overlay_version import APP_NAME


APP_EXE = "PoE2-Companion.exe"
UPDATER_EXE = "PoE2-Companion-Updater.exe"
TRUST_FILE = "companion-update-trust.json"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{28A332EB-B392-4BB5-A80E-B7F89784A463}_is1"
UPDATE_MUTEX = r"Local\Buildschmiede.PoE2-Companion.Update"
SHA256 = re.compile(r"[0-9a-f]{64}")
JOB_NAME = re.compile(r"apply-[a-z0-9_]{8}")
MAX_METADATA_BYTES = 512 * 1024
SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
ALREADY_EXISTS = 183
SETUP_RESTART_REQUIRED = 3010
DLL_PATH_LOCK = Lock()


@dataclass(frozen=True)
class PendingInstall:
    process: subprocess.Popen
    job: Path


def _windows_function(name, result, *args):
    function = getattr(ctypes.WinDLL("kernel32", use_last_error=True), name)
    function.restype = result
    function.argtypes = args
    return function


def _close_handle(handle):
    _windows_function("CloseHandle", wintypes.BOOL, wintypes.HANDLE)(handle)


def _open_process(pid):
    handle = _windows_function("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
                               wintypes.DWORD)(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _process_creation_time(handle):
    creation, exit_time, kernel, user = (wintypes.FILETIME() for _ in range(4))
    filetime = ctypes.POINTER(wintypes.FILETIME)
    get = _windows_function("GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, filetime, filetime, filetime, filetime)
    if not get(handle, ctypes.byref(creation), ctypes.byref(exit_time), ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    return (creation.dwHighDateTime << 32) | creation.dwLowDateTime


def _frozen_windows():
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def get_update_signer():
    """Return the certificate pin bundled by the signed setup build."""
    if not _frozen_windows():
        return None
    try:
        path = Path(sys._MEIPASS) / TRUST_FILE
        with path.open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            return None
        value = json.loads(raw).get("authenticode_sha256")
    except (AttributeError, OSError, ValueError):
        return None
    return value if isinstance(value, str) and SHA256.fullmatch(value) else None


def _registered_installation(directory):
    import winreg

    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_READ | view) as key:
                location, kind = winreg.QueryValueEx(key, "InstallLocation")
            if kind != winreg.REG_SZ or not isinstance(location, str) or not Path(location).is_absolute():
                continue
            if Path(location).resolve(strict=True) == directory:
                return True
        except (OSError, RuntimeError, ValueError):
            continue
    return False


def _managed_installation():
    if not _frozen_windows():
        return None
    try:
        executable = Path(sys.executable).resolve(strict=True)
        if executable.name.casefold() == APP_EXE.casefold() and _registered_installation(executable.parent):
            return executable.parent
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def can_install_update():
    if not get_update_signer() or not (directory := _managed_installation()):
        return False
    helper = directory / UPDATER_EXE
    return helper.is_file() and not helper.is_symlink()


def update_in_progress():
    if not _frozen_windows():
        return False
    handle = _windows_function("OpenMutexW", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL,
                               wintypes.LPCWSTR)(SYNCHRONIZE, False, UPDATE_MUTEX)
    if not handle:
        return False
    _close_handle(handle)
    return True


@contextmanager
def _external_dll_search():
    if not _frozen_windows():
        yield
        return
    with DLL_PATH_LOCK:
        previous = ctypes.create_unicode_buffer(32768)
        get = _windows_function("GetDllDirectoryW", wintypes.DWORD, wintypes.DWORD, wintypes.LPWSTR)
        set_directory = _windows_function("SetDllDirectoryW", wintypes.BOOL, wintypes.LPCWSTR)
        if get(len(previous), previous) >= len(previous) or not set_directory(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            set_directory(previous.value or None)


def _spawn_external(command, **kwargs):
    with _external_dll_search():
        return subprocess.Popen(command, **kwargs)


def _independent_environment():
    return {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def authenticode_signer_sha256(path):
    """Get the SHA-256 digest of the Windows-validated signer certificate."""
    if sys.platform != "win32":
        return None
    system = ctypes.create_unicode_buffer(32768)
    get = _windows_function("GetSystemDirectoryW", wintypes.UINT, wintypes.LPWSTR, wintypes.UINT)
    length = get(system, len(system))
    if not 0 < length < len(system):
        return None
    powershell = Path(system.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "Import-Module (Join-Path $PSHOME 'Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1'); "
        "$signature = Get-AuthenticodeSignature -LiteralPath $env:POE2_AUTHENTICODE_FILE; "
        "if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate) { exit 1 }; "
        "$digest = [Security.Cryptography.SHA256]::Create(); "
        "[BitConverter]::ToString($digest.ComputeHash($signature.SignerCertificate.RawData))"
        ".Replace('-', '').ToLowerInvariant()"
    )
    try:
        environment = {**os.environ, "POE2_AUTHENTICODE_FILE": str(Path(path).resolve(strict=True))}
        environment.pop("PSModulePath", None)  # Do not inherit PowerShell 7's module directories.
        with _spawn_external(
            [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as process:
            try:
                output, _ = process.communicate(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                return None
        value = output.decode("ascii").strip()
        return value if process.returncode == 0 and SHA256.fullmatch(value) else None
    except (OSError, RuntimeError, ValueError):
        return None


def _verified_package(package, expected_bytes, expected_sha256, signer):
    if (type(expected_bytes) is not int or expected_bytes <= 0 or
            not isinstance(expected_sha256, str) or not SHA256.fullmatch(expected_sha256) or
            not isinstance(signer, str) or not SHA256.fullmatch(signer)):
        return False
    try:
        if not package.is_file() or package.is_symlink() or package.stat().st_size != expected_bytes:
            return False
        digest = hashlib.sha256()
        with package.open("rb") as stream:
            remaining = expected_bytes
            while data := stream.read(min(1024 * 1024, remaining + 1)):
                remaining -= len(data)
                if remaining < 0:
                    return False
                digest.update(data)
        return (remaining == 0 and hmac.compare_digest(digest.hexdigest(), expected_sha256)
                and authenticode_signer_sha256(package) == signer)
    except (OSError, RuntimeError, ValueError):
        return False


def prepare_update_installer(package, expected_bytes, expected_sha256):
    signer = get_update_signer()
    return bool(signer and can_install_update()
                and _verified_package(Path(package), expected_bytes, expected_sha256, signer))


def _write_request_file(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def _download_directory():
    return windows_profile_dir() / "update-downloads"


def _staged_package(package, *, require_file=True):
    path = Path(package)
    if path.is_symlink():
        raise OSError("Update package is not a regular staged file")
    path = path.resolve(strict=require_file)
    if (path.parent != _download_directory().resolve(strict=True)
            or (require_file and not path.is_file())
            or not path.name.startswith("setup-") or path.suffix != ".exe"):
        raise OSError("Update package is outside the download directory")
    return path


def _discard(*paths):
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _wait_for_ready(pending):
    deadline = monotonic() + 20
    while monotonic() < deadline:
        if pending.process.poll() is not None:
            break
        if (pending.job / "ready").is_file():
            return
        sleep(.05)
    raise OSError("The Runbook updater did not become ready")


def cleanup_finished_updaters():
    """Remove completed bridge copies once their processes have released them."""
    if not _frozen_windows():
        return
    try:
        directory = _download_directory().resolve(strict=True)
        for job in directory.iterdir():
            if not JOB_NAME.fullmatch(job.name) or job.is_symlink() or not job.is_dir():
                continue
            if job.resolve(strict=True).parent != directory:
                continue
            finished = job / "finished"
            if not finished.is_file() or finished.is_symlink():
                continue
            try:
                (job / UPDATER_EXE).unlink(missing_ok=True)
                finished.unlink(missing_ok=True)
                job.rmdir()
            except OSError:
                continue  # A bridge can still be exiting. Keep failed setup logs.
    except (KeyError, OSError, RuntimeError, ValueError):
        pass


def start_update_installer(package, expected_bytes, expected_sha256, *, payload, signature, language="de"):
    """Start the verified bridge and leave it waiting for an explicit commit."""
    from poe2_companion_update import authorize_setup
    from poe2_overlay_version import BUILD

    signer = get_update_signer()
    directory = _managed_installation()
    if not signer or not directory:
        raise OSError("No registered Windows setup installation")
    if (not isinstance(payload, bytes) or not isinstance(signature, bytes) or
            not 0 < len(payload) <= MAX_METADATA_BYTES or not 0 < len(signature) <= MAX_METADATA_BYTES):
        raise OSError("Invalid update authorization")
    authorized = authorize_setup(payload, signature, signer, BUILD)
    if not authorized or authorized["bytes"] != expected_bytes or authorized["sha256"] != expected_sha256:
        raise OSError("Invalid update authorization")
    package = _staged_package(package)
    if package.is_relative_to(directory):
        raise OSError("Update files must be staged outside the installation")
    job = Path(mkdtemp(prefix="apply-", dir=package.parent))
    helper = job / UPDATER_EXE
    payload_file = job / "release.json"
    signature_file = job / "release.p7s"
    pending = None
    try:
        for path, data in ((payload_file, payload), (signature_file, signature)):
            _write_request_file(path, data)
        with (directory / UPDATER_EXE).open("rb") as source, helper.open("xb") as target:
            shutil.copyfileobj(source, target)
        if authenticode_signer_sha256(helper) != signer:
            raise OSError("Invalid updater signature")
        pid = os.getpid()
        parent = _open_process(pid)
        try:
            creation = _process_creation_time(parent)
        finally:
            _close_handle(parent)
        process = _spawn_external(
            [str(helper), "--install", str(pid), str(creation), str(directory), str(package), language],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW, env=_independent_environment(),
        )
        pending = PendingInstall(process, job)
        _wait_for_ready(pending)
        return pending
    except BaseException:
        if pending is not None and pending.process.poll() is None:
            cancel_update_install(pending)
            raise
        _discard(helper, payload_file, signature_file, job / "finished")
        try:
            job.rmdir()
        except OSError:
            pass
        raise


def approve_update_install(pending):
    if pending.process.poll() is not None:
        raise OSError("The Runbook updater exited before installation")
    _write_request_file(pending.job / "commit", b"")


def cancel_update_install(pending):
    try:
        _write_request_file(pending.job / "cancel", b"")
    except OSError:
        pass


def _relaunch(directory, signer, expected_build):
    executable = directory / APP_EXE
    if not _registered_installation(directory) or authenticode_signer_sha256(executable) != signer:
        raise OSError("Could not verify the installed Runbook after Setup")
    _spawn_external([str(executable), "--updated-build", str(expected_build)],
                    cwd=directory, env=_independent_environment())


def _error_message(language, english, german):
    ctypes.windll.user32.MessageBoxW(None, english if language == "en" else german, APP_NAME, 0x10)


def _read_staged(path):
    with path.open("rb") as stream:
        value = stream.read(MAX_METADATA_BYTES + 1)
    return value if 0 < len(value) <= MAX_METADATA_BYTES else b""


def _await_confirmation(parent, job):
    wait = _windows_function("WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
    _write_request_file(job / "ready", b"")
    while not (job / "cancel").exists():
        if (job / "commit").is_file():
            if wait(parent, 60000) != WAIT_OBJECT_0:
                raise OSError("Runbook did not exit")
            return not (job / "cancel").exists()
        state = wait(parent, 100)
        if state == WAIT_OBJECT_0:
            return not (job / "cancel").exists() and (job / "commit").is_file()
        if state != WAIT_TIMEOUT:
            raise OSError("Could not wait for Runbook")
    return False


def _apply(parent, directory, package, job, language):
    from poe2_companion_update import authorize_setup
    from poe2_overlay_version import BUILD

    if not _registered_installation(directory) or package.is_relative_to(directory):
        raise OSError("Not a registered installation")
    mutex = _windows_function("CreateMutexW", wintypes.HANDLE, ctypes.c_void_p, wintypes.BOOL,
                              wintypes.LPCWSTR)(None, False, UPDATE_MUTEX)
    already_running = ctypes.get_last_error() == ALREADY_EXISTS
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if already_running:
            return 1
        if not _await_confirmation(parent, job):
            return 0
        signer = get_update_signer()
        authorized = signer and authorize_setup(_read_staged(job / "release.json"), _read_staged(job / "release.p7s"),
                                                 signer, BUILD)
        if not authorized or not _verified_package(package, authorized["bytes"], authorized["sha256"], signer):
            _error_message(language, "The update failed verification.", "Die Prüfung des Updates ist fehlgeschlagen.")
            return 1
        with _spawn_external(
            [str(package), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCLOSEAPPLICATIONS",
             f"/RESTARTEXITCODE={SETUP_RESTART_REQUIRED}",
             "/NORESTARTAPPLICATIONS", f"/DIR={directory}", f"/LOG={job / 'setup.log'}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=_independent_environment(),
        ) as process:
            result = process.wait()
            if result == SETUP_RESTART_REQUIRED:
                _error_message(language, "Restart Windows to finish installing the update.",
                               "Starte Windows neu, um die Installation des Updates abzuschließen.")
                return 1
            if result:
                _error_message(language, "Setup could not finish the update.",
                               "Das Setup konnte das Update nicht abschließen.")
                return 1
        _discard(job / "setup.log")
    finally:
        _close_handle(mutex)
    _relaunch(directory, signer, authorized["build"])
    return 0


def main():
    args = sys.argv[1:]
    if not _frozen_windows() or len(args) != 6 or args[0] != "--install":
        return 1
    _, pid, creation, folder, path, language = args
    staged = None
    try:
        pid = int(pid)
        if not 0 < pid < 2 ** 32:
            return 1
        job = Path(sys.executable).resolve(strict=True).parent
        package = _staged_package(path, require_file=False)
        if not JOB_NAME.fullmatch(job.name) or job.parent != package.parent:
            return 1
        staged = job, package
        parent = _open_process(pid)
        try:
            if _process_creation_time(parent) != int(creation):
                return 1
            return _apply(parent, Path(folder).resolve(strict=True), package, job, language)
        finally:
            _close_handle(parent)
    except (KeyError, OSError, RuntimeError, ValueError):
        if staged and (staged[0] / "commit").is_file():
            _error_message(language, "The Runbook update could not be completed.",
                           "Das Runbook-Update konnte nicht abgeschlossen werden.")
        return 1
    finally:
        if staged:
            job, package = staged
            _discard(package, *(job / name for name in ("release.json", "release.p7s", "ready", "cancel", "commit")))
            try:
                _write_request_file(job / "finished", b"")
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
