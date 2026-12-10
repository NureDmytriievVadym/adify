# Story #44 — Account and marketplace notifications

## Source and scope

Epic: Notifications. Backlog priority Must, estimate 13 (ADY-044).
Primary requirements: COM-003, FR-023, FR-089, FR-102.

> As a user, I want relevant account and marketplace notifications, so I know when an event
> requires my attention.

The story adds the notification record, its email copy, the **Notifications** page, and the
three COM-003 events. Disputes (ADY-030) and the report workflow (ADY-036) are not merged
yet, so this story provides the calls they make when their events happen; the listing
inactivity notice is wired in now. Android push is #60. The MVP has no read or unread state.

## How a notification works

`notifications.service.notify(session, account, kind, title, body, link)`:

1. stores a `notifications` row for the recipient: that row is the record that they were
   notified and is what the **Notifications** page shows;
2. emails a copy to the account's address, with the link turned into a full URL
   (`ADIFY_WEB_BASE_URL`), through the existing Gmail / Mailpit sender;
3. records the email outcome on the same row: `sent`, or `failed` with the error.

A failed email never undoes the in-app notification. Delivery timing and retry rules are TBD
in COM-003; [story #66](story-66.md) retries failed emails of every kind on a schedule.

## Events

| Event                                              | Requirement | Recipient                                    | Call                                                             | Link                                        |
| -------------------------------------------------- | ----------- | -------------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------- |
| Listings expire after 3 months of owner inactivity | FR-023      | The owner, one notice for all their listings | `notify_listings_expired` (from `notify_inactive_owners`)        | The listing, or **My listings** for several |
| An order is disputed                               | FR-089      | The other participant                        | `notify_dispute_opened(order_id, order_title, opened_by, other)` | The order                                   |
| A report is resolved or dismissed                  | FR-102      | The reporting user                           | ADY-036 report workflow                                          | None                                        |

The dispute notice tells the other participant they have 3 business days for
counter-evidence (FR-090). Opening a dispute calls `notify_dispute_opened` right after the
order becomes `disputed`, with the end of that period ([story #31](story-31.md)). ADY-036 records report outcomes separately so the reporter can read the
moderator's decision and mark it as read. Its pending emails are retried with
`just jobs --job report-notifications`.

## API

| Endpoint                            | Result                                                                                                                             |
| ----------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/v1/notifications`         | The signed-in account's latest 50 notifications, newest first: `id`, `kind`, `title`, `body`, `link`, `created_at`, `email_status` |
| `GET /api/v1/notifications/reports` | The reporting user's paginated report updates, with the report ID, decision message, and read time.                                |

## Persistence

Migration `0031` creates `notifications` (recipient, kind, title, body, link, created time,
email status, attempts, sent time, and last error). `kind` is text, so later stories add
kinds without a migration. `just seed --reset` removes the demo accounts' notifications.

## Web

The header shows **Notifications** to every signed-in user. The page shows report updates
alongside other notifications. Other notifications show their time, email delivery status,
and **Open** when they include a link.

## Automated acceptance

`backend/tests/test_notifications.py`: a notification is recorded and emailed to the right
recipient only; a failed email keeps the notification and records `failed`; newest first;
the dispute notice goes to the other participant with the order link; resolved and dismissed
report notices; a single expired listing links to that listing; sign-in is required.
`backend/tests/test_expiry.py`: the inactivity job notifies each owner once in the app and by
email, and a failed email is sent again on the next run without a second in-app notice.
`frontend/tests/e2e/notifications.spec.ts`: the list with email outcomes and links (with
axe), the header link, the empty state, and the sign-in prompt for guests.

## Manual demo

1. `just up-detached --wait` and `just seed`. Make a demo owner inactive:
   `docker compose exec -T postgres psql -U adify -d adify -c "UPDATE accounts SET last_login_at = now() - interval '4 months' WHERE email = 'sofiia.k@demo.adify.app'"`.
2. `just jobs --job inactivity`. Sign in as `sofiia.k@demo.adify.app` and open
   **Notifications**: one notice lists the expired listings. Mailpit
   (<http://localhost:8025>) has the same notice for that address only.
3. Disputes and report outcomes: covered by the automated tests until ADY-030 and ADY-036
   call the helpers above.
