# Story — Manage ad categories and validation rules

## Source and scope

Ticket ADY-054, estimate 13. Requirements: **FR-014** (listings use the platform's
categories), **FR-114** (administrators manage the categories), **FR-115** (each category
has a placement preset), **FR-121** (prohibited words), **FR-122** (prohibited
characters), and **FR-116** (every administrator change is audited).

> As an administrator, I want to manage ad categories, placement presets, and validation
> rules, so the marketplace stays consistent and free of prohibited content.

Acceptance:

1. "Stream ads" is renamed to "Live-stream ads" (the category is called "Stream ads", so
   the plural is kept).
2. The website-banner preset gets a 200 KB maximum file size, and new listings take the
   new preset.
3. Deleting a category that an active listing uses is refused; only deactivating it is
   allowed.
4. With "casino" prohibited, a listing or creative that contains it is rejected.
5. With a prohibited character such as the zero-width space (U+200B), a creative that
   contains it is rejected.

Not in scope: staff account management (ADY-052) and creative uploads themselves
(ADY-055). The audit entries are shown on `/admin/audit` ([story #39](story-039.md)). This story provides the checks that ADY-055 calls;
see [Creative hook](#creative-hook-for-ady-055).

## Categories

Categories moved from a fixed enum into the `ad_categories` table. The slug is the
permanent key: listings store it, links and filters use it, and the API still returns a
listing's `category` as the slug string. Only the display name changes on a rename.

| Action     | Allowed when                                    | Effect                                                                           |
| ---------- | ----------------------------------------------- | -------------------------------------------------------------------------------- |
| Rename     | The name (2–60 characters) is not taken         | Shows everywhere at once; listings keep the slug                                 |
| Deactivate | Another category stays active                   | Not offered for new listings or moves; listings that use it keep it              |
| Activate   | Always                                          | Offered again                                                                    |
| Delete     | No listing uses it, in any state                | Row removed                                                                      |
| Add        | Name and slug are free; slug derived if omitted | Active, placed last, with no preset                                              |
| Preset     | Values within the limits below                  | New listings, and listings moved to the category, copy it; others keep their own |

A category used by a paused, expired, or soft-deleted listing cannot be deleted either,
because the listing row keeps a foreign key to it. The error says which kind of use
blocks it and points to deactivation.

A listing saved in an inactive category is refused with `category_inactive`, unless the
category is unchanged: an owner can still edit a listing whose category was retired.

### Placement presets

| Field                  | Meaning                                       | Limits                             |
| ---------------------- | --------------------------------------------- | ---------------------------------- |
| `formats`              | Allowed creative formats; empty means any     | JPG, PNG, GIF, WEBP, MP4, PDF, TXT |
| `dimensions`           | Allowed pixel sizes; empty means any          | At most 12, each side 1–10,000 px  |
| `max_file_size_kb`     | Maximum file size; `null` means no limit      | 1–512,000 KB (1 KB = 1,024 bytes)  |
| `max_duration_seconds` | Maximum video duration; `null` means no limit | 1–3,600 s                          |

The defaults (migration `0018`) are:

| Category           | Formats            | Sizes (px)                       | Max size | Max duration |
| ------------------ | ------------------ | -------------------------------- | -------- | ------------ |
| Website banners    | JPG, PNG, GIF      | 728×90, 300×250, 160×600, 320×50 | 150 KB   | —            |
| Sponsored articles | JPG, PNG, PDF, TXT | —                                | 5 MB     | —            |
| Social media posts | JPG, PNG, MP4      | 1080×1080, 1080×1350, 1080×1920  | 30 MB    | 60 s         |
| Video integrations | MP4                | 1920×1080, 1080×1920             | 50 MB    | 60 s         |
| Stream ads         | PNG, GIF, MP4      | 1920×1080                        | 10 MB    | 30 s         |
| In-app mobile ads  | JPG, PNG, GIF      | 320×50, 300×250, 320×480         | 150 KB   | —            |

A preset is copied, not referenced: `listings.preset` holds the preset in effect when the
listing was published or moved to its category, and an order copies the listing's preset
into `requirements_snapshot.preset` when it is created. Changing a category's preset
therefore affects new listings only; existing listings and orders keep theirs.

## Validation rules

Prohibited words and characters apply to listing text and to creatives. Text checked on a
listing: title, description, specification labels and values, audience country and
socioeconomic group, and audience traits. A listing is checked when it is created and
when a text field is sent in an edit; published listings are not re-scanned when a rule
is added.

| Rule      | Matching                                                                                                                    |
| --------- | --------------------------------------------------------------------------------------------------------------------------- |
| Word      | Whole word in any letter case: "casino" rejects "Casino night" and "online-casino", not "casinos"                           |
| Phrase    | Words in order, separated by spaces, hyphens, or underscores: "online casino" rejects "ONLINE-casino", not "online, casino" |
| Character | Exact code point anywhere, checked before words: U+200B rejects "Hidden" + U+200B + "text"                                  |

Before matching words, text is normalized (NFKC, invisible format characters removed,
case folded), so "C" + U+200B + "asino" and full-width "ｃａｓｉｎｏ" still match
"casino". Words are stored lower case with single spaces and are 1–60 characters with at
least one letter or digit. A character is entered as itself or as a code point (`U+200B`); letters, digits,
spaces, tabs, and line breaks cannot be prohibited.

A rejected save answers `422` with one entry per problem, located at the field:

```json
{
  "detail": [
    {
      "loc": ["body", "title"],
      "msg": "Remove the prohibited word “casino”.",
      "type": "prohibited_word"
    },
    {
      "loc": ["body", "specs", 0, "value"],
      "msg": "Remove the prohibited character U+200B ZERO WIDTH SPACE.",
      "type": "prohibited_character"
    }
  ]
}
```

## Audit log

Every change is recorded with `audit.service.record` (FR-116), with the administrator as
actor and `{"old": …, "new": …}` details.

| Action                         | Target                 | Details                                           |
| ------------------------------ | ---------------------- | ------------------------------------------------- |
| `category.created`             | `ad_category`, slug    | `new`: name and preset                            |
| `category.renamed`             | `ad_category`, slug    | Old and new name                                  |
| `category.activated`           | `ad_category`, slug    | `false` → `true`                                  |
| `category.deactivated`         | `ad_category`, slug    | `true` → `false`                                  |
| `placement_preset.changed`     | `ad_category`, slug    | Old and new preset                                |
| `category.deleted`             | `ad_category`, slug    | `old`: name, active, and preset                   |
| `prohibited_word.added`        | `prohibited_word`      | `new`: the word                                   |
| `prohibited_word.removed`      | `prohibited_word`      | `old`: the word                                   |
| `prohibited_character.added`   | `prohibited_character` | `new`: "U+200B ZERO WIDTH SPACE"; target `U+200B` |
| `prohibited_character.removed` | `prohibited_character` | `old`: the same text                              |

One request that renames a category and changes its preset writes two entries.

## API

| Endpoint                                             | Who            | Result                                                   |
| ---------------------------------------------------- | -------------- | -------------------------------------------------------- |
| `GET /api/v1/categories`                             | Anyone         | Every category with `active`, `position`, and `preset`   |
| `GET /api/v1/admin/categories`                       | Administrators | The same plus `active_listings` and `listings` counts    |
| `POST /api/v1/admin/categories`                      | Administrators | `201`; body `{name, slug?, preset?}`                     |
| `PATCH /api/v1/admin/categories/{slug}`              | Administrators | Any of `{name, active, preset}`, applied all or nothing  |
| `DELETE /api/v1/admin/categories/{slug}`             | Administrators | `204`, or `409 category_in_use`                          |
| `GET /api/v1/admin/validation`                       | Administrators | `{words, characters}`                                    |
| `POST /api/v1/admin/validation/words`                | Administrators | `201`; body `{word}`                                     |
| `DELETE /api/v1/admin/validation/words/{id}`         | Administrators | `204`                                                    |
| `POST /api/v1/admin/validation/characters`           | Administrators | `201`; body `{character}`, the character or `U+XXXX`     |
| `DELETE /api/v1/admin/validation/characters/{id}`    | Administrators | `204`                                                    |
| `POST /api/v1/admin/validation/check`                | Administrators | `{passed, problems}` for `{text}`; nothing is stored     |
| `POST /api/v1/admin/validation/check-file?filename=` | Administrators | `{passed, problems}` for a raw file body; nothing stored |

`GET /api/v1/listings?category=` accepts any slug, and the listing search also matches
the category's current name. Listing responses gain `preset`, and order
`requirements` gain `preset`.

| Status | `type`                                                                              | Cause                                               |
| ------ | ----------------------------------------------------------------------------------- | --------------------------------------------------- |
| 401    | `not_authenticated`                                                                 | No valid access token                               |
| 403    | `administrator_required`                                                            | Not an administrator                                |
| 404    | `category_not_found`, `prohibited_word_not_found`, `prohibited_character_not_found` | Unknown slug or id                                  |
| 409    | `category_in_use`                                                                   | Deleting a category that a listing uses             |
| 409    | `category_name_taken`, `category_slug_taken`                                        | Name or slug already used                           |
| 409    | `last_active_category`                                                              | Deactivating or deleting the only active category   |
| 409    | `prohibited_word_exists`, `prohibited_character_exists`                             | Already on the list                                 |
| 413    | `file_too_large`                                                                    | `check-file` body above the platform attachment cap |
| 422    | `category_slug_invalid`, `category_slug_required`                                   | Bad slug, or none can be derived from the name      |
| 422    | `preset_format_unknown` and the field limits                                        | Preset outside the limits above                     |
| 422    | `prohibited_word_*`, `character_*`                                                  | Word or character that cannot be a rule             |
| 422    | `category_unknown`, `category_inactive`                                             | Listing saved with an unknown or retired category   |
| 422    | `prohibited_word`, `prohibited_character`                                           | Listing text that breaks a rule                     |

## Persistence

Migration `0018_categories_and_validation_rules`:

- creates `ad_categories` (`slug` primary key, unique `name`, `active`, `position`,
  `preset` JSON, timestamps) and inserts the six defaults;
- replaces the check constraint on `listings.category` with a foreign key to
  `ad_categories.slug` and an index;
- adds `listings.preset` and fills it from each listing's category;
- creates `prohibited_words` (unique `word`) and `prohibited_characters` (unique
  `code_point`), both empty.

The downgrade restores the enum check constraint, so it fails while a listing uses a
category an administrator added; reassign or delete those listings first.

`just seed` re-adds any default category the demo needs if an administrator deleted it.

## Web

- **/admin/categories** lists every category with its state, slug, usage, and preset.
  **Edit** opens the name and preset in place; **Deactivate**/**Activate** toggles it;
  **Delete** asks for confirmation, or explains at once why a category in use cannot be
  deleted. A form at the end adds a category.
- **/admin/validation** has the two lists with add and remove, and a **Try the rules**
  panel that checks a sample text or file exactly as listings and creative uploads are
  checked.
- Every page loads the categories from `GET /categories` after it starts, so a rename
  shows on the home page, the filters, and the listing forms without a deployment. Until
  the API answers, the six defaults are shown.
- The listing form offers active categories only. When an edited listing's category is
  retired, it stays selected and is labelled "(no longer offered)". The hint under the
  select shows the preset the listing will copy.
- A listing page shows its own placement preset.

Both admin pages show "Administrators only" to other accounts. Navigation links are not
added here, because the header is being changed in parallel; link **Categories** to
`/admin/categories` and **Validation rules** to `/admin/validation` next to Settings in
the administrator's menu.

## Creative hook for ADY-055

The creative upload should call, in order:

1. `categories.presets.PlacementPreset.from_stored(order.requirements_snapshot["preset"])`
   and its `check_file(content_type, size)` for format and file size
   (`creative_format_not_allowed`, `creative_too_large`). Pixel size and duration need the
   decoded file and are compared with `dimensions` and `max_duration_seconds` by ADY-055.
2. `validation_rules.service.check_creative_upload(session, data=…, filename=…, text=…)`
   for FR-121/FR-122. It checks the file name, an optional ad text (caption or headline),
   and the content of text-based files (plain text, HTML, SVG, UTF-8 or UTF-16 with a
   byte-order mark). Images, videos, and PDFs are recognized by signature and checked by
   name only.

Both return `Problem(type, msg, match, loc)` lists with `loc` `("file",)`,
`("filename",)`, or `("text",)`. An empty list means the creative passed; otherwise answer
`422` with `{"loc": ["body", *loc], "msg": msg, "type": type}` per problem and do not
store the file. `checker.check_creative(rules, …)` is the same check without a database
session.

## How to demo

1. `just seed`, then sign in as `admin@demo.adify.app` with `AdifyDemo123`.
2. Open `/admin/categories`. Edit **Stream ads**, rename it to "Live-stream ads", and
   save. The home page tiles and the listing filters show the new name.
3. Edit **Website banners**, set **Maximum file size (KB)** to 200, and save. Sign in as
   a provider, start a new offering in Website banners: the hint shows "up to 200 KB",
   and the published listing page shows the 200 KB preset. An older banner listing still
   shows 150 KB.
4. Back as the administrator, press **Delete** on a category with listings: the page
   explains that it is in use. Press **Deactivate** instead: the new-listing form no
   longer offers it, and its listings still show it.
5. Open `/admin/validation`, add "casino", and try to publish a listing titled "Casino
   banner": the error appears under the title. In **Try the rules**, check a text file
   containing "casino": it would be rejected.
6. Add `U+200B`. Check a text file that contains a zero-width space: it would be rejected
   with "The file contains the prohibited character U+200B ZERO WIDTH SPACE."
7. Inspect `audit_log` for the `category.*`, `placement_preset.changed`,
   `prohibited_word.*`, and `prohibited_character.*` entries.

## Tests

- `backend/tests/test_categories.py`: public and admin lists, rename, preset change with
  new listings taking it and old listings and orders keeping theirs, deactivation and the
  last-active guard, delete refused for active and other listings, add with a derived or
  given slug, validation limits, audit entries, and administrator access.
- `backend/tests/test_validation_rules.py`: word and character normalization and
  matching (case, boundaries, phrases, invisible characters, full-width forms), listing
  create and edit rejections with field locations, the creative check on names, captions,
  UTF-8 and UTF-16 text, and binary files, the check endpoints, duplicates, audit
  entries, and administrator access.
- `frontend/tests/e2e/admin-categories.spec.ts` and `admin-validation.spec.ts`: the five
  acceptance cases through the UI with a mocked API, client-side validation, the
  non-administrator view, the listing form's category options and preset hint, and axe
  checks at 360 and 1440 px.

## Open questions

- The default presets follow common ad sizes; confirm them against the SRS appendix.
- Presets are per category. An owner cannot tailor a preset per listing.
- Word rules match whole words only. Stems, wildcards, and look-alike letters from other
  scripts (homoglyphs) are not matched.
- Text inside PDFs and images (OCR) is not checked.
- Adding a rule does not re-scan published listings.
- Category order is fixed by `position`; reordering is not exposed in the UI or API.
- Server-rendered pages show the default category names until the browser loads the
  current list.
