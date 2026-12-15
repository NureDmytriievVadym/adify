"""ADY-052: administrators manage moderator and administrator accounts (FR-109–FR-112)."""

import re
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from adify_api.accounts.models import Account, AccountRole, AccountStatus
from adify_api.audit.models import AuditEntry
from adify_api.staff.schemas import StaffCreate
from adify_api.staff.service import StaffError, bootstrap_administrator

pytestmark = pytest.mark.anyio

STAFF = "/api/v1/admin/staff"
SIGN_IN = "/api/v1/auth/sign-in"
PASSWORD = "secret123"


async def bootstrap(sessionmaker, email="admin@example.com", phone="+380679990001"):
    async with sessionmaker() as session:
        return await bootstrap_administrator(
            session,
            StaffCreate(
                display_name="Adify Administrator",
                email=email,
                phone=phone,
                role="administrator",
                password=PASSWORD,
            ),
        )


async def sign_in(client: AsyncClient, email: str, password: str = PASSWORD):
    return await client.post(SIGN_IN, json={"email": email, "password": password})


async def headers(client: AsyncClient, email: str, password: str = PASSWORD):
    response = await sign_in(client, email, password)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def create(
    client: AsyncClient,
    admin,
    role="moderator",
    email="moderator@example.com",
    phone="+380679990002",
    password=PASSWORD,
):
    return await client.post(
        STAFF,
        headers=admin,
        json={
            "display_name": f"Staff {role}",
            "email": email,
            "phone": phone,
            "role": role,
            "password": password,
        },
    )


def error_type(response) -> str:
    return response.json()["detail"][0]["type"]


@pytest.fixture
async def admin(client, sessionmaker):
    await bootstrap(sessionmaker)
    return await headers(client, "admin@example.com")


@pytest.fixture
async def moderator(client, sessionmaker, admin):
    response = await create(client, admin)
    assert response.status_code == 201
    body = response.json()
    assert "password" not in body and "password_hash" not in body
    assert PASSWORD not in response.text
    return body


async def test_bootstrap_creates_the_first_active_administrator(client, sessionmaker):
    account = await bootstrap(sessionmaker)

    assert account.role == AccountRole.ADMINISTRATOR
    assert account.status == AccountStatus.ACTIVE
    assert account.email_verified and account.phone_verified
    assert account.deactivated_at is None
    # FR-109: the bootstrap itself is audited and the new administrator is the actor.
    async with sessionmaker() as session:
        entry = await session.scalar(
            select(AuditEntry).where(AuditEntry.action == "staff_account.bootstrapped")
        )
    assert entry is not None
    assert entry.target_id == str(account.id)
    assert entry.actor_id == account.id
    assert entry.details["new"]["role"] == "administrator"


async def test_bootstrap_refuses_when_an_administrator_exists(client, sessionmaker):
    await bootstrap(sessionmaker)

    with pytest.raises(StaffError, match="active administrator already exists"):
        await bootstrap(sessionmaker, email="second@example.com", phone="+380679990009")


async def test_public_registration_cannot_create_staff(client):
    for role in ("moderator", "administrator"):
        response = await client.post(
            "/api/v1/accounts",
            json={
                "display_name": "Pretender",
                "email": f"{role}@example.com",
                "phone": "+380671234567",
                "role": role,
                "password": PASSWORD,
            },
        )
        assert response.status_code == 422
        assert response.json()["detail"][0]["type"] == "literal_error"


async def test_administrator_lists_only_staff_accounts(client, sessionmaker, admin):
    await client.post(
        "/api/v1/accounts",
        json={
            "display_name": "Customer",
            "email": "customer@example.com",
            "phone": "+380671234567",
            "role": "customer",
            "password": PASSWORD,
        },
    )
    await create(client, admin)

    response = await client.get(STAFF, headers=admin)

    assert response.status_code == 200
    assert [item["role"] for item in response.json()] == ["administrator", "moderator"]


async def test_created_moderator_signs_in(client, moderator):
    response = await sign_in(client, "moderator@example.com")

    assert response.status_code == 200
    assert response.json()["account"]["role"] == "moderator"


async def test_moderator_and_customer_cannot_manage_staff(client, admin, moderator):
    await client.post(
        "/api/v1/accounts",
        json={
            "display_name": "Customer",
            "email": "customer@example.com",
            "phone": "+380671234567",
            "role": "customer",
            "password": PASSWORD,
        },
    )
    for email in ("moderator@example.com", "customer@example.com"):
        staff_headers = await headers(client, email)
        assert (await client.get(STAFF, headers=staff_headers)).status_code == 403
        assert (await create(client, staff_headers)).status_code == 403
        assert (
            await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=staff_headers)
        ).status_code == 403


async def test_duplicate_email_or_phone_is_refused(client, admin, moderator):
    duplicate_email = await create(
        client, admin, email="moderator@example.com", phone="+380679990003"
    )
    duplicate_phone = await create(client, admin, email="other@example.com", phone="+380679990002")

    assert duplicate_email.status_code == 409
    assert error_type(duplicate_email) in {"email_taken", "phone_taken"}
    assert duplicate_phone.status_code == 409
    assert error_type(duplicate_phone) == "phone_taken"


async def test_deactivation_blocks_sign_in_and_current_session(client, admin, moderator):
    moderator_headers = await headers(client, "moderator@example.com")

    response = await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=admin)

    assert response.status_code == 200
    assert response.json()["status"] == "suspended"
    assert response.json()["deactivated_at"] is not None
    assert (await sign_in(client, "moderator@example.com")).status_code == 403
    assert (await client.get("/api/v1/accounts/me", headers=moderator_headers)).status_code == 403


