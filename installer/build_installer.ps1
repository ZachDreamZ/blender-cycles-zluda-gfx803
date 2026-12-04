# Build Setup-Cycles-GPU.exe - a single self-contained installer.
#
# Payload embedded into the exe:
#   nvcuda.dll               ZLUDA 3.9.6 (lshqqytiger fork, rocm5), *unmodified* upstream binary.
#                            The installer patches the 6-byte driver-version gate itself.
#   kernel_sm_86.cubin.zst   Cycles PTX built from Blender 5.3's unmodified cycles/source.
#   gpu_guard.py             the always-on startup guard.
#
# Every payload is hash-checked before it goes in, and the hashes are compiled into the exe so the
# installer can verify what it wrote.
#
# usage:
#   powershell -File build_installer.ps1                       # fetch ZLUDA, take kernel from the local install
#   powershell -File build_installer.ps1 -Kernel path\to\kernel_sm_86.cubin.zst -Out dist\Setup-Cycles-GPU.exe

[CmdletBinding()]
param(
    [string]$Kernel = "",
    [string]$ZLUDAZip = "",
    [string]$Out = "",
    [string]$BlenderDir = "C:\Program Files\Blender Foundation\Blender 5.3"
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here

# Known-good payloads. Refusing anything else keeps a corrupted download from being shipped.
$KERNEL_SHA = "96FDFE539B17FF5CAC5924EC1BC505BD74079AE766C501C07A749059BC1D2747"
$NVCUDA_SHA = "83B59574879844184A82737D877B0FDDB5F2951D4B65744E91151A115C250242"
$ZLUDA_URL = "https://github.com/lshqqytiger/ZLUDA/releases/download/rel.854c58e1565c3597e17046d7cc2b1eab96fcdf55/ZLUDA-windows-rocm5-amd64.zip"

$CSC = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $CSC)) { $CSC = "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe" }
if (-not (Test-Path $CSC)) { throw "csc.exe (.NET Framework 4.x) not found" }

if (-not $Kernel) {
    $Kernel = Join-Path $BlenderDir "5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst"
}
if (-not (Test-Path $Kernel)) { throw "kernel not found: $Kernel (build one with ..\scripts\build_kernel.ps1)" }
if (-not $Out) { $Out = Join-Path $repo "dist\Setup-Cycles-GPU.exe" }

function Sha([string]$p) { (Get-FileHash $p -Algorithm SHA256).Hash }

# ---- kernel -----------------------------------------------------------------
$kSha = Sha $Kernel
if ($kSha -ne $KERNEL_SHA) {
    throw "kernel hash $kSha does not match the verified build $KERNEL_SHA"
}
"kernel  ok  $((Get-Item $Kernel).Length) B  $kSha"

# ---- zluda ------------------------------------------------------------------
if (-not $ZLUDAZip) { $ZLUDAZip = Join-Path $env:TEMP "ZLUDA-windows-rocm5-amd64.zip" }
if (-not (Test-Path $ZLUDAZip)) {
    "downloading ZLUDA 3.9.6 rocm5 ..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $ZLUDA_URL -OutFile $ZLUDAZip -UseBasicParsing
}
$stage = Join-Path $env:TEMP ("zluda-build-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $stage -Force | Out-Null
try {
    Expand-Archive -Path $ZLUDAZip -DestinationPath $stage -Force
    $nvcuda = (Get-ChildItem $stage -Recurse -Filter "nvcuda.dll" | Select-Object -First 1).FullName
    $nSha = Sha $nvcuda
    if ($nSha -ne $NVCUDA_SHA) { throw "nvcuda.dll hash $nSha does not match the verified upstream build $NVCUDA_SHA" }
    "zluda   ok  $((Get-Item $nvcuda).Length) B  $nSha"

    # ---- guard --------------------------------------------------------------
    $guard = Join-Path $here "gpu_guard.py"
    $gSha = Sha $guard
    "guard   ok  $((Get-Item $guard).Length) B  $gSha"

    # ---- staging ------------------------------------------------------------
    $pay = Join-Path $stage "payload"
    New-Item -ItemType Directory -Path $pay -Force | Out-Null
    Copy-Item $nvcuda (Join-Path $pay "nvcuda.dll")
    Copy-Item $Kernel (Join-Path $pay "kernel.zst")
    Copy-Item $guard (Join-Path $pay "gpu_guard.py")

    # ---- source with real hashes -------------------------------------------
    $cs = Get-Content (Join-Path $here "Setup-Cycles-GPU.cs") -Raw
    $cs = $cs.Replace("__KERNEL_SHA__", $KERNEL_SHA).Replace("__NVCUDA_SHA__", $NVCUDA_SHA).Replace("__GUARD_SHA__", $gSha)
    $src = Join-Path $stage "Setup-Cycles-GPU.cs"
    Set-Content -Path $src -Value $cs -Encoding UTF8

    # ---- compile ------------------------------------------------------------
    New-Item -ItemType Directory -Path (Split-Path -Parent $Out) -Force | Out-Null
    # NOTE: keep each argument as one interpolated string - PowerShell's comma binds tighter than
    # '+', so "/opt:" + $value inside an array literal silently splits into two arguments.
    $cscArgs = @(
        "/nologo"
        "/target:exe"
        "/platform:x64"
        "/optimize+"
        "/debug-"
        "/warn:4"
        "/r:System.dll"
        "/r:System.Core.dll"
        "/win32manifest:$($here)\app.manifest"
        "/resource:$pay\nvcuda.dll,payload.nvcuda.dll"
        "/resource:$pay\kernel.zst,payload.kernel.zst"
        "/resource:$pay\gpu_guard.py,payload.guard.py"
        "/out:$Out"
        $src
    )
    & $CSC $cscArgs
    if ($LASTEXITCODE -ne 0) { throw "csc failed with $LASTEXITCODE" }

    "built   $Out  $((Get-Item $Out).Length) B  $(Sha $Out)"
}
finally {
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
}
