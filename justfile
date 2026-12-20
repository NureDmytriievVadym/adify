default:
    @just --list

# Development stack in the foreground with Compose Watch. Ctrl+C stops watching.
# Source edits are synced into the containers; no host bind mounts are used.
up *args:
    docker compose up --build --watch {{args}}

# Detached stack for checks, CI-like runs, or when you do not need live sync.
up-detached *args:
    docker compose up --build -d {{args}}

down *args:
    docker compose down {{args}}

logs *service:
    docker compose logs -f {{service}}

# The checks below run inside the running watcher containers, so they see synced code.
# Start the stack with `just up` first.
lint:
    docker compose exec -T frontend npm run format:check
    docker compose exec -T frontend npm run lint
    docker compose exec -T frontend npm run check
    docker compose exec -T backend ruff check .
    docker compose exec -T backend ruff format --check .

test:
    docker compose exec -T backend pytest

# Formatting writes to the host tree, so it needs the host toolchain.
# Use format-on-save in the editor instead if Node.js/uv are not installed.
format:
    npm run format
    uv run --project backend ruff format backend

# Playwright image with source baked in; no bind mount and no host browsers required.
# Extra args go to Playwright: `just e2e --project=chromium`.
e2e *args:
    docker compose run --rm --build e2e npm run test:e2e --workspace @adify/web -- {{args}}

# Demo data: 3 customers, 3 providers, 1 moderator, 1 administrator, 13 listings, and 3 orders.
# Safe to re-run; `just seed --reset` recreates the demo rows.
seed *args:
    docker compose exec -T -e ADIFY_ALLOW_SEED=true backend python -m adify_api.seed {{args}}

# FR-109: create the first administrator on a deployment with no active one.
# The password is read from ADIFY_BOOTSTRAP_PASSWORD or prompted for.
bootstrap-admin *args:
    docker compose exec -e ADIFY_BOOTSTRAP_PASSWORD="${ADIFY_BOOTSTRAP_PASSWORD:-}" backend python -m adify_api.bootstrap_admin {{args}}

# FR-048–FR-050, FR-132: unpaid, review, and start timeouts. A deployment schedules the
# job daily with cron; `--now 2026-12-04T12:00:00+00:00` replays a later date.
order-timeouts *args:
    docker compose exec -T backend python -m adify_api.jobs --job orders {{args}}

# ADY-066: send failed notification emails again once their retry time has come
# (after 5, 15, 60, and 240 minutes, then give up). A deployment runs it every few minutes.
notification-emails *args:
    docker compose exec -T backend python -m adify_api.jobs --job notifications {{args}}

# ADY-060: push and notify whoever can still add dispute evidence 24 hours before the
# counter-evidence period ends. A deployment runs it hourly.
dispute-reminders *args:
    docker compose exec -T backend python -m adify_api.jobs --job dispute-reminders {{args}}

# All scheduled jobs; extra args go to the CLI. Use `--job unpaid`, `--job review`, or
# `--job start` for one order timeout, and `--job date`, `--job inactivity`, or
# `--job listings` for the listing rules (FR-021–FR-023).
jobs *args:
    docker compose exec -T backend python -m adify_api.jobs {{args}}

# Android client (Flutter). These run on the host, not in the Compose stack, so
# they need Flutter and the Android SDK installed (see mobile/README.md).
mobile-get:
    cd mobile && flutter pub get

mobile-check:
    cd mobile && dart format --output=none --set-exit-if-changed lib test
    cd mobile && flutter analyze
    cd mobile && flutter test

mobile-run *args:
    cd mobile && flutter run {{args}}

# Release APK; signed with key.properties when present, debug key otherwise.
mobile-apk *args:
    cd mobile && flutter build apk --release {{args}}

# Install the built APK on the connected device or emulator (ADY-002 acceptance).
mobile-install:
    adb install -r mobile/build/app/outputs/flutter-apk/app-release.apk
