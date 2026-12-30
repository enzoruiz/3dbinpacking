"""The door of a bin and the stops of the route: the order to load the items."""

import json
import random
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations
from math import inf
from time import process_time

import pytest
from brute_force import (
    add_doors,
    can_load,
    fill_a_bit,
    get_cells,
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
    find_bin_problems,
    pack,
)
from py3dbp._search.bounds import get_bounds
from py3dbp._search.budget import Budget
from py3dbp._search.doors import Doorway, find_order, share_stops, turn
from py3dbp._search.exact import search
from py3dbp._search.loading import Block, Loading
from py3dbp._search.problem import make_problem


def cube(name, stop=None, side=10, **options):
    return Item(name, side, side, side, stop=stop, **options)


def block(name, size, position, stop=None, **options):
    """Return an item that does not turn, in its place."""
    item = Item(name, *size, rotations=Rotation.WHD, stop=stop, **options)
    return Placement(item, position)


def find(result):
    """Return the name and the place of each item, in the order to load them."""
    return [
        (p.item.name, tuple(map(float, p.position)))
        for packed in result.bins
        for p in packed.placements
    ]


# The data


def test_the_door_and_the_stop_are_optional():
    assert Bin("bin", 1, 1, 1).door is None
    assert Item("a", 1, 1, 1).stop is None
    assert [door.value for door in Door] == ["front", "left", "right"]
    assert Bin("bin", 1, 1, 1, door=Door.LEFT).door is Door.LEFT
    assert Item("a", 1, 1, 1, stop=3).stop == 3
    assert Item("a", 1, 1, 1, stop=3) != Item("a", 1, 1, 1, stop=2)
    with pytest.raises(TypeError):
        Bin("bin", 1, 1, 1, None, Door.LEFT)
    with pytest.raises(TypeError):
        Item("a", 1, 1, 1, 0, 3)


@pytest.mark.parametrize("door", ["front", 1, True])
def test_a_door_that_is_not_a_door(door):
    with pytest.raises(TypeError, match=f"^truck: door must be a Door, got {door!r}$"):
        Bin("truck", 1, 1, 1, door=door)


@pytest.mark.parametrize("stop", [True, 2.5, 2.0, "2"])
def test_a_stop_that_is_not_a_whole_number(stop):
    with pytest.raises(
        TypeError, match=f"^sofa: stop must be a whole number, got {stop!r}$"
    ):
        Item("sofa", 1, 1, 1, stop=stop)


@pytest.mark.parametrize("stop", [0, -1])
def test_a_stop_under_1(stop):
    with pytest.raises(ValueError, match=f"^sofa: stop must be 1 or more, got {stop}$"):
        Item("sofa", 1, 1, 1, stop=stop)


def test_a_stop_that_was_forgotten():
    truck = Bin("truck", 9, 9, 9, door=Door.FRONT)
    message = r"^pack\(\): sofa has a stop and lamp does not$"
    with pytest.raises(ValueError, match=message):
        pack([cube("sofa", 1), cube("lamp"), cube("other")], [truck])
    with pytest.raises(ValueError, match=message):
        pack([cube("lamp"), cube("sofa", 1)], [truck])


def test_stops_and_a_bin_without_a_door():
    bins = [Bin("truck", 9, 9, 9, door=Door.FRONT), Bin("box", 9, 9, 9)]
    message = r"^pack\(\): the items have a stop, so box needs a door$"
    with pytest.raises(ValueError, match=message):
        pack([cube("sofa", 1)], bins)
    assert pack([cube("sofa", side=9)] * 2, bins).is_complete


def test_a_fixed_item_with_a_stop():
    message = "^truck: sofa is fixed, so it cannot have a stop$"
    with pytest.raises(ValueError, match=message):
        Bin("truck", 9, 9, 9, fixed=[block("sofa", (1, 1, 1), (0, 0, 0), 1)])


