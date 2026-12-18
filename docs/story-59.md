# ADY-059 — Verify where an ad was published (FR-127)

When submitting an order for review, the provider may enter the URL where the ad was
published. Adify checks it and shows the customer a warning if something does not fit. A
warning never blocks the review.

## What was built

- **T1, URL submission.** `POST /orders/{id}/review` takes an optional body
  `{"publication_url": "..."}`; without a body it works as before. The URL is trimmed and must
  be `http` or `https`, at most 2,048 characters, with no credentials, no spaces and no custom
  port (422 otherwise). It is stored in `order_publications` (one row per order; submitting
  again after a change round replaces it). `GET /orders/{id}/publication` returns it with the
  check result for both participants (404 when there is none).
- **T2, domain match.** The URL's host must be a verified website of the provider (ADY-042) or
  a subdomain of one. Results: `matched`, `mismatch`, `no_verified_websites`. A pending website
  does not count. Connected social accounts (ADY-040) are not in the product yet, so they are
  not compared; add them to `publication.verified_domains` when they land. ADY-043 (removing a
  website) should make removed domains drop out of this list.
- **T3, SSRF-safe reachability check.** The URL is chosen by a user, so Adify's fetch only
  uses http/https on ports 80/443, refuses a host if any resolved address is not public
  (private, loopback, link-local such as cloud metadata, shared, reserved, multicast, IPv4-mapped
  IPv6), connects to the address that was checked (no second DNS lookup, TLS still validates the
  real host name), follows at most five redirects and applies the same rules to every hop, reads
  only the status line and headers, and gives up after 8 seconds. Success is a 2xx answer.
- **T4, customer warnings.** `warnings` lists plain sentences (page problem, domain mismatch).
  The order page shows them to the customer while the order is in review, done or disputed,
  with a note that the customer can still accept the work or ask for changes. The provider
  sees the field "Where was the ad published? (optional)" when submitting.

## Notes

- The page is fetched before the order is locked, so a slow site never holds the lock; an
  impossible submission (wrong role or state) is refused before any fetch.
- A check that crashes is stored as `check_failed`; the review still goes ahead.
- Tests never touch the network: the fetch is faked and the resolver and transport are injected.
