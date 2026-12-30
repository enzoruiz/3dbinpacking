"""The physical rules, for a container that is already full."""

from collections import defaultdict
from collections.abc import Sequence
from fractions import Fraction

from .._spaces import Space
from .problem import Container, Placed, Problem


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


def get_shared_base(one: Space, other: Space) -> int:
    """Return the area that two regions share when they are seen from above."""
    width = min(one[3], other[3]) - max(one[0], other[0])
    depth = min(one[5], other[5]) - max(one[2], other[2])
    return width * depth if width > 0 and depth > 0 else 0
