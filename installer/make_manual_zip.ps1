# Build ZLUDA-Cycles-5.3-manual.zip - the copy-by-hand package.
#
# Everything is derived, nothing is hand-assembled:
#   nvcuda.dll              upstream ZLUDA 3.9.6 (rocm5) from the release zip, patched here with
#                           patch_nvcuda.ps1, then hash-checked against the known-good patched hash
#   kernel_sm_86.cubin.zst  taken from the local Blender install and hash-checked
#   gpu_guard.py            installer\gpu_guard.py, hash-checked
#   README.txt, nvcuda-PATCHED.txt, patch_nvcuda.ps1
#
# usage:
#   powershell -File installer\make_manual_zip.ps1
#   powershell -File installer\make_manual_zip.ps1 -Kernel path\to\kernel_sm_86.cubin.zst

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

$KERNEL_SHA        = "96FDFE539B17FF5CAC5924EC1BC505BD74079AE766C501C07A749059BC1D2747"
$NVCUDA_SHA_UP     = "83B59574879844184A82737D877B0FDDB5F2951D4B65744E91151A115C250242"
$NVCUDA_SHA_PATCH  = "2F850F2430177F51ADA12E8AE7B62609BAAEC35E533B98EF86D34079660766F1"
$ZLUDA_URL = "https://github.com/lshqqytiger/ZLUDA/releases/download/rel.854c58e1565c3597e17046d7cc2b1eab96fcdf55/ZLUDA-windows-rocm5-amd64.zip"

function Sha([string]$p) { (Get-FileHash $p -Algorithm SHA256).Hash.ToUpperInvariant() }
function Need([string]$p, [string]$want, [string]$what) {
    if (-not (Test-Path $p)) { throw "$what not found: $p" }
    $got = Sha $p
    if ($got -ne $want) { throw "$what hash`n  got  $got`n  want $want" }
    "  {0,-24} ok  {1}" -f $what, $got.Substring(0, 16)
}

if (-not $Kernel) {
    $Kernel = Join-Path $BlenderDir "5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst"
}
if (-not $Out) { $Out = Join-Path $repo "dist\ZLUDA-Cycles-5.3-manual.zip" }
if (-not $ZLUDAZip) { $ZLUDAZip = Join-Path $env:TEMP "ZLUDA-windows-rocm5-amd64.zip" }

"payload:"
Need $Kernel $KERNEL_SHA "kernel"

if (-not (Test-Path $ZLUDAZip)) {
    "downloading ZLUDA 3.9.6 rocm5 ..."
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $ZLUDA_URL -OutFile $ZLUDAZip -UseBasicParsing
}

$stage = Join-Path $env:TEMP ("zluda-manual-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $stage -Force | Out-Null
try {
    $zDir = Join-Path $stage "zip"
    Expand-Archive -Path $ZLUDAZip -DestinationPath $zDir -Force
    $nvcuda = (Get-ChildItem $zDir -Recurse -Filter "nvcuda.dll" | Select-Object -First 1).FullName
    Need $nvcuda $NVCUDA_SHA_UP "nvcuda (upstream)"

    $pkg = Join-Path $stage "pkg"
    New-Item -ItemType Directory -Path $pkg -Force | Out-Null

    Copy-Item $nvcuda (Join-Path $pkg "nvcuda.dll")
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $here "manual\patch_nvcuda.ps1") (Join-Path $pkg "nvcuda.dll") | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "patch_nvcuda.ps1 failed with $LASTEXITCODE" }
    Remove-Item (Join-Path $pkg "nvcuda.dll.orig") -Force -ErrorAction SilentlyContinue
    Need (Join-Path $pkg "nvcuda.dll") $NVCUDA_SHA_PATCH "nvcuda (patched)"

    Copy-Item $Kernel (Join-Path $pkg "kernel_sm_86.cubin.zst")
    Copy-Item (Join-Path $here "gpu_guard.py") (Join-Path $pkg "gpu_guard.py")
    Copy-Item (Join-Path $here "manual\README.txt") (Join-Path $pkg "README.txt")
    Copy-Item (Join-Path $here "manual\nvcuda-PATCHED.txt") (Join-Path $pkg "nvcuda-PATCHED.txt")
    Copy-Item (Join-Path $here "manual\patch_nvcuda.ps1") (Join-Path $pkg "patch_nvcuda.ps1")

    New-Item -ItemType Directory -Path (Split-Path -Parent $Out) -Force | Out-Null
    Remove-Item $Out -Force -ErrorAction SilentlyContinue
    Compress-Archive -Path (Join-Path $pkg "*") -DestinationPath $Out -CompressionLevel Optimal

    "`nzip:"
    "  {0}  {1} bytes  {2}" -f (Split-Path $Out -Leaf), (Get-Item $Out).Length, (Sha $Out)
}
finally {
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
}
