# Story — Enforce order state transitions and timeouts (ADY-027)

## Source and scope

Sprint 3, priority High, estimate 8 (ADY-027). Requirements: **FR-048–FR-053** and
**FR-132**, with the order state table in SRS Appendix A.1 (Table A.1.1).

> As a participant, I want orders to follow the defined state transitions and timeouts,
> so their status is consistent and predictable.

This story has two backend parts: the FR-053 state machine and the three scheduled order
timeouts. The price-change proposal and acceptance flow itself is **ADY-024**; this story
adds the payment-context fields and transition rules ADY-024 uses, and the additional
payment confirmation path. Dispute endpoints (ADY-030), payouts (ADY-028), and moderator
resolution (ADY-032) remain their own stories, but their transitions are part of the table.

## State machine

Every participant action and every job goes through
`backend/src/adify_api/orders/state_machine.py`. The table is Appendix A.1 extended with
roles, payment context, and first-work-start history.

| Current state                           | Action                    | Actor                      | Target                    |
| --------------------------------------- | ------------------------- | -------------------------- | ------------------------- |
| awaiting payment, initial               | pay (Mono hold confirmed) | system                     | paid                      |
| awaiting payment, any context           | cancel                    | customer                   | canceled                  |
| awaiting payment, any context           | reject                    | provider                   | rejected                  |
| paid                                    | start work                | provider                   | in progress               |
| paid                                    | cancel / reject           | customer / provider        | canceled / rejected       |
| in progress                             | submit for review         | provider                   | in review                 |
| in progress                             | dispute                   | either participant         | disputed                  |
| in review                               | accept work               | customer                   | done                      |
| in review                               | request changes           | customer                   | in review                 |
| in review                               | agree / decline changes   | provider                   | in progress / in review   |
| in review, before the 14-day deadline   | dispute                   | either participant         | disputed                  |
| disputed                                | resolve dispute           | moderator or administrator | done                      |
| disputed                                | request more evidence     | moderator or administrator | disputed                  |
| awaiting payment, additional            | pay the difference        | system                     | the recorded return state |
| paid or awaiting additional before work | start timeout             | system                     | canceled                  |
| awaiting payment, initial, past 30 days | unpaid timeout            | system                     | canceled                  |
| in review, past 14 days                 | auto-complete             | system                     | done                      |

Extra rules enforced in the same place:

- **Role** — only the customer cancels, accepts, or requests changes; only the provider
  rejects, starts work, submits for review, or answers a change request. Either participant
  may dispute. Only staff resolve a dispute.
- **Work-start history** — the first Start work closes cancellation and rejection for good,
  even after a later price change returns the order to awaiting payment. The error is
  `409 work_started` and points to a dispute.
- **Payment context** — awaiting payment is either the initial amount or the difference
  after an accepted increase. An additional payment returns the order to
  `payment_return_status` (paid, in progress, or in review), never blindly to paid.
- **Done** — an order cannot become done while an accepted increase is unpaid. Both
  manual acceptance and the automatic job are rejected (`409 additional_payment_unpaid`).
- **Disputed** — the only transition is a staff decision; a request for more evidence keeps
  the order disputed.
- **Final states** — canceled, rejected, and done accept no action.

`OrderAction.PAY` is a system action. The payment webhook and the payment-status sync use it
so the same rules apply whether Mono calls the webhook or the page asks for the status.

## Timeouts

| Timeout                                   | Requirement    | Applies to                                                 | Result                                                                                                |
| ----------------------------------------- | -------------- | ---------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| Unpaid order, 30 days after creation      | FR-048         | awaiting payment, **initial** context only                 | canceled, `cancel_reason = unpaid_timeout`; open Mono invoices invalidated                            |
| Review, 14 days after submission          | FR-049, FR-050 | in review, no outstanding increase                         | done, `completed_at` set; disputed orders are not in review and never auto-complete                   |
| Start work, 7 days after the initial hold | FR-132         | paid, or awaiting an additional payment before work starts | canceled, `cancel_reason = start_timeout` or `no_validated_creative`; every hold is released/refunded |

The timeout values are the platform settings changed by an administrator (FR-113):
`unpaid_order_timeout_days`, `review_auto_complete_days`, and
`paid_order_start_timeout_days`.

