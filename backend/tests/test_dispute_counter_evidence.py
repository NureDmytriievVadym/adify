"""ADY-031: the other participant hears about a dispute and answers it with counter-evidence
within a period of business days; a moderator decides only after it (FR-089, FR-090)."""

from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from test_disputes import WHY, dispute, end_evidence_period
from test_orders import sign_up
from test_payments import FakeMono, error_type
from test_platform_settings import staff
from test_start_work import create_order, get_order, pay

from adify_api.accounts.models import AccountRole
from adify_api.api.v1.file_downloads import SIGNED_DOWNLOAD_TYPE
from adify_api.core import private_files
from adify_api.core.config import get_settings
from adify_api.core.malware import EICAR
from adify_api.orders import disputes
from adify_api.orders.disputes import evidence_deadline
from adify_api.orders.models import OrderEvidence
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

KYIV = ZoneInfo("Europe/Kyiv")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
ANSWER = "The banner went live on the agreed page; the screenshot shows it."


@pytest.fixture(autouse=True)
def no_mono_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mono_token", "")
    monkeypatch.setattr(settings, "api_public_url", "")


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path / "files"))
    return tmp_path / "files"


@pytest.fixture
def mono(app) -> FakeMono:
    fake = FakeMono()
    app.dependency_overrides[get_mono] = lambda: fake
    return fake


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


@pytest.fixture
async def moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990000"
    )


@pytest.fixture
async def started(client, mono, storage, customer, provider) -> str:
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
    return order


@pytest.fixture
async def disputed(client, customer, started) -> str:
    """The customer disputes the order, so the provider is the one who answers."""
    assert (await dispute(client, started, customer)).status_code == 201
    return started


async def answer(client: AsyncClient, order: str, headers, note=ANSWER, files=()):
    return await client.post(
        f"/api/v1/orders/{order}/dispute/counter-evidence",
        data={"note": note} if note is not None else None,
        files=[("files", item) for item in files] or None,
        headers=headers,
    )


