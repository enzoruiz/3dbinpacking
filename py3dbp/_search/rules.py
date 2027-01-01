"""The physical rules, for a container that is already full."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from fractions import Fraction

from .._spaces import Space
from .problem import Box, Container, Placed, Problem

# How many equal boxes there are at most in a stack that ends in some box, and how many
# more can go on it, or None without a limit.
Stack = tuple[int, int | None]


def follows_rules(
    problem: Problem, placed: Sequence[Placed], container: Container
) -> bool:
    """Tell if the boxes in a container follow the physical rules.

    They must be in the empty part and not overlap. The fixed ones do not need support.
    """
    levels = container.levels
    on_level = [0] * len(levels)
    for box in placed:
        on_level[container.find_level(box.y)] += problem.boxes[box.box].weight
    for level, total in zip(levels, on_level, strict=True):
        if level.max_weight is not None and total > level.max_weight:
            return False
    if not problem.has_physics:
        return True

    boxes = problem.all_boxes
    first_fixed = len(placed)
    placed = [*placed, *container.fixed]
    for low in placed:
        if not boxes[low.box].stackable:
            top = low.y + low.height
            ceiling = levels[container.find_level(low.y)].ceiling
            if any(
                top <= p.y < ceiling and get_shared_base(low.region, p.region)
                for p in placed
            ):
                return False
    if any(box.has_stack_rules for box in boxes):
        if not _are_stacks_right(boxes, placed, container):
            return False

    # From the highest one, so that each box already has all that it holds.
    floors = {level.floor for level in levels}
    held: defaultdict[int, Fraction] = defaultdict(Fraction)
    for n in sorted(range(len(placed)), key=lambda n: -placed[n].y):
        box = placed[n]
        max_load = boxes[box.box].max_load
        if max_load is not None and held[n] > max_load:
            return False
        if box.y in floors:
            continue

        areas = {
            m: area
            for m, low in enumerate(placed)
            if low.y + low.height == box.y
            and (area := get_shared_base(low.region, box.region))
        }
        contact = sum(areas.values())
        needed = problem.min_support * box.width * box.depth
        if n < first_fixed and contact < needed:
            return False
        weight = boxes[box.box].weight + held[n]
        for m, area in areas.items():
            held[m] += weight * Fraction(area, contact)
    return True


def _are_stacks_right(
    boxes: Sequence[Box], placed: Sequence[Placed], container: Container
) -> bool:
    """Tell if each box accepts what is above it, and no stack has too many."""
    levels = [container.find_level(p.y) for p in placed]
    stacks: list[Stack] = [(0, None)] * len(placed)
    for n in sorted(range(len(placed)), key=lambda n: placed[n].y):
        high = placed[n]
        box = boxes[high.box]
        equal = []
        for m, low in enumerate(placed):
            if levels[m] != levels[n] or low.y + low.height > high.y:
                continue
            if not get_shared_base(low.region, high.region):
                continue
            under = boxes[low.box]
            if under.only_on_top is not None and box.group not in under.only_on_top:
                return False
            if box.name is not None and under.name == box.name:
                equal.append(stacks[m])
        stacks[n] = make_stack(box, equal)
    return not any(is_too_high(stack) for stack in stacks)


def make_stack(box: Box, under: Iterable[Stack]) -> Stack:
    """Return the stack that ends in a box, from those of the equal ones under it."""
    under = list(under)
    count = 1 + max((below for below, _ in under), default=0)
    limits = [left - 1 for _, left in under if left is not None]
    if box.max_stack is not None:
        limits.append(box.max_stack - count)
    return count, min(limits, default=None)


def is_too_high(stack: Stack) -> bool:
    _, left = stack
    return left is not None and left < 0


def get_shared_base(one: Space, other: Space) -> int:
    """Return the area that two regions share when they are seen from above."""
    width = min(one[3], other[3]) - max(one[0], other[0])
    depth = min(one[5], other[5]) - max(one[2], other[2])
    return width * depth if width > 0 and depth > 0 else 0
