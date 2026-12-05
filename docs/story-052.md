# Story — Manage moderator and administrator accounts (ADY-052)

## Source and scope

Sprint 3, priority High, estimate 5 (ADY-052). Requirements: **FR-109** (administrator
accounts only through bootstrap or an existing administrator), **FR-110** (administrators
have every moderator permission), **FR-111** (create, deactivate, and reactivate staff and
trigger a password reset), **FR-112** (the last active administrator cannot be
deactivated), **FR-117** (staff tools are web-only), and **NFR-SEC-005** (staff roles,
audit, and administrator-only audit access).

Out of scope: the moderation actions themselves — reports, content removal, warnings,
suspensions, bans, and dispute decisions — belong to ADY-031–ADY-039. This story provides the
staff accounts, the web-only staff panel they open, and the audit trail those actions will
extend. Platform settings, categories, and validation rules already have their own pages.

## Staff roles and accounts

| Role            | Created by                                 | Can open                           |
| --------------- | ------------------------------------------ | ---------------------------------- |
| `moderator`     | An administrator at `/admin/staff`         | `/staff` (moderation panel)        |
| `administrator` | The bootstrap command, or an administrator | `/staff` and every `/admin/*` page |

Public registration accepts `customer` and `provider` only. A request with `moderator` or
`administrator` is rejected with `422 literal_error` before an account is created.

A staff account has a display name, email, Ukrainian phone, role, and an initial password
set by the administrator. The email and phone count as verified because an administrator
vouches for them; the email receives password-reset links. The administrator shares the
initial password securely, or uses **Send password reset** to email a single-use link.

### Deactivation

Deactivation sets the account status to `suspended` and records `deactivated_at`.
Sign-in and refresh are refused immediately, and the next request with an old access token
is refused too because every request checks the account status. Refresh tokens are revoked
at deactivation.

A moderation suspension also uses the `suspended` status but leaves `deactivated_at` empty.
The staff panel only reactivates accounts with `deactivated_at` set, so it can never undo a
moderator's suspension. Banned accounts cannot be reactivated through staff management.

### Last active administrator (FR-112)

At least one active administrator must remain. Deactivation is refused with `409
last_active_administrator` when the target is the only administrator with status `active`.
The check locks the active administrator rows in a stable order, so two concurrent
deactivations cannot remove the last two administrators.

## Bootstrap (FR-109)

A fresh deployment creates its first administrator from the server:

```sh
ADIFY_BOOTSTRAP_PASSWORD='choose-a-strong-one' just bootstrap-admin \
  --email admin@example.com \
  --display-name "Adify Administrator" \
  --phone +380671234567
```

Without the environment variable the command prompts twice and hides the password. It
refuses when an active administrator already exists, so it cannot quietly add another one;
from then on administrators create staff at `/admin/staff`. It also refuses an email or
phone that already belongs to any account.

`just seed` still creates the local demo administrator (`admin@demo.adify.app`, password
`AdifyDemo123`). That is the shortcut for reviewing the staff page; to review the bootstrap
itself, use a fresh database volume, because the seeded database already has an active
administrator and the command will correctly refuse.

## Audit (FR-116, NFR-SEC-005)

Every staff action is written to `audit_log` in the same transaction as the change, with the
acting administrator, account, and old and new state:

| Action                                   | When                                                  |
| ---------------------------------------- | ----------------------------------------------------- |
| `staff_account.bootstrapped`             | The CLI creates the first administrator               |
| `staff_account.created`                  | An administrator creates a moderator or administrator |
| `staff_account.deactivated`              | A staff account is deactivated                        |
| `staff_account.reactivated`              | A staff account is reactivated                        |
| `staff_account.password_reset_requested` | A reset link is issued                                |