def test_to_dict_has_the_door_and_the_stops():
    truck = Bin("truck", 10, 10, 10, door=Door.RIGHT)
    plain = pack([cube("a", 2), cube("b", 1)], [truck]).to_dict()
    assert plain["bins"][0]["door"] == "right"
    assert plain["bins"][0]["placements"][0]["item"]["stop"] == 2
    assert plain["unplaced"][0]["stop"] == 1
    assert json.loads(json.dumps(plain)) == plain
    plain = PackedBin(Bin("box", 1, 1, 1), ()).to_dict()
    assert plain["door"] is None


# The examples of the issue #87


def test_e1_the_last_stop_goes_to_the_back():
    truck = Bin("truck", 10, 10, 20, door=Door.FRONT)
    result = pack([cube("first", 1), cube("last", 2)], [truck])
    assert find(result) == [("last", (0, 0, 0)), ("first", (0, 0, 10))]
    assert result.is_optimal


@pytest.mark.parametrize(
    ("door", "last", "first"), [(Door.LEFT, 10, 0), (Door.RIGHT, 0, 10)]
)
def test_e2_a_door_on_a_side(door, last, first):
    truck = Bin("truck", 20, 10, 10, door=door)
    result = pack([cube("first", 1), cube("last", 2)], [truck])
    assert find(result) == [("last", (last, 0, 0)), ("first", (first, 0, 0))]


@pytest.mark.parametrize("door", Door)
def test_e3_the_first_stop_goes_on_top(door):
    truck = Bin("truck", 10, 20, 10, door=door)
    result = pack([cube("first", 1), cube("last", 2)], [truck])
    assert find(result) == [("last", (0, 0, 0)), ("first", (0, 10, 0))]


@pytest.mark.parametrize("door", Door)
def test_e4_a_fragile_item_of_the_last_stop(door):
    truck = Bin("truck", 10, 20, 10, door=door)
    first, last = cube("first", 1), cube("last", 2, stackable=False)
    result = pack([first, last], [truck])
    assert len(result.unplaced) == 1
    assert list(result.unplaced_reasons.values()) == [Reason.NO_ROOM]

    result = pack([cube("first"), cube("last", stackable=False)], [truck])
    assert find(result) == [("first", (0, 0, 0)), ("last", (0, 10, 0))]


@pytest.mark.parametrize(
    ("door", "size", "near", "far"),
    [
        (Door.FRONT, (10, 10, 20), (0, 0, 10), (0, 0, 0)),
        (Door.RIGHT, (20, 10, 10), (10, 0, 0), (0, 0, 0)),
        (Door.LEFT, (20, 10, 10), (0, 0, 0), (10, 0, 0)),
    ],
)
def test_e5_and_e6_what_closes_the_way(door, size, near, far):
    fixed = block("fixed", (10, 10, 10), near)
    truck = Bin("truck", *size, door=door, fixed=[fixed])
    result = pack([cube("new")], [truck])
    assert result.unplaced_reasons == {cube("new"): Reason.DOES_NOT_FIT}
    assert result.is_optimal
    # The room is there, but there is no way to it.
    assert result.given_bins == (truck,)
    assert [s.position for s in PackedBin(truck, ()).empty_spaces()] == [far]

    zone = Space(near, (10, 10, 10))
    result = pack([cube("new")], [Bin("truck", *size, door=door, blocked=[zone])])
    assert find(result) == [("new", far)]


E7 = {
    "C": ((2, 5, 1), (0, 0, 6)),
    "T": ((1, 10, 1), (1, 0, 5)),
    "F": ((1, 1, 10), (0, 5, 0)),
    "B": ((2, 1, 1), (0, 6, 0)),
}


def test_e7_a_packing_that_nobody_can_load():
    items = [block(name, *place) for name, place in E7.items()]
    box = Bin("box", 2, 10, 10)
    assert find_bin_problems(PackedBin(box, items)) == []

    truck = Bin("truck", 2, 10, 10, door=Door.FRONT)
    for order in permutations(items):
        assert find_bin_problems(PackedBin(truck, order))
    # Any three of them can be loaded, so it is not a problem of two items.
    for left_out in items:
        assert any(
            not find_bin_problems(PackedBin(truck, order))
            for order in permutations(p for p in items if p is not left_out)
        )


# The rules of the plan


