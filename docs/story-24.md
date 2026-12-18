# Story #24 — Propose and accept a price change

## Source and scope

Epic: Order workflow. Backlog priority Must (ADY-024). Primary requirement **FR-045**
(SRS v1.2), with FR-038 and FR-039 (hold and charge), FR-049 (review completion), FR-051 (a
disputed order is frozen), and FR-088.

> As either order participant, I want to propose and accept a price change, so the agreed
> price can reflect changes to the work.

ADY-027 already added the FR-045 fields on `orders` (`payment_context`,
`payment_return_status`, `additional_amount_due`), the additional-payment confirmation, and
the state-machine rules that block **done** while an accepted increase is unpaid. This story
adds the proposals themselves, the price history, and the money paths: paying only the
difference, finalizing a hold for a lower price, and refunding part of a charge. Notifying
the other participant (ADY-065) and payouts (ADY-028) are separate stories; the platform fee
and the provider's payout follow the agreed price, so they change with it.

## Rules

Either participant proposes a new price; only the other one accepts or declines it, and the
proposer can withdraw it. One proposal waits for an answer at a time. The money moves at Mono
first; the price and the state change only after Mono succeeded.

| Situation when the change is accepted                     | Result                                                                                                          |
| --------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Awaiting the initial payment                              | The price changes and stays **awaiting payment**; the customer pays the new price. An open Mono page is removed |
| Paid, in progress, or in review, higher price             | **awaiting payment**, context `additional`, the current state recorded as the return state, the difference due  |
| Awaiting an additional payment, any new price             | The amount due is counted again from the new price; the recorded return state is kept                           |
| A price covered by the money at Mono                      | The order returns to its recorded state; nothing more is due                                                    |
| Paid (held), lower price                                  | Stays **paid**; Start work finalizes the holds for the new price and releases what is left                      |
| After work started (charged), lower price                 | Mono refunds the difference at once (newest charge first); the state does not change                            |
| The customer pays the difference before work started      | A second hold; the order returns to **paid**. Start work charges both holds once                                |
| The customer pays the difference after work started       | A debit invoice, charged at once; the order returns to its state without a second Start work                    |
| Accepting the work or the 14-day job while a raise is due | `409 additional_payment_unpaid` / skipped                                                                       |
| The order is disputed                                     | Proposing and accepting: `409 order_disputed` (FR-051). Declining or withdrawing is allowed                     |
| The order is done, canceled, or rejected                  | `409 order_ended`; an unanswered proposal is closed when the order ends                                         |

What is due is always counted from the money at Mono for the order: held invoices, plus
charges less refunds. So the customer never pays the original amount again, and a payment
made on a page that a price change replaced still counts. A hold arriving for such a page
leaves only the rest due.

Errors (all in the `detail[0].type` shape of the order API):

| Status | `type`                                                  | Cause                                                                 |
| ------ | ------------------------------------------------------- | --------------------------------------------------------------------- |
| 403    | `not_order_participant`                                 | Not the customer or the provider (staff included)                     |
| 403    | `own_price_change`                                      | The proposer tries to accept or decline their own proposal            |
| 403    | `not_price_change_proposer`                             | The other participant tries to withdraw                               |
| 404    | `price_change_not_found`                                | Unknown proposal                                                      |
| 409    | `price_change_pending`                                  | Another proposal is waiting for an answer                             |
| 409    | `price_change_answered`                                 | The proposal is already accepted, declined, withdrawn, or closed      |
| 409    | `order_disputed`, `order_ended`                         | The order is disputed (FR-051) or has ended                           |
| 409    | `payment_in_progress`                                   | Mono is processing a payment for the order; try again when it is done |
| 409    | `additional_payment_unpaid`                             | Accepting the work while an accepted increase is unpaid               |
| 422    | `price_unchanged`, `greater_than`, `decimal_max_places` | The same price, not above 0, more than two decimals (≤ 99,999,999.99) |
| 502    | `payment_provider_error`                                | Mono refused; the price is unchanged and the step can be retried      |
| 503    | `payments_unavailable`                                  | Money must move but no Mono token is configured                       |

