from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from email.message import EmailMessage

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from adify_api.accounts.models import Account
from adify_api.categories.defaults import default_categories
from adify_api.core import mail
from adify_api.core.config import get_settings
from adify_api.core.db import Base, get_session
from adify_api.main import create_app
from adify_api.notifications import push
from adify_api.platform_settings.models import StoredSetting


@pytest.fixture(autouse=True)
def attachment_storage(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Uploads stay local unless an integration test opts into a test bucket."""
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path / "attachments"))
    monkeypatch.setattr(get_settings(), "r2_bucket", "")
    monkeypatch.setattr(get_settings(), "r2_legacy_bucket", "")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    # Migration 0018 creates the six default categories; the test schema needs them too.
    async with maker() as session:
        session.add_all(default_categories())
        await session.commit()
    yield maker
    await engine.dispose()


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
async def client(
    app: FastAPI, sessionmaker: async_sessionmaker[AsyncSession]
) -> AsyncIterator[AsyncClient]:
    async def session_override() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    # ADY-060: pushes queued during a request are sent after it with a session of their own.
    push.use_sessionmaker(sessionmaker)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    push.use_sessionmaker(None)


@pytest.fixture(autouse=True)
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Captures every email and dev-outbox SMS instead of talking to an SMTP server."""
    messages: list[EmailMessage] = []
    monkeypatch.setattr(mail, "_send", messages.append)
    return messages


class FakePushSender:
    """Records every push instead of calling Firebase (ADY-060). Tokens in ``invalid`` are
    answered as unregistered, and ``error`` makes every send raise."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, push.PushMessage]] = []
        self.invalid: set[str] = set()
        self.error: Exception | None = None

    async def send(self, token: str, message: push.PushMessage) -> push.PushResult:
        if self.error is not None:
            raise self.error
        if token in self.invalid:
            return push.PushResult.INVALID_TOKEN
        self.sent.append((token, message))
        return push.PushResult.SENT

    def to(self, token: str) -> list[push.PushMessage]:
        return [message for sent_to, message in self.sent if sent_to == token]


@pytest.fixture(autouse=True)
def pushes() -> Iterator[FakePushSender]:
    """No test talks to Firebase; the ones about push read what was sent here."""
    fake = FakePushSender()
    push.use_push_sender(fake)
    yield fake
    push.use_push_sender(None)


async def verify_contacts(sessionmaker: async_sessionmaker[AsyncSession], email: str) -> None:
    async with sessionmaker() as session:
        await session.execute(
            update(Account)
            .where(Account.email == email)
            .values(email_verified=True, phone_verified=True)
        )
        await session.commit()


async def save_setting(
    sessionmaker: async_sessionmaker[AsyncSession], key: str, value: int | str
) -> None:
    """Stores a platform setting directly, as if an administrator had saved it (FR-113)."""
    async with sessionmaker() as session:
        session.add(StoredSetting(key=key, value=Decimal(value)))
        await session.commit()
