param([string] $JobDir = '复盘记录/调度/probe')

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$root = 'D:\ClaudeCoding\星驰docker'
$k = ConvertTo-SecureString -String $env:RELAY_KEY -AsPlainText -Force
& (Join-Path $root 'Run-Codex-Relay.ps1') `
    -BaseUrl 'https://api.xingchiapi.com' `
    -Model 'gpt-6.1-sol' `
    -Effort 'low' `
    -Workdir '/workspace/日程规划' `
    -TaskFile "/workspace/日程规划/$JobDir/本次提示词.md" `
    -OutputDir $JobDir `
    -StateDir "$JobDir/接力" `
    -MaxSteps 20 `
    -MaxRounds 1 `
    -NamePrefix 'xjprobe' `
    -OneShotPrompt 'Run pwd, then run echo CODEX_PROBE_OK, then reply with both outputs.' `
    -ApiKey $k
exit $LASTEXITCODE
