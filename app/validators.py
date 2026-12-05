"""Normalisers for values that arrive messy from speech-to-text.

Each function returns the canonical form or raises ValueError with a message short
enough for the voice agent to turn into a natural re-ask ("could you repeat the ZIP?").
"""

import re

# fmt: off
US_STATES = frozenset((
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS "
    "KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC "
    "ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY "
).split())
# fmt: on

_ZIP = re.compile(r"^\d{5}(-\d{4})?$")
_NAME = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' .-]*$")


def normalize_phone(value: str) -> str:
    """'(512) 555-0199', '+1 512 555 0199' -> '5125550199'."""
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError("phone number must have 10 digits")
    if digits[0] in "01":
        raise ValueError("phone number area code cannot start with 0 or 1")
    return digits


def normalize_state(value: str) -> str:
    code = value.strip().upper()
    if code not in US_STATES:
        raise ValueError("state must be a 2-letter US state code")
    return code


def normalize_zip(value: str) -> str:
    z = value.strip().replace(" ", "")
    if len(z) == 9 and z.isdigit():
        z = f"{z[:5]}-{z[5:]}"
    if not _ZIP.match(z):
        raise ValueError("ZIP code must be 5 digits")
    return z


def normalize_name(value: str) -> str:
    name = " ".join(value.split())
    if not name or not _NAME.match(name):
        raise ValueError("name can only contain letters, spaces, hyphens and apostrophes")
    return name
