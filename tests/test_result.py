"""The result: exact totals, empty spaces, bounds and plain values."""

import itertools
import json
import random
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext

import pytest

from py3dbp import Bin, Goal, Item, Rotation, Shelf, find_bin_problems
from py3dbp.result import PackedBin, PackingResult, Placement, Space


def triple(*values):
    return tuple(Decimal(str(value)) for value in values)


def place(item, *position, rotation=Rotation.WHD):
    return Placement(item, triple(*position), rotation)


def make_result(*bins, unplaced=(), cost_bound=1, volume_bound=1, **options):
    values = {
        "items": (*(p.item for b in bins for p in b.placements), *unplaced),
        "given_bins": tuple(packed.bin for packed in bins),
        "bins": bins,
        "unplaced": tuple(unplaced),
        "goal": Goal.FEWEST_BINS,
        "min_support": Decimal(0),
        "cost_bound": Decimal(cost_bound),
        "volume_bound": Decimal(volume_bound),
    }
    return PackingResult(**{**values, **options})


def test_the_size_of_a_placement_is_the_rotated_one():
    placement = place(Item("a", 1, 2, 3), 0, 0, 0, rotation=Rotation.HDW)
    assert placement.size == (2, 3, 1)


def test_totals_are_exact():
    tenth = Item("a", 0.1, 0.1, 0.1, 0.1)
    row = tuple(place(tenth, Decimal(n) / 10, 0, 0) for n in range(3))
    packed = PackedBin(Bin("bin", 0.3, 0.1, 0.2), row)

    with localcontext(prec=1):
        assert packed.used_volume == Decimal("0.003")
        assert packed.total_weight == Decimal("0.3")
        assert packed.volume_usage == 0.5


def test_a_bin_without_items_is_one_empty_space():
    packed = PackedBin(Bin("bin", 1.5, 2, 3), ())
    assert packed.empty_spaces() == (Space(triple(0, 0, 0), triple(1.5, 2, 3)),)
    assert (packed.used_volume, packed.total_weight, packed.volume_usage) == (0, 0, 0)


def test_a_full_bin_has_no_empty_spaces():
    packed = PackedBin(Bin("bin", 1, 1, 1), (place(Item("a", 1, 1, 1), 0, 0, 0),))
    assert packed.empty_spaces() == ()
    assert packed.volume_usage == 1


def test_empty_spaces_are_the_largest_ones_with_the_biggest_first():
    packed = PackedBin(Bin("bin", 1, 1, 1), (place(Item("a", 0.1, 0.2, 0.3), 0, 0, 0),))
    spaces = packed.empty_spaces()

    assert spaces == (
        Space(triple(0.1, 0, 0), triple(0.9, 1, 1)),
        Space(triple(0, 0.2, 0), triple(1, 0.8, 1)),
        Space(triple(0, 0, 0.3), triple(1, 1, 0.7)),
    )
    assert [space.volume for space in spaces] == list(triple(0.9, 0.8, 0.7))


def find_empty_spaces(side, boxes):
    """Try every box of a small grid, and keep those that are not inside another."""
    ranges = [(a, b) for a in range(side) for b in range(a + 1, side + 1)]
    taken = {
        cell
        for low, high in boxes
        for cell in itertools.product(*map(range, low, high))
    }
    empty = [
        tuple(zip(*axes, strict=True))
        for axes in itertools.product(ranges, repeat=3)
        if taken.isdisjoint(itertools.product(*(range(a, b) for a, b in axes)))
    ]
    return {
        (low, high)
        for low, high in empty
        if not any(
            (low, high) != (other_low, other_high)
            and all(a >= b for a, b in zip(low, other_low, strict=True))
            and all(a <= b for a, b in zip(high, other_high, strict=True))
            for other_low, other_high in empty
        )
    }


