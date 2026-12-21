# Architecture baseline

## Decisions

The supplied **Adify – SRS.pdf**, v1.5 (16 December 2026), is the requirements
baseline. The [ADY-046 verification guide](ady-046-operational-nfr.md) maps
the operational requirements in §3.5 and §3.8 to verification criteria.

| Area        | Baseline                                                             | Reason                                                                                     |
| ----------- | -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| Repository  | `frontend`, `backend`; npm workspace + independent uv package        | One repository, independently buildable clients and API; no heavy orchestration dependency |
| Web         | Svelte 5, SvelteKit 3, strict TypeScript, Node adapter               | SRS-prescribed stack; SSR, file-based routing, straightforward Node deployment             |
| Backend     | Python 3.13, FastAPI, versioned `/api/v1` routes                     | One OpenAPI contract for the web and future Flutter Android client                         |
| Persistence | PostgreSQL 18 via async SQLAlchemy 2 and Alembic; Redis in Compose   | Selected by the SRS; each story adds its tables as a reviewed migration                    |
| Interface   | Shared semantic components and CSS variables                         | Small initial UI, mobile-first constraints, straightforward extension by designers         |
| Tooling     | npm + uv lockfiles, ESLint, Prettier, Ruff, pytest, Playwright + axe | Reproducible installation and executable acceptance checks                                 |

Node.js 24 LTS and Python 3.13 are pinned at the major/minor level in runtime
files. Docker builds use `npm ci` and `uv sync --frozen`. Versions of third-party
actions and base images should be maintained by the infrastructure owner.

## Runtime boundaries

SvelteKit renders the preview pages from explicitly labeled presentation fixtures.
Registration, sign-in, and the account page call the API from the browser at
`PUBLIC_API_BASE_URL`; the API allows the web origins listed in `ADIFY_CORS_ORIGINS`
with credentials. The backend exposes a process-liveness endpoint, accounts,
authentication, and Swagger/OpenAPI documentation.

Authentication follows NFR-SEC-001: a 15-minute HS256 JWT access token sent as
`Authorization: Bearer`, and a 30-day refresh token rotated on every use and
stored only as a SHA-256 hash. The web keeps the access token in memory and the
refresh token in an HttpOnly `adify_refresh` cookie scoped to `/api/v1/auth`;
native clients request it in the response body. `ADIFY_JWT_SECRET` must be set
outside local development.

Production web and Android data flows use the shared FastAPI REST API over HTTPS.
Chat uses Socket.IO over WSS in production to notify participants of new messages.
Sending, attachment access and history use the existing authorized REST routes.
The browser reconciles chat history using REST after reconnecting and periodically.
Both clients must stay independent of PostgreSQL, Redis,
Mono, and storage credentials. Future contracts should be derived from FastAPI's
OpenAPI schema rather than maintaining duplicate handwritten schema definitions.
Do not add a second business API in SvelteKit route handlers.