The start timeout counts from the initial hold (`orders.paid_at`) and never restarts after a
price change or additional payment. It also applies while the order is awaiting an
additional payment before work starts; once work has started it never applies. A timeout
that cannot release funds from Mono is logged, leaves the order unchanged, and is retried
on the next run. The order changes only after the money side succeeds.

### Review timer choice

FR-045/FR-049 leave the review timer behaviour during an additional payment TBD. This
story keeps `review_started_at` unchanged when the order leaves in review for an additional
payment and returns, so the 14-day window continues. If the window has already passed when
the order returns to review, the next job completes it. This is documented as an open TBD
below.

## Jobs

```sh
just jobs --job orders      # all three order timeouts
just jobs --job unpaid      # FR-048 only
just jobs --job review      # FR-049 only
just jobs --job start       # FR-132 only
just jobs --now 2026-12-04T12:00:00+00:00  # replay a moment
```

The default `all` also runs the listing jobs. The order job does not need Mono for the
review timeout; if Mono is unavailable, orders whose funds need releasing are left in place
for the next run. The CLI prints each changed order and a summary with the unpaid and
not-started counts and the auto-completed count.

## Persistence

Migration `0028` adds the following columns to `orders`.

- `payment_context` (`initial` or `additional`, default `initial`);
- `payment_return_status` (nullable; the state to return to after the difference is paid);
- `additional_amount_due` (nullable; the difference still to pay).

Existing orders become `initial`, which is correct because no price-change flow existed
before this story.

## API

Order responses now include `payment_context`, `payment_return_status`, and
`additional_amount_due`. `start_deadline` is also returned while an additional payment is
due before work starts, because FR-132 still counts from the initial hold. A timeout
records `unpaid_timeout`, `start_timeout`, or `no_validated_creative` as the cancellation
reason.

The state machine changes the error types of the existing actions only where the rules
become stricter:

| Status | `type`                                                             | Cause                                                              |
| ------ | ------------------------------------------------------------------ | ------------------------------------------------------------------ |
| 409    | `additional_payment_unpaid`                                        | Accepting work or auto-completing with an accepted increase unpaid |
| 409    | `payment_return_state_invalid`                                     | An additional payment has no recorded return state                 |
| 409    | `additional_payment_timeout`                                       | The unpaid-order timeout tried to apply to an additional payment   |
| 409    | `review_window_closed`                                             | A dispute after the 14-day review window                           |
| 409    | `review_not_due`, `review_not_started`                             | Auto-completion before/without a review timer                      |
| 409    | `order_not_disputable`, `order_not_disputed`, `moderator_required` | Dispute transitions                                                |

## Open TBDs

- The price-change proposal/acceptance API is ADY-024; until it lands, only the payment
  context fields, the additional-payment confirmation, and the state-machine rules exist.
  The ADY-027 manual acceptance step that accepts a price increase therefore needs ADY-024.
- Additional-payment deadlines and non-payment outcomes remain TBD in the SRS. This story
  deliberately does not apply the unpaid-order timeout to an additional payment.
- Review-timer behaviour around an additional payment is TBD; this story keeps it running.
- A payout after automatic completion is ADY-028; this story only sets the state and time.
- The order page labels `unpaid_timeout` as a canceled order with nothing charged; the
  richer payment/price-change UI remains ADY-024.

## Automated acceptance

- `backend/tests/test_state_machine.py`: every documented transition, forbidden states and
  roles, final states, work-start history, additional payment context, done blocking, the
  review window, and the disputed rule.
- `backend/tests/test_order_timeouts.py`: unpaid timeout (initial only, open invoice
  invalidated, setting honoured), review completion (due, early, disputed, unpaid increase,
  setting honoured), start timeout (additional payment before work, started order untouched,
  hold released), additional payment return state, and job result counts.
- Existing `test_start_work.py`, `test_cancel_reject.py`, `test_review.py`,
  `test_payments.py`, and `test_platform_settings.py` cover the refactored actions.
- `frontend/tests/e2e/cancel-reject.spec.ts` covers the new `unpaid_timeout` canceled
  message; the Playwright suite still runs the whole order UI.
