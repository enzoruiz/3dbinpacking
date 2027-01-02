"""What can be on top of what, and how many equal items can be in a stack."""

import random
from collections import Counter
from fractions import Fraction
from itertools import permutations

import pytest
from brute_force import (
    add_balance,
    add_doors,
    add_stacks,
    are_fixed_right,
    fill_a_bit,
    make_random_case,
    replace_values,
    solve,
)

from py3dbp import (
    Bin,
    Door,
    Goal,
    Item,
    PackedBin,
    Placement,
    Reason,
    Rotation,
    Shelf,
    Space,
    pack,
)
from py3dbp._search.loading import Block, Loading
from py3dbp._search.problem import Placed, make_problem
from py3dbp._search.rules import follows_rules
from py3dbp.checker import find_bin_problems


def cube(name, group=None, **options):
    return Item(name, 10, 10, 10, group=group, **options)


def box(height, width=10, **options):
    return Bin("bin", width, height, 10, **options)


def names(result):
    """Return the names of each bin, from the bottom up."""
    return [
        [p.item.name for p in sorted(packed.placements, key=lambda p: p.position[1])]
        for packed in result.bins
    ]


def put(*things, **options):
    """Return a bin of 40 x 60 x 10 with some items, each with its x and its y."""
    placements = [Placement(item, (x, y, 0)) for item, x, y in things]
    return PackedBin(box(60, 40, **options), placements)


# The model


def test_an_item_says_what_goes_on_top():
    plain = Item("a", 1, 1, 1)
    assert (plain.only_on_top, plain.max_stack) == (None, None)
    item = Item("a", 1, 1, 1, only_on_top="glass", max_stack=3)
    assert (item.only_on_top, item.max_stack) == (("glass",), 3)
    assert item == Item("a", 1, 1, 1, only_on_top=["glass"], max_stack=3)
    assert Item("a", 1, 1, 1, only_on_top=("b", "c")).only_on_top == ("b", "c")
    assert len({plain, item, Item("a", 1, 1, 1, max_stack=3)}) == 3
    with pytest.raises(TypeError):
        Item("a", 1, 1, 1, 0, None, True, None, None, None, None, None, ["glass"])


@pytest.mark.parametrize(
    ("options", "error", "message"),
    [
        (
            {"only_on_top": []},
            ValueError,
            "a: only_on_top needs one or more groups. "
            "If nothing can be on top, use stackable=False",
        ),
        (
            {"only_on_top": "b", "stackable": False},
            ValueError,
            "a: use only_on_top or stackable=False, but not both",
        ),
        (
            {"only_on_top": [1]},
            TypeError,
            "a: only_on_top must be text, got 1",
        ),
        ({"max_stack": 0}, ValueError, "a: max_stack must be 1 or more, got 0"),
        ({"max_stack": -2}, ValueError, "a: max_stack must be 1 or more, got -2"),
        (
            {"max_stack": 1.5},
            TypeError,
            "a: max_stack must be a whole number, got 1.5",
        ),
        (
            {"max_stack": True},
            TypeError,
            "a: max_stack must be a whole number, got True",
        ),
    ],
)
def test_the_mistakes_in_the_data(options, error, message):
    with pytest.raises(error) as raised:
        Item("a", 1, 1, 1, **options)
    assert str(raised.value) == message


def test_the_plain_values_have_the_rules():
    items = [cube("a", "x", only_on_top="x", max_stack=2), cube("b")]
    plain = pack(items, [box(20)], goal=Goal.FILL_BIN).to_dict()
    low, high = (p["item"] for p in plain["bins"][0]["placements"])
    assert (low["only_on_top"], low["max_stack"]) == (None, None)
    assert (high["only_on_top"], high["max_stack"]) == (["x"], 2)


# What can be on top


@pytest.mark.parametrize("is_first", [True, False])
@pytest.mark.parametrize("group", ["tools", None])
def test_only_some_groups_can_be_on_top(group, is_first):  # E1 and E2
    items = [cube("glass", "glass", only_on_top="glass"), cube("other", group)]
    result = pack(items if is_first else items[::-1], [box(20)])
    assert names(result) == [["other", "glass"]]
    assert result.is_optimal


def test_two_items_that_accept_only_their_own_group():  # E3
    items = [
        cube("glass", "glass", only_on_top="glass"),
        cube("tool", "tools", only_on_top="tools"),
    ]
    result = pack(items, [box(20)])
    assert len(result.unplaced) == 1
    assert list(result.unplaced_reasons.values()) == [Reason.NO_ROOM]


def test_several_groups_can_be_on_top():
    items = [
        cube("low", only_on_top=["x", "y"]),
        cube("middle", "x", only_on_top="y"),
        cube("high", "y", only_on_top="z"),
    ]
    for order in (items, items[::-1]):
        assert names(pack(order, [box(30)])) == [["low", "middle", "high"]]


