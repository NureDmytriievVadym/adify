param([switch]$EndToEnd)

$ErrorActionPreference = 'Stop'

$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$project = 'adify-restore-drill-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$workspace = Join-Path ([IO.Path]::GetTempPath()) $project
New-Item -ItemType Directory -Path $workspace | Out-Null
if ($env:OS -ne 'Windows_NT') {
    chmod 700 $workspace
    if ($LASTEXITCODE -ne 0) { throw 'Could not protect the drill directory.' }
}
$envFile = Join-Path $workspace 'drill.env'
$overrideFile = Join-Path $workspace 'drill.compose.yml'
@'
networks:
  edge:
    ipam: !reset null
'@ | Set-Content -LiteralPath $overrideFile -Encoding ascii
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $bytes = New-Object byte[] 32
    $rng.GetBytes($bytes)
    $jwt = [BitConverter]::ToString($bytes).Replace('-', '')
    $rng.GetBytes($bytes)
    $databasePassword = [BitConverter]::ToString($bytes).Replace('-', '')
}
finally {
    $rng.Dispose()
}
@(
    "ADIFY_JWT_SECRET=$jwt"
    "POSTGRES_PASSWORD=$databasePassword"
    'ADIFY_BACKUP_TIME_UTC=00:00'
) | Set-Content -LiteralPath $envFile -Encoding ascii
$compose = @('compose', '--env-file', $envFile, '-p', $project, '-f', (Join-Path $root 'deploy/compose.yml'), '-f', $overrideFile)
if ($EndToEnd) {
    $trust = New-Item -ItemType Directory -Path (Join-Path $workspace 'trust')
    $archive = New-Item -ItemType Directory -Path (Join-Path $workspace 'files')
    @(
        "DRILL_TRUST=$($trust.FullName.Replace('\', '/'))"
        "DRILL_ARCHIVE=$($archive.FullName.Replace('\', '/'))"
        "DRILL_S3_KEY=$jwt"
        "DRILL_S3_SECRET=$databasePassword"
    ) | Add-Content -LiteralPath $envFile -Encoding ascii
    $compose[($compose.Length - 1)] = Join-Path $PSScriptRoot 'recovery.compose.yml'
}

function Invoke-DrillCompose {
    & docker @compose @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose step failed (exit $LASTEXITCODE)." }
}

function Expect-DrillFailure {
    & docker @compose @args | Out-Null
    if ($LASTEXITCODE -ne 1) { throw "Expected the backup tool to refuse (exit 1), got $LASTEXITCODE." }
}

function Invoke-DrillSql($Database, $Sql) {
    $Sql | & docker @compose exec -T postgres psql -X -qAt -v ON_ERROR_STOP=1 -U adify -d $Database
    if ($LASTEXITCODE -ne 0) { throw "Drill SQL failed (exit $LASTEXITCODE)." }
}

