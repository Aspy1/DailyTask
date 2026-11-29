param([Parameter(Mandatory)][string] $JobDir, [Parameter(Mandatory)][string] $Name)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$k = ConvertTo-SecureString -String $env:RELAY_KEY -AsPlainText -Force
& 'D:\ClaudeCoding\星驰docker\Run-Codex-Relay.ps1' `
    -BaseUrl 'https://api.xingchiapi.com' `
    -Model 'gpt-6.1-sol' `
    -Effort 'max' `
    -Workdir '/workspace/日程规划' `
    -TaskFile "/workspace/日程规划/$JobDir/本次提示词.md" `
    -OutputDir $JobDir `
    -StateDir "$JobDir/接力" `
    -MaxSteps 85 `
    -MaxRounds 9999 `
    -AuditCheck `
    -AuditEvery 3 `
    -NamePrefix $Name `
    -ApiKey $k
