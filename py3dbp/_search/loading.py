"""The state of one container while it is filled."""

from collections.abc import Iterator, Sequence
from fractions import Fraction
from typing import NamedTuple

from .problem import Box, Load, Placed, Problem, Size

# The lowest corner of an empty space, then the opposite one.
Space = tuple[int, int, int, int, int, int]


class Block(NamedTuple):
    """Equal boxes in the same rotation, side by side. The size is of one box."""

    box: int
    x: int
    y: int
    z: int
    width: int
    height: int
    depth: int
    columns: int = 1  # along the width
    layers: int = 1  # along the height
    rows: int = 1  # along the depth

    @property
    def boxes(self) -> int:
        """How many boxes there are in the block."""
        return self.columns * self.layers * self.rows


class Loading:
    """A container with some blocks inside, and all that is left in it.

    The spaces are the largest empty ones, as in py3dbp._spaces: they overlap, and
    together they cover all the empty room. Those with a side shorter than smallest
    are left out. To go back to an earlier state, place its first blocks again in a
    new Loading.
    """

    __slots__ = (
        "_boxes",
        "_physics",
        "_smallest",
        "blocks",
        "container",
        "size",
        "spaces",
        "used_volume",
        "weight_left",
    )

    def __init__(
        self, problem: Problem, container: int, smallest: Size = (1, 1, 1)
    ) -> None:
        kind = problem.containers[container]
        self.container = container
        self.size = kind.size
        self.spaces: list[Space] = [(0, 0, 0, *kind.size)]
        self.used_volume = 0
        self.weight_left = kind.max_weight  # None without a limit
        self.blocks: list[Block] = []
        self._smallest = smallest
        self._physics = _Physics(problem) if problem.has_physics else None
        self._boxes = problem.boxes

    def allows(self, block: Block) -> bool:
        """Tell if the physical rules accept a block, which has to be in a space."""
        return self._physics is None or self._physics.allows(block)

    def find_spots(self, space: Space, block: Block) -> Iterator[tuple[int, int]]:
        """Return other places (x, z) in the space where a box could be allowed.

        They are the corners of the space, and those of the boxes that are right
        under it when a box needs support.
        """
        x1, y1, z1, x2, _, z2 = space
        last_x, last_z = x2 - block.width, z2 - block.depth
        for x in (x1, last_x) if x1 < last_x else (x1,):
            for z in (z1, last_z) if z1 < last_z else (z1,):
                if (x, z) != (block.x, block.z):
                    yield x, z

        if self._physics is not None and y1:
            for a1, c1, a2, c2 in self._physics.find_tops(y1):
                if a1 < x2 and a2 > x1 and c1 < z2 and c2 > z1:
                    for x in (a1, a2 - block.width):
                        for z in (c1, c2 - block.depth):
                            if x1 <= x <= last_x and z1 <= z <= last_z:
                                yield x, z

    def place(self, block: Block) -> None:
        """Add a block that is inside a space and that is allowed there."""
        box, x, y, z, width, height, depth, columns, layers, rows = block
        count = columns * layers * rows
        self.used_volume += count * self._boxes[box].volume
        if self.weight_left is not None:
            self.weight_left -= count * self._boxes[box].weight
        if self._physics is not None:
            self._physics.place(block)
        self.blocks.append(block)
        self.spaces = _cut(
            self.spaces,
            (
                x,
                y,
                z,
                x + columns * width,
                y + layers * height,
                z + rows * depth,
            ),
            self._smallest,
        )

    def to_load(self) -> Load:
        return Load(
            self.container,
            tuple(
                Placed(
                    block.box,
                    block.x + column * block.width,
                    block.y + layer * block.height,
                    block.z + row * block.depth,
                    block.width,
                    block.height,
                    block.depth,
                )
                for block in self.blocks
                for layer in range(block.layers)
                for column in range(block.columns)
                for row in range(block.rows)
            ),
        )


def find_blocks(problem: Problem, load: Load) -> list[Block]:
    """Return blocks with the boxes of a load, in an order in which they can be placed.

    With physics every box is a block, and the lowest ones go first.
    """
    if problem.has_physics:
        return [
            Block(*placed) for placed in sorted(load.placed, key=lambda p: (p.y, p))
        ]

    blocks = [Block(*placed) for placed in load.placed]
    for axis in (3, 1, 2):
        joined: list[Block] = []
        for block in blocks:
            if joined and (both := _join(joined[-1], block, axis)):
                joined[-1] = both
            else:
                joined.append(block)
        blocks = joined
    return blocks


