# ADY-046 final integration check

Local verification on 17 December 2026, against the supplied SRS v1.5
(16 December 2026, sections 3.5.1–3.5.5 and 3.8). Local results and prior
evidence are listed separately. Production acceptance remains open.

| Task                        | Local integration | Evidence from this check                                                                                                                                                                                                                                    | Prior evidence reused                                                                                                                                                                                                 |
| --------------------------- | ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| T1 operational requirements | PASS              | Compared the operational NFR IDs, thresholds and acceptance boundaries with the PDF. Linked this report from the verification guide.                                                                                                                        | SRS alignment established in T1.                                                                                                                                                                                      |
| T2 load testing             | PASS              | HTTPS smoke 46996 ran for 64.96 seconds with 90 HTTP requests, 0% unexpected HTTP errors, 7 persisted orders and 0% Socket.IO connection failures. It produced operation p95, business outcomes and host/container/DB samples.                              | At 25 VUs the completed T2 window had 1,664 requests and 67 orders. Windows memory stopped the 50-VU run.                                                                                                             |
| T3 monitoring               | PASS              | Edge rendered the dashboard. Frontend, backend, PostgreSQL, Redis, SeaweedFS and WSS reported up. No firing alerts; `promtool` validated 11 rules. Anonymous datasource access returned 401. Only Grafana published a monitoring port, on loopback.         | Three failed probes preceded confirmation. Mailpit received the incident email 14.99 s after confirmation and recovery email 46.62 s after a successful probe. Retention and history persistence were tested locally. |
| T4 backup and restore       | PASS              | The active scheduler published a backup at 01:34:21 UTC, visible as fresh in Grafana. The newest archive matched its stored SHA-256 and passed a full read through `pg_restore`.                                                                            | T4 measured RPO 7.439 s and RTO 29.986 s, including PostgreSQL, a separate SeaweedFS restore and Mono mock reconciliation. Actual provider payout transfer was outside test coverage.                                 |
| T5 remediation              | PASS              | Ran T2 smoke with the new k6 fixture representation. Order, payment, WSS/fallback and attachment/creative results remained present. Sampled generator peak was 146.7 MiB, minimum sampled Windows headroom was about 1,021 MiB and PostgreSQL stayed ready. | The controlled fixture-only benchmark went from 107.5 MiB to 22.2–23.3 MiB with identical fixture data. That benchmark and the full smoke have different workloads.                                                   |

## Browser and monitoring

On the monitored HTTPS deployment at port 5173, Edge exercised registration,
sign-in, session refresh and sign-out against the actual API (201, 200, 200
and 204).
Marketplace opened, search and filtering were submitted, and listing
requests returned 200. The administration settings and audit log pages
rendered after administrator sign-in, with HTTP 200 from both administrative
endpoints. The Grafana cumulative HTTP request
counter increased from 136 to 160 during a browser observation window.

The monitored stack's main file-storage endpoint is configured for
Cloudflare R2. File and payment tests used the already existing isolated
HTTPS project on port 18496, with SeaweedFS and Mono mock. The smoke
confirmed registration, order creation, Mono mock checkout, WSS and REST
fallback, and signed transfers and creative checks in all three sizes.
This smoke evidence comes from k6.

The browser passed registration (201), order creation (201), creative
upload (200), chat attachment upload (201) and incoming message visibility
after a WSS event. The local Mono mock checkout returned 303 and redirected
to the order. The synthetic order was then verified as paid with funds on
hold. The isolated browser run initially hit a missing local CA and Windows
RAM preflight stops. After memory recovered, Edge used temporary trust for
the isolated Caddy CA with TLS verification enabled.

Starting work, uploading evidence, submitting for review and accepting
the order were **NOT RUN** on the isolated project. The follow-up browser launch
stopped when Windows canceled the second temporary CA import. The earlier
T4 drill verified order completion through the API. It did not verify the
browser evidence upload. Four existing Edge Playwright tests passed with
API mocks for starting work, uploading evidence, submitting for review and
accepting the order.

## Bounded Cloudflare R2 and live browser follow-up

The follow-up used the existing port 5173 HTTPS deployment, the configured
Cloudflare R2 bucket and Mono mock. Browser API responses came from the
running backend. The private file checks used synthetic PNGs of 68 and 776
bytes and reused the same files for subsequent reads. No load test targeted R2.