`GET /api/v1/admin/staff/history` returns the latest entries to administrators only, and
`/admin/staff` shows them under **Staff change history**. The general moderator-action log
and its administrator-only page are described in
[story #39](story-039.md).

## API

| Endpoint                                       | Who           | Result                                                  |
| ---------------------------------------------- | ------------- | ------------------------------------------------------- |
| `GET /api/v1/admin/staff`                      | Administrator | Every moderator and administrator, administrators first |
| `POST /api/v1/admin/staff`                     | Administrator | `201`, the new staff account                            |
| `POST /api/v1/admin/staff/{id}/deactivate`     | Administrator | `200`, status `suspended` and `deactivated_at` set      |
| `POST /api/v1/admin/staff/{id}/reactivate`     | Administrator | `200`, status `active` and `deactivated_at` cleared     |
| `POST /api/v1/admin/staff/{id}/password-reset` | Administrator | `202`, a single-use link emailed                        |
| `GET /api/v1/admin/staff/history`              | Administrator | Latest staff actions, newest first; `?limit=` 1–200     |

`last_active_administrator` in the list response marks the one account FR-112 protects.

| Status | `type`                                              | Cause                                           |
| ------ | --------------------------------------------------- | ----------------------------------------------- |
| 403    | `administrator_required`                            | A customer, provider, or moderator              |
| 404    | `staff_not_found`                                   | No staff account with that id                   |
| 409    | `email_taken`, `phone_taken`                        | A contact already belongs to an account         |
| 409    | `last_active_administrator`                         | Deactivating the only active administrator      |
| 409    | `staff_already_deactivated`, `staff_already_active` | Repeating an action                             |
| 409    | `staff_suspended`                                   | A moderation suspension, not staff deactivation |
| 409    | `staff_not_active`                                  | A password reset for a deactivated account      |
| 422    | `phone_not_ukrainian`, `password_policy`            | The registration rules for staff data           |

## Persistence

Migration `0021` adds the nullable `accounts.deactivated_at`. The role and status columns
already support `moderator` and `administrator`; no other schema change is needed.

## Web

- `/admin/staff` is linked as **Staff accounts** for an administrator. It lists staff
  accounts, creates a moderator or administrator, deactivates and reactivates accounts,
  emails reset links, and shows the staff change history. The last active administrator's
  **Deactivate** button is disabled with the reason.
- `/staff` is the web-only staff panel (FR-117). A moderator sees the **Moderation panel**
  with the permissions from FR-103; an administrator also sees links to Staff accounts,
  Platform settings, Categories, and Validation rules.
- The header shows **Staff panel** and the administration links for an administrator, and
  **Moderation panel** for a moderator. The account page links to the same places.

The panel describes the moderation permissions but does not implement the moderation
actions; those pages arrive with their own stories. This story deliberately adds no
Android code: staff functions are not part of the Android application.

## Open TBDs

- The SRS does not specify staff-account fields beyond the general account attributes. This
  story requires a display name, email, Ukrainian phone, and role, matching the account
  model and the rest of the application.
- The SRS does not say how the first staff password is chosen. The administrator sets an
  initial password and can email a reset link; there is no invitation-email flow yet.
- The staff account is marked email- and phone-verified because an administrator created
  it. There is no separate staff verification flow.
- A moderation suspension and a staff deactivation share the `suspended` status;
  `deactivated_at` distinguishes them. If a future story needs a distinct status, that is a
  schema change.
- Only staff-account actions are shown on this page. The full moderator/administrator audit
  log is on `/admin/audit` ([story #39](story-039.md)).

## Automated acceptance

- `backend/tests/test_staff_accounts.py`: bootstrap, registration refusal, create, sign-in,
  deactivate/reactivate, immediate session block, last-administrator protection, reset
  email, moderation suspension distinction, audit history, validation.
- `frontend/tests/e2e/staff-accounts.spec.ts`: the administrator's staff page, last-admin
  protection, reset notice, moderator panel, non-staff refusal, accessibility.
- Bootstrap behavior is also exercised by the backend service tests; the CLI itself is a
  thin argument and password wrapper.

## Manual acceptance

With the local stack running (`just up-detached`) and seeded (`just seed`), sign in at
http://localhost:5173/sign-in as `admin@demo.adify.app` / `AdifyDemo123`:

1. Open **Staff accounts**. The seeded administrator is listed as the last active one, so
   its **Deactivate** button is disabled with the FR-112 reason.
2. Create a moderator with any demo email, a Ukrainian phone, and an initial password. The
   new account is active immediately; sign in as it in a private window and open
   **Moderation panel**.
3. Deactivate the moderator from the administrator's page. Signing in as the moderator now
   shows the suspended-account error. Reactivate it and sign-in works again.
4. Press **Send password reset**; Mailpit at http://localhost:8025 receives the link.
5. Try `just bootstrap-admin ...` against the seeded database. It refuses, because an
   active administrator already exists — the expected FR-109 behavior.

To see the bootstrap create the first administrator, use a fresh database rather than the
seeded one:

```sh
docker compose exec -T postgres psql -U adify -d postgres \
  -c "CREATE DATABASE adify_bootstrap_demo;"
docker compose exec -T -e ADIFY_DATABASE_URL="postgresql+psycopg://adify:adify-local-only@postgres:5432/adify_bootstrap_demo" \
  backend alembic upgrade head
docker compose exec -T -e ADIFY_DATABASE_URL="postgresql+psycopg://adify:adify-local-only@postgres:5432/adify_bootstrap_demo" \
  backend python -m adify_api.bootstrap_admin --email first@example.com \
  --display-name "First Admin" --phone +380671230000 --password secret123
docker compose exec -T postgres psql -U adify -d adify_bootstrap_demo \
  -c "SELECT email, role, status FROM accounts;"
docker compose exec -T postgres psql -U adify -d postgres \
  -c "DROP DATABASE adify_bootstrap_demo;"
```
