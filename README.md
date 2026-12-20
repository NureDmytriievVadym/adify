# Adify

An internet advertising marketplace for customers and providers in Ukraine.
The product language is English and the currency is UAH.

## Quick start

Install Docker with Compose and [just](https://just.systems/), then run from
this directory:

```sh
just up        # dev stack with Compose Watch; Ctrl+C stops it
just up-detached --wait  # background stack for checks, without live sync
```

- Website: http://localhost:5173
- FastAPI Swagger: http://localhost:8000/docs
- API health: http://localhost:8000/api/v1/health
- Mailpit (verification emails and development SMS): http://localhost:8025
- Mono mock (order payments without a Mono token): http://localhost:8095
- Test DNS zone (TXT records for website verification under `.example` and `.test`): http://localhost:8053
- OAuth test provider (consent screens for social account connections): http://localhost:8096

Open the website on `localhost`. The API also accepts `http://127.0.0.1:5173`, so
public pages load there too, but the sign-in cookie belongs to the `localhost` API
and does not survive a reload on `127.0.0.1`.

Source is copied into the images, and Compose Watch mirrors edits into the running
containers. No host directory is bind-mounted, so host and container UIDs do not
need to match. Changes under `frontend/` and `backend/` reload automatically;
changes to `package.json`, `package-lock.json`, `pyproject.toml`, or `uv.lock`
trigger a rebuild. Generated files (`node_modules`, `.svelte-kit`, `.venv`) stay
inside the containers. Compose uses local development defaults; optional overrides
are documented in `.env.example`. PostgreSQL 18 and Redis run on the internal
Compose network; the backend applies database migrations on start.

For a separate deployment with Caddy, HTTPS and real-time chat over WSS,
see [Production HTTPS and local TLS](docs/architecture.md#production-https).

## Demo data

With the development stack running, fill PostgreSQL with eight verified demo accounts
(three customers, three providers, one moderator, and one administrator), thirteen listings covering all
six categories, and one active order that locks the category of Digital Daily's banner
offering (FR-017).
The seed also adds two completed orders for ADY-034, one for practicing review submission
and one with a published review, plus a private chat with messages.
Digital Daily's newsletter offering is expired (FR-019). To find the three demo orders,
sign in as Olena Marchenko or Digital Daily and open their chat for the banner offering.

```sh
just seed          # safe to re-run; existing demo rows are kept
just seed --reset  # remove the demo accounts and listings, then recreate them
```

The password for every demo account is **`AdifyDemo123`**. Sign in at
http://localhost:5173/sign-in.

| Role          | Email                               | Name               |
| ------------- | ----------------------------------- | ------------------ |
| customer      | `olena.marchenko@demo.adify.app`    | Olena Marchenko    |
| customer      | `andrii.bondar@demo.adify.app`      | Andrii Bondar      |
| customer      | `tetiana.shevchenko@demo.adify.app` | Tetiana Shevchenko |
| provider      | `digital.daily@demo.adify.app`      | Digital Daily      |
| provider      | `sofiia.k@demo.adify.app`           | Sofiia K.          |
| provider      | `pocket.studio@demo.adify.app`      | Pocket Studio      |
| moderator     | `moderator@demo.adify.app`          | Demo Moderator     |
| administrator | `admin@demo.adify.app`              | Adify Admin        |

Sign in as Demo Moderator to remove listings from the listing details page or reviews
from a public profile's **Rating** tab. Sign in as Adify Admin to change platform
settings or open **Audit log**.

Demo data is development-only. The CLI refuses to run unless
`ADIFY_ALLOW_SEED=true`; the `just seed` recipe sets it only for the local backend
container. `--reset` deletes only accounts whose email ends in `@demo.adify.app`,
their listings, and their orders.

## Staff accounts

A fresh deployment creates its first administrator with the bootstrap command, then that
administrator creates moderators and other administrators at `/admin/staff` (FR-109–FR-112):

```sh
ADIFY_BOOTSTRAP_PASSWORD='choose-a-strong-one' just bootstrap-admin \
  --email admin@example.com --display-name "Adify Administrator" \
  --phone +380671234567
```

The command refuses when an active administrator already exists, so the seeded demo
database uses its demo administrator instead. Staff sign in on the web and land on
**Reports**. Moderators can open the staff panel at `/staff`, and administrators can
also open the administration pages. See [story #52](docs/story-052.md).

## Protected file storage

See [private file storage](docs/private-file-storage.md) for Cloudflare R2 setup,
signed downloads, retention and a local PowerShell verification drill.

## Scheduled jobs

PostgreSQL backups run daily in the Compose backup service. See
[backup, retention and restore drill](docs/backup-restore.md) for operation and verification.

The jobs run once per invocation and are intended for cron. They cover the order timeouts
(FR-048–FR-050, FR-132) and listing expiry (FR-021–FR-023):

```sh
just jobs --job orders                    # unpaid, review, and start timeouts
just jobs --job unpaid                    # initial payment overdue
just jobs --job review                    # 14 days in review, not disputed
just jobs --job start                     # paid but not started
just jobs --job listings                  # both listing rules at the current time
just jobs --job date                      # owner-selected dates, run at 23:59 Europe/Kyiv
just jobs --job inactivity                # three-month inactivity and email notices
just jobs --job report-notifications      # retry pending report outcome emails
just jobs --job dispute-reminders         # 24-hour counter-evidence reminders (hourly)
just jobs --now 2026-12-04T12:00:00+00:00 # replay a moment for a demo
```

`just jobs` without `--job` runs every scheduled job. Schedule `dispute-reminders` every
hour so a reminder lands about 24 hours before each counter-evidence deadline
([story #60](docs/story-60.md)). The inactivity notice is emailed
through the same Gmail/Mailpit service as the verification codes. See
[story #15](docs/story-015.md) for listing expiry and [story #27](docs/story-027.md) for
the order state machine and timeouts.

## Evidence malware scanning

Evidence uploads always pass a built-in EICAR signature check, so the test file is
rejected without external services. For full ClamAV scanning start the optional
`malware` profile and point the API at it:

```sh
ADIFY_CLAMAV_HOST=clamav docker compose --profile malware up
```

A configured scanner that is unreachable rejects the upload instead of accepting an
unscanned file. See [story #22](docs/story-022.md) for the limits and the demo.

## Checks

Runtime, lint, backend tests, and browser tests run in containers. Formatting writes
to the host tree and therefore needs Node.js 24 and uv on the host (or use your
editor's format-on-save).

```sh
just up        # keep the watcher running in another terminal
just lint      # Prettier, ESLint, Svelte/TypeScript, Ruff, inside the containers
just test      # backend tests, inside the backend container
just e2e       # Playwright image: Chromium, Firefox, WebKit; no host browsers
just e2e --project=chromium
just format    # host-side Prettier and Ruff; needs Node.js 24 and uv
```

`just lint` and `just test` operate on the synced container state. `just format`
edits the host tree directly. The e2e image is rebuilt from the current source,
so it needs neither the frontend container nor a bind mount. Dependency versions
are recorded in `package-lock.json` and `backend/uv.lock`.

## Android app

`mobile/` holds the native Flutter client (ADY-002). It runs on the host, not in
the Compose stack, and needs Flutter 3.50 plus the Android SDK. See
[mobile/README.md](mobile/README.md) for SDK setup, API base URLs, and release
signing.

```sh
just mobile-get      # dependencies
just mobile-check    # format check, analyze, tests
just mobile-run      # emulator, API at http://10.0.2.2:8000/api/v1
just mobile-apk      # release APK for the acceptance pass
```

CI runs the same checks and uploads the release APK as an artifact.

## Repository

```text
frontend/        Svelte 5 + SvelteKit, TypeScript, adapter-node
  docker/        Dockerfile, Playwright Dockerfile, and Compose service
mobile/          Native Android client: Flutter 3.50, Dart, Android 9+
backend/         FastAPI, versioned REST API, uv-managed Python package
  docker/        Dockerfile and Compose services for API, PostgreSQL 18, Redis
docs/            Architecture, contribution guide, story #1 scope and acceptance
.github/         Pull request checks
docker-compose.yml  Local development stack (includes app Compose files)
justfile         Developer commands
```

Start with [architecture](docs/architecture.md), [contributing](CONTRIBUTING.md),
[story #1](docs/story-01.md), [story #3](docs/story-03.md),
[story #4](docs/story-04.md), [story #7](docs/story-07.md),
[story #11](docs/story-11.md), [story #5](docs/story-05.md), [story #15](docs/story-015.md), [story #16](docs/story-16.md), [story #17](docs/story-17.md), [story #19](docs/story-19.md), [story #20](docs/story-20.md), [story #21](docs/story-21.md), [story #22](docs/story-022.md), [story #23](docs/story-23.md), [story #28](docs/story-28.md), [story #33](docs/story-33.md), [story #38](docs/story-38.md), [story #44](docs/story-44.md), [story #65](docs/story-65.md), [story #66](docs/story-66.md), [story #42](docs/story-42.md), [stories #40–41](docs/story-40.md), [story #52](docs/story-052.md), [story #55](docs/story-55.md), [story #56](docs/story-56.md), [story #58](docs/story-58.md), [story #61](docs/story-61.md), [story #62](docs/story-62.md), [story #64](docs/story-64.md), [stories #25–26](docs/story-25-26.md), [story #24](docs/story-24.md), [story #29](docs/story-29.md), [story #31](docs/story-31.md), [story #32](docs/story-32.md),
[listings ADY-008–010](docs/story-08-10.md),
[editing listings](docs/story-edit-listing.md),
[password reset](docs/story-password-reset.md),
[pausing and resuming listings](docs/story-pause-resume-listing.md),
[deleting listings](docs/story-delete-listing.md),
[platform settings](docs/story-platform-settings.md), and
[categories and validation rules](docs/story-categories-validation.md). The source
documents are supplied alongside this repository and are not modified here.

Executed checks and the Docker-based browser-test command are recorded in
[verification](docs/verification.md).
