# Build and install the patched Cycles kernel for ZLUDA/gfx803.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File build_kernel.ps1
#   powershell ... -File build_kernel.ps1 -BlenderDir "D:\Blender 5.3"
#
# Steps: NVRTC compile -> exact copysign rewrite -> strip surface ops -> zstd-install
#        into Blender's kernel_sm_86.cubin.zst.

param(
    [string]$BlenderDir = $env:BLENDER_DIR,
    [string]$OutDir = ""
)

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here

if (-not $BlenderDir) {
    $base = "C:\Program Files\Blender Foundation"
    if (Test-Path $base) {
        $cands = Get-ChildItem $base -Directory -Filter "Blender *" -ErrorAction SilentlyContinue |
                 Sort-Object Name
        if ($cands) { $BlenderDir = $cands[-1].FullName }
    }
}
if (-not $BlenderDir) {
    throw "Blender install not found. Pass -BlenderDir or set BLENDER_DIR."
}
$env:BLENDER_DIR = $BlenderDir

# The version folder (e.g. "5.3") holds both python and the Cycles sources.
$ver = Get-ChildItem $BlenderDir -Directory |
       Where-Object { $_.Name -match '^\d+\.\d+$' } |
       Sort-Object Name | Select-Object -Last 1
if (-not $ver) { throw "no version folder (e.g. 5.3) under $BlenderDir" }

$bp = Join-Path $ver.FullName "python\bin\python.exe"
if (-not (Test-Path $bp)) { throw "Blender's bundled python not found at $bp" }
Write-Host "blender      : $BlenderDir"
Write-Host "blender python: $bp"

if (-not $OutDir) { $OutDir = Join-Path $root "out" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$ptx   = Join-Path $OutDir "cycles_kernel.ptx"
$cs    = Join-Path $OutDir "cycles_kernel.copysign.ptx"
$final = Join-Path $OutDir "cycles_kernel.final.ptx"

& $bp (Join-Path $here "build_kernel.py") --out $ptx
if ($LASTEXITCODE -ne 0) { throw "NVRTC compile failed" }

& $bp (Join-Path $here "fix_copysign.py") $ptx $cs
if ($LASTEXITCODE -ne 0) { throw "copysign rewrite failed" }

& $bp (Join-Path $here "strip_surface.py") $cs $final
if ($LASTEXITCODE -ne 0) { throw "surface strip failed" }

& $bp (Join-Path $here "install_ptx.py") $final
if ($LASTEXITCODE -ne 0) { throw "install failed" }

Write-Host "done: $final"