def test_empty_spaces_match_a_search_of_every_box():
    rng = random.Random(1)
    side = 4
    for _ in range(12):
        placements, boxes = [], []
        for _ in range(rng.randint(1, 5)):
            low = [rng.randrange(side) for _ in range(3)]
            high = [rng.randint(a + 1, side) for a in low]
            size = [(b - a) / 10 for a, b in zip(low, high, strict=True)]
            placements.append(place(Item("a", *size), *(a / 10 for a in low)))
            boxes.append((low, high))

        spaces = PackedBin(Bin("bin", 0.4, 0.4, 0.4), tuple(placements)).empty_spaces()
        found = [
            (
                tuple(a * 10 for a in space.position),
                tuple((a + b) * 10 for a, b in zip(*astuple(space), strict=True)),
            )
            for space in spaces
        ]
        assert set(found) == find_empty_spaces(side, boxes)
        assert len(found) == len(set(found))
        volumes = [space.volume for space in spaces]
        assert volumes == sorted(volumes, reverse=True)


def astuple(space):
    return space.position, space.size


def test_totals_of_a_result():
    cube = Item("cube", 1, 1, 1)
    packed = PackedBin(Bin("bin", 2, 2, 2, cost="0.1"), (place(cube, 0, 0, 0),))
    result = make_result(packed, packed, packed)

    assert (result.bins_used, result.placed_volume) == (3, 3)
    assert result.cost == Decimal("0.3")
    assert result.is_complete
    assert not replace(result, unplaced=(cube,)).is_complete


@pytest.mark.parametrize(
    ("cost_bound", "volume_bound", "is_optimal"),
    [(1, 1, True), ("0.9", 1, False), (1, "1.1", False)],
)
def test_a_result_is_optimal_when_it_reaches_both_bounds(
    cost_bound, volume_bound, is_optimal
):
    packed = PackedBin(Bin("bin", 2, 2, 2), (place(Item("a", 1, 1, 1), 0, 0, 0),))
    result = make_result(packed, cost_bound=cost_bound, volume_bound=volume_bound)
    assert result.is_optimal is is_optimal


def test_a_result_can_check_itself():
    good = PackedBin(Bin("bin", 2, 2, 2), (place(Item("a", 1, 1, 1), 0, 0, 0),))
    assert make_result(good).check() == []
    assert make_result(good).is_valid

    bad = PackedBin(Bin("bin", 2, 2, 2), (place(Item("a", 1, 1, 1), 1.5, 0, 0),))
    assert make_result(bad).check() == [
        "bin 1 (bin): a at (1.5, 0, 0) is out of the bin in width"
    ]
    assert not make_result(bad).is_valid


def test_results_cannot_change():
    packed = PackedBin(Bin("bin", 2, 2, 2), ())
    with pytest.raises(FrozenInstanceError):
        packed.placements = ()
    with pytest.raises(FrozenInstanceError):
        make_result(packed).bins = ()


def test_to_dict_gives_plain_values():
    lamp = Item(
        "lamp", 1, 2, 0.5, 3, rotations=[Rotation.WHD, Rotation.HWD], stackable=False
    )
    box = Item("box", 9, 9, 9, max_weight_on_top=1.5, rotations=[Rotation.WHD])
    packed = PackedBin(
        Bin("bin", 4, 2, 1, 10, cost=7),
        (place(lamp, 0.1, 0, 0, rotation=Rotation.HWD),),
    )
    result = make_result(packed, unplaced=[box], min_support=Decimal("0.8"))
    described = result.to_dict()

    assert json.loads(json.dumps(described)) == described
    assert described == {
        "goal": "fewest_bins",
        "min_support": 0.8,
        "apart": [],
        "together": [],
        "is_complete": False,
        "is_optimal": False,
        "bins_used": 1,
        "cost": 7.0,
        "cost_bound": 1.0,
        "placed_volume": 1.0,
        "volume_bound": 1.0,
        "priority_bounds": [],
        "bins": [
            {
                "name": "bin",
                "width": 4.0,
                "height": 2.0,
                "depth": 1.0,
                "max_weight": 10.0,
                "cost": 7.0,
                "door": None,
                "balance": None,
                "axles": [],
                "used_volume": 1.0,
                "volume_usage": 0.125,
                "used_size": [2.0, 1.0, 0.5],
                "total_weight": 3.0,
                "center_of_gravity": [1.1, 0.5, 0.25],
                "axle_loads": [],
                "fixed": [],
                "shelves": [],
                "blocked": [],
                "placements": [
                    {
                        "item": {
                            "name": "lamp",
                            "width": 1.0,
                            "height": 2.0,
                            "depth": 0.5,
                            "weight": 3.0,
                            "rotations": ["WHD", "HWD"],
                            "stackable": False,
                            "max_weight_on_top": None,
                            "group": None,
                            "only_in": None,
                            "stop": None,
                            "priority": None,
                            "only_on_top": None,
                            "max_stack": None,
                            "gap": 0,
                        },
                        "position": [0.1, 0.0, 0.0],
                        "rotation": "HWD",
                        "size": [2.0, 1.0, 0.5],
                    }
                ],
            }
        ],
        "unplaced": [
            {
                "name": "box",
                "width": 9.0,
                "height": 9.0,
                "depth": 9.0,
                "weight": 0.0,
                "rotations": ["WHD"],
                "stackable": True,
                "max_weight_on_top": 1.5,
                "group": None,
                "only_in": None,
                "stop": None,
                "priority": None,
                "only_on_top": None,
                "max_stack": None,
                "gap": 0,
                "reason": "DOES_NOT_FIT",
            }
        ],
    }
    assert PackedBin(Bin("bin", 1, 1, 1), ()).to_dict()["max_weight"] is None


