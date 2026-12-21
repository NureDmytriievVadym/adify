# Story #60 — Android push notifications

## Source and scope

Epic: Android app. Backlog priority Must (ADY-060).
Primary requirements: FR-128, SW-008 (Firebase Cloud Messaging). Builds on
[story #44](story-44.md), [story #65](story-65.md) and [story #66](story-66.md).

> As an Android user, I want a push notification when something happens on my orders or
> chats, so I can respond without keeping the app open.

Acceptance:

- With the app closed, a chat message sent from the website produces a push, and tapping it
  opens that chat.
- Changing the order state, proposing a price and opening a dispute each produce a push.
- A counter-evidence deadline 24 hours away produces a reminder push.
- Denying the notification permission keeps the app usable.

Sub-tickets: T1 FCM setup and device tokens, T2 backend triggers, T3 the 24-hour reminder,
T4 push tap routing, T5 the permission-denied path. This document covers the backend part
of T1, T2 and T3; the Android client (the rest of T1, T4, T5) follows in its own section.

## Backend

### Device tokens (T1)

Migration `0050` adds `push_devices`:

| Column         | Meaning                                                   |
| -------------- | --------------------------------------------------------- |
| `id`           | UUID primary key                                          |
| `account_id`   | The signed-in account (FK `accounts`, deleted with it)    |
| `token`        | FCM registration token of one app install, unique         |
| `platform`     | `android` (the only value accepted today)                 |
| `created_at`   | First registration                                        |
| `last_seen_at` | Last registration; refreshed by every `PUT` of this token |

Both endpoints need a signed-in account (`Authorization: Bearer <access token>`):

| Request                               | Body                                              | Answer | Effect                                                                                                                              |
| ------------------------------------- | ------------------------------------------------- | ------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| `PUT /api/v1/push-devices`            | `{"token": "<fcm token>", "platform": "android"}` | `204`  | Saves the token for the caller. A token registered by another account before moves to the caller (one phone, whoever is signed in). |
| `DELETE /api/v1/push-devices/{token}` | none                                              | `204`  | Removes the token if it is the caller's. Unknown tokens and other accounts' tokens are left alone; the answer is still `204`.       |

`platform` may be left out (it defaults to `android`); any other value is `422`. A missing
or blank token, or one with whitespace, is `422`. Without a sign-in both answer `401`.

The app calls `PUT` after sign-in and whenever Firebase hands it a new token, and `DELETE`
before signing out. FCM answering that a token is no longer valid deletes its row (see
below), so a reinstalled app simply registers again.

`PUT` is a single `INSERT … ON CONFLICT (token) DO UPDATE`, so two requests racing on the
same new token both succeed. An account keeps its 10 most recently registered devices
(by `last_seen_at`); registering another one deletes the oldest.

### Payload contract

Every push is one FCM HTTP v1 message per device:

```json
{
  "message": {
    "token": "<device token>",
    "notification": { "title": "<title>", "body": "<body>" },
    "android": {
      "notification": { "channel_id": "chats", "tag": "chat-<chat id>" }
    },
    "data": { "kind": "<kind>", "link": "/chats/<chat id>" }
  }
}
```

- `notification.title` / `body`: the same text as the in-app notification; for a chat
  message, the author's display name and the start of the message.
- `android.notification.channel_id`: derived from the kind:

  | Channel    | Kinds                                                                                                                   |
  | ---------- | ----------------------------------------------------------------------------------------------------------------------- |
  | `chats`    | `chat_message`, `chat_started` (every kind starting with `chat_`)                                                       |
  | `disputes` | `dispute_opened`, `dispute_evidence_requested`, `dispute_resolved`, `dispute_evidence_reminder` (every `dispute_` kind) |
  | `orders`   | everything else: the order events of story #65, `price_change_*`, report outcomes, listing expiry                       |

- `android.notification.tag`: `chat-<chat id>` for the `chats` channel, so the pushes of one
  chat replace each other instead of piling up. Absent on other channels.
- `data.kind`: the notification kind (the table in [story #65](story-65.md), plus the
  kinds below).
- `data.link`: the web path stored in `Notification.link`: `/chats/<uuid>` or
  `/orders/<uuid>` for every event of this story, `/listings/...` for listing expiry. It is
  absent when the notification has no page (report outcomes); the app then opens its
  notifications list.

The Android app relies on this shape; change it only together with the app.

### Triggers (T2)

| Event                                     | Recipient                                   | Kind                        | In-app + email |
| ----------------------------------------- | ------------------------------------------- | --------------------------- | -------------- |
| Any notification of story #44/#65/ADY-032 | Its recipient                               | as recorded                 | yes            |
| A new chat message (text or attachments)  | The other participant, never the author     | `chat_message`              | no, push only  |
| A participant proposes a new price        | The other participant, with old → new price | `price_change_proposed`     | yes            |
| The proposal is accepted                  | The proposer, with what the money does next | `price_change_accepted`     | yes            |
| The proposal is declined                  | The proposer                                | `price_change_declined`     | yes            |
| The counter-evidence period ends in 24 h  | Whoever can still add evidence              | `dispute_evidence_reminder` | yes            |

`notify()` (story #44) records the notification, commits, then raises a push to every
device of the recipient and emails it. Order state changes and opening a dispute already go
through it, so they are pushed without further changes. A chat message is pushed from the
message endpoints once the message is committed; the realtime update is unchanged.
A chat message body is the text with whitespace collapsed, cut to 120 characters with
“…”, or “Sent an attachment” for a message with files only.

### Sending after the response

During an HTTP request a push is only queued. `PushDispatchMiddleware` sends the queue once
the response and the realtime chat update are out, with a database session of its own, so
nobody waits for FCM. Outside a request (the cron jobs) a push is sent at once, with the
job's session.

- All devices are sent to at the same time. The whole batch has 15 seconds
  (`PUSH_DEADLINE_SECONDS`); what has not finished by then is dropped, logged, and not
  retried, and its token is kept. One FCM call times out after 10 seconds.
- No database connection is held while waiting for FCM.
- A push never fails or undoes the action. Errors are logged, and one device failing does
  not stop the others.
- A push is queued only after its action is committed, so it is still sent when the request
  fails later. For an unhandled error it goes out in a background task, so the `500` answer
  does not wait for it.
- The queue lives in memory: a server that stops between the response and the sending loses
  those pushes. The in-app notification and the chat message are already stored.

### Sender and configuration

`backend/src/adify_api/notifications/push.py` has a small `PushSender` protocol with two
implementations:

- `FcmPushSender`: FCM HTTP v1 (`POST https://fcm.googleapis.com/v1/projects/<project>/messages:send`)
  through `httpx`, with an OAuth token for the `firebase.messaging` scope from the service
  account through `google-auth` (refreshed when it expires).
- `LoggingPushSender`: used when `ADIFY_FCM_SERVICE_ACCOUNT` is empty or unusable; it only
  logs what it would send, so development and tests need no Firebase project.

`ADIFY_FCM_SERVICE_ACCOUNT` holds the Firebase service account key: the JSON itself (on one
line in `.env`) or a path to the JSON file. The project id is read from it. It is a secret
and is never committed; the deploy compose passes it through from the server's `.env`.

Only the FCM error code `UNREGISTERED`, or `INVALID_ARGUMENT` about `message.token`, deletes
that device. A bare HTTP 404 or `NOT_FOUND` keeps it, since a wrong project id or a disabled
API answers the same way. Other errors (an invalid message, quota, server errors,
authentication) also keep the token. All of them are logged.

Tests swap the sender with `push.use_push_sender(fake)`; `backend/tests/conftest.py` does
that for every test, so no test calls Firebase.

### 24-hour reminder (T3)

Migration `0051` adds `order_disputes.evidence_reminder_for`: the `evidence_due_at` the
reminder was sent for.

`python -m adify_api.jobs --job dispute-reminders` (also `just dispute-reminders`, and part
of `--job all`) finds disputes that are undecided, whose `evidence_due_at` is in the future
and at most 24 hours away, and whose `evidence_reminder_for` differs from it. Each gets one
`dispute_evidence_reminder` notification (in-app, email, push), linking to
`/orders/<order id>` with the deadline in Kyiv time, to whoever can still add evidence:

- the participant who did not open the dispute;
- both participants once a moderator asked for more evidence (ADY-032).

A reminder that would only repeat the notice that started the period is skipped. The period
starts when the dispute is opened, or at the latest request for more evidence:

- a period of 24 hours or less gets no reminder;
- a period that started less than 12 hours ago gets none yet; a later run sends it.

Each run claims a deadline with a conditional `UPDATE` of the column before notifying, so a
deadline is reminded at most once, even when two runs overlap. A request for more evidence sets a new deadline and clears the column, which re-arms the
reminder. Run the job hourly with cron; `--now` replays a later moment.

## Android client

To be written by the Android session: Firebase SDK setup and `google-services.json`
handling, token registration and refresh against the endpoints above, the three channels,
tap routing from `data.link`, and the permission-denied path (T1 client side, T4, T5).

## Automated acceptance

`backend/tests/test_push_notifications.py`:

- tokens: registering twice keeps one row, a token moves to the account that registers it
  last (the same row, updated), one account can have several devices and keeps the 10 most
  recent, deleting removes only the caller's own token and is idempotent, sign-in and a
  known platform are required; the Postgres statement resolves the token conflict itself;
- sending: the response and the realtime update go out before the push; a request that fails
  after queueing still sends it, and a `500` does not wait for it; a database failure while
  sending is only logged; outside a request the push is sent at once; devices are sent to in
  parallel; a hanging device is dropped at the deadline while the others count;
- every notification is pushed with its channel, tag and `data` (a chat start, an order);
  the channel follows the kind; a notification without a page has no `link`;
- a chat message is pushed to the other participant only, without a notification row or
  email; long messages and attachment-only messages are previewed;
- a price proposal, its acceptance and its decline notify the other side in the app, by
  email and by push; withdrawing notifies nobody;
- a push failure never breaks the action; a token FCM rejects is deleted while the other
  devices still get the push;
- the FCM sender posts the v1 message with the OAuth bearer token, and FCM answers decide
  whether the token is deleted; an unreachable FCM is a failure, not an error; the service
  account is read inline or from a file; without one, or with a broken one, pushes are
  only logged;
- the reminder goes once to whoever can answer, skips past and more-than-24-hour deadlines
  and decided disputes, follows `--now`, and is re-armed for both participants by a new
  evidence request; overlapping runs send it once; short and just-started periods are
  skipped, counting from the latest evidence request.

## Manual demo (backend)

1. `just up-detached --wait`, `just seed`. Sign in as a demo customer and register a fake
   token: `curl -X PUT localhost:8000/api/v1/push-devices -H "Authorization: Bearer …"
-H 'Content-Type: application/json' -d '{"token":"demo-token"}'`.
2. As a provider, send that customer a chat message on the website. `just logs backend`
   shows “Push not sent (ADIFY_FCM_SERVICE_ACCOUNT is not set): chat_message …”.
3. With a real service account in `.env` and a token from the Android app, the same step
   shows the push on the phone.
4. Open a dispute, then `just dispute-reminders --now <deadline minus 2 hours>`: the other
   participant gets the reminder in the app, by email and (with Firebase) by push.
