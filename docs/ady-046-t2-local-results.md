# ADY-046-T2 — Local HTTPS load comparison

The retry completed the three-minute 25-VU plateau in the `local` profile.
The memory guard stopped it about 27 seconds into the 50-VU plateau. The
100-VU plateau and the `peak` profile remained **NOT RUN**. The application
and k6 shared one Windows / Docker Desktop host. All file traffic went to
local SeaweedFS over the isolated HTTPS origin.

## Safety stops

| Attempt       | Completed traffic                                                            | Stop evidence                                                                                                                                                 |
| ------------- | ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `46027-local` | 1,387 HTTP requests, 52 distinct persisted orders, 0% unexpected HTTP errors | Stopped during the 25-VU plateau. Two successive Windows memory samples were 765.1 and 753.7 MiB available. k6 used 1.33 GiB at the stop.                     |
| `46030-local` | 2,668 HTTP requests, 99 distinct persisted orders, 0% unexpected HTTP errors | Stopped early in the 50-VU plateau after two samples at 711.2 and 755.8 MiB available. Docker VM still had about 4.55 GiB available and PostgreSQL was ready. |

The retry switched the generator to shared file reads and tighter Go memory
management. The SeaweedFS smoke `46029` passed. At the second stop, k6 used
551.4 MiB and SeaweedFS used 649.3 MiB. The stop condition was Windows host
memory pressure. No PostgreSQL readiness failure, Docker VM memory stop or
generator memory limit was observed. Run logs and partial reports are under
`test-results/ady-046-t2/<run-id>-<profile>/`.

## Traffic and outcome by plateau

| Metric                 |           25 VUs | 100 VUs | 200 VUs |
| ---------------------- | ---------------: | ------: | ------: |
| Run status             | Complete plateau | NOT RUN | NOT RUN |
| HTTP requests          |            1,664 |       — |       — |
| Listing views          |              277 |       — |       — |
| Orders created         |               67 |       — |       — |
| Unexpected HTTP errors |            0.00% |       — |       — |
| HTTP requests/s        |             9.24 |       — |       — |

## HTTP p95 by operation (ms)

Cells contain p95 and sample count in parentheses.

| Metric          |      25 VUs | 100 VUs | 200 VUs |
| --------------- | ----------: | ------: | ------: |
| browse          |  4.00 (277) |       — |       — |
| search          | 34.00 (198) |       — |       — |
| filter          | 23.15 (198) |       — |       — |
| listing_view    | 13.00 (277) |       — |       — |
| order_create    | 148.60 (67) |       — |       — |
| order_get       | 67.70 (140) |       — |       — |
| chats           | 31.00 (133) |       — |       — |
| history         | 28.40 (133) |       — |       — |
| message_send    | 30.00 (141) |       — |       — |
| sign_in         | 266.00 (13) |       — |       — |
| refresh         |   24.00 (1) |       — |       — |
| file_upload     | 253.70 (12) |       — |       — |
| file_authorize  |  14.35 (12) |       — |       — |
| file_download   | 102.85 (12) |       — |       — |
| creative_upload |  343.60 (3) |       — |       — |

## Business latency and sample sizes

Each populated cell lists p95 in milliseconds, completed/observed samples, and the share within the flow deadline.

| Metric      |                   25 VUs | 100 VUs | 200 VUs |
| ----------- | -----------------------: | ------: | ------: |
| freshness   | 161.60 · 12/12 · 100.00% |       — |       — |
| wss         |  72.95 · 14/14 · 100.00% |       — |       — |
| fallback    | 4,041.00 · 8/8 · 100.00% |       — |       — |
| upload_1    |                        — |       — |       — |
| upload_5    |                        — |       — |       — |
| upload_10   | 253.70 · 12/12 · 100.00% |       — |       — |
| download_1  |                        — |       — |       — |
| download_5  |                        — |       — |       — |
| download_10 | 125.75 · 12/12 · 100.00% |       — |       — |
| creative_1  |                        — |       — |       — |
| creative_5  |   327.58 · 2/2 · 100.00% |       — |       — |
| creative_10 |   211.78 · 1/1 · 100.00% |       — |       — |

## Sampled resources

Container CPU uses Docker percentages, where 100% equals one logical CPU. Container memory uses MiB.
Windows host and Docker VM figures show the minimum sampled available memory. PostgreSQL sessions include the probe.
Resource windows are aligned to the generator container start, which may differ slightly from k6 scenario start.

| Metric                            |         25 VUs | 100 VUs | 200 VUs |
| --------------------------------- | -------------: | ------: | ------: |
| Windows host free MiB             |          766.2 |       — |       — |
| Windows host CPU %                |             24 |       — |       — |
| Docker VM free MiB                |        4,825.1 |       — |       — |
| PostgreSQL sessions               |              6 |       — |       — |
| PostgreSQL ready samples          |          12/12 |       — |       — |
| backend peak CPU % / RAM MiB      | 43.66% / 163.2 |       — |       — |
| postgres peak CPU % / RAM MiB     |   6.15% / 54.3 |       — |       — |
| frontend peak CPU % / RAM MiB     |   9.71% / 51.6 |       — |       — |
| caddy peak CPU % / RAM MiB        |  12.04% / 31.2 |       — |       — |
| object-store peak CPU % / RAM MiB | 23.42% / 587.2 |       — |       — |
| k6 peak CPU % / RAM MiB           | 31.57% / 576.9 |       — |       — |

## Follow-up for ADY-046-T5

- Repeat `local` and `peak` with independent generator resources or adequate
  Windows host memory. Keep the stop conditions and the SRS criteria. The
  observed host memory pressure prevents a conclusion about application
  capacity at 100 or 200 VUs.
- Collect at least 100 observations per size, direction and validation
  category in each assessed plateau. The 25-VU results include 12 signed
  transfers in each direction at 10 MiB and three creative validations.
  This establishes local functional evidence with small samples.
- Measure the tail for sign-in and order creation, which had the highest
  core-flow p95 values in the observed plateau. Measure order list and detail
  independently in profiling, since `order_get` includes both. Check REST
  fallback under peak congestion and reconnections. Its local p95 was 4.04 s
  on eight samples against a 5 s delivery limit. The local run does not
  establish an application bottleneck or root cause.
