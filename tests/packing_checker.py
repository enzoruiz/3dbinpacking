"""Independent check that a packed bin is physically possible.

It reads only positions, dimensions and weights, and never calls the library's
own intersection code, so a bug there cannot hide itself.
"""

from fractions import Fraction


def get_contact(item, other):
    """Return the area shared by two items when seen from above."""
    x, _, z = item.position
    width, _, depth = item.get_dimension()
    other_x, _, other_z = other.position
    other_width, _, other_depth = other.get_dimension()
    shared_width = min(x + width, other_x + other_width) - max(x, other_x)
    shared_depth = min(z + depth, other_z + other_depth) - max(z, other_z)
    return max(shared_width, 0) * max(shared_depth, 0)


def get_top(item):
    return item.position[1] + item.get_dimension()[1]


def get_weight_on_top(bin, item):
    """Return the weight that an item holds, using exact fractions."""
    total = Fraction(0)
    for above in bin.items:
        if above.position[1] == get_top(item) and get_contact(item, above):
            area = sum(
                Fraction(get_contact(above, other))
                for other in bin.items
                if get_top(other) == above.position[1]
            )
            share = Fraction(get_contact(item, above)) / area
            weight = Fraction(above.weight) + get_weight_on_top(bin, above)
            total += share * weight
    return total


def get_support(bin, item):
    """Return the part of the base of an item that rests on something, from 0 to 1."""
    y = item.position[1]
    width, _, depth = item.get_dimension()
    if y == 0:
        return 1

    area = sum(get_contact(item, other) for other in bin.items if get_top(other) == y)
    return float(area / (width * depth))


def find_problems(bin, min_support=0):
    """Return a list of readable problems; an empty list means a valid bin."""
    problems = []
    limits = (bin.width, bin.height, bin.depth)
    boxes = [
        (item.name, tuple(item.position), tuple(item.get_dimension()))
        for item in bin.items
    ]

    for name, position, size in boxes:
        for axis in range(3):
            if position[axis] < 0 or position[axis] + size[axis] > limits[axis]:
                problems.append(f"{name} is out of bounds on axis {axis}")

    for index, (name, position, size) in enumerate(boxes):
        for other_name, other_position, other_size in boxes[index + 1 :]:
            if all(
                position[axis] < other_position[axis] + other_size[axis]
                and other_position[axis] < position[axis] + size[axis]
                for axis in range(3)
            ):
                problems.append(f"{name} overlaps {other_name}")

    for item in bin.items:
        if get_support(bin, item) < min_support:
            problems.append(f"{item.name} is not supported")

        if not item.stackable:
            for other in bin.items:
                if other.position[1] >= get_top(item) and get_contact(item, other):
                    problems.append(f"{other.name} is above {item.name}")

        limit = item.max_weight_on_top
        if limit is not None and get_weight_on_top(bin, item) > limit:
            problems.append(f"{item.name} holds too much weight")

    if sum(item.weight for item in bin.items) > bin.max_weight:
        problems.append("weight limit exceeded")

    return problems
