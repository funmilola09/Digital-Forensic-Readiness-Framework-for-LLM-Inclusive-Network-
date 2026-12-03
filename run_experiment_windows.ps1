# LLMNDFR CAIT — Windows Capture Script
# Run from the testbed\ folder in VS Code terminal (PowerShell)
# Every piece of output is saved to testbed\capture\ for the paper.
#
# Usage:
#   cd testbed
#   .\run_experiment_windows.ps1

param(
    [string]$Model   = "llama3.2",   # change to llama3.2 if >8 GB RAM
    [int]   $Port    = 8000,
    [string]$Venv    = ".venv"
)

$CaptureDir = "capture"
$EvidenceDir = "evidence"
New-Item -ItemType Directory -Force -Path $CaptureDir | Out-Null
New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null

$Timestamp = (Get-Date -Format "yyyyMMddTHHmmssZ")
Write-Host "=== LLMNDFR CAIT Experiment  $Timestamp ===" -ForegroundColor Cyan

# ── Activate venv if present ──────────────────────────────────────────────────
if (Test-Path "$Venv\Scripts\Activate.ps1") {
    & "$Venv\Scripts\Activate.ps1"
    Write-Host "Virtual environment activated: $Venv" -ForegroundColor Green
} else {
    Write-Host "No venv found — using system Python" -ForegroundColor Yellow
}

# ── Check Ollama ──────────────────────────────────────────────────────────────
Write-Host "`n[1/5] Checking Ollama..." -ForegroundColor Cyan
ollama list 2>&1 | Tee-Object "$CaptureDir\ollama_models.txt"

# ── Start API server in background ───────────────────────────────────────────
Write-Host "`n[2/5] Starting API server on port $Port..." -ForegroundColor Cyan
$ApiLog   = "$CaptureDir\api_server_output.txt"
$ApiProc  = Start-Process python -ArgumentList "-m uvicorn api_server:app --host 0.0.0.0 --port $Port" `
              -PassThru -RedirectStandardOutput $ApiLog -RedirectStandardError "$CaptureDir\api_server_err.txt" `
              -NoNewWindow
Write-Host "API server PID: $($ApiProc.Id)"
Start-Sleep -Seconds 4

# ── Start integrity anchor in background ─────────────────────────────────────
Write-Host "[2/5] Starting integrity anchor..." -ForegroundColor Cyan
$AnchorLog  = "$CaptureDir\integrity_anchor_output.txt"
$AnchorProc = Start-Process python -ArgumentList "integrity_anchor.py" `
              -PassThru -RedirectStandardOutput $AnchorLog -RedirectStandardError "$CaptureDir\anchor_err.txt" `
              -NoNewWindow
Write-Host "Integrity anchor PID: $($AnchorProc.Id)"
Start-Sleep -Seconds 2

# ── Verify server health ──────────────────────────────────────────────────────
Write-Host "`n[2/5] Verifying server health..." -ForegroundColor Cyan
try {
    $Health = Invoke-RestMethod -Uri "http://localhost:$Port/health" -TimeoutSec 10
    Write-Host "Server health: $($Health | ConvertTo-Json -Compress)" -ForegroundColor Green
    $Health | ConvertTo-Json | Out-File "$CaptureDir\server_health.json"
} catch {
    Write-Host "ERROR: Server not reachable. Check $ApiLog" -ForegroundColor Red
    Stop-Process -Id $ApiProc.Id -Force
    Stop-Process -Id $AnchorProc.Id -Force
    exit 1
}

# ── Run attacks ───────────────────────────────────────────────────────────────
Write-Host "`n[3/5] Executing attacks A1-A5..." -ForegroundColor Cyan
python attacks/attack_runner.py 2>&1 | Tee-Object "$CaptureDir\attack_runner_output.txt"
Write-Host "Attack phase complete. Ground truth sealed." -ForegroundColor Green

# ── Stop servers ─────────────────────────────────────────────────────────────
Write-Host "`n[4/5] Stopping servers..." -ForegroundColor Cyan
Stop-Process -Id $ApiProc.Id    -Force -ErrorAction SilentlyContinue
Stop-Process -Id $AnchorProc.Id -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
Write-Host "Servers stopped."

# ── Collect evidence ──────────────────────────────────────────────────────────
Write-Host "`n[5/5] Collecting evidence bundle..." -ForegroundColor Cyan
python collect_evidence.py 2>&1 | Tee-Object "$CaptureDir\evidence_collection_output.txt"

Write-Host "`n=== Capture complete ===" -ForegroundColor Green
Write-Host "All terminal output saved to: $CaptureDir\" -ForegroundColor Green
Write-Host "Evidence bundle in:           evidence_bundle\"
Write-Host "Ground truth (sealed):        ground_truth_SEALED.json"
Write-Host "`nNext step — investigation:"
Write-Host "  python investigate.py evidence_bundle\<timestamp>\ | Tee-Object capture\investigate_output.txt"
