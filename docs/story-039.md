# Story — Audit moderator actions (ADY-039)

## Source and scope

Sprint 3, priority High, estimate 5 (ADY-039). Requirements: **FR-070** (the moderation
audit log records who did what, to which target, and when, and is retained indefinitely),
**FR-103** (all moderators have equal permissions; administrators have every moderator
permission), **FR-110** (administrators can perform moderator actions), and **FR-116**
(changes are audited, including a setting's old and new value).

This story adds the missing audit records for the moderation actions that exist today and
the administrator-only log that displays every recorded action:

- removing a listing or a review (ADY-037),
- moving a report through `open → in_review → resolved|dismissed` (ADY-035),
- the platform-setting, category, validation-rule, and staff-account changes already
  audited by ADY-052–ADY-054.

Out of scope: warn, suspend, and ban (ADY-038) and dispute decisions (ADY-031/ADY-032)
are not implemented on any branch, so their actions cannot be logged yet. They already
have the shared audit helper and the page; their stories only need to call
`audit.record` with their own action names. The audit table keeps the generic
`action`, `target_type`, `target_id`, and `details` columns, so no schema change is needed
when they arrive.

## One audit table

Before this story, content removals were written to a separate `moderation_actions`
table and report decisions were not recorded at all. ADY-039 removes the separate table
and records both in `audit_log`, the table ADY-053 introduced for platform settings:

| Column        | Content                                                      |
| ------------- | ------------------------------------------------------------ |
| `actor_id`    | The moderator or administrator who acted                     |
| `action`      | A dotted verb, such as `moderation.review_removed`           |
| `target_type` | `listing`, `review`, `moderation_report`, …                  |
| `target_id`   | The target's id or stable key, such as a setting key or slug |
| `details`     | JSON facts: `{"old": …, "new": …}`, a reason, a title, etc.  |
| `created_at`  | When the action happened, in UTC                             |

An entry is added to the same session and committed with the change it records, so an
action is never saved without its entry, or the other way round. Entries are never
updated or deleted; deleting the acting account leaves them in place because the actor is
a foreign key to a retained account row.

The actions this story adds:

| Action                             | When                            | Details                                    |
| ---------------------------------- | ------------------------------- | ------------------------------------------ |
| `moderation.listing_removed`       | A moderator removes a listing   | `old: active`, `new: removed`, `title`     |
| `moderation.review_removed`        | A moderator removes one review  | `old: published`, `new: removed`, `rating` |
| `moderation.report_status_changed` | A report moves between statuses | `old`, `new`, and the dismissal `reason`   |

Existing actions stay as they are: `platform_setting.changed`, `category.*`,
`placement_preset.changed`, `prohibited_word.*`, `prohibited_character.*`, and
`staff_account.*`.

## Administrator-only API

`GET /api/v1/admin/audit-log` returns the log newest first, 50 entries per page by default.
It uses the same `AdministratorAccount` dependency as the other administration endpoints:
a moderator is refused with `403 administrator_required` (FR-103), not shown a filtered
view.

| Query         | Meaning                                                  |
| ------------- | -------------------------------------------------------- |
| `action`      | Exact action, such as `moderation.report_status_changed` |
| `actor_id`    | Entries made by one staff account                        |
| `target_type` | Entries about one kind of target                         |
| `limit`       | 1–200, default 50                                        |
| `offset`      | Default 0                                                |

Each item carries the actor (`id`, `display_name`, `role`), action, target type and id,
the `details` object, and `created_at`. The response also carries `total`, so the page can
paginate without guessing.

| Status | `type`                   | Cause                              |
| ------ | ------------------------ | ---------------------------------- |
| 401    | `not_authenticated`      | No access token                    |
| 403    | `administrator_required` | A customer, provider, or moderator |
| 422    | —                        | An invalid filter or page size     |

## Web

- `/admin/audit` (**Audit log**) is linked in the administrator header and on the staff
  panel. It lists the entries newest first with the time, actor and role, action, target,
  and an old → new change line; a reason is appended for dismissed reports.
- The **Target** filter narrows the list to one kind of target; **Previous** and **Next**
  page through the rest.
- A moderator or a participant who opens the URL directly sees **Administrators only** and
  the API refuses the request, so the data never reaches the page.

## Persistence

Migration `0027` (renumbered with the ADY-037 stack) now only adds the
`listings.moderated_at` and `participant_reviews.deleted_at` columns. The
`moderation_actions` table is not created; `audit_log` from migration `0017` holds those
entries instead.

## Demo

With the local stack running (`just up-detached`) and seeded (`just seed`):

1. Sign in as `moderator@demo.adify.app` / `AdifyDemo123`. Remove the published review on
   Digital Daily's **Rating** tab, or remove a listing from its details page.
2. Sign out and sign in as `admin@demo.adify.app` / `AdifyDemo123`. Open **Audit log**:
   the removal shows the moderator as the actor, the target, and the time.
3. Change a platform setting on **Platform settings**. The log then shows
   `platform_setting.changed` with the old and new values.
4. Sign in as the moderator and open `/admin/audit`: the page says **Administrators only**
   and the API answers `403 administrator_required`.
5. The seed provides one moderator only. Create a second moderator at `/admin/staff`, or
   sign in as the same moderator twice; both moderators can remove content because
   FR-103 gives every moderator the same permissions, and each removal is recorded against
   the moderator who performed it.

## Automated acceptance

- `backend/tests/test_audit_log.py`: a review removal is audited and visible to an
  administrator, report status changes keep both transitions and the dismissal reason,
  settings keep old and new values, moderators and participants get
  `403 administrator_required`, an administrator can perform moderator actions, two
  moderators can perform the same action, pagination and filters, entries survive the
  actor's deactivation, and a removal that changes nothing writes nothing.
- `backend/tests/test_moderation_removals.py`: the existing removal and report-workflow
  behavior is unchanged, and its audit assertions now read `audit_log`.
- `frontend/tests/e2e/audit-log.spec.ts`: the administrator's table (actor, action,
  target, time, old → new, reason), the target filter, the moderator refusal, and
  accessibility.

## Open TBDs

- Warn, suspend, ban, and dispute decisions are not implemented yet (ADY-038, ADY-031–032).
  When they arrive they should call `audit.record` with their own action names; the page
  and the API need no change.
- The log is retained indefinitely, as the ticket requires. There is no retention job or
  export; a future compliance story may add one.
- The page shows the target id rather than resolving every target to a title, because a
  removed listing or review is intentionally kept without a public page. The removal
  entries include the title or rating in `details` for context.
