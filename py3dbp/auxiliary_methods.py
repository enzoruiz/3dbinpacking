from decimal import Decimal
from typing import TYPE_CHECKING

from .constants import Axis

if TYPE_CHECKING:
    from .main import Item


def rect_intersect(item1: "Item", item2: "Item", x: int, y: int) -> bool:
    d1 = item1.get_dimension()
    d2 = item2.get_dimension()

    cx1 = item1.position[x] + d1[x] / 2
    cy1 = item1.position[y] + d1[y] / 2
    cx2 = item2.position[x] + d2[x] / 2
    cy2 = item2.position[y] + d2[y] / 2

    ix = max(cx1, cx2) - min(cx1, cx2)
    iy = max(cy1, cy2) - min(cy1, cy2)

    return bool(ix < (d1[x] + d2[x]) / 2 and iy < (d1[y] + d2[y]) / 2)


def intersect(item1: "Item", item2: "Item") -> bool:
    return (
        rect_intersect(item1, item2, Axis.WIDTH, Axis.HEIGHT)
        and rect_intersect(item1, item2, Axis.HEIGHT, Axis.DEPTH)
        and rect_intersect(item1, item2, Axis.WIDTH, Axis.DEPTH)
    )


def get_limit_number_of_decimals(number_of_decimals: int) -> Decimal:
    return Decimal("1.{}".format("0" * number_of_decimals))


def set_to_decimal(
    value: int | float | str | Decimal, number_of_decimals: int
) -> Decimal:
    exponent = get_limit_number_of_decimals(number_of_decimals)

    return Decimal(value).quantize(exponent)
