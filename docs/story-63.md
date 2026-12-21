# Story #63 — Open links in the relevant Android screen

## Source and scope

Epic: Android app. Priority Must (ADY-063, T1–T3). Requirement: **FR-131** (Android App Links).
User story: as an Android user, I want links from emails and messengers to open the right
screen in the app.

Acceptance:

1. Tapping a dispute-email link on the phone opens the app on that order.
2. With the app uninstalled, the same link opens the website on the same order.
3. A listing link shared in a messenger opens the listing screen in the app.

Builds on the Flutter client of ADY-002 ([mobile/README.md](../mobile/README.md)), the share
menu of ADY-061 ([story #61](story-61.md)), and the dispute notification emails of
[story #31](story-31.md) (retried by [story #66](story-66.md)), whose links are
`<ADIFY_WEB_BASE_URL>/orders/<uuid>`. The API does
not change.

Out of scope: push notifications. ADY-060 sends them. The Android push client is a later story
and opens a tapped notification through `PendingLink.open` (see [Contract](#contract)).

## Configuration

No domain is fixed in the repository. The app must be built for the host of the deployment,
`ADIFY_SITE_HOST`, and the web there must publish the app's certificate:

| Setting                     | Where                                                         | Used for                                                                          | Default                                                                             |
| --------------------------- | ------------------------------------------------------------- | --------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `ADIFY_LINK_HOST`           | Gradle property `-PADIFY_LINK_HOST=…` or environment variable | Host of the App Links intent filter (`manifestPlaceholders["adifyLinkHost"]`)     | Host of `ADIFY_WEB_BASE_URL`; without it `adify.invalid`, and no link opens the app |
| `ADIFY_WEB_BASE_URL`        | `--dart-define` of the Flutter build                          | Hosts accepted in links, shared listing links, website for pages the app lacks    | `http://10.0.2.2:5173` (the Compose web)                                            |
| `ADIFY_ANDROID_CERT_SHA256` | Environment of the web (`.env`, `deploy/compose.yml`)         | SHA-256 fingerprints of the app signing certificates in `assetlinks.json`, by `,` | Empty: `[]`, no app is verified                                                     |

Gradle takes the link host from `ADIFY_WEB_BASE_URL` (Flutter's `dart-defines` property). If
`ADIFY_LINK_HOST` is also set and names a different host, the build fails. In CI, set the
repository variables `ADIFY_WEB_BASE_URL` (and optionally `ADIFY_LINK_HOST`) next to
`ADIFY_API_BASE_URL`. A release build for `adify.example.com`:

```sh
just mobile-apk \
  --dart-define=ADIFY_API_BASE_URL=https://adify.example.com/api/v1 \
  --dart-define=ADIFY_WEB_BASE_URL=https://adify.example.com
```

### Signing certificate fingerprints

`assetlinks.json` must list the certificate the installed APK is signed with. A release build
without `android/key.properties` is signed with the debug key, so list that one too while
demoing with such builds.

```sh
# Debug key (also release builds without key.properties)
keytool -list -v -keystore ~/.android/debug.keystore -alias androiddebugkey \
  -storepass android -keypass android | grep SHA256
# Upload key of android/key.properties
keytool -list -v -keystore adify-upload.jks -alias adify | grep SHA256
# Both, as Gradle sees them (after one `flutter build apk`)
cd mobile/android && ./gradlew signingReport
```

With Play App Signing, Google re-signs the app: add the **App signing key certificate** SHA-256
from Play Console → Test and release → App integrity as well. Set the values, comma-separated,
in the web environment and restart the frontend:

```sh
ADIFY_ANDROID_CERT_SHA256=AB:CD:…:EF,12:34:…:56
```

The web refuses to start on a malformed fingerprint, so a typo cannot silently break
verification. Colons may be left out; lower case is accepted.

## How it works

**T1: App Links and domain verification.** `AndroidManifest.xml` has an
`android:autoVerify="true"` filter for `VIEW` with `https://${adifyLinkHost}` and the path
prefixes `/listings/`, `/orders/`, and `/chats/`. On install, Android fetches
`https://<host>/.well-known/assetlinks.json` and checks that it names `app.adify.android` with
the signing certificate. The web serves that file from
`frontend/src/routes/.well-known/assetlinks.json/+server.ts` (SvelteKit routes `.well-known`
directories), as `application/json` with no redirect. The same route answers in development
(`http://localhost:5173/.well-known/assetlinks.json` with `just up`) and behind Caddy, which sends
every non-API path to the frontend, so `deploy/Caddyfile` does not change.

**T2: the link router.** `mobile/lib/core/links/app_link.dart` reads a link the way the web
does:

| Link                                            | Screen                            |
| ----------------------------------------------- | --------------------------------- |
| `/orders/<uuid>` (emails), `/orders/<compact>`  | Order                             |
| `/chats/<compact>`, `/chats/<uuid>`             | Chat                              |
| `/listings/<uuid>` (shared listings)            | Listing                           |
| Other pages under these prefixes, malformed IDs | Website, in a browser (see below) |
| Other hosts, other schemes                      | Ignored                           |

`<compact>` is the 22-character base64url form the web puts in addresses
(`frontend/src/lib/routing/record-paths.ts`); the app turns it into the UUID the API knows. The
query and fragment are ignored.

Android hands the link to Flutter as route information, at launch and to the running app
(`singleTask`). The go_router redirect in `app_router.dart` reads it:

- While the stored session is restored, the target waits in `PendingLink` behind the splash.
  The screen is not built early, so it never loads without a session.
- A signed-out user signs in first, then lands on the target. Only links wait: the screen a
  session ended on is not reopened for the next account.
- A link with a malformed ID opens the website; only the app's own navigation skips the ID
  check.
- Shared content (ADY-061) still comes first. A link that waited opens when the share is
  cancelled. Attaching the share opens that order, and the older link gives way.
- A link opened while the app runs replaces the current screen. A screen opened from a link
  has nothing below it, so its app bar offers **Home**.
- Paths under the claimed prefixes that the app does not have (`/listings/mine`,
  `/listings/new`, `/listings/<id>/edit`) open the website. Android would hand a plain `VIEW`
  intent straight back to Adify, so `Links.kt` names the browser package and adds the Custom
  Tabs session extra. A Custom Tabs browser shows the page over Adify; no new plugin is needed.

**T3: web fallback and sharing.** Without the app, or before verification succeeds, Android
opens the link in the browser. The page is the same record. The **Sign in** buttons of the order
and chat pages now carry `?next=<path>`, so a signed-out reader returns there after signing in.
**Share** on the listing screen opens the Android share sheet with
`<ADIFY_WEB_BASE_URL>/listings/<id>` and the title as the subject. Adify's own "Share to Adify"
target is left out.

### Contract

The push client reuses these as they are:

- `AppLink.route(String link, {Uri? site}) → String?` and `AppLink.routeOf(Uri, {Uri? site})`:
  the app route, or `null`. `AppLink.recordUuid(id)`, `AppLink.claims(path)`, and
  `AppLink.siteUrl(link, site)` are the helpers.
- `PendingLink.open(String link)`: opens a path or a site URL in the app, now or after
  sign-in/restore. A site page the app does not have opens the website, and anything else is
  ignored. `take()`, `hold(route)`, `route`, and `opened` serve the router.

## Android 12 and later

Android 12+ opens a link in the app only after the host is verified. That needs:

- a **public HTTPS host with a publicly trusted certificate**: `localhost`, `10.0.2.2`, and
  Caddy's `tls internal` certificate cannot be verified;
- `assetlinks.json` reachable at that host with status 200, `application/json`, and no
  redirect;
- the fingerprint of the certificate that signed the installed APK.

Without verification, Android 12+ opens the browser and Android 9–11 ask which app to use. For
a local try without a domain, approve the host by hand. This is a testing shortcut, not
verification:

```sh
adb shell pm set-app-links-user-selection --user cur --package app.adify.android true <host>
```

## Manual demo

Requires a deployment at a public HTTPS host (`deploy/compose.yml`,
[architecture.md](architecture.md#public-deployment)) with `ADIFY_ANDROID_CERT_SHA256` set, the
seeded demo data (`just seed`), and an APK built for that host as in
[Configuration](#configuration).

0. Check the server and the device:

   ```sh
   curl -sSI https://<host>/.well-known/assetlinks.json   # 200, content-type: application/json
   curl -sS https://<host>/.well-known/assetlinks.json    # package and fingerprint
   just mobile-install
   adb shell pm verify-app-links --re-verify app.adify.android
   adb shell pm get-app-links app.adify.android            # <host>: verified
   ```

   If the state is `none` or `1024`, the file or the fingerprint is wrong. Fix it and re-verify.
   Google's checker shows what Android sees:
   `https://digitalassetlinks.googleapis.com/v1/statements:list?source.web.site=https://<host>&relation=delegate_permission/common.handle_all_urls`.

1. **Dispute email → order in the app.** On the web, open a dispute on an order in review
   ([story #30](story-30.md)). On the phone, open the email the other party received
   (Mailpit or Gmail) and tap the link after “Open it on Adify”: Adify opens on that order. Repeat with Adify
   closed, and signed out: the splash or sign-in comes first, then the order. Without a mail
   client, fire the same link:

   ```sh
   adb shell am start -a android.intent.action.VIEW -c android.intent.category.BROWSABLE \
     -d "https://<host>/orders/<order-uuid>"
   ```

2. **App uninstalled → website.** `adb uninstall app.adify.android`, tap the same email link:
   the browser opens `/orders/<uuid>`. Signed out, **Sign in** returns to the same order.
   Reinstall afterwards.
3. **Shared listing → listing in the app.** In the app, open a listing, tap **Share** in the app
   bar, and send it to a messenger chat (Telegram, Viber, or Google Messages to yourself). Tap the
   link there: Adify opens the listing screen.
4. Optional: `adb shell am start … -d "https://<host>/listings/mine"` opens the website in a
   browser tab, not Adify.

## Automated acceptance

In `mobile/test`:

- `core/app_link_test.dart`: UUID and compact IDs, query and fragment, other hosts, junk, pages
  the app lacks;
- `core/pending_link_test.dart`: the holder and the website fallback;
- `features/app_links_test.dart`: through the real app and router. Covers a cold-start link,
  restore holding it back, signed-out link → sign-in → order, share content first,
  links to the running app, `PendingLink.open` as a push tap would call it, the website
  fallback, and **Share**;
- `app_baseline_test.dart`: the intent filter and the Gradle host;
- `core/app_config_test.dart`: `ADIFY_WEB_BASE_URL`.

In `frontend/tests/e2e/app-links.spec.ts`: `assetlinks.json` (status, type, no redirect,
statement, fingerprint normalisation), and the signed-out order and chat pages returning after
sign-in. Playwright starts the preview with made-up fingerprints.

`Links.kt` (the browser and the share sheet) and the domain verification itself have no
automated test. The manual demo covers them.

## Limits

- Verification happens on install and update. After changing the fingerprints or the host, run
  `pm verify-app-links --re-verify` or reinstall.
- An address typed into the browser bar stays in the browser, as Android intends; only tapped
  links open the app.
- If no browser is installed, a page the app lacks cannot open, and the app stays on Home.
