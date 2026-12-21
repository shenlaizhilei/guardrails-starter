[CmdletBinding()]
param(
    [ValidateSet('L0', 'L1', 'L2', 'L3')]
    [string]$Level = 'L1',
    [string]$Base = '',
    [string]$FrontendDir = '',
    [switch]$SkipDiff,
    [switch]$Yes
)

$ErrorActionPreference = 'Continue'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$origPath = $env:PATH
Push-Location $repoRoot

if ([string]::IsNullOrWhiteSpace($env:VIRTUAL_ENV)) {
    foreach ($venvDir in @('.venv\Scripts', 'venv\Scripts')) {
        $candidate = Join-Path $repoRoot $venvDir
        if (Test-Path $candidate) {
            $env:PATH = "$candidate;$env:PATH"
            break
        }
    }
}

$results = New-Object System.Collections.Generic.List[object]

function Resolve-FrontendDir {
    param([string]$Requested)
    if (-not [string]::IsNullOrWhiteSpace($Requested)) {
        return $Requested
    }
    foreach ($candidate in @('frontend', 'frontend_app', 'web')) {
        if (Test-Path (Join-Path $candidate 'package.json')) {
            return $candidate
        }
    }
    return ''
}

function Invoke-GuardStep {
    param(
        [string]$Name,
        [scriptblock]$Action,
        [int[]]$AllowedExitCodes = @(0)
    )
    Write-Host ""
    Write-Host ("=== [{0}] ===" -f $Name) -ForegroundColor Cyan
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $global:LASTEXITCODE = 0
    $status = 'PASS'
    $detail = ''
    try {
        & $Action
        $code = $LASTEXITCODE
        if ($AllowedExitCodes -notcontains $code) {
            $status = 'FAIL'
            $detail = "exit=$code"
        } elseif ($code -ne 0) {
            $detail = "exit=$code (allowed)"
        }
    } catch {
        $status = 'FAIL'
        $detail = $_.Exception.Message
    }
    $sw.Stop()
    $sec = [math]::Round($sw.Elapsed.TotalSeconds, 2)
    $results.Add([pscustomobject]@{
        Step = $Name
        Status = $status
        DurationSec = $sec
        Detail = $detail
    })
}

function Add-SkippedStep {
    param(
        [string]$Name,
        [string]$Reason
    )
    Write-Host ""
    Write-Host ("=== [{0}] SKIPPED: {1} ===" -f $Name, $Reason) -ForegroundColor Yellow
    $results.Add([pscustomobject]@{
        Step = $Name
        Status = 'SKIP'
        DurationSec = 0
        Detail = $Reason
    })
}

try {
    $feDir = Resolve-FrontendDir -Requested $FrontendDir

    # L0 checks (frontend if present)
    if ($feDir) {
        Invoke-GuardStep -Name 'frontend-lint' -Action {
            npm --prefix $feDir run lint
        }
        $noUndefGuard = Join-Path $feDir 'tests\no_undef_guard.test.mjs'
        if (Test-Path $noUndefGuard) {
            Invoke-GuardStep -Name 'frontend-no-undef' -Action {
                node --test $noUndefGuard
            }
        }
        Invoke-GuardStep -Name 'frontend-build' -Action {
            npm --prefix $feDir run build
        }
    } else {
        Add-SkippedStep -Name 'frontend-checks' -Reason 'No frontend directory (frontend/frontend_app/web) found'
    }

    # L1 checks
    if ($Level -in @('L1', 'L2', 'L3')) {
        Invoke-GuardStep -Name 'backend-ruff' -Action {
            if (-not (Get-Command ruff -ErrorAction SilentlyContinue)) {
                throw "ruff not found. Run: pip install -r requirements-dev.txt"
            }
            ruff check .
        }
        Invoke-GuardStep -Name 'backend-unit-tests' -Action {
            python -m pytest -m "not integration" -q
        } -AllowedExitCodes @(0, 5)
        if ($SkipDiff) {
            Add-SkippedStep -Name 'diff-guardrails' -Reason 'Skipped by -SkipDiff'
        } else {
            Invoke-GuardStep -Name 'diff-guardrails' -Action {
                if ($Base) {
                    python scripts/guardrails/check_diff.py --base $Base
                } else {
                    python scripts/guardrails/check_diff.py
                }
            }
        }
    }

    # L2 checks
    if ($Level -in @('L2', 'L3')) {
        Invoke-GuardStep -Name 'backend-redline-tests' -Action {
            python -m pytest -m "redline and not integration" -q
        } -AllowedExitCodes @(0, 5)
        if ([string]::IsNullOrWhiteSpace($env:TEST_DATABASE_URL)) {
            Add-SkippedStep -Name 'backend-integration' -Reason 'TEST_DATABASE_URL not set; does NOT count as PASS'
        } else {
            Invoke-GuardStep -Name 'backend-integration' -Action {
                python -m pytest -m integration -v
            } -AllowedExitCodes @(0, 5)
        }
    }

    # L3 checks
    if ($Level -eq 'L3') {
        Write-Host ""
        Write-Host "=== [l3-manual-checklist] ===" -ForegroundColor Yellow
        Write-Host "L3 requirements:"
        Write-Host "  1. Database backup completed and verified"
        Write-Host "  2. Feature flag / staged rollout ready (default OFF)"
        Write-Host "  3. Staging / demo environment verified"
        Write-Host "  4. Written rollback plan & down/compensation script ready"
        if ($Yes -or ($env:L3_CONFIRM -eq 'yes')) {
            $results.Add([pscustomobject]@{
                Step = 'l3-manual-checklist'
                Status = 'PASS'
                DurationSec = 0
                Detail = 'Confirmed via flag/env'
            })
        } elseif ([Console]::IsInputRedirected) {
            Write-Host "Non-interactive stdin detected: re-run with -Yes or L3_CONFIRM=yes after completing L3 checklist."
            $results.Add([pscustomobject]@{
                Step = 'l3-manual-checklist'
                Status = 'FAIL'
                DurationSec = 0
                Detail = 'Non-interactive stdin; pass -Yes or L3_CONFIRM=yes'
            })
        } else {
            $ans = Read-Host "Confirm L3 checklist (backup, feature flag, rollback plan) ready? [y/N]"
            if ($ans -match '^[yY]$') {
                $results.Add([pscustomobject]@{
                    Step = 'l3-manual-checklist'
                    Status = 'PASS'
                    DurationSec = 0
                    Detail = 'Confirmed by operator'
                })
            } else {
                $results.Add([pscustomobject]@{
                    Step = 'l3-manual-checklist'
                    Status = 'FAIL'
                    DurationSec = 0
                    Detail = 'Operator did not confirm L3 checklist'
                })
            }
        }
    }

    $failed = @($results | Where-Object { $_.Status -eq 'FAIL' })
    Write-Host ""
    if ($failed.Count -gt 0) {
        Write-Host ("=== Guardrails Summary (Level: {0}): FAIL ===" -f $Level) -ForegroundColor Red
        $results | Format-Table -AutoSize | Out-String | Write-Host
        exit 1
    }
    Write-Host ("=== Guardrails Summary (Level: {0}): PASS ===" -f $Level) -ForegroundColor Green
    $results | Format-Table -AutoSize | Out-String | Write-Host
    exit 0
} finally {
    $env:PATH = $origPath
    Pop-Location
}