async def test_reactivation_restores_sign_in(client, admin, moderator):
    await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=admin)

    response = await client.post(f"{STAFF}/{moderator['id']}/reactivate", headers=admin)

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    assert response.json()["deactivated_at"] is None
    assert (await sign_in(client, "moderator@example.com")).status_code == 200


async def test_last_active_administrator_cannot_be_deactivated(client, admin):
    me = (await client.get("/api/v1/accounts/me", headers=admin)).json()
    listed = (await client.get(STAFF, headers=admin)).json()
    assert listed[0]["last_active_administrator"] is True

    response = await client.post(f"{STAFF}/{me['id']}/deactivate", headers=admin)

    assert response.status_code == 409
    assert error_type(response) == "last_active_administrator"


async def test_another_administrator_can_deactivate_the_last_one(client, admin):
    me = (await client.get("/api/v1/accounts/me", headers=admin)).json()
    second = await create(
        client, admin, role="administrator", email="admin2@example.com", phone="+380679990004"
    )
    assert second.status_code == 201
    second_headers = await headers(client, "admin2@example.com")

    response = await client.post(f"{STAFF}/{me['id']}/deactivate", headers=second_headers)

    assert response.status_code == 200
    assert response.json()["status"] == "suspended"
    assert (await client.get("/api/v1/accounts/me", headers=admin)).status_code == 403
    # The remaining administrator is now the protected one.
    listed = {item["id"]: item for item in (await client.get(STAFF, headers=second_headers)).json()}
    assert listed[second.json()["id"]]["last_active_administrator"] is True
    assert listed[me["id"]]["last_active_administrator"] is False


async def test_deactivation_twice_and_reactivation_twice_are_refused(client, admin, moderator):
    assert (
        await client.post(f"{STAFF}/{moderator['id']}/reactivate", headers=admin)
    ).status_code == 409
    await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=admin)
    again = await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=admin)

    assert again.status_code == 409
    assert error_type(again) == "staff_already_deactivated"


async def test_moderation_suspension_is_not_staff_deactivation(
    client, sessionmaker, admin, moderator
):
    async with sessionmaker() as session:
        account = await session.get(Account, uuid.UUID(moderator["id"]))
        account.status = AccountStatus.SUSPENDED
        await session.commit()

    response = await client.post(f"{STAFF}/{moderator['id']}/reactivate", headers=admin)

    assert response.status_code == 409
    assert error_type(response) == "staff_suspended"


async def test_password_reset_link_signs_the_staff_member_in(client, admin, moderator, outbox):
    response = await client.post(f"{STAFF}/{moderator['id']}/password-reset", headers=admin)

    assert response.status_code == 202
    message = outbox[-1]
    assert message["To"] == "moderator@example.com"
    link = re.search(r"http://localhost:5173/reset-password\?token=(\S+)", message.get_content())
    confirmation = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": link.group(1), "password": "fresh456pass"},
    )
    assert confirmation.status_code == 204
    assert (await sign_in(client, "moderator@example.com", "fresh456pass")).status_code == 200


async def test_deactivated_staff_cannot_get_a_reset_link(client, admin, moderator):
    await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=admin)

    response = await client.post(f"{STAFF}/{moderator['id']}/password-reset", headers=admin)

    assert response.status_code == 409
    assert error_type(response) == "staff_not_active"


async def test_staff_history_shows_who_did_what(client, admin, moderator):
    await client.post(f"{STAFF}/{moderator['id']}/deactivate", headers=admin)

    response = await client.get(f"{STAFF}/history", headers=admin)

    assert response.status_code == 200
    actions = [row["action"] for row in response.json()]
    assert actions[:2] == ["staff_account.deactivated", "staff_account.created"]
    assert response.json()[0]["display_name"] == "Staff moderator"
    assert response.json()[0]["changed_by"] == "Adify Administrator"


async def test_validation_uses_the_registration_rules(client, admin):
    bad_phone = await client.post(
        STAFF,
        headers=admin,
        json={
            "display_name": "Staff",
            "email": "staff@example.com",
            "phone": "0671234567",
            "role": "moderator",
            "password": PASSWORD,
        },
    )
    bad_password = await create(
        client, admin, email="staff@example.com", phone="+380679990005", password="short"
    )

    assert bad_phone.status_code == 422
    assert bad_phone.json()["detail"][0]["type"] == "phone_not_ukrainian"
    assert bad_password.status_code == 422
    detail = bad_password.json()["detail"][0]
    assert detail["type"] == "password_policy"
    assert "input" not in detail and "short" not in bad_password.text


async def test_unknown_and_non_staff_ids_are_not_found(client, admin):
    unknown = await client.post(f"{STAFF}/{uuid.uuid4()}/deactivate", headers=admin)
    assert unknown.status_code == 404
    assert error_type(unknown) == "staff_not_found"

    created = await client.post(
        "/api/v1/accounts",
        json={
            "display_name": "Customer",
            "email": "customer@example.com",
            "phone": "+380671234567",
            "role": "customer",
            "password": PASSWORD,
        },
    )
    customer = await client.post(f"{STAFF}/{created.json()['id']}/deactivate", headers=admin)
    assert customer.status_code == 404
    assert error_type(customer) == "staff_not_found"
