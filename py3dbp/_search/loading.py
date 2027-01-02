"""The state of one container while it is filled."""

from collections.abc import Iterator
from copy import copy
from fractions import Fraction
from typing import NamedTuple

from .._spaces import Space, cut, widen
from ..models import Door
from .doors import Doorway, Passage, get_shadow
from .problem import Box, Load, Placed, Problem, Size, accepts, get_distance
from .rules import Stack, is_too_high, make_stack

# The base of a placed box: its lowest corner (x, z), then the opposite one.
Base = tuple[int, int, int, int]
Top = tuple[int, int, int, int, int]  # the number of the placed box, then its base


class Block(NamedTuple):
    """Equal boxes in the same rotation, side by side. The size is of one box.

    The gap is the room between two columns and between two rows.
    """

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
    gap: int = 0

    @property
    def boxes(self) -> int:
        """How many boxes there are in the block."""
        return self.columns * self.layers * self.rows

    @property
    def region(self) -> Space:
        _, x, y, z, width, height, depth, columns, layers, rows, gap = self
        return (
            x,
            y,
            z,
            x + columns * (width + gap) - gap,
            y + layers * height,
            z + rows * (depth + gap) - gap,
        )


class Loading:
    """A container with some blocks inside, and all that is left in it.

    The spaces are the largest empty ones, as in py3dbp._spaces: they overlap, and
    together they cover all the empty room. Those with a side shorter than smallest
    are left out. To go back to an earlier state, place its first blocks again in a
    new Loading.

    With gaps, the places for a box depend on its gap: it has to be farther from the
    others. So there is a list of spaces for each gap, where the gaps are already out.
    The one of the smallest gap is spaces, and the others are only brought up to date
    when they are needed.
    """

    __slots__ = (
        "_boxes",
        "_cuts",
        "_doorway",
        "_gap",
        "_open_blocks",
        "_other_spaces",
        "_passages",
        "_physics",
        "_problem",
        "_refused",
        "_sites",
        "blocks",
        "container",
        "moved",
        "size",
        "smallest",
        "spaces",
        "used_volume",
        "_has_shelf_limits",
        "_levels",
        "_weights_left",
        "weight_left",
    )

    def __init__(
        self,
        problem: Problem,
        container: int,
        smallest: Size = (1, 1, 1),
        physics: "Physics | None" = None,
    ) -> None:
        """physics is what is already known of the empty container, to save time."""
        kind = problem.containers[container]
        self.container = container
        self.size = kind.size
        self._gap = min(kind.spaces, default=0)  # the one of spaces
        self.spaces: list[Space] = list(kind.spaces.get(self._gap, ()))
        # For each other gap, the spaces and how many of the cuts are made in them.
        self._other_spaces: dict[int, tuple[list[Space], int]] = {
            gap: (list(spaces), 0)
            for gap, spaces in kind.spaces.items()
            if gap != self._gap
        }
        # All that has taken room, with the gap that it asks for. None: no gap.
        self._cuts: list[tuple[Space, int | None]] = []
        self.used_volume = 0
        self.weight_left = kind.max_weight  # None without a limit
        self._levels = kind.levels
        self._weights_left = [level.max_weight for level in kind.levels]
        self._has_shelf_limits = any(n is not None for n in self._weights_left)
        self.blocks: list[Block] = []
        self.moved: tuple[Placed, ...] | None = None  # see Load
        self.smallest = smallest
        self._problem = problem
        self._refused: set[int] = set()  # the groups that go apart from what is inside
        self._physics: Physics | None = None
        if problem.has_physics:
            physics = physics or Physics(problem, container)
            self._physics = physics.copy()
        self._boxes = problem.boxes
        self._sites: dict[Space, Site] = {}  # until the next block
        self._passages: dict[Space, Passage] = {}  # the same
        self._doorway: Doorway | None = None
        # The ones with room behind them that is still in the spaces.
        self._open_blocks: list[Block] = []
        if kind.door is not None:
            self._doorway = Doorway(kind.door, [box.stop for box in problem.boxes])

    def copy(self) -> "Loading":
        new = copy(self)
        new.spaces = self.spaces.copy()
        new.blocks = self.blocks.copy()
        new._other_spaces = self._other_spaces.copy()  # its lists never change
        new._cuts = self._cuts.copy()
        new._refused = self._refused.copy()
        new._weights_left = self._weights_left.copy()
        new._sites = {}
        if self._physics is not None:
            new._physics = self._physics.copy()
        if self._doorway is not None:
            new._passages = {}
            new._open_blocks = self._open_blocks.copy()
            new._doorway = self._doorway.copy()
        return new

    @property
    def door(self) -> Door | None:
        return None if self._doorway is None else self._doorway.door

    @property
    def gaps(self) -> int:
        """How many different gaps there are."""
        return 1 + len(self._other_spaces)

    def get_spaces(self, gap: int) -> list[Space]:
        """Return the largest places for a box with a gap."""
        if gap == self._gap:
            return self.spaces
        spaces, done = self._other_spaces[gap]
        if done < len(self._cuts):
            for region, other in self._cuts[done:]:
                distance = get_distance(gap, other)
                spaces = cut(spaces, widen(region, distance), self.smallest)
            self._other_spaces[gap] = spaces, len(self._cuts)
        return spaces

    def _cut(self, region: Space, gap: int | None) -> None:
        """Take out the room of something that asks for a gap."""
        if self._other_spaces:
            self._cuts.append((region, gap))
        if distance := get_distance(self._gap, gap):
            region = widen(region, distance)
        self.spaces = cut(self.spaces, region, self.smallest)

    def get_reach(self, block: Block) -> Space:
        """Return the room that a block takes out of the spaces."""
        distance = get_distance(self._gap, self._boxes[block.box].gap)
        return widen(block.region, distance) if distance else block.region

    def _find_level(self, y: int) -> int:
        n = len(self._levels) - 1
        while self._levels[n].floor > y:
            n -= 1
        return n

    def get_weight_left(self, y: int) -> int | None:
        """Return the weight that can go at a height, or None without a limit."""
        if not self._has_shelf_limits:
            return self.weight_left
        on_shelf = self._weights_left[self._find_level(y)]
        if on_shelf is None or self.weight_left is None:
            return self.weight_left if on_shelf is None else on_shelf
        return min(on_shelf, self.weight_left)

    def accepts(self, number: int) -> bool:
        """Tell if the rules about groups accept a box now."""
        box = self._boxes[number]
        if box.group in self._refused:
            return False
        return accepts(self._problem.containers[self.container], box)

    def allows(self, block: Block) -> bool:
        """Tell if the rules accept a block, which has to be in a space.

        They are the physical rules, and that there is an order to load everything.
        """
        if self._doorway is not None:
            if not self._doorway.look_at(block.region).allows(block.box, block.region):
                return False
        if self._physics is None:
            return True
        x, y, z = block.x, block.y, block.z
        x2, z2 = x + block.width, z + block.depth
        return self._physics.look_at(x, y, z, x2, z2).allows(block)

    def look_at(self, space: Space) -> "Site":
        """Return what the physical rules need to know to place boxes in a space."""
        assert self._physics is not None
        site = self._sites.get(space)
        if site is None:
            x1, y1, z1, x2, _, z2 = space
            site = self._sites[space] = self._physics.look_at(x1, y1, z1, x2, z2)
        return site

    def look_out(self, space: Space) -> Passage | None:
        """Return what is needed to know if blocks in a space can go in and out.

        It is None without a door.
        """
        if self._doorway is None:
            return None
        passage = self._passages.get(space)
        if passage is None:
            passage = self._passages[space] = self._doorway.look_at(space)
        return passage

    def close_behind(self, stop: int) -> int:
        """Take out the room behind the blocks that go out after a stop.

        Nothing of that stop, or of an earlier one, can go there: the way is closed.
        Return how many blocks have closed something.
        """
        closed = [b for b in self._open_blocks if self._boxes[b.box].stop > stop]
        if self._doorway is None or not closed:
            return 0
        self._open_blocks = [
            b for b in self._open_blocks if self._boxes[b.box].stop <= stop
        ]
        for block in closed:
            shadow = get_shadow(self._doorway.door, block.region, self.size)
            self._cut(shadow, None)
        return len(closed)

    def place(self, block: Block) -> None:
        """Add a block that is inside a space and that is allowed there."""
        box, _, y, _, _, _, _, columns, layers, rows, _ = block
        count = columns * layers * rows
        weight = count * self._boxes[box].weight
        self.used_volume += count * self._boxes[box].volume
        if self.weight_left is not None:
            self.weight_left -= weight
        if self._has_shelf_limits:
            level = self._find_level(y)
            on_shelf = self._weights_left[level]
            if on_shelf is not None:
                self._weights_left[level] = on_shelf - weight
        group = self._boxes[box].group
        if group is not None:
            self._refused |= self._problem.rivals[group]
        if self._physics is not None:
            self._physics.place(block)
            self._sites.clear()
        if self._doorway is not None:
            self._doorway.place(box, block.region)
            self._passages.clear()
            self._open_blocks.append(block)
        self.blocks.append(block)
        self._cut(block.region, self._boxes[box].gap)

    def to_load(self) -> Load:
        return Load(
            self.container,
            tuple(
                Placed(
                    block.box,
                    block.x + column * (block.width + block.gap),
                    block.y + layer * block.height,
                    block.z + row * (block.depth + block.gap),
                    block.width,
                    block.height,
                    block.depth,
                )
                for block in self.blocks
                for layer in range(block.layers)
                for column in range(block.columns)
                for row in range(block.rows)
            ),
            self.moved,
        )


