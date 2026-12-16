# ADY-046-T2 load testing

The [operational verification guide](ady-046-operational-nfr.md) defines the
SRS v1.5 criteria. The k6 suite measures HTTP and business operations through
the existing HTTPS deployment. Local runs provide diagnostics and leave
pre-release SRS verdicts **NOT RUN**.

## Prepare a dedicated database

Use a dedicated synthetic instance of the existing HTTPS Compose deployment,
with a different project name, database volume and loopback ports from other
Adify instances. The runner trusts that project's Caddy root CA. Keep TLS,
authorization and the configured malware scanner active. Reuse the existing
HTTPS integration configuration for optional Mono mock and SeaweedFS.
Never run this suite on a deployment using live Mono or Cloudflare R2.

Run the following from the repository root in Windows PowerShell. Replace
the project and port with those of your isolated instance. The fixture loader
requires an empty account table. It appends rows and never deletes data. Use
the same password for seeding and running. Keep any optional password handoff
outside Git.

```powershell
$project = 'ady046-t2-local'
$origin = 'https://localhost:18496'
$fixtureDirectory = 'test-results/ady-046-fixtures'
New-Item -ItemType Directory -Force $fixtureDirectory | Out-Null
$fixture = Join-Path $fixtureDirectory 'fixtures.json'
$env:ADIFY_LOAD_ISOLATED = 'yes'
$env:ADIFY_LOAD_PASSWORD = 'Load' + [guid]::NewGuid().ToString('N')
Get-Content -Raw -Encoding utf8 tests/load/seed.py |
    docker exec -i -e ADIFY_LOAD_ISOLATED -e ADIFY_LOAD_PASSWORD "$project-backend-1" python - |
    Set-Content -Encoding utf8 $fixture
docker pull grafana/k6:1.6.1
```

The default dataset has 250 verified synthetic accounts, 125 chats, 5,000
listings, 10,000 orders awaiting payment and 5,000 messages. The suite uses
separate signed-in sessions, rotating refresh tokens, and synthetic data made
through public endpoints during the run. Fixture counts can be overridden
with `ADIFY_LOAD_PAIRS`, `ADIFY_LOAD_LISTINGS`, `ADIFY_LOAD_ORDERS` and
`ADIFY_LOAD_MESSAGES` passed through `docker exec -e`. Record the growing
database counts when reusing fixtures for comparable runs.

## Run profiles

Use a fresh five-digit run ID for each run. The runner samples Docker CPU/RAM
and PostgreSQL readiness and connection states during each run.

```powershell
$run = @{ Project = $project; Origin = $origin; Fixtures = $fixture }
& ./tests/load/run.ps1 @run -RunId 46001 -Profile smoke
& ./tests/load/run.ps1 @run -RunId 46002 -Profile local
& ./tests/load/run.ps1 @run -RunId 46003 -Profile peak
& ./tests/load/run.ps1 @run -RunId 46004 -Profile acceptance -PreRelease
& ./tests/load/run.ps1 @run -RunId 46005 -Profile orders -PreRelease
& ./tests/load/run.ps1 @run -RunId 46006 -Profile accelerated
& ./tests/load/run.ps1 @run -RunId 46007 -Profile local-short
```

| Profile       | Workload                                                                                                       |
| ------------- | -------------------------------------------------------------------------------------------------------------- |
| `smoke`       | 1 minute at 2 active users                                                                                     |
| `local`       | Smoke, then plateaus of 25 for 3 min, 50 for 5 min and 100 for 15 min, with short ramps                        |
| `peak`        | Reach 100, hold for 5 min, hold 200 for 5 min and return to 100 for 5 min                                      |
| `acceptance`  | 100 for 60 min, 200 for 10 min, and recovery at 100 for 15 min, with separate ramps                            |
| `orders`      | 24 hours at 100 users, with 10 evenly spaced creation opportunities per user and independent DB reconciliation |
| `accelerated` | 1,000 iterations, 25 users and a 30-minute budget. Report persisted orders and duplicate markers               |
| `local-short` | Ramp to 25 over 30 seconds and hold for 3 min                                                                  |

Use `-PreRelease` only when the deployment and data are representative for
the claim being tested. The provided runner shares its Docker host with the
application. For pre-release evidence, run the suite from a separate generator
in an equivalently isolated HTTPS environment and record the runner topology,
network conditions and browser coverage. HTTP timing measures server response
through Caddy. Include browser action-to-usable-response evidence in final
acceptance. The accelerated run measures local throughput only.

### Optional integration flows

With a verified Compose Mono mock and HTTPS SeaweedFS endpoint, add
`-MonoOrigin` and `-StoreOrigin` with the loopback origins reachable from the
k6 container's shared Caddy network namespace. For an integration deployment
that routes checkout and signed downloads through the same origin:

```powershell
& ./tests/load/run.ps1 @run -RunId 46008 -Profile smoke -MonoOrigin $origin -StoreOrigin $origin
```