async def seen_dispute(client: AsyncClient, order: str, headers) -> dict:
    response = await client.get(f"/api/v1/orders/{order}/dispute", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def notifications(client: AsyncClient, headers, kind: str) -> list[dict]:
    response = await client.get("/api/v1/notifications", headers=headers)
    return [item for item in response.json() if item["kind"] == kind]


async def resolve(client: AsyncClient, order: str, headers):
    return await client.post(
        f"/api/v1/orders/{order}/dispute/resolve",
        json={"outcome": "full_refund", "note": "The banner was never published."},
        headers=headers,
    )


def local(moment: str) -> datetime:
    return datetime.fromisoformat(moment).astimezone(KYIV)


# Acceptance 1: the other participant is notified in the app and by email.


async def test_the_other_participant_is_notified_in_the_app_and_by_email(
    client: AsyncClient, outbox: list[EmailMessage], customer, provider, started
):
    outbox.clear()

    opened = await dispute(client, started, customer)

    assert opened.status_code == 201, opened.text
    due = local(opened.json()["evidence_due_at"])
    deadline = f"{due:%B} {due.day}, {due.year}, {due:%H:%M} Kyiv time"
    [notice] = await notifications(client, provider, "dispute_opened")
    assert notice["title"] == "A dispute was opened on your order"
    assert "Test customer 11 opened a dispute on the order" in notice["body"]
    assert f"by {deadline}" in notice["body"]
    assert notice["link"] == f"/orders/{started}"
    assert notice["email_status"] == "sent"
    [email] = outbox
    assert email["To"] == "provider@example.com"
    assert email["Subject"] == "Adify: A dispute was opened on your order"
    assert deadline in email.get_content()
    assert f"/orders/{started}" in email.get_content()
    # The participant who opened the dispute is not notified about it.
    assert await notifications(client, customer, "dispute_opened") == []


async def test_a_mail_outage_still_opens_the_dispute_and_keeps_the_notice(
    client: AsyncClient, monkeypatch, customer, provider, started
):
    from adify_api.core import mail

    def broken(message: EmailMessage):
        raise OSError("smtp is down")

    monkeypatch.setattr(mail, "_send", broken)

    opened = await dispute(client, started, provider)

    assert opened.status_code == 201, opened.text
    assert (await get_order(client, started, customer))["status"] == "disputed"
    [notice] = await notifications(client, customer, "dispute_opened")
    assert notice["email_status"] == "failed"


# The counter-evidence period: business days on the Kyiv calendar (FR-090).


@pytest.mark.parametrize(
    ("opened", "due"),
    [
        # Thursday: Friday, Monday, Tuesday.
        (datetime(2026, 12, 10, 14, 34, tzinfo=KYIV), datetime(2026, 12, 15, 14, 34, tzinfo=KYIV)),
        # Friday: Monday, Tuesday, Wednesday.
        (datetime(2026, 12, 11, 9, 0, tzinfo=KYIV), datetime(2026, 12, 16, 9, 0, tzinfo=KYIV)),
        # A weekend counts from Monday.
        (datetime(2026, 12, 12, 10, 0, tzinfo=KYIV), datetime(2026, 12, 16, 10, 0, tzinfo=KYIV)),
        (datetime(2026, 12, 13, 23, 30, tzinfo=KYIV), datetime(2026, 12, 16, 23, 30, tzinfo=KYIV)),
        # Late on Friday by UTC is already Saturday in Kyiv.
        (datetime(2026, 12, 11, 22, 30, tzinfo=UTC), datetime(2026, 12, 16, 0, 30, tzinfo=KYIV)),
        # Over the switch to summer time the time of day stays the same in Kyiv.
        (datetime(2027, 3, 26, 12, 0, tzinfo=KYIV), datetime(2027, 3, 31, 12, 0, tzinfo=KYIV)),
    ],
)
def test_the_period_is_three_business_days_in_kyiv(opened: datetime, due: datetime):
    deadline = evidence_deadline(opened, 3)

    assert deadline == due
    assert deadline.tzinfo == UTC


async def test_the_dispute_shows_when_the_period_ends(client: AsyncClient, customer, started):
    opened = (await dispute(client, started, customer)).json()

    created = datetime.fromisoformat(opened["created_at"])
    assert datetime.fromisoformat(opened["evidence_due_at"]) == evidence_deadline(created, 3)
    assert opened["evidence_period_open"] is True
    assert opened["counter_evidence"] == []


async def test_the_period_follows_the_platform_setting(
    client: AsyncClient, sessionmaker, customer, started
):
    admin = await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )
    changed = await client.patch(
        "/api/v1/admin/settings", json={"counter_evidence_business_days": "5"}, headers=admin
    )
    assert changed.status_code == 200, changed.text

    opened = (await dispute(client, started, customer)).json()

    created = datetime.fromisoformat(opened["created_at"])
    assert datetime.fromisoformat(opened["evidence_due_at"]) == evidence_deadline(created, 5)


# Acceptance 2: the other participant uploads counter-evidence.


async def test_the_other_participant_adds_counter_evidence(
    client: AsyncClient, customer, provider, disputed
):
    response = await answer(client, disputed, provider, files=[("live.png", PNG, "image/png")])

    assert response.status_code == 201, response.text
    [item] = response.json()["counter_evidence"]
    assert item["author"]["display_name"] == "Test provider 22"
    assert item["note"] == ANSWER
    [file] = item["files"]
    assert [file["filename"], file["content_type"]] == ["live.png", "image/png"]
    # The participant who opened the dispute sees the answer, and it is order evidence too.
    assert (await seen_dispute(client, disputed, customer))["counter_evidence"] == [item]
    order = await get_order(client, disputed, customer)
    assert item["id"] in [evidence["id"] for evidence in order["evidence"]]
    download = await client.get(file["url"], headers=customer)
    assert [download.status_code, download.content] == [200, PNG]


async def test_counter_evidence_can_be_added_more_than_once(
    client: AsyncClient, provider, disputed
):
    await answer(client, disputed, provider)

    response = await answer(client, disputed, provider, note=None, files=[("a.png", PNG)])

    assert response.status_code == 201, response.text
    notes = [item["note"] for item in response.json()["counter_evidence"]]
    assert notes == [ANSWER, None]


async def test_the_participant_who_opened_the_dispute_does_not_answer_it(
    client: AsyncClient, customer, disputed
):
    response = await answer(client, disputed, customer)

    assert [response.status_code, error_type(response)] == [403, "counter_evidence_not_yours"]