## API

| Endpoint                                                   | Who                   | Result                           |
| ---------------------------------------------------------- | --------------------- | -------------------------------- |
| `POST /api/v1/orders/{id}/price-changes`                   | Either participant    | `201`, `{ "price_uah": "3500" }` |
| `POST /api/v1/orders/{id}/price-changes/{change}/accept`   | The other participant | `200`; Mono acts first           |
| `POST /api/v1/orders/{id}/price-changes/{change}/decline`  | The other participant | `200`; the price stays           |
| `POST /api/v1/orders/{id}/price-changes/{change}/withdraw` | The proposer          | `200`                            |

All four answer with the order. The order response gains:

- `price_changes`: every proposal, oldest first, with `old_price_uah`, `new_price_uah`,
  `status` (`pending`, `accepted`, `declined`, `withdrawn`, `closed`), `proposed_by`,
  `proposed_at`, `answered_by`, `answered_at`, the provider's payout at the new price, and,
  once accepted, `amount_due_uah` (the difference the customer had to pay) and
  `refunded_uah` (what Mono refunded). An accepted row is the price history: old price, new
  price, proposer, accepting participant, and time.
- `price_change_allowed` (the viewer may propose now) and `price_change_blocker` (why nobody
  can: a dispute or an ended order).
- `amount_due_uah`: the price before the initial payment, the difference after an accepted
  increase, otherwise `null`. `POST /orders/{id}/payment` charges exactly this amount.

