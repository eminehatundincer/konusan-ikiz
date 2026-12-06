# Claude Code kurulumu + pompa-ikizi MCP sunucusunu baglama
$ErrorActionPreference = 'Continue'
$proje = $PSScriptRoot
$py  = Join-Path $proje '.venv\Scripts\python.exe'
$srv = Join-Path $proje 'mcp_server.py'
$env:Path += ";$env:USERPROFILE\.local\bin"

Write-Host "`n[1/5] Python ortamı kontrol ediliyor..." -ForegroundColor Cyan
if (-not (Test-Path $py)) {
  Write-Host "HATA: $py bulunamadı. Önce README'deki Python adımını yap." -ForegroundColor Red
  Read-Host "Kapatmak için Enter"; exit 1
}
Write-Host "Tamam."

Write-Host "`n[2/5] Ditto kontrol ediliyor..." -ForegroundColor Cyan
try {
  $cred = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("ditto:ditto"))
  Invoke-WebRequest -UseBasicParsing -Headers @{Authorization="Basic $cred"} `
    "http://localhost:8080/api/2/things/fabrika:pompa-01" | Out-Null
  Write-Host "Tamam, pompa ikizi erişilebilir."
} catch {
  Write-Host "UYARI: Ditto'ya ulaşılamadı. Docker Desktop açık mı? (Devam ediliyor)" -ForegroundColor Yellow
}

Write-Host "`n[3/5] Claude Code kontrol ediliyor..." -ForegroundColor Cyan
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
  Write-Host "Claude Code kurulu değil, kuruluyor (birkaç dakika sürebilir)..."
  irm https://claude.ai/install.ps1 | iex
  $env:Path += ";$env:USERPROFILE\.local\bin"
}
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
  Write-Host "HATA: Claude Code kurulamadı. Bu pencerenin ekran görüntüsünü Claude'a gönder." -ForegroundColor Red
  Read-Host "Kapatmak için Enter"; exit 1
}
claude --version

Write-Host "`n[4/5] pompa-ikizi MCP sunucusu ekleniyor..." -ForegroundColor Cyan
claude mcp remove pompa-ikizi -s user 2>$null | Out-Null
claude mcp add -s user pompa-ikizi -- $py $srv
claude mcp list

Write-Host "`n[5/5] Claude Code açılıyor." -ForegroundColor Green
Write-Host "İlk seferde hesabınla giriş isteyebilir. Açılınca /mcp yazıp pompa-ikizi'nin bağlı olduğunu kontrol et,"
Write-Host "sonra sor: Pompa şu an sağlıklı mı?`n"
Set-Location $proje
claude
