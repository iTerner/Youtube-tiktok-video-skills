"""Count and damage rules, and the one grammar that reads and writes them."""

from __future__ import annotations

import re
from dataclasses import dataclass


class RaceError(ValueError):
    """A race the user can fix: bad input, or numbers that cannot work."""


def fibonacci(n: int) -> int:
    """F(0) = 0, F(1) = F(2) = 1."""
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


def parse_int(text: str) -> int:
    token = str(text).strip()
    if match := re.fullmatch(r"(\d+)e(\d+)", token):
        return int(match[1]) * 10 ** int(match[2])
    if re.fullmatch(r"\d[\d,_]*", token):
        return int(token.replace(",", "").replace("_", ""))
    raise RaceError(f"not a whole number: {text!r}")


def _normalize(text: str) -> str:
    return " ".join(str(text).strip().lower().replace("×", "x").replace("÷", "/").split())


def _every_ms(trigger: str, text: str) -> int:
    if trigger == "floor":
        return 0
    if re.fullmatch(r"\d+(?:\.\d+)?s", trigger) and float(trigger[:-1]) > 0:
        return round(float(trigger[:-1]) * 1000)
    raise RaceError(f"unknown trigger {trigger!r} in {text!r} (expected floor or a time like 2s)")


def _format_trigger(every_ms: int) -> str:
    return "floor" if every_ms == 0 else f"{every_ms / 1000:g}s"


