param([string]$AppDirectory)
# Starts the Runbook tools (poe2_werkzeuge.py) with the Python the original's starter also finds.
# Missing Python: "Voraussetzungen installieren.cmd" installs it.

$ErrorActionPreference = 'Stop'
$probe = 'import sys, tkinter as tk; assert sys.version_info >= (3, 10); root = tk.Tk(); root.withdraw(); root.destroy(); print(sys.executable)'

function Find-ToolsPython {
    $standard = Join-Path $env:LOCALAPPDATA 'Programs\Python'
    $candidates = @(
        (Get-Command python.exe -CommandType Application -All -ErrorAction SilentlyContinue).Source
        (Get-ChildItem "$standard\Python3*\python.exe" -File -ErrorAction SilentlyContinue).FullName
        (Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue).Source
    ) | Where-Object { $_ } | Select-Object -Unique
    foreach ($candidate in $candidates) {
        if ($candidate -like '*\Microsoft\WindowsApps\python.exe' -and
            -not (Get-AppxPackage -Name 'PythonSoftwareFoundation.Python*' -ErrorAction SilentlyContinue)) { continue }
        $flags = @()
        if ([IO.Path]::GetFileName($candidate) -eq 'py.exe') { $flags += '-3' }
        try {
            $interpreter = & $candidate @flags -E -c $probe 2>$null
            if ($LASTEXITCODE -eq 0 -and $interpreter -and (Test-Path -LiteralPath $interpreter -PathType Leaf)) {
                return $interpreter
            }
        } catch { continue }
    }
}

try {
    $python = Find-ToolsPython
    if (-not $python) { throw 'Python 3.10+ mit Tcl/Tk fehlt. Oeffne "Voraussetzungen installieren.cmd".' }
    $tools = Join-Path $AppDirectory 'poe2_werkzeuge.py'
    $windowed = Join-Path (Split-Path -Parent $python) 'pythonw.exe'
    if (Test-Path -LiteralPath $windowed) {
        Start-Process -FilePath $windowed -ArgumentList ('-E -B "{0}"' -f $tools)
    } else {
        & $python -E -B $tools
        exit $LASTEXITCODE
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
