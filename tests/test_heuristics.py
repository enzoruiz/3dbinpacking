from fractions import Fraction
from random import Random

import pytest
import simple_spaces
from plan_checker import find_plan_problems

from py3dbp import UPRIGHT_ROTATIONS, Bin, Goal, Item, Rotation
from py3dbp._search import heuristics
from py3dbp._search.budget import Budget
from py3dbp._search.exact import follows_rules
from py3dbp._search.heuristics import build_plans, improve
from py3dbp._search.loading import Block, Loading, find_blocks
from py3dbp._search.problem import Load, Placed, make_problem


def make_random_problem(seed):
    """Return a small problem that mixes all the options."""
    random = Random(seed)
    has_weight = random.random() < 0.5
    has_stacking = random.random() < 0.4
    has_limits = random.random() < 0.4

    items = []
    for n in range(random.randint(1, 7)):
        options = {}
        if random.random() < 0.3:
            options["rotations"] = random.choice(
                [UPRIGHT_ROTATIONS, [Rotation.WHD], [Rotation.HWD, Rotation.WDH]]
            )
        if has_stacking and random.random() < 0.4:
            options["stackable"] = False
        if has_limits and random.random() < 0.6:
            options["max_weight_on_top"] = random.choice([0, 3, "7.5", 20])
        sides = [random.randint(2, 9) for _ in range(3)]
        item = Item(str(n), *sides, random.randint(0, 9), **options)
        items += [item] * random.choice([1, 1, 2, 5])

    bins = []
    for n in range(random.randint(1, 3)):
        limit = random.choice([None, 15, 30]) if has_weight else None
        sides = [random.randint(6, 16) for _ in range(3)]
        cost = random.choice([0, 1, "1.5", 3])
        bins += [Bin(str(n), *sides, limit, cost=cost)] * random.randint(1, 4)

    return make_problem(
        items,
        bins,
        random.choice([Goal.FEWEST_BINS, Goal.FEWEST_BINS, Goal.FILL_BIN]),
        random.choice([Fraction(0), Fraction(0), Fraction(3, 5), Fraction(1)]),
    )


def cut_bin(count, side, seed):
    """Return the items that a full bin gives after some random cuts."""
    random = Random(seed)
    pieces = [(side, side, side)]
    while len(pieces) < count:
        piece = pieces.pop(random.randrange(len(pieces)))
        axis = piece.index(max(piece))
        place = random.randint(1, piece[axis] - 1)
        for length in (place, piece[axis] - place):
            pieces.append((*piece[:axis], length, *piece[axis + 1 :]))
    return [Item(str(n), *piece) for n, piece in enumerate(pieces)]


@pytest.mark.parametrize("group", range(10))
def test_plans_are_valid_and_improve_never_gets_worse(group):
    for seed in range(group * 40, group * 40 + 40):
        problem = make_random_problem(seed)

        first = build_plans(problem, Budget(0))
        plan = build_plans(problem, Budget(20_000))
        better = improve(problem, plan, Budget(20_000), Random(seed))

        for result in (first, plan, better):
            assert find_plan_problems(problem, result) == [], seed
        assert first or not problem.boxes, seed
        assert problem.score(better) <= problem.score(plan) <= problem.score(first)


def test_same_input_gives_the_same_plan():
    for seed in range(20):
        plans = []
        for _ in range(2):
            problem = make_random_problem(seed)
            plan = build_plans(problem, Budget(10_000))
            plans.append((plan, improve(problem, plan, Budget(20_000), Random(3))))
        assert plans[0] == plans[1]


def test_improve_changes_a_bad_plan_and_stops_at_the_target():
    problem = make_problem([Item("cube", 5, 5, 5)] * 8, [Bin("bin", 10, 10, 10)] * 8)
    bad = tuple(Load(0, (Placed(0, 0, 0, 0, 1, 1, 1),)) for _ in range(8))

    # Without a limit of work: it only ends because it gets to the target.
    better = improve(problem, bad, Budget(float("inf")), Random(0), target=(0, 1))

    assert len(better) == 1
    assert find_plan_problems(problem, better) == []


def test_improve_can_start_without_a_plan():
    problem = make_problem([Item("cube", 5, 5, 5)] * 8, [Bin("bin", 10, 10, 10)])

    assert improve(problem, (), Budget(0), Random(0)) == ()
    plan = improve(problem, (), Budget(50_000), Random(0))
    assert problem.score(plan)[:2] == (0, 1)


def test_nothing_to_pack():
    problem = make_problem([Item("big", 5, 5, 5)], [Bin("small", 4, 4, 4)])

    assert build_plans(problem, Budget(1000)) == ()
    assert improve(problem, (), Budget(1000), Random(0)) == ()


def test_the_first_plan_exists_after_the_deadline():
    problem = make_problem([Item("cube", 5, 5, 5)] * 8, [Bin("bin", 10, 10, 10)])
    budget = Budget(float("inf"), deadline=0)

    plan = build_plans(problem, budget)

    assert problem.score(plan)[:2] == (0, 1)
    assert improve(problem, plan, budget, Random(0)) == plan