def _join(first: Block, second: Block, axis: int) -> Block | None:
    """Return both blocks as one, if the second continues the first along an axis."""
    if first[0] != second[0] or first[4:7] != second[4:7]:
        return None
    for other in (1, 2, 3):
        if other != axis:
            if first[other] != second[other] or first[other + 6] != second[other + 6]:
                return None
    if first[axis] + first[axis + 6] * first[axis + 3] != second[axis]:
        return None
    counts = list(first[7:])
    counts[axis - 1] += second[axis + 6]
    return Block(*first[:7], *counts)


def _cut(spaces: Sequence[Space], block: Space, smallest: Size) -> list[Space]:
    """Do the same as py3dbp._spaces.cut, about ten times faster.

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


class _Physics:
    """What the rules about support and stacking need to know of the placed boxes."""

    __slots__ = ("_boxes", "_has_limits", "_loads", "_min_support", "_placed", "_under")

    def __init__(self, problem: Problem) -> None:
        self._boxes: tuple[Box, ...] = problem.boxes
        self._min_support = problem.min_support
        self._has_limits = any(box.max_load is not None for box in problem.boxes)
        self._placed: list[tuple[int, int, int, int, int, int, int]] = []
        # For each placed box, the weight that it holds and what it rests on. Nothing
        # goes directly under a placed box, so what it rests on never changes.
        self._loads: list[Fraction] = []
        self._under: list[list[tuple[int, int]]] = []

    def allows(self, block: Block) -> bool:
        number, x, y, z, width, height, depth, *_ = block
        x2, y2, z2 = x + width, y + height, z + depth
        box = self._boxes[number]
        boxes = self._boxes
        contact = 0
        under: list[tuple[int, int]] = []
        for n, (other, a1, b1, c1, a2, b2, c2) in enumerate(self._placed):
            if a1 >= x2 or a2 <= x or c1 >= z2 or c2 <= z:
                continue
            if b2 <= y:
                if not boxes[other].stackable:
                    return False
                if b2 == y:
                    area = (min(a2, x2) - max(a1, x)) * (min(c2, z2) - max(c1, z))
                    contact += area
                    under.append((n, area))
            elif not box.stackable or (self._has_limits and b1 == y2):
                return False

        if y and contact < self._min_support * width * depth:
            return False
        if not self._has_limits or not under or not box.weight:
            return True

        for n, load in self._share(under, box.weight).items():
            limit = boxes[self._placed[n][0]].max_load
            if limit is not None and self._loads[n] + load > limit:
                return False
        return True

    def place(self, block: Block) -> None:
        number, x, y, z, width, height, depth, columns, layers, rows = block
        assert columns == layers == rows == 1
        if self._has_limits:
            under = self._find_under(x, y, z, x + width, z + depth)
            weight = self._boxes[number].weight
            if under and weight:
                for n, load in self._share(under, weight).items():
                    self._loads[n] += load
            self._loads.append(Fraction(0))
            self._under.append(under)
        self._placed.append((number, x, y, z, x + width, y + height, z + depth))

    def find_tops(self, y: int) -> Iterator[tuple[int, int, int, int]]:
        """Return the tops at some height, if boxes need support."""
        if self._min_support:
            for _, a1, _, c1, a2, b2, c2 in self._placed:
                if b2 == y:
                    yield a1, c1, a2, c2

    def _find_under(
        self, x1: int, y: int, z1: int, x2: int, z2: int
    ) -> list[tuple[int, int]]:
        """Return the boxes that touch a base from below, and the area of contact."""
        return [
            (n, (min(a2, x2) - max(a1, x1)) * (min(c2, z2) - max(c1, z1)))
            for n, (_, a1, _, c1, a2, b2, c2) in enumerate(self._placed)
            if b2 == y and a1 < x2 and a2 > x1 and c1 < z2 and c2 > z1
        ]

    def _share(self, under: list[tuple[int, int]], weight: int) -> dict[int, Fraction]:
        """Return the part of a weight that gets to each box, down to the floor."""
        total: dict[int, Fraction] = {}
        waiting = {}
        area = sum(contact for _, contact in under)
        for n, contact in under:
            waiting[n] = Fraction(weight * contact, area)
        while waiting:
            # The highest one: all that it holds has already got to it.
            n = max(waiting, key=lambda n: (self._placed[n][2], n))
            load = total[n] = waiting.pop(n)
            area = sum(contact for _, contact in self._under[n])
            for below, contact in self._under[n]:
                part = load * contact / area
                waiting[below] = waiting.get(below, Fraction(0)) + part
        return total
