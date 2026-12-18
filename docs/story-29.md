# Story #29 — Refund eligible orders to the original payment method

## Source and scope

Epic: Payments and escrow. Backlog priority Must, estimate 5 (ADY-029).
Primary requirements: FR-096–FR-098.

> As a customer, I want eligible order refunds returned to my original payment method, so
> canceled or rejected orders do not leave my funds held.

Acceptance: canceling a paid order cancels the Mono hold; resolving a dispute on an order in
progress with a full refund refunds the charged amount through Mono in full; the order shows
the refund status and that the money goes back to the original card. Refunds of charged
funds take 5–10 business days; when a canceled hold is released is up to the customer's bank.

Releasing holds when an order ends before work starts already existed (FR-096, stories #25
and #26, the start and unpaid timeouts). This story records every release and refund so it
can be shown, adds full refunds of charged payments, and adds the one moderator decision a
charged refund needs: **resolve a dispute with a full refund**. The other dispute outcomes of
FR-054 (paying the provider, a split, more evidence) are [story #32](story-32.md); partial
refunds after a price change are ADY-024 ([story #24](story-24.md)), recorded as refunds
with reason `price_change`.

The SRS v1.2 text of FR-096–FR-098 is not in the repository. This story follows the backlog
wording above; check the requirement texts against the SRS before acceptance.

## Rules

| Situation                                                 | Result                                                              |
| --------------------------------------------------------- | ------------------------------------------------------------------- |
| A paid order is canceled, rejected, or times out          | Mono cancels the hold; refund `hold_release`, `succeeded`           |
| A payment arrives after the order ended                   | The hold is released at once; refund reason `late_payment`          |
| A moderator resolves a dispute with a full refund         | Mono refunds every charge by its charged amount: `charge_refund`    |
| … and a hold of the order is still in place               | That hold is released too (`hold_release`)                          |
| Mono answers a refund with `processing`                   | Refund `pending` until Mono reports it                              |
| Mono reports the refund done, or the invoice `reversed`   | Refund `succeeded`, with the time Mono reported                     |
| Mono reports the refund failed                            | Refund `failed` with Mono's reason, logged as an error              |
| The dispute is resolved                                   | Order `done`, `dispute_outcome = full_refund`; no fee and no payout |
| A participant, or anyone but a moderator or administrator | `403 moderation_required`                                           |
| The order is not disputed (including already resolved)    | `409 order_not_disputed`                                            |
| Mono holds no money of the order and nothing was refunded | `409 nothing_to_refund`                                             |
| Empty decision note, or longer than 2,000 characters      | `422 resolution_note_required` / `_too_long`                        |
| Money is at Mono but no token is configured               | `503 payments_unavailable`; nothing changes                         |
| Mono refuses or cannot be reached                         | `502 payment_provider_error`, logged; the order keeps its state     |
| A retry after a Mono failure                              | Only payments without a pending or succeeded refund are returned    |

Money and state cannot disagree: the order changes only after Mono accepted every release
and refund. When Mono fails part-way, the refunds it already accepted are kept, so a retry
never returns a payment twice. Mono returns money only to the card the customer paid with;
Adify never asks for card or account details for a refund.

A refund request carries the refund's id as Mono's `extRef`, and the refund is followed in
the invoice's `cancelList`. Updates arrive by webhook or, where Mono cannot reach the API,
when an order with a pending refund is opened. A finished refund never changes again, so an
out-of-order webhook cannot undo it.

## API

| Endpoint                                   | Who                      | Result                                     |
| ------------------------------------------ | ------------------------ | ------------------------------------------ |
| `GET /api/v1/orders/{id}`                  | Participants             | `refunds` and `dispute_outcome`, see below |
| `POST /api/v1/orders/{id}/dispute/resolve` | Moderator, administrator | `{"outcome": "full_refund", "note": "…"}`  |
| `GET /api/v1/orders/{id}/dispute`          | Participants             | Adds `resolved_at` and `resolution_note`   |

Each refund has `kind` (`hold_release`, `charge_refund`), `status` (`pending`,
`succeeded`, `failed`), `reason` (`order_ended`, `late_payment`, `dispute_refund`, and
`price_change` from ADY-024),
`amount_uah`, `card`, `failure_reason`, `created_at`, and `completed_at`. `card` is the
masked card Mono reports in `paymentInfo.maskedPan` (`444403******1902`); only the customer
sees it. Opening the order refreshes pending refunds from Mono.

The resolve action answers with the order id, its status, the outcome, and the refunds; it is
written to the audit log as `dispute.resolved` with the refunded amount and the note. The
moderators' dispute view is [story #31](story-31.md), which also refuses the decision until
the counter-evidence period ends; the other outcomes are [story #32](story-32.md).

The Mono client's `cancel_invoice(invoice_id, amount=None, *, ext_ref=None)` releases a hold,
or refunds a charge in full or by `amount`. The Mono mock reports the masked card after
paying, keeps a charge refund `processing` in `cancelList`, and its invoice page gets
**Complete the refund** and **Fail the refund** buttons to stand in for the days a real
refund takes.

## Persistence

Migration `0033` (after the notification migrations `0031`–`0032`) adds the `refunds` table,
`payments.masked_pan`, `orders.dispute_outcome`, and `resolved_at`, `resolved_by_id`, and
`resolution_note` on `order_disputes`. Holds released before this story become succeeded
refunds, so earlier canceled orders show them too (without the card, which was not stored).

## Web

On `/orders/{id}` an order with refunds has a **Refund** section: the amount, a status badge
(**Released**, **Refund in progress**, **Refunded**, **Refund failed**), and where the money
goes: “To your card 4444 03•• •••• 1902, the one you paid with.” for the customer and “To the
customer's card they paid with.” for the provider. A released hold says that nothing was
charged and that when the money is available again depends on the bank; a charge refund says
that it reaches the card in 5–10 business days; a failed refund gives Mono's reason and
points to support.

An order done by a full-refund decision says so in the **Work** section, keeps showing the
dispute with the moderator's date and note, shows a 0 UAH platform fee and payout, and the
summary says the customer gets the charged payment back in full.

## Automated acceptance

`backend/tests/test_refunds.py`: canceling a paid order records the released hold with the
card for the customer only and the extRef sent to Mono; rejecting shows the release; an
unpaid order refunds nothing; a failed release records nothing and a retry releases once; a
late payment is released once as `late_payment`; a moderator's full refund refunds the
charged amount, ends the order done with no fee or payout, records the note and audit entry;
the refund completes from the status API, from a `reversed` webhook, or fails with Mono's
reason and cannot be undone by an older update; Mono answering `success` finishes at once;
every payment of the order is returned (a charge by amount, a hold whole); participants
cannot resolve; only a disputed order, once; a note is required; other outcomes are refused;
an unknown order; no Mono; a Mono failure keeps the dispute and a retry refunds once; nothing
to refund. `test_mono_mock.py` covers the masked card, a full and a partial refund through
the real client, a failed refund requested again, and that a hold is released only whole.
`test_cancel_reject.py`, `test_start_work.py`, and the timeout tests still pass with the
refund records.

The Playwright suite `refunds.spec.ts` covers the customer's view of a released hold (with
axe), a pending and a completed full refund after a dispute, the provider's view without the
card, and a failed refund.

## Manual demo

The Compose stack uses the Mono mock (`http://localhost:8095`).

1. Create an order in a chat and pay it on the mock page with any Luhn-valid card. As the
   customer click **Cancel order** and confirm: **Canceled**, and the **Refund** section shows
   **Released**, the amount, “To your card …”, and that the bank decides when the money is
   available. The invoice status
   `curl -H "X-Token: mono-mock" "http://localhost:8095/api/merchant/invoice/status?invoiceId=…"`
   is `reversed`.
2. Pay another order, start work as the provider, and open a dispute as either participant.
3. As a moderator or the demo administrator of `just seed` (sign in with
   `POST /api/v1/auth/sign-in` for an access token), resolve it with a full refund:
   `curl -X POST -H "Authorization: Bearer …" -H "Content-Type: application/json"
-d '{"outcome": "full_refund", "note": "Not delivered"}'
http://localhost:8000/api/v1/orders/<order id>/dispute/resolve`.
   The order is **Done**; the customer sees **Refund in progress**, 5–10 business days, and
   the card.
4. Open the invoice page `http://localhost:8095/pay/<invoice id>` and click **Complete the
   refund**. Reload the order: **Refunded**. **Fail the refund** on another order shows
   **Refund failed**.

## Open TBDs

- The SRS v1.2 wording of FR-096–FR-098 (see Source and scope).
- Retrying a refund Mono reported as failed: it is shown and logged; an administrator action
  to retry it, and notifying the customer, are not part of this story.
- Mono's `cancelList` is assumed to return the `extRef` sent with a refund; a `reversed`
  invoice completes pending refunds either way.
