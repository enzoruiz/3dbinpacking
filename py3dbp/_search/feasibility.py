"""A complete search: do these boxes fit in one container, without physical rules?

Two boxes in a container are one after the other on some axis, so there are six ways to
place a pair. Once every pair has one, each box can go to its earliest position: right
after the boxes that go before it. The search starts with no pair decided and decides
only the pairs that overlap at the earliest positions. When none does, that is a
packing. When a pair has no way left, there is none.

What is already in the container is one more box, with only one rotation and one
position, so the search never moves it.

It never matters that the positions are whole numbers: the earliest ones are sums of
sides, counted from the wall or from a fixed box, so if there is any packing there is
one with whole positions.
"""

from collections.abc import Iterator, Sequence
from math import prod
from typing import NamedTuple

from .._spaces import Space
from .bounds import LARGEST_SUM, add_up, get_free_volume, get_furthest_end
from .budget import Budget
from .problem import Size

# The lowest corner of a box and its size.
Spot = tuple[int, int, int, int, int, int]

# What is known of a pair: two boxes and the ways that are left, one bit for each.
# Bits 0 and 1 are "the first goes before" and "the second goes before" on the first
# axis, 2 and 3 are the same on the second axis, and 4 and 5 on the third.
Pair = tuple[int, int, int]
ALL_WAYS = 0b111111


class Node(NamedTuple):
    """One point of the search. The lists have a value for each axis and box.

    Box b on axis a is at a * number of boxes + b. The fixed ones are the last boxes.
    """

    turns: list[tuple[Size, ...]]  # the rotations left for each box
    sides: list[int]  # the shortest one of the rotations left
    starts: list[int]  # nothing can start before this
    ends: list[int]  # nothing can end after this
    after: list[tuple[int, ...]]  # what goes after each box
    before: list[tuple[int, ...]]
    pairs: list[Pair]  # the ones not decided yet

    def copy(self) -> "Node":
        turns, sides, starts, ends, after, before, pairs = self
        return Node(
            turns.copy(),
            sides.copy(),
            starts.copy(),
            ends.copy(),
            after.copy(),
            before.copy(),
            pairs.copy(),
        )


def can_pack(
    sizes: Sequence[tuple[Size, ...]], container: Size, budget: Budget
) -> list[Spot] | None:
    """Return where each box goes, or None if it is impossible.

    Each box is given as its possible sizes, one per rotation. Raises BudgetExhausted
    when there is no answer yet.
    """
    return next(find_packings(sizes, container, budget), None)


def find_packings(
    sizes: Sequence[tuple[Size, ...]],
    container: Size,
    budget: Budget,
    fixed: Sequence[Space] = (),
) -> Iterator[list[Spot]]:
    """Yield some packings, and at least one if there is any.

    The fixed regions are already taken, and they do not overlap.
    """
    if not sizes:
        yield []
        return

    # The largest first, and the equal ones together.
    order = sorted(
        range(len(sizes)), key=lambda n: (-prod(sizes[n][0]), sorted(sizes[n]))
    )
    boxes = [tuple(sorted(set(sizes[n]))) for n in order]
    for spots in _Search(boxes, container, budget, fixed).run():
        yield [spot for _, spot in sorted(zip(order, spots, strict=True))]


