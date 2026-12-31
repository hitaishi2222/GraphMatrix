# GraphMatrix PowerShell installer for Windows.
param(
  [string]$Repo = "hitaishi2222/GraphMatrix",
  [string]$Version = "latest"
)
$ErrorActionPreference = "Stop"
if ($env:GRAPHMATRIX_BASE_URL) {
  $base = $env:GRAPHMATRIX_BASE_URL.TrimEnd("/")
} elseif ($Version -eq "latest") {
  $base = "https://github.com/$Repo/releases/latest/download"
} else {
  $tag = if ($Version.StartsWith("v")) { $Version } else { "v$Version" }
  $base = "https://github.com/$Repo/releases/download/$tag"
}
$setup = "GraphMatrix-windows-x64-setup.exe"
$tmp = Join-Path $env:TEMP ("GraphMatrix-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  $dest = Join-Path $tmp $setup
  Write-Host "Downloading $base/$setup"
  Invoke-WebRequest -Uri "$base/$setup" -OutFile $dest
  $sumsPath = Join-Path $tmp "SHA256SUMS"
  try {
    Invoke-WebRequest -Uri "$base/SHA256SUMS" -OutFile $sumsPath
  } catch {
    throw "Could not download SHA256SUMS for $setup; refusing to run unverified installer."
  }
  $expected = $null
  foreach ($line in (Get-Content -Path $sumsPath)) {
    $parts = $line.Trim() -split '\s+'
    if ($parts.Length -ge 2 -and $parts[1] -eq $setup) {
      $expected = $parts[0].ToLowerInvariant()
      break
    }
  }
  if (-not $expected) {
    throw "SHA256SUMS has no entry for $setup; refusing to run unverified installer."
  }
  $actual = (Get-FileHash -Path $dest -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($actual -ne $expected) {
    throw "Checksum mismatch for $setup (expected $expected, got $actual); refusing to run installer."
  }
  Write-Host "Checksum verified for $setup"
  Start-Process -FilePath $dest -Wait -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART"
  Write-Host "GraphMatrix installed."
  Write-Host "Note: GraphMatrix builds are currently unsigned; Windows SmartScreen may warn on first launch."
} finally {
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
