# Story #56 — Require a valid creative before work starts

## Source and scope

Sprint 3, priority Must, estimate 3 (ADY-056). Requirement: **FR-124**. User story: as a
provider, I want work to start only when a valid creative is attached, so I don't begin with
unusable material.

The rule applies only when the order's technical-requirements snapshot asks the customer for
creatives (`requirements.requires_creatives`). Uploading and validating creatives is ADY-055
([story #55](story-55.md)); Start work and the start timeout are ADY-021
([story #21](story-21.md)). This story closes the loop between them.

## Rules

| Order                                                       | Start work                                       |
| ----------------------------------------------------------- | ------------------------------------------------ |
| Snapshot requires creatives, no creative stored             | Disabled, hint “No validated creative”; API 409  |
| Snapshot requires creatives, only failing uploads           | Still disabled: a failing upload is never stored |
| Snapshot requires creatives, at least one validated version | Enabled                                          |
| Snapshot does not require creatives                         | Enabled without any creative                     |

A creative is stored only when every check of its validation report passes (story #55), so
“has a stored creative” and “has a validated creative” are the same thing. Which orders
require one is decided when the order is created (story #55, “Which orders require a
creative”): ad offerings in website banners, social media posts, stream ads, and in-app
mobile ads. Sponsored articles, video integrations, and ad requests do not.

**Start timeout.** A paid order that still waits for a validated creative when the start
timeout passes is canceled as before and Mono releases the hold, but with
`cancel_reason = no_validated_creative` instead of `start_timeout`: the provider could not
start, so the page does not blame them. The reason is decided before the hold is released;
a creative attached before the job runs counts.

## API

No new endpoints.

| Endpoint                             | Behaviour                                                                                                |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------- |
| `GET /api/v1/orders/{id}`            | `work_start_blocker` is `No validated creative` on a paid order that needs one; both participants see it |
| `POST /api/v1/orders/{id}/start`     | `409` `no_validated_creative` while blocked; Mono is not called                                          |
| `POST /api/v1/orders/{id}/creatives` | A passing upload clears the blocker in the returned order; a failing one leaves it                       |

New value of `cancel_reason`: `no_validated_creative`. The column is a string, so there is no
migration.

## Web

On `/orders/{id}` of a paid, blocked order:

- the **provider** sees **Start work** disabled with “No validated creative. The customer must
  attach a creative that passes validation before work can start.” as its description;
- the **customer** sees “No validated creative. The provider can start work only after you
  attach a creative that passes validation.”, a link to the **Creatives** section, and the date
  by which to attach it before the order is canceled.

Once an upload passes, the page updates from the upload response: the customer's notice
gives way to “Waiting for the provider to start work by …” and the provider's button is
enabled. An order canceled with `no_validated_creative` says that no creative passed
validation before the start deadline and that Mono released the funds.

## Manual demo

1. `just up`, then `just seed`. As a provider, offer a **website banners** placement; as a
   customer, open a chat on it, let the provider create the order, and pay it on the Mono
   mock page (stories #19–#20).
2. As the provider, open the order: **Start work** is disabled with “No validated creative”.
3. As the customer, upload a 100×100 PNG: the report fails on dimensions and the notice stays;
   the provider's button is still disabled.
4. Upload a 728×90 PNG: it passes; the provider can now click **Start work**.
5. Repeat step 1 for a **sponsored articles** offer: the provider starts work without any
   creative.
6. Pay another banner order without a creative and run
   `just order-timeouts --now <a date 8 days ahead>`: it is **Canceled** with the missing
   creative as the reason.

## Open TBDs

- Which categories require a creative is fixed in code (story #55). An administrator flag per
  category belongs with the category settings of ADY-054 and is a follow-up.
- Orders created before ADY-055 have `requires_creatives: false` in their snapshot and are
  never blocked.
- Notifying the customer that the provider is waiting for a creative is left to the
  notification stories.

## Automated acceptance

`backend/tests/test_creative_before_start.py`: a blocked order refuses Start work for the
provider with `409` and shows the blocker to both participants; a failing upload keeps it
blocked; a valid upload enables Start work and Mono charges the hold; offers in sponsored
articles and video integrations and an ad request start without a creative; the start
timeout cancels a blocked order with `no_validated_creative` and an unblocked one with
`start_timeout`; a creative attached before the job runs counts. Also
`test_start_work.py` and `test_order_creatives.py`.

`frontend/tests/e2e/creative-before-start.spec.ts`: the disabled button and its description
(with axe); an order that needs no creative is started; the customer's notice, a failing
upload that keeps the button disabled for the provider, and a valid upload that enables it;
the cancellation message.