def test_a_gap_changes_nothing_and_a_shelf_ends_it():
    glass = cube("glass", "glass", only_on_top="glass")
    message = "tool at (5, 40, 0) is above glass at (0, 0, 0), which accepts only"
    tool = cube("tool", "tools")
    assert find_bin_problems(put((glass, 0, 0), (tool, 5, 40))) == [
        f"{message} 'glass' on top"
    ]
    assert find_bin_problems(put((glass, 0, 0), (tool, 10, 40))) == []
    assert find_bin_problems(put((tool, 5, 0), (glass, 0, 40))) == []
    shelves = [Shelf(30, 1)]
    assert find_bin_problems(put((glass, 0, 0), (tool, 5, 40), shelves=shelves)) == []
    both = cube("glass", only_on_top=["glass", "cups"])
    assert find_bin_problems(put((both, 0, 0), (cube("tool"), 5, 40))) == [
        f"{message} 'glass' and 'cups' on top"
    ]


# Stacks


def test_a_stack_has_a_limit():  # E4
    result = pack([cube("a", max_stack=2)] * 3, [box(30)])
    assert names(result) == [["a", "a"]]
    assert list(result.unplaced_reasons.values()) == [Reason.NO_ROOM]


def test_two_stacks_are_better_than_a_high_one():  # E5
    result = pack([cube("a", max_stack=2)] * 3, [box(30, 20)])
    assert result.is_complete
    assert result.is_optimal


def test_a_shelf_ends_a_stack():  # E6
    result = pack([cube("a", max_stack=2)] * 4, [box(41, shelves=[Shelf(20, 1)])])
    heights = [p.position[1] for p in result.bins[0].placements]
    assert heights == [0, 10, 21, 31]


def test_others_in_between_do_not_end_a_stack():  # E7
    result = pack([cube("a", max_stack=2)] * 3 + [cube("b")], [box(40)])
    assert [item.name for item in result.unplaced] == ["a"]


def test_equal_items_with_another_name_are_another_stack():
    items = [cube(name, max_stack=2) for name in "aabb"]
    assert pack(items, [box(40)]).is_complete


def test_the_lowest_limit_of_a_stack_counts():
    items = [cube("a", max_stack=3), cube("a", max_stack=2), cube("a")]
    assert len(pack(items, [box(30)]).unplaced) == 1
    items[1] = cube("a", max_stack=3)
    assert pack(items, [box(30)]).is_complete


def test_the_limit_can_be_in_any_part_of_the_stack():
    three = [(0, 0), (5, 10), (12, 20)]
    for limited in range(3):
        items = [cube("a", max_stack=2 if n == limited else None) for n in range(3)]
        packed = put(*((item, *at) for item, at in zip(items, three, strict=True)))
        x, y = three[limited]
        assert find_bin_problems(packed) == [
            f"a at ({x}, {y}, 0) is in a stack of 3, more than its max_stack of 2"
        ]


def test_a_limit_is_only_for_the_stacks_that_have_it():
    # The one with the limit is beside a stack of three, with only one of them under it.
    low, side = cube("a"), cube("a", max_stack=2)
    wide = Item("a", 20, 10, 10)
    packed = put((wide, 0, 0), (low, 0, 10), (low, 0, 20), (side, 10, 10))
    assert find_bin_problems(packed) == []
    packed = put((wide, 0, 0), (low, 0, 10), (low, 5, 20), (side, 10, 10))
    assert find_bin_problems(packed) == [
        "a at (10, 10, 0) is in a stack of 3, more than its max_stack of 2"
    ]


def test_a_stack_is_not_always_a_column():
    three = [(0, 0), (5, 10), (12, 20)]
    for limit, is_right in ((3, True), (2, False)):
        item = cube("a", max_stack=limit)
        assert (
            find_bin_problems(put(*((item, *at) for at in three))) == []
        ) == is_right

        # The search: the second one goes between the other two, or under them.
        problem = make_problem([item] * 3 + [Item("unit", 1, 1, 1)], [box(30, 22)])
        places = [Placed(0, x, y, 0, 10, 10, 10) for x, y in three]
        assert follows_rules(problem, places, problem.containers[0]) == is_right
        for order in ((0, 1, 2), (2, 1, 0), (0, 2, 1), (1, 2, 0)):
            loading = Loading(problem, 0)
            for n in order[:2]:
                assert loading.allows(Block(*places[n]))
                loading.place(Block(*places[n]))
            assert loading.allows(Block(*places[order[2]])) == is_right


# What is fixed


