# Adify Android app

Native Flutter client for Adify (ADY-002). It is a real Flutter application,
not a WebView wrapper: there is no `webview_flutter` dependency, and every
screen is built from Flutter widgets.

This directory currently contains the foundation of the story:

- **T1 — Bootstrap and release APK build:** project, Android 9+ targets, CI job
  that builds and uploads `app-release.apk`.
- **T2 — Theme foundation:** light and dark schemes built from the web palette,
  a System/Light/Dark selector that survives a restart, and layout tests for
  portrait, landscape, and small-phone sizes in both brightnesses.
- **T3 — API client and auth/session:** shared API client, sign-in screen,
  keystore-backed refresh token, silent access-token rotation, session restore,
  local sign-out, and an expired session that returns the user to sign-in.
  Verified against the live API contract and covered by controller and
  main-wiring tests.
- **T4 — Native listings screens:** browse with debounced search (the filter
  and sort controls sit inside the search field), the full filter sheet (type,
  category, price, delivery, audience, sort), paging, and listing detail
  against `/api/v1/listings`.
- **T5 — Native chat screens:** conversation list with unread badges, message
  thread with day separators and read marking, text + attachment composer
  (up to 5 JPG/PNG/PDF files, 10 MB each), in-app image preview, system
  opener for PDFs, and "Message owner" from listing detail.
- **T6 — Native order screens:** order list with status, amount, and deadline;
  order detail with parties, timeline, agreed stages and progress, amount due
  while payment is awaited, and an Open chat action. Guard tests pin the app
  to participant routes and four tabs for every role, including moderator and
  administrator accounts (FR-117, UI-007).
