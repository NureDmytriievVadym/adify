# Protected files in Cloudflare R2

With R2 configured, new creative originals and replacement versions, order and
dispute evidence, and chat attachments are written to a private bucket under
opaque object keys. PostgreSQL stores the keys and file metadata. The
existing authenticated download routes enforce membership, roles and file-to-parent
relationships before signing a GET. An authorized cloud download returns
`application/vnd.adify.download+json` with a single `url` and `Cache-Control: private,
no-store`. The web client reads the object without forwarding its Adify token,
cookies or referrer. The signed link grants bearer access to that object up to
its expiry. Keep it out of logs, tickets and screenshots.

Existing creatives and evidence still read from `uploads_data`, and existing chat
attachments still read from PostgreSQL. An HTTP development stack without R2 settings
continues to write to these stores. Public listing attachments and profile images
keep their existing URLs. Apply migration `0044` with the backend deployment. The
migration guards against downgrading while rows still reference R2 objects.

## Switching the HTTPS test stack from SeaweedFS to Cloudflare

Keep existing objects in the previous S3 store. In the backend Compose override,
set `ADIFY_R2_LEGACY_ENDPOINT_URL`, `ADIFY_R2_LEGACY_BUCKET`,
`ADIFY_R2_LEGACY_ACCESS_KEY_ID`, and `ADIFY_R2_LEGACY_SECRET_ACCESS_KEY` to the
old store's configuration, then set the regular `ADIFY_R2_*` values to the new
Cloudflare bucket. The previous endpoint must be reachable by the backend and the
browser. With both stores configured, existing `private/` keys resolve in the
previous store and new uploads use `r2/` keys in Cloudflare. Existing database
rows and object contents stay in place. Use synthetic files for cloud tests.

Keep the same key-to-store mapping when restoring the database. A database
archive contains object keys, with no copy of the objects in either store. A
complete restore requires access to both stores or matching private copies of the
objects. Keep both stores available while retained snapshots reference them,
including evidence for open disputes.

For the local HTTPS frontend, configure the Cloudflare bucket CORS as follows.

```json
[
  {
    "AllowedOrigins": ["https://localhost:5173"],
    "AllowedMethods": ["GET"]
  }
]
```

## Retention and recovery

- The repository's SRS notes leave the evidence retention period TBD
  ([ADY-022](story-022.md)). No approved object retention period is specified for
  these files. Keep evidence with its order, including while a dispute is open.
  Keep past creative versions and chat attachments for the existing workflows.
- Do not enable bucket-wide expiration or delete objects referenced by orders,
  evidence, creative versions or messages. The app only attempts cleanup of new
  uploads known to have no committed reference. Reconcile suspected orphan keys
  after ambiguous failures against the live database and all retained snapshots
  before deleting anything. Agree on permanent-deletion rules before enabling
  automatic object expiration.
- The seven-day [PostgreSQL backup policy](backup-restore.md) applies to database
  backups. Preserve a matching recoverable copy of referenced R2 objects and legacy
  volume files for each retained database restore point. PostgreSQL backups
  include legacy chat bytes and R2 metadata. Recovery uses the original R2 keys
  and a matching `uploads_data` copy, then generates fresh signed URLs. Configure
  and drill the external file copy separately.

## Local recheck in Windows PowerShell

Run from the repository root. Use the separate project below so the check takes
place in its own PostgreSQL, filesystem and S3 volumes. The example ports must be
free. The temporary environment contains generated local-only credentials.

```powershell
$r2TestEnv = Join-Path $env:TEMP 'adify-r2-manual.env'
if (-not (Test-Path -LiteralPath $r2TestEnv)) {
  @(
    'WEB_PORT=19517'
    'API_PORT=19800'
    'MAILPIT_PORT=19825'
    'MONO_MOCK_PORT=19895'
    'R2_TEST_PORT=19333'
    'ADIFY_R2_BUCKET=adify-private'
    'ADIFY_R2_ENDPOINT_URL=http://object-store:8333'
    'ADIFY_R2_PUBLIC_ENDPOINT_URL=http://localhost:19333'
    "ADIFY_R2_ACCESS_KEY_ID=$([guid]::NewGuid().ToString('N'))"
    "ADIFY_R2_SECRET_ACCESS_KEY=$([guid]::NewGuid().ToString('N'))$([guid]::NewGuid().ToString('N'))"
    'ADIFY_R2_SIGNED_URL_TTL_SECONDS=15'
  ) | Set-Content -LiteralPath $r2TestEnv -Encoding ascii
}
$r2Compose = @('compose', '--env-file', $r2TestEnv, '-p', 'adify-r2-manual',
  '-f', 'docker-compose.yml', '-f', 'deploy/compose.r2-local.yml')
docker @r2Compose config --quiet
docker @r2Compose up -d --build --wait object-store backend frontend
docker @r2Compose exec -T -e ADIFY_ALLOW_SEED=true backend python -m adify_api.seed
```