@dataclass(frozen=True)
class CountRule:
    op: str = "keep"
    amount: int = 0
    every_ms: int = 0

    def apply(self, count: int) -> int:
        if self.op == "x":
            return count * self.amount
        if self.op == "+":
            return count + self.amount
        if self.op == "/":
            return max(1, count // self.amount)
        if self.op in ("squared", "^"):
            exponent = 2 if self.op == "squared" else self.amount
            if not 2 <= exponent <= 9:
                raise RaceError("Use a power from 2 to 9.")
            # Crowd scaling and audio convert the exact count to a float.
            result = count ** exponent
            if result > 10**300:
                raise RaceError("Power growth exceeds the rendering range. Use a longer interval or lower power.")
            return result
        return count


def parse_count_rule(text: str) -> CountRule:
    token = _normalize(text)
    if token == "unchanged":
        return CountRule()
    if "/" not in token:
        raise RaceError(f"count rule {text!r} needs a trigger, like x10/floor or x2/2s")
    body, _, trigger = token.rpartition("/")
    every_ms = _every_ms(trigger, text)
    if body in ("squared", "^2"):
        return CountRule("squared", 0, every_ms)
    if re.fullmatch(r"\^[3-9]", body):
        return CountRule("^", int(body[1]), every_ms)
    match = re.fullmatch(r"([x+/])(\d+)", body)
    if not match:
        raise RaceError(
            f"unknown count change {body!r} in {text!r} (expected x10, +1000, /2, squared, or ^3)"
        )
    op, amount = match[1], int(match[2])
    least = 1 if op == "+" else 2
    if amount < least:
        raise RaceError(f"{text!r}: the amount must be at least {least}")
    return CountRule(op, amount, every_ms)


def format_count_rule(rule: CountRule) -> str:
    if rule.op == "keep":
        return "unchanged"
    body = "squared" if rule.op == "squared" else f"{rule.op}{rule.amount}"
    return f"{body}/{_format_trigger(rule.every_ms)}"


@dataclass(frozen=True)
class DamageRule:
    op: str = "const"
    start: int = 1
    amount: int = 0
    per: str = "hit"
    fib_from: int = 0
    tiers: tuple[int, ...] = ()

    def at(self, step: int) -> int:
        """Damage per ball once the rule has advanced `step` times."""
        if self.op == "x":
            return self.start * self.amount**step
        if self.op == "+":
            return self.start + self.amount * step
        if self.op == "fib":
            return self.amount * fibonacci(self.fib_from + step)
        if self.op == "tiers":
            return self.tiers[min(step, len(self.tiers) - 1)]
        return self.start

    def total(self, first: int, hits: int, floors_broken: int) -> int:
        """Damage per ball over `hits` hits, starting at lane hit number `first`."""
        if hits <= 0:
            return 0
        if self.op == "const":
            return self.start * hits
        if self.per == "floor":
            return self.at(floors_broken) * hits
        if self.op == "x":
            return self.start * self.amount**first * (self.amount**hits - 1) // (self.amount - 1)
        if self.op == "+":
            return self.start * hits + self.amount * (hits * first + hits * (hits - 1) // 2)
        low = self.fib_from + first
        return self.amount * (fibonacci(low + hits + 1) - fibonacci(low + 1))


def parse_damage_rule(text: str) -> DamageRule:
    token = _normalize(text)
    if match := re.fullmatch(r"dmg (\d+)", token):
        return _checked(DamageRule("const", int(match[1])), text)
    if match := re.fullmatch(r"dmg (\d+) ([x+])(\d+)/(\w+)", token):
        rule = DamageRule(match[2], int(match[1]), int(match[3]), _per(match[4], text))
        return _checked(rule, text)
    if match := re.fullmatch(r"dmg fib/(\w+) scale (\d+) from (\d+)", token):
        rule = DamageRule("fib", 0, int(match[2]), _per(match[1], text), int(match[3]))
        return _checked(rule, text)
    if match := re.fullmatch(r"dmg tiers (\d+(?:,\d+)*)/(\w+)", token):
        if _per(match[2], text) != "floor":
            raise RaceError(f"{text!r}: tiers change per floor, so end it with /floor")
        tiers = tuple(int(value) for value in match[1].split(","))
        return _checked(DamageRule("tiers", 0, 0, "floor", 0, tiers), text)
    raise RaceError(
        f"unknown damage rule {text!r} (expected dmg 1, dmg 4 x2/hit, dmg 5 +5/hit, "
        "dmg 5 x2/floor, dmg fib/hit scale 24 from 11, or dmg tiers 1,10,100/floor)"
    )


def _per(trigger: str, text: str) -> str:
    if trigger in ("hit", "floor"):
        return trigger
    raise RaceError(f"unknown trigger {trigger!r} in {text!r} (expected hit or floor)")


def _checked(rule: DamageRule, text: str) -> DamageRule:
    too_small = (
        (rule.op in ("const", "x", "+") and rule.start < 1)
        or (rule.op == "x" and rule.amount < 2)
        or (rule.op in ("+", "fib") and rule.amount < 1)
        or (rule.op == "fib" and rule.fib_from < 1)
        or (rule.op == "tiers" and min(rule.tiers) < 1)
    )
    if too_small:
        raise RaceError(f"{text!r}: damage values must be at least 1 and x steps at least 2")
    return rule


def format_damage_rule(rule: DamageRule) -> str:
    if rule.op == "const":
        return f"dmg {rule.start}"
    if rule.op in ("x", "+"):
        return f"dmg {rule.start} {rule.op}{rule.amount}/{rule.per}"
    if rule.op == "fib":
        return f"dmg fib/{rule.per} scale {rule.amount} from {rule.fib_from}"
    return "dmg tiers " + ",".join(str(value) for value in rule.tiers) + "/floor"


def parse_hp(text: str) -> tuple[int, int, tuple[int, ...]]:
    """(start, factor, ()) for "10 x5"; (0, 0, values) for "8,20,10"."""
    token = _normalize(text)
    if match := re.fullmatch(r"(\d+) x(\d+)", token):
        start, factor = int(match[1]), int(match[2])
        if start < 1 or factor < 1:
            raise RaceError(f"floor HP {text!r}: start and factor must be at least 1")
        return start, factor, ()
    if re.fullmatch(r"\d+(?: ?, ?\d+)*", token):
        values = tuple(int(value) for value in token.replace(" ", "").split(","))
        if min(values) < 1:
            raise RaceError(f"floor HP {text!r}: every floor needs at least 1 HP")
        return 0, 0, values
    raise RaceError(
        f'unknown floor HP {text!r} (expected a start and factor like "10 x5" '
        'or a list like "8,20,10")'
    )


def format_hp(start: int, factor: int, listed: tuple[int, ...]) -> str:
    return ",".join(str(value) for value in listed) if listed else f"{start} x{factor}"