- **Evidence from the device (ADY-061):** photos from the camera and content
  shared from other apps, attached to an order as evidence or as a validated
  creative. See [story #61](../docs/story-61.md).
- **ADY-062 — Offline view:** chats and active orders are saved on the device
  and open without a connection, read-only and with the time of the last update;
  they sync when the network is back ([story #62](../docs/story-62.md)).
- **ADY-063 — App Links:** links to listings, orders, and chats open their
  screens ([story #63](../docs/story-63.md)).
- **ADY-060 — Push notifications:** chat messages, order changes, price
  proposals, disputes, and evidence deadlines arrive through Firebase Cloud
  Messaging on three channels; a tap opens the chat or order. Push is off in
  builds without a Firebase project ([Android part of story #60](../docs/story-60-android.md)).

The formal device acceptance pass (Android 9 emulator + physical Android 12+
device) is the remaining step; the checklist and prerequisites are below.

## Requirements

- Flutter 3.50.x (Dart 3.14.x) — the version pinned in CI.
- Android SDK with platform 37 (flutter_local_notifications needs it to compile),
  build-tools, platform-tools, and an **API 28** system image for the acceptance
  emulator. Push needs a system image with Google Play.
- JDK 21 or newer. Android Studio's bundled JBR works.
- Android Studio is optional; it is just the easiest way to install the SDK and
  create the Android 9 emulator.

Point Flutter at the SDK once:

```sh
flutter config --android-sdk "$HOME/Develop/Android"
flutter config --jdk-dir "$HOME/Develop/android-studio/jbr"
flutter doctor
```

## Run against the local backend

Start the stack from the repository root (`just up`), then:

| Target           | API base URL                   | Notes                                       |
| ---------------- | ------------------------------ | ------------------------------------------- |
| Android emulator | `http://10.0.2.2:8000/api/v1`  | Default; `10.0.2.2` is the host loopback    |
| Physical device  | `http://localhost:8000/api/v1` | Run `adb reverse tcp:8000 tcp:8000` first   |
| Any other host   | —                              | Pass `--dart-define=ADIFY_API_BASE_URL=...` |

Cleartext HTTP is allowed only for `10.0.2.2`, `localhost`, and `127.0.0.1`
(`android/app/src/main/res/xml/network_security_config.xml`). Everything else
must be HTTPS.

```sh
just mobile-run                                  # emulator, default URL
just mobile-run --dart-define=ADIFY_API_BASE_URL=http://localhost:8000/api/v1
```

Sign in with a demo account from the root README, for example
`olena.marchenko@demo.adify.app` / `AdifyDemo123`.

## Checks and builds

```sh
just mobile-get      # flutter pub get
just mobile-check    # format check, analyze, tests
just mobile-apk      # release APK
just mobile-install  # adb install -r on the connected device
```

The APK lands in `build/app/outputs/flutter-apk/app-release.apk`. CI runs the
same checks in the `mobile` job of `.github/workflows/checks.yml` and uploads
the APK as the `adify-release-apk` artifact. Set the repository variable
`ADIFY_API_BASE_URL` to bake a different API URL into CI builds, and
`ADIFY_WEB_BASE_URL` (optionally `ADIFY_LINK_HOST`, which must match its host)
for App Links (ADY-063).

## Links from emails and messengers (ADY-063)

Links to listings, orders, and chats on the Adify website open the matching
screen (Android App Links). No domain is fixed in the repository; pass the
website's origin to the build:

```sh
just mobile-apk \
  --dart-define=ADIFY_API_BASE_URL=https://adify.example.com/api/v1 \
  --dart-define=ADIFY_WEB_BASE_URL=https://adify.example.com
```

| Setting              | Kind                                    | Default                                                                      |
| -------------------- | --------------------------------------- | ---------------------------------------------------------------------------- |
| `ADIFY_LINK_HOST`    | Gradle property or environment variable | Host of `ADIFY_WEB_BASE_URL`; build fails if different; else `adify.invalid` |
| `ADIFY_WEB_BASE_URL` | `--dart-define`                         | `http://10.0.2.2:5173` on Android                                            |

The website must publish the signing certificate in
`/.well-known/assetlinks.json` (`ADIFY_ANDROID_CERT_SHA256` in the web
environment), and Android 12+ verifies only a public HTTPS host. The
fingerprints, the `adb` checks, and the acceptance demo are in
[docs/story-63.md](../docs/story-63.md).

## Push notifications (ADY-060)

No Firebase project and no `google-services.json` are in the repository, and
the google-services Gradle plugin is not used. Pass the Firebase options of the
Android app `app.adify.android` as four defines; without them the app runs with
push off and Profile says "Not available in this build":

```sh
just mobile-run \
  --dart-define=ADIFY_FIREBASE_API_KEY=AIza... \
  --dart-define=ADIFY_FIREBASE_APP_ID=1:123456789012:android:0123456789abcdef \
  --dart-define=ADIFY_FIREBASE_PROJECT_ID=adify-demo \
  --dart-define=ADIFY_FIREBASE_SENDER_ID=123456789012
```

All four or none: a partial set stops the app at launch with the missing names.
The backend sends through the same project with the service account in
`ADIFY_FCM_SERVICE_ACCOUNT`. The token is registered after sign-in and removed
before sign-out. The permission is asked once after the first sign-in, and the
app works the same when it is denied. Setup, the payload contract, and the
manual demo are in [docs/story-60-android.md](../docs/story-60-android.md).

## Release signing

`app/build.gradle.kts` signs with `android/key.properties` when the file
exists, and falls back to the debug key otherwise (so demos and
`flutter run --release` work out of the box). App Links verify against the
certificate the APK is signed with, so `assetlinks.json` must list the one in
use (see [docs/story-63.md](../docs/story-63.md#signing-certificate-fingerprints)).

For a real release build:

```sh
keytool -genkeypair -v -keystore adify-upload.jks -alias adify \
  -keyalg RSA -keysize 2048 -validity 10000
```

Then create `android/key.properties` (git-ignored):

```properties
storeFile=../adify-upload.jks
storePassword=...
keyAlias=adify
keyPassword=...
```

## Acceptance pass (ADY-002)

1. Install the release APK on an **Android 9 (API 28)** emulator and a physical
   **Android 12+** device: `just mobile-install`.
2. Sign in, browse listings, open a chat, and open an order; confirm the session
   survives an app restart.
3. Rotate the device and switch the system theme to dark mode on every tab and
   detail screen.
4. Open Flutter DevTools → Widget Inspector: the tree is Flutter widgets, with
   no `AndroidView`/WebView.
5. Confirm there are no moderator or administrator panels (UI-007); the role
   policy tests assert a moderator or administrator account gets the same four
   participant tabs.

Item 1 needs the API 28 emulator; create it in Android Studio's Device Manager
or with `sdkmanager "system-images;android-28;google_apis;x86_64"`.

## Layout

Visual overview: [mobile-diagrams.html](../docs/mobile-diagrams.html) — five
diagrams of the layers, launch sequence, session lifecycle, folder map, and
build pipeline.

```
lib/
  main.dart                  dependency wiring + first frame
  app.dart                   MaterialApp.router, light/dark themes
  core/
    api/                     JSON client, ApiException (FastAPI error mapping)
    auth/                    account, session, token store, repository, controller
    config/                  API base URL resolution
    device/                  camera, shared files, and the waiting share
    format.dart              UAH, dates, delivery, file sizes
    chats/                   chat and message models, repository, refresh signal
    offline/                 saved copies, connection monitor, server-or-copy loading
    orders/                  order model and repository
    push/                    push service (Firebase), token lifecycle, taps, permission
    listings/                listing and category models, filters, repository
    router/                  routes and the signed-in/signed-out redirect
    theme/                   palette, theme mode, persisted choice
  features/
    splash/                  first frame while the session restores
    auth/                    sign-in screen
    chats/                   conversations, thread, composer, attachment viewer
    orders/                  order list, detail, stages, evidence, status badge
    share/                   attaching content shared from other apps
    listings/                browse, filters, card, detail, empty/error states
    profile/                 account, notifications, appearance, sign out
    shell/                   bottom navigation (Browse, Profile)
test/                        unit + widget tests
```

The Android application ID is `app.adify.android`; `minSdk` is 28 per UI-005 and
NFR-PORT-002.