@pytest.mark.parametrize(
    ("side", "count", "bin_side"), [(3, 27, 10), (2, 125, 10), (5, 8, 10)]
)
def test_equal_cubes(side, count, bin_side):
    items = [Item("cube", side, side, side)] * (count + 1)
    problem = make_problem(items, [Bin("bin", bin_side, bin_side, bin_side)] * 3)

    first, second = build_plans(problem, Budget(0))

    assert sorted((len(first.placed), len(second.placed))) == [1, count]


def test_boxes_that_fill_a_bin_only_in_some_rotations():
    items = [Item("box", 2, 3, 5)] * 36
    problem = make_problem(items, [Bin("bin", 10, 12, 9)] * 2)

    plan = build_plans(problem, Budget(100_000))

    assert problem.score(plan)[:2] == (0, 1)


def test_pieces_cut_from_a_full_bin():
    found = 0
    for seed in range(5):
        problem = make_problem(cut_bin(9, 20, seed), [Bin("bin", 20, 20, 20)] * 9)
        plan = build_plans(problem, Budget(0))
        plan = improve(problem, plan, Budget(1_000_000), Random(0), target=(0, 1))
        assert find_plan_problems(problem, plan) == []
        found += len(plan) == 1

    assert found == 5


def test_the_cheapest_container_is_chosen():
    items = [Item("cube", 5, 5, 5)] * 8
    bins = [
        Bin("small", 5, 5, 5, cost=1),
        Bin("dear", 10, 10, 10, cost=9),
        Bin("huge", 30, 30, 30, cost=4),
        Bin("large", 20, 20, 20, cost=4),
    ]
    problem = make_problem(items, bins)

    plan = build_plans(problem, Budget(0))

    assert [problem.containers[load.container].size for load in plan] == [(4, 4, 4)]


def test_improve_moves_the_boxes_to_a_cheaper_container():
    items = [Item("cube", 5, 5, 5)] * 8
    problem = make_problem(
        items, [Bin("dear", 10, 10, 10, cost=9), Bin("cheap", 10, 10, 10, cost=2)]
    )
    placed = tuple(
        Placed(0, x, y, z, 1, 1, 1) for x in (0, 1) for y in (0, 1) for z in (0, 1)
    )

    plan = improve(problem, (Load(0, placed),), Budget(50_000), Random(0))

    assert [load.container for load in plan] == [1]


def test_most_volume_when_only_one_bin_can_be_used():
    items = [Item("cube", 5, 5, 5)] * 9
    bins = [Bin("small", 5, 5, 5, cost="0.1"), Bin("large", 10, 10, 10, cost=9)]
    problem = make_problem(items, bins, Goal.FILL_BIN)

    (load,) = build_plans(problem, Budget(0))

    assert len(load.placed) == 8


def test_too_heavy_boxes_go_to_different_containers():
    items = [Item("a", 2, 2, 2, 6), Item("b", 2, 2, 2, 5), Item("c", 2, 2, 2, 4)]
    problem = make_problem(items, [Bin("bin", 10, 10, 10, 10)] * 3)

    plan = build_plans(problem, Budget(100_000))

    assert problem.score(plan)[:2] == (0, 2)
    assert find_plan_problems(problem, plan) == []


def test_nothing_goes_above_a_box_that_is_not_stackable():
    items = [Item("fragile", 4, 4, 4, stackable=False)] * 2
    problem = make_problem(items, [Bin("bin", 4, 20, 4)] * 2)

    assert len(build_plans(problem, Budget(10_000))) == 2


def test_weight_on_top_counts_the_whole_stack():
    items = [Item("box", 4, 4, 4, 1, max_weight_on_top="2.5")] * 5
    problem = make_problem(items, [Bin("bin", 4, 40, 4)] * 2)

    plan = build_plans(problem, Budget(10_000))

    assert sorted(len(load.placed) for load in plan) == [2, 3]
    assert find_plan_problems(problem, plan) == []


def test_a_box_can_rest_on_a_box_that_is_not_in_a_corner_of_the_space():
    items = [Item("base", 4, 2, 4), Item("top", 4, 3, 4)]
    problem = make_problem(items, [Bin("bin", 12, 5, 12)], min_support=Fraction(1))
    loading = Loading(problem, 0)
    loading.place(Block(0, 4, 0, 4, 4, 2, 4))
    space = next(space for space in loading.spaces if space[1] == 2)
    block = Block(1, 0, 2, 0, 4, 3, 4)

    assert not loading.allows(block)
    assert (4, 4) in loading.look_at(space).find_spots(space, block)
    assert loading.allows(block._replace(x=4, z=4))


def test_nothing_goes_right_under_a_box_when_there_are_weight_limits():
    items = [Item("box", 2, 2, 2, 1, max_weight_on_top=9)] * 2
    problem = make_problem(items, [Bin("bin", 1000, 1000, 1000)])
    loading = Loading(problem, 0)
    loading.place(Block(0, 0, 1, 0, 1, 1, 1))

    assert not loading.allows(Block(0, 0, 0, 0, 1, 1, 1))
    assert loading.allows(Block(0, 1, 0, 0, 1, 1, 1))
    assert loading.allows(Block(0, 0, 2, 0, 1, 1, 1))


