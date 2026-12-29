"""Independent check of the plans of the search.

It reads only the problem and the plan. It is slow and simple on purpose, and it does
not use the code that places the boxes, so a bug there cannot hide itself.
"""

from collections import Counter
from fractions import Fraction


def get_contact(first, second):
    """Return the area shared by two boxes when seen from above."""
    width = min(first.x + first.width, second.x + second.width) - max(first.x, second.x)
    depth = min(first.z + first.depth, second.z + second.depth) - max(first.z, second.z)
    return max(width, 0) * max(depth, 0)


def get_top(placed):
    return placed.y + placed.height


def get_loads(problem, boxes):
    """Return the weight that each box holds, with exact fractions."""
    loads = [Fraction(0)] * len(boxes)
    for n in sorted(range(len(boxes)), key=lambda n: -boxes[n].y):
        under = {
            other: get_contact(boxes[n], boxes[other])
            for other in range(len(boxes))
            if get_top(boxes[other]) == boxes[n].y
        }
        area = sum(under.values())
        for other, contact in under.items():
            if contact:
                weight = problem.boxes[boxes[n].box].weight + loads[n]
                loads[other] += weight * Fraction(contact, area)
    return loads


def find_load_problems(problem, load):
    container = problem.containers[load.container]
    boxes = load.placed
    problems = [] if boxes else ["empty container"]

    weight = sum(problem.boxes[placed.box].weight for placed in boxes)
    if container.max_weight is not None and weight > container.max_weight:
        problems.append(f"too heavy: {weight}")

    loads = get_loads(problem, boxes)
    for n, placed in enumerate(boxes):
        box = problem.boxes[placed.box]
        end = (placed.x + placed.width, get_top(placed), placed.z + placed.depth)
        if min(placed[1:4]) < 0 or any(
            a > b for a, b in zip(end, container.size, strict=True)
        ):
            problems.append(f"out of the container: {placed}")
        if placed[4:] not in box.sizes:
            problems.append(f"rotation not allowed: {placed}")
        if box.max_load is not None and loads[n] > box.max_load:
            problems.append(f"holds too much: {placed}")

        support = sum(
            get_contact(placed, other)
            for other in boxes
            if get_top(other) == placed.y and other is not placed
        )
        if placed.y and support < problem.min_support * placed.width * placed.depth:
            problems.append(f"not enough support: {placed}")

        for other in boxes[:n] + boxes[n + 1 :]:
            if get_contact(placed, other):
                if placed.y < get_top(other) and other.y < get_top(placed):
                    problems.append(f"overlap: {placed} and {other}")
                if not box.stackable and other.y >= get_top(placed):
                    problems.append(f"something above: {placed}")
    return problems


def find_plan_problems(problem, plan):
    """Return a list of readable problems; an empty list means a valid plan."""
    problems = [text for load in plan for text in find_load_problems(problem, load)]

    boxes = Counter(placed.box for load in plan for placed in load.placed)
    problems += [
        f"box {n} placed {count} times"
        for n, count in boxes.items()
        if count > problem.boxes[n].count
    ]
    containers = Counter(load.container for load in plan)
    problems += [
        f"container {n} used {count} times"
        for n, count in containers.items()
        if count > problem.containers[n].count
    ]
    if len(plan) > problem.max_containers:
        problems.append(f"{len(plan)} containers")
    return problems
