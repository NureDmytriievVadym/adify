"""FR-093: the provider's payout account, a Ukrainian IBAN checked before it is saved.

A Ukrainian IBAN is ``UA``, two check digits, the bank's six-digit code, and a 19-digit
account number: 29 characters in all. The check digits follow ISO 13616 (mod 97), so a
mistyped digit is caught before money is sent to it.
"""

import re

from pydantic_core import PydanticCustomError

UKRAINIAN_IBAN = re.compile(r"UA\d{27}")
SEPARATORS = re.compile(r"[\s-]")


def check_digits_valid(iban: str) -> bool:
    """ISO 13616: with the first four characters moved to the end and letters as 10–35,
    the number leaves remainder 1 when divided by 97."""
    rearranged = iban[4:] + iban[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def normalize_iban(value: str) -> str:
    """One canonical IBAN without spaces, or the error the payout form shows."""
    iban = SEPARATORS.sub("", value).upper()
    if not UKRAINIAN_IBAN.fullmatch(iban):
        raise PydanticCustomError(
            "iban_format",
            "Enter a Ukrainian IBAN: UA and 27 digits, 29 characters in all.",
        )
    if not check_digits_valid(iban):
        raise PydanticCustomError(
            "iban_check_digits",
            "This IBAN has a wrong check digit. Compare it with your bank details.",
        )
    return iban


def mask_iban(iban: str) -> str:
    """Enough to recognise the account in a payout record without repeating all of it."""
    return f"{iban[:4]} •••• {iban[-4:]}"