try {
Write-Host "Drill project: $project"
Write-Host "Temporary test environment: $envFile"
Write-Host "Test override: $($compose[-1])"
Invoke-DrillCompose config --quiet
Invoke-DrillCompose build backup
Invoke-DrillCompose up -d --build --wait --wait-timeout 120 backend
Invoke-DrillCompose exec -T -e ADIFY_ALLOW_SEED=true backend python -m adify_api.seed | Out-Null

# Exercise the migrated application schema without making a Mono request.
Invoke-DrillSql adify @'
INSERT INTO payments (id, order_id, invoice_id, page_url, amount, status)
SELECT gen_random_uuid(), id, 'drill-invoice', 'https://example.invalid/drill', price, 'success'
FROM orders ORDER BY id LIMIT 1;
INSERT INTO chat_messages (id, chat_id, author_id, text)
SELECT gen_random_uuid(), id, customer_id, 'Synthetic restore drill message'
FROM chats ORDER BY id LIMIT 1;
INSERT INTO chat_message_attachments (id, message_id, filename, content_type, size, position, payload)
SELECT gen_random_uuid(), id, 'drill.txt', 'text/plain', 5, 0, convert_to('drill', 'UTF8')
FROM chat_messages ORDER BY id LIMIT 1;
'@

$snapshot = @'
SELECT jsonb_build_object(
  'accounts', (SELECT count(*) FROM accounts),
  'orders', (SELECT count(*) FROM orders),
  'payments', (SELECT count(*) FROM payments),
  'messages', (SELECT count(*) FROM chat_messages),
  'attachments', (SELECT count(*) FROM chat_message_attachments),
  'orders_linked', (SELECT count(*) FROM orders o
    JOIN accounts c ON c.id=o.customer_id JOIN accounts p ON p.id=o.provider_id),
  'payments_linked', (SELECT count(*) FROM payments p JOIN orders o ON o.id=p.order_id),
  'messages_linked', (SELECT count(*) FROM chat_messages m
    JOIN chats h ON h.id=m.chat_id JOIN accounts a ON a.id=m.author_id
    WHERE a.id IN (h.customer_id,h.provider_id)),
  'attachments_linked', (SELECT count(*) FROM chat_message_attachments f
    JOIN chat_messages m ON f.message_id=m.id),
  'foreign_keys', (SELECT count(*) FROM pg_constraint WHERE contype='f' AND convalidated),
  'revision', (SELECT version_num FROM alembic_version),
  'content_digest', md5(concat(
    (SELECT jsonb_agg(a ORDER BY id) FROM accounts a),
    (SELECT jsonb_agg(o ORDER BY id) FROM orders o),
    (SELECT jsonb_agg(p ORDER BY id) FROM payments p),
    (SELECT jsonb_agg(h ORDER BY id) FROM chats h),
    (SELECT jsonb_agg(m ORDER BY id) FROM chat_messages m),
    (SELECT jsonb_agg(f ORDER BY id) FROM chat_message_attachments f)
  ))
);
'@
$source = Invoke-DrillSql adify $snapshot
$counts = $source | ConvertFrom-Json
foreach ($table in @('accounts', 'orders', 'payments', 'messages', 'attachments', 'foreign_keys')) {
    if ($counts.$table -lt 1) { throw "The drill fixture has no $table." }
}
foreach ($table in @('orders', 'payments', 'messages', 'attachments')) {
    if ($counts.$table -ne $counts.("${table}_linked")) { throw "Unlinked rows in $table." }
}

$manual = Invoke-DrillCompose run --rm --no-deps backup backup
if ($manual -notmatch '^adify-[0-9]{8}T[0-9]{6}Z-[a-zA-Z0-9]{8}$') { throw 'No published manual backup.' }
Expect-DrillFailure run --rm --no-deps -e PGDATABASE=missing_drill_source backup backup
$published = @(Invoke-DrillCompose run --rm --no-deps backup list)
if ($published.Count -ne 1 -or $published[0] -ne $manual) { throw 'A failed dump was published.' }

# Put copies just inside and outside retention. Add a damaged copy and
# an abandoned staging directory.
$keep = 'adify-20000101T000000Z-keep0001'
$expire = 'adify-20000101T000000Z-expire01'
$corrupt = 'adify-20000101T000000Z-corrupt1'
$prepare = (@(
    'set -eu; cd /backups'
    'test 700 = $(stat -c %a {0})'
    'test 600 = $(stat -c %a {0}/database.dump)'
    'test 600 = $(stat -c %a {0}/sha256)'
    'mv {0} {1}; cp -a {1} {2}; cp -a {1} {3}'
    'touch -d ''-167 hours'' {1}; touch -d ''-169 hours'' {2}'
    'truncate -s 64 {3}/database.dump; mkdir .incoming.abandon1'
) -join '; ') -f $manual, $keep, $expire, $corrupt
Invoke-DrillCompose run --rm --no-deps --entrypoint bash backup -c $prepare
Expect-DrillFailure run --rm --no-deps backup restore $corrupt failed_drill_restore
$absent = Invoke-DrillSql adify "SELECT count(*) FROM pg_database WHERE datname='failed_drill_restore';"
if ($absent -ne '0') { throw 'An invalid dump caused a database to be created.' }

Invoke-DrillCompose up -d --wait --wait-timeout 120 backup
$scheduled = $null
for ($attempt = 0; $attempt -lt 30 -and -not $scheduled; $attempt++) {
    $scheduled = Invoke-DrillCompose exec -T backup bash /usr/local/bin/adify-backup list |
        Where-Object { $_ -ne $keep }
    if (-not $scheduled) { Start-Sleep -Seconds 2 }
}
if (@($scheduled).Count -ne 1 -or -not $scheduled) { throw 'The daily scheduler did not publish one valid backup.' }
Invoke-DrillCompose exec -T backup bash -c "test -d /backups/$keep && test ! -e /backups/$expire && test ! -e /backups/.incoming.abandon1"

Invoke-DrillCompose exec -T backup bash /usr/local/bin/adify-backup restore $scheduled adify_restored
Expect-DrillFailure exec -T backup bash /usr/local/bin/adify-backup restore $scheduled adify_restored
$restored = Invoke-DrillSql adify_restored $snapshot
if ($source -cne $restored) { throw 'Restored contents or relations differ from the fixture.' }

Write-Host "PASS: daily and manual backup, retention, failed and corrupt backups, restore into a fresh database."
Write-Host "Restored $($counts.accounts) accounts, $($counts.orders) orders, $($counts.payments) payments, $($counts.messages) messages, $($counts.attachments) attachments and $($counts.foreign_keys) foreign keys at revision $($counts.revision)."

if ($EndToEnd) {
    . (Join-Path $PSScriptRoot 'recovery.ps1')
}
} finally {
    if ($EndToEnd) {
        & docker @compose stop
        if ($LASTEXITCODE -ne 0) { Write-Warning "Stop the isolated project $project when finished." }
        Remove-Item Env:DRILL_PROXY_IP -ErrorAction SilentlyContinue
    }
}
