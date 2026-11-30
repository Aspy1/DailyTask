param(
    [Parameter(Mandatory)][string] $JobDir,
    [Parameter(Mandatory)][string] $Name
)

$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$root = 'D:\ClaudeCoding\星驰docker'
$task = "/workspace/日程规划/$JobDir/本次提示词.md"
$prompt = "严格按 $task 执行。只改 输入/文件清单.txt 里的文件；结果写入 $JobDir/结果.csv；完成后把 接力/交接.md 首行改为 状态: 完成，最后输出 DONE。"
$output = Join-Path $root "workspace\日程规划\$JobDir\claude-output.jsonl"

& docker compose --project-directory $root run --rm -T `
    --entrypoint claude --name $Name -w /workspace/日程规划 `
    -e ANTHROPIC_BASE_URL=http://host.docker.internal:8787 `
    -e ANTHROPIC_API_KEY=dummy `
    -e API_TIMEOUT_MS=900000 `
    codex --bare -p $prompt --output-format json --dangerously-skip-permissions `
    --model claude-sonnet-4-5 *> $output
$code = $LASTEXITCODE

$handoff = Join-Path $root "workspace\日程规划\$JobDir\接力\交接.md"
if (Test-Path -LiteralPath $handoff) {
    $first = (Get-Content -LiteralPath $handoff -TotalCount 1 -Encoding UTF8)
    if ($first -match '状态[:：]\s*完成') { exit 0 }
}
exit $code
