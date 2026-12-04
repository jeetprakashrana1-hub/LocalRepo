$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $ProjectRoot "backend"
$TrueForge = Join-Path $ProjectRoot "trueforge"

Write-Host "PayGuard X local launcher" -ForegroundColor Cyan
Write-Host "Synthetic demo only. No real payment or bank systems are connected."
if (-not $env:PAYGUARD_REVIEWER_SECRET -or $env:PAYGUARD_REVIEWER_SECRET.Length -lt 24) {
  $env:PAYGUARD_REVIEWER_SECRET = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
}
Write-Host "Local reviewer secret (paste into dashboard approval field): $env:PAYGUARD_REVIEWER_SECRET" -ForegroundColor Yellow

if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "Python 3 is required." }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js 22.14+ is required for TrueForge." }

Push-Location $Backend
python -m pip install -r requirements.txt
Pop-Location

Start-Process powershell -ArgumentList "-NoExit","-Command","Set-Location '$Backend'; uvicorn app.main:app --reload --port 8000"
Start-Sleep -Seconds 2
Start-Process powershell -ArgumentList "-NoExit","-Command","Set-Location '$Backend'; python -m app.mcp_server"
Start-Process powershell -ArgumentList "-NoExit","-Command","python -m http.server 8080 --directory '$ProjectRoot'"

Push-Location $TrueForge
npm install
Start-Process powershell -ArgumentList "-NoExit","-Command","Set-Location '$TrueForge'; npx @truefoundry/trueforge"
Pop-Location

Start-Sleep -Seconds 5
Start-Process "http://127.0.0.1:8080"
Start-Process "http://127.0.0.1:8000/docs"
Start-Process "http://localhost:8790"
Write-Host "Started: dashboard :8080 | API :8000 | MCP :8001 | TrueForge :8790" -ForegroundColor Green
Write-Host "Next: configure a model in TrueForge, add MCP connector 'payguard-x' at http://127.0.0.1:8001/mcp, then create the agent using the instructions in trueforge/README.md."
