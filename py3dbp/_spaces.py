"""The largest empty spaces that are left around some boxes.

They overlap: each one is as large as it can be, and together they cover all the empty
room. So a box fits somewhere exactly when it fits inside one of them.
"""

from collections.abc import Sequence
from typing import Any

# The lowest corner, then the opposite one. Any type of number is valid.
Region = tuple[Any, Any, Any, Any, Any, Any]


def contains(outer: Region, inner: Region) -> bool:
    return bool(
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and outer[2] <= inner[2]
        and outer[3] >= inner[3]
        and outer[4] >= inner[4]
        and outer[5] >= inner[5]
    )


def cut(spaces: Sequence[Region], box: Region, smallest: Any = 0) -> list[Region]:
    """Return the largest empty spaces after a box takes its room.

    Spaces with a side shorter than smallest are left out.
    """
    x1, y1, z1, x2, y2, z2 = box
    kept: list[Region] = []
    pieces: list[Region] = []

    for space in spaces:
        a1, b1, c1, a2, b2, c2 = space
        if x1 >= a2 or x2 <= a1 or y1 >= b2 or y2 <= b1 or z1 >= c2 or z2 <= c1:
            kept.append(space)
            continue
        if x1 > a1 and x1 - a1 >= smallest:
            pieces.append((a1, b1, c1, x1, b2, c2))
        if x2 < a2 and a2 - x2 >= smallest:
            pieces.append((x2, b1, c1, a2, b2, c2))
        if y1 > b1 and y1 - b1 >= smallest:
            pieces.append((a1, b1, c1, a2, y1, c2))
        if y2 < b2 and b2 - y2 >= smallest:
            pieces.append((a1, y2, c1, a2, b2, c2))
        if z1 > c1 and z1 - c1 >= smallest:
            pieces.append((a1, b1, c1, a2, b2, z1))
        if z2 < c2 and c2 - z2 >= smallest:
            pieces.append((a1, b1, z2, a2, b2, c2))

    # A kept space is never inside a new piece: it was not inside the space it is from.
    largest: list[Region] = []
    for piece in sorted(set(pieces), key=_get_size, reverse=True):
        if not any(contains(space, piece) for space in kept):
            if not any(contains(space, piece) for space in largest):
                largest.append(piece)

    return kept + largest


def _get_size(region: Region) -> Any:
    x1, y1, z1, x2, y2, z2 = region
    return (x2 - x1) * (y2 - y1) * (z2 - z1), region