Money that goes back is recorded the same way as every other refund of ADY-029
([story #29](story-29.md)): a partial refund of a charge after a lower price is a `refunds`
row of kind `charge_refund` and reason `price_change`, sent with its `extRef` through
`cancel_invoice(invoice_id, amount, ext_ref=…)`; a hold that Start work no longer needs is a
`hold_release` with the same reason. They appear in the order's `refunds` and in the
**Refunds** section, and follow Mono to `succeeded` or `failed` like the others. A refund
that is pending or succeeded counts as returned; a failed one leaves the money charged.
`refunded_uah` in the price history is the sum of the rows one acceptance created.
`create_hold_invoice(..., debit=True)` creates the difference after work started; the Mono
mock supports it and finalizing for less than the hold.

A moderator's full refund (ADY-029) returns only what is left of each charge, so after a
lower price it refunds the rest; the fee and payout of such an order stay 0, and an
unanswered proposal is closed when the dispute is resolved.

## Persistence

Migration `0034` (after ADY-029's `0033`) creates `order_price_changes` (order, old and new
price, status, proposer and time, answering participant and time, amount due, refunded
amount), adds `charged_amount` to `payments` (what Mono charged; less than the invoice when
Start work finalized a hold for a lower price; existing charges get `charged_amount =
amount`), and adds `price_change` to the refund reasons. What was refunded of a payment is
not stored on it: it is the sum of its pending and succeeded `refunds` rows.

## Web

`/orders/{id}` has a **Price** section (`OrderPriceChange.svelte`) for any active order.
**Propose a new price** opens a UAH field checked like the API (positive, two decimals, not
the current price). A waiting proposal shows who proposed what, the provider's payout at that
price, and for the other participant **Accept new price** and **Decline**; the proposer sees
**Withdraw proposal**. Accepting is confirmed in a dialog that says what happens to the
money: the difference the customer pays and the state the order returns to, the reduced
charge at Start work, or the Mono refund. **Price history** lists every answered proposal
with both prices, who proposed and who answered, when, and the difference paid or refunded.
While the difference is due, the payment section explains it, and the customer's button is
**Pay {difference}**. A disputed or ended order shows why the price cannot change.

## Automated acceptance

- `backend/tests/test_price_changes.py`: acceptance 1 (unpaid order, amount due, old page
  removed, a late hold on it), 2–3 (history fields, the difference only, back to paid, one
  Start work charging both holds), 4 (debit after work started, back to in progress, no
  second Start work), 5 (manual acceptance and the auto-completion job blocked, then done
  once paid), 6 (finalize for the lower price, a hold no longer needed released, a partial
  refund, newest charge first), 7 (disputed), and the failure paths: roles, one proposal at a
  time, invalid prices, decline, withdraw, closed on cancel and on done, Mono down, no Mono.
- `backend/tests/test_state_machine.py`: the price actions per state and role and
  `price_change_outcome` for every case.
- `backend/tests/test_mono_mock.py`: partial finalize then refunds of the rest, and a debit
  invoice. `test_price_changes.py` also covers the refund rows (kind, reason, `extRef`), a
  pending refund counting as returned, a failed one leaving the money charged, and a
  full-refund dispute after a lower price returning only the rest with no fee or payout.
- `frontend/tests/e2e/price-change.spec.ts`: propose (with axe), validation before sending,
  accept a higher price and pay the difference (with axe), the refund message, decline,
  withdraw, and a disputed order.

## Manual demo with the Mono mock

Start the stack (`just up`) and `just seed`. Pay with any card number that passes the Luhn
check on `http://localhost:8095/pay/…`; check an invoice with
`curl -H "X-Token: mono-mock" "http://localhost:8095/api/merchant/invoice/status?invoiceId=…"`.

1. Create a 3,000 UAH order in a chat. As the provider propose **3,500**; as the customer
   accept it. The order stays **Awaiting payment** and **Pay 3,500 UAH** is shown.
2. Pay a second 3,000 UAH order. As the provider propose 3,500 and accept as the customer:
   **Price history** shows 3,000 → 3,500, the proposer, the accepting participant, and the
   time; the order is **Awaiting payment** and the payment section says it returns to “paid”.
3. Pay the difference: the Mono page asks for **500 UAH**. After the webhook the order is
   **Paid** again. **Start work** finalizes both invoices (3,000 and 500); nothing is charged
   twice.
4. On a started order accept 4,000: pay **1,000 UAH** (the invoice status is `success` at
   once) and the order is back **In progress** without another Start work.
5. Submit the work for review and accept a higher price. **Accept work** answers that the
   increase must be paid; `just jobs --job review --now <a date 15 days later>` leaves it
   awaiting payment.
6. On a paid order accept 2,500, then **Start work**: the invoice's `finalAmount` is 250000.
   On a started order accept a lower price: the **Refunds** section shows a refund in
   progress with reason “The agreed price was lowered…”, the invoice's `cancelList` has it
   `processing`, and **Complete the refund** on the mock page finishes it.
7. Open a dispute on a started order. The **Price** section says the price cannot change;
   `POST …/price-changes` and `…/accept` answer `409 order_disputed`.

## Open TBDs

- FR-045 leaves the deadline and the outcome of an unpaid additional payment TBD. The
  unpaid-order timeout still applies only to the initial payment; before work starts the
  7-day start timeout (FR-132) still cancels the order and releases every hold. After work
  started an unpaid difference has no deadline; a dispute is the way out.
- The review timer keeps running while the order waits for the difference (the ADY-027
  choice); if the window passed, the next job completes the order once it is paid.
- The SRS does not ask for a reason on a proposal; the participants discuss it in the chat.
- The moderator decision ([story #32](story-32.md)) closes an unanswered proposal when it
  moves a disputed order to done, as accepting the work and the end-before-work paths do here.
- A refund that Mono completes only in part (several charges, one refused) keeps what Mono
  refunded and leaves the price unchanged; retrying refunds only the rest. The history then
  shows the refund of the last attempt only.
- A price-change refund that Mono later reports failed leaves the money charged and the
  price lowered; it is shown as failed in **Refunds** (contact support, as for any failed
  refund). Retrying it automatically is not specified.
- Real Mono partial refunds and partial finalization use the documented `amount` field;
  only the mock has been exercised.
