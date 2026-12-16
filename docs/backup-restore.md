# PostgreSQL backup and restore

Both Compose configurations run the same `backup` service with PostgreSQL 18
client tools. This procedure covers ADY-045-T4 and can be reused for the
ADY-046-T4 restore drill.

The [ADY-046 verification guide](ady-046-operational-nfr.md) defines the
acceptance checks for SRS v1.5 NFR-REL-002, NFR-REL-003, NFR-MNT-001 and
§3.8 (4). The existing database drill provides a starting point for the
monthly isolated drill, including verification of required external files
and reconciliation with Mono.

## Schedule and retention

- The service runs daily at **03:00 UTC** by default. Set
  `ADIFY_BACKUP_TIME_UTC=HH:MM` in the Compose environment to change it.
  After the scheduled time, the service checks whether that UTC day already
  has a verified backup. A successful manual backup also satisfies that day's
  schedule. A service starting after the scheduled time catches up for the
  current day. Failures retry on subsequent checks, about once a minute.
- Backups are kept for **seven days** from publication. The scheduler checks
  retention about once a minute and removes expired backup directories from its
  dedicated volume. A stopped service applies retention when it starts again.
- The job writes a PostgreSQL custom archive into a private staging directory,
  reads the entire archive using `pg_restore`, writes a SHA-256 checksum and
  publishes the directory with an atomic rename. Failed and interrupted runs
  have no published directory. Abandoned staging directories are cleaned up at
  the next backup. Restore verifies the checksum and reads the archive before
  it creates a target database.
- Job logs include UTC time, the archive ID and the stage of a failure. Raw
  PostgreSQL diagnostics are omitted from job logs because they can include
  statements or row values. Monitor the logs and the age of the last successful
  archive on the deployment. The scheduler tracks successful backups by UTC
  date. Verify actual intervals between automatic backups against the SRS
  limit of 24 hours and measure RPO and RTO separately in a timed drill.

## Backup access and coverage

`postgres_backups` is a Docker volume dedicated to the backup service. The
container runs as `postgres`, creates directories with mode `0700` and files
with mode `0600`, and publishes no ports. The web, API and Caddy do not mount the
volume. The Compose database password is provided via the libpq environment,
never in CLI arguments or job logs. Docker and host administrators can access the
volume. Restrict their access and use encrypted host storage or an approved
encrypted backup destination for production. Keep production credentials in the
deployment secret store. The archive itself uses PostgreSQL compression and
contains sensitive data, including password hashes, personal data and payment
metadata.

The archive includes the application database schema, data, foreign keys,
Alembic revision and chat attachment payloads stored in PostgreSQL. This is a
logical backup of one database. Recreate PostgreSQL roles and deployment
credentials separately. The recovery role becomes owner of restored objects
and deployment-specific grants must be reapplied where needed.

Public listing files and legacy order files live in `uploads_data`. Recover their
bytes from a matching volume backup. Legacy chat attachment bytes are included in
the database dump. With R2 configured, the dump contains the keys and metadata for
new protected files. Recover the matching objects with their original keys before
serving restored records. The PostgreSQL job neither copies nor deletes R2 objects.
See [private file storage and retention](private-file-storage.md) for recovery and
deployment details.

## PowerShell operations

Run from the repository root. For the HTTP development stack:

```powershell
$compose = @('compose')
& docker @compose up -d --build --wait backup
& docker @compose logs --since 24h backup
& docker @compose exec -T backup bash /usr/local/bin/adify-backup backup
& docker @compose exec -T backup bash /usr/local/bin/adify-backup list
```

For the Caddy deployment stack, use the same commands with its Compose options
and environment file:

```powershell
$compose = @('compose', '--env-file', 'C:\private\adify-deploy.env', '-f', 'deploy/compose.yml')
```

For a schedule change, edit `ADIFY_BACKUP_TIME_UTC` in the stack's environment
file and apply it with `& docker @compose up -d --no-deps backup`. The list
command prints only published archives with a matching checksum. For a manual
restore, choose an archive ID from that list and a fresh database name on a
recovery PostgreSQL instance. Run the backup service with access to the private
archive volume and the recovery instance's libpq settings. The following
command assumes the selected Compose project is an **isolated recovery project**:

```powershell
$artifact = 'adify-YYYYMMDDTHHMMSSZ-xxxxxxxx' # Replace with a listed archive ID.
& docker @compose exec -T backup bash /usr/local/bin/adify-backup restore $artifact adify_restored
```

Restore never overwrites an existing database. It creates the target from
`template0` and restores in one transaction. If the transaction fails, the new
empty database is left for inspection. Recover only trusted archives. Verify
data, external files and permissions before pointing application traffic at
the recovered database.

## Automated restore drill

Run the same drill used by CI from PowerShell:

```powershell
& .\deploy\backup\drill.ps1
```

It creates a uniquely named Compose project with a temporary environment file,
separate PostgreSQL and backup volumes, and no published ports. It applies
Alembic migrations, seeds demo data, inserts a synthetic payment and a chat
attachment, then checks manual and scheduled backups, seven-day expiry and
rejection of failed or corrupt archives. It restores into a second database
and compares row contents, links, validated foreign keys and the Alembic revision.
It prints the project, environment-file path and override path for inspection.
Use those values to stop the test services without removing their volumes:

```powershell
docker compose --env-file $drillEnv -p $drillProject -f deploy/compose.yml -f $drillOverride stop
```
