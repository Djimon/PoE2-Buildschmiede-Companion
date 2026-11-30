"""Verify pinned, detached release signatures with Windows CMS."""

from __future__ import annotations

from base64 import b64encode
import ctypes
import os
from pathlib import Path
import re
import subprocess


MAX_CMS_BYTES = 32 * 1024

# Use the system .NET CMS implementation. The installed pin establishes the
# release identity, so CheckSignature verifies the signature without a CA lookup.
_VERIFY = r"""
$ErrorActionPreference = 'Stop'
try {
    [void][Reflection.Assembly]::Load('System.Security, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b03f5f7f11d50a3a')
    $pin = [Console]::ReadLine()
    $encodedPayload = [Console]::ReadLine()
    $payload = [Convert]::FromBase64String($encodedPayload)
    $signature = [Convert]::FromBase64String([Console]::ReadLine())
    $content = [System.Security.Cryptography.Pkcs.ContentInfo]::new($payload)
    $cms = [System.Security.Cryptography.Pkcs.SignedCms]::new($content, $true)
    $cms.Decode($signature)
    if ($cms.SignerInfos.Count -ne 1 -or
        $cms.ContentInfo.ContentType.Value -ne '1.2.840.113549.1.7.1' -or
        [Convert]::ToBase64String($cms.ContentInfo.Content) -cne $encodedPayload) { exit 1 }
    $signer = $cms.SignerInfos[0]
    if ($null -eq $signer.Certificate -or
        $signer.DigestAlgorithm.Value -ne '2.16.840.1.101.3.4.2.1') { exit 1 }
    $hash = [System.Security.Cryptography.SHA256]::Create()
    try { $digest = [BitConverter]::ToString($hash.ComputeHash($signer.Certificate.RawData)).Replace('-', '') }
    finally { $hash.Dispose() }
    if ($digest -ine $pin) { exit 1 }
    $cms.CheckSignature($true)
    exit 0
}
catch { exit 1 }
"""


def _system_powershell() -> Path:
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise OSError("Windows system directory is unavailable")
    return Path(buffer.value) / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def verify_signature(payload: bytes, signature: bytes, pinned_sha256: str) -> bool:
    """Authenticate the exact payload bytes against the installed signing certificate pin."""
    if (os.name != "nt" or not isinstance(payload, bytes) or not isinstance(signature, bytes)
            or not 0 < len(payload) <= MAX_CMS_BYTES or not 0 < len(signature) <= MAX_CMS_BYTES
            or not isinstance(pinned_sha256, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", pinned_sha256)):
        return False
    try:
        executable = _system_powershell()
        result = subprocess.run(
            [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", _VERIFY],
            input=b"\n".join((pinned_sha256.encode("ascii"), b64encode(payload), b64encode(signature), b"")),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=executable.parent,
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=12, check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
