"""ad categories with placement presets, and prohibited words and characters

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-03 18:00:00.000000

Listing categories were a fixed enum (FR-014). Administrators now manage them (FR-114), so
they move to ``ad_categories`` with the same six slugs, and ``listings.category`` becomes a
foreign key to it. Each category has a placement preset (FR-115) that new listings copy into
``listings.preset``; existing listings get the preset their category starts with. The
prohibited words and characters (FR-121, FR-122) start empty.

Downgrading restores the enum check, so it fails while a listing uses a category that an
administrator added.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# A frozen copy of adify_api.categories.defaults at this revision.
SLUGS = (
    "website-banners",
    "sponsored-articles",
    "social-media-posts",
    "video-integrations",
    "stream-ads",
    "in-app-mobile-ads",
)


def _preset(formats, dimensions=(), max_file_size_kb=None, max_duration_seconds=None) -> dict:
    return {
        "formats": list(formats),
        "dimensions": [{"width": width, "height": height} for width, height in dimensions],
        "max_file_size_kb": max_file_size_kb,
        "max_duration_seconds": max_duration_seconds,
    }


CATEGORIES = (
    (
        "website-banners",
        "Website banners",
        _preset(["JPG", "PNG", "GIF"], [(728, 90), (300, 250), (160, 600), (320, 50)], 150),
    ),
    ("sponsored-articles", "Sponsored articles", _preset(["JPG", "PNG", "PDF", "TXT"], (), 5120)),
    (
        "social-media-posts",
        "Social media posts",
        _preset(["JPG", "PNG", "MP4"], [(1080, 1080), (1080, 1350), (1080, 1920)], 30720, 60),
    ),
    (
        "video-integrations",
        "Video integrations",
        _preset(["MP4"], [(1920, 1080), (1080, 1920)], 51200, 60),
    ),
    ("stream-ads", "Stream ads", _preset(["PNG", "GIF", "MP4"], [(1920, 1080)], 10240, 30)),
    (
        "in-app-mobile-ads",
        "In-app mobile ads",
        _preset(["JPG", "PNG", "GIF"], [(320, 50), (300, 250), (320, 480)], 150),
    ),
)


def upgrade() -> None:
    categories = op.create_table(
        "ad_categories",
        sa.Column("slug", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("preset", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("slug", name=op.f("pk_ad_categories")),
        sa.UniqueConstraint("name", name=op.f("uq_ad_categories_name")),
    )
    op.bulk_insert(
        categories,
        [
            {"slug": slug, "name": name, "active": True, "position": index, "preset": preset}
            for index, (slug, name, preset) in enumerate(CATEGORIES, start=1)
        ],
    )

    op.drop_constraint(op.f("ck_listings_listing_category"), "listings", type_="check")
    op.alter_column(
        "listings",
        "category",
        type_=sa.String(length=40),
        existing_type=sa.String(length=20),
        existing_nullable=False,
    )
    op.create_index(op.f("ix_listings_category"), "listings", ["category"], unique=False)
    op.create_foreign_key(
        op.f("fk_listings_category_ad_categories"),
        "listings",
        "ad_categories",
        ["category"],
        ["slug"],
    )
    op.add_column("listings", sa.Column("preset", sa.JSON(), nullable=True))
    op.execute(
        "UPDATE listings SET preset = ad_categories.preset "
        "FROM ad_categories WHERE listings.category = ad_categories.slug"
    )

    op.create_table(
        "prohibited_words",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("word", sa.String(length=60), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prohibited_words")),
        sa.UniqueConstraint("word", name=op.f("uq_prohibited_words_word")),
    )
    op.create_table(
        "prohibited_characters",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code_point", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prohibited_characters")),
        sa.UniqueConstraint("code_point", name=op.f("uq_prohibited_characters_code_point")),
    )


def downgrade() -> None:
    op.drop_table("prohibited_characters")
    op.drop_table("prohibited_words")
    op.drop_column("listings", "preset")
    op.drop_constraint(op.f("fk_listings_category_ad_categories"), "listings", type_="foreignkey")
    op.drop_index(op.f("ix_listings_category"), table_name="listings")
    op.alter_column(
        "listings",
        "category",
        type_=sa.String(length=20),
        existing_type=sa.String(length=40),
        existing_nullable=False,
    )
    listed = ", ".join(f"'{slug}'" for slug in SLUGS)
    op.create_check_constraint(
        op.f("ck_listings_listing_category"), "listings", f"category IN ({listed})"
    )
    op.drop_table("ad_categories")
