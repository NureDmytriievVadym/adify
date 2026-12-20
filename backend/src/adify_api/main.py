import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import socketio
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import AnyHttpUrl

from adify_api.api.v1.accounts import register
from adify_api.api.v1.auth import confirm_reset, sign_in_with_password
from adify_api.api.v1.router import router
from adify_api.api.v1.staff import create_staff
from adify_api.chats.realtime import create_chat_socket
from adify_api.core.config import get_settings
from adify_api.core.http_metrics import HttpMetrics, HttpMetricsMiddleware
from adify_api.core.private_files import PrivateStorageUnavailable
from adify_api.notifications.push import PushDispatchMiddleware

PASSWORD_ENDPOINTS = (register, sign_in_with_password, confirm_reset, create_staff)


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    if request.scope.get("endpoint") not in PASSWORD_ENDPOINTS:
        return await request_validation_exception_handler(request, exc)

    # A body-level error can carry the entire submitted object, including a valid password.
    detail = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


async def private_storage_error(_request: Request, _exc: PrivateStorageUnavailable) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": [
                {
                    "loc": ["body"],
                    "type": "file_storage_unavailable",
                    "msg": "File storage is temporarily unavailable. Try again shortly.",
                }
            ]
        },
    )


def create_app() -> FastAPI:
    settings = get_settings()
    metrics_file = os.getenv("ADIFY_HTTP_METRICS_FILE")
    metrics = HttpMetrics(Path(metrics_file)) if metrics_file else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(metrics.publish()) if metrics else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
        description="Shared REST API for Adify web and native Android clients.",
        lifespan=lifespan,
    )
    # Innermost, so the pushes a request raised go out only after its response.
    app.add_middleware(PushDispatchMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if settings.environment == "production":
        app.add_middleware(HTTPSRedirectMiddleware)
        # Validate Host before it can be used to construct a redirect.
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=[AnyHttpUrl(settings.api_public_url).host],
            www_redirect=False,
        )
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(PrivateStorageUnavailable, private_storage_error)
    app.include_router(router)
    app.state.chat_socket = create_chat_socket(settings)
    app.mount("/socket.io", socketio.ASGIApp(app.state.chat_socket, socketio_path=None))
    if metrics:
        app.add_middleware(HttpMetricsMiddleware, metrics=metrics)
    return app


app = create_app()
