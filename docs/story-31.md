# Story #31 — Notify the other participant and collect counter-evidence

## Source and scope

Sprint 3, epic Disputes and moderation, estimate 5 (ADY-031). Requirements: **FR-089** (the
other participant is notified of a dispute) and **FR-090** (counter-evidence within 3
business days; the moderator decides after that).

> As the other order participant, I want to be notified when a dispute is opened and have
> time to submit counter-evidence, so I can respond before a decision.

Builds on opening a dispute ([story #30](story-30.md)), notifications
([story #44](story-44.md)), and the full-refund decision of [story #29](story-29.md). The
other decision outcomes (full payout, a split, asking for more evidence) are
[story #32](story-32.md).
Android push for the dispute is #60.

## Rules

| Situation                                                 | Result                                                                        |
| --------------------------------------------------------- | ----------------------------------------------------------------------------- |
| A participant opens a dispute                             | The other participant gets an in-app notification and an email                |
| The email cannot be sent                                  | The dispute is still opened; the in-app notification stays, the email retries |
| The dispute is opened                                     | `evidence_due_at` = 3 business days later, same time of day, Kyiv calendar    |
| The other participant adds a note, files, or both in time | `201`; listed as counter-evidence and in the order's evidence                 |
| … more than once                                          | Every answer is kept, oldest first                                            |
| The participant who opened the dispute tries to answer    | `403 counter_evidence_not_yours`                                              |
| Anyone else, or a staff account                           | `403 not_order_participant` / `403 role_not_allowed`                          |
| Empty answer, note over 2,000 characters, file rules      | `422 evidence_empty`, `evidence_note_too_long`, and the evidence file errors  |
| After `evidence_due_at`                                   | `409 counter_evidence_closed`                                                 |
| The order is not disputed (or the dispute is decided)     | `409 order_not_disputed`                                                      |
| A moderator decides before `evidence_due_at`              | `409 counter_evidence_period_open` with the deadline; nothing changes         |

**Business days.** Monday to Friday on the Kyiv calendar, the same rule payouts use; public
holidays are not known yet. The period ends at the same time of day as the dispute was
opened: Thursday 14:34 → Tuesday 14:34; a dispute opened on Saturday or Sunday counts from
Monday (Saturday 10:00 → Wednesday 10:00). The number of days is the platform setting
**Counter-evidence period** (`counter_evidence_business_days`, default 3, 1–15); a change
applies to disputes opened afterwards. The period cannot end early: a moderator waits even
if the answer has already arrived, as the ticket asks.

The notification tells the other participant when the period ends, in Kyiv time, and links
to the order. Disputes opened before this story get `evidence_due_at` equal to their opening
time, so they can be decided at once.

## API

| Endpoint                                                            | Who                      | Result                                                             |
| ------------------------------------------------------------------- | ------------------------ | ------------------------------------------------------------------ |
| `POST /api/v1/orders/{id}/dispute/counter-evidence`                 | The other participant    | Multipart `note` and/or `files`; answers the dispute               |
| `GET /api/v1/orders/{id}/dispute`                                   | Participants             | Adds `evidence_due_at`, `evidence_period_open`, `counter_evidence` |
| `GET /api/v1/moderation/disputes`                                   | Moderator, administrator | Undecided disputes; those that can be decided first                |
| `GET /api/v1/moderation/disputes/{order_id}`                        | Moderator, administrator | The order, the dispute with counter-evidence, all order evidence   |
| `GET /api/v1/moderation/disputes/{order_id}/evidence/{e}/files/{f}` | Moderator, administrator | An evidence file of a disputed order                               |
| `POST /api/v1/orders/{id}/dispute/resolve`                          | Moderator, administrator | Now `409 counter_evidence_period_open` before the deadline         |

Each counter-evidence item has `id`, `author`, `note`, `files`, and `created_at`, like other
evidence. A queue item has the order (title, price, customer, provider), who opened the
dispute and when, `evidence_due_at`, `evidence_period_open`, and `counter_evidence_count`.
`evidence_period_open` is computed by the API, so the browser clock does not matter.

## Persistence

Migration `0047` adds `order_disputes.evidence_due_at` and the table
`order_dispute_counter_evidence` (dispute, evidence submission). An answer is an ordinary
`order_evidence` row, so its files use the same scan, limits, storage, and downloads.

## Web

- **Order page, Dispute section.** Under the claim, **Counter-evidence** shows the deadline:
  "You can add counter-evidence until …" for the other participant, "<name> can add
  counter-evidence until …" for the one who opened the dispute, and "The counter-evidence
  period ended on …" afterwards. The other participant has a form with **Your side of the
  story** and **Files (optional)**; every answer is listed with its author, time, note, and
  files.
- **Notifications page and email.** "A dispute was opened on your order", with the deadline
  and **Open** to the order.
- **Staff panel → Disputes** (`/staff/disputes`): the queue with customer, provider, when and
  by whom the dispute was opened, how many answers arrived, and either **From <deadline>** or
  **Ready to decide**.
- **Dispute view** (`/staff/disputes/<order>`): the claim and its files, the counter-evidence,
  all order evidence, and **Decision**. Until the period ends the reason field and the
  decision button are disabled and the deadline is shown above them (and is the button's
  accessible description). After it, the moderator writes a reason and confirms. The
  decision options are [story #32](story-32.md).

## Open TBDs

- Public holidays in the business-day count (FR-090 says business days; no calendar is
  defined).
- Whether the participant who opened the dispute can add more evidence during the period;
  here only the other participant answers.
- Whether the period may end early once the other participant has answered.
- Notifying the participant who opened the dispute when an answer arrives.

## Automated acceptance

`backend/tests/test_dispute_counter_evidence.py`: the notification and email reach only the
other participant with the deadline; a mail outage still opens the dispute; the business-day
count (weekends, a Friday night in UTC, the switch to summer time) and the platform setting;
adding counter-evidence (files downloadable, listed in the order's evidence, more than once);
the opener, outsiders, and staff cannot answer; validation and malware; the period closing;
a moderator refused before the deadline and allowed after it; the queue order, the case, and
staff file downloads only for disputed orders; with R2 configured, counter-evidence files are
stored privately, both the moderator and the participants get a signed link, and a failed
save removes the stored object.

`frontend/tests/e2e/dispute-counter-evidence.spec.ts`: the other participant sees the
deadline and answers with a note and a file; an empty answer is explained; the opener sees
the deadline without a form; the form is gone after the period; the moderator queue; the
decision button disabled with the deadline as its description; deciding after the period
with a written reason; participants cannot open the staff view. Both pages pass axe
(`wcag2a`, `wcag21a`).

## Manual demo

1. `just up-detached --wait`, `just seed`. Sign in as a customer with an order in progress
   and open a dispute on the order page.
2. Sign in as the provider: **Notifications** shows "A dispute was opened on your order"
   with the deadline; Mailpit (http://localhost:8025) has the same email. Open the order and
   add counter-evidence with a note and a screenshot.
3. Sign in as a moderator (or the demo administrator) and open **Staff panel → Disputes**.
   The dispute shows **From <deadline>**; in the dispute view the decision is disabled and
   the deadline is shown. To see the decision enabled without waiting three business days,
   move the deadline back in the database:
   `UPDATE order_disputes SET evidence_due_at = now() WHERE order_id = '<order id>';`
