# Story #61 — Attach evidence from an Android device

## Source and scope

Sprint 4, priority Must, estimate 11 (ADY-061, T1–T4). Requirement: **FR-129**. User story: as
an Android user, I want to attach evidence from the camera or from other apps, so I can
document my work quickly.

Builds on the Flutter client of ADY-002 ([mobile/README.md](../mobile/README.md)), order
evidence of ADY-022 ([story #22](story-022.md)), and creative validation of ADY-055
([story #55](story-55.md)). The API and the web do not change.

Out of scope: replacing a creative after work has started (ADY-064), opening evidence files in
the app, and choosing files inside Adify instead of sharing them.

## Rules

Everything is validated by the API. The app repeats no limit and no file check; it only offers
the orders for which the API would accept the upload, and shows the API's answer.

| Attached as | Orders offered                                                  | Who                   | Checks                                          |
| ----------- | --------------------------------------------------------------- | --------------------- | ----------------------------------------------- |
| Evidence    | In progress or in review                                        | Customer and provider | Story #22: 5 files, 10 MB each, malware scan    |
| Creative    | `creative_upload_allowed`: awaiting payment or paid (story #55) | The order's customer  | Story #55: malware scan and the order's presets |

Evidence may be any type of file, as on the web. Only a creative can be refused for its type.

**Camera (T1).** On an order that accepts evidence, **Add evidence** → **Camera** opens the
system camera. The confirmed photo is uploaded at once and appears in the evidence list when
the API has scanned and stored it.

**Share to Adify (T2).** Adify is in the Android share menu for images, videos, PDF files, and
plain text, one or several at a time. The share screen lists the files, takes a note (shared
text is already in it), and asks for the order. After the upload the order opens.

**Creatives (T3).** On the same screen **Creative** sends the file and the text to
`POST /orders/{id}/creatives`, the endpoint of the web. A rejected creative is not stored, and
the validation report shows the failed checks with the actual and the allowed value. A creative
is one file, so the others must be removed first.

## Failure and permission states (T4)

| State                                       | What the user sees                                                                                      |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Camera permission denied once               | Why the camera is needed; **Add evidence** asks again                                                   |
| Camera permission denied for good           | The same with **Open settings**                                                                         |
| No camera app, or no photo came back        | Advice to take the photo in the camera app and share it                                                 |
| Camera left without a photo                 | Nothing changes                                                                                         |
| No network, server error, timeout           | The message and **Try again**; the photo or shared file is kept                                         |
| Infected file                               | Evidence: the API's message, and the photo can only be discarded. Creative: the failed **Malware scan** |
| File too large, or a creative of wrong type | The API's message, or the failed check in the report                                                    |
| The order moved on in the meantime          | The API's message                                                                                       |
| Signed out, or the session expired          | Sign-in with “Sign in to attach what you shared to an order.”, then the share screen with the files     |
| No eligible orders                          | Which orders accept evidence or a creative                                                              |
| The other app's file cannot be read         | How many files were left out, or “Nothing to attach”                                                    |

## How it works

- `android/.../DeviceFiles.kt` is the native part, behind one method channel and without a new
  Flutter plugin. It asks for the camera permission, starts the camera with a `FileProvider`
  address in Adify's cache, and copies shared content into that cache: the access that the other
  app grants may end before the user has signed in and chosen an order.
- `IncomingShare` keeps shared content until it is attached or canceled, then deletes the copy.
  While it holds content the router leads to `/share`, after sign-in when that is needed.
- The activity is `singleTask`. Otherwise every share would start a second Adify, whose session
  restore would rotate the refresh token of the first.
- Any app can send a share intent, so only `content://` addresses of other apps are read. File
  names from other apps are never used as paths.
- If Android stops Adify while the camera is open, the photo is offered on the share screen when
  Adify returns.
- At most 10 files are copied from one share. An upload is given up after 5 minutes.

## Manual demo

Requires the setup of [mobile/README.md](../mobile/README.md): `just up`, `just seed`, and
`just mobile-run`. Have an order **in progress**, and a **paid** website-banner order without a
creative whose customer you are (story #56, manual demo, step 1).

1. Open the order in progress, tap **Add evidence** → **Camera**, and choose **Don't allow**: the
   app explains why it needs the camera. Try again and allow it.
2. Take a photo and confirm it: “Uploading and scanning…”, then the photo is in **Evidence**. The
   order page on the web shows it too.
3. Turn on airplane mode, add another photo: an error with **Try again**. Turn airplane mode off
   and tap it: the same photo is uploaded.
4. Take a screenshot in another app, then **Share** → **Share to Adify**. Only orders in progress or
   in review are listed. Choose one and tap **Attach evidence**: the order opens with the screenshot.
5. Share an image that is not 728×90, choose **Creative** and the paid order, and tap **Check and
   attach**: the report fails on dimensions and nothing is stored. Share a 728×90 PNG: it passes.
6. Share a text file with the [EICAR test string](https://www.eicar.org/download-anti-malware-testfile/)
   as evidence: the malware scan rejects it.
7. Sign out in **Profile** and share a screenshot: sign in, and the share screen opens with it.
8. Share as a user without orders: the screen says which orders accept evidence.
9. Deny the camera permission twice: **Open settings** leads to Adify's settings.

## Limits

- A photo over 10 MB, possible with a 50-megapixel mode, is refused by the evidence limit. The app
  does not shrink photos, because evidence should stay as it was taken.
- If an upload times out, the API may still have stored it. Check the evidence list before trying
  again.

## Automated acceptance

In `mobile/test`: `core/order_uploads_test.dart` (the multipart contract, API errors, no network,
timeout), `core/device_files_test.dart` (the channel and the waiting share),
`features/order_evidence_test.dart` (the camera flow and its states), `features/share_test.dart`
(sharing through the real router: cold start, running app, signed out, no orders, creatives), and
`app_baseline_test.dart` (the manifest). `DeviceFiles.kt` has no automated test; the manual demo
covers it.

The API rules are covered by `backend/tests/test_stages_evidence.py` and
`backend/tests/test_order_creatives.py`.