1. Open <http://localhost:19517> and use the [demo accounts](../README.md#demo-data)
   in separate browser profiles. As a customer and provider, create an order for a
   website-banner offer. As the customer, upload a valid 728 × 90 PNG, then preview
   and download it. Send an image in the chat and preview and download it as the
   other participant. To test evidence, pay with Mono mock, start work, upload
   evidence as the provider and download as the customer.
2. In DevTools **Network**, inspect the requests without sharing their contents.
   The protected API route returns `200` with the vendor media type, followed by
   a separate `200` from `localhost:19333`. Verify that the S3 request has no Adify
   Authorization or Cookie header. Keep the API request path for the next step.
3. With <http://localhost:19800/docs> or PowerShell, request that API path as a
   guest and as a different customer. Expect `401` and `403`. Put the same file ID
   under an order or chat the second customer can access. Expect `404` and an error
   response without a signed URL.
4. In **PowerShell 7**, use the authenticated path from step 2. Enter the dev
   participant's access token interactively. The sample prints only HTTP statuses.

```powershell
$api = 'http://localhost:19800'
$filePath = Read-Host 'Protected API path from Network, starting with /api/v1/'
$token = Read-Host 'Dev participant access token' -AsSecureString
$apiReply = Invoke-WebRequest -Uri ($api + $filePath) -Authentication Bearer `
  -Token $token -AllowUnencryptedAuthentication
$signed = ($apiReply.Content | ConvertFrom-Json).url
$unsigned = ([Uri]$signed).GetLeftPart([UriPartial]::Path)
$tampered = $signed -replace '(X-Amz-Signature=)([0-9a-f]+)', '${1}invalid'
$first = (Invoke-WebRequest $signed -SkipHttpErrorCheck).StatusCode
$withoutSignature = (Invoke-WebRequest $unsigned -SkipHttpErrorCheck).StatusCode
$badSignature = (Invoke-WebRequest $tampered -SkipHttpErrorCheck).StatusCode
Start-Sleep -Seconds 16
$expired = (Invoke-WebRequest $signed -SkipHttpErrorCheck).StatusCode
[pscustomobject]@{ Signed=$first; Unsigned=$withoutSignature; Tampered=$badSignature; Expired=$expired }
Remove-Variable signed,tampered,apiReply,token
```

Expect `200`, `403`, `403`, `403`. To stop the isolated stack while keeping its
volumes, run `docker @r2Compose stop`. Before stopping, you can also run the
opt-in backend integration test from a disposable container on the same network.

```powershell
docker @r2Compose run --rm --no-deps -e ADIFY_TEST_R2=1 `
  -e ADIFY_R2_PUBLIC_ENDPOINT_URL=http://object-store:8333 `
  backend python -m pytest -q tests/test_private_r2_files.py
```

SeaweedFS checks S3-compatible signing and browser CORS locally. Cloudflare has its
own bucket configuration and needs a separate staging check.
On the Cloudflare S3 endpoint an unsigned GET can return `400` with
`InvalidArgument`. A modified or expired signature returns `403`. Verify that
these requests cannot retrieve the object bytes.

## Production deployment

1. Provision a dedicated private R2 bucket. Keep `r2.dev` and public custom
   domains disabled. Set `ADIFY_R2_ENDPOINT_URL` to the HTTPS S3 endpoint shown by
   Cloudflare, `ADIFY_R2_BUCKET` to the bucket name and configure a bucket-scoped
   Object Read & Write token through the deployment secret store as
   `ADIFY_R2_ACCESS_KEY_ID` and `ADIFY_R2_SECRET_ACCESS_KEY`. Leave
   `ADIFY_R2_PUBLIC_ENDPOINT_URL` empty. Set `ADIFY_R2_SIGNED_URL_TTL_SECONDS` as
   needed. Default `120`, accepted range `1`–`900` seconds.
2. In bucket CORS, allow `GET` from the exact HTTPS Adify frontend origin for that
   environment. For the current browser fetch there is no custom request header to
   allow. Use the
   [Cloudflare CORS guide](https://developers.cloudflare.com/r2/buckets/cors/) and
   [presigned URL documentation](https://developers.cloudflare.com/r2/api/s3/presigned-urls/).
3. Keep the legacy volume attached and deploy backend and frontend together behind
   Caddy. Confirm preview, upload and download from the HTTPS frontend and repeat
   the unauthorized, unsigned, tampered and expired URL checks against the private
   staging bucket. Validate the file recovery procedure with the PostgreSQL restore
   drill before adopting a production lifecycle policy.
