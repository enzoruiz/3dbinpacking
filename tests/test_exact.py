import random
import tracemalloc
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations, product
from math import inf, prod

import pytest
from brute_force import can_fill, make_random_case, solve

from py3dbp._search import exact
from py3dbp._search.bounds import Bounds, get_bounds
from py3dbp._search.budget import Budget, BudgetExhausted
from py3dbp._search.exact import follows_rules, search
from py3dbp._search.feasibility import Spot, can_pack
from py3dbp._search.problem import (
    Placed,
    Plan,
    Problem,
    Size,
    count_placed,
    make_problem,
)
from py3dbp.models import Bin, Goal, Item, Rotation

Case = tuple[list[Item], list[Bin], Goal, Fraction]


def rotate(size: Size) -> tuple[Size, ...]:
    return tuple(sorted(set(permutations(size))))


def check_packing(
    sizes: list[tuple[Size, ...]], container: Size, spots: list[Spot]
) -> None:
    assert len(spots) == len(sizes)
    for turns, (x, y, z, *size) in zip(sizes, spots, strict=True):
        assert tuple(size) in turns
        for start, side, length in zip((x, y, z), size, container, strict=True):
            assert 0 <= start <= length - side
    for one, other in combinations(spots, 2):
        assert any(
            one[axis] + one[axis + 3] <= other[axis]
            or other[axis] + other[axis + 3] <= one[axis]
            for axis in range(3)
        )


def check_plan(problem: Problem, plan: Plan) -> None:
    for n, used in Counter(load.container for load in plan).items():
        assert used <= problem.containers[n].count
    for n, placed in count_placed(plan).items():
        assert placed <= problem.boxes[n].count
    assert len(plan) <= problem.max_containers
    for load in plan:
        container = problem.containers[load.container]
        sizes = [problem.boxes[p.box].sizes for p in load.placed]
        assert load.placed
        check_packing(sizes, container.size, [tuple(p[1:]) for p in load.placed])
        weight = sum(problem.boxes[p.box].weight for p in load.placed)
        assert container.max_weight is None or weight <= container.max_weight
        assert follows_rules(problem, load.placed, container)