def test_a_fixed_item_leaves_the_rest_of_the_way_free():
    fixed = block("fixed", (10, 10, 10), (0, 0, 10))
    truck = Bin("truck", 20, 10, 20, door=Door.FRONT, fixed=[fixed])
    result = pack([cube("new")] * 3, [truck])
    assert sorted(find(result)) == [("new", (10, 0, 0)), ("new", (10, 0, 10))]
    assert result.is_optimal


def test_nothing_rests_on_the_room_that_a_fixed_item_closes():
    # Behind the fixed one there is nothing to hold a second floor.
    fixed = block("fixed", (10, 10, 10), (0, 0, 10))
    truck = Bin("truck", 10, 20, 20, door=Door.FRONT, fixed=[fixed])
    result = pack([cube("new")] * 2, [truck], min_support=1)
    assert find(result) == [("new", (0, 10, 10))]


def test_a_fragile_item_can_go_behind_a_fixed_one_only_if_there_is_a_way():
    fixed = block("fixed", (10, 10, 10), (0, 10, 10))
    truck = Bin("truck", 10, 20, 20, door=Door.FRONT, fixed=[fixed])
    result = pack([cube("new")] * 3, [truck])
    assert find(result) == [("new", (0, 0, 0)), ("new", (0, 0, 10))]


def test_shelves_do_not_close_the_way():
    shelf = Shelf(10, 1)
    truck = Bin("truck", 10, 21, 20, door=Door.FRONT, shelves=[shelf])
    result = pack([cube("first", 1), cube("last", 2)] * 2, [truck])
    assert result.is_complete
    assert [name for name, _ in find(result)] == ["last", "last", "first", "first"]


def test_without_stops_all_the_items_go_out_together():
    truck = Bin("truck", 20, 20, 20, door=Door.FRONT)
    without = pack([cube("a")] * 8, [truck])
    equal = pack([cube("a", 1)] * 8, [truck])
    assert without.is_complete
    assert find(without) == find(equal)
    # From the back to the door, then from the bottom up.
    assert [(z, y, x) for _, (x, y, z) in find(without)] == sorted(
        (z, y, x) for x in (0, 10) for y in (0, 10) for z in (0, 10)
    )


def test_items_of_the_same_size_are_exchanged_to_follow_the_stops():
    # The only packing of these boxes has a place for each stop.
    truck = Bin("truck", 10, 10, 60, door=Door.FRONT)
    items = [cube(f"{stop}", stop) for stop in (2, 6, 1, 4, 3, 5)]
    result = pack(items, [truck])
    assert [name for name, _ in find(result)] == ["6", "5", "4", "3", "2", "1"]
    assert result.is_optimal


def test_each_bin_has_its_own_door():
    bins = [
        Bin("front", 10, 10, 20, door=Door.FRONT),
        Bin("left", 20, 10, 10, door=Door.LEFT),
        Bin("right", 20, 10, 10, door=Door.RIGHT),
    ]
    result = pack([cube("first", 1), cube("last", 2)] * 3, bins)
    assert result.is_complete
    assert result.bins_used == 3


def test_bins_that_differ_only_in_the_door():
    fixed = block("fixed", (10, 10, 10), (10, 0, 0))
    bins = [
        Bin("bin", 20, 10, 10, door=door, fixed=[fixed])
        for door in (Door.RIGHT, Door.LEFT)
    ]
    result = pack([cube("new")], bins)
    assert [packed.bin.door for packed in result.bins] == [Door.LEFT]


# The parts of the search


def make_long_boxes(rng):
    """Return some boxes that do not overlap, long enough to make a circle."""
    size = (3, 4, 6)
    regions = []
    for _ in range(12):
        sides = [1, 1, 1]
        axis = rng.randrange(3)
        sides[axis] = rng.randint(2, size[axis])
        sides[rng.randrange(3)] += 1
        sides = [min(pair) for pair in zip(sides, size, strict=True)]
        low = [rng.randint(0, b - a) for a, b in zip(sides, size, strict=True)]
        new = (*low, *(a + b for a, b in zip(low, sides, strict=True)))
        if not any(
            all(new[n] < o[n + 3] and o[n] < new[n + 3] for n in range(3))
            for o in regions
        ):
            regions.append(new)
    return size, regions[:6]


