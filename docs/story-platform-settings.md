# Story — Manage platform settings (ADY-053)

## Source and scope

Epic: Administration. Backlog priority Must, estimate 5.

Primary requirements: **FR-113** (an administrator changes platform settings without a
code change) and **FR-116** (every change is audited with its old and new value).

> As an administrator, I want to change platform settings, so business rules can be
> adjusted without code changes.

## Settings

The defaults, ranges, and units live in code (`platform_settings/service.py`, `SPECS`).
The database keeps only the values an administrator saved, so a setting nobody changed
follows its default.

| Key                              | Group          | Default | Allowed     | Applies                                    |
| -------------------------------- | -------------- | ------- | ----------- | ------------------------------------------ |
| `commission_percent`             | Payments       | 10%     | 0–30%, 0.01 | To orders created after the change         |
| `unpaid_order_timeout_days`      | Order timeouts | 30 days | 1–90        | Read by ADY-027 (not implemented yet)      |
| `paid_order_start_timeout_days`  | Order timeouts | 7 days  | 1–8         | To every paid order, from the next job run |
| `review_auto_complete_days`      | Order timeouts | 14 days | 1–60        | Read by ADY-027 (not implemented yet)      |
| `counter_evidence_business_days` | Disputes       | 3       | 1–15        | Read by ADY-031 (not implemented yet)      |
| `suspension_days`                | Moderation     | 7 days  | 1–365       | Read by ADY-038 (not implemented yet)      |
| `max_listing_attachments`        | Attachments    | 5 files | 1–20        | To the next upload and the listing forms   |
| `max_attachment_size_mb`         | Attachments    | 10 MB   | 1–50        | To the next upload and the listing forms   |

The paid-order start timeout is at most 8 days because Mono cancels an unfinalized hold
after 9 days (FR-132). The commission takes up to two decimal places; every other
setting is a whole number.

Code reads the settings in effect with `current_settings(session)`, which returns a
frozen `PlatformSettings`. A saved value outside a range that has narrowed since is
clamped to the range instead of breaking the reader.

The listing attachment limits were environment variables (`ADIFY_MAX_ATTACHMENTS`,
`ADIFY_MAX_ATTACHMENT_BYTES`) and the start timeout was
`ADIFY_PAID_ORDER_START_TIMEOUT_DAYS`. Those variables are gone; the evidence limits
(`ADIFY_MAX_EVIDENCE_*`) stay environment variables because FR-113 does not list them.

## Commission on orders

An order copies the commission in effect when it is created into
`orders.commission_percent`. A change therefore affects only orders created afterwards:
an order created at 10% still has 10% withheld when it completes after the commission
became 12%.

Every order response now includes `commission_percent`, `platform_fee_uah` (price ×
commission, rounded half up to kopiykas) and `provider_payout_uah` (price − fee). For a
3,000 UAH order: 10% → 300 / 2,700 UAH; 12% → 360 / 2,640 UAH.

## Audit log