class Answer:
    """What brute force says, in the units of the problem."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.problem = problem = make_problem(*case)
        self.costs = {
            int(volume / problem.length_unit**3): int(cost / problem.cost_unit)
            for volume, cost in solve(*case).items()
        }
        self.best = max(self.costs), self.costs[max(self.costs)]

    def check(self, plan: Plan, bounds: Bounds) -> tuple[int, int]:
        """Check that a plan is right and that the bounds are true for it."""
        check_plan(self.problem, plan)
        score = self.problem.score(plan)
        volume = self.problem.volume - score.unplaced_volume
        assert bounds.volume >= self.best[0], self.case
        lowest = min(cost for placed, cost in self.costs.items() if placed >= volume)
        assert bounds.cost <= lowest, self.case
        assert volume <= self.best[0], self.case
        return volume, score.cost


def start(problem: Problem, plan: Plan = ()) -> tuple[Problem, Plan, Bounds]:
    placed = problem.volume - problem.score(plan).unplaced_volume
    return problem, plan, get_bounds(problem, placed)


# One container


@pytest.mark.parametrize("seed", range(10))
def test_can_pack_agrees_with_brute_force(seed: int) -> None:
    rng = random.Random(seed)
    found = Counter[bool]()
    for _ in range(40):
        size = (rng.randint(2, 4), rng.randint(2, 4), rng.randint(2, 4))
        items: list[Item] = []
        while sum(item.volume for item in items) < 0.7 * prod(size) and len(items) < 6:
            sides = [rng.randint(1, 3) for _ in range(3)]
            rotations = rng.choice((tuple(Rotation), (Rotation.WHD,)))
            items += [Item("item", *sides, rotations=rotations)] * rng.choice((1, 1, 2))
        sizes = [
            tuple({tuple(map(int, r.apply(i.size))) for r in i.rotations})
            for i in items
        ]

        spots = can_pack(sizes, size, Budget(inf))

        expected = can_fill(items, size)
        assert (spots is not None) == expected, (sizes, size)
        found[expected] += 1
        if spots is not None:
            check_packing(sizes, size, spots)
    assert min(found[True], found[False]) > 3


def test_no_boxes_always_fit() -> None:
    assert can_pack([], (1, 1, 1), Budget(inf)) == []


def test_pinwheel() -> None:
    # No straight cut goes through it.
    sizes = [rotate((2, 1, 1))] * 4 + [rotate((1, 1, 1))]

    spots = can_pack(sizes, (3, 1, 3), Budget(inf))

    assert spots is not None
    check_packing(sizes, (3, 1, 3), spots)


def can_go_in_one_by_one(spots: list[Spot], corner: tuple[int, ...]) -> bool:
    """Tell if there is an order where no box goes behind one that is already in.

    The corner has a 1 for each axis where the boxes start from the far side.
    """

    def is_free(one: Spot, other: Spot) -> bool:
        """Tell if one can go in before the other."""
        pairs = [(other, one) if far else (one, other) for far in corner]
        return any(a[n] + a[n + 3] <= b[n] for n, (a, b) in enumerate(pairs))

    left = list(spots)
    while left:
        ready = [s for s in left if all(is_free(s, o) for o in left if o is not s)]
        if not ready:
            return False
        left.remove(ready[0])
    return True


def test_boxes_that_block_each_other_in_a_cycle() -> None:
    # Conway's puzzle: six 1x2x2 blocks, and three cubes that go on a diagonal.
    sizes = [rotate((1, 2, 2))] * 6 + [rotate((1, 1, 1))] * 3

    spots = can_pack(sizes, (3, 3, 3), Budget(inf))

    assert spots is not None
    check_packing(sizes, (3, 3, 3), spots)
    corners = product((0, 1), repeat=3)
    assert not all(can_go_in_one_by_one(spots, corner) for corner in corners)


def test_can_pack_stops_without_an_answer() -> None:
    sizes = [rotate((1, 2, 2))] * 6 + [rotate((1, 1, 1))] * 3

    with pytest.raises(BudgetExhausted):
        can_pack(sizes, (3, 3, 3), Budget(50))


# All the problem


@pytest.mark.parametrize("seed", range(15))
def test_search_proves_the_best_plan(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(25):
        answer = Answer(make_random_case(rng, with_rules=False))

        plan, bounds = search(*start(answer.problem), Budget(inf))

        assert answer.check(plan, bounds) == answer.best == bounds, answer.case


def test_search_claims_nothing_false_with_physical_rules() -> None:
    proved = 0
    for seed in range(300):
        answer = Answer(make_random_case(random.Random(seed), with_rules=True))

        plan, bounds = search(*start(answer.problem), Budget(inf))

        if answer.check(plan, bounds) == bounds:
            assert bounds == answer.best, answer.case
            proved += 1
    assert proved > 200


@pytest.mark.parametrize("with_rules", [False, True])
def test_stopping_at_any_point_claims_nothing_false(with_rules: bool) -> None:
    rng = random.Random(3)
    for _ in range(12):
        answer = Answer(make_random_case(rng, with_rules))
        budget = Budget(10**9)
        search(*start(answer.problem), budget)
        used = 10**9 - int(budget.units)

        for units in range(0, used + 1, max(1, used // 300)):
            plan, bounds = search(*start(answer.problem), Budget(units))
            answer.check(plan, bounds)


def test_the_given_plan_never_gets_worse() -> None:
    rng = random.Random(4)
    for _ in range(40):
        answer = Answer(make_random_case(rng, rng.random() < 0.5))
        given, _ = search(*start(answer.problem), Budget(rng.randint(0, 200)))
        before = answer.problem.score(given)

        plan, bounds = search(
            *start(answer.problem, given), Budget(rng.randint(0, 300))
        )

        answer.check(plan, bounds)
        assert answer.problem.score(plan)[:2] <= before[:2]


def test_nothing_to_pack() -> None:
    assert search(*start(make_problem([], [])), Budget(inf)) == ((), (0, 0))


def test_many_items_come_back_at_once() -> None:
    problem = make_problem([Item("cube", 1, 1, 1)] * 1000, [Bin("bin", 5, 5, 5)] * 10)
    budget = Budget(10)

    assert search(*start(problem), budget) == ((), get_bounds(problem, 0))
    assert budget.units == 10


# Memory


def make_many_kinds() -> Problem:
    """Return a problem with too many sets of boxes to keep."""
    rng = random.Random(5)
    items = [
        Item(f"item-{n}", *(rng.randint(300, 600) for _ in range(3))) for n in range(40)
    ]
    return make_problem(items, [Bin("bin", 1000, 1000, 1000)])


def test_the_search_stops_when_it_keeps_too_much(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = random.Random(6)
    for most in range(0, 600, 5):
        answer = Answer(make_random_case(rng, rng.random() < 0.5))
        monkeypatch.setattr(exact, "MOST_KEPT", most)
        plan, bounds = search(*start(answer.problem), Budget(inf))
        answer.check(plan, bounds)


def test_the_search_does_not_need_much_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exact, "MOST_KEPT", 100_000)
    problem = make_many_kinds()

    tracemalloc.start()
    try:
        budget = Budget(10**7)
        search(*start(problem), budget)
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert budget.units > 0  # the memory stopped it
    assert most < 20_000_000


# The physical rules


def test_follows_rules() -> None:
    items = [
        Item("table", 4, 1, 4, weight=1, max_weight_on_top=5),
        Item("glass", 1, 1, 1, weight=2, stackable=False),
        Item("block", 2, 1, 1, weight=6),
    ]
    problem = make_problem(items, [Bin("bin", 9, 9, 9)], min_support=Fraction(1, 2))
    table = Placed(0, 0, 0, 0, 4, 1, 4)

    assert follows_rules(
        problem, [table, Placed(1, 0, 1, 0, 1, 1, 1)], problem.containers[0]
    )
    # Half of the block is out of the table, and no other box has the other half.
    assert not follows_rules(
        problem, [table, Placed(2, 3, 1, 0, 2, 1, 1)], problem.containers[0]
    )
    # One part of the weight goes to another block of the same height.
    assert not follows_rules(
        problem, [table, Placed(2, 0, 1, 0, 2, 1, 1)], problem.containers[0]
    )
    # Nothing above the glass, not even with a gap.
    floating = make_problem(items, [Bin("bin", 9, 9, 9)])
    glass = Placed(1, 0, 0, 0, 1, 1, 1)
    assert follows_rules(
        floating, [glass, Placed(2, 1, 5, 0, 2, 1, 1)], floating.containers[0]
    )
    assert not follows_rules(
        floating, [glass, Placed(2, 0, 5, 0, 2, 1, 1)], floating.containers[0]
    )
    # Without enough support.
    assert not follows_rules(
        problem, [table, Placed(1, 4, 1, 0, 1, 1, 1)], problem.containers[0]
    )


def test_the_weight_is_shared_by_the_area_that_touches() -> None:
    low = Item("low", 1, 1, 1, max_weight_on_top=2, rotations=(Rotation.WHD,))
    top = Item("top", 3, 1, 1, weight=6, rotations=(Rotation.WHD,))
    wide = Item("wide", 2, 1, 1, rotations=(Rotation.WHD,))
    problem = make_problem([low, top, wide], [Bin("bin", 9, 9, 9)])
    placed = [Placed(0, 0, 0, 0, 1, 1, 1), Placed(1, 0, 1, 0, 3, 1, 1)]

    assert not follows_rules(problem, placed, problem.containers[0])
    assert follows_rules(
        problem, [*placed, Placed(2, 1, 0, 0, 2, 1, 1)], problem.containers[0]
    )
