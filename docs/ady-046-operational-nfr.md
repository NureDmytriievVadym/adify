# ADY-046-T1 — MVP operational requirements

Baseline: **Adify – SRS.pdf**, v1.5 (16 December 2026), §3.5.1–3.5.5,
pp. 58–61, and §3.8 (4), p. 64. The SRS defines the MVP targets. This guide
defines how ADY-046 verifies them. The
[integration report](ady-046-integration-results.md) records local results
and outstanding acceptance checks.

## Requirements and acceptance criteria

PASS requires the stated evidence and thresholds. A threshold breach or
invariant violation is FAIL. Insufficient evidence leaves the result
**Unverified**. Local diagnostics and pre-release verdicts are recorded separately.

| SRS ID                                   | MVP target                                                                                                            | Measurement and PASS criterion                                                                                                                                                                                                                                                                                                                                 | Task       |
| ---------------------------------------- | --------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| NFR-PERF-001                             | Core flows p95 < 2 s                                                                                                  | Time client action to usable response. Check browse, search, chat REST and order actions separately, reporting each operation at steady and peak load. Each p95 is strictly below 2 s.                                                                                                                                                                         | T2, T5     |
| NFR-PERF-002                             | 100 active signed-in users normally and 200 during a peak of up to 10 min                                             | Record active sessions executing the workload throughout the 60-minute steady and 10-minute peak windows. Each window holds its target and meets the applicable latency and failure criteria.                                                                                                                                                                  | T2, T5     |
| NFR-PERF-002                             | At least 1,000 listing views per hour                                                                                 | During the 60-minute steady run, count completed listing detail views. Require at least 1,000 successful views and apply the core latency and failure criteria to the same window.                                                                                                                                                                             | T2, T5     |
| NFR-PERF-002                             | At least 1,000 order creations per day                                                                                | Count distinct successfully created orders in the separate 24-hour pre-release run and cross-check persisted IDs. The workload completes at least 1,000 without duplicate orders or breaching steady-load criteria.                                                                                                                                            | T2, T5     |
| NFR-PERF-003                             | Search-result freshness ≤ 5 s                                                                                         | Measure committed listing creation, edit or visibility change to the first correct search result from an independent session. Include appearance, update and removal. Every change is visible within 5 s. Search latency is covered by NFR-PERF-001.                                                                                                           | T2, T5     |
| NFR-PERF-004                             | Files up to 10 MB, upload p95 ≤ 15 s and download p95 ≤ 10 s on a stable connection ≥ 20 Mbit/s                       | Measure upload from client start to completion, including validation, malware scanning and storage. Measure download from authorization through signed-URL generation when applicable and receipt of the last byte. Verify size and checksum. Both p95 limits must hold per path and size under the specified network conditions.                              | T2, T5     |
| NFR-PERF-005                             | Creative validation for files up to 10 MB ≤ 10 s                                                                      | Measure from receipt of the complete file by the application to availability of the automatic validation result. Include queue time, if applicable. Every valid-format test file gets its expected accept or reject result within 10 s. Record upload time independently.                                                                                      | T2, T5     |
| NFR-PERF-006                             | Chat visible within 1 s over active authenticated Socket.IO/WSS in ≥ 95% of cases                                     | Measure successful submission to visibility for an online recipient with active WSS. Record frame arrival and message visibility separately and attribute delivery to the Socket.IO-triggered flow. Count missing or late deliveries against the threshold.                                                                                                    | T2, T5     |
| NFR-PERF-006                             | REST fallback makes messages visible within 5 s in ≥ 95% of cases                                                     | Disable WSS while the recipient remains online. Measure successful submission to visibility through REST polling. Include missed messages in the denominator and check fallback and WSS results independently.                                                                                                                                                 | T2, T5     |
| NFR-REL-001                              | Unexpected request failures < 1% at normal and peak load                                                              | Divide unexpected failures by all in-scope attempts for each load window. Count 5xx, timeouts, transport failures and incorrect results once per attempt, including failures followed by successful retries. Exclude expected validation and authorization responses from the failure count.                                                                   | T2, T5     |
| NFR-REL-001                              | At least 99% non-5xx responses per calendar month                                                                     | Use complete UTC request telemetry. Divide requests with a non-5xx response by all recorded requests. Every request contributes once, including expected 4xx responses. Requests without a response do not contribute to the numerator. Require ≥ 99%.                                                                                                         | T3         |
| NFR-REL-002                              | Automated PostgreSQL backups at least every 24 h, retention ≥ 7 days, verified integrity                              | Check successful automatic backup timestamps for gaps > 24 h and confirm each observed archive remains recoverable for at least seven days from publication. Verify checksums and readability. Use controlled checks for scheduler and retention readiness and actual history for operational compliance.                                                      | T3, T4     |
| NFR-REL-002, NFR-REL-003                 | RPO ≤ 24 h and ≤ 24 h of accepted data lost                                                                           | Record failure time and the latest consistent recoverable point using snapshot timestamps and timestamped committed markers in the database and file storage. The difference is ≤ 24 h and the recovered data is consistent at that point. Verify accepted records, relationships and required external file references against committed markers.             | T4         |
| NFR-REL-002                              | RTO ≤ 60 min                                                                                                          | Start at simulated loss of service and stop when the restored app passes critical-path smoke checks with files and payment reconciliation complete. Include detection, archive retrieval, restore and verification. Total elapsed time is ≤ 60 min.                                                                                                            | T4         |
| NFR-REL-003; NFR-SEC-003, FR-133         | Zero duplicate financial effects and reconciliation of confirmed payments with Mono after restore                     | Replay repeated and out-of-order events and retry ambiguous operations, including across the backup boundary. Match provider references, order, operation, amount, currency and outcome to trusted Mono records. Each eligible financial effect occurs once, confirmed operations are fully reconciled, and unresolved discrepancies block payment resumption. | T4, T5     |
| NFR-REL-004; NFR-SEC-003, FR-133         | Preserve integrity, handle external errors and prevent repeated payments                                              | Run the dependency fault matrix below. Every case must pass its expected behavior, preserve data integrity and security, and generate redacted logs and monitoring evidence.                                                                                                                                                                                   | T4, T5     |
| NFR-AVA-001                              | ≥ 99% availability per calendar month, including planned downtime                                                     | For each UTC minute slot, require successful checks of the public application and its critical backend services. Divide successful slots by all scheduled slots for the complete calendar month. Planned and unplanned failures and missing slots count as unavailable. Require ≥ 99%.                                                                         | T3         |
| NFR-AVA-002                              | Checks at intervals ≤ 60 s, confirmation after three consecutive failures                                             | Verify probe timestamps, reset on success and incident confirmation on the third consecutive failed check. Check that monitoring history captures detection, resolution and service recovery.                                                                                                                                                                  | T3         |
| NFR-AVA-002                              | Designated maintainer notified ≤ 5 min after confirmation, maintenance announced ≥ 24 h in advance                    | Compare confirmation and notification delivery timestamps, and maintenance notice delivery and actual start times. Both deadlines must hold for each tested event.                                                                                                                                                                                             | T3         |
| NFR-MNT-001                              | Operational logs retained ≥ 30 days and monitoring history ≥ 90 days                                                  | Inspect policies and use aged records to verify retrieval through each minimum retention period. Verify actual retention against operational evidence once it spans the required period.                                                                                                                                                                       | T3         |
| NFR-MNT-001                              | Backend health endpoint and application logs, dashboard for frontend, backend API, PostgreSQL, Redis and file storage | Verify endpoint and logs, and exercise each component probe. Confirm dashboard coverage of availability, response times, error rates, resource usage and backup status. Induce a component failure and verify its dashboard result and incident alerts under NFR-AVA-002.                                                                                      | T3         |
| NFR-REL-002, NFR-MNT-001                 | Documented restore procedure and isolated drill at least monthly                                                      | Record a completed drill per UTC calendar month, with archive ID, recovery timings and checks for data, files and payments. A passing drill must meet the recovery criteria. Review successive monthly records to verify cadence.                                                                                                                              | T4         |
| NFR-MNT-002                              | GitHub Actions build and tests pass before merge, backend services runnable locally in Docker Compose                 | Verify required checks for the merge target and successful web, backend and container jobs for the merge candidate. A failing or pending required check must block merge. Verify the documented local Compose workflow can start all backend services.                                                                                                         | T5         |
| NFR-MNT-001                              | Operational logs contain zero secrets or confidential data                                                            | Review log fields and search telemetry from normal and failure paths for synthetic markers representing credentials, tokens, signed URLs, personal data and private payloads. All markers must be absent and the field review must find no confidential values.                                                                                                | T3, T4     |
| NFR-SEC-005, FR-070, FR-116; NFR-MNT-001 | Preserve indefinite retention and administrator-only access to moderator and administrator audit records              | Verify a single append-only log with actor, action, target and time, with applicable old/new values. Check administrator access, denial to other roles, and preservation across backup/restore and operational log expiry. Audit records must be outside the operational log lifecycle.                                                                        | T3, T4, T5 |