async def test_only_participants_add_counter_evidence(
    client: AsyncClient, sessionmaker, moderator, disputed
):
    outsider = await sign_up(
        client, sessionmaker, "customer", "outsider@example.com", "+380673333333"
    )

    stranger = await answer(client, disputed, outsider)
    staff_member = await answer(client, disputed, moderator)

    assert [stranger.status_code, error_type(stranger)] == [403, "not_order_participant"]
    assert [staff_member.status_code, error_type(staff_member)] == [403, "role_not_allowed"]


@pytest.mark.parametrize(
    ("note", "files", "status", "error"),
    [
        ("  ", (), 422, "evidence_empty"),
        ("x" * 2001, (), 422, "evidence_note_too_long"),
        (None, [("virus.txt", EICAR)], 422, "malware_detected"),
    ],
)
async def test_counter_evidence_is_checked_like_evidence(
    client: AsyncClient, customer, provider, disputed, storage, note, files, status, error
):
    stored = sorted(storage.rglob("*"))

    response = await answer(client, disputed, provider, note=note, files=files)

    assert [response.status_code, error_type(response)] == [status, error]
    assert (await seen_dispute(client, disputed, customer))["counter_evidence"] == []
    assert sorted(storage.rglob("*")) == stored


async def test_counter_evidence_closes_with_the_period(
    client: AsyncClient, sessionmaker, provider, disputed
):
    await end_evidence_period(sessionmaker, disputed)

    response = await answer(client, disputed, provider)

    assert [response.status_code, error_type(response)] == [409, "counter_evidence_closed"]
    assert (await seen_dispute(client, disputed, provider))["evidence_period_open"] is False


async def test_an_undisputed_order_takes_no_counter_evidence(
    client: AsyncClient, provider, started
):
    response = await answer(client, started, provider)

    assert [response.status_code, error_type(response)] == [409, "order_not_disputed"]


# Acceptance 3: a moderator decides only after the period; the deadline is shown.


async def test_a_moderator_cannot_decide_before_the_period_ends(
    client: AsyncClient, sessionmaker, mono, customer, moderator, disputed
):
    due = local((await seen_dispute(client, disputed, customer))["evidence_due_at"])

    early = await resolve(client, disputed, moderator)

    assert [early.status_code, error_type(early)] == [409, "counter_evidence_period_open"]
    assert f"until {due:%B} {due.day}, {due.year}, {due:%H:%M} Kyiv time" in early.text
    assert (await get_order(client, disputed, customer))["status"] == "disputed"
    assert mono.refunds == []

    await end_evidence_period(sessionmaker, disputed)
    decided = await resolve(client, disputed, moderator)

    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "done"


async def test_the_moderator_queue_shows_each_deadline(
    client: AsyncClient, sessionmaker, mono, storage, customer, provider, moderator, disputed
):
    other = await create_order(client, customer, provider)
    await pay(client, mono, customer, other)
    assert (await client.post(f"/api/v1/orders/{other}/start", headers=provider)).is_success
    assert (await dispute(client, other, provider)).status_code == 201
    await answer(client, other, customer)
    await end_evidence_period(sessionmaker, other)

    response = await client.get("/api/v1/moderation/disputes", headers=moderator)

    assert response.status_code == 200, response.text
    queue = response.json()
    # The dispute that can be decided comes first.
    assert [item["order"]["id"] for item in queue] == [other, disputed]
    ready, waiting = queue
    assert [ready["evidence_period_open"], ready["counter_evidence_count"]] == [False, 1]
    assert [waiting["evidence_period_open"], waiting["counter_evidence_count"]] == [True, 0]
    assert waiting["opened_by"]["display_name"] == "Test customer 11"
    assert waiting["order"]["customer"]["display_name"] == "Test customer 11"
    assert waiting["order"]["provider"]["display_name"] == "Test provider 22"
    assert waiting["order"]["price_uah"] == "3000.00"


async def test_a_decided_dispute_leaves_the_queue(
    client: AsyncClient, sessionmaker, mono, moderator, disputed
):
    await end_evidence_period(sessionmaker, disputed)
    assert (await resolve(client, disputed, moderator)).status_code == 200

    response = await client.get("/api/v1/moderation/disputes", headers=moderator)

    assert response.json() == []