def make_circle(rng, door):
    """Return the boxes of E7 for a door, and some times one of them is missing."""
    regions = [
        (x, y, z, x + width, y + height, z + depth)
        for (width, height, depth), (x, y, z) in E7.values()
    ]
    if rng.random() < 0.5:
        regions.pop(rng.randrange(4))
    if door is Door.FRONT:
        return (2, 10, 10), regions
    if door is Door.RIGHT:
        return (10, 10, 2), [(c, b, a, f, e, d) for a, b, c, d, e, f in regions]
    return (10, 10, 2), [(10 - f, b, a, 10 - c, e, d) for a, b, c, d, e, f in regions]


@pytest.mark.parametrize("door", Door)
def test_every_way_to_find_an_order_agrees_with_trying_all(door):
    rng = random.Random(door.value)
    found = Counter()
    for _ in range(400):
        is_circle = rng.random() < 0.2
        size, regions = make_circle(rng, door) if is_circle else make_long_boxes(rng)
        last = rng.choice((1, 1, 2))
        stops = [rng.randint(1, last) for _ in regions]
        placements = [
            block("a", [b - a for a, b in zip(r[:3], r[3:], strict=True)], r[:3], stop)
            for r, stop in zip(regions, stops, strict=True)
        ]
        bin = Bin("bin", *size, door=door)
        items = [p.item for p in placements]
        expected = can_load(items, [get_cells(p) for p in placements], bin, [])

        turned = [turn(door, region) for region in regions]
        order = find_order(turned, stops)
        assert (order is not None) == expected
        if order is not None:
            packed = PackedBin(bin, [placements[n] for n in order])
            assert find_bin_problems(packed) == []

        # With each box of another kind, no stop can be exchanged.
        shared = share_stops(turned, range(len(stops)), stops, Budget(inf))
        assert shared == (stops if expected else None)

        # One by one, in any order.
        numbers = rng.sample(range(len(regions)), len(regions))
        doorway = Doorway(door, stops)
        for n in numbers:
            if not doorway.look_at(regions[n]).allows(n, regions[n]):
                assert not expected
                break
            doorway.copy().place(n, regions[n])
            doorway.place(n, regions[n])
        else:
            assert expected
        found[len(set(stops)), expected] += 1
    assert min(found.values()) > 10
    assert len(found) == 4


@pytest.mark.parametrize("seed", range(3))
def test_equal_boxes_exchange_their_stops(seed):
    rng = random.Random(seed)
    found = Counter()
    for _ in range(100):
        _, regions = make_long_boxes(rng)
        stops = [rng.randint(1, 3) for _ in regions]
        kinds = [rng.randint(0, 1) for _ in regions]
        shared = share_stops(regions, kinds, stops, Budget(inf))
        possible = any(
            find_order(regions, option) is not None
            for option in set(permutations(stops))
            if all(
                sorted(s for s, k in zip(option, kinds, strict=True) if k == kind)
                == sorted(s for s, k in zip(stops, kinds, strict=True) if k == kind)
                for kind in (0, 1)
            )
        )
        assert (shared is not None) == possible
        if shared is not None:
            assert find_order(regions, shared) is not None
            assert sorted(zip(kinds, shared, strict=True)) == sorted(
                zip(kinds, stops, strict=True)
            )
        found[possible] += 1
    assert min(found[True], found[False]) > 10


def test_the_search_does_not_finish_a_circle():
    items = [block(name, *place).item for name, place in E7.items()]
    truck = Bin("truck", 2, 10, 10, door=Door.FRONT)
    loading = Loading(make_problem(items, [truck]), 0)
    blocks = [
        Block(n, *position, *size) for n, (size, position) in enumerate(E7.values())
    ]
    for new in blocks[:3]:
        assert loading.allows(new)
        loading.place(new)
    assert not loading.allows(blocks[3])


