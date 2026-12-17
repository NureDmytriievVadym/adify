import uuid

from fastapi.responses import FileResponse, JSONResponse

from adify_api.core import private_files, storage

SIGNED_DOWNLOAD_TYPE = "application/vnd.adify.download+json"
PRIVATE_HEADERS = {"Cache-Control": private_files.NO_STORE, "X-Content-Type-Options": "nosniff"}


def signed_download(key: str) -> JSONResponse:
    return JSONResponse(
        {"url": private_files.signed_url(key)},
        media_type=SIGNED_DOWNLOAD_TYPE,
        headers=PRIVATE_HEADERS,
    )


def order_file_download(
    file_id: uuid.UUID,
    key: str | None,
    filename: str | None,
    content_type: str | None,
    *,
    inline: bool = False,
) -> JSONResponse | FileResponse | None:
    if key is not None:
        return signed_download(key)
    path = storage.path_of(file_id)
    if not path.is_file():
        return None
    return FileResponse(
        path,
        media_type=content_type,
        filename=filename,
        content_disposition_type="inline" if inline else "attachment",
        headers=PRIVATE_HEADERS,
    )
