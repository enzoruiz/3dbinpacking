"""Fast search: good plans, without a proof.

A container is filled in one of two ways. Space first takes an empty space and looks
for the block of equal boxes that suits it best (Parreno and others, "A maximal-space
algorithm for the container loading problem", 2008). Box first takes a box and looks
for the best space for it. A rule says which way to use and how to compare. Then
improve() takes a part of the plan out and fills it again, many times.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from itertools import chain
from math import inf
from operator import itemgetter
from random import Random
from typing import Any

from .._spaces import Space
from ..models import Door
from .balance import choose_out
from .budget import Budget, BudgetExhausted
from .loading import Block, Loading, Physics, find_blocks
from .problem import Box, Load, Plan, Problem, Size, holds


class Order(Enum):
    """Which empty space goes first: the axes to compare, from the first one."""

    LOW_DEEP = (1, 2, 0)
    LOW_WIDE = (1, 0, 2)
    WIDE = (0, 1, 2)
    DEEP = (2, 1, 0)
    CORNER = ()  # the nearest to a corner of the floor, whichever it is
    DOOR = "door"  # the farthest from the door, and then the lowest


class Fit(Enum):
    """What makes one block better than another in the same space."""

    ROOM = "room"  # the most volume, counting the room beside it that can be used
    GAPS = "gaps"  # the smallest gaps


class First(Enum):
    """Which boxes go first when each box looks for its space."""

    VOLUME = "volume"
    LONGEST_SIDE = "longest side"
    BASE = "base"
    WEIGHT = "weight"
    BOTTOM = "bottom"  # what accepts more above it than what accepts it


@dataclass(frozen=True, slots=True)
class Rule:
    """One way to build a plan.

    When boxes go first, Fit.ROOM takes the first space in the order, Order.CORNER is
    the same as Order.LOW_DEEP, and axes and skipped are not used.
    """

    order: Order = Order.CORNER
    fit: Fit = Fit.ROOM
    axes: tuple[int, int, int] = (0, 2, 1)  # how a block grows if boxes are few
    first: First | None = None  # None: space first
    by_cost: bool = True  # prefer containers with more volume for their cost
    noise: int = 0  # how much the volumes are changed at random, up to SCALE
    skipped: float = 0  # how often a block is not even considered
    by_stop: bool = False  # the boxes of the last stop first, then the one before
    by_priority: bool = False  # what matters most first, before groups and stops
    # With by_priority: 0 places one priority after another. With more, the items that
    # have a place are chosen first, up to this % of the room, and then placed as if
    # they were all equal. Then the rest.
    share: int = 0


# BOTTOM only says something when a box has only_on_top.
FIRSTS = tuple(first for first in First if first is not First.BOTTOM)

ORDERS = tuple(order for order in Order if order is not Order.DOOR)

# What it costs to look if a placed block closes the way of a new one, or the opposite.
# The unit is what it costs to look at one place.
WAY_COST = 0.15

SCALE = 1024  # whole numbers instead of fractions of one: they never overflow

# The first ones are also used with a door: see get_rules().
RULES = (
    Rule(),
    Rule(first=First.VOLUME, order=Order.LOW_DEEP, fit=Fit.GAPS),
    Rule(axes=(2, 1, 0), by_cost=False),
    Rule(first=First.WEIGHT, order=Order.LOW_DEEP),
    Rule(Order.LOW_DEEP),
    Rule(Order.DEEP, axes=(1, 0, 2), by_cost=False),
    Rule(first=First.VOLUME, order=Order.LOW_DEEP),
    Rule(Order.LOW_WIDE, axes=(2, 1, 0)),
    Rule(first=First.BASE, order=Order.LOW_DEEP, fit=Fit.GAPS, by_cost=False),
    Rule(Order.WIDE, axes=(2, 1, 0)),
    Rule(fit=Fit.GAPS),
    Rule(Order.LOW_DEEP, axes=(2, 1, 0), by_cost=False),
    Rule(Order.DEEP),
    Rule(axes=(1, 0, 2)),
    Rule(first=First.LONGEST_SIDE, order=Order.LOW_DEEP, fit=Fit.GAPS),
)

# With a door. See get_rules() for when they go first.
DOOR_RULES = (
    Rule(Order.DOOR, by_stop=True),
    Rule(first=First.VOLUME, order=Order.DOOR, fit=Fit.GAPS, by_stop=True),
    Rule(first=First.VOLUME, order=Order.DOOR, by_stop=True),
    Rule(Order.DOOR, fit=Fit.GAPS, by_stop=True),
    Rule(Order.DOOR, axes=(1, 0, 2), by_cost=False, by_stop=True),
    Rule(first=First.BASE, order=Order.DOOR, fit=Fit.GAPS, by_stop=True),
    Rule(first=First.WEIGHT, order=Order.DOOR, by_stop=True),
)

# Only if a box has only_on_top: the others can place on the floor what has to go up.
BOTTOM_RULE = Rule(first=First.BOTTOM, order=Order.LOW_DEEP)


def build_plans(problem: Problem, budget: Budget) -> Plan:
    """Return the best plan of a fixed list of rules.

    The first rule always finishes. The others stop when there is no budget left.
    """
    if not problem.boxes:
        return ()

    count = [box.count for box in problem.boxes]
    available = [container.count for container in problem.containers]
    best: Plan = ()
    best_score = problem.score(best)

    unlimited = Budget(inf)
    builders = [Builder(problem, unlimited, Random(0))]
    if (wide := _widen_gaps(problem)) is not None:
        builders.append(Builder(wide, budget, Random(0)))
    try:
        for rule in get_rules(problem):
            for builder in builders:
                loadings = builder.build(
                    count[:], rule, available, problem.max_containers
                )
                plan = tuple(loading.to_load() for loading in loadings)
                score = problem.score(plan)
                if score < best_score:
                    best, best_score = plan, score
                if builder.budget is unlimited:
                    builder.budget = budget
                    budget.spend(builder.spent)
    except BudgetExhausted:
        pass

    return best


def _widen_gaps(problem: Problem) -> Problem | None:
    """Return the problem where all the boxes have the largest gap that they can.

    A plan for it is also right with the real gaps. It is for the boxes that go under
    another one with a larger gap: in the corner, they would not hold all of it. So it
    is None when nothing has to be held, or when the gaps are all equal.
    """
    gaps = sorted({box.gap for box in problem.boxes}, reverse=True)
    if len(gaps) < 2 or not problem.min_support:
        return None

    def widen(box: Box) -> Box:
        for gap in gaps:
            wide = replace(box, gap=gap)
            if any(holds(container, wide) for container in problem.containers):
                return wide
        return box

    return replace(problem, boxes=tuple(map(widen, problem.boxes)))


# The shares to choose from. With stops, one priority after another is a bad order: what
# goes out later would find its place closed.
SHARES = (0, 95, 85)
SHARES_WITH_STOPS = (95, 85, 70)


def get_rules(problem: Problem) -> tuple[Rule, ...]:
    """Return the rules to try, the best ones first."""
    rules = _get_plain_rules(problem)
    if not problem.has_priorities:
        return rules
    # When everything fits, it is better to forget the priorities.
    shares = SHARES_WITH_STOPS if problem.has_stops else SHARES
    return tuple(
        new
        for n, rule in enumerate(rules)
        for new in (
            replace(rule, by_priority=True, share=shares[n % len(shares)]),
            rule,
        )
    )


def _get_plain_rules(problem: Problem) -> tuple[Rule, ...]:
    rules = _get_rules_by_door(problem)
    if _has_only_on_top(problem):
        return (rules[0], BOTTOM_RULE, *rules[1:])
    return rules


def _has_only_on_top(problem: Problem) -> bool:
    return any(box.only_on_top is not None for box in problem.boxes)


def _get_rules_by_door(problem: Problem) -> tuple[Rule, ...]:
    if not problem.has_doors:
        return RULES
    if problem.has_stops:  # the others leave few places for the first stops
        return DOOR_RULES + RULES[:3]
    return RULES[:2] + DOOR_RULES + RULES[2:]


def improve(
    problem: Problem,
    plan: Plan,
    budget: Budget,
    rng: Random,
    target: tuple[int, int] | None = None,
) -> Plan:
    """Take a part of the plan out and fill it again, until the budget ends.

    It also ends when the unplaced worth and the cost are as good as the target. It
    never returns a worse plan.
    """
    score = problem.score(plan)
    if not problem.boxes or (target is not None and score[:2] <= target):
        return plan

    search = _Improvement(problem, budget, rng)
    try:
        search.start(plan)
        while target is None or search.best_rank[:2] > target:
            search.step()
    except BudgetExhausted:
        pass

    better = tuple(loading.to_load() for loading in search.best)
    return better if better and problem.score(better) < score else plan


# A block of one box: the most that it can be worth, the box, its size, its value.
_Option = tuple[int, int, int, int, int, int]


def _get_axes(order: Order, door: Door | None) -> tuple[int, int, int]:
    """Return the axes to compare in a container with that door."""
    if order is Order.DOOR:
        return (0, 1, 2) if door in (Door.LEFT, Door.RIGHT) else (2, 1, 0)
    first, second, third = order.value or Order.LOW_DEEP.value
    return first, second, third


def _get_corner(space: Space, door: Door | None) -> tuple[int, int, int]:
    """Return the corner of a space where a box goes, to compare the spaces.

    With the door at x = 0, the boxes begin from the other side.
    """
    x1, y1, z1, x2, _, _ = space
    return -x2 if door is Door.LEFT else x1, y1, z1


class _Reach(dict[int, int]):
    """For each gap, the longest row of boxes that fits in it, along one axis."""

    LONGEST = 1 << 14  # in longer containers it only looks at the shortest side

    def __init__(self, rows: Iterable[tuple[tuple[int, ...], int]], side: int) -> None:
        super().__init__()
        rows = list(rows)
        self._shortest = min((sides[0] for sides, _ in rows), default=side + 1)
        self._sums = 0  # bit n is 1 if some boxes in a row are n long
        if side > self.LONGEST:
            return

        mask = (1 << (side + 1)) - 1
        sums = 1
        for sides, count in rows:
            for _ in range(min(count, side // sides[0])):
                longer = sums
                for length in sides:
                    longer |= sums << length
                longer &= mask
                if longer == sums:
                    break
                sums = longer
        self._sums = sums

    def __missing__(self, gap: int) -> int:
        if gap < self._shortest:
            longest = 0
        elif self._sums:
            longest = (self._sums & ((2 << gap) - 1)).bit_length() - 1
        else:
            longest = gap
        self[gap] = longest
        return longest


class _Distances(dict[Space, tuple[int | Space, ...]]):
    """How far each space is from the nearest corner of the floor."""

    def __init__(self, size: Size) -> None:
        super().__init__()
        self._size = size

    def __missing__(self, space: Space) -> tuple[int | Space, ...]:
        x1, y1, z1, x2, _, z2 = space
        width, _, depth = self._size
        near = sorted((y1, min(x1, width - x2), min(z1, depth - z2)))
        distance = self[space] = (*near, space)
        return distance


def _is_changed(space: Space, block: Space, has_physics: bool) -> bool:
    """Tell if a new block takes room from a space or can hold what goes in it."""
    x1, y1, z1, x2, y2, z2 = space
    a1, b1, c1, a2, b2, c2 = block
    if a1 >= x2 or a2 <= x1 or c1 >= z2 or c2 <= z1 or b1 >= y2:
        return False
    return y1 < b2 or (has_physics and y1 == b2)


class Builder:
    """Fills containers with the boxes that are left, following a rule.

    What is left is a list with how many boxes there are of each kind.
    """

    def __init__(self, problem: Problem, budget: Budget, rng: Random) -> None:
        self.problem = problem
        self.budget = budget
        self.rng = rng
        self.spent: float = 0
        self._has_physics = problem.has_physics
        self._has_doors = problem.has_doors
        self._has_rules = self._has_physics or self._has_doors
        self._has_gaps = any(box.gap for box in problem.boxes)
        self._stops = [box.stop for box in problem.boxes]
        self._has_groups = problem.has_groups
        # The boxes that go in different containers, even if they are equal.
        self._alone = [problem.are_apart(box, box) for box in problem.boxes]
        members: dict[int | None, list[int]] = {}
        for n, box in enumerate(problem.boxes):
            if box.group in problem.together:
                members.setdefault(box.group, []).append(n)
        self._together = list(members.values())
        # When each box goes in: a group that goes together has its best priority.
        self._turns = [box.priority for box in problem.boxes]
        for numbers in self._together:
            first = min(self._turns[n] for n in numbers)
            for n in numbers:
                self._turns[n] = first
        # The units of each step come from measuring it. If they are not right the
        # results are still correct, but the time without a limit is not as expected.
        # What it costs to compare a new box with one that is already placed.
        self._check_cost = 0.15
        if problem.min_support:
            self._check_cost += 0.1
        if any(box.max_load is not None for box in problem.all_boxes):
            self._check_cost += 0.25
        self._volumes = [box.volume for box in problem.boxes]
        self._bottoms = _find_bottoms(problem)
        self._weights = [box.weight for box in problem.boxes]
        # For each axis, the different sides that each box can have along it.
        self._sides = [
            [tuple(sorted({size[axis] for size in box.sizes})) for box in problem.boxes]
            for axis in range(3)
        ]
        # The same with the gap that goes after each box in a row.
        self._steps = [
            [
                tuple(side + (0 if axis == 1 else box.gap) for side in sides)
                for sides, box in zip(row, problem.boxes, strict=True)
            ]
            for axis, row in enumerate(self._sides)
        ]
        # What is fixed in each container is looked at only once.
        self._physics = [
            Physics(problem, n) if self._has_physics else None
            for n in range(len(problem.containers))
        ]
        # The cheapest first, so the first one that takes everything is the best.
        self._containers = sorted(
            range(len(problem.containers)),
            key=lambda n: (problem.containers[n].cost, problem.containers[n].volume, n),
        )

    def start(self, container: int, smallest: Size) -> Loading:
        """Return a container with only what is fixed in it."""
        physics = self._physics[container]
        return Loading(self.problem, container, smallest, physics)

    def spend(self, units: float) -> None:
        """Use some budget. One unit is about a millionth of a second."""
        self.spent += units
        self.budget.spend(units)

    def place(self, loading: Loading, block: Block) -> None:
        self.spend(3 + 0.4 * loading.gaps * len(loading.spaces))
        loading.place(block)

    def find_smallest(self, left: Sequence[int]) -> Size:
        """Return the shortest side along each axis of the boxes that are left."""
        width, height, depth = (
            min((row[0] for row, n in zip(sides, left, strict=True) if n), default=1)
            for sides in self._sides
        )
        return width, height, depth

    def build(
        self, left: list[int], rule: Rule, available: Sequence[int], limit: int
    ) -> list[Loading]:
        """Fill containers one by one, and take what they hold out of left."""
        loadings: list[Loading] = []
        available = list(available)
        smallest = self.find_smallest(left)
        while len(loadings) < limit and any(left):
            best: tuple[Loading, list[int]] | None = None
            best_value: tuple[Fraction, int] | None = None
            by_cost = rule.by_cost and len(loadings) + 1 < limit
            for number in self._containers:
                if not available[number]:
                    continue
                rest = left[:]
                loading = self.start(number, smallest)
                loading = self.fill(loading, rest, rule)
                if not loading.blocks:
                    continue
                if not any(rest):
                    best = loading, rest
                    break
                volume = loading.used_volume
                cost = self.problem.containers[number].cost
                if not by_cost:
                    value = Fraction(self._get_worth(loading)), volume
                elif cost:
                    value = Fraction(volume, cost), volume
                else:  # free, so better than any other
                    value = Fraction(self.problem.volume + volume), volume
                if best_value is None or value > best_value:
                    best = loading, rest
                    best_value = value
            if best is None:
                break
            loading, left[:] = best
            available[loading.container] -= 1
            loadings.append(loading)
        return loadings

    def fill(self, loading: Loading, left: list[int], rule: Rule) -> Loading:
        """Place boxes until no more fit, and take them out of left.

        The answer is another loading when some had to go out again, for their weight.
        """
        if rule.by_priority and self.problem.has_priorities:
            loading = self._fill_by_priority(loading, left, rule)
        else:
            self._fill_all(loading, left, rule)
        return self.balance(loading, left)

    def _get_worth(self, loading: Loading) -> int:
        if not self.problem.has_priorities:
            return loading.used_volume
        boxes = self.problem.boxes
        return sum(boxes[block.box].worth * block.boxes for block in loading.blocks)

    def _fill_by_priority(
        self, loading: Loading, left: list[int], rule: Rule
    ) -> Loading:
        """Place first what matters most."""
        for part in self._find_parts(loading, left, rule.share):
            if rule.by_stop and loading.blocks:
                # The stops before have closed room that this part can use.
                loading = self.refill(loading.container, loading.blocks, left)
            before = part[:]
            self._fill_all(loading, part, rule)
            for n, count in enumerate(before):
                left[n] -= count - part[n]
        return loading

    def _find_parts(
        self, loading: Loading, left: list[int], share: int
    ) -> list[list[int]]:
        """Return the boxes that are left in parts, the first one to place first."""
        self.spend(len(left))
        turns = self._turns
        if not share:
            return [
                [n if turn == now else 0 for n, turn in zip(left, turns, strict=True)]
                for now in sorted({t for t, n in zip(turns, left, strict=True) if n})
            ]

        container = self.problem.containers[loading.container]
        room = (container.volume - loading.used_volume) * share // 100
        weight = loading.weight_left
        units = [numbers for numbers in self._together if left[numbers[0]]]
        grouped = {n for numbers in units for n in numbers}
        units += [[n] for n, count in enumerate(left) if count and n not in grouped]
        units.sort(key=lambda numbers: turns[numbers[0]])
        chosen = [0] * len(left)
        for numbers in units:
            volume = sum(self._volumes[n] * left[n] for n in numbers)
            heavy = sum(self._weights[n] * left[n] for n in numbers)
            if not all(loading.accepts(n) for n in numbers):
                continue
            if volume <= room and (weight is None or heavy <= weight):
                counts = [left[n] for n in numbers]
            elif len(numbers) == 1 and numbers[0] not in grouped:
                n = numbers[0]
                count = min(left[n], room // self._volumes[n])
                if weight is not None and self._weights[n]:
                    count = min(count, weight // self._weights[n])
                counts = [count]
            else:
                continue
            for n, count in zip(numbers, counts, strict=True):
                chosen[n] = count
                room -= self._volumes[n] * count
                if weight is not None:
                    weight -= self._weights[n] * count
        rest = [n - count for n, count in zip(left, chosen, strict=True)]
        return [part for part in (chosen, rest) if any(part)]

    def balance(self, loading: Loading, left: list[int]) -> Loading:
        """Move the boxes to follow the limits on where the weight is.

        If no way is found, some of them go back to left.
        """
        container = self.problem.containers[loading.container]
        while container.limits and loading.blocks:
            load = loading.to_load()
            moved, out = choose_out(self.problem, container, load.placed, self.spend)
            if moved is not None:
                loading.moved = moved
                break
            boxes = self.problem.boxes
            broken = {boxes[load.placed[n].box].group for n in out}
            broken &= self.problem.together
            removed = set(out)
            kept = []
            for n, placed in enumerate(load.placed):
                if n in removed or boxes[placed.box].group in broken:
                    left[placed.box] += 1
                else:
                    kept.append(placed)
            blocks = find_blocks(self.problem, Load(loading.container, tuple(kept)))
            loading = self.refill(loading.container, blocks, left)
        return loading

    def refill(self, container: int, blocks: list[Block], left: list[int]) -> Loading:
        """Place blocks again. One that has lost its support goes to left.

        If it has to be with others, they go to left too, and it starts again.
        """
        boxes = self.problem.boxes
        smallest = self.find_smallest(left)
        while True:
            loading = self.start(container, smallest)
            lost = []
            for block in blocks:
                if loading.allows(block):
                    self.place(loading, block)
                else:
                    lost.append(block)
            broken = {boxes[block.box].group for block in lost} & self.problem.together
            if broken:
                lost = [block for block in blocks if boxes[block.box].group in broken]
                blocks = [b for b in blocks if boxes[b.box].group not in broken]
            for block in lost:
                left[block.box] += block.boxes
            if not broken:
                return loading

    def _fill_all(self, loading: Loading, left: list[int], rule: Rule) -> None:
        groups = [boxes for boxes in self._together if left[boxes[0]]]
        if not groups:
            self._fill(loading, left, rule)
            return

        if rule.by_stop:
            self._fill_by_stop(loading, left, rule, groups)
            return

        if rule.first is First.BOTTOM:  # the groups may have to go above the others
            self._fill_others(loading, left, rule, groups)

        # First the ones that go together, because they are the hardest to place.
        def get_importance(boxes: list[int]) -> tuple[int, list[int]]:
            volume = sum(self._volumes[n] * left[n] for n in boxes)
            return self._change(volume, rule.noise), boxes

        for boxes in sorted(groups, key=get_importance, reverse=True):
            self._fill_group(loading, left, rule, boxes)
        if rule.first is not First.BOTTOM:
            self._fill_others(loading, left, rule, groups)

    def _fill_others(
        self, loading: Loading, left: list[int], rule: Rule, groups: list[list[int]]
    ) -> None:
        """Place the boxes that are not in these groups."""
        others = left[:]
        for boxes in groups:
            for n in boxes:
                others[n] = 0
        before = others[:]
        self._fill(loading, others, rule)
        for n, count in enumerate(before):
            left[n] -= count - others[n]

    def _fill_by_stop(
        self, loading: Loading, left: list[int], rule: Rule, groups: list[list[int]]
    ) -> None:
        """Place the groups that go together when their last stop has its turn."""
        grouped = {n for boxes in groups for n in boxes}
        for stop in self._find_stops(left):
            self._close_behind(loading, stop)
            for boxes in groups:
                if max(self._stops[n] for n in boxes) == stop:
                    self._fill_group(loading, left, rule, boxes)
            others = [
                0 if n in grouped or self._stops[n] != stop else count
                for n, count in enumerate(left)
            ]
            before = others[:]
            self._fill(loading, others, rule)
            for n, count in enumerate(before):
                left[n] -= count - others[n]

    def _close_behind(self, loading: Loading, stop: int) -> None:
        """Leave only the spaces where the boxes of a stop can have a free way."""
        spaces = len(loading.spaces)
        self.spend(1 + 0.05 * loading.close_behind(stop) * spaces)

    def _find_stops(self, left: Sequence[int]) -> list[int]:
        """Return the stops of the boxes that are left, the last one first."""
        stops = {stop for stop, n in zip(self._stops, left, strict=True) if n}
        return sorted(stops, reverse=True)

    def _fill_group(
        self, loading: Loading, left: list[int], rule: Rule, boxes: list[int]
    ) -> None:
        """Place some boxes if all of them fit, or none."""
        self.spend(len(boxes))
        if not all(loading.accepts(n) for n in boxes):
            return
        weight = sum(self._weights[n] * left[n] for n in boxes)
        if loading.weight_left is not None and weight > loading.weight_left:
            return
        volume = sum(self._volumes[n] * left[n] for n in boxes)
        room = self.problem.containers[loading.container].volume - loading.used_volume
        if volume > room:
            return

        wanted = [0] * len(left)
        for n in boxes:
            wanted[n] = left[n]
        # In a copy, because it takes out the spaces where these boxes do not fit.
        new = loading.copy()
        self.spend(5 + 0.02 * len(loading.spaces))
        self._fill(new, wanted, rule)
        if any(wanted):
            return
        for n in boxes:
            left[n] = 0
        for block in new.blocks[len(loading.blocks) :]:
            self.place(loading, block)

    def _fill(self, loading: Loading, left: list[int], rule: Rule) -> None:
        stops = self._find_stops(left) if rule.by_stop else []
        if len(stops) < 2:
            self._fill_part(loading, left, rule)
            return
        for stop in stops:
            self._close_behind(loading, stop)
            part = [
                n if stop == s else 0 for n, s in zip(left, self._stops, strict=True)
            ]
            self._fill_part(loading, part, rule)
            for n, s in enumerate(self._stops):
                if s == stop:
                    left[n] = part[n]

    def _fill_part(self, loading: Loading, left: list[int], rule: Rule) -> None:
        reach = [
            _Reach(
                [(row, n) for row, n in zip(steps, left, strict=True) if n],
                loading.size[axis],
            )
            for axis, steps in enumerate(self._steps)
        ]
        self.spend(60)
        if rule.first is None:
            self._fill_spaces(loading, left, rule, reach)
        else:
            self._fill_boxes(loading, left, rule, rule.first)

    def _change(self, value: int, noise: int) -> int:
        """Return a value made smaller at random."""
        if not noise:
            return value
        return value * (SCALE - self.rng.randrange(noise)) // SCALE

    def _fill_spaces(
        self, loading: Loading, left: list[int], rule: Rule, reach: list[_Reach]
    ) -> None:
        options: list[_Option] = []
        for number, box in enumerate(self.problem.boxes):
            if left[number] and (not self._has_groups or loading.accepts(number)):
                value = self._change(box.volume, rule.noise)
                options += [
                    (value * left[number], number, *size, value) for size in box.sizes
                ]
        options.sort(reverse=True)

        order: Callable[[Space], Any]
        if rule.order is Order.CORNER:
            order = _Distances(loading.size).__getitem__
        elif loading.door is Door.LEFT:
            axes = itemgetter(*_get_axes(rule.order, loading.door))

            def order(space: Space) -> Any:
                return axes(_get_corner(space, Door.LEFT)), space

        else:
            order = itemgetter(*_get_axes(rule.order, loading.door), 3, 4, 5)

        # Where nothing fits now. With physics a new box can change that, and with
        # stops (which are physics too) or priorities the other boxes come later.
        keeps_refused = self._has_rules or rule.by_priority
        refused: list[Space] = []
        while loading.spaces and options:
            space = min(loading.spaces, key=order)
            self.spend(3 + 0.05 * len(loading.spaces) + 0.08 * len(options))
            if self._has_gaps:
                found = self._find_block_by_gap(
                    loading, space, options, left, rule, reach
                )
            else:
                found = self._find_block(loading, space, options, left, rule, reach)
            if found is None:
                loading.spaces.remove(space)
                if keeps_refused:
                    refused.append(space)
                continue

            _, block = found
            if refused:
                room = loading.get_reach(block)
                same = []
                for space in refused:
                    if _is_changed(space, room, self._has_physics):
                        loading.spaces.append(space)
                    else:
                        same.append(space)
                refused = same
            self.place(loading, block)
            left[block.box] -= block.boxes
            if self._has_groups:
                options = [
                    option
                    for option in options
                    if left[option[1]] and loading.accepts(option[1])
                ]
            elif not left[block.box]:
                options = [option for option in options if left[option[1]]]
        if rule.by_stop or rule.by_priority:
            loading.spaces += refused

    def _find_block_by_gap(
        self,
        loading: Loading,
        space: Space,
        options: list[_Option],
        left: list[int],
        rule: Rule,
        reach: list[_Reach],
    ) -> tuple[tuple[int, ...], Block] | None:
        """Return the block that suits a space best, when the boxes have gaps.

        The space is for the smallest gap. The places for the others are in parts of it.
        """
        boxes = self.problem.boxes
        by_gap: dict[int, list[_Option]] = {}
        for option in options:
            by_gap.setdefault(boxes[option[1]].gap, []).append(option)
        x1, y1, z1, x2, y2, z2 = space
        best = None
        for gap, some in by_gap.items():
            spaces = loading.get_spaces(gap)
            self.spend(1 + 0.05 * len(spaces) + 0.08 * len(some))
            places = sorted(
                place
                for place in spaces
                if place[0] >= x1
                and place[1] >= y1
                and place[2] >= z1
                and place[3] <= x2
                and place[4] <= y2
                and place[5] <= z2
            )
            for place in places:
                found = self._find_block(loading, place, some, left, rule, reach, gap)
                if found is not None and (best is None or found[0] < best[0]):
                    best = found
        return best

    def _find_block(
        self,
        loading: Loading,
        space: Space,
        options: list[_Option],
        left: list[int],
        rule: Rule,
        reach: list[_Reach],
        between: int = 0,
    ) -> tuple[tuple[int, ...], Block] | None:
        """Return the block that suits a space best, and how good it is: less is better.

        All the boxes have the same gap, and it goes between those of the block.
        """
        x1, y1, z1, x2, y2, z2 = space
        space_width, space_height, space_depth = x2 - x1, y2 - y1, z2 - z1
        room = space_width * space_height * space_depth
        reach_x, reach_y, reach_z = reach
        weight_left = loading.get_weight_left(y1)
        weights = self._weights
        alone = self._alone
        by_room = rule.fit is Fit.ROOM
        single = self._has_physics
        has_rules = self._has_rules
        is_corner = rule.order is Order.CORNER
        is_mirrored = loading.door is Door.LEFT
        skipped = rule.skipped
        random = self.rng.random
        best: Block | None = None
        best_value = -1
        best_gaps: tuple[int, ...] = ()
        if single:
            self.spend(1 + 0.1 * len(loading.blocks))
            if not loading.look_at(space).can_support:
                return None

        for most, box, width, height, depth, volume in options:
            if by_room and most + room <= best_value:
                break  # they are sorted: no other can be better
            if width > space_width or height > space_height or depth > space_depth:
                continue
            if skipped and random() < skipped:
                continue

            count = 1 if alone[box] else left[box]
            if weight_left is not None and weights[box] * count > weight_left:
                count = weight_left // weights[box]
                if not count:
                    continue
            if count == 1 or single:
                columns = layers = rows = count = 1
            else:
                columns = (space_width + between) // (width + between)
                layers = space_height // height
                rows = (space_depth + between) // (depth + between)
                if columns * layers * rows > count:
                    most_per_axis = [columns, layers, rows]
                    for axis in rule.axes:
                        most_per_axis[axis] = min(most_per_axis[axis], count)
                        count //= most_per_axis[axis]
                    columns, layers, rows = most_per_axis
                count = columns * layers * rows

            gap_x = space_width - columns * (width + between) + between
            gap_y = space_height - layers * height
            gap_z = space_depth - rows * (depth + between) + between
            value = volume * count
            if by_room:
                value += (
                    (space_width - gap_x + reach_x[gap_x])
                    * (space_height - gap_y + reach_y[gap_y])
                    * (space_depth - gap_z + reach_z[gap_z])
                )
                if value <= best_value:
                    continue
                gaps = best_gaps
            else:
                gaps = (*sorted((gap_x, gap_y, gap_z)), -value)
                if best is not None and gaps >= best_gaps:
                    continue

            x, z = x1, z1
            if is_corner:
                if loading.size[0] - x2 < x1:
                    x += gap_x
                if loading.size[2] - z2 < z1:
                    z += gap_z
            elif is_mirrored:
                x += gap_x
            shape = width, height, depth, columns, layers, rows, between
            block = Block(box, x, y1, z, *shape)
            if has_rules:
                allowed = self._find_allowed(loading, space, block)
                if allowed is None and count > 1:
                    # One of them can have a way where all of them do not.
                    if by_room:
                        value = volume + width * height * depth
                        if value <= best_value:
                            continue
                    x = x2 - width if is_mirrored and not is_corner else x1
                    block = Block(box, x, y1, z1, width, height, depth)
                    allowed = self._find_allowed(loading, space, block)
                if allowed is None:
                    continue
                block = allowed
            best, best_value, best_gaps = block, value, gaps

        if best is None:
            return None
        return ((-best_value,) if by_room else best_gaps), best

    def _find_allowed(
        self, loading: Loading, space: Space, block: Block
    ) -> Block | None:
        """Return the block, moved to another place in the space if it needs it."""
        passage = loading.look_out(space)
        site = None
        cost = 1.0
        spots: Iterable[tuple[int, int]] = ()
        if self._has_physics:
            site = loading.look_at(space)
            if not site.is_possible(block):
                return None
            cost += self._check_cost * site.neighbours
            spots = site.find_spots(space, block)
        if passage is not None:
            cost += WAY_COST * passage.neighbours

        def is_allowed(block: Block) -> bool:
            self.spend(cost)
            return (site is None or site.allows(block)) and (
                passage is None or passage.allows(block.box, block.region)
            )

        if is_allowed(block):
            return block
        if passage is not None:
            spots = chain(spots, passage.find_spots(space, block.box, block.region))
        for x, z in spots:
            moved = block._replace(x=x, z=z)
            if is_allowed(moved):
                return moved
        return None

    def _fill_boxes(
        self, loading: Loading, left: list[int], rule: Rule, first: First
    ) -> None:
        boxes = self.problem.boxes

        def get_importance(number: int) -> tuple[int, int]:
            box = boxes[number]
            if first is First.VOLUME:
                value = box.volume
            elif first is First.LONGEST_SIDE:
                value = max(box.sizes[0])
            elif first is First.BASE:
                value = max(size[0] * size[2] for size in box.sizes)
            elif first is First.BOTTOM:
                value = self._bottoms[number]
            else:
                value = box.weight
            return self._change(value * SCALE, rule.noise), box.volume

        numbers = [number for number, count in enumerate(left) if count]
        for number in sorted(numbers, key=get_importance, reverse=True):
            while left[number] and (not self._has_groups or loading.accepts(number)):
                block = self._find_space(loading, number, rule)
                if block is None:
                    break
                self.place(loading, block)
                left[number] -= 1

    def _find_space(self, loading: Loading, number: int, rule: Rule) -> Block | None:
        """Return the best place for one box."""
        box = self.problem.boxes[number]
        spaces = loading.get_spaces(box.gap)
        self.spend(2 + 0.06 * len(spaces) * len(box.sizes))
        if loading.weight_left is not None and box.weight > loading.weight_left:
            return None

        by_position = rule.fit is Fit.ROOM
        door = loading.door
        first, second, third = _get_axes(rule.order, door)
        best: Block | None = None
        best_value: tuple[int, ...] = ()
        for space in spaces:
            x1, y1, z1, x2, y2, z2 = space
            space_width, space_height, space_depth = x2 - x1, y2 - y1, z2 - z1
            corner = space if door is None else _get_corner(space, door)
            position = corner[first], corner[second], corner[third]
            if by_position and best is not None and position > best_value[:3]:
                continue
            weight_left = loading.get_weight_left(y1)
            if weight_left is not None and box.weight > weight_left:
                continue
            for width, height, depth in box.sizes:
                if width > space_width or height > space_height or depth > space_depth:
                    continue
                gaps = sorted(
                    (space_width - width, space_height - height, space_depth - depth)
                )
                value = (*position, *gaps) if by_position else (*gaps, *position)
                if best is not None and value >= best_value:
                    continue
                x = x2 - width if door is Door.LEFT else x1
                block = Block(number, x, y1, z1, width, height, depth)
                if self._has_rules:
                    allowed = self._find_allowed(loading, space, block)
                    if allowed is None:
                        continue
                    block = allowed
                best, best_value = block, value
        return best


def _find_bottoms(problem: Problem) -> list[int]:
    """Return, for each box, how many accept to be above it minus how many accept it.

    It is never negative: a constant is added to all of them.
    """
    boxes = problem.boxes
    if not _has_only_on_top(problem):
        return [0] * len(boxes)
    groups = Counter(box.group for box in boxes)
    accepted = Counter(box.only_on_top for box in boxes if box.only_on_top is not None)
    everywhere = len(boxes) - accepted.total()
    accept = {
        group: everywhere + sum(n for some, n in accepted.items() if group in some)
        for group in groups
    }

    def count_above(box: Box) -> int:
        if box.only_on_top is None:
            return len(boxes)
        return sum(groups[group] for group in box.only_on_top)

    return [len(boxes) + count_above(box) - accept[box.group] for box in boxes]


# The unplaced worth, the cost, the volume of the containers, and how even they are.
_Rank = tuple[int, int, int, int]


class _Improvement:
    """Ruin and recreate: the plan of now, and the best one until now."""

    MEMORY = 10  # a step can be as bad as the plan of so many steps ago

    def __init__(self, problem: Problem, budget: Budget, rng: Random) -> None:
        self._problem = problem
        self._firsts = tuple(First) if _has_only_on_top(problem) else FIRSTS
        self._rng = rng
        self._builder = Builder(problem, budget, rng)
        self._steps = 0
        self._loadings: list[Loading] = []
        self._left = [box.count for box in problem.boxes]
        self.best: list[Loading] = []
        self.best_rank = self._rank(self._loadings, self._left)
        self._rank_now = self.best_rank
        self._ranks = [self.best_rank] * self.MEMORY

    def start(self, plan: Plan) -> None:
        for load in plan:
            blocks = find_blocks(self._problem, load)
            loading = self._builder.refill(load.container, blocks, self._left)
            if load.moved is not None:
                if loading.used_volume == sum(
                    self._problem.boxes[p.box].volume for p in load.placed
                ):
                    loading.moved = load.moved
                else:
                    loading = self._builder.balance(loading, self._left)
            if loading.blocks:  # it can refuse all that the exhaustive search placed
                self._loadings.append(loading)
            for block in blocks:
                self._left[block.box] -= block.boxes
        self.best = self._loadings
        self.best_rank = self._rank(self._loadings, self._left)
        self._rank_now = self.best_rank
        self._ranks = [self.best_rank] * self.MEMORY

    def step(self) -> None:
        """Try one change, and keep it if it is not worse."""
        self._builder.spend(20)
        loadings, left = self._change()
        rank = self._rank(loadings, left)
        self._steps += 1
        turn = self._steps % self.MEMORY
        if rank <= self._rank_now or rank <= self._ranks[turn]:
            self._loadings, self._left, self._rank_now = loadings, left, rank
            if rank < self.best_rank:
                self.best, self.best_rank = loadings, rank
        self._ranks[turn] = self._rank_now

    def _rank(self, loadings: list[Loading], left: list[int]) -> _Rank:
        boxes = self._problem.boxes
        containers = [self._problem.containers[load.container] for load in loadings]
        uneven = 0
        for loading in loadings:
            volume, weight = self._get_use(loading)
            uneven += volume**2 + weight**2
        return (
            sum(box.worth * n for box, n in zip(boxes, left, strict=True)),
            sum(container.cost for container in containers),
            sum(container.volume for container in containers),
            -uneven,
        )

    def _get_use(self, loading: Loading) -> tuple[int, int]:
        """Return how full a container is, in volume and in weight, up to SCALE**2."""
        container = self._problem.containers[loading.container]
        volume = loading.used_volume * SCALE**2 // container.volume
        if loading.weight_left is None or not container.max_weight:
            return volume, 0
        weight = container.max_weight - loading.weight_left
        return volume, weight * SCALE**2 // container.max_weight

    def _choose_rule(self) -> Rule:
        random = self._rng
        order = Order.CORNER
        if random.random() < 0.5:
            order = random.choice(ORDERS)
        first, second, third = random.sample(range(3), 3)
        rule = Rule(
            order,
            Fit.GAPS if random.random() < 0.05 else Fit.ROOM,
            (first, second, third),
            random.choice(self._firsts) if random.random() < 0.1 else None,
            random.random() < 0.5,
            random.choice((0, SCALE // 10, SCALE // 3)),
            random.choice((0, 0.03, 0.1)),
        )
        if self._problem.has_priorities:
            often = 0.7 if any(self._left) else 0.1
            shares = SHARES_WITH_STOPS if self._problem.has_stops else SHARES
            rule = replace(
                rule, by_priority=random.random() < often, share=random.choice(shares)
            )
        if not self._problem.has_doors:
            return rule
        often = 0.95 if self._problem.has_stops else 0.5
        return replace(
            rule,
            order=Order.DOOR if random.random() < often else order,
            by_stop=random.random() < often,
        )

    def _change(self) -> tuple[list[Loading], list[int]]:
        """Return a plan with some part done again, and the boxes left out of it."""
        problem = self._problem
        random = self._rng
        rule = self._choose_rule()
        left = self._left[:]
        loadings = sorted(self._loadings, key=lambda load: max(self._get_use(load)))

        dice = random.random()
        if not loadings:
            pass
        elif len(loadings) > 1 and dice < 0.4:
            for _ in range(random.randint(1, min(3, len(loadings)))):
                self._empty(self._take(loadings), left)
        elif len(problem.containers) > 1 and dice < 0.5:
            self._move_to_cheaper(loadings, left, rule)
        else:
            self._redo_part(loadings, left, rule)

        room = problem.max_containers - len(loadings)
        if room and any(left):
            available = self._find_available(loadings)
            loadings += self._builder.build(left, rule, available, room)
        return loadings, left

    def _take(self, loadings: list[Loading]) -> Loading:
        """Take one out. They are sorted, and the emptiest ones go more often."""
        return loadings.pop(int(len(loadings) * self._rng.random() ** 2))

    def _empty(self, loading: Loading, left: list[int]) -> None:
        for block in loading.blocks:
            left[block.box] += block.boxes

    def _find_available(self, loadings: list[Loading]) -> list[int]:
        available = [container.count for container in self._problem.containers]
        for loading in loadings:
            available[loading.container] -= 1
        return available

    def _move_to_cheaper(
        self, loadings: list[Loading], left: list[int], rule: Rule
    ) -> None:
        """Move all that a container holds to a cheaper or smaller one."""
        old = self._take(loadings)
        self._empty(old, left)
        containers = self._problem.containers
        limit = containers[old.container].cost, containers[old.container].volume
        available = [
            count if (container.cost, container.volume) < limit else 0
            for container, count in zip(
                containers, self._find_available(loadings), strict=True
            )
        ]
        loadings += self._builder.build(left, rule, available, 1)

    def _redo_part(self, loadings: list[Loading], left: list[int], rule: Rule) -> None:
        """Take some blocks out of a container and fill it again.

        The emptiest container is emptied too, so its boxes can go to this one.
        """
        random = self._rng
        loading = self._take(loadings)
        blocks = loading.blocks
        if random.random() < 0.5:
            kept = blocks[: random.randrange(len(blocks))]
            removed = blocks[len(kept) :]
        else:
            centre = random.choice(blocks)

            def get_distance(n: int) -> tuple[int, int]:
                block = blocks[n]
                sides = zip(block[1:4], centre[1:4], strict=True)
                return sum(abs(a - b) for a, b in sides), n

            nearest = sorted(range(len(blocks)), key=get_distance)
            rest = sorted(nearest[random.randint(1, max(1, len(blocks) // 2)) :])
            kept = [blocks[n] for n in rest]
            removed = [blocks[n] for n in sorted(nearest[: len(blocks) - len(rest)])]

        boxes = self._problem.boxes
        together = self._problem.together
        broken = {boxes[block.box].group for block in removed} & together
        if broken:  # what goes together goes out together
            removed += [b for b in kept if boxes[b.box].group in broken]
            kept = [b for b in kept if boxes[b.box].group not in broken]
        for block in removed:
            left[block.box] += block.boxes
        if loadings and random.random() < 0.8:
            self._empty(loadings.pop(0), left)

        new = self._builder.refill(loading.container, kept, left)
        new = self._builder.fill(new, left, rule)
        if new.blocks:
            loadings.append(new)