def test_the_search_looks_at_all_the_boxes_of_a_block():
    items = [cube("early", 1, 1), cube("late", 2, 1)] * 4
    truck = Bin("truck", 2, 2, 3, door=Door.FRONT)
    problem = make_problem(items, [truck])
    early, late = 0, 1
    loading = Loading(problem, 0)
    loading.place(Block(early, 1, 1, 1, 1, 1, 1))
    assert loading.allows(Block(late, 0, 0, 0, 1, 1, 1, columns=2, rows=3))
    # The box at (1, 1, 0) is behind the one that goes out first.
    assert loading.allows(Block(late, 0, 0, 0, 1, 1, 1, columns=2, layers=2))
    # The box at (1, 1, 2) closes its way.
    assert not loading.allows(Block(late, 0, 1, 2, 1, 1, 1, columns=2))
    assert loading.allows(Block(late, 0, 1, 2, 1, 1, 1))


# check()


def test_check_finds_a_closed_way():
    truck = Bin("truck", 10, 10, 20, door=Door.FRONT)
    near = block("near", (10, 10, 10), (0, 0, 10))
    far = block("far", (10, 10, 10), (0, 0, 0))
    assert find_bin_problems(PackedBin(truck, (far, near))) == []
    assert find_bin_problems(PackedBin(truck, (near, far))) == [
        "far at (0, 0, 0) cannot go in: near at (0, 0, 10) is in its way"
    ]


def test_check_finds_a_way_that_a_fixed_item_closes():
    near = block("near", (10, 10, 10), (0, 0, 10))
    truck = Bin("truck", 10, 10, 20, door=Door.FRONT, fixed=[near])
    far = block("far", (10, 10, 10), (0, 0, 0))
    assert find_bin_problems(PackedBin(truck, (far,))) == [
        "far at (0, 0, 0) cannot go in: near at (0, 0, 10) is in its way"
    ]


def test_check_finds_an_item_that_goes_in_before_the_one_under_it():
    truck = Bin("truck", 10, 20, 10, door=Door.FRONT)
    low = block("low", (10, 10, 10), (0, 0, 0))
    high = block("high", (10, 10, 10), (0, 10, 0))
    assert find_bin_problems(PackedBin(truck, (low, high))) == []
    assert find_bin_problems(PackedBin(truck, (high, low))) == [
        "high at (0, 10, 0) goes in before low at (0, 0, 0), which is under it"
    ]


def test_check_finds_a_later_stop_on_top_of_an_earlier_one():
    truck = Bin("truck", 10, 20, 10, door=Door.FRONT)
    low = block("low", (10, 10, 10), (0, 0, 0), 1)
    high = block("high", (10, 10, 10), (0, 10, 0), 2)
    assert find_bin_problems(PackedBin(truck, (low, high))) == [
        "low at (0, 0, 0) of stop 1 goes in before high at (0, 10, 0) of stop 2"
    ]
    assert find_bin_problems(PackedBin(truck, (high, low))) == [
        "high at (0, 10, 0) goes in before low at (0, 0, 0), which is under it"
    ]


def test_check_does_not_look_at_the_order_without_a_door():
    box = Bin("box", 10, 20, 20)
    items = [
        block("high", (10, 10, 10), (0, 10, 0), 2),
        block("near", (10, 10, 10), (0, 0, 10), 1),
        block("far", (10, 10, 10), (0, 0, 0), 2),
    ]
    assert find_bin_problems(PackedBin(box, items)) == []


# The page


def test_the_steps_of_the_page_are_the_order_to_load():
    from test_webpage import read_data

    truck = Bin("truck", 10, 20, 20, door=Door.FRONT)
    result = pack([cube("a", 1), cube("b", 2)] * 2, [truck])
    items = read_data(result.to_html())["bins"][0]["items"]
    order = [[str(int(n)) for n in place] for _, place in find(result)]
    assert [item[1] for item in items] == order


# Random cases


