"""ADY-054: prohibited words and characters in listings and creatives (FR-116, FR-121, FR-122)."""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from test_orders import OFFER, REQUEST, sign_up
from test_platform_settings import staff

from adify_api.accounts.models import AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.categories.presets import PlacementPreset
from adify_api.validation_rules import service
from adify_api.validation_rules.checker import (
    CharacterError,
    ContentRules,
    check_creative,
    creative_text,
    find_prohibited,
    normalize_term,
    parse_character,
)

pytestmark = pytest.mark.anyio

RULES = "/api/v1/admin/validation"
ZWSP = "​"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
async def admin(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


async def prohibit_word(client: AsyncClient, admin, word: str):
    return await client.post(f"{RULES}/words", json={"word": word}, headers=admin)


async def prohibit_character(client: AsyncClient, admin, character: str):
    return await client.post(f"{RULES}/characters", json={"character": character}, headers=admin)


def errors(response) -> list[tuple[list, str]]:
    return [(error["loc"], error["type"]) for error in response.json()["detail"]]


async def actions(sessionmaker) -> list[tuple[str, str, dict]]:
    async with sessionmaker() as session:
        entries = await session.scalars(select(AuditEntry).order_by(AuditEntry.created_at))
        return [(entry.action, entry.target_id, entry.details) for entry in entries]


# Matching rules


def rules(*words: str, characters: str = "") -> ContentRules:
    return ContentRules(tuple(normalize_term(word) for word in words), frozenset(characters))


@pytest.mark.parametrize(
    "text",
    [
        "Casino night",
        "the best CASINO in town",
        "online-casino",
        "#casino",
        "casino_bonus",
        "Ｃａｓｉｎｏ",
        "ca­sino",
        f"ca{ZWSP}sino",
        "Visit our casino.",
    ],
)
def test_a_word_matches_whole_words_in_any_case_and_form(text):
    problem = find_prohibited(text, rules("casino"))

    assert problem is not None
    assert (problem.type, problem.match) == ("prohibited_word", "casino")
    assert problem.msg == "Remove the prohibited word “casino”."


@pytest.mark.parametrize("text", ["casinos", "casino2", "occasional", "cas ino", "a cassino"])
def test_a_word_does_not_match_inside_other_words(text):
    assert find_prohibited(text, rules("casino")) is None


def test_a_phrase_matches_across_spaces_hyphens_and_underscores():
    phrase = rules("Online   Casino")

    assert phrase.words == ("online casino",)
    for text in ("ONLINE casino", "online-casino", "online_\ncasino", "online  -  casino"):
        assert find_prohibited(text, phrase) is not None, text
    assert find_prohibited("online, casino", phrase) is None
    assert find_prohibited("online", phrase) is None
    assert find_prohibited("Best online casino", phrase).msg == (
        "Remove the prohibited phrase “online casino”."
    )


def test_symbols_at_the_edge_of_a_term_need_no_word_boundary():
    adult = rules("18+")

    assert find_prohibited("Only 18+ guests", adult) is not None
    assert find_prohibited("x18+", adult) is None


def test_the_earliest_word_is_reported_and_characters_come_first():
    lists = rules("poker", "casino", characters=ZWSP)

    assert find_prohibited("A casino with poker", lists).match == "casino"
    problem = find_prohibited(f"A casino{ZWSP}", lists)
    assert (problem.type, problem.match) == ("prohibited_character", ZWSP)
    assert problem.msg == "Remove the prohibited character U+200B ZERO WIDTH SPACE."


def test_a_visible_character_is_shown_with_its_code_point():
    problem = find_prohibited("Pay $5", rules(characters="$"))

    assert problem.msg == "Remove the prohibited character “$” (U+0024 DOLLAR SIGN)."


def test_empty_lists_accept_everything():
    assert find_prohibited(f"casino{ZWSP}", ContentRules()) is None


@pytest.mark.parametrize(
    ("entered", "character"),
    [(ZWSP, ZWSP), ("U+200B", ZWSP), ("u+200b", ZWSP), (" U+00AD ", "­"), ("$", "$")],
)
def test_a_character_is_entered_as_itself_or_as_its_code_point(entered, character):
    assert parse_character(entered) == character


@pytest.mark.parametrize(
    ("entered", "kind"),
    [
        ("a", "character_letter_or_digit"),
        ("7", "character_letter_or_digit"),
        ("U+0041", "character_letter_or_digit"),
        (" ", "character_required"),
        ("\n", "character_required"),
        ("ab", "character_invalid"),
        ("200B", "character_invalid"),
        ("U+110000", "character_invalid"),
        ("U+D800", "character_invalid"),
    ],
)
def test_refuses_characters_that_normal_text_needs_or_that_are_not_one(entered, kind):
    with pytest.raises(CharacterError) as raised:
        parse_character(entered)

    assert raised.value.type == kind


def test_reads_the_text_of_text_based_creatives_only():
    assert creative_text("<p>Kasyno ✓</p>".encode()) == "<p>Kasyno ✓</p>"
    assert creative_text(b"\xef\xbb\xbfplain") == "plain"
    assert creative_text("utf-16 text".encode("utf-16")) == "utf-16 text"
    assert creative_text(PNG) is None
    assert creative_text(b"\xff\xfe\x00broken" + b"\xd8") is None
    assert creative_text(b"binary\x00data") is None


def test_a_creative_is_checked_by_file_name_ad_text_and_content():
    lists = rules("casino", characters=ZWSP)

    problems = check_creative(
        lists,
        data=f"Join us{ZWSP} today".encode(),
        filename="casino-banner.txt",
        text="Spin the casino wheel",
    )

    assert [(p.loc, p.type) for p in problems] == [
        (("filename",), "prohibited_word"),
        (("text",), "prohibited_word"),
        (("file",), "prohibited_character"),
    ]
    assert problems[2].msg == "The file contains the prohibited character U+200B ZERO WIDTH SPACE."
    assert check_creative(lists, data=PNG, filename="banner.png") == []


def test_a_preset_checks_the_format_and_size_of_a_creative():
    preset = PlacementPreset(formats=["JPG", "PNG", "GIF"], max_file_size_kb=150)

    assert preset.check_file("image/png", 150 * 1024) == []
    problems = preset.check_file("video/mp4", 150 * 1024 + 1)
    assert [(p.type, p.msg) for p in problems] == [
        ("creative_format_not_allowed", "Upload a JPG, PNG, or GIF file."),
        ("creative_too_large", "The file is larger than 150 KB."),
    ]
    assert PlacementPreset().check_file(None, 10**9) == []


# Managing the lists


async def test_only_administrators_see_or_change_the_lists(client: AsyncClient, customer):
    assert (await client.get(RULES)).status_code == 401
    for response in (
        await client.get(RULES, headers=customer),
        await prohibit_word(client, customer, "casino"),
        await prohibit_character(client, customer, "U+200B"),
        await client.post(f"{RULES}/check", json={"text": "casino"}, headers=customer),
    ):
        assert response.status_code == 403
        assert response.json()["detail"][0]["type"] == "administrator_required"


async def test_the_administrator_adds_and_removes_words(client: AsyncClient, admin, sessionmaker):
    added = await prohibit_word(client, admin, "  Casino ")
    again = await prohibit_word(client, admin, "CASINO")
    await prohibit_word(client, admin, "Online   Poker")
    listed = await client.get(RULES, headers=admin)

    assert added.status_code == 201
    assert added.json()["word"] == "casino"
    assert again.status_code == 409
    assert again.json()["detail"][0] == {
        "loc": ["body", "word"],
        "msg": "“casino” is already prohibited.",
        "type": "prohibited_word_exists",
    }
    assert [item["word"] for item in listed.json()["words"]] == ["casino", "online poker"]

    removed = await client.delete(f"{RULES}/words/{added.json()['id']}", headers=admin)
    missing = await client.delete(f"{RULES}/words/{added.json()['id']}", headers=admin)

    assert removed.status_code == 204
    assert missing.status_code == 404
    assert [item["word"] for item in (await client.get(RULES, headers=admin)).json()["words"]] == [
        "online poker"
    ]
    assert await actions(sessionmaker) == [
        ("prohibited_word.added", "casino", {"old": None, "new": "casino"}),
        ("prohibited_word.added", "online poker", {"old": None, "new": "online poker"}),
        ("prohibited_word.removed", "casino", {"old": "casino", "new": None}),
    ]


@pytest.mark.parametrize(
    ("word", "kind"),
    [
        ("   ", "prohibited_word_empty"),
        ("x" * 61, "prohibited_word_too_long"),
        ("$$$", "prohibited_word_without_letters"),
        ("bad\x07word", "prohibited_word_control_character"),
    ],
)
async def test_refuses_unusable_words(client: AsyncClient, admin, word, kind):
    response = await prohibit_word(client, admin, word)

    assert response.status_code == 422
    assert errors(response) == [(["body", "word"], kind)]


async def test_the_administrator_adds_and_removes_characters(
    client: AsyncClient, admin, sessionmaker
):
    added = await prohibit_character(client, admin, "U+200B")
    pasted = await prohibit_character(client, admin, ZWSP)
    letter = await prohibit_character(client, admin, "a")

    assert added.status_code == 201
    assert {key: added.json()[key] for key in ("character", "code_point", "name", "visible")} == {
        "character": ZWSP,
        "code_point": "U+200B",
        "name": "Zero Width Space",
        "visible": False,
    }
    assert pasted.status_code == 409
    assert pasted.json()["detail"][0]["type"] == "prohibited_character_exists"
    assert letter.status_code == 422
    assert errors(letter) == [(["body", "character"], "character_letter_or_digit")]

    removed = await client.delete(f"{RULES}/characters/{added.json()['id']}", headers=admin)

    assert removed.status_code == 204
    assert (await client.get(RULES, headers=admin)).json()["characters"] == []
    assert await actions(sessionmaker) == [
        (
            "prohibited_character.added",
            "U+200B",
            {"old": None, "new": "U+200B ZERO WIDTH SPACE"},
        ),
        (
            "prohibited_character.removed",
            "U+200B",
            {"old": "U+200B ZERO WIDTH SPACE", "new": None},
        ),
    ]


# Acceptance 4: a listing containing a prohibited word is rejected


async def test_a_listing_with_a_prohibited_word_is_rejected(
    client: AsyncClient, admin, provider, customer
):
    await prohibit_word(client, admin, "casino")

    offer = await client.post(
        "/api/v1/listings/offers",
        json=OFFER
        | {
            "title": "Banner space for a Casino",
            "description": "A display banner placement on an online-casino review site.",
            "specs": [
                {"label": "Dimensions", "value": "728 x 90 px"},
                {"label": "Note", "value": "CASINO"},
            ],
            "audience": {"traits": ["gamers", "casino fans"]},
        },
        headers=provider,
    )
    clean = await client.post("/api/v1/listings/requests", json=REQUEST, headers=customer)

    assert offer.status_code == 422
    assert errors(offer) == [
        (["body", "title"], "prohibited_word"),
        (["body", "description"], "prohibited_word"),
        (["body", "specs", 1, "value"], "prohibited_word"),
        (["body", "audience", "traits", 1], "prohibited_word"),
    ]
    assert offer.json()["detail"][0]["msg"] == "Remove the prohibited word “casino”."
    assert clean.status_code == 201
    mine = await client.get("/api/v1/listings/mine", headers=provider)
    assert mine.json()["total"] == 0


async def test_an_unknown_category_and_a_prohibited_word_are_reported_together(
    client: AsyncClient, admin, provider
):
    await prohibit_word(client, admin, "casino")

    response = await client.post(
        "/api/v1/listings/offers",
        json=OFFER | {"category": "billboards", "title": "Casino billboard"},
        headers=provider,
    )

    assert errors(response) == [
        (["body", "category"], "category_unknown"),
        (["body", "title"], "prohibited_word"),
    ]


async def test_existing_listings_meet_the_lists_when_their_text_is_next_saved(
    client: AsyncClient, admin, provider
):
    listing = (
        await client.post(
            "/api/v1/listings/offers", json=OFFER | {"title": "Casino banners"}, headers=provider
        )
    ).json()
    await prohibit_word(client, admin, "casino")

    still_public = await client.get(f"/api/v1/listings/{listing['id']}")
    price_only = await client.patch(
        f"/api/v1/listings/{listing['id']}", json={"price_uah": "4000"}, headers=provider
    )
    resent_title = await client.patch(
        f"/api/v1/listings/{listing['id']}",
        json={"title": "Casino banners", "price_uah": "4500"},
        headers=provider,
    )
    renamed = await client.patch(
        f"/api/v1/listings/{listing['id']}", json={"title": "Game night banners"}, headers=provider
    )

    assert still_public.status_code == 200
    assert price_only.status_code == 200
    assert resent_title.status_code == 422
    assert errors(resent_title) == [(["body", "title"], "prohibited_word")]
    assert renamed.status_code == 200
    assert renamed.json()["price_uah"] == "4000.00"


# Acceptance 5: a creative with a prohibited character is rejected


async def test_a_creative_with_a_prohibited_character_is_rejected(
    client: AsyncClient, admin, sessionmaker
):
    await prohibit_character(client, admin, "U+200B")
    creative = f"<p>Spring sale{ZWSP}: 20% off</p>".encode()

    checked = await client.post(
        f"{RULES}/check-file", params={"filename": "spring.html"}, content=creative, headers=admin
    )
    async with sessionmaker() as session:
        problems = await service.check_creative_upload(
            session, data=creative, filename="spring.html", text="Spring sale"
        )
        clean = await service.check_creative_upload(session, data=PNG, filename="spring.png")

    assert checked.status_code == 200
    assert checked.json() == {
        "passed": False,
        "problems": [
            {
                "loc": ["file"],
                "type": "prohibited_character",
                "msg": "The file contains the prohibited character U+200B ZERO WIDTH SPACE.",
                "match": ZWSP,
            }
        ],
    }
    assert [(p.loc, p.type) for p in problems] == [(("file",), "prohibited_character")]
    assert clean == []


async def test_a_listing_with_a_prohibited_character_is_rejected(
    client: AsyncClient, admin, provider
):
    await prohibit_character(client, admin, ZWSP)

    response = await client.post(
        "/api/v1/listings/offers",
        json=OFFER | {"description": f"A display banner{ZWSP} on an independent design journal."},
        headers=provider,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == [
        {
            "loc": ["body", "description"],
            "msg": "Remove the prohibited character U+200B ZERO WIDTH SPACE.",
            "type": "prohibited_character",
        }
    ]


async def test_the_administrator_tries_a_sample_text(client: AsyncClient, admin):
    await prohibit_word(client, admin, "casino")

    failed = await client.post(f"{RULES}/check", json={"text": "Big CASINO wins"}, headers=admin)
    passed = await client.post(f"{RULES}/check", json={"text": "Big game wins"}, headers=admin)

    assert failed.json()["passed"] is False
    assert failed.json()["problems"][0]["match"] == "casino"
    assert passed.json() == {"passed": True, "problems": []}
