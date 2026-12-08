# Story #57 — Preview a creative in its placement

## Source and scope

Epic: Placement specifications and creative validation. Sprint 3, priority High (ADY-057).
Primary requirements: **FR-125**, SRS §3.2.10.4 (output "Ad previews"), §3.4.7 ("Render a
preview of a creative in its placement").

> The system shall display a preview of a validated creative using the placement information
> recorded in the order's technical-requirements snapshot: a banner in a frame of its
> specified pixel size, and a social media post or an in-app ad in a device mock-up. Preview
> behavior for an ad-request order without sufficient placement information is TBD. (FR-125)

Only creatives that passed validation are stored (ADY-055), so every stored creative and every
proposed replacement (ADY-064) can be previewed. The preview is built in the browser from data
the API already returns: there are no API or database changes.

## Rules

| Order's snapshot and file                                           | Preview                                                              |
| ------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `website-banners`, the file's size is among the snapshot dimensions | Frame of exactly that many CSS pixels; scrolls on narrow screens     |
| `social-media-posts`                                                | Phone mock-up: provider's name, "Sponsored", the media, the caption  |
| `social-media-posts`, a text without a file                         | The same mock-up with the text only                                  |
| `in-app-mobile-ads`, an image                                       | Phone screen 320 px wide; the ad at the bottom, scaled to the screen |
| Any other category, or a banner without a specified size            | The file on its own, with a note that the order has no frame for it  |
| PDF or text file                                                    | No preview; the file is downloaded as before                         |

Images (JPG, PNG, GIF) and MP4 videos are previewed. Videos start paused and muted.

## Web

In the **Creatives** section of the order page both participants see the preview under each
version in effect. A replaced version shows **Show preview**, so old files are not downloaded
until asked for. A pending replacement request is previewed too, so the provider sees the
proposed creative before agreeing or declining. While a dispute blocks the answer, the proposal is
not previewed.

Files are protected, so the browser fetches them with the access token and shows them from
memory. If a file cannot be loaded, the preview says so.

## Open TBDs

- FR-125 leaves ad-request orders without enough placement information open. They get the
  file on its own here.
- The SRS names no mock-up for stream ads and video integrations; they also get the file on
  its own.

## Automated acceptance

`frontend/tests/e2e/creative-preview.spec.ts` runs against a mocked API and covers the banner
frame and its exact size, a narrow screen, the social post with and without a file, the in-app
ad, a banner without a specified size, a PDF, a replaced version, a file that cannot be loaded,
and runs axe.
