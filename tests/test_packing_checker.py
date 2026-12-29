from packing_checker import find_problems, get_support

from py3dbp import Bin, Item


def placed(name, size, position, weight=1):
    item = Item(name, *size, weight)
    item.position = position
    return item


def bin_with(*items, max_weight=10):
    bin = Bin("bin", 4, 4, 4, max_weight)
    bin.items = list(items)
    return bin


def test_touching_items_are_valid():
    bin = bin_with(placed("a", (2, 4, 4), [0, 0, 0]), placed("b", (2, 4, 4), [2, 0, 0]))
    assert find_problems(bin) == []


def test_reports_out_of_bounds_on_each_axis():
    for axis in range(3):
        for offset in (-1, 3):
            position = [0, 0, 0]
            position[axis] = offset
            bin = bin_with(placed("a", (2, 2, 2), position))
            assert find_problems(bin) == [f"a is out of bounds on axis {axis}"]


def test_reports_overlap():
    bin = bin_with(placed("a", (2, 2, 2), [0, 0, 0]), placed("b", (2, 2, 2), [1, 1, 1]))
    assert find_problems(bin) == ["a overlaps b"]


def test_uses_rotated_dimensions():
    item = placed("a", (4, 2, 2), [2, 0, 0])
    assert find_problems(bin_with(item)) == ["a is out of bounds on axis 0"]
    item.rotation_type = 1
    assert find_problems(bin_with(item)) == []


def test_reports_excess_weight():
    assert find_problems(bin_with(placed("a", (1, 1, 1), [0, 0, 0], 11))) == [
        "weight limit exceeded"
    ]


def test_reports_missing_support():
    base = placed("base", (3, 1, 4), [0, 0, 0])
    top = placed("top", (4, 1, 4), [0, 1, 0])
    bin = bin_with(base, top)

    assert (get_support(bin, base), get_support(bin, top)) == (1, 0.75)
    assert find_problems(bin, min_support=0.75) == []
    assert find_problems(bin, min_support=0.8) == ["top is not supported"]


def test_reports_items_above_a_non_stackable_one():
    lamp = placed("lamp", (2, 1, 2), [0, 0, 0])
    lamp.stackable = False
    beside = placed("beside", (2, 1, 2), [2, 1, 0])
    assert find_problems(bin_with(lamp, beside)) == []

    above = placed("above", (2, 1, 2), [1, 2, 1])
    assert find_problems(bin_with(lamp, above)) == ["above is above lamp"]


def test_reports_too_much_weight_on_top():
    box = placed("box", (3, 1, 4), [0, 0, 0])
    side = placed("side", (1, 1, 4), [3, 0, 0])
    middle = placed("middle", (4, 1, 4), [0, 1, 0], 2)
    top = placed("top", (4, 1, 4), [0, 2, 0], 2)
    bin = bin_with(box, side, middle, top)

    box.max_weight_on_top = 3
    assert find_problems(bin) == []
    box.max_weight_on_top = 2
    assert find_problems(bin) == ["box holds too much weight"]
