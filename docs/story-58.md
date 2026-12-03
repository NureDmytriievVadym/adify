# Story #58 — Generate UTM tracking links

## Source and scope

Epic: Placement specifications and creative validation. Sprint 3, priority High (ADY-058).
Primary requirements: **FR-126**, SRS §3.2.10.4 (output "Tracking link with UTM
parameters"), §3.2.10.5 (a destination link that is not https or is longer than 2,048
characters is rejected), §3.4.7 (attributes of the tracking link), glossary "UTM parameters".

> The customer may provide a destination link for the order. The system shall accept only
> https links of up to 2,048 characters and shall generate a tracking link with the UTM
> parameters `utm_source=adify`, `utm_medium=<ad category>`, and
> `utm_campaign=<order identifier>`. (FR-126)

A UTM link is an ordinary link with `utm_*` query parameters. Analytics tools such as Google
Analytics read them, so the customer can tell which visits came from the ad bought through
Adify (the SRS excludes Adify's own campaign analytics from the MVP).

The customer saves the link the ad should lead to on the order page. Adify shows both
participants the **tracking link** built from it, ready to copy into the ad.

Out of scope: uploading creatives and their validation (ADY-055), the ad preview (ADY-057)
and requiring a creative before work starts (ADY-056). SRS §3.3.8 step 3.4 generates the
link when a creative with a destination link passes validation. Creatives do not exist yet,
so the link is kept on the **order**, exactly as FR-126 words it; ADY-055 can attach the same
link to a creative later.

## Rules

| Situation                                                                                 | Result                                    |
| ----------------------------------------------------------------------------------------- | ----------------------------------------- |
| The order's customer saves an `https://` link of up to 2,048 characters                   | `200`; the order shows both links         |
| `null`, an empty or blank value                                                           | `200`; the link and tracking link go away |
| Not `https` (`http`, `ftp`, `javascript:`, no scheme)                                     | `422 destination_not_https`               |
| More than 2,048 characters                                                                | `422 destination_too_long`                |
| No host, whitespace or control characters, credentials (`user:pass@`), a non-numeric port | `422 destination_invalid`                 |
| The provider, or any user who is not the customer                                         | `403 not_order_customer`                  |
| Anyone outside the order                                                                  | `403 not_order_participant`               |
| The order is disputed, done, canceled, or rejected                                        | `409 destination_locked`                  |
| Not signed in, or email/phone not verified                                                | `401` / `403 verification_required`       |
| Extra or missing fields                                                                   | `422`                                     |

The link can be changed while the order is awaiting payment, paid, in progress, or in review.
The SRS does not say when it freezes; a dispute freezes what the parties agreed (§3.2.8) and
a finished order has nothing left to advertise, so those states lock it (see Open TBDs).

## The tracking link

The tracking link is **derived on every read** from the saved link, the order's category and
its id, so it cannot go stale. Only the destination link is stored.

- `utm_source=adify`, `utm_medium=<category slug>` from the order's requirements snapshot
  (for example `website-banners`), and `utm_campaign=<order id>`.
- Other query parameters, their order and encoding, and the `#fragment` are kept.
- UTM parameters already on the link (`utm_source`, `utm_medium`, `utm_campaign`, any letter
  case) are **replaced**, so attribution always points to Adify; other `utm_*` parameters such
  as `utm_term` and `utm_content` are left alone.
- A link without a path gets `/`: `https://example.com` becomes `https://example.com/?utm_…`.

```text
https://example.com/p?ref=a&utm_source=x#top
→ https://example.com/p?ref=a&utm_source=adify&utm_medium=website-banners&utm_campaign=<order id>#top
```

## API

| Endpoint                                   | Result                                                                |
| ------------------------------------------ | --------------------------------------------------------------------- |
| `PUT /api/v1/orders/{id}/destination-link` | Body `{"destination_url": "https://…" \| null}`; answers the order    |
| `GET /api/v1/orders/{id}` and the lists    | Now include `destination_url`, `tracking_url`, `destination_editable` |

`destination_editable` tells the viewer whether they may change the link: it is `true` only
for the order's customer while the order is not locked, so clients do not repeat the rule.

## Persistence

Migration `0019` adds the nullable `orders.destination_url` (`VARCHAR(2048)`).

## Web

The order page has a **Destination link** section.

- The customer sees a field ("Where should the ad lead?"), **Save link** or **Update link**,
  and **Remove link**. The browser checks the same rules before sending, shows the message
  below the field and moves focus to it; a refusal from the API is shown the same way.
- Once a link is saved, both participants see the **Tracking link** in a copyable box with a
  **Copy tracking link** button and a short explanation of the parameters.
- The provider sees the customer's link read-only. When there is no link and the viewer
  cannot edit it, the section is not shown. Locked orders show the links without the form.

## Open TBDs

- When the link freezes. FR-126 does not say; disputed and ended orders lock it here.
- Whether the provider should be told when the link changes (notifications are ADY-044).
- Whether the link belongs to a creative as well as to the order (§3.3.8 step 3.1); see
  Source and scope.
- Platform-wide destination-link rules mentioned in FR-121 (prohibited words and the like)
  are not applied yet; they arrive with creative validation (ADY-055).

## Automated acceptance

`backend/tests/test_order_destination.py` covers saving and reading the link, the exact
tracking link, kept parameters and fragment, replaced UTM parameters, links without a path,
trimming, every rejected link type, the 2,048-character limit on both sides, removal, extra and
missing fields, locked and open states, the provider and strangers, and authentication.
`frontend/tests/e2e/order-destination.spec.ts` saves, updates and removes the link against a mocked
API, checks the tracking link and copying, browser validation and API errors, the provider's
read-only view, the hidden section, the locked order, and runs axe on the section.
