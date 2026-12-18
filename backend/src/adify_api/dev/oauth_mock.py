"""Development-only OAuth 2.0 provider standing in for the social platforms (ADY-040, SW-004).

Docker Compose runs it as ``oauth-mock`` and lists the platforms in
``ADIFY_SOCIAL_MOCK_PLATFORMS``, so account connections can be shown without registering an
app with every platform. For each platform it serves the authorization-code flow: a consent
page with Allow and Cancel, a single-use code exchanged for a bearer token, and an identity
endpoint shaped like that platform's real answer, so the API runs the same code it runs
against the real platforms. The account name typed on the consent page picks the account:
the same name is the same account, another name another one. Everything lives in memory.
"""

import hashlib
import html
import re
import secrets
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from adify_api.social.platforms import PLATFORMS

DEFAULT_ACCOUNT = "adify-creator"


def account_name(raw: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "", raw.strip())[:40]
    return name or DEFAULT_ACCOUNT


def account_number(platform: str, name: str) -> str:
    """A stable numeric id per platform and account name, as most platforms use."""
    digest = hashlib.sha256(f"{platform}:{name.lower()}".encode()).hexdigest()
    return str(int(digest[:15], 16))


def identity(platform: str, name: str) -> dict[str, Any]:
    number = account_number(platform, name)
    match platform:
        case "youtube":
            channel = "UC" + hashlib.sha256(number.encode()).hexdigest()[:22]
            return {"items": [{"id": channel, "snippet": {"title": name, "customUrl": f"@{name}"}}]}
        case "twitch":
            return {"data": [{"id": number, "login": name.lower(), "display_name": name}]}
        case "instagram":
            return {"user_id": number, "username": name.lower()}
        case "discord":
            return {"id": number, "username": name.lower(), "global_name": name}
        case "tiktok":
            return {"data": {"user": {"open_id": f"-000{number}", "display_name": name}}}
        case "linkedin":
            return {"sub": f"li-{number}", "name": name}
        case _:
            return {"id": number, "name": name}


def _page(title: str, body: str, status_code: int = 200) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>
body{{font-family:system-ui,sans-serif;background:#f4f1ec;margin:0;padding:24px 16px}}
main{{max-width:520px;margin:40px auto;background:#fff;border-radius:16px;padding:24px}}
.mock{{background:#fff3cd;padding:8px 12px;border-radius:8px;font-size:14px}}
label{{display:block;margin:16px 0 4px;font-size:14px}}
input{{width:100%;box-sizing:border-box;padding:10px;font-size:16px}}
.actions{{display:flex;gap:8px;margin-top:16px}}
button{{padding:10px 16px;font-size:15px;border:0;border-radius:8px;background:#111;
color:#fff;cursor:pointer}}.cancel{{background:#e5e5e5;color:#111}}
</style></head><body><main>
<p class="mock">Development OAuth provider. No real account is used or contacted.</p>
{body}
</main></body></html>""",
        status_code=status_code,
    )


def _redirect_target(redirect_uri: str) -> str:
    parts = urlsplit(redirect_uri)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise HTTPException(400, "redirect_uri must be an http(s) URL.")
    return redirect_uri


def _back(redirect_uri: str, **params: str) -> RedirectResponse:
    joiner = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(f"{redirect_uri}{joiner}{urlencode(params)}", status_code=303)


def create_app() -> FastAPI:
    codes: dict[str, dict[str, str]] = {}
    tokens: dict[str, dict[str, str]] = {}
    app = FastAPI(title="OAuth test provider", docs_url=None, redoc_url=None)

    def platform_name(platform: str) -> str:
        if platform not in PLATFORMS:
            raise HTTPException(404, "Unknown platform.")
        return PLATFORMS[platform].name

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        names = ", ".join(platform.name for platform in PLATFORMS.values())
        return _page(
            "OAuth test provider",
            "<h1>OAuth test provider</h1><p>Serves the consent screens of "
            f"{html.escape(names)} for local development. Start a connection from the "
            "Adify account page.</p>",
        )

    @app.get("/{platform}/authorize", response_class=HTMLResponse)
    async def consent(
        platform: str,
        request: Request,
        redirect_uri: str = "",
        state: str = "",
        response_type: str = "",
    ) -> HTMLResponse:
        name = platform_name(platform)
        client = request.query_params.get("client_id") or request.query_params.get("client_key")
        if response_type != "code" or not client or not state or not redirect_uri:
            return _page(
                "Invalid request",
                "<h1>Invalid request</h1><p>Expected response_type=code, a client id, a "
                "redirect_uri and a state.</p>",
                400,
            )
        _redirect_target(redirect_uri)
        return _page(
            f"Sign in with {name}",
            f"""<h1>Sign in with {html.escape(name)}</h1>
<p>Adify asks to confirm which {html.escape(name)} account is yours. It does not get your
audience, posts or statistics.</p>
<form method="post" action="/{html.escape(platform)}/authorize">
<input type="hidden" name="redirect_uri" value="{html.escape(redirect_uri)}">
<input type="hidden" name="state" value="{html.escape(state)}">
<label for="account">{html.escape(name)} account name</label>
<input id="account" name="account" value="{DEFAULT_ACCOUNT}" autocomplete="off">
<div class="actions"><button name="decision" value="allow">Allow</button>
<button class="cancel" name="decision" value="cancel">Cancel</button></div></form>""",
        )

    @app.post("/{platform}/authorize")
    async def decide(
        platform: str,
        redirect_uri: str = Form(),
        state: str = Form(),
        decision: str = Form(),
        account: str = Form(""),
    ) -> RedirectResponse:
        platform_name(platform)
        target = _redirect_target(redirect_uri)
        if decision != "allow":
            return _back(
                target,
                error="access_denied",
                error_description="The user cancelled the consent screen.",
                state=state,
            )
        code = secrets.token_urlsafe(24)
        codes[code] = {"platform": platform, "account": account_name(account), "uri": target}
        return _back(target, code=code, state=state)

    @app.post("/{platform}/token")
    async def exchange(platform: str, request: Request) -> JSONResponse:
        platform_name(platform)
        form = await request.form()
        grant = codes.pop(str(form.get("code", "")), None)
        if (
            form.get("grant_type") != "authorization_code"
            or not (form.get("client_id") or form.get("client_key"))
            or not form.get("client_secret")
            or grant is None
            or grant["platform"] != platform
            or grant["uri"] != form.get("redirect_uri")
        ):
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        token = secrets.token_urlsafe(32)
        tokens[token] = grant
        if platform == "instagram":
            user_id = account_number(platform, grant["account"])
            return JSONResponse({"data": [{"access_token": token, "user_id": user_id}]})
        return JSONResponse({"access_token": token, "token_type": "bearer", "expires_in": 3600})

    @app.get("/{platform}/identity")
    async def who(platform: str, authorization: str = Header("")) -> JSONResponse:
        platform_name(platform)
        grant = tokens.get(authorization.removeprefix("Bearer ").strip())
        if grant is None or grant["platform"] != platform:
            return JSONResponse({"error": "invalid_token"}, status_code=401)
        return JSONResponse(identity(platform, grant["account"]))

    return app


app = create_app()
