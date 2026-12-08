# Story #66 — Retry undelivered notification emails

## Source and scope

Epic: Notifications. Backlog priority Should, estimate 3 (ADY-066).
Primary requirements: COM-003, FR-023, FR-089, FR-102. Builds on [story #44](story-44.md).

> As a user, I want notification emails to arrive even when the mail service is briefly
> unavailable, so I do not miss an event that needs my attention.

COM-003 leaves delivery timing and retry rules TBD. This story is the interim rule until the
SRS settles it: the in-app notification is recorded at once, and its email is retried with
growing delays.

## Rules

| Attempt                    | When it fails                                            |
| -------------------------- | -------------------------------------------------------- |
| 1 (when the event happens) | `failed`, next try in 5 minutes                          |
| 2                          | `failed`, next try in 15 minutes                         |
| 3                          | `failed`, next try in 1 hour                             |
| 4                          | `failed`, next try in 4 hours                            |
| 5                          | `given_up`: no more tries; the in-app notification stays |

A successful attempt records `sent` and the time it was sent. Each delay counts from the
attempt that failed, so a run that comes late does not shorten the next wait.

## Job

`python -m adify_api.jobs --job notifications` (or `just notification-emails`) sends every
`failed` email whose `next_email_at` has passed. A deployment runs it every few minutes with
cron; `--job all` includes it. The inactivity job no longer resends notices itself.

## Persistence

Migration `0032` adds `notifications.next_email_at` (indexed). Emails that had already failed
are due at once after the upgrade.

## Web

The **Notifications** page shows “Email not delivered yet; we will try again” while retries
remain and “Email could not be delivered” once they are used up.

## Automated acceptance

`backend/tests/test_notification_retries.py`: a failed email is scheduled 5 minutes ahead,
not sent early, and sent once due; the delays grow 5, 15, 60, 240 minutes and the fifth
failure gives up; the in-app notification stays after giving up; the jobs entry point
retries due emails. `backend/tests/test_expiry.py`: a failed inactivity notice is sent by
the notifications job without a second in-app notice.
`frontend/tests/e2e/notifications.spec.ts`: the given-up note.

## Manual demo

1. `just up-detached --wait`, `just seed`, then `docker compose stop mailpit`.
2. Trigger a notification (for example start a chat on someone's listing): it appears on the
   owner's **Notifications** page with “Email not delivered yet; we will try again”.
3. `docker compose start mailpit`, then `just notification-emails --now <5 minutes later>`:
   the email arrives in Mailpit and the page shows “Also sent by email”.
