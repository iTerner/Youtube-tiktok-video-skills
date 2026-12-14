"""How race numbers read on screen."""

SCI_FROM = 10**15
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def format_count(value: int) -> str:
    if value < SCI_FROM:
        return f"{value:,}"
    exponent = len(str(value)) - 1
    unit = 10 ** (exponent - 1)
    tenths = (value + unit // 2) // unit
    if tenths == 100:
        tenths, exponent = 10, exponent + 1
    return f"{tenths // 10}.{tenths % 10}×10{str(exponent).translate(_SUPERSCRIPT)}"


def format_seconds(ms: int) -> str:
    return f"{ms / 1000:.2f}"