## Local load checks

Use the existing local deployment and the synthetic fixtures described below.
Report these results as local diagnostics.

| Stage                                   | Duration   |
| --------------------------------------- | ---------- |
| Smoke test                              | 1 minute   |
| 25 active users                         | 3 minutes  |
| 50 active users                         | 5 minutes  |
| 100 active users                        | 15 minutes |
| 200 active users                        | 5 minutes  |
| Recovery after peak at 100 active users | 5 minutes  |

Run an accelerated order throughput check as a separate local scenario.
Submit 1,000 distinct order creations in a bounded batch at up to 100 active
users. Set and record the run's time budget before starting. Check that all
1,000 orders are persisted without duplicates within that budget and report
elapsed time, orders per minute and unexpected failures. Use the result to
assess local throughput. Daily stability remains unverified until the
24-hour pre-release scenario passes.

## Pre-release load checks and test data

Use a production-like build of the existing deployment with HTTPS/WSS.
Record commit, machine and container resources, application and dependency
versions, worker count, database size, storage mode and client network conditions.
Use UTC event timestamps and monotonic client timing. Synchronize separate hosts
and record clock skew before measuring cross-client events.

Use an external check of the public frontend and a representative backend
transaction to score each availability slot. Record dependency probe results
alongside it to explain degraded or unavailable service. For freshness checks,
poll at most 250 ms apart and treat the first correct observation as the
elapsed time. Count a missing result after the deadline as a failure.