def test_the_fixed_items_follow_the_rules_between_them():
    glass = cube("glass", "glass", only_on_top="glass")
    fixed = [Placement(glass, (0, 0, 0)), Placement(cube("tool"), (0, 10, 0))]
    with pytest.raises(ValueError) as raised:
        box(30, fixed=fixed)
    assert str(raised.value) == (
        "bin: tool at (0, 10, 0) is above glass at (0, 0, 0), "
        "which accepts only 'glass' on top"
    )

    a = cube("a", max_stack=2)
    fixed = [Placement(a, (x, y, 0)) for x, y in ((0, 0), (5, 10), (12, 20))]
    with pytest.raises(ValueError, match="in a stack of 3, more than its max_stack"):
        box(30, 30, fixed=fixed)
    assert box(30, 30, fixed=fixed[:2]).fixed == tuple(fixed[:2])


def test_the_new_items_follow_the_rules_of_the_fixed_ones():
    glass = cube("glass", "glass", only_on_top="glass")
    under = box(20, fixed=[Placement(glass, (0, 0, 0))])
    over = box(20, fixed=[Placement(cube("tool"), (0, 10, 0))])
    assert pack([glass], [under]).is_complete
    assert not pack([cube("tool")], [under]).is_complete
    assert pack([cube("tool")], [over]).is_complete
    assert not pack([glass], [over]).is_complete

    a = cube("a", max_stack=2)
    two = [Placement(a, (0, 0, 0)), Placement(cube("a"), (0, 20, 0))]
    assert not pack([cube("a")], [box(40, fixed=two)]).is_complete
    assert pack([cube("b")] * 2, [box(40, fixed=two)]).is_complete


# The search and the complete check


def test_what_a_loading_allows_is_what_the_rules_say():
    """One more box anywhere, also under others, compared with the complete check."""
    answers = Counter()
    for seed in range(120):
        rng = random.Random(seed)
        items = [
            Item(
                rng.choice("aab"),
                *(rng.randint(1, 3), 1, 1, n),
                group=rng.choice(("x", "y", None)),
                only_on_top=rng.choice((None, None, None, "x", ("x", "y"))),
                max_stack=rng.choice((None, 2, 3, 4)),
            )
            for n in range(6)
        ]
        bin = Bin("bin", 6, 9, 1, shelves=[Shelf(6, 1)] if seed % 3 == 0 else ())
        problem = make_problem(items, [bin])
        container = problem.containers[0]
        loading = Loading(problem, 0)
        for _ in range(40):
            number = rng.randrange(len(problem.boxes))
            size = rng.choice(problem.boxes[number].sizes)
            if size[1] != 1:
                continue
            x, y = rng.randint(0, 6 - size[0]), rng.randint(0, 8)
            if y == 6 and bin.shelves:
                continue
            placed = loading.to_load().placed
            if any(
                p.y == y and p.x < x + size[0] and p.x + p.width > x for p in placed
            ):
                continue
            new = Placed(number, x, y, 0, *size)
            allowed = follows_rules(problem, [*placed, new], container)
            assert loading.allows(Block(*new)) == allowed, seed
            answers[allowed] += 1
            if allowed:
                loading.place(Block(*new))
    assert min(answers[True], answers[False]) > 500


# Against brute force


def make_flat_case(rng):
    """Return a case with one unit of depth, where more items can be tried."""
    bin = Bin("bin-0", rng.randint(2, 4), rng.randint(3, 5), 1)
    items = [
        Item(
            f"item-{n}",
            *(rng.randint(1, 2), rng.choice((1, 1, 1, 2)), 1),
            weight=rng.randint(0, 2),
            rotations=Rotation.WHD,
            stackable=rng.random() < 0.95,
        )
        for n in range(rng.randint(3, 4))
    ]
    support = Fraction(rng.choice((0, 0, 1, 2)), 2)
    return items, [bin], rng.choice(tuple(Goal)), support


def make_case(seed):
    rng = random.Random(seed)
    is_flat = rng.random() < 0.6
    if is_flat:
        items, bins, goal, support = make_flat_case(rng)
    else:
        items, bins, goal, support = make_random_case(rng, True)
    if rng.random() < 0.5:
        with_shelves = rng.random() < 0.5
        bins = [fill_a_bit(rng, bin, not is_flat, with_shelves) for bin in bins]
    items, bins = add_stacks(rng, items, bins)
    if rng.random() < 0.25:
        items = [replace_values(i, priority=rng.choice((1, 2, None))) for i in items]
    if rng.random() < 0.25:
        items, bins = add_doors(rng, items, bins)
    elif rng.random() < 0.15:
        bins = add_balance(rng, bins)
    groups = {
        "apart": rng.choice(((), (), (), (("x", "y"),))),
        "together": rng.choice(((), (), (), ("x",))),
    }
    homes = sum(any(p.item.group == "x" for p in bin.fixed) for bin in bins)
    if homes > 1:
        groups["together"] = ()
    return items, bins, goal, support, groups


