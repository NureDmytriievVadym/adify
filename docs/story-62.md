# Story #62 — View chats and orders offline on Android

## Source and scope

Epic: Android app. Backlog priority Must (ADY-062: T1 storage and cache schema, T2 caching,
T3 read-only offline mode, T4 reconnect sync and invalidation, T5 airplane-mode demo).
Requirement: **FR-130**.

> As an Android user, I want to view my chats and active orders offline, so I can check
> details without a connection.

Builds on the Flutter client of ADY-002 ([mobile/README.md](../mobile/README.md)). The API and
the web do not change.

Out of scope: browsing listings offline, opening chat files offline, and queueing messages to
send later.

## Rules

| What                  | Behaviour                                                                                                                                                      |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Saved                 | The chat list with unread counts, the messages of the 50 newest chats and of any chat that was opened, and every order that is not done, canceled, or rejected |
| Offline               | The saved copy opens at once with “Offline, read-only” and “Last updated hh:mm” (with the date when it was not today)                                          |
| Sending a message     | “No connection”; nothing is sent, and the text stays in the field                                                                                              |
| Files                 | Cannot be attached or opened offline                                                                                                                           |
| Network is back       | Noticed within about 5 seconds; the open screens reload by themselves and messages on screen are marked as read                                                |
| Starting offline      | The last signed-in account stays signed in and sees its copy; the session is checked with the first request that gets through                                  |
| Server error          | The copy is shown as well, with the server's message and the time of the last update                                                                           |
| Nothing saved         | The usual error with **Try again**                                                                                                                             |
| Sign-out, new account | The copy is deleted                                                                                                                                            |

## Storage decision (T1)

The SRS does not fix a technology (section 2.6). The app keeps **JSON files in its private
storage**, one per document, behind the `OfflineStore` interface.

- The app only ever reads a whole list, a whole thread, or a whole order. It never searches or
  joins, which is what SQLite would add, along with a schema to migrate.
- The files hold the API responses unchanged and go through the same `fromJson` as a live
  response. A new field in the API needs no change here.
- No new dependency: `path_provider` is already used.

| File in `files/offline/v1` | Content                                                                |
| -------------------------- | ---------------------------------------------------------------------- |
| `account.json`             | The account of `/auth`: the owner of the copy                          |
| `chats.json`               | `GET /chats`                                                           |
| `chats-unread.json`        | `GET /chats/unread-count`                                              |
| `chat-thread-<chat>.json`  | `GET /chats/{id}` with the messages                                    |
| `orders.json`              | The active orders of `GET /orders`, which returns them in full         |
| `order-<order>.json`       | `GET /orders/{id}`, when an order was opened after the list was loaded |

Each file is `{"saved_at": "<UTC time>", "data": <API response>}`. It is written next to the old
one and renamed, so a crash leaves the old copy. A file that cannot be read is deleted, and a full
storage only means that there is no copy.

**Privacy.** Only the app can read the files, under the encryption of the device itself. They are
left out of Google backups and device transfers (`res/xml/backup_rules.xml`,
`res/xml/data_extraction_rules.xml`). The app does not encrypt them a second time. Tokens stay in
the Keystore and are never in these files.

## Sync and invalidation (T4)

- `ConnectionMonitor` learns from the app's own requests: one without an answer means offline, any
  answer means online. While offline and in the foreground it asks `GET /health` every 5 seconds,
  and once whenever the user returns to the app. This checks the way to Adify rather than the state
  of the Wi-Fi, and needs no permission or plugin.
- Every successful load replaces its copy. A sent or read message is also written to it.
- After the chat list loads, threads that are missing, or whose unread count differs from the
  server's, are fetched in the background.
- Chats that are no longer in the list, orders that have ended, and anything the API answers with
  403 or 404 are deleted. A copy never hides “not found”.
- An answer that arrives after sign-out is not saved.

## Manual demo

Requires the setup of [mobile/README.md](../mobile/README.md): `just up`, `just seed`, and
`just mobile-run`. Sign in as a user with a chat and an active order.

1. Open **Chats** and **Orders** while online. There is no banner.
2. Turn on airplane mode and return to Adify: both tabs show “Offline, read-only” and “Last updated
   hh:mm”. Open a chat and an order, also ones not opened before.
3. Write a message and tap send: “No connection”, and the text stays.
4. Close Adify, remove it from recent apps, and start it again, still in airplane mode: after the
   splash the same chats and orders open.
5. On the web, as the other participant, send a message in that chat.
6. Turn airplane mode off with the chat open: within a few seconds the banner goes away and the new
   message appears. Send the waiting text.
7. Finish or cancel an order on the web, refresh **Orders**, and turn on airplane mode and restart
   the app: the ended order is no longer listed.
8. Sign out, turn on airplane mode, and start the app: the sign-in screen, and no chats.

On an emulator that reaches the host through `adb reverse`, airplane mode does not cut USB: stop
the backend instead, or use the `10.0.2.2` address.

## Limits

- A change that happened while the phone was offline is unknown until it syncs. “Last updated” says
  how old the copy is.
- A connection that drops while the app is idle on screen is noticed at the next request or when
  the user returns to the app.
- On a network that accepts connections but does not answer, the first screen waits 20 seconds for
  its request; after that the copies open at once.
- If sending times out, the server may still have received the message. It then appears after the
  sync.

## Automated acceptance

In `mobile/test`: `features/offline_mode_test.dart` (the acceptance steps through the real router),
`core/offline_sync_test.dart` (what is saved, refreshed, and deleted; launching offline),
`core/offline_cache_test.dart` (accounts, sign-out, broken files, file names),
`core/connection_monitor_test.dart`, `core/api_client_test.dart`, and `app_baseline_test.dart` (the
backup rules).
