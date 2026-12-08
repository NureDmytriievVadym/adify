# Story #55 — Check creatives against technical requirements

## Source and scope

Sprint 3, priority High, estimate 5 (ADY-055). Requirements: **FR-121** (automatic creative
validation), **FR-123** (validation report), **FR-122** (prohibited characters), **FR-120**
(upload before work starts), SRS §3.3.8, and the data FR-124 (ADY-056) was waiting for.

Out of scope: replacing creatives after work has started (needs both parties' agreement,
ADY-064), the ad preview (ADY-057), and the publication-URL check (FR-127).

## Rules

The order's **customer** uploads a file, a text, or both while the order is awaiting payment
or paid. The upload is checked against the order's requirements snapshot (FR-118). The answer
is always the validation report; the creative is **stored only if every check passes**, so a
rejected upload changes nothing. At most 10 creatives per order.

| Check                           | Rule                                                                                                                                               |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Malware scan                    | ClamAV when configured, and the built-in EICAR check                                                                                               |
| File type                       | From the file's first bytes; the preset's formats, or any supported format without a preset                                                        |
| File size                       | The preset's maximum, otherwise 50 MB (`ADIFY_MAX_CREATIVE_BYTES`)                                                                                 |
| Image                           | JPG, PNG, GIF, WEBP must open completely (Pillow)                                                                                                  |
| Dimensions                      | One of the preset's exact pixel sizes, which also fixes the aspect ratio                                                                           |
| Video codec, duration           | MP4 with H.264 (`avc1`/`avc3`); no longer than the preset's maximum                                                                                |
| Text length                     | Social caption ≤ 2,200 characters; other text ≤ 8,000 (SRS Table 3)                                                                                |
| Hashtags, links                 | Social caption ≤ 30 hashtags; sponsored article ≤ 3 links                                                                                          |
| Characters (FR-122)             | No control (except line breaks), zero-width, or direction-override characters, no 4+ identical punctuation marks; emoji only in social media posts |
| Prohibited words and characters | The administrator's lists (ADY-054): file name, text, and the content of text files                                                                |

Text without a file is accepted only where the preset allows `TXT` (or there is no preset).

## Which orders require a creative (FR-124)

The SRS does not say. A new order on an **ad offering** in **website banners, social media
posts, stream ads, or in-app mobile ads** records `requires_creatives: true`: there the
customer's own banner, post, or overlay is published. Sponsored articles, video
integrations, ad requests, and categories added by an administrator do not require one, and
orders created earlier are unchanged. A required order cannot be started until it has a
validated creative ([story #56](story-56.md)).

## API

| Endpoint                                     | Result                                                            |
| -------------------------------------------- | ----------------------------------------------------------------- |
| `POST /api/v1/orders/{id}/creatives`         | Multipart `file` and/or `text`; `200` `{accepted, report, order}` |
| `GET /api/v1/orders/{id}/creatives/{c}/file` | The file as a download, for the two participants                  |
| `GET /api/v1/orders/{id}`                    | Now includes `creatives` and `creative_upload_allowed`            |

| Status | `type`                                                            | Cause                           |
| ------ | ----------------------------------------------------------------- | ------------------------------- |
| 403    | `not_order_customer`, `not_order_participant`                     | Someone other than the customer |
| 404    | `creative_not_found`, `creative_file_missing`                     | Unknown creative or lost file   |
| 409    | `creative_upload_closed`, `too_many_creatives`                    | Work started, or 10 stored      |
| 422    | `creative_empty`, `creative_file_empty`, `creative_text_too_long` | Nothing usable was sent         |
| 503    | `malware_scan_unavailable`                                        | The scanner cannot be reached   |

## Persistence

Migration `0020` adds `order_creatives` (version, text, file metadata, checksum, measured
size and duration, and the report). File bytes use the attachment storage. New backend
dependency: Pillow.

## Web

The order page has a **Creatives** section with the requirements in one line. The customer
chooses a file and an optional caption and presses **Check and upload**; a rejected upload
shows every check as passed or failed with the actual and allowed value. Both participants
see accepted creatives, their reports, and download links.

## Open TBDs

- Which orders require a creative (the choice above).
- Presets (ADY-054) carry formats, sizes, file size, and duration only. Per-field limits of
  SRS Table 3 (headline, alt text, minimum article length, animation length, separate image
  and video limits) are not in the snapshot and are not checked.
- MP4 is read from its own boxes instead of ffprobe; only the first video track is checked.
- Text inside images and PDFs is not read.
- Rejected versions and their reports are not kept. Replacing a creative after work starts
  keeps every request and the superseded version ([story #64](story-64.md)).

## Automated acceptance

`backend/tests/test_order_creatives.py` and `frontend/tests/e2e/order-creatives.spec.ts`.