def test_spaces_are_the_same_as_in_the_simple_version():
    items = [Item(str(n), n, n, n) for n in range(1, 6)]
    problem = make_problem(items, [Bin("bin", 12, 12, 12)])
    for seed in range(100):
        random = Random(seed)
        smallest = 1 + seed % 3
        loading = Loading(problem, 0, (smallest,) * 3)
        spaces = [(0, 0, 0, 12, 12, 12)]
        for _ in range(8):
            assert sorted(loading.spaces) == sorted(spaces)
            if not spaces:
                break
            space = random.choice(loading.spaces)
            start = [random.randint(space[n], space[n + 3] - 1) for n in range(3)]
            size = [random.randint(1, space[n + 3] - start[n]) for n in range(3)]
            loading.place(Block(0, *start, *size))
            end = [a + b for a, b in zip(start, size, strict=True)]
            spaces = simple_spaces.cut(spaces, (*start, *end), smallest)


def test_a_load_becomes_blocks_and_the_same_load_again():
    problem = make_problem(
        [Item("cube", 5, 5, 5)] * 60, [Bin("bin", 20, 15, 25)], Goal.FILL_BIN
    )
    (load,) = build_plans(problem, Budget(0))

    blocks = find_blocks(problem, load)
    loading = Loading(problem, 0)
    for block in blocks:
        loading.place(block)

    assert len(blocks) == 1
    assert loading.spaces == []
    assert set(loading.to_load().placed) == set(load.placed)


def test_sizes_that_are_too_large_for_a_float():
    items = [Item("tiny", "1e-90", "1e-90", "1e-90", "1e-90")]
    items += [Item("huge", "1e90", "1e90", "1e90", "1e90")] * 3
    bins = [Bin("bin", "2e90", "2e90", "1e90", "9e90", cost="1e90")] * 2
    problem = make_problem(items, bins)

    plan = build_plans(problem, Budget(50_000))
    plan = improve(problem, plan, Budget(50_000), Random(0))

    assert problem.score(plan).unplaced_volume == 0
    assert find_plan_problems(problem, plan) == []


def test_every_rule_gives_valid_plans():
    for seed in range(15):
        problem = make_random_problem(seed)
        available = [container.count for container in problem.containers]
        for rule in heuristics.RULES:
            builder = heuristics._Builder(problem, Budget(float("inf")), Random(0))
            left = [box.count for box in problem.boxes]
            loadings = builder.build(left, rule, available, problem.max_containers)
            plan = tuple(loading.to_load() for loading in loadings)
            assert find_plan_problems(problem, plan) == [], (seed, rule)


def test_what_a_loading_allows_is_what_the_rules_say():
    """One more box on top, compared with the complete check of the exact search."""
    answers = {True: 0, False: 0}
    for seed in range(60):
        random = Random(seed)
        items = [
            Item(str(n), w, 1, d, n + 1, max_weight_on_top=random.choice((None, 3, 7)))
            for n, (w, d) in enumerate(((1, 1), (2, 1), (2, 2), (3, 1)))
        ]
        problem = make_problem(
            items, [Bin("bin", 4, 9, 4)], min_support=Fraction(random.choice((0, 2)), 3)
        )
        loading = Loading(problem, 0)
        for _ in range(25):
            number = random.randrange(len(problem.boxes))
            size = random.choice(problem.boxes[number].sizes)
            if size[1] != 1:
                continue
            x, z = random.randint(0, 4 - size[0]), random.randint(0, 4 - size[2])
            placed = loading.to_load().placed
            below = [
                p.y + p.height
                for p in placed
                if p.x < x + size[0] and p.x + p.width > x
                if p.z < z + size[2] and p.z + p.depth > z
            ]
            block = Block(number, x, max(below, default=0), z, *size)
            if block.y + 1 > 9:
                continue
            allowed = follows_rules(
                problem, [*placed, Placed(*block[:7])], problem.containers[0]
            )
            assert loading.allows(block) == allowed
            answers[allowed] += 1
            if allowed:
                loading.place(block)

    assert min(answers.values()) > 100


def test_the_first_plan_is_fast_with_physical_rules():
    """It has no limit of work, so what it does for each box has to be little."""
    random = Random(7)
    items = [
        Item(
            str(n),
            *(random.randint(10, 60) for _ in range(3)),
            random.randint(1, 30),
            max_weight_on_top=random.choice((None, 20, 100)),
            stackable=random.random() > 0.1,
        )
        for n in range(200)
    ]
    bins = [Bin(str(n), 150 + 10 * n, 200, 150 + 5 * n) for n in range(5)]
    problem = make_problem(items, bins, min_support=Fraction(4, 5))

    builder = heuristics._Builder(problem, Budget(float("inf")), Random(0))
    left = [box.count for box in problem.boxes]
    builder.build(left, heuristics.RULES[0], [1] * 5, 5)

    assert builder.spent < 2_000_000