| Scenario                                    | Result  | Evidence                                                                                                                                                                                                                                                                        |
| ------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Registration, sign-in, refresh and sign-out | PASS    | Browser registration again returned 201. The earlier live browser run confirmed real sign-in, refresh on reload and sign-out.                                                                                                                                                   |
| Email and phone verification                | PASS    | Completed both confirmation forms with codes delivered to Mailpit and the local SMS outbox.                                                                                                                                                                                     |
| Marketplace and listing lifecycle           | PASS    | Earlier live search and filtering passed. Created, edited and deleted a new synthetic listing in the UI. Independent searches matched the expected states in 257, 140 and 81 ms from search navigation, respectively. These timings start after each UI mutation was confirmed. |
| Order and creative validation               | PASS    | Created the order through its chat. A 1×1 PNG failed the placement dimensions; a compatible 300×250 PNG passed and was stored in R2.                                                                                                                                            |
| Full order lifecycle and review             | PASS    | The customer paid through Mono mock. The provider started work, uploaded evidence and submitted the order for review. The customer accepted it, saw `Done` and published a review.                                                                                              |
| WSS chat and attachment                     | PASS    | A separate recipient browser observed the WSS change event and the new message appeared without reload. The R2 attachment preview rendered and its 68-byte download succeeded.                                                                                                  |
| R2 creative and evidence                    | PASS    | Both 776-byte files had R2 storage keys. The creative preview rendered and UI downloads of the creative and evidence matched the uploaded bytes.                                                                                                                                |
| Inline evidence preview                     | NOT RUN | The evidence component provides a download button and has no inline preview.                                                                                                                                                                                                    |
| R2 signed URL access                        | PASS    | The application issued a working signed HTTPS link. R2 rejected the unsigned request with 400 and the altered and naturally expired links with 403. A different signed-in user was denied link issuance with 403. The configured TTL was 15 seconds.                            |
| Legacy files and public images              | PASS    | A legacy SeaweedFS attachment downloaded through the existing route. A pre-existing public listing image returned 200 with valid PNG media type and 127 bytes in an anonymous browser.                                                                                          |
| Report and moderation                       | PASS    | Submitted a report on the new synthetic message. The administrator started review and dismissed that report with a reason.                                                                                                                                                      |
| Dispute                                     | PASS    | On a separate synthetic order paid through Mono mock, the provider started work and the customer opened a dispute through the UI. The API returned 201 and the order displayed `Disputed`.                                                                                      |
| Administrator settings and audit access     | PASS    | Reused the previous live browser checks and HTTP 200 from both admin endpoints.                                                                                                                                                                                                 |
| Grafana and log privacy                     | PASS    | The HTTP request counter advanced from 221 to 319 during the browser observation and all four dependency metrics reported healthy. A bounded scan of backend, Caddy, Prometheus and Grafana logs found zero occurrences of configured R2 credentials or signature parameters.   |

The follow-up R2 availability check now has its own Grafana panel. The
backend's signed `HeadBucket` succeeded against the configured bucket,
and Edge displayed **Up** alongside the separate SeaweedFS status.
The probe transfers bucket metadata only. The local regular sampler
leaves R2 disabled, and Edge displayed **Disabled** after the sampler
restart. On a separately labeled synthetic target, the first two failures
produced no incident, the third fired `AdifyR2Unavailable`, and Mailpit
received the firing notification 10.6 seconds after confirmation and
received the recovery notification after the next successful observation. No
Cloudflare calls were made during the incident exercise. The controlled
checks leave R2 performance at the pre-release acceptance rate unverified.

The integration evidence supports PR review. Production acceptance still
requires the checks below, including enabling the R2 probe on the
production sampler and verifying its monitoring history.

After Docker Desktop restarted, the existing Adify and monitoring services
were brought back up. A repeat Grafana query showed six healthy checks,
fresh collector data and no firing alerts. The temporary T2 services were
stopped with their volumes intact.

## Collector restart follow-up

Windows Task Scheduler recorded `0xC000013A` for the previous collector
process, and no worker remained. The scheduler had only a logon trigger,
and the task history was disabled. The trigger for the original control
signal could not be attributed. The recovery uses a console-free task
that checks for an absent supervisor every minute and a supervisor that
restarts an exited worker or a worker that stops publishing.

Live recovery checks stopped the worker, suspended a replacement, and
stopped the supervisor. The worker was replaced in about three seconds
after exit and within 129 seconds after suspension. After supervisor exit,
the old worker released its lock and the periodic task restored publication.
The original collector stale alert cleared without editing the alert or its
freshness threshold.

The observation ended after 8 minutes and 3 seconds at the user's request.
Across 33 samples and six browser actions, the HTTP counter advanced from
1,505 to 1,533, the oldest collector sample was 77.4 seconds, and no stale
alert fired. A separate final check confirmed the task was running, all
four Prometheus targets were up and R2 monitoring was disabled.

Additional browser checks passed for initial save and change of a synthetic
provider IBAN, including persistence after reload. Marketplace pagination
failed with 51 active results. The backend reported 51 total and returned
50 cards for the first page, and the results UI offered no pagination or
load-more control. Reproduce by opening Marketplace with more than 50
active listings. The synthetic listings were retained.

## Remaining acceptance

- Run the 100/200-user and separate 24-hour scenarios with independent
  generator resources. Complete the file sample counts and browser
  action-to-usable timing. The current k6 search freshness flow exercises
  updates; creation and removal still need separate coverage. Collect WSS
  frame and browser visibility timings separately for acceptance.
- Confirm continuous 90-day monitoring history, 30-day operational log
  retention, monthly uptime and request reliability. The live Prometheus
  time setting is 90 days. The operational journal has a 30-day policy for
  allowlisted observations. Verify that production application log retention
  also meets the requirement and that all operational paths redact sensitive
  values. Administrative audit retention is independent.
- Confirm the production notification destination and maintenance notice
  process. Verify scheduled backup intervals, seven-day retention, monthly
  recovery and RPO/RTO at production scale, including provider payouts.
- Complete the dependency-outage matrix and ensure the merge candidate
  passes required CI.

See the [T2 results](ady-046-t2-local-results.md),
[monitoring runbook](monitoring.md),
[T4 drill report](backup-restore-drill-results.md) and
[T5 remediation report](ady-046-t5-remediation-report.md).