def unload(packed):
    """Take the items out from the last one to the first, as in the route."""
    size = [int(side) for side in packed.bin.size]
    fixed = [get_cells(p) for p in packed.bin.fixed]
    inside = [(p.item, get_cells(p)) for p in packed.placements]
    stops = [item.stop or 0 for item, _ in inside]
    assert stops == sorted(stops, reverse=True)
    while inside:
        _, cells = inside.pop()
        others = set().union(*fixed, *(other for _, other in inside))
        new = set().union(*(other for _, other in inside))
        assert not {(x, y + 1, z) for x, y, z in cells} & new
        for x, y, z in cells:
            if packed.bin.door is Door.FRONT:
                way = {(x, y, n) for n in range(z, size[2])}
            elif packed.bin.door is Door.RIGHT:
                way = {(n, y, z) for n in range(x, size[0])}
            else:
                way = {(n, y, z) for n in range(x + 1)}
            assert not way & others


def make_case(seed):
    """Return a tiny problem. One of each two has physical rules."""
    rng = random.Random(seed)
    with_rules = seed % 2 == 1
    dice = rng.random()
    if dice < 0.3:
        items, bins, goal, support = make_random_case(rng, with_rules)
    else:
        items, bins, goal, support = make_full_case(rng, with_rules)
    if rng.random() < 0.6:
        bins = [fill_a_bit(rng, bin, with_rules, rng.random() < 0.6) for bin in bins]
    items, bins = add_doors(rng, items, bins)
    return items, bins, goal, support


def make_full_case(rng, with_rules):
    """Return items that fill one bin or almost, so the order to load matters."""
    size = [rng.choice((2, 3)), rng.choice((2, 3)), rng.choice((2, 3, 4))]
    rng.shuffle(size)
    volume = 0
    items = []
    while (
        len(items) < (4 if with_rules else 5) and volume < size[0] * size[1] * size[2]
    ):
        sides = [rng.randint(1, side) for side in size]
        volume += sides[0] * sides[1] * sides[2]
        items.append(
            Item(
                f"item-{len(items)}",
                *sides,
                weight=rng.randint(0, 3),
                rotations=rng.choice((Rotation.WHD, Rotation.WHD, tuple(Rotation))),
                stackable=not with_rules or rng.random() < 0.8,
                max_weight_on_top=rng.choice((None, None, 1, 3))
                if with_rules
                else None,
            )
        )
    support = rng.choice((0, Fraction(1, 2), 1)) if with_rules else 0
    return items, [Bin("bin", *size)], Goal.FEWEST_BINS, Fraction(support)


def compare_with_brute_force(seed):
    """Check one case. Return what it had and what was found."""
    items, bins, goal, support = make_case(seed)
    costs = solve(items, bins, goal, support)
    best = max(costs), costs[max(costs)]

    result = pack(items, bins, goal=goal, min_support=float(support))
    assert result.check() == [], seed
    got = result.placed_volume, result.cost
    assert got[0] <= best[0], seed
    assert result.volume_bound >= best[0], seed
    lowest = min(cost for volume, cost in costs.items() if volume >= got[0])
    assert result.cost_bound <= lowest <= got[1], seed
    if result.is_optimal:
        assert got == best, seed
    for item, reason in result.unplaced_reasons.items():
        if reason is Reason.DOES_NOT_FIT:
            assert max(solve([item], bins, goal, support)) == 0, seed
    for packed in result.bins:
        if packed.bin.door is not None:
            unload(packed)

    # The exhaustive search alone, until it ends.
    problem = make_problem(items, bins, goal, support)
    if problem.boxes:
        plan, bounds = search(problem, (), get_bounds(problem, 0), Budget(inf))
        score = problem.score(plan)
        volume = (problem.volume - score.unplaced_volume) * problem.length_unit**3
        cost = score.cost * problem.cost_unit
        assert volume <= best[0], seed
        assert bounds.volume * problem.length_unit**3 >= best[0], seed
        lowest = min(c for v, c in costs.items() if v >= volume)
        assert bounds.cost * problem.cost_unit <= lowest <= cost, seed

    return Counter(
        cases=1,
        best=got == best,
        proved=result.is_optimal,
        fixed=any(b.fixed for b in bins),
        shelves=any(b.shelves for b in bins),
        zones=any(b.blocked for b in bins),
        rules=problem.has_physics,
        stops=len({item.stop for item in items}) > 1,
        # Without the door there is a better packing.
        harder=max(
            solve(
                [replace_values(item, stop=None) for item in items],
                [replace_values(bin, door=None) for bin in bins],
                goal,
                support,
            )
        )
        > best[0],
        **{f"door {b.door.name}": True for b in bins if b.door is not None},
    )


