import random
import tracemalloc
from fractions import Fraction
from time import perf_counter

import pytest
from brute_force import make_random_case, solve

from py3dbp._search.bounds import Bounds, get_bounds
from py3dbp._search.problem import Problem, make_problem
from py3dbp.models import Bin, Goal, Item


def get_answer(
    problem: Problem, items: list[Item], bins: list[Bin], goal: Goal, support: Fraction
) -> dict[int, int]:
    """Return the lowest cost for each volume, in the units of the problem."""
    answer = solve(items, bins, goal, support)
    return {
        int(volume / problem.length_unit**3): int(cost / problem.cost_unit)
        for volume, cost in answer.items()
    }


def get_lowest_cost(answer: dict[int, int], volume: int) -> int:
    return min(cost for placed, cost in answer.items() if placed >= volume)


@pytest.mark.parametrize("with_rules", [False, True])
@pytest.mark.parametrize("seed", range(15))
def test_bounds_never_exclude_a_possible_plan(seed: int, with_rules: bool) -> None:
    rng = random.Random(seed)
    for _ in range(20):
        case = make_random_case(rng, with_rules)
        problem = make_problem(*case)
        answer = get_answer(problem, *case)

        for volume in answer:
            bounds = get_bounds(problem, volume)
            assert bounds.volume >= max(answer), case
            assert bounds.cost <= get_lowest_cost(answer, volume), case


def bound(items: list[Item], bins: list[Bin], goal: Goal = Goal.FEWEST_BINS) -> Bounds:
    problem = make_problem(items, bins, goal)
    return get_bounds(problem, problem.volume)


def test_the_room_that_no_side_can_use_does_not_count() -> None:
    # Sides of 4 use only 8 of 10, so a bin holds 8 cubes and not 15.
    cubes = [Item("cube", 4, 4, 4)] * 9

    assert bound(cubes, [Bin("bin", 10, 10, 10)]).volume == 8
    assert bound(cubes, [Bin("bin", 10, 10, 10)] * 3).cost == 2


def test_the_weight_limits_the_volume_and_the_cost() -> None:
    items = [Item("cube", 1, 1, 1, weight=5)] * 6

    assert bound(items, [Bin("bin", 9, 9, 9, 10)]).volume == 2
    assert bound(items, [Bin("bin", 9, 9, 9, 10)] * 9).cost == 3


def test_boxes_that_cannot_be_together_need_their_own_bin() -> None:
    items = [Item("large", 6, 6, 6)] * 4

    assert bound(items, [Bin("bin", 10, 10, 10)] * 9).cost == 4


def test_boxes_too_heavy_to_be_together_need_their_own_bin() -> None:
    items = [Item("heavy", 1, 1, 1, weight=6)] * 5

    assert bound(items, [Bin("bin", 9, 9, 9, 10)] * 9).cost == 5


def test_a_box_needs_a_bin_that_holds_it() -> None:
    bins = [Bin("small", 2, 2, 2), Bin("long", 9, 2, 1, cost=7)]

    assert bound([Item("rod", 9, 1, 1), Item("cube", 1, 1, 1)], bins).cost == 7


def test_the_cheapest_volume_is_rounded_up() -> None:
    bins = [Bin("small", 2, 2, 2, cost=2)] * 9 + [Bin("large", 4, 4, 4, cost=11)]
    items = [Item("cube", 1, 1, 1)] * 65

    # The large one is cheaper per volume, and then a part of a small one.
    assert bound(items, bins).cost == 12


def test_unlimited_and_free_bins() -> None:
    items = [Item("cube", 1, 1, 1, weight=5)] * 6

    assert bound(items, [Bin("a", 9, 9, 9, 5, cost=3), Bin("b", 9, 9, 9)]).cost == 1
    assert bound(items, [Bin("a", 9, 9, 9, 5), Bin("b", 9, 9, 9, cost=0)]).cost == 0


def test_fill_bin_uses_one_bin_that_is_large_enough() -> None:
    items = [Item("cube", 1, 1, 1)] * 20
    bins = [Bin("small", 2, 2, 2), Bin("large", 3, 3, 3, cost=5)]

    assert bound(items, bins, Goal.FILL_BIN) == (20, 5)
    problem = make_problem(items, bins, Goal.FILL_BIN)
    assert get_bounds(problem, 8).cost == 1


def test_nothing_to_pack() -> None:
    assert bound([], []) == (0, 0)
    assert bound([Item("large", 9, 9, 9)], [Bin("small", 1, 1, 1)]) == (0, 0)


@pytest.mark.parametrize("longest", [60, 100_000, 10**12])
def test_many_items_are_fast(longest: int) -> None:
    rng = random.Random(1)
    items = [
        Item(
            f"item-{n}",
            *(rng.randint(longest // 6, longest // 2) for _ in range(3)),
            weight=rng.randint(1, 50),
        )
        for n in range(200)
    ]
    bins = [Bin("a", *[longest] * 3, 500), Bin("b", *[longest * 2] * 3, 900, cost=3)]
    problem = make_problem(items, bins * 20)

    start = perf_counter()
    get_bounds(problem, problem.volume)

    assert perf_counter() - start < 0.5  # about 0.03 s, with room for a busy machine


@pytest.mark.parametrize("longest", [200_000, 10**12, 10**60])
def test_large_numbers_do_not_need_much_memory(longest: int) -> None:
    items = [Item(f"item-{n}", longest - n, n + 1, 7, weight=n) for n in range(300)]
    bins = [Bin("bin", longest, longest, longest, longest)] * 50
    problem = make_problem(items, bins)

    tracemalloc.start()
    try:
        get_bounds(problem, problem.volume)
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert most < 20_000_000


def test_trying_everything_does_not_need_much_memory() -> None:
    # Keeping all the groups of cells that these can take needed over 10 GB.
    sizes = [(1, 1, 3), (1, 2, 1), (4, 4, 4), (4, 2, 1), (1, 3, 3)]
    items = [Item(f"item-{n}", *size) for n, size in enumerate(sizes)]

    tracemalloc.start()
    try:
        answer = solve(items, [Bin("bin", 5, 5, 4)])
        _, most = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert max(answer) <= 100
    assert most < 20_000_000
