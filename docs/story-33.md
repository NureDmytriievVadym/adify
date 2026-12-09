# Story #33 — Handle chargebacks through monobank

## Source and scope

Epic: Payments and escrow. Backlog priority Should (ADY-033).
Primary requirement: FR-099.

> As an administrator, I want chargebacks handled through monobank's process, so that a
> disputed card payment freezes the order's funds until it is resolved.

A cardholder can dispute a charged card payment with their bank; monobank then runs the
chargeback. Adify does not decide it, it only records it: an administrator enters the
chargeback for a charged order, which freezes the order's funds and blocks its payout, and
marks it resolved when monobank closes it. Both steps are written to the audit log.

This is separate from Adify's own order disputes (ADY-030–ADY-032): the order's state does
not change, and a done order stays done.

The monobank sandbox sends no chargeback notifications, so recording a chargeback on the
administrator page is also how one is simulated. A webhook from monobank can later call the
same `open_chargeback` service.

## Rules

| Situation                                       | Result                                                                         |
| ----------------------------------------------- | ------------------------------------------------------------------------------ |
| A charged order (Mono charged it at Start work) | Chargeback `open`; `funds_frozen` on the order                                 |
| Its payout is `scheduled` or `awaiting_iban`    | Payout `frozen`, no date                                                       |
| The order is done later, chargeback still open  | The new payout is created `frozen`                                             |
| The provider changes the IBAN while frozen      | The payout uses the new IBAN and stays `frozen`                                |
| Chargeback resolved                             | Funds unfrozen; payout `scheduled` on the 2nd business day, or `awaiting_iban` |
| Order not paid, or paid but only held           | `409 order_not_charged`                                                        |
| Order already has an open chargeback            | `409 chargeback_open`                                                          |
| Chargeback already resolved                     | `409 chargeback_resolved`                                                      |
| Empty reason or note                            | `422`                                                                          |
| Not an administrator                            | `403 administrator_required`                                                   |

A resolved chargeback can be followed by a new one on the same order. The amount is the
charged payment's amount. How the money flows back if monobank decides for the cardholder
(a refund, ADY-029) is outside this story.

## API

| Endpoint                                      | Result                                                                 |
| --------------------------------------------- | ---------------------------------------------------------------------- |
| `GET /api/v1/admin/chargebacks`               | Every chargeback with its order and audit entries, open first          |
| `GET /api/v1/admin/chargebacks/orders`        | The latest 50 charged orders without an open chargeback                |
| `POST /api/v1/admin/orders/{id}/chargebacks`  | `{"reason": "…"}` → `201` the open chargeback                          |
| `POST /api/v1/admin/chargebacks/{id}/resolve` | `{"note": "…"}` → the resolved chargeback                              |
| `GET /api/v1/orders/{id}`                     | `funds_frozen` for both participants; payout `frozen` for the provider |

Audit actions: `chargeback.opened` (`order_id`, `amount`, `reason`) and
`chargeback.resolved` (`order_id`, `note`), with the administrator and the time. Migration
`0042` adds the `chargebacks` table and the `frozen` payout status; it follows `0041` of
ADY-028.

## Web

**Chargebacks** (`/admin/chargebacks`, linked from the header and the staff panel) lists
the chargebacks, each with the amount, payout state, reason, a **Mark resolved** form while
open, and its audit log. Below it, **Record a chargeback** lists the charged orders with a
reason field. The order page shows both participants a notice while the funds are frozen,
and the provider's **Payout** section says “On hold: chargeback open”.

## Automated acceptance

`backend/tests/test_chargebacks.py`: a chargeback freezes the funds and the payout with an
audit entry; resolving unfreezes them and reschedules the payout; the list puts open ones
first; a chargeback before done freezes the payout created later; a payout without an IBAN
waits for it after resolution; a frozen payout follows a changed IBAN; only charged orders,
one open chargeback per order, administrators only, not-found errors, required reason and
note, and the list of chargeable orders. The Playwright suite `chargebacks.spec.ts` covers
recording and resolving on the administrator page with the audit log (with axe), the
moderator's refusal, and the frozen notice on the order page for both participants.

## Manual demo

1. Complete a charged order (see story #28), or just start work on a paid one.
2. Sign in as `admin@demo.adify.app` / `AdifyDemo123` and open **Chargebacks**. Enter a
   reason for the order and click **Record chargeback**: the chargeback shows **Funds
   frozen**, **Payout frozen**, and the audit entry.
3. As the provider, open the order: the frozen notice and “On hold: chargeback open”.
4. As the administrator, enter a note and click **Mark resolved**: the payout is scheduled
   again and the audit log has the second entry.
