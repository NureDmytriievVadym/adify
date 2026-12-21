# Story #60 — Android push notifications: the Android client

This is the Android half of ADY-060 (T1 client side, T4, T5). The backend half (device token
endpoints, the FCM sender, the triggers, and the 24-hour reminder job) is in
[story-60.md](story-60.md); this page goes into its "Android client" section when the two
branches merge.

Acceptance, from the story:

1. With the app closed, a chat message sent from the website produces a push, and tapping it
   opens that chat.
2. Order state changes, price proposals, and disputes each produce a push.
3. A counter-evidence deadline 24 hours away produces a reminder push.
4. Denying the notification permission keeps the app usable and explains how to turn
   notifications on.

Builds on the link holder of ADY-063 ([story #63](story-63.md#contract)): every tapped push
opens through `PendingLink.open`, the same way as an App Link, with the same rules for
signed-out users and a session that is still being restored.

## Configuration

No Firebase project is committed, and the app does not read `google-services.json`: the
google-services Gradle plugin is not applied. Firebase is set up in Dart from four
`--dart-define`s. A build without them has push off. It never starts Firebase, and the
Profile tab says "Not available in this build". Passing some of the four but not all is a
broken build command, and the app fails at launch with the names of the missing ones.

| `--dart-define`             | Firebase console value (Android app `app.adify.android`)         |
| --------------------------- | ---------------------------------------------------------------- |
| `ADIFY_FIREBASE_API_KEY`    | Web API key / `api_key.current_key` in `google-services.json`    |
| `ADIFY_FIREBASE_APP_ID`     | App ID, `1:<project number>:android:<hash>` (`mobilesdk_app_id`) |
| `ADIFY_FIREBASE_PROJECT_ID` | Project ID (`project_info.project_id`)                           |
| `ADIFY_FIREBASE_SENDER_ID`  | Project number, the sender ID (`project_info.project_number`)    |

```sh
flutter run \
  --dart-define=ADIFY_FIREBASE_API_KEY=AIza... \
  --dart-define=ADIFY_FIREBASE_APP_ID=1:123456789012:android:0123456789abcdef \
  --dart-define=ADIFY_FIREBASE_PROJECT_ID=adify-demo \
  --dart-define=ADIFY_FIREBASE_SENDER_ID=123456789012
```

`just mobile-run` and `just mobile-apk` pass extra arguments through, so the same defines go
after them. An Android API key is not a secret in the way the service account is: it ships
inside every APK. Still keep it out of the repository and restrict it to the Android app and
the FCM API in the Google Cloud console. CI can pass it from repository variables.

### Firebase project setup

1. In the [Firebase console](https://console.firebase.google.com/), create a project (Google
   Analytics is not needed).
2. Add an Android app with package name **`app.adify.android`**. The SHA-1 is optional for FCM.
   Download `google-services.json` only to read the four values above from it. Do not put
   it in `mobile/android/app/`, and do not commit it.
3. Project settings → Cloud Messaging: the **Firebase Cloud Messaging API (V1)** must be
   enabled (it is by default on new projects).
4. Project settings → Service accounts → **Generate new private key**. That JSON is the
   backend's `ADIFY_FCM_SERVICE_ACCOUNT` (inline on one line in `.env`, or a path to the
   file). It must come from the **same project** as the app's defines, or FCM rejects every
   token. It is a secret: keep it on the server only.

## How it works

`lib/core/push/`:

- `push_service.dart`: the `PushService` interface (Firebase and Android notifications, as
  the app sees them), `PushMessage` (title, body, `channel_id`, `tag`, `data.kind`,
  `data.link`), the three `PushChannel`s, and `DisabledPushService` for builds without
  Firebase.
- `firebase_push_service.dart`: the implementation over `firebase_messaging` 17 and
  `flutter_local_notifications` 22.3. It is the only file that imports Firebase.
- `push_controller.dart`: `PushController`, the logic, tested against a fake service
  (`FakePushService` in `test/support/fakes.dart`). `main.dart` builds it next to the other
  services and starts it alongside session restore.
- `open_screens.dart`: finds the open chat or order for a push, and reloads it when the user
  returns to it.
- `push_prompt_store.dart`: remembers that the permission was asked for.

### Channels

At start the app creates the channels **Chats** (`chats`), **Orders** (`orders`), and
**Disputes** (`disputes`), with high importance. The ids are the backend's `channel_id`s.
Users can turn each one off in Android settings. The manifest makes `orders` the default
channel for a push that names none. Pushes use a monochrome status-bar icon
(`res/drawable/ic_notification.xml`).

### Device token (T1)

| When                                               | What the app does                                                          |
| -------------------------------------------------- | -------------------------------------------------------------------------- |
| Signed in (sign-in, or restored session)           | `PUT /api/v1/push-devices` `{"token": <FCM token>, "platform": "android"}` |
| Firebase rotates the token (`onTokenRefresh`)      | The same `PUT` with the new token, if signed in                            |
| Back in front after a failed `PUT`                 | The `PUT` again (offline sign-in, server down)                             |
| Sign-out                                           | `DELETE /api/v1/push-devices/{token}` **before** `/auth/sign-out`          |
| Left the signed-in state (also an expired session) | The token is deleted at Firebase, so nothing sent to it arrives            |

The `DELETE` runs in `AuthController.beforeSignOut` while the access token is still valid. It
is best effort: it gets 3 seconds, and sign-out goes ahead when it fails, hangs, or the
device is offline. Deleting the token at Firebase afterwards stops pushes for the previous
account even when the `DELETE` never reached the server. The next sign-in gets a new token.
Its registration waits for the deletion, so that it does not register the token that is
being deleted. It waits at most 5 seconds. If the deletion finishes later than that, the app
registers the new token then. If the deletion fails, the old token still works and moves to
the new account.

The app uses FCM registration tokens (`getToken`, `onTokenRefresh`), which is what the
backend stores and sends to. firebase_messaging 17 marks them deprecated in favour of opt-in
installation-ID registration, which the backend does not support. The two calls carry an
`ignore` with that reason.

### Tapped pushes (T4)

A tap comes in one of three ways, and each one calls `PendingLink.open(data.link)`:

| Adify was…                  | Source                                                     |
| --------------------------- | ---------------------------------------------------------- |
| not running                 | `FirebaseMessaging.getInitialMessage()` at start           |
| in the background           | `FirebaseMessaging.onMessageOpenedApp`                     |
| in front (shown by the app) | `flutter_local_notifications` tap; the payload is the link |

`PendingLink` then opens the chat or order screen over whatever is showing. While the session
is still being restored it waits behind the splash, and a signed-out user signs in first. A
link to a website page the app does not have, such as `/listings/mine` for
`listings_expired`, opens the website. A push without `data.link` (report outcomes) opens the
home screen (`PendingLink.openHome`). Nothing about a malformed payload can crash the app.

Android does not show a push that arrives while Adify is in front, so the app shows it on
the push's channel, with the chat tag so that one chat's notifications replace each other.

#### The chat or order on screen

`open_screens.dart` lets a push reach the chat or order that is already open. Both screens
follow the same rule (`CatchesUp`). They reload without a spinner:

- when a push for that record arrives while the user is looking at it;
- when Adify comes back to the front, whether through a tapped push or not;
- when another screen that covered the record closes, if it missed one of the above. A covered
  screen does not reload, because loading a chat marks its messages as read.

A push for the chat on screen shows no notification, because the message appears in the chat.
A push for the order on screen still shows one, because a changed status is easy to miss.

Tapping a push for the record already on screen reloads it there instead of opening it again.
An attachment or a bottom sheet on top of it closes first. The typed draft and an evidence
photo that has not been sent stay in place. A chat scrolls down only when there are new
messages.

Pushes that arrive while Adify is in the background or closed are shown by Android from their
`notification` part. No background isolate runs.

### Permission (T5)

`POST_NOTIFICATIONS` is in the manifest. The app asks for it **once per install, after the
first sign-in** (or the first launch with a restored session, for installs that come from a
build without push), never at launch. On Android 9–12 there is no runtime prompt, but the
user can still turn notifications off in settings. The app treats both cases the same.

Profile → **Notifications** shows the state:

| State                      | Shown                                                                            |
| -------------------------- | -------------------------------------------------------------------------------- |
| On                         | "On", what arrives, **Open settings** (to turn single channels off)              |
| Off (denied or turned off) | "Off", "Chats and orders keep working without notifications…", **Open settings** |
| Build without Firebase     | "Not available in this build", and that chats and orders keep working            |

**Open settings** opens Adify's notification settings (`openAppNotificationSettings` of
flutter_local_notifications, which falls back to the app details screen). The state is read
again whenever Adify comes back to the front. Nothing else in the app depends on the
permission: chats, orders, evidence and links work the same with it denied.