def find_blocks(problem: Problem, load: Load) -> list[Block]:
    """Return blocks with the boxes of a load, in an order in which they can be placed.

    With physics every box is a block, and the lowest ones go first.
    """
    if problem.has_physics:
        return [
            Block(*placed) for placed in sorted(load.placed, key=lambda p: (p.y, p))
        ]

    boxes = problem.boxes
    blocks = [Block(*placed, 1, 1, 1, boxes[placed.box].gap) for placed in load.placed]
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
    side = first[axis + 3] + (0 if axis == 2 else first.gap)
    if first[axis] + first[axis + 6] * side != second[axis]:
        return None
    counts = list(first[7:])
    counts[axis - 1] += second[axis + 6]
    return Block(*first[:7], *counts)


class Physics:
    """What the rules about support and stacking need to know of the placed boxes."""

    __slots__ = (
        "boxes",
        "has_limits",
        "has_stack_rules",
        "levels",
        "_most",
        "_placed",
        "_spare",
        "_stacks",
        "_under",
        "support",
    )

    def __init__(self, problem: Problem, container: int) -> None:
        self.boxes: tuple[Box, ...] = problem.all_boxes
        self.levels = problem.containers[container].levels
        support = problem.min_support
        self.support = support.numerator, support.denominator
        self.has_limits = any(box.max_load is not None for box in self.boxes)
        self._placed: list[tuple[int, int, int, int, int, int, int]] = []
        # For each placed box, the weight that it can still hold, and what it rests on.
        # With limits, nothing goes directly under a placed box. So what it rests on
        # never changes.
        self._spare: list[Fraction | None] = []  # None without a limit
        self._under: list[list[tuple[int, int]]] = []
        # No more weight than this can go on each one, for itself and for all that is
        # below: a fraction. It is fast to compare, and it refuses most of the boxes
        # that are too heavy. Less than this can also be too much, if the weight gets to
        # a box in several ways, so the others need the complete sum.
        self._most: list[tuple[int, int] | None] = []
        # If some box says what goes above it, the stack that ends in each placed one.
        self.has_stack_rules = any(box.has_stack_rules for box in self.boxes)
        self._stacks: list[Stack] = []
        for placed in problem.containers[container].fixed:
            self.place(Block(*placed))

    def copy(self) -> "Physics":
        new = copy(self)
        new._placed = self._placed.copy()
        new._spare = self._spare.copy()
        new._under = self._under.copy()  # its lists never change
        new._most = self._most.copy()
        new._stacks = self._stacks.copy()
        return new

    def look_at(self, x1: int, y: int, z1: int, x2: int, z2: int) -> "Site":
        """Look at what is under and above a part of a bin that is empty from y up.

        What is on other shelves does not count.
        """
        floor, ceiling = self._find_level(y)
        tops: list[Top] = []
        fragile: list[Base] = []
        above: list[tuple[int, Base]] = []
        for n, (number, a1, b1, c1, a2, b2, c2) in enumerate(self._placed):
            if a1 >= x2 or a2 <= x1 or c1 >= z2 or c2 <= z1:
                continue
            if ceiling is not None and not floor <= b1 < ceiling:
                continue
            if b2 > y:
                above.append((b1, (a1, c1, a2, c2)))
            elif not self.boxes[number].stackable:
                fragile.append((a1, c1, a2, c2))
            elif b2 == y:
                tops.append((n, a1, c1, a2, c2))

        most_area = sum(
            (min(a2, x2) - max(a1, x1)) * (min(c2, z2) - max(c1, z1))
            for _, a1, c1, a2, c2 in tops
        )
        # A box shares its weight among those under it, so all of them together hold it.
        limits = [self._most[n] for n, *_ in tops] if self.has_limits else []
        most_weight = None
        if limits and None not in limits:
            most_weight = sum(
                (Fraction(*limit) for limit in limits if limit), Fraction(0)
            )
        site = Site(self, y, y == floor, tops, fragile, above, most_area, most_weight)
        if self.has_stack_rules:
            site.lower, site.higher = self._find_stack(x1, y, z1, x2, z2)
        return site

    def _find_level(self, y: int) -> tuple[int, int | None]:
        """Return where the level of a height starts and ends, if there are shelves."""
        if len(self.levels) == 1:
            return 0, None
        floor, ceiling, _ = next(level for level in self.levels if y < level.ceiling)
        return floor, ceiling

    def _find_stack(
        self, x1: int, y: int, z1: int, x2: int, z2: int
    ) -> tuple[list[Top], list[Top]]:
        """Return the boxes under a base and above it that can matter for the order."""
        floor, ceiling = self._find_level(y)
        lower: list[Top] = []
        higher: list[Top] = []
        for n, (number, a1, b1, c1, a2, b2, c2) in enumerate(self._placed):
            if a1 >= x2 or a2 <= x1 or c1 >= z2 or c2 <= z1:
                continue
            if b1 < floor or (ceiling is not None and b1 >= ceiling):
                continue
            box = self.boxes[number]
            if b2 > y:
                higher.append((n, a1, c1, a2, c2))
            elif box.only_on_top is not None or box.name is not None:
                lower.append((n, a1, c1, a2, c2))
        return lower, higher

    def accepts_stack(self, number: int, lower: list[int], higher: list[int]) -> bool:
        """Tell if a new box can go above some placed ones and under others."""
        box = self.boxes[number]
        for n in lower:
            accepted = self.boxes[self._placed[n][0]].only_on_top
            if accepted is not None and box.group not in accepted:
                return False
        if box.only_on_top is not None:
            for n in higher:
                if self.boxes[self._placed[n][0]].group not in box.only_on_top:
                    return False
        if box.name is None:
            return True
        stacks = self._count_stacks(box, lower, higher)
        return not any(is_too_high(stack) for stack in stacks.values())

    def _count_stacks(
        self, box: Box, lower: list[int], higher: list[int]
    ) -> dict[int, Stack]:
        """Return the stacks that a new box changes: its own, and those above it."""

        def is_equal(n: int) -> bool:
            return self.boxes[self._placed[n][0]].name == box.name

        new = len(self._placed)
        stacks = {new: make_stack(box, [self._stacks[n] for n in lower if is_equal(n)])}
        above = {n for n in higher if is_equal(n)}
        if not above:
            return stacks

        # It goes under others: count again those that are above it, from the lowest.
        lowest = min(self._placed[n][2] for n in above)
        others = [
            n for n, p in enumerate(self._placed) if p[2] >= lowest and is_equal(n)
        ]
        for n in sorted(others, key=lambda n: self._placed[n][2]):
            number, x1, y, z1, x2, _, z2 = self._placed[n]
            under = [
                m for m in self._find_stack(x1, y, z1, x2, z2)[0] if is_equal(m[0])
            ]
            if n in above or any(m in stacks for m, *_ in under):
                known = [stacks.get(m, self._stacks[m]) for m, *_ in under]
                if n in above:
                    known.append(stacks[new])
                stacks[n] = make_stack(self.boxes[number], known)
        return stacks

    def can_hold(self, under: list[tuple[int, int]], weight: int) -> bool:
        """Tell if some boxes, and all that is below, can hold more weight."""
        area = sum(contact for _, contact in under)
        for n, contact in under:
            most = self._most[n]
            if most is not None and weight * contact * most[1] > most[0] * area:
                return False
        for n, load in self._share(under, weight).items():
            spare = self._spare[n]
            if spare is not None and load > spare:
                return False
        return True

    def place(self, block: Block) -> None:
        number, x, y, z, width, height, depth, columns, layers, rows, _ = block
        assert columns == layers == rows == 1
        if self.has_limits:
            under = self._find_under(x, y, z, x + width, z + depth)
            weight = self.boxes[number].weight
            changed = set()
            if under and weight:
                for n, load in self._share(under, weight).items():
                    spare = self._spare[n]
                    if spare is not None:
                        self._spare[n] = spare - load
                        changed.add(n)
            self._spare.append(self.boxes[number].max_load)
            self._under.append(under)
            self._update_most(changed)
        if self.has_stack_rules:
            box = self.boxes[number]
            stacks = {}
            if box.name is not None:
                near = self._find_stack(x, y, z, x + width, z + depth)
                lower, higher = ([n for n, *_ in tops] for tops in near)
                stacks = self._count_stacks(box, lower, higher)
            self._stacks.append((0, None))
            for n, stack in stacks.items():
                self._stacks[n] = stack
        self._placed.append((number, x, y, z, x + width, y + height, z + depth))

    def _update_most(self, changed: set[int]) -> None:
        """Find it for the last box, and again for the changed ones and those above."""
        last = len(self._most)
        self._most.append(None)
        for n, under in enumerate(self._under):  # each one after those under it
            if n != last and n not in changed:
                if not any(below in changed for below, _ in under):
                    continue
            most = self._spare[n]
            area = sum(contact for _, contact in under)
            for m, contact in under:
                below = self._most[m]
                if below is not None:
                    limit = Fraction(below[0] * area, below[1] * contact)
                    most = limit if most is None else min(most, limit)
            self._most[n] = None if most is None else most.as_integer_ratio()
            changed.add(n)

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


