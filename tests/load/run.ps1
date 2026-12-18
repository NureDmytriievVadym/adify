param(
    [Parameter(Mandatory)][ValidateSet('smoke','local','peak','acceptance','orders','accelerated','local-short')]
    [string]$Profile,
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9-]+$')][string]$Project,
    [Parameter(Mandatory)][ValidatePattern('^https://localhost:[0-9]+$')][string]$Origin,
    [Parameter(Mandatory)][string]$Fixtures,
    [Parameter(Mandatory)][ValidatePattern('^[0-9]{5}$')][string]$RunId,
    [string]$MonoOrigin,
    [string]$StoreOrigin,
    [switch]$PreRelease
)

$ErrorActionPreference = 'Stop'
if ($env:ADIFY_LOAD_ISOLATED -ne 'yes' -or !$env:ADIFY_LOAD_PASSWORD) {
    throw 'Use a dedicated synthetic deployment and provide the ephemeral fixture password.'
}
if ($env:K6_HTTP_DEBUG -or $env:K6_INSECURE_SKIP_TLS_VERIFY -or $env:K6_OUT) {
    throw 'Clear debugging, external output and TLS bypass settings before running.'
}

$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$out = Join-Path $repo "test-results/ady-046-t2/$RunId-$Profile"
New-Item -ItemType Directory -Path $out | Out-Null
$backend = "$Project-backend-1"
$caddy = "$Project-caddy-1"
$postgres = "$Project-postgres-1"
foreach ($container in @($backend, $caddy, $postgres)) {
    $running = docker inspect --format '{{.State.Running}}' $container
    if ($LASTEXITCODE -ne 0 -or $running -ne 'true') { throw 'Dedicated Compose containers are unavailable.' }
}
# Check the effective backend configuration without printing credentials or endpoints.
$guard = @"
import os
from urllib.parse import urlsplit
mono = urlsplit(os.getenv('ADIFY_MONO_API_URL', '')).hostname
storage = urlsplit(os.getenv('ADIFY_R2_ENDPOINT_URL', '')).hostname
legacy = os.getenv('ADIFY_R2_LEGACY_ENDPOINT_URL')
assert not os.getenv('ADIFY_MONO_TOKEN') or mono in {'mono-mock', 'mono.localhost'}
assert not legacy and storage in {None, 'object-store', 'storage.localhost', 'seaweedfs.localhost'}
assert not os.getenv('ADIFY_SMTP_USERNAME') and not os.getenv('ADIFY_SMTP_PASSWORD')
"@
docker exec $backend python -c $guard
if ($LASTEXITCODE -ne 0) { throw 'Backend integration safety check failed.' }
if ($MonoOrigin) {
    $monoCommand = docker inspect --format '{{json .Config.Cmd}}' "$Project-mono-mock-1"
    if ($LASTEXITCODE -ne 0 -or $monoCommand -notmatch 'adify_api\.dev\.mono_mock:app') {
        throw 'Local Mono mock is unavailable.'
    }
}
if ($StoreOrigin) {
    $storeImage = docker inspect --format '{{.Config.Image}}' "$Project-object-store-1"
    if ($LASTEXITCODE -ne 0 -or $storeImage -notmatch '^chrislusf/seaweedfs:') { throw 'Local SeaweedFS is unavailable.' }
}

Copy-Item -LiteralPath $Fixtures -Destination (Join-Path $out 'fixtures.json')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'suite.js'),(Join-Path $PSScriptRoot 'report.js') -Destination $out
if ($StoreOrigin) {
    python (Join-Path $PSScriptRoot 'payloads.py') $out
    if ($LASTEXITCODE -ne 0) { throw 'Synthetic payload generation failed.' }
}
docker cp "${caddy}:/data/caddy/pki/authorities/local/root.crt" (Join-Path $out 'root.crt')
if ($LASTEXITCODE -ne 0) { throw 'Caddy test CA is unavailable.' }

$machine = Get-CimInstance Win32_ComputerSystem
$engine = docker info --format '{{.NCPU}} {{.MemTotal}} {{.ServerVersion}}'
[ordered]@{
    profile = $Profile
    startedUtc = [DateTime]::UtcNow.ToString('o')
    commit = git -C $repo rev-parse HEAD
    composeProject = $Project
    origin = $Origin
    hostLogicalCpus = $machine.NumberOfLogicalProcessors
    hostRamBytes = $machine.TotalPhysicalMemory
    dockerCpuRamVersion = $engine
    generator = 'grafana/k6:1.6.1, shares host with application'
    fileBackend = $(if ($StoreOrigin) { 'SeaweedFS' } else { 'disabled' })
    paymentBackend = $(if ($MonoOrigin) { 'Mono mock' } else { 'disabled' })
} | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $out 'environment.json')

