# Formal package MinIO upload

The failed attempt used a transfer-manager path that sent headers rejected by the HTTPS MinIO gateway. Use `scripts/upload_formal_minio_put_object.py`, which calls `Minio.put_object` directly, sends no custom metadata headers, uses a known object length, and limits internal multipart work to one worker.

Run this from an elevated PowerShell after receiving the endpoint and credentials through the private channel.

```powershell
$env:MINIO_ENDPOINT = "https://120-77-177-171.sslip.io"
$env:MINIO_BUCKET = "dateloop-data"
$env:MINIO_PREFIX = "datasets/dateloop-v0-formal-20261121"
$env:MINIO_ACCESS_KEY = "<private access key>"
$env:MINIO_SECRET_KEY = "<private secret key>"

python scripts/upload_formal_minio_put_object.py `
  --package data/review/dateloop_v0_formal_20261121 `
  --smoke-count 1 `
  --max-workers 1
```

Confirm the smoke receipt reports `status=passed`, `uploaded=1`, and `failed=0`. Then run the full upload.

```powershell
python scripts/upload_formal_minio_put_object.py `
  --package data/review/dateloop_v0_formal_20261121 `
  --smoke-count 0 `
  --max-workers 2 `
  --part-size-mib 10
```

The expected inventory is 5,523 objects and 695,562,871 bytes. The receipt records per-object local SHA-256 and remote size. Credentials must stay in the process environment and must not be added to GitHub, the inventory, or the receipt.

If the one-object smoke still returns `headers present in the request were not signed`, stop the full upload and inspect the HTTPS reverse proxy. It must preserve the original `Host` and `X-Amz-*` signing headers. Do not retry with the old transfer-manager path.
