param(
  [string]\ = "README.md"
)
if (-not (Test-Path .git)) { Write-Host "Git未初期化。まずは 'git init' してや。"; exit 1 }
git restore -- "\"
