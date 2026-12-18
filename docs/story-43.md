# ADY-043 — Remove a connected website (FR-108)

A user can remove a connected website, verified or not.

## What was built

- **T1, remove endpoint and profile update.** `DELETE /accounts/me/websites/{id}` answers 204.
  Another user's website, or an id that does not exist, answers 404 `website_not_found`, so ids
  reveal nothing. The website is deleted, not hidden: adding the same domain again issues a new
  token and needs a new verification. On the account page each website has a **Remove** button;
  a confirmation says what changes (a verified website's publication links will show the
  customer a warning), then the row disappears and the page says which domain was removed.
- **T2, removed domains and the publication-URL check.** The check of FR-127 (ADY-059) reads
  the provider's verified websites each time it runs, so a removed domain stops matching at
  once. If only a subdomain remains verified, it still matches. A result that was stored
  before the removal is not rewritten: it records what was true when the provider submitted the
  work.

## Not covered

- Connected social accounts (ADY-040) are not in the product yet; their removal belongs to that
  ticket.
- This ticket builds on `orders/publication.py` from ADY-059 (PR #65); merge that first.
