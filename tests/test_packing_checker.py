from packing_checker import find_problems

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