def test_fixed_items_count_for_the_bin_but_not_as_placed():
    fixed = place(Item("fridge", 2, 2, 2, 5), 0, 0, 0)
    bin = Bin("truck", 4, 2, 2, fixed=[fixed])
    new = place(Item("a", 1, 2, 2, 1), 2, 0, 0)
    packed = PackedBin(bin, (new,))

    assert packed.placements == (new,)
    assert (packed.used_volume, packed.volume_usage, packed.total_weight) == (
        12,
        0.75,
        6,
    )
    assert packed.empty_spaces() == (Space(triple(3, 0, 0), triple(1, 2, 2)),)

    result = make_result(packed, volume_bound=4)
    assert result.placed_volume == 4
    assert result.is_optimal and result.is_valid


def test_the_plain_values_have_the_fixed_items():
    fixed = place(Item("fridge", 2, 2, 1), 0, 0, 0, rotation=Rotation.DHW)
    packed = PackedBin(
        Bin("truck", 4, 2, 2, fixed=[fixed]), (place(Item("a", 1, 1, 1), 3, 0, 0),)
    )
    plain = json.loads(json.dumps(make_result(packed).to_dict()))["bins"][0]
    assert plain["fixed"] == [fixed.to_dict()]
    assert plain["fixed"][0].keys() == plain["placements"][0].keys()
    assert PackedBin(Bin("empty", 1, 1, 1), ()).to_dict()["fixed"] == []


def test_the_placements_of_a_bin_can_be_a_list():
    placement = place(Item("a", 2, 2, 2, 1), 0, 0, 0)
    packed = PackedBin(Bin("bin", 4, 4, 4), [placement])
    assert (packed.used_volume, packed.total_weight) == (8, 1)
    assert find_bin_problems(packed) == []
    assert packed.to_html() == PackedBin(packed.bin, (placement,)).to_html()


def test_the_used_size():
    def measure(*positions, **options):
        cube = Item("cube", 10, 10, 10)
        bin = Bin("bin", 30, 30, 30, **options)
        return PackedBin(bin, tuple(Placement(cube, at) for at in positions)).used_size

    corner = (0, 0, 0)
    assert measure(corner, (0, 0, 10)) == (10, 10, 20)
    assert measure((10, 0, 20)) == (10, 10, 10)
    fixed = [Placement(Item("fixed", 10, 10, 10), corner)]
    assert measure((20, 0, 0), fixed=fixed) == (30, 10, 10)
    zone = Space((20, 0, 0), (10, 10, 10))
    shelf = Shelf(25, 5)
    assert measure(corner, (0, 0, 10), blocked=[zone], shelves=[shelf]) == (10, 10, 20)
    assert measure() == (0, 0, 0)
    assert measure((0, "0.1", 0)) == (10, 10, 10)
