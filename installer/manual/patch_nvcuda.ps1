#requires -version 2.0
<#
  patch_nvcuda.ps1 - raise ZLUDA's reported CUDA driver version so Blender 5.3 accepts the device.

  Blender 5.3 refuses any CUDA driver older than 580. ZLUDA 3.9.6 reports 12040. This flips the
  immediate operand of cuDriverGetVersion from 12040 (0x2F08) to 13000 (0x32C8): six bytes,
  c7 01 08 2f 00 00  ->  c7 01 c8 32 00 00

  Usage:
      powershell -ExecutionPolicy Bypass -File patch_nvcuda.ps1 "C:\Program Files\Blender Foundation\Blender 5.3\nvcuda.dll"

  Safe to run twice: the second run finds no unpatched pattern and exits 0 saying so.
#>
param(
    [Parameter(Mandatory = $true)][string]$Path
)

$ErrorActionPreference = 'Stop'

$old = [byte[]](0xc7, 0x01, 0x08, 0x2f, 0x00, 0x00)
$new = [byte[]](0xc7, 0x01, 0xc8, 0x32, 0x00, 0x00)

if (-not (Test-Path -LiteralPath $Path)) {
    Write-Host "ERROR: no such file: $Path"
    exit 2
}

$bytes = [System.IO.File]::ReadAllBytes($Path)
Write-Host ("file      : {0}  ({1} bytes)" -f $Path, $bytes.Length)
Write-Host ("sha256    : {0}" -f (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash)

function Count-Pattern([byte[]]$haystack, [byte[]]$needle) {
    $n = 0
    for ($i = 0; $i -le $haystack.Length - $needle.Length; $i++) {
        $hit = $true
        for ($j = 0; $j -lt $needle.Length; $j++) {
            if ($haystack[$i + $j] -ne $needle[$j]) { $hit = $false; break }
        }
        if ($hit) { $n++ }
    }
    return $n
}

$nOld = Count-Pattern $bytes $old
$nNew = Count-Pattern $bytes $new
Write-Host ("pattern   : unpatched={0} patched={1}" -f $nOld, $nNew)

if ($nOld -eq 0 -and $nNew -eq 1) {
    Write-Host "already patched - nothing to do."
    exit 0
}
if ($nOld -ne 1) {
    Write-Host "ERROR: expected exactly one unpatched pattern. Is this ZLUDA 3.9.6 (rocm5)?"
    exit 3
}

# find it again so we know where it is, then overwrite in place
$at = -1
for ($i = 0; $i -le $bytes.Length - $old.Length; $i++) {
    $hit = $true
    for ($j = 0; $j -lt $old.Length; $j++) {
        if ($bytes[$i + $j] -ne $old[$j]) { $hit = $false; break }
    }
    if ($hit) { $at = $i; break }
}

Copy-Item -LiteralPath $Path -Destination ($Path + '.orig') -Force
Write-Host ("backup    : {0}.orig" -f $Path)

for ($j = 0; $j -lt $new.Length; $j++) { $bytes[$at + $j] = $new[$j] }
[System.IO.File]::WriteAllBytes($Path, $bytes)

Write-Host ("patched   : 0x{0:X}  12040 -> 13000" -f $at)
Write-Host ("sha256    : {0}" -f (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash)
Write-Host "OK"
