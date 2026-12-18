import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

import adify_api.accounts.models  # noqa: F401
import adify_api.audit.models  # noqa: F401
import adify_api.auth.models  # noqa: F401
import adify_api.categories.models  # noqa: F401
import adify_api.chargebacks.models  # noqa: F401
import adify_api.chats.messages  # noqa: F401
import adify_api.chats.models  # noqa: F401
import adify_api.listings.models  # noqa: F401
import adify_api.moderation.audit  # noqa: F401
import adify_api.moderation.models  # noqa: F401
import adify_api.moderation.report_notifications  # noqa: F401
import adify_api.notifications.models  # noqa: F401
import adify_api.orders.dispute_models  # noqa: F401
import adify_api.orders.models  # noqa: F401
import adify_api.orders.publication_models  # noqa: F401
import adify_api.payments.models  # noqa: F401
import adify_api.payouts.models  # noqa: F401
import adify_api.platform_settings.models  # noqa: F401
import adify_api.reviews.models  # noqa: F401
import adify_api.sanctions.models  # noqa: F401
import adify_api.social.models  # noqa: F401
import adify_api.validation_rules.models  # noqa: F401
import adify_api.verification.models  # noqa: F401
import adify_api.websites.models  # noqa: F401
from adify_api.core.config import get_settings
from adify_api.core.db import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(get_settings().database_url)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
