
import re
import unicodedata


EXPLICIT_REFUND_PHRASES = frozenset({
    "хочу повернути гроші",
    "хочу повернути кошти",
    "я хочу повернути гроші",
    "я хочу повернути кошти",
    "поверніть мені гроші",
    "поверніть гроші",
    "поверніть кошти",
    "поверніть мені кошти",
    "i want a refund",
    "i would like a refund",
    "please refund my order",
    "please issue a refund",
    "refund my order",
})


EXPLICIT_REFUND_PATTERNS = (
    re.compile(
        r"(?:я )?хочу повернути "
        r"(?:гроші|кошти) "
        r"за замовлення ord-[0-9]{5}"
    ),
    re.compile(
        r"поверніть (?:мені )?"
        r"(?:гроші|кошти) "
        r"за замовлення ord-[0-9]{5}"
    ),
    re.compile(
        r"(?:please )?refund "
        r"(?:my )?order ord-[0-9]{5}"
    ),
)


def normalize_consent_text(text: str) -> str:

    normalized = unicodedata.normalize(
        "NFKC",
        text,
    ).casefold()

    normalized = " ".join(
        normalized.split()
    )

    return normalized.rstrip(".!").strip()


def has_explicit_refund_intent(
    user_input: str,
) -> bool:

    if not isinstance(user_input, str):
        return False

    normalized = normalize_consent_text(
        user_input
    )

    if not normalized:
        return False

    if normalized in EXPLICIT_REFUND_PHRASES:
        return True

    return any(
        pattern.fullmatch(normalized)
        is not None
        for pattern in EXPLICIT_REFUND_PATTERNS
    )
