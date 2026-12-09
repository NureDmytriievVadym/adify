# Story #28 — Release provider funds after completion

## Source and scope

Epic: Payments and escrow. Backlog priority Must (ADY-028).
Primary requirements: FR-057, FR-093–FR-095.

> As a provider, I want funds paid out to my IBAN after an order is done, less the platform
> fee, so I receive payment for completed work.

A provider saves a payout IBAN on the account page. When the customer accepts the work
(story #23), the order gets one payout record: the price less the platform fee fixed when
the order was created (ADY-053), due on the second business day after **done**.

How the money actually reaches the IBAN (a Mono split payment to a sub-merchant or a bank
transfer) is still to be agreed with monobank (FR-058), as are payout retries and failure
handling. Until then a payout stays **scheduled**; nothing is sent.

## Payout IBAN

| Input                                             | Result                                                                               |
| ------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `UA12345`, a foreign IBAN, or 28 or 30 characters | `422 iban_format`: “Enter a Ukrainian IBAN: UA and 27 digits, 29 characters in all.” |
| 29 characters with a wrong check digit            | `422 iban_check_digits`: “This IBAN has a wrong check digit. …”                      |
| A valid IBAN, with spaces or in lower case        | Saved as `UA` + 27 digits, without spaces                                            |
| A customer or staff account                       | `403 not_provider`                                                                   |

The check digits follow ISO 13616 (mod 97), so a mistyped digit is caught before money is
sent to it. The IBAN is returned only to the account itself (`payout_iban` in
`/accounts/me` and the sign-in response); an order shows it masked (`UA57 •••• 6001`).

## Payout record

| When                                       | Payout                                                          |
| ------------------------------------------ | --------------------------------------------------------------- |
| The customer accepts the work, IBAN saved  | `scheduled`, due on the second business day after done          |
| The customer accepts the work, no IBAN yet | `awaiting_iban`, no date                                        |
| The provider saves an IBAN later           | Waiting payouts become `scheduled`, due two business days later |
| The provider changes the IBAN              | Payouts not yet sent use the new IBAN; their dates stay         |

The amounts (`amount`, `platform_fee`, `commission_percent`) are copied when the order is
done, so a later commission change never alters them. For a 3,000 UAH order at 10 %, the
provider receives 2,700 UAH and the platform keeps 300 UAH.

Business days are Monday to Friday on the Kyiv calendar: an order done on Friday evening
UTC that is already Saturday in Kyiv is paid out on Tuesday. Ukrainian public holidays are
not taken into account yet.

An order is done in two ways today, and both create the payout in the transaction that
marks it done (`schedule_payout` in `payouts/service.py`): the customer accepts the work,
or the review window of ADY-027 completes it (`complete_reviewed_orders`). Resolving a
dispute (`resolve_dispute` in the state machine, ADY-032) must call it too; a split
decision will pass the provider's share instead of the full amount.

## API

| Endpoint                              | Who      | Result                                      |
| ------------------------------------- | -------- | ------------------------------------------- |
| `PUT /api/v1/accounts/me/payout-iban` | Provider | `{"iban": "…"}` → the account with the IBAN |
| `GET /api/v1/orders/{id}`             | Provider | `payout` of a done order; `null` otherwise  |

The customer always gets `payout: null`. Migration `0041` adds `accounts.payout_iban` and
the `payouts` table (one row per order). It follows `0022` of ADY-027, which this story is
built on, so ADY-027 is merged first.

## Web

The account page of a provider has a **Payouts** card (`/account#payouts`): the saved IBAN
in groups of four and a form that checks the format and the check digits before sending. A
done order shows the provider a **Payout** section (`OrderPayout.svelte`): what they
receive, the fee, the masked IBAN, and the date. A payout waiting for an IBAN links to the
account page.

## Automated acceptance

`backend/tests/test_payouts.py`: unusable IBANs (format, foreign, too short, wrong check
digit) are rejected and nothing is saved; a valid IBAN with spaces is saved normalized;
customers cannot save one; a done 3,000 UAH order gets a 2,700 UAH payout with a 300 UAH
fee, the masked IBAN, and its due date; the customer never sees the payout; an order not
done has none; a payout waits for the IBAN and is scheduled once it is saved; a changed IBAN
moves scheduled payouts; automatic completion after the review window schedules the payout
too; the due date over weekends and the Kyiv date line. The Playwright
suite `payouts.spec.ts` covers saving an IBAN after the format and check-digit errors (with
axe), no payout card for customers, the scheduled payout on a done order (with axe), the
link to the account page when the IBAN is missing, and the customer's view of a done order.

## Manual demo

1. Sign in as a provider (`sofiia.k@demo.adify.app` / `AdifyDemo123`) and open **Account**.
   Enter `UA12345`: rejected (format). Enter `UA58 3220 0100 0002 6007 2335 6600 1`:
   rejected (check digit). Enter `UA57 3220 0100 0002 6007 2335 6600 1`: saved.
2. Complete an order of 3,000 UAH: the customer pays it on the Mono mock, the provider
   starts work and submits it, the customer clicks **Accept work**.
3. As the provider open the order: **Payout** shows 2,700 UAH, a 10 % fee of 300 UAH, the
   account `UA57 •••• 6001`, and the date two business days after today.
