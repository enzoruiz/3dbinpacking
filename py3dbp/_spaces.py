"""The largest empty spaces that are left around some boxes.

They overlap: each one is as large as it can be, and together they cover all the empty
room. So a box fits somewhere exactly when it fits inside one of them.
"""

from collections.abc import Iterable

# The lowest corner of an empty space, then the opposite one. In whole numbers.
Space = tuple[int, int, int, int, int, int]


def cut(
    spaces: Iterable[Space], block: Space, smallest: tuple[int, int, int] = (1, 1, 1)
) -> list[Space]:
    """Return the largest empty spaces after a block takes its room.

    Spaces with a side shorter than the smallest one of that axis are left out.

    A piece on one side of the block can only be inside another one of that side, or
    inside a space that ends on that same side. So it is compared with few others.
    """
    x1, y1, z1, x2, y2, z2 = block
    min_x, min_y, min_z = smallest
    kept: list[Space] = []
    # For each side of the block, the spaces that touch it and then the new pieces.
    left: list[Space] = []
    right: list[Space] = []
    below: list[Space] = []
    above: list[Space] = []
    front: list[Space] = []
    back: list[Space] = []
    new_left: list[Space] = []
    new_right: list[Space] = []
    new_below: list[Space] = []
    new_above: list[Space] = []
    new_front: list[Space] = []
    new_back: list[Space] = []

    for space in spaces:
        a1, b1, c1, a2, b2, c2 = space
        if a2 <= x1:
            kept.append(space)
            if a2 == x1:
                left.append(space)
        elif a1 >= x2:
            kept.append(space)
            if a1 == x2:
                right.append(space)
        elif b2 <= y1:
            kept.append(space)
            if b2 == y1:
                below.append(space)
        elif b1 >= y2:
            kept.append(space)
            if b1 == y2:
                above.append(space)
        elif c2 <= z1:
            kept.append(space)
            if c2 == z1:
                front.append(space)
        elif c1 >= z2:
            kept.append(space)
            if c1 == z2:
                back.append(space)
        else:
            if x1 - a1 >= min_x:
                new_left.append((a1, b1, c1, x1, b2, c2))
            if a2 - x2 >= min_x:
                new_right.append((x2, b1, c1, a2, b2, c2))
            if y1 - b1 >= min_y:
                new_below.append((a1, b1, c1, a2, y1, c2))
            if b2 - y2 >= min_y:
                new_above.append((a1, y2, c1, a2, b2, c2))
            if z1 - c1 >= min_z:
                new_front.append((a1, b1, c1, a2, b2, z1))
            if c2 - z2 >= min_z:
                new_back.append((a1, b1, z2, a2, b2, c2))

    for pieces, others in (
        (new_left, left),
        (new_right, right),
        (new_below, below),
        (new_above, above),
        (new_front, front),
        (new_back, back),
    ):
        if len(pieces) == 1 and not others:
            kept += pieces
            continue
        for n, (a1, b1, c1, a2, b2, c2) in enumerate(pieces):
            for d1, e1, f1, d2, e2, f2 in others:
                if (
                    d1 <= a1
                    and e1 <= b1
                    and f1 <= c1
                    and d2 >= a2
                    and e2 >= b2
                    and f2 >= c2
                ):
                    break
            else:
                for m, (d1, e1, f1, d2, e2, f2) in enumerate(pieces):
                    if (
                        d1 <= a1
                        and e1 <= b1
                        and f1 <= c1
                        and d2 >= a2
                        and e2 >= b2
                        and f2 >= c2
                        and m != n
                        and (m < n or pieces[m] != pieces[n])
                    ):
                        break
                else:
                    kept.append(pieces[n])

    return kept


def widen(region: Space, gap: int) -> Space:
    """Return a region with a gap on its four sides. None above or below."""
    x1, y1, z1, x2, y2, z2 = region
    return x1 - gap, y1, z1 - gap, x2 + gap, y2, z2 + gap


def subtract(region: Space, block: Space) -> list[Space]:
    """Return what is left of a region without a block, in parts that do not overlap."""
    parts = []
    low, high = list(region[:3]), list(region[3:])
    for axis in range(3):
        if block[axis] >= high[axis] or block[axis + 3] <= low[axis]:
            return [region]
    for axis in range(3):
        if low[axis] < block[axis]:
            end = [*high[:axis], block[axis], *high[axis + 1 :]]
            parts.append((low[0], low[1], low[2], end[0], end[1], end[2]))
            low[axis] = block[axis]
        if high[axis] > block[axis + 3]:
            start = [*low[:axis], block[axis + 3], *low[axis + 1 :]]
            parts.append((start[0], start[1], start[2], high[0], high[1], high[2]))
            high[axis] = block[axis + 3]
    return parts
