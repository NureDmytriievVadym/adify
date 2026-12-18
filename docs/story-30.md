# Story #30 — Open a dispute with explanation and evidence

## Source and scope

Sprint 3, priority High (ADY-030). Requirement **FR-052**, with FR-051 (a disputed order is
frozen), FR-053 (transitions), and FR-050 (no automatic completion while disputed).

> Either order participant shall be able to dispute an order that is in progress, or an order
> in the in review state before its 14-day automatic-completion deadline. The disputing
> participant shall submit a text explanation and may attach evidence files.

Builds on the order state machine of ADY-027, which already owns the dispute transition.
Out of scope: notifying the other participant and their counter-evidence (ADY-031, FR-089,
FR-090) and the moderator's decision ([story #32](story-32.md), FR-054).

## Rules

| Situation                                            | Result                                        |
| ---------------------------------------------------- | --------------------------------------------- |
| Participant, order in progress or in review in time  | `201`; the order is `disputed`                |
| In review after the automatic-completion deadline    | `409 review_window_closed`                    |
| Any other state, including already disputed          | `409 order_not_disputable`                    |
| Empty explanation, or longer than 2,000 characters   | `422 dispute_explanation_required/_too_long`  |
| More than 5 files, a file over 10 MB, empty, malware | The evidence errors of FR-041; nothing stored |
| Not a participant                                    | `403 not_order_participant`                   |
| Email or phone not verified                          | `403 verification_required`                   |

While disputed, the participants cannot submit or accept work, change stages, evidence,
creatives, or the destination link, cancel, or reject.

## API

| Endpoint                           | Result                                            |
| ---------------------------------- | ------------------------------------------------- |
| `POST /api/v1/orders/{id}/dispute` | Multipart `explanation` and optional `files`      |
| `GET /api/v1/orders/{id}/dispute`  | The dispute for either participant, `404` if none |

## Persistence

Migration `0030` adds `order_disputes` (order, who opened it, explanation, time, and the
evidence submission holding the files). Files go through the same scan, limits, storage, and
download as other evidence, so they also appear in the order's evidence list.

## Web

The order page of an order in progress or in review has a **Dispute** section: **Open a
dispute** shows the explanation and file fields, and the step is confirmed because only a
moderator can undo it. A disputed order shows who opened the dispute, when, why, and the
files.

## Open TBDs

- The explanation length (2,000 characters here) and the file limits.
- Counter-evidence while disputed: done in [story #31](story-31.md).

## Automated acceptance

`backend/tests/test_disputes.py` and `frontend/tests/e2e/order-dispute.spec.ts`.