$resourceLog = Join-Path $out 'resources.log'
$generator = "$Project-k6-$RunId"
$sampler = Start-Job -ArgumentList $Project,$resourceLog,$generator -ScriptBlock {
    param($prefix,$path,$generatorName)
    $pressure = 0
    $pgFailures = 0
    while ($true) {
        Add-Content $path ([DateTime]::UtcNow.ToString('o'))
        $freeHostKiB = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory
        $hostCpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
        $vmMemory = docker exec "$prefix-postgres-1" awk '/^MemAvailable:/ {print $2}' /proc/meminfo
        Add-Content $path "host_free_kib=$freeHostKiB host_cpu_pct=$hostCpu vm_free_kib=$vmMemory"
        $containers = @(docker ps --filter "name=^/$prefix-" --format '{{.Names}}')
        if ($containers.Count -gt 0) {
            docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' @containers |
                Add-Content $path
        }
        $ready = docker exec "$prefix-postgres-1" pg_isready -U adify -d adify
        $pgFailures = if ($LASTEXITCODE) { $pgFailures + 1 } else { 0 }
        Add-Content $path $ready
        docker exec "$prefix-postgres-1" psql -U adify -d adify -Atqc "select state, count(*) from pg_stat_activity where datname = current_database() group by state order by state" |
            Add-Content $path
        $lowMemory = ($freeHostKiB -and $freeHostKiB -lt 786432) -or
            ($vmMemory -match '^\d+$' -and [int64]$vmMemory -lt 786432)
        $pressure = if ($lowMemory) { $pressure + 1 } else { 0 }
        if (($pressure -ge 2 -or $pgFailures -ge 3) -and $containers -contains $generatorName) {
            Add-Content $path "STOP: memory pressure samples=$pressure, PostgreSQL readiness failures=$pgFailures"
            docker stop -t 20 $generatorName | Out-Null
            break
        }
        Start-Sleep -Seconds 10
    }
}

try {
    $environment = if ($PreRelease) { 'pre-release' } else { 'local' }
    docker run --rm --name $generator --memory 3g --network "container:$caddy" --user 0:0 --mount "type=bind,source=$out,target=/work" -w /work `
        -e ADIFY_LOAD_PASSWORD -e ADIFY_LOAD_ISOLATED -e "LOAD_ORIGIN=$Origin" -e "LOAD_PROFILE=$Profile" `
        -e "LOAD_RUN_ID=$RunId" -e "LOAD_ENVIRONMENT=$environment" -e "LOAD_MONO_ORIGIN=$MonoOrigin" `
        -e "LOAD_STORE_ORIGIN=$StoreOrigin" -e LOAD_MONO_VERIFIED=yes -e LOAD_STORE_VERIFIED=yes `
        -e GOMEMLIMIT=900MiB -e GOGC=50 -e SSL_CERT_FILE=/work/root.crt `
        grafana/k6:1.6.1 --log-output=none run --quiet /work/suite.js
    $code = $LASTEXITCODE
} finally {
    Stop-Job $sampler
    Remove-Job $sampler
}
if ($code -ne 0 -and !(Test-Path (Join-Path $out 'order-evidence.json'))) {
    throw "k6 exited with code $code. Check the diagnostics."
}

$orderEvidence = Get-Content (Join-Path $out 'order-evidence.json') -Raw | ConvertFrom-Json
$persisted = docker exec $postgres psql -U adify -d adify -Atqc "select count(*), count(distinct details) from orders where details like 'ADY046 $RunId order %'"
if ($LASTEXITCODE -ne 0 -or $persisted -notmatch '^([0-9]+)\|([0-9]+)$') { throw 'Order reconciliation query failed.' }
$total = [int]$Matches[1]
$unique = [int]$Matches[2]
$reconciled = $total -eq $unique -and $unique -eq $orderEvidence.totalOrders
$reportPath = Join-Path $out 'report.md'
$report = Get-Content $reportPath -Raw -Encoding utf8
if ($code -eq 0 -and $orderEvidence.eligible) {
    $daily = if ($reconciled -and $unique -ge 1000 -and $orderEvidence.requestsPassed) { 'PASS' } else { 'FAIL' }
    $report = $report.Replace('| At least 1,000 distinct orders in 24 h | NOT RUN |', "| At least 1,000 distinct orders in 24 h | $daily |")
}
$report += "`n- Persisted orders: $total ($unique distinct operation markers).`n"
if ($code -ne 0) {
    $report += "- Incomplete run. k6 exit code: $code. Check resources.log for the stop condition.`n"
}
if ($Profile -eq 'accelerated') {
    $accelerated = if ($reconciled -and $unique -eq 1000) { 'PASS' } else { 'FAIL' }
    $report += "- Accelerated local order check: $accelerated.`n"
}
Set-Content -LiteralPath $reportPath -Value $report -Encoding utf8
Write-Output $reportPath
if ($code -ne 0) { throw "k6 exited with code $code. Partial results were preserved." }
if ($Profile -eq 'smoke' -and !$orderEvidence.smokePassed) {
    throw 'Smoke diagnostics failed. See the generated report.'
}
