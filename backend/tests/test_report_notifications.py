import uuid

import pytest
from sqlalchemy import select, update
from test_chats import sign_up
from test_moderation_removals import submit_report

from adify_api import jobs
from adify_api.accounts.models import Account, AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.core import mail

pytestmark = pytest.mark.anyio
NOTIFICATIONS = "/api/v1/notifications"
REPORT_NOTIFICATIONS = f"{NOTIFICATIONS}/reports"


@pytest.fixture
async def accounts(client, sessionmaker):
    reporter = await sign_up(
        client, sessionmaker, "customer", "reporter@example.com", "+380671006001"
    )
    other = await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380671006002")
    moderator_email = "moderator@example.com"
    moderator = await sign_up(client, sessionmaker, "customer", moderator_email, "+380671006003")
    async with sessionmaker() as session:
        await session.execute(
            update(Account)
            .where(Account.email == moderator_email)
            .values(role=AccountRole.MODERATOR)
        )
        await session.commit()
    return reporter, other, moderator


@pytest.fixture
async def report(client, accounts):
    reporter, other, _ = accounts
    profile = (await client.get("/api/v1/accounts/me", headers=other)).json()
    return await submit_report(client, reporter, "account", profile["id"])


@pytest.mark.parametrize(
    ("final_status", "field", "label", "decision"),
    [
        ("resolved", "resolution_details", "Resolution details", "x" * 2000),
        ("dismissed", "reason", "Dismissal reason", "There was no violation."),
    ],
)
async def test_only_the_reporter_receives_both_notifications_on_a_final_decision(
    client, accounts, report, outbox, sessionmaker, final_status, field, label, decision
):
    reporter, other, moderator = accounts
    status_url = f"/api/v1/moderation/reports/{report}/status"
    reporter_email = (await client.get("/api/v1/accounts/me", headers=reporter)).json()["email"]
    outbox.clear()

    body = {"status": final_status, field: decision}
    assert (await client.patch(status_url, headers=moderator, json=body)).status_code == 409
    assert (
        await client.patch(status_url, headers=moderator, json={"status": "in_review"})
    ).status_code == 204
    assert (await client.get(REPORT_NOTIFICATIONS, headers=reporter)).json() == []
    assert outbox == []

    assert (await client.patch(status_url, headers=moderator, json=body)).status_code == 204
    assert (await client.patch(status_url, headers=moderator, json=body)).status_code == 409
    assert (await client.get(REPORT_NOTIFICATIONS)).status_code == 401
    assert (await client.get(REPORT_NOTIFICATIONS, headers=other)).json() == []
    assert (await client.get(NOTIFICATIONS, headers=reporter)).json() == []
    [notice] = (await client.get(REPORT_NOTIFICATIONS, headers=reporter)).json()
    assert notice["report_id"] == report
    assert notice["title"] == f"Your report was {final_status}"
    assert notice["read_at"] is None
    [email] = outbox
    assert email["To"] == reporter_email
    assert email["Subject"] == notice["title"]
    assert notice["message"] in email.get_content()
    assert report in email.get_content()
    assert f"{label}: {decision}" in notice["message"]
    async with sessionmaker() as session:
        entries = list(
            await session.scalars(
                select(AuditEntry)
                .where(
                    AuditEntry.target_id == str(report),
                    AuditEntry.action == "moderation.report_status_changed",
                )
                .order_by(AuditEntry.created_at, AuditEntry.id)
            )
        )
    assert [entry.details for entry in entries] == [
        {"old": "open", "new": "in_review"},
        {"old": "in_review", "new": final_status, field: decision},
    ]
    assert (await client.get(f"{NOTIFICATIONS}/unread-count", headers=reporter)).json() == {
        "count": 1
    }
    path = f"{NOTIFICATIONS}/{report}/read"
    assert (await client.post(path, headers=other)).status_code == 404
    assert (await client.post(path, headers=reporter)).status_code == 204
    assert (await client.post(path, headers=reporter)).status_code == 204
    assert (await client.get(f"{NOTIFICATIONS}/unread-count", headers=reporter)).json() == {
        "count": 0
    }


async def test_smtp_failure_keeps_notification_and_existing_job_can_retry(
    client, accounts, report, outbox, sessionmaker, monkeypatch
):
    reporter, _, moderator = accounts
    outbox.clear()

    def fail(_message):
        raise OSError("SMTP unavailable")

    monkeypatch.setattr(mail, "_send", fail)
    body = {"status": "dismissed", "reason": "There was no violation."}
    missing = await client.patch(
        f"/api/v1/moderation/reports/{uuid.uuid4()}/status", headers=moderator, json=body
    )
    assert missing.status_code == 404
    assert (await client.get(REPORT_NOTIFICATIONS, headers=reporter)).json() == []
    status_url = f"/api/v1/moderation/reports/{report}/status"
    assert (
        await client.patch(status_url, headers=moderator, json={"status": "in_review"})
    ).status_code == 204
    updated = await client.patch(status_url, headers=moderator, json=body)
    assert updated.status_code == 204
    assert len((await client.get(REPORT_NOTIFICATIONS, headers=reporter)).json()) == 1
    assert outbox == []

    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: sessionmaker)
    monkeypatch.setattr(mail, "_send", outbox.append)
    assert (await jobs.run(job="report-notifications")).report_emails_sent == 1
    assert (await jobs.run(job="report-notifications")).report_emails_sent == 0
    assert len(outbox) == 1
