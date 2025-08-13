Param([string]$Token,[string]$UserId)

function Write-Utf8NoBomAbs([string]$RelPath,[string]$Content){
    $root = (Get-Location).Path
    $full = Join-Path $root $RelPath
    $parent = Split-Path $full -Parent
    if ($parent -and -not (Test-Path $parent)) { [System.IO.Directory]::CreateDirectory($parent) | Out-Null }
    $enc = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($full,$Content,$enc)
}

if (-not $Token) { $Token = Read-Host 'TwitCasting API TOKEN wo nyuuryoku (Bearer no nakami)' }
if (-not $UserId){ $UserId = Read-Host 'taishou user ID (@nuki no ID or suuji)' }

$envContent = "TC_TOKEN=$Token`nTC_USER_ID=$UserId`n"
Write-Utf8NoBomAbs ".env" $envContent

$envPath = ".thunder-client\environments\pochiroku_env.json"
if (Test-Path $envPath) {
    $json = Get-Content $envPath -Raw | ConvertFrom-Json
    foreach ($v in $json.variables) {
        if ($v.name -eq "TC_TOKEN") { $v.value = $Token }
        if ($v.name -eq "TC_USER_ID") { $v.value = $UserId }
    }
    $json | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 $envPath
}

Write-Host "OK! .env to Thunder Client kankyou wo koushin shimashita."