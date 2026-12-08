# Story #38 — Warn, suspend, or ban accounts

## Source and scope

Epic: Account moderation. Backlog priority Must (ADY-038).
Primary requirements: FR-067, FR-068, FR-104.

> As a moderator, I want to warn, suspend, or permanently ban an account, so I can enforce
> marketplace rules.

Moderators and administrators act on customer and provider accounts on **Account actions**
(`/staff/accounts`, linked from the staff panel). Staff accounts are managed by
administrators on the staff accounts page (story #52) instead. Every step needs a reason
and is written to the audit log.

## Steps

| Step             | Effect                                                                                          |
| ---------------- | ----------------------------------------------------------------------------------------------- |
| Warn             | The warning and its reason show on the user's account page; nothing else changes                |
| Suspend          | Status `suspended` until now + the suspension duration (platform setting, 7 days); sessions end |
| Ban              | Status `banned`; the email and phone go to `account_bans`; sessions end                         |
| Lift (reinstate) | An upheld appeal: back to `active`, the ban's contacts are released                             |

A suspension ends by itself: at the first sign-in or request after `suspended_until`, the
account is active again. A suspended user is told until when at sign-in; a banned user is
told to appeal to the support email (`ADIFY_SUPPORT_EMAIL`, `support@adify.local` locally).

Registration with a banned email or phone is refused with `email_banned` or `phone_banned`
(this check already existed, story #1). Appeals are reviewed by a different moderator or an
administrator: a moderator who suspended or banned an account cannot lift it
(`403 different_moderator_required`); an administrator can.

| Refused                                | Error                     |
| -------------------------------------- | ------------------------- |
| A staff account                        | `409 staff_account`       |
| Suspend a suspended account            | `409 account_suspended`   |
| Warn, suspend, or ban a banned account | `409 account_banned`      |
| Lift an active account                 | `409 account_active`      |
| Customer or provider                   | `403 moderation_required` |
| Empty reason                           | `422`                     |

## API

| Endpoint                                          | Who                              |
| ------------------------------------------------- | -------------------------------- |
| `GET /api/v1/moderation/accounts?q=`              | Moderator, administrator         |
| `GET /api/v1/moderation/accounts/{id}`            | Moderator, administrator         |
| `POST /api/v1/moderation/accounts/{id}/warn`      | Moderator, administrator         |
| `POST /api/v1/moderation/accounts/{id}/suspend`   | Moderator, administrator         |
| `POST /api/v1/moderation/accounts/{id}/ban`       | Moderator, administrator         |
| `POST /api/v1/moderation/accounts/{id}/reinstate` | Another moderator, administrator |
| `GET /api/v1/accounts/me/warnings`                | The account itself               |

Actions take `{"reason": "…"}` and return the account with its moderation history. Audit
actions: `account.warned`, `account.suspended` (with `ends_at`), `account.banned`,
`account.reinstated`. Migration `0023` adds `accounts.suspended_until` and the
`account_sanctions` table.

## Automated acceptance

`backend/tests/test_sanctions.py`: a warning on the account; a suspension that blocks sign-in
and current sessions, then ends after 7 days on a moved clock; the suspension length from
the platform setting; a ban that refuses the same email and the same phone; appeals reviewed
by another moderator, or the administrator; refused steps; staff accounts; roles; search
and history; audit entries; required reason. The Playwright suite `sanctions.spec.ts`
covers warning and suspending (with axe), a confirmed ban the same moderator cannot lift,
another moderator lifting it, the warning on the account page (with axe), the refusal for
customers, and the suspended message at sign-in.

## Manual demo

1. Sign in as `admin@demo.adify.app` / `AdifyDemo123`, open **Staff panel → Account
   actions**, choose **Digital Daily**, enter a reason, and click **Warn**. Sign in as
   `digital.daily@demo.adify.app`: the account page shows the warning.
2. As the administrator, **Suspend** Digital Daily: signing in as them says “suspended until
   …”. To move the clock, set `suspended_until` in the past
   (`UPDATE accounts SET suspended_until = now() - interval '1 minute' WHERE email = '…'`),
   then sign in again: access is restored.
3. **Ban permanently** Pocket Studio, then register with `pocket.studio@demo.adify.app` and
   any new phone, then with a new email and Pocket Studio's phone: both are refused.
