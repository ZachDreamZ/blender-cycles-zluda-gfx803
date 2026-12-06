# Build and install the patched Cycles kernel for ZLUDA/gfx803.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File build_kernel.ps1
#   powershell ... -File build_kernel.ps1 -BlenderDir "D:\Blender 5.3"
#   powershell ... -File build_kernel.ps1 -Optimize
#
# Steps: NVRTC compile -> exact copysign rewrite -> strip surface ops ->
#        tanh rewrite -> zstd-install into Blender's kernel_sm_86.cubin.zst.
#
# The default build is the recipe that produced the published
# kernel_sm_86.cubin.zst asset, so the installer's embedded SHA-256 still
# matches if you rebuild it. -Optimize additionally turns on three measured
# wins that change the bytes (and therefore the hash):
#
#   * --use_fast_math            the flags Blender itself compiles with
#                                (measured: 10/10 interleaved pairs faster,
#                                 median -1.4%, bit-identical output)
#   * __KERNEL_FEATURES__=C0000000 + __KERNEL_LEAN__
#                                compile out features this scene cannot reach
#                                (volume/hair/SSS/AO/light-linking/motion and
#                                the unused shader-raytrace path). Measured
#                                pixel-inert: 7-10 px at 1/255 vs the default
#                                build, which is inside the run-to-run spread.
#   * per-kernel launch geometry  shade 512, intersect/shadow/init 1024
#                                (measured faster; see retune_launch.py)
#
# Nothing else is changed, so -Optimize stays a byte-level superset of the
# default: same Blender sources, same rewrites, same driver.

param(
    [string]$BlenderDir = $env:BLENDER_DIR,
    [string]$OutDir = "",
    [switch]$Optimize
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
Write-Host "optimize     : $Optimize"

if (-not $OutDir) { $OutDir = Join-Path $root "out" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$ptx   = Join-Path $OutDir "cycles_kernel.ptx"
$cs    = Join-Path $OutDir "cycles_kernel.copysign.ptx"
$final = Join-Path $OutDir "cycles_kernel.final.ptx"
$tanh  = Join-Path $OutDir "cycles_kernel.tanh.ptx"

$defs = @()
$compileArgs = @('--out', $ptx)
if ($Optimize) {
    # 0xC0000000 = KERNEL_FEATURE_DENOISING | KERNEL_FEATURE_TRANSPARENT.
    # Everything outside that mask is unreachable from a scene this simple.
    $compileArgs += '--fast-math'
    $defs = @('-D', '__KERNEL_FEATURES__=3221225472',
              '-D', '__KERNEL_LEAN__',
              '-D', 'GPU_PARALLEL_BLOCK_SIZE=1024')
}

& $bp (Join-Path $here "build_kernel.py") @compileArgs @defs
if ($LASTEXITCODE -ne 0) { throw "NVRTC compile failed" }

& $bp (Join-Path $here "fix_copysign.py") $ptx $cs
if ($LASTEXITCODE -ne 0) { throw "copysign rewrite failed" }

& $bp (Join-Path $here "strip_surface.py") $cs $final
if ($LASTEXITCODE -ne 0) { throw "surface strip failed" }

& $bp (Join-Path $here "fix_tanh.py") $final $tanh
if ($LASTEXITCODE -ne 0) { throw "tanh rewrite failed" }

if ($Optimize) {
    & $bp (Join-Path $here "retune_launch.py") $tanh
    if ($LASTEXITCODE -ne 0) { throw "launch retune failed" }
}

& $bp (Join-Path $here "install_ptx.py") $tanh
if ($LASTEXITCODE -ne 0) { throw "install failed" }

Write-Host "done: $tanh"
