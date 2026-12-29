from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .main import Item


# Only the 15 reliable digits of a float are used, so two sums that should be equal
# can differ in the last ones.
FLOAT_NOISE = Decimal("1e-12")


def boxes_overlap(
    position1: list[Any], size1: list[Any], position2: list[Any], size2: list[Any]
) -> bool:
    # Compares the distance between centers, doubled to avoid dividing. This runs
    # for every pair of items, so it is written out instead of looping over the axes.
    x1, y1, z1 = position1
    x2, y2, z2 = position2
    w1, h1, d1 = size1
    w2, h2, d2 = size2

    return bool(
        abs((x1 + x1 + w1) - (x2 + x2 + w2)) < w1 + w2
        and abs((y1 + y1 + h1) - (y2 + y2 + h2)) < h1 + h2
        and abs((z1 + z1 + d1) - (z2 + z2 + d2)) < d1 + d2
    )


def intersect(item1: "Item", item2: "Item") -> bool:
    return boxes_overlap(
        item1.position, item1.get_dimension(), item2.position, item2.get_dimension()
    )


def get_shared_base(
    position1: list[Any], size1: list[Any], position2: list[Any], size2: list[Any]
) -> Any:
    """Return the area that two boxes share when seen from above."""
    x1, _, z1 = position1
    x2, _, z2 = position2
    w1, _, d1 = size1
    w2, _, d2 = size2
    right, front = min(x1 + w1, x2 + w2), min(z1 + d1, z2 + d2)
    width, depth = right - max(x1, x2), front - max(z1, z2)
    if width <= abs(right) * FLOAT_NOISE or depth <= abs(front) * FLOAT_NOISE:
        return 0

    return width * depth


def is_same_height(height1: Any, height2: Any) -> bool:
    return bool(abs(height1 - height2) <= abs(height2) * FLOAT_NOISE)


def get_limit_number_of_decimals(number_of_decimals: int) -> Decimal:
    return Decimal("1.{}".format("0" * number_of_decimals))


def set_to_decimal(
    value: int | float | str | Decimal, number_of_decimals: int
) -> Decimal:
    exponent = get_limit_number_of_decimals(number_of_decimals)

    return Decimal(value).quantize(exponent)


def to_decimal(value: int | float | str | Decimal) -> Decimal:
    """Convert without the noise of floats (1.1 is really 1.100000000000000088...).

    Only the 15 reliable digits of a float are used.
    """
    if isinstance(value, float):
        value = format(value, ".15g")

    return Decimal(value)


def check_number(
    name: str, field: str, value: int | float | str | Decimal, allow_zero: bool = False
) -> None:
    try:
        number = to_decimal(value)
    except InvalidOperation:
        number = Decimal("NaN")
    except TypeError:
        raise TypeError(
            f"{field} of {name!r} must be a number, got {value!r}"
        ) from None

    if not number.is_finite() or number < 0 or (number == 0 and not allow_zero):
        limit = "0 or more" if allow_zero else "greater than 0"
        raise ValueError(
            f"{field} of {name!r} must be a finite number, {limit}, got {value!r}"
        )


def check_fraction(field: str, value: int | float | str | Decimal) -> Decimal:
    message = f"{field} must be a number from 0 to 1, got {value!r}"
    try:
        number = to_decimal(value)
    except TypeError:
        raise TypeError(message) from None
    except (InvalidOperation, ValueError):
        raise ValueError(message) from None

    if not number.is_finite() or not 0 <= number <= 1:
        raise ValueError(message)

    return number


def round_input(
    value: int | float | str | Decimal, number_of_decimals: int, rounding: str
) -> Decimal:
    """Round a size or weight given by the caller in one direction.

    The noise of a float would round a clean value a whole step, so it goes first.
    """
    return to_decimal(value).quantize(
        get_limit_number_of_decimals(number_of_decimals), rounding=rounding
    )
