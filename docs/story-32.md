# Story #32 — Resolve a dispute with a recorded decision

## Source and scope

Sprint 3, epic Disputes and moderation, estimate 13 (ADY-032). Requirements: **FR-054** (the
moderator's decision on a dispute), **FR-091**, and **FR-097** (refunds of a decided dispute).

> As a moderator, I want to decide a dispute with a written reason, so held funds can be
> released, refunded, or split appropriately.

Builds on opening a dispute ([story #30](story-30.md)), the counter-evidence period and the
moderators' dispute view ([story #31](story-31.md)), the full refund of
[story #29](story-29.md), payouts ([story #28](story-28.md)), and partial refunds after a
price change ([story #24](story-24.md)). The decisions follow the Dispute policy
([story #47](story-47.md)).

## Rules

A moderator or administrator decides only after the counter-evidence period has ended
(story #31), and every decision has a written reason (up to 2,000 characters) that both
participants see.

| Decision                    | Order    | Money                                                                                 |
| --------------------------- | -------- | ------------------------------------------------------------------------------------- |
| Release to the provider     | done     | Nothing goes back; a payout of the price less the platform fee is scheduled           |
| Refund the customer in full | done     | Mono refunds every charge (story #29); no payout, no fee                              |
| Split, provider's share N % | done     | Mono refunds the price less N % of it; the provider is paid N % less the platform fee |
| Ask for more evidence       | disputed | Nothing changes; a new counter-evidence period starts                                 |

| Situation                                                     | Result                                                        |
| ------------------------------------------------------------- | ------------------------------------------------------------- |
| No reason, or only spaces                                     | `422 resolution_note_required` ("Explain the decision.")      |
| Reason over 2,000 characters                                  | `422 resolution_note_too_long`                                |
| Split without a share, or a share outside 1–99                | `422 split_share_required` / `422 split_share_invalid`        |
| A share with a release or a full refund                       | `422 split_share_not_allowed`                                 |
| Before the counter-evidence period ends                       | `409 counter_evidence_period_open` (also for asking evidence) |
| The order is not disputed, or already decided                 | `409 order_not_disputed`                                      |
| A participant tries to decide                                 | `403 moderation_required`                                     |
| Mono fails during a refund                                    | `502 payment_provider_error`; the order stays disputed        |
| Mono is not configured, and the decision refunds money        | `503 payments_unavailable`; a release does not need Mono      |
| An earlier failed attempt already refunded more than the plan | `409 refund_already_made` with the amount already returned    |
| The charges hold less than the refund                         | `409 nothing_to_refund`                                       |

**Split amounts.** The provider's share is the price times N %, rounded half up to the
kopiyka; the customer gets the rest, so the two always add up to the price. The platform
fee (the commission fixed when the order was created) is taken only from the provider's
share: a 3,000 UAH order split 70/30 refunds 900 UAH, and pays the provider 2,100 − 210 =
1,890 UAH. A refund goes to the newest charge first, so a paid price increase is returned
before the initial payment; a charge refunded in part stays charged for the rest.

**Retries.** Money goes back through Mono before the order changes. If Mono fails part way,
what it already refunded is kept and the order stays disputed. Trying again refunds only
what is still due; a decision that would return less than that is refused.

**Done.** A final decision records who decided, when, and why; sets the order's
`dispute_outcome` and `dispute_refund_amount`; marks the order done with `completed_at`;
and closes an unanswered change request, creative replacement, or price change, as
accepting the work does. A release or a split schedules the provider's payout as accepted
work does (story #28); a chargeback still freezes it. Both participants can then review each
other.

**More evidence.** The order stays disputed. `evidence_due_at` moves to a new deadline,
counted from now with the platform setting **Counter-evidence period** (3 business days by
default) as in story #31, and the request is kept with its reason. Until the new deadline
both participants can add evidence, including the one who opened the dispute; after it the
moderator decides, or asks again.

**Notifications.** Both participants get an in-app notification and an email:
"A moderator asked for more evidence" with the reason and the new deadline in Kyiv time, or
"A moderator decided the dispute" with what happens to the money and the reason. A mail
outage never undoes the decision. Every decision is in the audit log: `dispute.resolved`
with the outcome, the refunded amount, the provider's share, and the reason, or
`dispute.evidence_requested` with the reason and the new deadline.

## API

| Endpoint                                            | Who                      | Result                                                                         |
| --------------------------------------------------- | ------------------------ | ------------------------------------------------------------------------------ |
| `POST /api/v1/orders/{id}/dispute/resolve`          | Moderator, administrator | `outcome` (`full_release`, `full_refund`, `split`), `note`, `provider_percent` |
| `POST /api/v1/orders/{id}/dispute/evidence-request` | Moderator, administrator | `note`; answers with the dispute and its new `evidence_due_at`                 |
| `POST /api/v1/orders/{id}/dispute/counter-evidence` | Participants             | After a request for more evidence, also the one who opened the dispute         |
| `GET /api/v1/orders/{id}/dispute`                   | Participants             | Adds `evidence_requests`, `outcome`, `refund_uah`, `provider_share_uah`        |
| `GET /api/v1/moderation/disputes/{order_id}`        | Moderator, administrator | The order now has `commission_percent`, so a decision can be previewed         |
| `GET /api/v1/orders/{id}`                           | Participants             | Adds `dispute_refund_uah`; the fee and payout follow the provider's share      |

The resolve action answers with the order id, its status, the outcome, `refund_uah`,
`provider_share_uah`, and the refunds.

## Persistence

Migration `0048` adds `orders.dispute_refund_amount` (the part of the price a decision
returns to the customer; set to the price for disputes already refunded in full) and the
table `order_dispute_evidence_requests` (dispute, moderator, reason, time, new deadline).
`DisputeOutcome` gains `full_release` and `split`; the column is text, so no enum changes.

## Web

- **Dispute view** (`/staff/disputes/<order>`): **Decision** offers **Release to the
  provider** (with the payout after the fee), **Refund the customer in full**, **Split the
  money**, and **Ask for more evidence**, then **Reason for the decision** ("Both
  participants see it"). A split asks for **Provider's share, %** and shows both parts and
  the payout as it is typed. Every decision is confirmed in a dialog that names the amounts.
  While a period runs, the options, the reason, and **Decide** are disabled with the deadline
  as the button's description; requests for more evidence are listed with their deadlines.
  A decided dispute shows the outcome, the amounts, and the reason.
- **Order page.** The Dispute section shows the moderator's requests, and after one both
  participants can add evidence (**Add evidence** for the one who opened the dispute).
  A decided dispute shows what happens to the money and the reason; the Work section and the
  payment summary follow the outcome, and the fee is shown as withheld unless the customer
  got everything back. The Refund section names a split's refund as the customer's part.

## Open TBDs

- The platform fee on a split is taken from the provider's share only; the SRS does not say.
- A split is set in whole percent of the price; amounts in UAH are not offered.
- A request for more evidence goes to both participants; the moderator cannot address one.
- Public holidays in the business-day count, as in story #31.

## Automated acceptance

`backend/tests/test_dispute_decisions.py`:

- **A, release:** done, the payout scheduled at 2,700 UAH with a 300 UAH fee, no Mono call,
  the decision and the audit entry.
- **B, full refund:** done, the 3,000 UAH refund, no payout.
- **C, 70/30 split:** done, 900 UAH refunded through Mono, the charge kept for the rest, a
  210 UAH fee and a 1,890 UAH payout; the newest charge refunded first; the rounding of the
  two parts.
- **D, more evidence:** still disputed with a new 3-business-day deadline; both participants
  notified in the app and by email; both can add evidence; the decision waits for the new
  deadline, and so does a second request.
- **No reason:** refused for every decision; nothing changes and Mono is not called.
- The share rules, retries after a Mono failure, refusing to return less than already
  refunded, deciding without Mono, and who may ask for evidence.

`backend/tests/test_refunds.py` keeps the full refund of story #29, now with the provider's
share in the audit entry.

`frontend/tests/e2e/dispute-decisions.spec.ts`: releasing, refunding in full, and splitting
70/30 with the preview, the confirmation, and the request body; an invalid share; asking for
more evidence and the disabled decision with the new deadline; the participant who opened the
dispute adding evidence after the request; the split shown to a participant on the order
page; no decision without a reason. The dispute view and the order page pass axe (`wcag2a`,
`wcag21a`). `dispute-counter-evidence.spec.ts` follows the new decision form.

## Manual demo

1. `just up-detached --wait`, `just seed`. As customers, open disputes on four orders in
   progress (A–D). Move their periods back so they can be decided without waiting:
   `UPDATE order_disputes SET evidence_due_at = now() WHERE order_id = '<order id>';`
2. Sign in as the demo administrator and open **Staff panel → Disputes**.
3. Dispute A: **Release to the provider** with a reason. The order is done and the provider's
   order page shows the scheduled payout.
4. Dispute B: **Refund the customer in full**. The order is done and the customer's order
   page shows the refund through Mono.
5. Dispute C: **Split the money**, 70 %. The preview shows 900 UAH back and a 1,890 UAH
   payout; after confirming, the order is done with both amounts recorded.
6. Dispute D: **Ask for more evidence**. The order stays disputed, both participants get the
   notification and the email (Mailpit, http://localhost:8025), and the decision is disabled
   until the new deadline.
7. Try any decision with an empty reason: "Explain the decision." and nothing is sent.
