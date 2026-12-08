"""ADY-066 (COM-003): failed notification emails are retried with growing delays."""

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest
from conftest import verify_contacts
from sqlalchemy import select

from adify_api import jobs
from adify_api.accounts.models import Account
from adify_api.core import mail
from adify_api.notifications import service
from adify_api.notifications.models import Notification

pytestmark = pytest.mark.anyio


@pytest.fixture
async def olena(client, sessionmaker):
    body = {
        "display_name": "Olena",
        "email": "olena@example.com",
        "phone": "+380671111111",
        "role": "customer",
        "password": "secret123",
    }
    assert (await client.post("/api/v1/accounts", json=body)).status_code == 201
    await verify_contacts(sessionmaker, "olena@example.com")
    tokens = await client.post(
        "/api/v1/auth/sign-in", json={"email": "olena@example.com", "password": "secret123"}
    )
    return {"Authorization": f"Bearer {tokens.json()['access_token']}"}


class Mailbox:
    """Fails while ``down`` is true, then delivers into ``delivered``."""

    def __init__(self) -> None:
        self.down = True
        self.delivered: list[EmailMessage] = []

    def __call__(self, message: EmailMessage) -> None:
        if self.down:
            raise OSError("smtp is down")
        self.delivered.append(message)


@pytest.fixture
def mailbox(monkeypatch) -> Mailbox:
    box = Mailbox()
    monkeypatch.setattr(mail, "_send", box)
    return box


async def notify(sessionmaker) -> Notification:
    async with sessionmaker() as session:
        account = await session.scalar(select(Account).where(Account.email == "olena@example.com"))
        return await service.notify(session, account, "report_resolved", "Title", "Body")


async def stored(sessionmaker) -> Notification:
    async with sessionmaker() as session:
        return await session.scalar(select(Notification))


def aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


async def test_a_failed_email_is_scheduled_and_sent_when_due(sessionmaker, olena, mailbox):
    before = datetime.now(UTC)
    await notify(sessionmaker)
    first = await stored(sessionmaker)
    assert (first.email_status, first.email_attempts) == ("failed", 1)
    assert aware(first.next_email_at) - before >= timedelta(minutes=5)

    mailbox.down = False
    async with sessionmaker() as session:
        assert await service.retry_due_emails(session, before + timedelta(minutes=4)) == 0
    async with sessionmaker() as session:
        assert await service.retry_due_emails(session, before + timedelta(minutes=6)) == 1

    sent = await stored(sessionmaker)
    assert (sent.email_status, sent.email_attempts, sent.next_email_at) == ("sent", 2, None)
    assert len(mailbox.delivered) == 1


async def test_the_delay_grows_and_the_fifth_failure_gives_up(sessionmaker, olena, mailbox):
    attempted = datetime.now(UTC)
    await notify(sessionmaker)
    delays = []
    moment = attempted
    for _ in range(4):
        notification = await stored(sessionmaker)
        # The next attempt is scheduled from the moment the last one failed.
        delays.append(aware(notification.next_email_at) - attempted)
        moment = aware(notification.next_email_at) + timedelta(seconds=1)
        attempted = datetime.now(UTC)
        async with sessionmaker() as session:
            await service.retry_due_emails(session, moment)

    given_up = await stored(sessionmaker)
    assert [round(delay.total_seconds() / 60) for delay in delays] == [5, 15, 60, 240]
    assert (given_up.email_status, given_up.email_attempts) == ("given_up", 5)
    assert given_up.next_email_at is None
    async with sessionmaker() as session:
        assert await service.retry_due_emails(session, moment + timedelta(days=1)) == 0


async def test_the_in_app_notification_stays_after_giving_up(client, sessionmaker, olena, mailbox):
    await notify(sessionmaker)
    async with sessionmaker() as session:
        for _ in range(4):
            await service.retry_due_emails(session, datetime.now(UTC) + timedelta(days=1))

    [item] = (await client.get("/api/v1/notifications", headers=olena)).json()
    assert item["email_status"] == "given_up"


async def test_the_notifications_job_retries_due_emails(
    sessionmaker, olena, mailbox, monkeypatch, capsys
):
    await notify(sessionmaker)
    mailbox.down = False
    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: sessionmaker)

    result = await jobs.run(datetime.now(UTC) + timedelta(minutes=6), job="notifications")

    assert result.emails_retried == 1
    assert "1 notification email(s) delivered on retry" in capsys.readouterr().out