def check_case(case, label=None):
    """Check one case, and return if it is the best one and if it is proved.

    Brute force only looks at whole positions, so it can lose when there is a balance
    or axles, or when an item needs half of its base on others.
    """
    items, bins, goal, support, groups = case
    result = pack(items, bins, goal=goal, min_support=float(support), **groups)
    assert result.check() == [], label
    levels = sorted({item.priority or 99 for item in items})

    def measure(placed):
        return tuple(
            sum(int(i.volume) for i in placed if (i.priority or 99) == level)
            for level in levels
        )

    costs = solve(items, bins, goal, support, **groups, measure=measure)
    best = max(costs), costs[max(costs)]
    placed = [p.item for packed in result.bins for p in packed.placements]
    got = measure(placed), result.cost
    if all(bin.balance is None and not bin.axles for bin in bins):
        assert got[0] <= best[0], label
        assert costs[got[0]] <= result.cost, label
    assert result.volume_bound >= max(map(sum, costs)), label
    assert result.cost_bound <= costs.get(got[0], result.cost), label
    is_best = (got[0], -got[1]) >= (best[0], -best[1])
    if result.is_optimal:
        assert is_best, label
    return is_best, result.is_optimal


@pytest.mark.parametrize("start", range(5))
def test_it_agrees_with_brute_force(start):
    found = Counter()
    for seed in range(start * 50, start * 50 + 50):
        best, proved = check_case(make_case(seed), seed)
        found["best"] += best
        found["proved"] += proved
    assert found["best"] >= 48
    assert found["proved"] >= 25


def test_the_fixed_items_agree_with_brute_force():
    found = Counter()
    for seed in range(400):
        rng = random.Random(seed)
        bin = Bin("bin", 4, 6, 1)
        fixed = []
        for _ in range(8):
            item = Item(
                rng.choice("aab"),
                *(rng.randint(1, 2), 1, 1),
                group=rng.choice(("x", None)),
                only_on_top=rng.choice((None, None, None, None, "x")),
                max_stack=rng.choice((None, 2, 3)),
            )
            new = Placement(item, (rng.randint(0, 2), rng.randint(0, 5), 0))
            shelves = [Shelf(3, 1)] if seed % 3 == 0 else []
            wanted = replace_values(bin, fixed=(*fixed, new), shelves=tuple(shelves))
            try:
                Bin("bin", 4, 6, 1, fixed=[*fixed, new], shelves=shelves)
            except ValueError as error:
                if "overlaps" in str(error):
                    continue
                assert not are_fixed_right(wanted), seed
                found["wrong"] += 1
            else:
                assert are_fixed_right(wanted), seed
                found["right"] += 1
                fixed.append(new)
    assert min(found["right"], found["wrong"]) > 300


@pytest.mark.parametrize("door", [None, Door.FRONT])
def test_a_large_order_follows_the_rules(door):
    rng = random.Random(5)
    items = []
    for n in range(60):
        group = rng.choice(("books", "glass", "tools", None))
        items.append(
            Item(
                f"item-{n % 12}",
                *(rng.randint(15, 45) for _ in range(3)),
                rng.randint(1, 9),
                group=group,
                only_on_top=group if group in ("books", "glass") else None,
                max_stack=rng.choice((None, 2)),
                stop=rng.randint(1, 3) if door else None,
            )
        )
    zone = Space((80, 0, 0), (20, 100, 20))
    bins = [Bin("bin", 100, 100, 100, door=door, blocked=[zone])] * 6
    result = pack(items, bins, min_support=0.7, even_weight=True)
    assert result.is_complete
    assert result.check() == []


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_a_small_item_goes_under_larger_ones(order):
    whd = Rotation.WHD
    items = [
        Item("small", 10, 10, 10, rotations=whd),
        Item("mid", 10, 10, 20, rotations=whd, only_on_top=("x", "y")),
        Item("big", 10, 20, 20, rotations=whd, group="y", only_on_top="y"),
    ]
    result = pack([items[n] for n in order], [Bin("b", 10, 40, 20)])
    assert result.unplaced == ()


@pytest.mark.parametrize("glass_first", [True, False])
def test_a_group_that_goes_together_can_go_on_top_of_the_rest(glass_first):
    glass = Item("glass", 10, 10, 10, group="glass", only_on_top="glass")
    tool = Item("tool", 10, 10, 10)
    items = [glass, tool] if glass_first else [tool, glass]
    result = pack(items, [Bin("b", 10, 20, 10)], together=["glass"])
    assert result.unplaced == ()