Migration `0017` adds a generic `audit_log` table (`actor_id`, `action`, `target_type`,
`target_id`, `details` JSON, `created_at`). A setting change is recorded as
`platform_setting.changed` with target `platform_setting/<key>` and details
`{"old": "10.00", "new": "12.00"}`. A save that leaves a value unchanged records nothing.
The same table now holds the moderation actions, and `/admin/audit` shows all of them
([story #39](story-039.md)).

## API

| Endpoint                             | Who           | Result                                                                    |
| ------------------------------------ | ------------- | ------------------------------------------------------------------------- |
| `GET /api/v1/admin/settings`         | Administrator | Every setting with value, default, range, unit, and `updated_at`          |
| `PATCH /api/v1/admin/settings`       | Administrator | Saves the keys sent; returns every setting                                |
| `GET /api/v1/admin/settings/history` | Administrator | Latest changes, newest first; `?limit=` 1–200, default 50                 |
| `GET /api/v1/settings/public`        | Anyone        | `commission_percent`, `max_listing_attachments`, `max_attachment_size_mb` |

`PATCH` takes any subset of the keys as JSON numbers or decimal strings. Every value is
checked before anything is saved, so one unusable value saves nothing, and every
unusable value is reported at once:

```json
{
  "detail": [
    {
      "loc": ["body", "commission_percent"],
      "msg": "Use 0 to 30%.",
      "type": "setting_out_of_range"
    },
    {
      "loc": ["body", "paid_order_start_timeout_days"],
      "msg": "Use 1 to 8 days. Mono cancels an unfinalized hold after 9 days.",
      "type": "setting_out_of_range"
    }
  ]
}
```

| Status | `type`                   | Cause                                                         |
| ------ | ------------------------ | ------------------------------------------------------------- |
| 401    | `not_authenticated`      | No access token, or `invalid_access_token` for an expired one |
| 403    | `administrator_required` | A customer, provider, or moderator                            |
| 422    | `setting_out_of_range`   | Outside the allowed range                                     |
| 422    | `setting_not_whole`      | A fraction for a whole-number setting                         |
| 422    | `setting_precision`      | More than two decimal places for the commission               |
| 422    | `null_not_allowed`       | `null` sent for a key                                         |
| 422    | `extra_forbidden`        | An unknown key                                                |

## Persistence

Migration `0017` adds `platform_settings` (`key`, `value` Numeric(10,2), `updated_at`),
`audit_log`, and `orders.commission_percent` Numeric(5,2). Existing orders get 10.00, the
commission in effect before this story.

## Web

- `/admin/settings`, linked as **Platform settings** in the header and on **My account**
  for an administrator. Settings are grouped (Payments, Order timeouts, Disputes,
  Moderation, Attachments); every field shows its description, allowed range, the reason
  for a non-obvious limit, and the default.
- Values are checked in the browser with the API's messages before saving, and only
  changed values are sent. A saved change is confirmed as “Platform commission: 10% →
  12%”; an error from the API is shown next to its field.
- **Change history** lists when, which setting, old → new, and the administrator.
- Moderators, customers, and providers see “Administrators only”; guests are asked to
  sign in.
- The order page shows **Platform fee** (“12% · 360 UAH”, “withheld” once the order is
  done) and **Provider receives**.
- The listing forms read the attachment limits from `GET /api/v1/settings/public` and
  fall back to 5 files and 10 MB when the API is unreachable; the API still enforces the
  real limits.

## Demo (acceptance)

1. `just seed`, sign in as `admin@demo.adify.app` / `AdifyDemo123`, open **Platform
   settings**.
2. As `olena.marchenko@demo.adify.app`, order one of Digital Daily's offerings: the order
   page shows **Platform fee 10%**.
3. As the administrator, change **Platform commission** to 12 and save. The history shows
   “Platform commission 10% → 12%” by Adify Admin.
4. Order again as Olena: the new order shows 12% (360 UAH of 3,000), the first still shows
   10%. Completing both withholds 10% and 12%; the backend test takes both orders through
   payment, start, and acceptance.
5. Enter 35 as the commission: “Use 0 to 30%.” Enter 9 as the paid-order start timeout:
   “Use 1 to 8 days. Mono cancels an unfinalized hold after 9 days.” Nothing is saved.
6. Change **Files per listing** to 2: the new-listing form allows two files, and the API
   rejects a third.

## Open TBDs

- The source documents give the commission and the start-timeout limits only. The other
  ranges (90, 60, 15, 365 days, 20 files, 50 MB) are interim choices to confirm.
- Staff accounts cannot be created in the app yet (ADY-052); the seed adds one
  administrator.
- Whether moderators should read the settings (currently no).
- Notifying users when the commission changes.

## Automated acceptance

- `backend/tests/test_platform_settings.py`: defaults and ranges; administrator-only
  access; 10% → 12% with the history entry; 35% and 9 days rejected; several errors in one
  response with nothing saved; precision, `null`, and unknown keys; unchanged values not
  audited; clamping; an order created before the change keeping 10% through acceptance
  while a new one gets 12%; fee rounding; a shorter start timeout moving the deadline and
  the job; attachment limits applied to uploads; the public endpoint.
- `backend/tests/test_listings.py`: attachment count and size limits read from the
  settings.
- `backend/tests/test_seed.py`: the demo administrator.
- `frontend/tests/e2e/platform-settings.spec.ts`: saving 12% with the confirmation and
  history, out-of-range, whole-number, and precision messages without a request, unchanged
  values, API errors next to their field, the page closed to moderators and providers,
  guests, and axe Level A at 360 and 1440 px without horizontal overflow.
- `frontend/tests/e2e/orders.spec.ts`: the platform fee and payout on the order page.