Time-based listing expiry is already in
`adify_api.jobs` and runs once per cron invocation (see [story #15](story-015.md)).
The current `/api/v1/health` route reports process liveness. Availability
verification under NFR-AVA-001 also requires automated checks of the public
application and its critical backend services.

## Local services

`just up` (`docker-compose.yml`) builds development images containing the source
and starts PostgreSQL 18 and Redis under Compose Watch. Watch rules sync `frontend`
and `backend` edits into the containers, use `sync+restart` for Alembic migrations
and configuration, and rebuild on dependency manifests. No host source directory
is bind-mounted, so host and container UIDs/GIDs do not need to match; generated
files stay inside the containers. The web runs Vite HMR and the backend uses
uvicorn reload plus an Alembic upgrade on start.

Only web and API ports are published, bound to loopback. PostgreSQL 18 stores its
volume at `/var/lib/postgresql` using the version-specific internal layout; uploads,
PostgreSQL, and Redis use named volumes, not host paths. `just e2e` builds a
separate Playwright image with source baked in, so tests need neither host
browsers nor a bind mount. CI starts the same stack without watch. The local
development stack serves HTTP. No external services are needed for the preview.

The development and deployment Compose stacks use the same PostgreSQL backup
job and restore drill. See [backup and recovery](backup-restore.md) for scheduling,
retention and ownership of files outside the database.

## Production HTTPS

[`deploy/compose.yml`](../deploy/compose.yml) runs the web, API, PostgreSQL and Caddy.
Only Caddy publishes ports. It redirects HTTP with `308`, terminates TLS and
routes `/api/v1/*` and `/socket.io/*` to FastAPI under the same origin as the web.
It preserves the public `Host` and supplies the forwarded IP and scheme. Uvicorn
trusts only Caddy's configured IP. If the default Docker subnet conflicts with
an existing network, set `ADIFY_PROXY_SUBNET`, `ADIFY_PROXY_DYNAMIC_RANGE` and
`ADIFY_PROXY_IP`. Keep Caddy's static IP inside the subnet and outside its dynamic range.

The Compose file sets the web and API origins, exact CORS origin, fixed Node
adapter origin and production mode. The auth cookie is `Secure; HttpOnly; SameSite=Lax`.
Reset links and Mono return URLs use the configured origin. Mono callbacks use
`/api/v1/payments/mono/webhook` on the same origin. Configure SMTP and Mono credentials
in the deployment environment when enabling those integrations.

Socket.IO accepts the current access token and chat ID in the authentication
packet. Both the connection and subsequent notifications require an active
participant. The server sends an update signal only, then the browser loads the
messages through REST. The deployment runs one API worker so all chat sockets
and broadcasts share a process. Multiple API workers or replicas require a
shared Socket.IO message manager.

### Local HTTPS and WSS

Set `ADIFY_JWT_SECRET` and a URL-safe `POSTGRES_PASSWORD` in an environment file
outside the repository. Add `ADIFY_HTTP_PORT=8080`, `ADIFY_HTTPS_PORT=8443` and
`ADIFY_PUBLIC_ORIGIN=https://localhost:8443`. The defaults bind Caddy to loopback
and use its local CA. Start the stack and export the public CA certificate:

```sh
docker compose --env-file /path/to/tls.env -f deploy/compose.yml up --build -d --wait
docker compose --env-file /path/to/tls.env -f deploy/compose.yml cp caddy:/data/caddy/pki/authorities/local/root.crt /path/to/adify-local-ca.crt
curl --cacert /path/to/adify-local-ca.crt https://localhost:8443/api/v1/health
```

Keep the exported CA outside the repository and trust it in a test browser.
For a fresh local database, run `python -m adify_api.seed` inside the backend
with `ADIFY_ALLOW_SEED=true`. Open the same seeded conversation as its two
participants, send a message and check for a `wss://` connection and an update
frame in the recipient's Network tab. The root Compose file still serves local
development over HTTP with separate volumes and services.

### Public deployment

Set `ADIFY_SITE_HOST` to the DNS name, `ADIFY_PUBLIC_ORIGIN` to its HTTPS origin,
`ADIFY_BIND_ADDRESS` to the host's intended listener address and use ports 80
and 443. Leave `ADIFY_TLS_DIRECTIVE` explicitly empty for Caddy's automatic
public certificates. For a pre-issued certificate, set it to
`tls /certs/fullchain.pem /certs/privkey.pem` and mount those files read-only
into Caddy with a deployment override that lives outside the repository.
For Android App Links (ADY-063), set `ADIFY_ANDROID_CERT_SHA256` to the app's
signing certificate fingerprints and build the APK for `ADIFY_SITE_HOST`; see
[story #63](story-63.md). Store the JWT and database secrets outside source control. Make ports 80 and 443
reachable for public TLS and keep the app and database ports private. Verify
HTTP redirection, certificates, cookie rotation, chat WSS and signed Mono
callback delivery on the public deployment.

## UI extension

`+layout.svelte` owns the header, footer, and skip link. Routes own page composition.
Reusable components provide icons, cards, preview notices, and self-contained
CSS artwork. The mobile header uses an actual button with `aria-expanded` and
`aria-controls`; Escape closes it and navigation resets it. The UI supports
reduced-motion preferences. User-facing prices always show UAH.

SvelteKit 3 configuration lives in `vite.config.ts`. Local module imports use
the package's `#lib/*` mapping with explicit file extensions. Fonts are served
locally through Fontsource; preview pages do not depend on third-party requests.

The visual direction is an initial implementation choice: detailed design-system
requirements remain TBD in UI-005. The six categories follow FR-014. There is no
campaign analytics or profile-setup UI. Example order content is read-only and
does not implement transitions, payment handling, authorization, or persistence.
