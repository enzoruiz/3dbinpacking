"""Makes the weights of the used containers more alike, without changing the rest.

It takes two containers, the heavy one and the light one, and moves something from the
first to the second, or exchanges two things. What moves weighs less than the
difference between both, so the new weights are always between the old ones: no step
makes the heaviest one heavier or the lightest one lighter.

The boxes and the containers of the plan are the same, so what was proved about its
volume and its cost is still true. Nothing is proved about the weights.
"""

from collections import Counter
from collections.abc import Iterator
from math import inf
from random import Random
from typing import NamedTuple

from .budget import Budget, BudgetExhausted
from .heuristics import Builder, get_rules
from .loading import find_blocks
from .problem import Load, Plan, Problem

UNITS = 200_000
MOST_CHANGES = 40  # to try with each pair of containers, the best ones first
FEW_RULES = 3  # to fill a container from the start

Counts = tuple[int, ...]  # how many boxes of each kind


class _Change(NamedTuple):
    """What goes from the heavy container to the light one, and what comes back."""

    distance: int  # how far the new weights are from each other
    boxes: int  # how many move
    going: tuple[tuple[int, int], ...]  # the kind of box, and how many
    coming: tuple[tuple[int, int], ...]


def even_out(problem: Problem, plan: Plan, end: float | None = None) -> Plan:
    """Return a plan with the same boxes and containers, and more even weights.

    With an end it goes on until that time, and without it, until some work is done.
    """
    if len(plan) < 2:
        return plan
    state = _Evening(problem, plan, Budget(UNITS if end is None else inf, end))
    try:
        while state.step():
            pass
    except BudgetExhausted:
        pass
    return tuple(state.loads)


class _Evening:
    def __init__(self, problem: Problem, plan: Plan, budget: Budget) -> None:
        self._problem = problem
        self._budget = budget
        self._builder = Builder(problem, budget, Random(0))
        self._rules = get_rules(problem)[:FEW_RULES]
        self.loads = list(plan)
        self._counts = [self._count(load) for load in plan]
        self._fixed = [
            sum(problem.fixed_boxes[p.box].weight for p in container.fixed)
            for container in problem.containers
        ]
        # The pairs that did not get better, to not look at them again.
        self._failed: set[tuple[int, Counts, int, Counts]] = set()

    def _count(self, load: Load) -> Counts:
        counts = Counter(p.box for p in load.placed)
        return tuple(counts[n] for n in range(len(self._problem.boxes)))

    def _weigh(self, number: int) -> int:
        boxes = self._problem.boxes
        inside = zip(boxes, self._counts[number], strict=True)
        return self._fixed[self.loads[number].container] + sum(
            box.weight * count for box, count in inside
        )

    def step(self) -> bool:
        """Make one pair of containers more even, or return False."""
        weights = [self._weigh(n) for n in range(len(self.loads))]
        order = sorted(range(len(weights)), key=lambda n: (weights[n], n))
        pairs = [
            (weights[heavy] - weights[light], -light, heavy)
            for i, light in enumerate(order)
            for heavy in order[i + 1 :]
            if weights[heavy] > weights[light]
        ]
        self._budget.spend(len(pairs))
        for difference, minus_light, heavy in sorted(pairs, reverse=True):
            if self._even_pair(heavy, -minus_light, difference):
                return True
        return False

    def _even_pair(self, heavy: int, light: int, difference: int) -> bool:
        one, other = self.loads[heavy], self.loads[light]
        have, get = self._counts[heavy], self._counts[light]
        key = one.container, have, other.container, get
        if key in self._failed:
            return False

        changes = sorted(self._find_changes(have, get, difference))
        self._budget.spend(10 + len(changes))
        for change in changes[:MOST_CHANGES]:
            new_have, new_get = list(have), list(get)
            for goods, sign in ((change.going, -1), (change.coming, 1)):
                for box, count in goods:
                    new_have[box] += sign * count
                    new_get[box] -= sign * count
            if not any(new_have) or not any(new_get):
                continue  # a container cannot be empty
            # The light one goes first: it is the one that can be full.
            new_other = self._fill(other, new_get)
            if new_other is None:
                continue
            new_one = self._fill(one, new_have)
            if new_one is None:
                continue
            self.loads[heavy], self.loads[light] = new_one, new_other
            self._counts[heavy], self._counts[light] = tuple(new_have), tuple(new_get)
            return True
        self._failed.add(key)
        return False

    def _find_changes(
        self, have: Counts, get: Counts, difference: int
    ) -> Iterator[_Change]:
        """Yield the changes that make both weights more alike."""
        going = list(self._find_goods(have))
        coming = [goods for goods in self._find_goods(get, most=1)]
        for goods, weight in going:
            if 0 < weight < difference:
                boxes = sum(count for _, count in goods)
                yield _Change(abs(difference - 2 * weight), boxes, goods, ())
            if len(goods) == 1 and goods[0][1] > 1:
                continue
            for back, less in coming:
                if 0 < weight - less < difference:
                    distance = abs(difference - 2 * (weight - less))
                    boxes = sum(count for _, count in (*goods, *back))
                    yield _Change(distance, boxes, goods, back)

    def _find_goods(
        self, counts: Counts, most: int | None = None
    ) -> Iterator[tuple[tuple[tuple[int, int], ...], int]]:
        """Yield what can move at once, and its weight: equal boxes or a whole group."""
        boxes = self._problem.boxes
        groups: dict[int, list[tuple[int, int]]] = {}
        for n, count in enumerate(counts):
            box = boxes[n]
            if not count:
                continue
            if box.group is not None and box.group in self._problem.together:
                groups.setdefault(box.group, []).append((n, count))
                continue
            for some in range(1, min(count, most or count) + 1):
                yield ((n, some),), some * box.weight
        for goods in groups.values():
            yield tuple(goods), sum(boxes[n].weight * count for n, count in goods)

    def _fill(self, load: Load, counts: list[int]) -> Load | None:
        """Return a container with some boxes, or None if no way to place them is found.

        What was already in it stays in its place, if that is possible.
        """
        left = counts[:]
        kept = []
        for placed in load.placed:
            if left[placed.box]:
                left[placed.box] -= 1
                kept.append(placed)
        blocks = find_blocks(self._problem, Load(load.container, tuple(kept)))
        self._budget.spend(20)
        loading = self._builder.refill(load.container, blocks, left)
        loading = self._builder.fill(loading, left, self._rules[0])
        if not any(left):
            return loading.to_load()
        for rule in self._rules:
            left = counts[:]
            smallest = self._builder.find_smallest(left)
            loading = self._builder.start(load.container, smallest)
            loading = self._builder.fill(loading, left, rule)
            if not any(left):
                return loading.to_load()
        return None
