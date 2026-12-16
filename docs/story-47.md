# Story #47 — Complete legal policies and launch reviews

## Source and scope

Epic: Security, legal and launch readiness. Sprint 4, priority High (ADY-047).
Primary requirements: SRS §2.4 (general constraints), **OTH-003** (terms and moderation
policies), **OTH-004** (legal review), NFR-SEC-006.

> The product owner, together with external legal counsel, shall finalize the terms of service,
> privacy policy, advertising-content policy, dispute policy, review policy, payment and escrow
> terms, and moderation procedures during the sprint preceding MVP release. (OTH-003)

The ticket has four tasks:

| Task                                | What it is                                                                       | Done here                               |
| ----------------------------------- | -------------------------------------------------------------------------------- | --------------------------------------- |
| ADY-047-T1 Draft core policies      | Terms of service, privacy policy, payment and escrow terms                       | Drafted from the SRS                    |
| ADY-047-T2 Draft remaining policies | Advertising content policy, dispute policy, review policy, moderation procedures | Drafted from the SRS                    |
| ADY-047-T3 Legal review, approvals  | The product owner and external legal counsel read and approve every text         | **Not done: it needs people, not code** |
| ADY-047-T4 Publish links, consent   | Public policy pages, links in the footer, a consent checkbox on the registration | Done                                    |

The texts are **drafts**. Each says so on the page, and every point the SRS leaves open is
listed under "Still to be confirmed by legal counsel" instead of being guessed. They are not
legal advice. Counsel's edits go into `frontend/src/lib/legal/policies.ts` only, and
`POLICY_STATUS` in the same file changes from "Draft" once they are approved.

## Policies

Seven policies, each built only from rules the SRS already states:

| Policy                     | Slug                         | Main SRS sources                                              |
| -------------------------- | ---------------------------- | ------------------------------------------------------------- |
| Terms of service           | `terms-of-service`           | §1, FR-078, FR-079, NFR-SEC-002, FR-067, FR-068               |
| Privacy policy             | `privacy-policy`             | NFR-SEC-002, NFR-SEC-003, NFR-SEC-004, §3.8 data requirements |
| Payment and escrow terms   | `payment-and-escrow-terms`   | FR-055, FR-056, FR-057, FR-058, FR-092, FR-093, SW-001        |
| Advertising content policy | `advertising-content-policy` | §2.2 categories, FR-062, FR-115, FR-121, FR-122               |
| Dispute policy             | `dispute-policy`             | FR-050 to FR-054, FR-089 to FR-091                            |
| Review policy              | `review-policy`              | FR-059, FR-060, FR-065, FR-066, FR-100, FR-101                |
| Moderation procedures      | `moderation-procedures`      | FR-061 to FR-070, FR-102 to FR-104                            |

## Web

- `/legal` lists the policies; `/legal/<slug>` shows one with its sections, a draft notice and
  links to the others. An unknown slug is a 404.
- The footer links to the terms, the privacy policy and the list, replacing "Policies will be
  published before launch."
- Registration has a required checkbox, "I agree to the Terms of service and the Privacy
  policy", with both links opening in a new tab so the form is not lost. Without it the form
  shows an error, moves focus to the checkbox and sends nothing.

## Open TBDs

- **The acceptance is not recorded.** The registration API takes no acceptance field (it
  rejects unknown fields), and the SRS has no data requirement for it. Recording who accepted
  which version and when is a backend change to registration and the accounts table; it should
  be decided with legal counsel, since they may require it.
- Legal review (T3): the product owner and counsel approve the texts, then the draft notices
  and `POLICY_STATUS` are removed.
- Every "still to be confirmed" point in the policies: liability, governing law, the list of
  prohibited advertising, cross-border processing, retention longer than 3 years, the support
  contacts.
- Users who registered before this ticket have not accepted anything. Asking them to accept
  at their next sign-in needs the acceptance record above.

## Automated acceptance

`frontend/tests/e2e/legal-policies.spec.ts` covers the policy list, every policy page and its
sections, the SRS facts in three policies, the 404 page, the footer links, registration refused
without consent (nothing sent, focus on the checkbox), registration after consent, the consent
links, and runs axe on the policy pages and the registration form. `registration.spec.ts` now
ticks the checkbox in its shared form filler.
