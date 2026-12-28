"""Independent check that a packed bin is physically possible.

It reads only positions, dimensions and weights, and never calls the library's
own intersection code, so a bug there cannot hide itself.
"""


def find_problems(bin):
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

    if sum(item.weight for item in bin.items) > bin.max_weight:
        problems.append("weight limit exceeded")

    return problems