class Site:
    """What is under and above an empty space, to try many boxes in it."""

    __slots__ = (
        "_above",
        "_fragile",
        "_is_floor",
        "_most_area",
        "_most_weight",
        "_physics",
        "_tops",
        "_y",
        "higher",
        "lower",
    )

    def __init__(
        self,
        physics: Physics,
        y: int,
        is_floor: bool,
        tops: list[Top],
        fragile: list[Base],
        above: list[tuple[int, Base]],
        most_area: int,
        most_weight: Fraction | None,
    ) -> None:
        self._physics = physics
        self._y = y
        self._is_floor = is_floor  # of the container, or a shelf
        self._tops = tops
        self._fragile = fragile  # nothing can be above these
        self._above = above  # where each one starts, and its base
        self._most_area = most_area  # that can support a box
        self._most_weight = most_weight  # that it can hold, None without a limit
        # What can matter when a box says what goes above it.
        self.lower: list[Top] = []
        self.higher: list[Top] = []

    @property
    def neighbours(self) -> int:
        """How many boxes there are to compare with."""
        near = len(self._tops) + len(self._fragile) + len(self._above)
        return near + len(self.lower) + len(self.higher)

    @property
    def can_support(self) -> bool:
        """Tell if there is any place for a box, whatever it is."""
        return self._is_floor or not self._physics.support[0] or self._most_area > 0

    def is_possible(self, block: Block) -> bool:
        """Tell if a box could be allowed somewhere in the space. It is very fast."""
        if not self._is_floor:
            support, unit = self._physics.support
            if self._most_area * unit < support * block.width * block.depth:
                return False
        most = self._most_weight
        # A box that can float is held by nothing, so then its weight says nothing.
        if most is not None and self._physics.support[0]:
            return self._physics.boxes[block.box].weight <= most
        return True

    def allows(self, block: Block) -> bool:
        """Tell if the rules accept a box, which has to be on the floor of the space."""
        number, x, _, z, width, height, depth, *_ = block
        x2, z2 = x + width, z + depth
        physics = self._physics
        box = physics.boxes[number]
        for a1, c1, a2, c2 in self._fragile:
            if a1 < x2 and a2 > x and c1 < z2 and c2 > z:
                return False
        if self._above and (physics.has_limits or not box.stackable):
            top = self._y + height
            for start, (a1, c1, a2, c2) in self._above:
                if a1 < x2 and a2 > x and c1 < z2 and c2 > z:
                    # What is above and has no support would rest on this box.
                    if not box.stackable or start == top:
                        return False
        if self.lower or self.higher:
            lower, higher = (
                [
                    n
                    for n, a1, c1, a2, c2 in tops
                    if a1 < x2 and a2 > x and c1 < z2 and c2 > z
                ]
                for tops in (self.lower, self.higher)
            )
            if not physics.accepts_stack(number, lower, higher):
                return False

        if self._is_floor:
            return True
        contact = 0
        under: list[tuple[int, int]] = []
        for n, a1, c1, a2, c2 in self._tops:
            if a1 < x2 and a2 > x and c1 < z2 and c2 > z:
                area = (min(a2, x2) - max(a1, x)) * (min(c2, z2) - max(c1, z))
                contact += area
                under.append((n, area))
        support, unit = physics.support
        if contact * unit < support * width * depth:
            return False
        if not physics.has_limits or not under or not box.weight:
            return True
        return physics.can_hold(under, box.weight)

    def find_spots(self, space: Space, block: Block) -> Iterator[tuple[int, int]]:
        """Return other places (x, z) in the space where a box could be allowed.

        They are the corners of the space, and those of the boxes that are right
        under it when a box needs support.
        """
        x1, _, z1, x2, _, z2 = space
        last_x, last_z = x2 - block.width, z2 - block.depth
        seen = {(block.x, block.z)}
        for x in (x1, last_x):
            for z in (z1, last_z):
                if (x, z) not in seen:
                    seen.add((x, z))
                    yield x, z

        if self._physics.support[0]:
            for _, a1, c1, a2, c2 in self._tops:
                for x in (a1, a2 - block.width):
                    for z in (c1, c2 - block.depth):
                        if x1 <= x <= last_x and z1 <= z <= last_z:
                            if (x, z) not in seen:
                                seen.add((x, z))
                                yield x, z
