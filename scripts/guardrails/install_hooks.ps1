[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Push-Location $repoRoot

try {
    git config core.hooksPath .githooks
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to set core.hooksPath"
    }

    $configured = (git config --get core.hooksPath).Trim()
    if ($configured -ne '.githooks') {
        throw "Unexpected core.hooksPath: $configured"
    }

    # Ensure executable bit is preserved in Git index for macOS/Linux clones
    foreach ($execScript in @('.githooks/pre-push', 'scripts/guardrails/install_hooks.sh', 'scripts/guardrails/verify.sh')) {
        if (Test-Path $execScript) {
            git ls-files --error-unmatch $execScript *> $null
            if ($LASTEXITCODE -eq 0) {
                git update-index --chmod=+x $execScript
            }
        }
    }

    Write-Host "[install_hooks] Git core.hooksPath configured to '.githooks'." -ForegroundColor Green
    Write-Host "[install_hooks] pre-push guardrails active for:"
    Write-Host "  - diff guardrails (scripts/guardrails/check_diff.py)"
    Write-Host "  - Python changes: ruff check . + pytest -m 'redline and not integration'"
    Write-Host "  - frontend changes (if detected): npm run lint"
} finally {
    Pop-Location
}
