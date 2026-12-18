# Stories #40–41 — Connect social accounts, and explain when verification is unavailable

## Source and scope

Epic: Social verification. Backlog priority Must.
ADY-040 (T1 provider interface and configuration, T2 YouTube and the badge, T3 several
accounts without token storage, T4 the other platforms, T5 ownership-only badge) and
ADY-041 (T1 cancelled or failed consent, T2 disabled platforms and account isolation).
Primary requirements: FR-071–FR-075, FR-105, SW-004, SW-005, use case 3.3.7.

> As a user, I want to connect one or more supported social accounts, so I can demonstrate
> account ownership.
>
> As a user, I want an explanation when social verification is unavailable, so I know the
> connection failed without affecting my Adify account.

The badge confirms ownership of the account and nothing more: no audience size,
performance, or traffic figure is requested, stored, or shown (FR-072).

## Rules

| Step       | Behaviour                                                                                                                                                                                                                                           |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Platforms  | YouTube, Twitch, Instagram, Facebook, Discord, TikTok and LinkedIn, each through its standard OAuth 2.0 authorization-code flow. A platform is offered only when an integration is configured for it (SW-005); the others are not listed.           |
| Connect    | The API returns the platform's consent URL with a signed `state` (10 minutes, tied to the user). The platform sends the browser back to `/account/social/callback`, which posts the code and state to the API.                                      |
| Ownership  | The API exchanges the code, reads the account id and public name from the platform's identity endpoint, and drops the token (FR-105). A Google account without a YouTube channel has nothing to verify and is refused (FR-075).                     |
| Several    | Any number of accounts per platform (FR-073). Authorizing an account that is already connected refreshes it instead of adding a copy.                                                                                                               |
| Disconnect | Removes the connection after a confirmation on the page (FR-074).                                                                                                                                                                                   |
| Replace    | Starts a new connection on the same platform; the old account is removed only once the new one is verified, so a cancelled or failed replacement keeps it (FR-074).                                                                                 |
| Failure    | A cancelled consent screen, a refused or expired code, an unreachable platform or an identity without an account answer `verification_unavailable`: “Verification unavailable: … Nothing on your Adify account changed.” Nothing is saved (FR-075). |

Scopes are the smallest that still name the account: `youtube.readonly` (channel id and
title), `instagram_business_basic` (Instagram professional accounts only, which is what the
platform allows), `public_profile`, `identify`, `user.info.basic`, `openid profile`, and no
scope on Twitch.

## API

| Method and path                                     | What it does                                       |
| --------------------------------------------------- | -------------------------------------------------- |
| `GET /api/v1/accounts/me/social-accounts`           | The user's connected accounts                      |
| `GET /api/v1/accounts/me/social-accounts/platforms` | Platforms that can be connected now                |
| `POST /api/v1/accounts/me/social-accounts/connect`  | `{platform, replace_id?}` → the consent URL        |
| `POST /api/v1/accounts/me/social-accounts/callback` | `{state, code?, error?}` → the account, `replaced` |
| `DELETE /api/v1/accounts/me/social-accounts/{id}`   | Disconnect                                         |

Another user's connection answers 404, and a state started by another user is refused.
Staff accounts cannot connect social accounts.

## Persistence

Migration `0046` adds `social_accounts`: platform, the platform's account id, handle,
display name, profile URL and verification time, unique per user, platform and account id.
There is no column for tokens or audience data. Rows go with their account.

## Configuration

`ADIFY_SOCIAL_OAUTH_CLIENTS` holds the clients registered with the platforms, as JSON:
`{"youtube": {"client_id": "...", "client_secret": "..."}}`. Each client needs
`<web origin>/account/social/callback` as its redirect URI. For YouTube that is an OAuth
client in Google Cloud with the YouTube Data API v3 enabled; while its consent screen is in
testing, only the test users added there can sign in.

Compose also runs `oauth-mock` (`adify_api.dev.oauth_mock`), a local OAuth provider for all
seven platforms: a consent page at http://localhost:8096 with an account name, **Allow** and
**Cancel**, single-use codes, and identity answers shaped like each platform's, so the API
runs the same code as against the real platforms. `ADIFY_SOCIAL_MOCK_PLATFORMS` lists the
platforms it serves; a platform with a real client uses the real one. Leaving a platform
out of both stops offering it. The API refuses to start in production with the test
provider configured.

## Automated acceptance

`backend/tests/test_social_accounts.py`: nothing offered without an integration; a real
client produces Google's consent URL; the test provider offers every platform; connecting
YouTube records the claim and the badge fields; the response and the table carry ownership
only; the issued token is stored nowhere; several accounts per platform and re-authorizing
the same one; disconnect and privacy; replace, kept when the replacement is cancelled;
replacing across platforms is refused; cancelled consent, a replayed code, a failing or
unreachable platform and a channel-less Google account change nothing; foreign, expired and
forged states are refused, and a state is not an access token; every platform names the
account; TikTok's `client_key` and Twitch's `Client-Id`; staff are refused; the test
provider is refused in production.
`frontend/tests/e2e/social-accounts.spec.ts`: connect YouTube and see the badge with no
audience figures; a second account on the same platform; a cancelled consent screen says
“Verification unavailable”; replace and disconnect; a disabled platform is not offered; no
integration at all leaves the rest of the account working; no section for staff.

## Manual demo

1. `just up-detached --wait`, `just seed`, sign in as a provider and open **Your account**.
2. Under **Social accounts**, pick YouTube and click **Connect with YouTube**. On the test
   provider's page keep or change the account name and click **Allow**: the account comes
   back with **Ownership verified**.
3. Connect YouTube again with another name: both accounts are listed.
4. Click **Connect with YouTube** and then **Cancel**: “Verification unavailable”, and the
   account page is unchanged.
5. **Replace** one account with a new name, and **Disconnect** another.
6. In `psql`, `select * from social_accounts;` shows no token column.
7. Start the stack with `ADIFY_SOCIAL_MOCK_PLATFORMS=youtube,instagram` in `.env`: only
   those two are offered.