class _Search:
    def __init__(
        self,
        boxes: list[tuple[Size, ...]],
        container: Size,
        budget: Budget,
        fixed: Sequence[Space],
    ) -> None:
        self.fixed = fixed
        self.movable = len(boxes)
        self.container = container
        self.room: tuple[int, ...] = container  # the part that can be used
        self.budget = budget
        self.volume = sum(prod(box[0]) for box in boxes)
        self.twins = [n > 0 and boxes[n] == boxes[n - 1] for n in range(self.movable)]
        self.is_first_alone = boxes.count(boxes[0]) == 1
        self.boxes = [
            *boxes,
            *(((x2 - x1, y2 - y1, z2 - z1),) for x1, y1, z1, x2, y2, z2 in fixed),
        ]
        self.count = len(self.boxes)

    def run(self) -> Iterator[list[Spot]]:
        # A list instead of recursion, which would be too deep with many boxes.
        root = self._get_root()
        nodes = [root] if root else []
        while nodes:
            node = nodes.pop()
            if not self._tighten(node):
                continue
            # One box after another: a box gets a rotation when the ones before it have
            # their place. This finds out soon that the largest ones do not fit.
            if pair := self._choose_pair(node):
                nodes += reversed(self._try_ways(node, pair))
            elif (box := self._choose_box(node)) is not None:
                nodes += reversed(self._try_turns(node, box))
            else:
                yield self._get_spots(node)

    def _get_root(self) -> Node | None:
        self.budget.spend(self.count + 1)
        count = self.count
        turns = [
            tuple(
                size
                for size in box
                if all(a <= b for a, b in zip(size, self.container, strict=True))
            )
            for box in self.boxes
        ]
        if not all(turns):
            return None

        node = Node(
            turns=turns,
            sides=[
                min(size[axis] for size in box) for axis in range(3) for box in turns
            ],
            starts=[0] * (3 * count),
            ends=[length for length in self.container for _ in turns],
            after=[()] * (3 * count),
            before=[()] * (3 * count),
            pairs=[
                (i, j, ALL_WAYS)
                for j in range(count)
                for i in range(min(j, self.movable))
            ],
        )
        for box, region in enumerate(self.fixed, self.movable):
            for axis in range(3):
                node.starts[axis * count + box] = region[axis]
                node.ends[axis * count + box] = region[axis + 3]
        if not self._shrink(node):
            return None
        self.room = tuple(node.ends[::count])
        for box in range(self.movable):
            if len(node.turns[box]) == 1 and not self._break_symmetry(node, box):
                return None
        return node

    def _shrink(self, node: Node) -> bool:
        """Take out the part of the container that the rotations left cannot use.

        At the earliest positions a box ends at a sum of sides of different boxes,
        counted from the wall or from a fixed one. So over the largest of those that
        fits there are no boxes.
        """
        count = self.count
        turns = node.turns[: self.movable]
        room = []
        for axis, length in enumerate(self.room):
            if length <= LARGEST_SUM:
                sums = add_up(({size[axis] for size in box} for box in turns), length)
                starts = {0, *(region[axis + 3] for region in self.fixed)}
                length = get_furthest_end(sums, starts, length)
                for n in range(axis * count, axis * count + self.movable):
                    if not self._lower_end(node, n, length):
                        return False
            room.append(length)
        width, height, depth = room
        return get_free_volume((width, height, depth), self.fixed) >= self.volume

    # Deciding

    def _choose_pair(self, node: Node) -> Pair | None:
        """Return the pair with the fewest ways among the ones that overlap now.

        Only the boxes with a known rotation count.
        """
        y, z = self.count, 2 * self.count
        starts, sides = node.starts, node.sides
        is_known = [len(turns) == 1 for turns in node.turns]
        best = None
        fewest = 7
        for pair in node.pairs:
            i, j, ways = pair
            number = ways.bit_count()
            if (
                number < fewest
                and is_known[i]
                and is_known[j]
                and starts[i] < starts[j] + sides[j]
                and starts[j] < starts[i] + sides[i]
                and starts[y + i] < starts[y + j] + sides[y + j]
                and starts[y + j] < starts[y + i] + sides[y + i]
                and starts[z + i] < starts[z + j] + sides[z + j]
                and starts[z + j] < starts[z + i] + sides[z + i]
            ):
                best = pair
                fewest = number
        return best

    def _choose_box(self, node: Node) -> int | None:
        for box, turns in enumerate(node.turns):
            if len(turns) > 1:
                return box
        return None

    def _try_turns(self, node: Node, box: int) -> list[Node]:
        nodes = []
        for size in node.turns[box]:
            new = node.copy()
            if (
                self._turn(new, box, (size,))
                and self._break_symmetry(new, box)
                and self._shrink(new)
            ):
                nodes.append(new)
        return nodes

    def _break_symmetry(self, node: Node, box: int) -> bool:
        """Skip packings that are like another one that the search also visits.

        Take any packing. Three changes give another packing, in this order:
        1. If the first box is not equal to any other, mirror the packing on x when
           that box is in the second half of x.
        2. Exchange equal boxes until their rotations are in order and, for the same
           rotation, their x is in order. This never moves a box without equals.
        3. Mirror on y, and then on z, when the first box is in the second half. This
           changes no rotation and no x, so it keeps 1 and 2.
        So it is enough to look for packings where the first box is in the first half,
        and equal boxes are in order. A fixed box has no mirror image, so with any of
        them only 2 is true.
        """
        count = self.count
        (size,) = node.turns[box]

        if box == 0 and not self.fixed:
            for axis in range(0 if self.is_first_alone else 1, 3):
                # start + side / 2 <= length / 2, so end <= (length + side) / 2
                end = (self.room[axis] + size[axis]) // 2
                if not self._lower_end(node, axis * count, end):
                    return False

        # The rotations are chosen from the first box to the last one.
        if box + 1 < self.movable and self.twins[box + 1]:
            later = tuple(turn for turn in node.turns[box + 1] if turn >= size)
            if not later or not self._turn(node, box + 1, later):
                return False

        first = box
        while first and self.twins[first] and node.turns[first - 1] == (size,):
            first -= 1
        if first < box:
            node.pairs[:] = [
                (i, j, ways & ~2) if j == box and i >= first else (i, j, ways)
                for i, j, ways in node.pairs
            ]
        return True

    def _try_ways(self, node: Node, pair: Pair) -> list[Node]:
        nodes = []
        i, j, ways = pair
        node.pairs.remove(pair)
        for way in range(6):
            if ways >> way & 1:
                new = node.copy()
                if self._decide(new, i, j, way):
                    nodes.append(new)
        return nodes

    def _get_spots(self, node: Node) -> list[Spot]:
        y, z = self.count, 2 * self.count
        return [
            (node.starts[n], node.starts[y + n], node.starts[z + n], *turns[0])
            for n, turns in enumerate(node.turns[: self.movable])
        ]

    # What follows from what is decided

    def _tighten(self, node: Node) -> bool:
        """Apply all that is certain. Return False if there is no packing here."""
        count = self.count
        y, z = count, 2 * count
        turns, sides, starts, ends = node.turns, node.sides, node.starts, node.ends

        while True:
            self.budget.spend(count + len(node.pairs))
            for box in range(count):
                if len(turns[box]) > 1 and not self._fit_turns(node, box):
                    return False

            certain = []
            open_pairs = []
            for pair in node.pairs:
                i, j, ways = pair
                # The room that is left when one goes right after the other.
                left = 0
                both = sides[i] + sides[j]
                if ways & 1 and starts[i] + both <= ends[j]:
                    left = 1
                if ways & 2 and starts[j] + both <= ends[i]:
                    left |= 2
                both = sides[y + i] + sides[y + j]
                if ways & 4 and starts[y + i] + both <= ends[y + j]:
                    left |= 4
                if ways & 8 and starts[y + j] + both <= ends[y + i]:
                    left |= 8
                both = sides[z + i] + sides[z + j]
                if ways & 16 and starts[z + i] + both <= ends[z + j]:
                    left |= 16
                if ways & 32 and starts[z + j] + both <= ends[z + i]:
                    left |= 32

                if not left:
                    return False
                if left & (left - 1):
                    open_pairs.append(pair if left == ways else (i, j, left))
                else:
                    certain.append((i, j, left.bit_length() - 1))

            node.pairs[:] = open_pairs
            if not certain:
                return True
            for i, j, way in certain:
                if not self._decide(node, i, j, way):
                    return False

    def _fit_turns(self, node: Node, box: int) -> bool:
        """Leave out the rotations that do not fit between the start and the end."""
        starts, ends, count = node.starts, node.ends, self.count
        y, z = count + box, 2 * count + box
        width = ends[box] - starts[box]
        height = ends[y] - starts[y]
        depth = ends[z] - starts[z]
        turns = node.turns[box]
        left = tuple(
            [t for t in turns if t[0] <= width and t[1] <= height and t[2] <= depth]
        )
        if not left:
            return False
        return len(left) == len(turns) or self._turn(node, box, left)

    def _turn(self, node: Node, box: int, turns: tuple[Size, ...]) -> bool:
        """Leave only some rotations of a box."""
        node.turns[box] = turns
        sides, starts, ends = node.sides, node.starts, node.ends
        for axis in range(3):
            n = axis * self.count + box
            side = min([size[axis] for size in turns])
            if side == sides[n]:
                continue
            sides[n] = side
            start = starts[n]
            end = ends[n]
            if start + side > end:
                return False
            for later in node.after[n]:
                if not self._raise_start(node, later, start + side):
                    return False
            for earlier in node.before[n]:
                if not self._lower_end(node, earlier, end - side):
                    return False
        return True

    def _decide(self, node: Node, i: int, j: int, way: int) -> bool:
        """Put one box of a pair before the other."""
        axis, is_swapped = divmod(way, 2)
        first, second = (j, i) if is_swapped else (i, j)
        first += axis * self.count
        second += axis * self.count
        # If a box had to go after itself, moving the others would never end. That
        # needs the new pair, so it would come back to the first box of it.
        end = node.starts[first] + node.sides[first]
        if not self._raise_start(node, second, end, first):
            return False
        node.after[first] += (second,)
        node.before[second] += (first,)
        return self._lower_end(node, first, node.ends[second] - node.sides[second])

    def _raise_start(self, node: Node, n: int, start: int, origin: int = -1) -> bool:
        """Move a box, and all that goes after it. Return False if one does not fit."""
        sides, starts, ends, after = node.sides, node.starts, node.ends, node.after
        pending = [(n, start)]
        while pending:
            n, start = pending.pop()
            if start > starts[n]:
                end = start + sides[n]
                if end > ends[n] or n == origin:
                    return False
                starts[n] = start
                for later in after[n]:
                    pending.append((later, end))
        return True

    def _lower_end(self, node: Node, n: int, end: int) -> bool:
        """The same in the other direction."""
        sides, starts, ends, before = node.sides, node.starts, node.ends, node.before
        pending = [(n, end)]
        while pending:
            n, end = pending.pop()
            if end < ends[n]:
                start = end - sides[n]
                if start < starts[n]:
                    return False
                ends[n] = end
                for earlier in before[n]:
                    pending.append((earlier, start))
        return True