@pytest.mark.parametrize("start", range(5))
def test_it_agrees_with_brute_force(start):
    found = Counter()
    for seed in range(start * 100, start * 100 + 100):
        found += compare_with_brute_force(seed)
    assert found["best"] >= 98
    assert found["proved"] >= 85
    assert min(found[f"door {door.name}"] for door in Door) >= 25
    assert min(found["fixed"], found["shelves"]) >= 10
    assert found["zones"] >= 1
    assert found["harder"] >= 1


def compare_with_groups(seed, time_limit=None):
    """Check a case with items that go together or apart. Return what was found."""
    items, bins, goal, support = make_case(seed)
    rng = random.Random(seed)
    items = [replace_values(i, group=rng.choice(("a", "a", "b", None))) for i in items]
    rules = rng.choice(
        (
            {"together": ["a"]},
            {"apart": [("a", "b")]},
            {"together": ["a"], "apart": [("a", "b"), ("b", "b")]},
        )
    )
    costs = solve(items, bins, goal, support, **rules)
    best = max(costs), costs[max(costs)]

    result = pack(
        items,
        bins,
        goal=goal,
        min_support=float(support),
        time_limit=time_limit,
        **rules,
    )
    assert result.check() == [], seed
    got = result.placed_volume, result.cost
    assert got[0] <= best[0] <= result.volume_bound, seed
    lowest = min(cost for volume, cost in costs.items() if volume >= got[0])
    assert result.cost_bound <= lowest <= got[1], seed
    if result.is_optimal:
        assert got == best, seed
    for packed in result.bins:
        if packed.bin.door is not None:
            unload(packed)
    stops = {item.stop for item in items if item.group == "a"}
    return Counter(
        cases=1,
        best=got == best,
        proved=result.is_optimal,
        several_stops="together" in rules and len(stops) > 1,
    )


@pytest.mark.parametrize("time_limit", [None, 0.02])
def test_groups_agree_with_brute_force(time_limit):
    found = Counter()
    for seed in range(200):
        found += compare_with_groups(seed, time_limit)
    assert found["best"] >= 190
    assert found["several_stops"] >= 20


def test_a_long_search_keeps_the_order_to_load():
    rng = random.Random(1)
    items = [
        cube(f"box-{n}", rng.randint(1, 3), rng.randint(3, 9), weight=1)
        for n in range(40)
    ]
    truck = Bin("truck", 20, 20, 30, door=Door.FRONT)
    first = pack(items, [truck], min_support=0.5)
    result = pack(items, [truck], min_support=0.5, time_limit=1)
    assert result.unplaced and result.check() == []
    assert result.placed_volume >= first.placed_volume
    unload(result.bins[0])


def test_only_the_four_items_together_have_no_order():
    parts = [
        block("C", (2, 5, 1), (0, 0, 6)),
        block("T", (1, 10, 1), (1, 0, 5)),
        block("F", (1, 1, 10), (0, 5, 0)),
        block("B", (2, 1, 1), (0, 6, 0)),
    ]
    truck = Bin("truck", 2, 10, 10, door=Door.FRONT)

    def can_go_in(some):
        return any(
            not find_bin_problems(PackedBin(truck, order))
            for order in permutations(some)
        )

    assert not can_go_in(parts)
    assert all(can_go_in(three) for three in combinations(parts, 3))


def test_many_stops_do_not_make_it_slow():
    """It looked again at the room behind what was in, where nothing can go."""
    rng = random.Random(1)
    sizes = [[rng.randint(10, 60) for _ in range(3)] for _ in range(500)]
    items = [
        Item(f"box-{n}", *size, stop=rng.randint(1, 10)) for n, size in enumerate(sizes)
    ]
    start = process_time()
    result = pack(items, [Bin("truck", 240, 240, 1360, door=Door.FRONT)] * 4)
    assert process_time() - start < 5  # it needs 0.3 seconds, and it needed 15
    assert result.is_complete and result.bins_used == 1