The backend must use the local HTTPS Mono mock for `ADIFY_MONO_API_URL` and the
mock must publish its checkout origin through `MONO_MOCK_PUBLIC_URL`. Configure
the SeaweedFS endpoint, synthetic bucket and credentials for the backend.
Set `ADIFY_R2_PUBLIC_ENDPOINT_URL` when signed downloads need a different
client-facing origin. Trust the test CA on any internal HTTPS connection.
Payment checkout is restricted
to local mock invoice URLs. The synthetic card is a standard test number.
The signed download request is restricted to the configured SeaweedFS origin.
Verify both services belong to the dedicated project and the backend
uses their local endpoints. The runner guards against a configured real
payment token or cloud storage endpoint. It never logs signed URLs or tokens.

The `local` and `peak` plateaus stagger file and chat probes among listing
owners. File size rotates across each owner's probes. Compare operations
from matching plateaus in `phase-evidence.json` and report sample counts
alongside p95. Aim for at least 100 observations per file size, direction and
validation category in each assessed plateau. Include missed or failed
delivery in the WSS and REST fallback denominators.

PNG fixtures cover 1, 5 and 10 MiB. File timing includes the upload endpoint's
validation, malware scanning and storage, and the signed download authorization
and transfer. Integrity is checked by size and SHA-256. The creative
validation metric uses the time from finishing the request upload to
receiving the result, including server queueing and response transfer.
The creative HTTP operation also reports the full request latency.
The bulk run uses SeaweedFS only.
Check Cloudflare R2 separately through a bounded integration scenario with
an explicit request budget and isolated synthetic objects.

## Read the results

Each run writes `report.md`, `environment.json` and `resources.log` under
`test-results/ady-046-t2/<run-id>-<profile>`. The report breaks down response
time, failure rate and counts per operation, with separate business latency
for file transfer, creative validation, chat delivery and search freshness.
Socket.IO/WSS and REST fallback are measured independently. The suite uses
the application's four-second REST polling interval. Missing, late or failed
deliveries count against the delivery threshold. Local diagnostics do not
establish a p95 or one-hour volume verdict for pre-release acceptance.

The runner caps the generator at 3 GiB and records Windows host CPU and
available memory, Docker VM available memory, container usage and PostgreSQL
readiness and connections. It stops its generator after two consecutive
samples below 768 MiB of available host or VM memory or three consecutive
failed PostgreSQL readiness probes. These local stopping conditions protect
the test environment; SRS thresholds remain the criteria for the results.

Use the pinned k6 image. The suite opens PNGs with k6's shared filesystem
module and reads each payload on demand. The runner sets a 900 MiB Go heap
goal and GOGC=50 to limit generator-side allocation on the shared host.

## Local baseline from this task

The [follow-up comparison](ady-046-t2-local-results.md) records the 25-user
plateau and the host memory stops that prevented the 100- and 200-user runs.

The runs used the same synthetic database, a production build behind Caddy
with one backend worker, and k6 on the same Docker host. Docker had 20 logical
CPUs and about 7.6 GiB of RAM. The short local run held 25 VUs for 3 minutes
after a 30-second ramp.

| Run                         |  Elapsed | HTTP requests | HTTP requests/s | Unexpected failures | Persisted orders |
| --------------------------- | -------: | ------------: | --------------: | ------------------: | ---------------: |
| Smoke (`46023`)             |  62.74 s |            70 |            1.12 |                  0% |                6 |
| Local short (`46024`)       | 218.16 s |         1,878 |            8.61 |                  0% |              165 |
| Integration smoke (`46026`) |  68.33 s |            87 |            1.27 |                  0% |                7 |

The short run observed 264 listing views, WSS visibility in 25/25 attempts and
REST fallback visibility in 12/12 attempts within their respective limits.
Search freshness passed its local check in 22/22 mutations. The backend reached
35.74% CPU and 116.4 MiB RAM in sampled Docker stats. PostgreSQL peaked at
10.37% CPU, 72.34 MiB RAM and six observed connections, including the probe.
PostgreSQL accepted connections at every sampled check.

The integration smoke confirmed two mock payments and validated three
creatives, with a post-upload p95 of 157.62 ms. One signed upload and download
per size completed with matching hashes through SeaweedFS. At 10 MiB the
observed times were 96 ms and 62 ms. These single samples provide functional
evidence in the local network. Bulk file performance and Cloudflare R2
remain unverified.

The highest observed HTTP latencies came from sign-in and order creation.
For T5, profile CPU and connection waits under the 100/200-user windows.
Measure login separately from steady-state traffic, trace order write and
notification time and observe REST fallback during reconnections. Its local
p95 of 4.05 s leaves less than one second before the SRS limit. These are
profiling priorities. The 25-user run did not reproduce a saturated resource
or establish a root cause.