async def test_the_moderator_sees_the_whole_case(
    client: AsyncClient, customer, provider, moderator, disputed
):
    await answer(client, disputed, provider, files=[("live.png", PNG)])

    response = await client.get(f"/api/v1/moderation/disputes/{disputed}", headers=moderator)

    assert response.status_code == 200, response.text
    case = response.json()
    assert [case["order"]["id"], case["order"]["status"]] == [disputed, "disputed"]
    assert case["dispute"]["explanation"] == WHY
    assert case["dispute"]["evidence_period_open"] is True
    [answered] = case["dispute"]["counter_evidence"]
    assert answered["note"] == ANSWER
    assert [e["id"] for e in case["evidence"]] == [answered["id"]]
    # Moderators download the files through the dispute view; participants cannot use it.
    [file] = answered["files"]
    assert file["url"].startswith(f"/api/v1/moderation/disputes/{disputed}/evidence/")
    download = await client.get(file["url"], headers=moderator)
    assert [download.status_code, download.content] == [200, PNG]
    refused = await client.get(file["url"], headers=customer)
    assert [refused.status_code, error_type(refused)] == [403, "moderation_required"]


async def test_counter_evidence_files_are_kept_in_private_storage(
    client: AsyncClient, customer, provider, moderator, disputed, monkeypatch
):
    s3 = Mock()
    s3.generate_presigned_url.return_value = "https://s3.example.invalid/signed-evidence"
    monkeypatch.setattr(get_settings(), "r2_bucket", "test-private")
    monkeypatch.setattr(private_files, "_r2", lambda **_kwargs: s3)

    added = await answer(client, disputed, provider, files=[("live.png", PNG)])

    assert added.status_code == 201, added.text
    [file] = added.json()["counter_evidence"][0]["files"]
    key = f"private/{file['id']}"
    assert s3.put_object.call_args.kwargs["Key"] == key
    case = await client.get(f"/api/v1/moderation/disputes/{disputed}", headers=moderator)
    [staff_file] = case.json()["dispute"]["counter_evidence"][0]["files"]
    # Both the moderator and the participants get a signed link, never the stored key.
    for url, headers in ((staff_file["url"], moderator), (file["url"], customer)):
        signed = await client.get(url, headers=headers)
        assert signed.status_code == 200, signed.text
        assert signed.headers["content-type"] == SIGNED_DOWNLOAD_TYPE
        assert signed.json() == {"url": "https://s3.example.invalid/signed-evidence"}
        assert s3.generate_presigned_url.call_args.kwargs["Params"]["Key"] == key


async def test_a_failure_after_the_upload_removes_the_stored_file(
    client: AsyncClient, sessionmaker, provider, disputed, monkeypatch
):
    s3 = Mock()
    monkeypatch.setattr(get_settings(), "r2_bucket", "test-private")
    monkeypatch.setattr(private_files, "_r2", lambda **_kwargs: s3)
    save = disputes.save_evidence_files

    async def save_then_fail(prepared, files, saved):
        await save(prepared, files, saved)
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(disputes, "save_evidence_files", save_then_fail)

    with pytest.raises(RuntimeError, match="database unavailable"):
        await answer(client, disputed, provider, files=[("live.png", PNG)])

    key = s3.put_object.call_args.kwargs["Key"]
    s3.delete_object.assert_called_once_with(Bucket="test-private", Key=key)
    async with sessionmaker() as session:
        assert (await session.scalars(select(OrderEvidence))).all() == []


async def test_moderators_see_only_disputed_orders(
    client: AsyncClient, provider, moderator, started
):
    added = await client.post(
        f"/api/v1/orders/{started}/evidence",
        files=[("files", ("work.png", PNG))],
        headers=provider,
    )
    evidence = added.json()["evidence"][0]
    staff_url = (
        f"/api/v1/moderation/disputes/{started}/evidence/{evidence['id']}"
        f"/files/{evidence['files'][0]['id']}"
    )

    case = await client.get(f"/api/v1/moderation/disputes/{started}", headers=moderator)
    download = await client.get(staff_url, headers=moderator)

    assert [case.status_code, error_type(case)] == [404, "dispute_not_found"]
    assert [download.status_code, error_type(download)] == [404, "dispute_not_found"]


async def test_participants_have_no_moderator_view(client: AsyncClient, customer, disputed):
    queue = await client.get("/api/v1/moderation/disputes", headers=customer)
    case = await client.get(f"/api/v1/moderation/disputes/{disputed}", headers=customer)

    assert [queue.status_code, error_type(queue)] == [403, "moderation_required"]
    assert [case.status_code, error_type(case)] == [403, "moderation_required"]