- **Concurrency.** Ramp to 100 active sessions in 10 minutes, hold for 60 minutes,
  increase to 200 over 2 minutes, hold for 10 minutes and return to 100 for
  15 minutes to check recovery from the peak. Use distinct authenticated
  customer/provider pairs for chat and eligible order actions. Active sessions
  perform work with a seeded 2–10 second think time. Idle sockets alone do
  not represent active users. Exclude ramp-up from steady and peak percentiles.
- **Traffic mix.** Start with 35% browse, 25% search, 20% chat and 20% order
  actions by attempted core operation. Include file, creative and listing
  mutation scenarios during the measured windows. Log the actual mix and
  schedule at least 1,000 listing detail views within the steady hour. Also
  ensure each core operation and each benchmarked file path/size has at least
  100 samples per measured load window. Extend or repeat identical windows
  where needed, retaining all valid samples. Calculate p95 using nearest rank
  per operation, window and applicable file stratum. Report counts, timeouts
  and percentile denominators alongside the timings.
- **Order volume.** Run a separate 24-hour test with the steady 100-session
  profile, spread at least 1,000 intentional order creations across the day
  and fill the rest of the order mix with other eligible order actions.
  Report sustained criteria for the full window and per hour so a short
  degradation is visible.
- **Fixtures.** Start with deterministic synthetic data: at least 250 user
  accounts plus staff, 5,000 listings across categories and visibility states,
  10,000 historical orders across supported states and 5,000 chat messages.
  Keep enough distinct eligible orders and chat pairs for concurrent workflows.
  Include searchable listing updates, valid and rule-rejected creatives,
  authorized attachments and representative local or R2-backed objects at
  1, 5 and 10 MB where supported. Use sanitized payment fixtures with distinct
  invoice references and confirmed operations before and after the selected
  recovery point. Cover applicable holds, charges, refunds and payouts.
- **Transfer conditions.** Before and after each file measurement window, and
  during the run, verify available throughput of at least 20 Mbit/s in each
  tested direction at the client-to-service link, including the object-storage
  path when used. Record throughput, RTT and loss. A window with network
  interruption or insufficient bandwidth cannot establish a transfer PASS.

Use SeaweedFS via the existing local S3-compatible override for bulk file
load. Check real Cloudflare R2 in a separate, bounded scenario with synthetic
objects and a request budget set before running. Cover upload, authorized
download and byte integrity with a small sample, then remove the test objects.
Report results by storage backend. SeaweedFS timings apply to SeaweedFS.
Leave R2 performance unverified if the limited R2 sample is insufficient for
the applicable percentile criteria.

## Mechanism readiness and operational evidence

Implementation acceptance can use controlled evidence for monitoring probes,
incident confirmation, notification delivery, backup scheduling and integrity,
retention policies and a timed restore drill. Use simulated timestamps or aged
fixtures to exercise maintenance notice lead time and retention expiry.
Record readiness and observed operational compliance independently.

A passing readiness check can close its implementation work without waiting
seven days or a calendar month. Mark the corresponding long-term metric
**Unverified** until the required evidence is available. This covers observed
daily backups and seven-day retention, monthly availability and request reliability, recurring
monthly restore drills and observed log and monitoring retention. Record
the evidence window when assigning PASS or FAIL.

