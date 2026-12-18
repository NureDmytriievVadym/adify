# ADY-046-T3 — Local uptime monitoring

The first stage runs Prometheus, Grafana and Blackbox Exporter alongside an
existing HTTPS Adify deployment. Only Blackbox Exporter joins the existing
Compose edge network. Grafana and Prometheus communicate on an internal
monitoring network. Grafana binds to Windows loopback. Prometheus and the
exporter have no published ports, and Caddy has no monitoring routes.

Every 60 seconds Prometheus asks Blackbox Exporter to reach two routes on
the existing Caddy HTTPS listener. The frontend must return a 2xx response
at `/`. The backend must return a 2xx response with `"status":"ok"` at
`/api/v1/health`. The probe connects to Caddy over the Compose edge network
with the configured site hostname for HTTP Host and TLS SNI. This covers
TLS and Caddy routing inside the deployment. External reachability, database
readiness and other dependencies need separate checks.
[Prometheus multi-target exporter guide](https://prometheus.io/docs/guides/multi-target-exporter/)

Grafana provisions Prometheus as the default data source. Prometheus retains
up to 90 days of samples. Separate named volumes persist Prometheus data and
Grafana state across container restarts. The three stage 1 container memory
limits total 512 MiB.

## Start and sign in

Run from the repository root in Windows PowerShell. Select the edge network
and the site hostname and HTTPS listener port of the running deployment.
The example assumes the default `adify-tls` project and Caddy's local CA.
For a public certificate, set the CA file to an appropriate trusted PEM bundle.
Keep the password file private. The example path is ignored by Git, and the
file is used to initialize the Grafana administrator on first startup.

```powershell
$env:ADIFY_MONITORING_EDGE_NETWORK = 'adify-tls_edge'
$env:ADIFY_MONITORING_SITE_HOST = 'localhost'
$env:ADIFY_MONITORING_HTTPS_PORT = '443'
$env:ADIFY_MONITORING_CA_FILE = Join-Path (Get-Location).Path '.env.monitoring-ca.pem'
docker cp adify-tls-caddy-1:/data/caddy/pki/authorities/local/root.crt $env:ADIFY_MONITORING_CA_FILE
$env:ADIFY_GRAFANA_ADMIN_PASSWORD_FILE = Join-Path (Get-Location).Path '.env.grafana-admin-password'
if (!(Test-Path -LiteralPath $env:ADIFY_GRAFANA_ADMIN_PASSWORD_FILE)) {
    $password = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllText(
        $env:ADIFY_GRAFANA_ADMIN_PASSWORD_FILE,
        $password,
        [Text.UTF8Encoding]::new($false)
    )
    Remove-Variable password
}
docker compose -f deploy/compose.monitoring.yml config --quiet
docker compose -f deploy/compose.monitoring.yml up -d
```

Open **http://127.0.0.1:13000** and sign in as `admin` with the password
from the local file. Set `ADIFY_GRAFANA_PORT` to change the host port.
If you change the password in Grafana later, the saved administrator account
in the Grafana volume takes precedence over the startup secret. See
[Grafana Docker secret configuration](https://grafana.com/docs/grafana/latest/setup-grafana/configure-docker/).

## Verify and stop

In Grafana Explore, select **Prometheus** and run the following after the
first scrape. Expect one series per component, each with value `1`.
`probe_http_status_code{job="adify-uptime"}` reports the HTTP status.

```promql
probe_success{job="adify-uptime",hostname=~".+"}
```

Stop monitoring when you need to release host memory. Use the same
environment variables as for startup. The Adify deployment continues
running and monitoring data stays in its named volumes.

```powershell
docker compose -f deploy/compose.monitoring.yml stop
```

## Stage 1 verification

On the existing `adify-tls-check_edge` network, Caddy listened on HTTPS port 5173. Prometheus configuration passed `promtool check config`. The Grafana
data source API returned HTTP 401 without credentials. An authenticated query
through Grafana returned HTTP 200 and `probe_success = 1` for both components.
The last two samples were 59.994 s apart for frontend and 59.995 s for backend.
The three monitoring containers used about 147 MiB of memory in one Docker
stats sample. Both named data volumes were present.

## Stage 2 dashboard

Open [Adify — System Monitoring](http://127.0.0.1:13000/d/adify-system-monitoring/adify-system-monitoring).
Grafana provisions the dashboard JSON from `deploy/monitoring/dashboards`.
Panels cover HTTPS uptime over the selected range, dependency status,
backend request totals, rates, p50/p95/p99 and 5xx share, container CPU/RAM,
filesystem usage, and the age of the last published PostgreSQL backup.
Uptime uses observed probe samples. Missing samples do not establish a
monthly availability result.

The deployed single-worker backend writes HTTP counters and a fixed-bucket
latency histogram to a private temporary file. The counters use only status
class labels and exclude WebSocket traffic. The local Python sampler reads
the histogram and Docker stats, queries PostgreSQL with `SELECT 1`, sends
Redis `PING`, and checks the local SeaweedFS master health endpoint. It
validates a Socket.IO Engine.IO WebSocket upgrade via Caddy with certificate
verification. This is a WSS transport check. Chat authorization and message
delivery are verified separately. The backup timestamp comes from the newest
published directory containing the dump and checksum. The age check uses
24 hours and leaves archive revalidation to the recovery procedures.

The sampler writes a private atomic textfile snapshot. Node Exporter serves
it internally with its other collectors disabled. The exporter has no
Docker socket mount or published port. Grafana shows **Unknown** when a
dependency has no observations or the sampler snapshot exceeds 150 seconds.
[Prometheus textfile collector](https://github.com/prometheus/node_exporter#textfile-collector)

Start from the repository root with the stage 1 environment settings.
Deploy the updated backend with its existing Compose configuration to enable
its HTTP snapshot. To upgrade a running stage 1 monitor:

```powershell
$env:ADIFY_MONITORING_METRICS_DIR = Join-Path (Get-Location).Path 'test-results/adify-monitoring'
New-Item -ItemType Directory -Force $env:ADIFY_MONITORING_METRICS_DIR | Out-Null
docker compose -f deploy/compose.monitoring.yml up -d --no-deps grafana textfile
docker compose -f deploy/compose.monitoring.yml exec -T prometheus promtool check config /etc/prometheus/prometheus.yml
docker compose -f deploy/compose.monitoring.yml kill --signal HUP prometheus
python deploy/monitoring/collect.py --project adify-tls --origin https://localhost --ca $env:ADIFY_MONITORING_CA_FILE --output $env:ADIFY_MONITORING_METRICS_DIR
```

Set `--project` and `--origin` to match the running deployment. For
`adify-tls-check`, use `--origin https://localhost:5173`. Use the local
SeaweedFS integration. Stop the foreground sampler with Ctrl+C before
stopping the monitoring containers.

On Windows, use Task Scheduler for a sampler that survives terminal and
IDE sessions. Stop any foreground sampler for the same metrics directory
first. Register and start the task as the Windows user running Docker Desktop:

```powershell
& ./deploy/monitoring/start-collector-task.ps1 -Project adify-tls-check -Origin https://localhost:5173 -Ca .env.monitoring-ca.pem -OutputDirectory test-results/adify-monitoring -Python ./.venv/Scripts/python.exe
```

The task uses console-free `pythonw.exe` while that user is signed in.
It starts at logon and has a minute trigger that starts a new supervisor
if the previous instance exited. Concurrent triggers are ignored. Check it with
`Get-ScheduledTaskInfo -TaskName 'Adify Collector (adify-tls-check)'`.
To stop the sampler without stopping Grafana, disable the task with
`Disable-ScheduledTask -TaskName 'Adify Collector (adify-tls-check)'`, then
stop it with `Stop-ScheduledTask -TaskName 'Adify Collector (adify-tls-check)'`.
Re-run the installer to enable and start it again.

The supervisor starts a new worker after exit and terminates a worker that
goes 125 seconds without publishing. The worker exits if the supervisor's
pipe closes, and output locks prevent two publishers using the same
directory. Check bounded `supervisor.log` and `collector.log` files in
that directory. A transient Windows lock is retried without refreshing
the previous timestamp. A failed write leaves the previous snapshot and
the next cycle tries again. Docker CLI calls have a six-second timeout
and the WSS handshake read has a four-second deadline.

On other systems, a user service or process manager can invoke
`python deploy/monitoring/supervise.py` with the same project, origin, CA
and output arguments as the sampler. This keeps the existing read-only
Compose mount and keeps Docker CLI access on the host.

### Stage 2 verification

The provisioned dashboard rendered in Edge after sign-in. PostgreSQL, Redis,
SeaweedFS and Socket.IO/WSS each returned a successful observation. Grafana
displayed live HTTP counters, latency percentiles, 11 container memory series
and three filesystem series. The latest published backup observed after
resuming was 2026-12-17 01:34:21 UTC and met the 24-hour age criterion.

| Monitoring process | Sampled memory |
| ------------------ | -------------: |
| Grafana            |      159.7 MiB |
| Prometheus         |      35.45 MiB |
| Blackbox Exporter  |       8.07 MiB |
| Textfile exporter  |       3.53 MiB |
| Windows sampler    |       25.9 MiB |

The four monitoring containers used about 207 MiB in this sample. The Windows
sampler added about 26 MiB of working-set memory.

The existing Prometheus reloaded its configuration and Blackbox Exporter
stayed running. Grafana was recreated once to mount dashboard provisioning,
retaining its volume. Only the backend was rebuilt for HTTP instrumentation.
Redis and SeaweedFS were started from their existing containers.

## Cloudflare R2 availability

The sampler defaults to **Disabled** for R2. SeaweedFS retains its own
probe for local and legacy files. To monitor R2 in production, run one
sampler for the deployed project and add the two flags to the existing
collector command:

```powershell
python deploy/monitoring/collect.py --project adify-tls --origin https://localhost --ca $env:ADIFY_MONITORING_CA_FILE --output $env:ADIFY_MONITORING_METRICS_DIR --r2-enabled --r2-interval 60
```

Set the project, HTTPS listener, CA and metrics directory for the deployment.
The interval is configurable from 15 to 60 seconds. The production example
uses 60 seconds under NFR-AVA-002.

The sampler calls `docker exec` on the existing backend. A single signed
`HeadBucket` uses the backend's primary R2 endpoint, bucket and credentials,
with no SDK retries. The probe checks metadata and never transfers objects.
Its export contains numeric observations only. See the
[Cloudflare R2 S3 compatibility reference](https://developers.cloudflare.com/r2/api/s3/api/).

- **Up** means the metadata check succeeded.
- **Down** means the metadata request failed.
- **Unknown** means the backend configuration or probe produced no usable
  result, or the latest observation is at least 150 seconds old.
- **Disabled** means the sampler was started without `--r2-enabled`.

The sampler counts distinct failed requests. A successful or unusable
observation resets the streak. Prometheus reads the local R2 metrics every
10 seconds and fires `AdifyR2Unavailable` after the third consecutive
failure. The scrape itself makes no request to R2. The existing
Alertmanager route sends firing and resolved notifications. Check the
current panel state when handling a resolution, since removing the probe
or losing observations can also clear an availability alert.

For a bounded check against a personal account, pause the regular sampler
and run one invocation with `--once --r2-enabled`. Inspect the result in
Grafana, then restart the regular sampler with the R2 flag omitted. The
two samplers use the same output directory and must run serially.

## Stage 3 incidents and retention

The dashboard shows confirmed alerts in **Active incidents**. Probes still run
every 60 seconds. Prometheus evaluates every five seconds and confirms an
unavailable endpoint, dependency or scrape after three failed samples in the
last three minutes with no success in that window. A 15-second hold keeps
the alert stable across small scrape timing variations. One successful
sample clears the outage rule after that hold. Persistent risks for API p95, 5xx, CPU, RAM, disk and stale
backup use a two-minute hold. API warnings use p95 ≥ 2 s and 5xx share ≥ 1%
over five-minute rates. Resource warning levels are 90% of one logical CPU,
90% of the container memory limit, under 768 MiB of available Windows memory,
or at least 95% filesystem usage. The backup age limit is 24 hours.

Alertmanager groups by alert, component and instance. It waits 10 seconds
before the first notification and sends a recovery notification. The
repository configuration delivers only to Mailpit. Alertmanager has no
host port. For production, set `ADIFY_ALERTMANAGER_CONFIG_FILE` to a private
configuration with the designated maintainer's receiver, authenticated
transport and approved network access. Keep transport credentials in
private files. Validate notification delivery with the production receiver
before relying on the five-minute notification target.
[Alertmanager configuration](https://prometheus.io/docs/alerting/latest/configuration/)

### Start, stop and access

Use the stage 1 environment settings and stage 2 sampler command. With the
existing local Mailpit container, connect it to the monitoring network once.
Keep any Mailpit web port on loopback. Use the actual container name for your
deployment. The following example uses the existing local verification stack.

```powershell
docker compose -f deploy/compose.monitoring.yml up -d
docker start adify-tls-check-mailpit-1
docker network connect --alias mailpit adify-monitoring_monitoring adify-tls-check-mailpit-1
```

If Mailpit is already attached, omit `docker network connect`. Sign in at the
[Grafana dashboard](http://127.0.0.1:13000/d/adify-system-monitoring).
In the verification stack, Mailpit listens at `http://127.0.0.1:19826`.
Stop the sampler with Ctrl+C and stop monitoring with
`docker compose -f deploy/compose.monitoring.yml stop`. Named volumes and
the journal directory persist. The monitoring command leaves the Adify
project and its separate Mailpit container running.

### Incident and maintenance procedure

When an alert fires, acknowledge it and record the confirmation and delivery
timestamps from Prometheus and the receiver, the affected service, and the
owner. Inspect the status panel and correlated HTTP and resource metrics.
After remediation, confirm a successful probe and record the recovery sample
and notification timestamps. If a message has not arrived within five minutes,
check the receiver and escalate through the designated operational channel.

Announce planned work to the designated recipients at least 24 hours before
the actual start. Include the UTC maintenance window, affected functionality
and contact. Maintain the record of announcement and start times. Keep probes
running through maintenance, and include failed or missing UTC minute slots
in monthly downtime. Dashboard uptime over the selected period shows recorded
probe results. Monthly acceptance also counts missing slots as unavailable.

### Storage and privacy

Prometheus uses the persistent TSDB volume with 90-day time retention.
Alertmanager stores its notification state in a separate named volume.
The sampler keeps a bounded daily operational journal in
`test-results/adify-monitoring/operations` by default. It records one
allowlisted observation per UTC minute, with dependency states, backend
HTTP status class counts and backup state. It retains the current UTC day
and the prior 30 calendar days. Per-minute deduplication and the fixed
schema bound disk usage without shortening that window. Disk pressure is
visible in Grafana and triggers an alert.

The journal accepts only fixed metric names and numeric values. It never
copies raw application or container logs, request paths, headers, payloads
or signed links. Administrative audit retention and access continue to
follow the SRS independently. A short local retention test verifies the
cutoff logic. Actual 90-day history and 30-day log retention remain to be
verified over the full periods.

### Stage 3 verification

The isolated canary stopped at 01:51:48 UTC on 17 December 2026.
The next three probes failed. Prometheus confirmed the incident at
01:54:49 UTC, 180.84 seconds after the stop and 1.61 seconds after the third
failed probe. Edge displayed the active incident in Grafana. Mailpit received
the firing notice 14.99 seconds after confirmation. The first successful
recovery probe was at 01:55:47 UTC, and Mailpit received the recovery notice
46.62 seconds after that probe.

Prometheus returned pre-restart samples after recreation on the same volume.
The operational journal also preserved its previous records across a sampler
restart. The 30-day boundary, per-minute deduplication and omission of
synthetic secrets passed targeted checks. Unauthenticated Grafana datasource
and dashboard requests returned HTTP 401.

| Runtime group              | Sampled RAM |
| -------------------------- | ----------: |
| Five monitoring containers |     305 MiB |
| Windows sampler            |    25.3 MiB |
| Existing local Mailpit     |      26 MiB |

The monitoring stack remains running. The canary container and discovery
entry were removed. Production checks still need external availability,
the operational receiver and network path, the 24-hour notice procedure,
and actual monthly uptime and retention evidence.
