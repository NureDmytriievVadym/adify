"""FR-113: platform settings an administrator changes without a deployment.

Every setting has a default, an allowed range, and a unit. The database keeps only the values
an administrator saved, and each change is audited with its old and new value (FR-116).

When a change takes effect:

- ``commission_percent`` is copied onto every new order, so an order keeps the commission it
  was created with and a change applies to orders created afterwards.
- The paid-order start timeout applies to every paid order from the next run of the order
  job. It is at most 8 days because Mono cancels an unfinalized hold after 9 (FR-132).
- The attachment limits apply to the next upload.

The unpaid-order timeout and auto-completion (ADY-027), the counter-evidence period
(ADY-031), and the suspension duration (ADY-038) can already be changed; those stories read
them with ``current_settings``.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.audit.models import AuditEntry
from adify_api.platform_settings.models import StoredSetting

SETTING_CHANGED = "platform_setting.changed"
SETTING_TARGET = "platform_setting"


def plain(value: Decimal) -> str:
    """``Decimal("12.50")`` as ``12.5`` and ``Decimal("30")`` as ``30``, never in E notation."""
    return f"{value.normalize():f}"


@dataclass(frozen=True)
class SettingSpec:
    key: str
    group: str
    label: str
    description: str
    unit: str
    default: Decimal
    minimum: Decimal
    maximum: Decimal
    # Whole numbers unless set; the commission takes hundredths of a percent.
    decimal_places: int = 0
    # Why the range ends where it does, when that is not obvious.
    limit_note: str = ""

    @property
    def step(self) -> Decimal:
        return Decimal(1).scaleb(-self.decimal_places)

    def range_message(self) -> str:
        low, high = plain(self.minimum), plain(self.maximum)
        span = f"{low} to {high}%" if self.unit == "%" else f"{low} to {high} {self.unit}"
        return " ".join(filter(None, [f"Use {span}.", self.limit_note]))

    def check(self, value: Decimal) -> tuple[str, str] | None:
        """The error type and message for an unusable value, or ``None``."""
        if not value.is_finite():
            return "setting_not_a_number", "Enter a number."
        if value % self.step != 0:
            if self.decimal_places == 0:
                return "setting_not_whole", "Use a whole number."
            return "setting_precision", f"Use at most {self.decimal_places} decimal places."
        if not self.minimum <= value <= self.maximum:
            return "setting_out_of_range", self.range_message()
        return None

    def typed(self, value: Decimal) -> Decimal | int:
        """The value as the rest of the code uses it: an int, or a Decimal with fixed places."""
        value = min(max(value, self.minimum), self.maximum)
        return value.quantize(self.step) if self.decimal_places else int(value)


SPECS: tuple[SettingSpec, ...] = (
    SettingSpec(
        key="commission_percent",
        group="Payments",
        label="Platform commission",
        description=(
            "Withheld from the provider's payout. An order keeps the commission it was "
            "created with, so a change applies to new orders only."
        ),
        unit="%",
        default=Decimal("10"),
        minimum=Decimal("0"),
        maximum=Decimal("30"),
        decimal_places=2,
    ),
    SettingSpec(
        key="unpaid_order_timeout_days",
        group="Order timeouts",
        label="Unpaid-order timeout",
        description="An order still awaiting payment this many days after it was created is "
        "canceled.",
        unit="days",
        default=Decimal("30"),
        minimum=Decimal("1"),
        maximum=Decimal("90"),
    ),
    SettingSpec(
        key="paid_order_start_timeout_days",
        group="Order timeouts",
        label="Paid-order start timeout",
        description="A paid order the provider has not started within this many days is "
        "canceled and the held funds are released.",
        unit="days",
        default=Decimal("7"),
        minimum=Decimal("1"),
        maximum=Decimal("8"),
        limit_note="Mono cancels an unfinalized hold after 9 days.",
    ),
    SettingSpec(
        key="review_auto_complete_days",
        group="Order timeouts",
        label="Auto-completion",
        description="An order in review this many days without an answer from the customer "
        "is completed. Disputed orders never complete on their own.",
        unit="days",
        default=Decimal("14"),
        minimum=Decimal("1"),
        maximum=Decimal("60"),
    ),
    SettingSpec(
        key="counter_evidence_business_days",
        group="Disputes",
        label="Counter-evidence period",
        description="Business days the other participant has to answer a dispute before a "
        "moderator can decide it.",
        unit="business days",
        default=Decimal("3"),
        minimum=Decimal("1"),
        maximum=Decimal("15"),
    ),
    SettingSpec(
        key="suspension_days",
        group="Moderation",
        label="Suspension duration",
        description="How long a suspended account cannot sign in.",
        unit="days",
        default=Decimal("7"),
        minimum=Decimal("1"),
        maximum=Decimal("365"),
    ),
    SettingSpec(
        key="max_listing_attachments",
        group="Attachments",
        label="Files per listing",
        description="How many files one listing can have.",
        unit="files",
        default=Decimal("5"),
        minimum=Decimal("1"),
        maximum=Decimal("20"),
    ),
    SettingSpec(
        key="max_attachment_size_mb",
        group="Attachments",
        label="File size limit",
        description="The largest file a listing can have.",
        unit="MB",
        default=Decimal("10"),
        minimum=Decimal("1"),
        maximum=Decimal("50"),
    ),
)
SPEC_BY_KEY = {spec.key: spec for spec in SPECS}


@dataclass(frozen=True)
class PlatformSettings:
    """The settings in effect; whole-number settings are ints."""

    commission_percent: Decimal
    unpaid_order_timeout_days: int
    paid_order_start_timeout_days: int
    review_auto_complete_days: int
    counter_evidence_business_days: int
    suspension_days: int
    max_listing_attachments: int
    max_attachment_size_mb: int

    @property
    def max_attachment_bytes(self) -> int:
        return self.max_attachment_size_mb * 1024 * 1024


def _settings(values: dict[str, Decimal]) -> PlatformSettings:
    return PlatformSettings(
        **{spec.key: spec.typed(values.get(spec.key, spec.default)) for spec in SPECS}
    )


DEFAULTS = _settings({})


class SettingsError(Exception):
    """One or more submitted values are unusable; ``errors`` holds (key, type, message)."""

    def __init__(self, errors: list[tuple[str, str, str]]) -> None:
        super().__init__("; ".join(message for _, _, message in errors))
        self.errors = errors


async def stored_settings(session: AsyncSession) -> dict[str, StoredSetting]:
    rows = await session.scalars(select(StoredSetting))
    return {row.key: row for row in rows if row.key in SPEC_BY_KEY}


async def current_settings(session: AsyncSession) -> PlatformSettings:
    """The settings in effect: what administrators saved, and the defaults for the rest.

    A saved value outside a range that has narrowed since is clamped to the range.
    """
    return _settings({key: row.value for key, row in (await stored_settings(session)).items()})


async def update_settings(
    session: AsyncSession, actor: Account, changes: dict[str, Decimal]
) -> list[AuditEntry]:
    """Save the submitted values and audit each one that changed, all or nothing.

    Every value is checked first, so one unusable value saves nothing. A value equal to the
    one in effect is not a change and leaves no audit entry.
    """
    errors = [
        (key, *problem)
        for key, value in changes.items()
        if (problem := SPEC_BY_KEY[key].check(value)) is not None
    ]
    if errors:
        raise SettingsError(errors)

    # Lock the saved rows so two administrators saving at once audit the right old values.
    rows = {
        row.key: row
        for row in await session.scalars(select(StoredSetting).with_for_update())
        if row.key in SPEC_BY_KEY
    }
    in_effect = _settings({key: row.value for key, row in rows.items()})
    now = datetime.now(UTC)
    entries = []
    for key, value in changes.items():
        spec = SPEC_BY_KEY[key]
        old, new = getattr(in_effect, key), spec.typed(value)
        if new == old:
            continue
        if (row := rows.get(key)) is None:
            session.add(StoredSetting(key=key, value=Decimal(new), updated_at=now))
        else:
            row.value = Decimal(new)
            row.updated_at = now
        entries.append(
            audit.record(
                session,
                actor,
                SETTING_CHANGED,
                SETTING_TARGET,
                key,
                {"old": str(old), "new": str(new)},
                at=now,
            )
        )
    await session.commit()
    return entries


async def setting_changes(session: AsyncSession, limit: int = 50) -> list[AuditEntry]:
    """The latest setting changes, newest first."""
    entries = await session.scalars(
        select(AuditEntry)
        .where(AuditEntry.action == SETTING_CHANGED)
        .order_by(AuditEntry.created_at.desc(), AuditEntry.target_id)
        .limit(limit)
    )
    return list(entries)
