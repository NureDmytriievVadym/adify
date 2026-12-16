# Story #42 — Verify a website domain with a DNS TXT token

## Source and scope

Epic: Website verification. Backlog priority Must (ADY-042: T1 domain and token, T2 DNS
check, T3 UI and test-zone demo).
Primary requirements: FR-106, FR-107, SW-007, section 3.2.7.

> As a user, I want to verify control of a website by publishing a DNS TXT token, so Adify
> can confirm I control its domain.

Verification confirms control of the domain only. It says nothing about the website's
traffic, audience size, or advertising results (FR-107), and the account page says so.
Removing a website is FR-108 (ADY-043), and matching a publication URL against verified
domains is ADY-059; both build on this table.

## Rules

| Step           | Behaviour                                                                                                                                                                                               |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Add a domain   | A customer or provider types a domain or pastes an address; only the host name is kept, lower case, in IDNA form (`пример.укр` → `xn--e1afmkfd.xn--j1amh`). IP addresses and single labels are refused. |
| Token          | 32 hex characters, published as `adify-site-verification=<token>` in a TXT record on the domain itself. Each user gets their own token, also for the same domain.                                       |
| Uniqueness     | One entry per domain per user (409 `website_already_added`).                                                                                                                                            |
| Token lifetime | 7 days while pending (the SRS leaves it open; interim rule). An expired token is replaced with **Get a new token**; a verified website keeps its status and token.                                      |
| Verify         | Reads the domain's TXT records. The exact value verifies the website; otherwise `last_check_result` is `not_found` and it stays pending.                                                                |
| DNS failure    | A timeout or server failure answers 503 `dns_unavailable`, leaves the status as it was, and records `unavailable`.                                                                                      |
| Retries        | Each check gives the resolver 6 seconds with a few tries per server. A second click within 10 seconds is refused (429 `check_too_soon`).                                                                |

Long TXT values split into several strings are joined before comparing (RFC 7208 §3.3).

## API

| Method and path                                 | What it does                         |
| ----------------------------------------------- | ------------------------------------ |
| `GET /api/v1/accounts/me/websites`              | The user's websites and their status |
| `POST /api/v1/accounts/me/websites`             | Add a domain and issue its token     |
| `POST /api/v1/accounts/me/websites/{id}/verify` | Check DNS for the token              |
| `POST /api/v1/accounts/me/websites/{id}/token`  | Replace the token while pending      |

Another user's website answers 404. Staff accounts cannot connect websites.

## Persistence

Migration `0045` adds `connected_websites`: domain, token (unique), token expiry, status,
verification time, and the last check's time and result. Rows go with their account.

## Test DNS zone

Real domains always use normal DNS. Names under `.example` and `.test`, which RFC 2606
reserves, go to `ADIFY_DNS_TEST_NAMESERVER` when it is set. Compose runs `dns-zone`
(`adify_api.dev.dns_zone`) and points the backend at it: a page at http://localhost:8053
publishes and removes TXT records, which it answers over UDP. A name without records is
NXDOMAIN. Records live in memory until the container restarts. A backend run on the host
can use it with `ADIFY_DNS_TEST_NAMESERVER=127.0.0.1:8054`.

## Automated acceptance

`backend/tests/test_websites.py`: domain normalisation and refusals; adding issues a 7-day
token; one entry per domain per user, separate tokens across users; websites are private;
expired tokens are replaced and cannot verify; verify before publishing finds no record;
the published token verifies, and verified stays verified; another user's token does not
verify; DNS failures change nothing and can be retried; the cooldown; TXT strings are
joined; NXDOMAIN and no answer are "not found", timeouts and SERVFAIL are "unavailable";
the whole flow against the dev zone over real UDP; the zone's page and API.
`frontend/tests/e2e/websites.spec.ts`: add `test.example`, "Record not found", then
verified; invalid domain and DNS outage messages; expired token replaced; no section for
staff.

## Manual demo

1. `just up-detached --wait`, `just seed`, sign in as a provider and open **Your account**.
2. Under **Websites**, add `test.example`: the TXT record and its value appear.
3. Click **Verify**: “Record not found”.
4. Open http://localhost:8053, publish the value on `test.example`, and click **Verify**
   again: the badge turns **Verified**.
