# ADY-046-T5 remediation report

The ADY-046-T2 25-user plateau recorded 1,664 HTTP requests, 67 persisted
orders and 0% unexpected HTTP errors. Windows memory pressure stopped the
retry during the 50-user plateau, with about 4.55 GiB available in the
Docker VM and PostgreSQL ready. Application capacity at 100 and 200 users
remains unverified. See the [T2 results](ady-046-t2-local-results.md) and
[SRS verification criteria](ady-046-operational-nfr.md).

## Application diagnostics

| Area               | Evidence                                                                                                                                                                                                                       | Decision                                                                                                                                                             |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Sign-in            | T2 HTTP p95 266 ms across 13 samples. In a serial Windows component probe, bcrypt cost 12 took a median 267.09 ms across 10 synthetic verifications (239.52–360.99 ms).                                                        | Bcrypt can account for the observed latency scale. Concurrent request queueing remains unmeasured. Keep authentication and its password-hash settings unchanged.     |
| Order creation     | T2 HTTP p95 148.60 ms across 67 samples. The request locks the listing row, commits the order and awaits notification handling. T2 sampled up to six PostgreSQL sessions, including the probe.                                 | No lock, commit or notification bottleneck was measured. Keep the transaction and business flow unchanged.                                                           |
| REST chat fallback | T2 fallback p95 4,041 ms, with 8/8 deliveries within 5 s. History HTTP p95 was 28.40 ms across 133 samples. Both the frontend and k6 use a 4-second polling interval. The backend reads the full history with its attachments. | The polling interval accounts for most of the observed fallback time. History growth and reconnections remain untested. Keep the polling and API behavior unchanged. |

The existing Grafana dashboard and its Prometheus data source were queried
on the local monitoring stack. A 15-minute snapshot showed about 15 API
requests, zero recorded 5xx responses and an aggregate histogram p95 of
4.75 ms. PostgreSQL reported ready. Sampled backend and PostgreSQL CPU were
0.12% and 0.40% of one logical core, and RAM was about 162 and 43 MiB.
These were low-traffic observations on the monitored stack. The HTTP
histogram aggregates routes and cannot attribute cost or reconstruct the
isolated T2 load windows.

## k6 fixture memory

The original `SharedArray` contained the entire fixture document as one
element. Indexing that element materialized all pairs and listings in each
VU. The fix stores individual pairs and listing IDs as shared elements.
Fixture order, account allocation, listing selection, counts, workload,
payload integrity checks and SRS thresholds are preserved.

| Fixture-only benchmark                                    |    Before |           After |
| --------------------------------------------------------- | --------: | --------------: |
| Container memory peak sampled about 4 seconds after start | 107.5 MiB | 23.3 / 22.2 MiB |

The benchmark used the pinned k6 image, 25 VUs for 12 seconds, the same
250-account/5,000-listing fixture file, identical fixture accesses and Go
memory settings, no network and a 256 MiB cgroup limit. At the sampled
peak, memory fell by about 78–79%. The RAM guard skipped a second baseline
run. A separate k6 fixture parity check compared every pair and listing
in order and checked fixture counts. This measures fixture initialization
and access. End-to-end generator memory with HTTP and SeaweedFS traffic
remains unmeasured after the change.

## Follow-up with more RAM

- Put the generator on a separate host. Measure end-to-end k6 memory on
  matched workloads, then run the 100/200-user profiles. Keep the memory
  guards and collect the required per-size SeaweedFS samples.
- Profile a burst of sign-ins separately from steady-state traffic. Compare
  bcrypt wall time, event-loop delay and request queueing while keeping
  password verification settings intact.
- Measure order creation with distinct listings and controlled shared-listing
  contention. Separate lock waits, commits and notification time, and
  measure order list and detail independently.
- Measure browser REST fallback with aged chats, different polling phases and
  reconnects. Include missed deliveries and check the NFR-PERF-006 deadline.
- The NFR-PERF-001/002/006 and NFR-REL-001 load verdicts, including the
  separate 24-hour order scenario, remain **NOT RUN**.
