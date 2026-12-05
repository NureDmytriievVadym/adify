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

Source is copied into the images, and Compose Watch mirrors edits into the running
containers. No host directory is bind-mounted, so host and container UIDs do not
need to match. Changes under `frontend/` and `backend/` reload automatically;
changes to `package.json`, `package-lock.json`, `pyproject.toml`, or `uv.lock`
trigger a rebuild. Generated files (`node_modules`, `.svelte-kit`, `.venv`) stay
inside the containers. Compose uses local development defaults; optional overrides
are documented in `.env.example`. PostgreSQL 18 and Redis run on the internal
Compose network; the backend applies database migrations on start.

## Demo data

With the development stack running, fill PostgreSQL with eight verified demo accounts
(three customers, three providers, one administrator, one moderator), thirteen listings
covering all six categories, and three orders that lock the category of Digital Daily's
banner offering (FR-017). Two completed orders carry participant reviews: one is left for
practicing review submission and one has a published review to report or remove
(ADY-034, ADY-035, ADY-037). Digital Daily's newsletter offering is expired, so it
cannot be resumed (FR-019):

Sign in as Olena Marchenko or Digital Daily and open **Chats**. Their conversation
for the banner offering contains all three demo orders.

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
| administrator | `admin@demo.adify.app`              | Adify Admin        |
| moderator     | `moderator@demo.adify.app`          | Demo Moderator     |

Sign in as Demo Moderator to remove listings from the listing details page or reviews
from a public profile's **Rating** tab. Sign in as Adify Admin to change platform settings
and to open the administrator-only audit log.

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
database uses its demo administrator instead. Staff sign in on the web only: a moderator
opens `/staff`, and an administrator also gets the administration pages. See
[story #52](docs/story-052.md).

## Scheduled listing expiry

Listings end at 23:59 Kyiv time on the date their owner selected, and the active
listings of an owner who has not signed in for three months are expired by a job
(FR-021–FR-023). The job runs once per invocation and is intended for cron:

```sh
just jobs --job listings                  # both listing rules at the current time
just jobs --job date                      # owner-selected dates, run at 23:59 Europe/Kyiv
just jobs --job inactivity                # three-month inactivity and email notices
just jobs --now 2026-11-14T23:59+02:00    # replay a moment for a demo
```

`just jobs` without `--job` runs every scheduled job, including the order start
timeout (`just order-timeouts`). The inactivity notice is emailed through the same
Gmail/Mailpit service as the verification codes. See
[story #15](docs/story-015.md) for the cron example and the demo.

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

## Repository

```text
frontend/        Svelte 5 + SvelteKit, TypeScript, adapter-node
  docker/        Dockerfile, Playwright Dockerfile, and Compose service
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
[story #11](docs/story-11.md), [story #5](docs/story-05.md), [story #15](docs/story-015.md), [story #16](docs/story-16.md), [story #17](docs/story-17.md), [story #19](docs/story-19.md), [story #20](docs/story-20.md), [story #21](docs/story-21.md), [story #22](docs/story-022.md), [story #23](docs/story-23.md), [story #52](docs/story-052.md), [story #55](docs/story-55.md), [story #58](docs/story-58.md), [stories #25–26](docs/story-25-26.md),
[listings ADY-008–010](docs/story-08-10.md),
[editing listings](docs/story-edit-listing.md),
[password reset](docs/story-password-reset.md),
[pausing and resuming listings](docs/story-pause-resume-listing.md),
[deleting listings](docs/story-delete-listing.md),
[platform settings](docs/story-platform-settings.md),
[categories and validation rules](docs/story-categories-validation.md), and
[the moderation audit log](docs/story-039.md). The source
documents are supplied alongside this repository and are not modified here.

Executed checks and the Docker-based browser-test command are recorded in
[verification](docs/verification.md).
