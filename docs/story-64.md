# Story #64 — Require provider agreement for creative replacements

## Source and scope

Sprint 3, priority Must, estimate 5 (ADY-064). Requirements: **FR-044** (changes need the
provider's agreement), **FR-120** (creatives), **FR-121** (creative validation). User story:
as a customer, I want to replace advertising materials after work has started only with the
provider's agreement, so the provider is not forced into unagreed rework.

Builds on the creative upload and validation of ADY-055 ([story #55](story-55.md)) and the
start gate of ADY-056 ([story #56](story-56.md)). Before work starts the customer still adds
creatives freely; this story covers what happens after Start work.

## Rules

| Step                                           | Result                                                                                                                                                |
| ---------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Customer requests a replacement                | Names a creative in effect and uploads a new file, text, or both, with an optional reason. Nothing is replaced yet                                    |
| The proposal fails validation                  | Answered with the report; no request is stored, no creative or order state changes                                                                    |
| The proposal passes                            | Stored as a **pending** request; the customer's request is their agreement                                                                            |
| Provider declines                              | Request **declined**; the previous creative stays in effect; the order state is unchanged                                                             |
| Provider agrees                                | Request **agreed**: the proposal becomes a new creative version, the replaced one is kept as history, `agreed_at` is recorded; the state is unchanged |
| Customer accepts the work while one is pending | The request is closed as **withdrawn**                                                                                                                |

- **When:** while the order is **in progress** or **in review**. Never while it is
  **disputed**: then neither the customer can request nor the provider answer, and both see
  “Creatives cannot be replaced while the order is disputed.” A pending request waits.
- **Who:** only the customer requests; only the provider answers. The provider may decline
  at any time, including when most of the work is already done.
- **One at a time:** a new request is refused while one waits for an answer. A replaced
  creative cannot be replaced again; its successor can. At most 20 requests per order.
- **Validation:** the same checks as an upload (story #55) against the order's requirements
  snapshot: malware scan, type, size, dimensions, duration, prohibited words.

## What is recorded

Each request (`order_creative_replacements`) keeps:

- the affected creative (`creative_id`);
- the proposed creative with its validation report;
- the reason;
- the customer who requested it and when (`requested_by_id`, `requested_at`): this is the
  customer's agreement;
- the provider's answer (`answered_by_id`, `answered_at`) and the status;
- `agreed_at`, when both participants had agreed and the replacement took effect;
- `new_creative_id`, the version created from the proposal.

A creative is **in effect** until an agreed request supersedes it. The order API shows
superseded versions with `replaced_at` and `replaced_by_version`.

## API

| Endpoint                                                     | Result                                                                                                                                           |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `POST /api/v1/orders/{id}/creative-replacements`             | Multipart `creative_id`, `file` and/or `text`, optional `reason`; `200` `{accepted, report, order}`                                              |
| `POST /api/v1/orders/{id}/creative-replacements/{r}/agree`   | `200` with the order; the proposal is now the newest version                                                                                     |
| `POST /api/v1/orders/{id}/creative-replacements/{r}/decline` | `200` with the order; nothing else changes                                                                                                       |
| `GET /api/v1/orders/{id}/creative-replacements/{r}/file`     | The proposed file, for the two participants                                                                                                      |
| `GET /api/v1/orders/{id}`                                    | Adds `creative_replacements`, `creative_replacement_allowed`, `creative_replacement_blocker`; creatives add `replaced_at`, `replaced_by_version` |

| Status | `type`                                                                                                                         | Cause                                                           |
| ------ | ------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------- |
| 403    | `not_order_customer`, `not_order_provider`, `not_order_participant`                                                            | The wrong participant, or someone else                          |
| 404    | `creative_not_found`, `creative_replacement_not_found`                                                                         | Unknown creative or request                                     |
| 409    | `order_disputed`                                                                                                               | The order is disputed                                           |
| 409    | `creative_replacement_closed`                                                                                                  | Not in progress or in review                                    |
| 409    | `creative_replacement_pending`, `creative_replacement_answered`, `creative_already_replaced`, `too_many_creative_replacements` | One waits, it was answered, already replaced, or 20 requests    |
| 422    | `creative_empty`, `creative_file_empty`, `creative_text_too_long`, `replacement_reason_too_long`                               | Nothing usable was sent, or the reason is over 2,000 characters |
| 503    | `malware_scan_unavailable`                                                                                                     | The scanner cannot be reached                                   |

## Persistence

Migration `0022` adds `order_creative_replacements`. A proposed file is stored under the
request's id. On agreement the new version gets its own copy, so the request stays
downloadable as history.

## Web

In the **Creatives** section of `/orders/{id}`, under **Replacing a creative**:

- The **customer** of an order in progress or in review sees **Request a replacement**. The
  form has the creative to replace (preselected when only one is in effect), a new file, an
  optional text, and an optional reason. A failing proposal shows the report and says that
  nothing was sent. A passing one shows the pending request and that the current version
  stays in effect until the provider agrees.
- The **provider** sees the pending request with the proposed file, its report, and the
  reason. **Agree to replace** and **Decline** each ask for confirmation.
- Answered requests stay listed with their outcome. A replaced version is marked “Replaced by
  version N on …, with both participants’ agreement”.
- On a **disputed** order both participants see the block, and no request or answer
  controls are shown.

## Manual demo

1. `just up`, then `just seed`.
2. As a provider, offer a website banners placement. As a customer, order it, attach a
   728×90 PNG, and pay. As the provider, **Start work**.
3. As the customer, open the order, choose **Request a replacement**, and send a 300×250 PNG
   with a reason. Version 1 is unchanged and the request is pending.
4. As the provider, **Decline**. Version 1 stays in effect and the order stays in progress.
5. As the customer, send another request. As the provider, **Agree to replace**. Version 2
   appears, version 1 is marked as replaced, and the request records both agreements and the
   time.
6. As the customer, send a 100×100 PNG. The report fails on dimensions and nothing changes.
7. Set the order to `disputed` in the database. Neither participant can request or answer a
   replacement.

## Open TBDs

- “Awaiting an additional payment” (SRS §3.4.4) is not an order state yet. It joins
  `REPLACEMENT_STATES` in `orders/creatives.py` when ADY-027 adds it.
- There is no dispute flow yet. The block is enforced for any order in the `disputed` state.
- The customer cannot withdraw a pending request; the provider must answer it.
- Notifications about requests and answers are left to the notification stories.

## Automated acceptance

`backend/tests/test_creative_replacements.py` covers:

- a request replaces nothing, and the provider can download the proposal;
- a decline in progress and in review leaves the creative and the state;
- after a decline, a second request is agreed: both parties, the time, and the new version
  are recorded, and the old version is kept;
- a failing proposal stores nothing;
- a dispute blocks the customer's request and both of the provider's answers;
- requests are refused when paid, done, or canceled;
- roles;
- one pending request at a time, and a second answer is refused;
- a replaced creative cannot be replaced again;
- accepting the work withdraws a pending request;
- unknown ids and the reason limit.

These tests run with SQLite foreign keys enforced, as PostgreSQL does, so they also check that
an agreement stores the new version before the request points at it.

`frontend/tests/e2e/creative-replacement.spec.ts` covers:

- the customer's request (with axe);
- the provider's decline (with axe);
- a second request that the provider agrees to;
- a failing proposal;
- the dispute block for both participants.