### Android build

flutter_local_notifications is pinned to 22.3: 23.x compiles against API 37, while Flutter
3.50 and this project use 36. It still needs core library desugaring (`desugar_jdk_libs` in
`app/build.gradle.kts`). minSdk stays 28; firebase_messaging needs 24.

## Manual demo

Prerequisites: a Firebase project as above; the backend from
`claude/ady-060-push-backend-9d3566` (or `main` after the merge) with
`ADIFY_FCM_SERVICE_ACCOUNT` set and `just up`, `just seed`; a phone or a **Google Play**
emulator image (FCM needs Google Play services), Android 13+ for the permission prompt. Run
the app with the four defines and `ADIFY_API_BASE_URL` pointing at the backend (see
[mobile/README.md](../mobile/README.md#run-against-the-local-backend)).

1. **Permission, once.** Sign in as a demo customer, for example
   `olena.marchenko@demo.adify.app` / `AdifyDemo123`. Android asks to allow notifications.
   Choose **Allow**. `flutter run` logs `Push token registered: …`, and the backend has the
   row in `push_devices`. Sign out and in again: no second prompt.
2. **Chat, app closed.** Swipe Adify away from recents. On the website, sign in as the
   provider of one of that customer's chats and send a message. The phone shows it in
   **Chats**. Tap it: Adify starts and opens that chat (after the splash).
3. **Orders and disputes.** With Adify in the background, change the state of an order on
   the website (accept, mark paid, complete), propose a new price, and open a dispute.
   Each one shows a push on **Orders** or **Disputes**. Tapping one opens that order over
   the screen that was open. With Adify in front, the same pushes show as notifications too,
   and a tap opens the order. With the chat itself open, a new message appears in it and no
   notification is shown. Type half a reply, press Home, and send another message from the
   website. Tapping its push shows the message in the chat, with the draft still there. Do the
   same with an open order and a status change: the order shows the new status.
4. **24-hour reminder.** For a dispute that waits for counter-evidence, run
   `just dispute-reminders --now <evidence deadline minus 2 hours>`. The participant who can
   still add evidence gets a **Disputes** push. Tapping it opens the order with the evidence
   section.
5. **Denied.** Uninstall and reinstall Adify (or clear its data), sign in, and choose
   **Don't allow**. Browse, open a chat and an order, send a message: everything works.
   Profile → Notifications says **Off**, that chats and orders keep working, and **Open
   settings** opens Adify's notification settings. Allow them there and go back: the row
   says **On**. On Android 9–12, turn notifications off in settings instead.

Also try: a build without the defines shows "Not available in this build" on Profile, and
sign-out still works with the backend stopped.

## Automated acceptance

`test/core/push_controller_test.dart` (fake push service, real `AuthController` and API
client over a mock HTTP client):

- the token is registered after sign-in and after a restored session with the platform and
  the bearer token, registered again on rotation, not sent while signed out, and retried on
  resume after a failure;
- sign-out sends `DELETE /push-devices/{token}` (URL-encoded) before `/auth/sign-out` and then
  deletes the token at Firebase; sign-out still completes when the removal is refused, when
  the device is offline, and when the request hangs (after 3 seconds); an expired session
  drops the token at Firebase without calling the API;
- the next account registers only after the old token is deleted; a deletion that fails or
  hangs does not stop it, and one that finishes late registers the new token;
- taps from each of the three sources open the link, a tap without a link opens home from
  each of them, a foreground push is shown before its tap opens it, and a website-only page
  opens the website;
- the permission is not asked at launch, is asked once after the first sign-in, turns the
  status on when granted, is not asked again on an install that asked before, and resume
  picks up a change made in settings;
- without Firebase options, or with options Firebase rejects, push is unavailable and nothing
  is registered or asked;
- channel ids match the backend, and the kind picks the channel when the push names none.

`test/features/push_test.dart` (the real app and router): a reminder push that started the
app opens the order after restore; a chat push tapped in the background goes over an open
order; a foreground push is shown and its tap opens the order; a push for the chat on screen
loads the message without a notification, and pushes for other chats, for orders, and for a
chat that is covered, left, or not in front are shown; an open chat loads new messages when
Adify comes back to the front, on a tapped push (keeping the draft, and closing an attachment
on top), and once it is no longer covered; an open order does the same, and its pushes are
still shown; a tapped push for another chat or order
replaces the open one; a push without a link goes home; a signed-out user lands on the tapped chat after sign-in, which also registers the token
and asks once; with the permission denied the app stays usable and Profile shows "Off", the
hint, and a working **Open settings**, and turns "On" after settings; Android 9–12 with
notifications off shows the same; a build without Firebase says "Not available in this
build"; sign-out from Profile removes the token first.

`test/features/order_evidence_test.dart`: an evidence photo that failed to upload, or is still
uploading, survives the reload when the user returns to Adify.

`test/core/app_config_test.dart`: no defines means no Firebase; blank defines count as
missing; all four make the options; a partial set fails with the missing names.

## Limits

- **Not compiled for Android yet.** No APK or Gradle build ran on this branch (machine
  memory rules). The Gradle change (desugaring), the manifest entries, the
  notification icon, and the plugins' native code are unverified until the first
  `flutter build apk`. All Dart code is analysed and tested.
- **No Firebase project exists yet**, so FCM delivery, the terminated-tap path, and the
  Android 13 prompt are untested on a device. The manual demo above is the check.
- A token is deleted at the backend only on an explicit sign-out. After an expired session
  the app deletes it at Firebase, and the backend drops it the next time FCM answers
  `UNREGISTERED`.
