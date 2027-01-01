"""Exact numbers. Nothing in the library rounds a size, a weight or a cost."""

from decimal import MAX_PREC, Context, Decimal, InvalidOperation
from fractions import Fraction

Number = int | float | str | Decimal

LARGEST_EXPONENT = 100
_EXACT = Context(prec=1000)
assert _EXACT.prec < MAX_PREC


def to_decimal(owner: str, field: str, value: Number) -> Decimal:
    """Return the number as written: 0.1 is one tenth, not its binary value."""
    if isinstance(value, bool) or value is None:
        raise TypeError(f"{owner}: {field} must be a number, got {value!r}")

    try:
        number = value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{owner}: {field} must be a number, got {value!r}") from None

    if not number.is_finite():
        raise ValueError(f"{owner}: {field} must be finite, got {value!r}")

    _, digits, exponent = number.as_tuple()
    assert isinstance(exponent, int)
    if number and max(abs(number.adjusted()), abs(exponent)) > LARGEST_EXPONENT:
        raise ValueError(f"{owner}: {field} is out of range, got {value!r}")

    return number if number else Decimal(0)


def positive(owner: str, field: str, value: Number) -> Decimal:
    number = to_decimal(owner, field, value)
    if number <= 0:
        raise ValueError(f"{owner}: {field} must be greater than 0, got {value!r}")
    return number


def not_negative(owner: str, field: str, value: Number) -> Decimal:
    number = to_decimal(owner, field, value)
    if number < 0:
        raise ValueError(f"{owner}: {field} cannot be negative, got {value!r}")
    return number


def multiply(*numbers: Decimal) -> Decimal:
    """Multiply without the rounding of the current decimal context."""
    product = Decimal(1)
    for number in numbers:
        product = _EXACT.multiply(product, number)
    return product


def add(*numbers: Decimal) -> Decimal:
    """Add without the rounding of the current decimal context."""
    total = Decimal(0)
    for number in numbers:
        total = _EXACT.add(total, number)
    return total


def get_priority_order(priority: int | None) -> tuple[bool, int]:
    """Return a key to sort priorities: the most important first, and None last.

    priority_bounds has this order too.
    """
    return priority is None, priority or 0


def from_fraction(value: Fraction) -> Decimal:
    """Return a fraction that has a finite decimal form, without extra zeros."""
    return _EXACT.divide(Decimal(value.numerator), Decimal(value.denominator))