## Verification in T2–T5

The [load-testing runbook](load-testing.md) describes the T2 suite, profiles
and report artifacts.

The [monitoring runbook](monitoring.md) covers the T3 stage 1 local probes
and Grafana data source.

- **T2 — Performance baseline.** Run the local stages, accelerated order
  throughput check and bulk file scenarios on SeaweedFS. Run bounded R2
  checks separately. Keep per-operation evidence and label the environment.
- **T3 — Monitoring and availability.** Exercise component failures,
  notification timing and recovery in a 30-minute controlled run. Verify
  planned notice timing with controlled timestamps and use aged test records
  to confirm retention behavior. Use actual notification timestamps and a
  full UTC calendar month of probe results and request telemetry for operational verdicts.
  The SRS assigns NFR-AVA-002 and NFR-MNT-001 to the Scrum Master. Verify
  incident notification delivery to the designated operational maintainer.
- **T4 — Recovery and failure handling.** Use timestamped markers and a
  recovery point near the end of the daily backup interval. Simulate loss
  in an isolated recovery environment and time the drill until all recovery
  checks finish. Test timeout, rejection and ambiguous success for Mono, plus
  applicable storage, mail and scanning outages. Replay duplicate and reordered
  Mono events and concurrent retries. Compare local order/payment state and
  provider operations before and after recovery, including confirmed payments
  after the backup. Reconcile against trusted Mono evidence under FR-133
  before enabling financial writes. Record failures if any required data is
  missing or if the drill exceeds 60 minutes.
- **T5 — Regression and acceptance.** Repeat the applicable T2 scenarios with
  comparable fixtures, resources and durations after tuning. Run the separate
  pre-release concurrency and 24-hour order-volume scenarios. Review T3/T4
  evidence, recheck affected fault and audit cases, and verify required CI checks.
  Report each PASS, FAIL or unverified item with the environment and evidence.

### T4 dependency fault matrix (NFR-REL-004)

| Dependency            | Controlled scenario and PASS evidence                                                                                                                                                                                   |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Mono                  | Simulate unavailability and a lost response after acceptance. Verify a retry message, zero unconfirmed order or financial state changes, and zero duplicate charges, refunds or payouts after reconciliation and retry. |
| Email                 | Force delivery failure across scheduled notification runs. Verify retries occur on those runs and stop after at most five attempts total.                                                                               |
| Malware scanner       | Make the scanner unreachable and submit an upload. Verify refusal and that no unscanned upload is accepted.                                                                                                             |
| External verification | Make the provider unavailable. Verify the user sees an unavailable message and can still use unrelated account functions.                                                                                               |
| File storage          | Fail upload and download separately. Verify controlled errors, no incomplete upload reported as successful and preservation of existing file references.                                                                |
| PostgreSQL            | Interrupt database access during a write. Verify safe failure, no success response for an unsuccessful write and consistent state after recovery.                                                                       |
| Cache and real-time   | Interrupt Redis and WSS separately. Verify no permanent data loss, supported fallback and automatic reconnection where applicable. Apply the REST fallback criterion in NFR-PERF-006.                                   |

For each case, confirm that the failure is visible in monitoring and logged
without confidential data.

## ADY-045 baseline and local limitations

- ADY-045 established the HTTPS/WSS deployment, access-control regressions,
  bcrypt checks, protected file storage and a PostgreSQL backup workflow. Its
  [backup runbook](backup-restore.md) describes the daily scheduler, seven-day
  retention, archive verification and existing CI drill. The drill verifies
  database restoration with synthetic payment and attachment rows. End-to-end
  recovery requires matching filesystem/R2 objects, deployment credentials
  and grants, application verification and Mono reconciliation.
- [Private file storage](private-file-storage.md) documents the authorized
  download flow and optional local S3-compatible override. The local HTTP
  development stack, loopback traffic, emulated storage and Mono mock can
  exercise flows and deterministic faults. Production latency, network
  throughput, Mono reconciliation, monthly availability and production RPO/RTO
  need evidence from representative environments. Run the load generator
  separately from the service host for acceptance measurements.
- The existing API health endpoint measures process liveness. The production
  Compose file does not provision Redis, although the development stack
  includes it. Full monitoring coverage requires evidence for Redis in the
  target environment and functional checks of dependencies. The
  [CI workflow](../.github/workflows/checks.yml) runs the pipeline and the
  restore drill. Merge enforcement requires separate branch-rule evidence.
