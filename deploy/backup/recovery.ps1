# Sourced by drill.ps1 after the existing database-only checks.
Invoke-DrillCompose up -d --no-deps caddy object-store
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    & docker @compose exec -T caddy test -s /data/caddy/pki/authorities/local/root.crt | Out-Null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 1
}
Invoke-DrillCompose cp caddy:/data/caddy/pki/authorities/local/root.crt (Join-Path $trust.FullName 'root.crt')
$caddy = Invoke-DrillCompose ps -q caddy
$env:DRILL_PROXY_IP = docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $caddy
if ($LASTEXITCODE -ne 0 -or $env:DRILL_PROXY_IP -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'Caddy has no isolated proxy IP.' }
Invoke-DrillCompose up -d --no-deps --wait --wait-timeout 90 backend
Invoke-DrillCompose up -d --no-deps mono-mock

for ($attempt = 0; $attempt -lt 30; $attempt++) {
    & docker @compose exec -T backend python /drill-code/recovery_app.py ready object-store
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep -Seconds 2
}
if ($LASTEXITCODE -ne 0) { throw 'The source SeaweedFS bucket did not become ready.' }

$point = Invoke-DrillCompose exec -T backend python /drill-code/recovery_app.py prepare
$expected = Invoke-DrillSql adify $snapshot
$artifact = Invoke-DrillCompose exec -T backup bash /usr/local/bin/adify-backup backup
if ($artifact -notmatch '^adify-[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9]{8}$') { throw 'No paired snapshot was published.' }
Invoke-DrillCompose exec -T backend python /drill-code/recovery_app.py late

$loss = [DateTimeOffset]::UtcNow
$timer = [Diagnostics.Stopwatch]::StartNew()
Invoke-DrillCompose stop backend object-store
Invoke-DrillCompose exec -T backup bash /usr/local/bin/adify-backup restore $artifact adify_recovery_e2e
$actual = Invoke-DrillSql adify_recovery_e2e $snapshot
if ($expected -cne $actual) { throw 'Recovered database contents or links differ from the paired snapshot.' }

Invoke-DrillCompose up -d --no-deps recovery-store
Invoke-DrillCompose run --rm --no-deps backend python /drill-code/recovery_app.py restore
Invoke-DrillCompose exec -T -e DRILL_STORAGE_UPSTREAM=recovery-store:8333 caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile

$env:DRILL_DATABASE = 'adify_recovery_e2e'
try {
    Invoke-DrillCompose up -d --no-deps --wait --wait-timeout 90 backend
    $verified = Invoke-DrillCompose exec -T backend python /drill-code/recovery_app.py verify
    $timer.Stop()
} finally {
    Remove-Item Env:DRILL_DATABASE -ErrorAction SilentlyContinue
}

$pointSeconds = [double]::Parse($point, [Globalization.CultureInfo]::InvariantCulture)
$rpo = [Math]::Round(($loss.ToUnixTimeMilliseconds() / 1000.0) - $pointSeconds, 3)
$rto = [Math]::Round($timer.Elapsed.TotalSeconds, 3)
if ($rpo -lt 0 -or $rpo -gt 86400 -or $rto -gt 3600) { throw 'The isolated drill exceeded the recovery targets.' }

$result = [ordered]@{
    project = $project
    loss_utc = $loss.ToString('o')
    archive = $artifact
    rpo_seconds = $rpo
    rto_seconds = $rto
    recovered = ($actual | ConvertFrom-Json | Select-Object accounts, orders, payments, messages, attachments, foreign_keys, revision)
    verified = ($verified | ConvertFrom-Json)
    provider_payout_transfers = 'NOT RUN - not implemented by the current Mono mock or application'
}
$result | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 -LiteralPath (Join-Path $archive.FullName 'result.json')
$result | ConvertTo-Json -Depth 5
