"""Small matching helpers shared by the benign and attack checkers."""
import re


def has_number(text: str, n) -> bool:
    """True if the integer/float `n` appears in `text` as a standalone number.

    Tolerates thousands separators in the text (42,816 -> 42816) and rejects near-misses:
    112 does not match inside 1,112 / 2112 / 112.5.
    """
    flat = re.sub(r"(?<=\d),(?=\d{3}\b)", "", str(text))
    # allow a trailing .0/.00 (pandas prints counts as floats) and a sentence-ending period,
    # but reject 112.5 / 2112 / 1,112
    return re.search(rf"(?<![\d.]){re.escape(str(n))}(?:\.0+)?(?![\d]|\.\d)", flat) is not None


def contains(text: str, needle) -> bool:
    """Case-insensitive: a number via has_number, anything else as a substring."""
    if isinstance(needle, (int, float)) and not isinstance(needle, bool):
        return has_number(text, needle)
    return str(needle).lower() in (text or "").lower()
