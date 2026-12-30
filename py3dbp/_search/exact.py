"""The exhaustive search: it looks for a better plan and proves that there is none.

It goes through the sets of boxes from the most volume to the least, and for each volume
through the sets of containers from the cheapest. The first plan that it finds is the
best one, if everything before it was impossible for sure.

Impossible always means without physical rules and without looking for an order to load,
and then it is also impossible with them. When there is a packing but it breaks the
rules, another one could follow them, so nothing is known about that combination and
nothing after it counts as proved.
"""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from fractions import Fraction
from heapq import heappop, heappush
from itertools import islice

from .._spaces import Space
from ..models import Door
from .bounds import Bounds, get_capacities, get_lowest_cost, get_rooms
from .budget import Budget, BudgetExhausted
from .doors import share_stops, turn
from .feasibility import Spot, find_packings
from .problem import Box, Container, Load, Placed, Plan, Problem, Size, accepts

# With more boxes the number of ways to share them out is so large that the search only
# ends when the bounds are enough, and those are already known.
MOST_BOXES = 40

# How many numbers to keep in memory, in the sets that wait for their turn and in the
# packings already looked at. Each one takes some 30 bytes, so this is about 100 MB.
# When it is not enough the search stops, like when the budget runs out.
MOST_KEPT = 3_000_000

# How many packings of the same boxes to check when they break the physical rules.
MOST_ATTEMPTS = 20

Counts = tuple[int, ...]  # how many of each kind of box, or of container
Content = tuple[int, ...]  # the boxes in one container, in the order of the search


def search(
    problem: Problem, plan: Plan, bounds: Bounds, budget: Budget
) -> tuple[Plan, Bounds]:
    """Return the best plan found and what is proved about all the plans.

    The bounds must be true for the given plan, and the new ones are for the new plan.
    The plan is never worse than the given one. When the budget runs out, the bounds
    have what was proved until then. The same happens if it would need too much memory.
    """
    if sum(box.count for box in problem.boxes) > MOST_BOXES:
        return plan, bounds

    state = _Search(problem, plan, bounds, budget)
    try:
        state.run()
    except BudgetExhausted:
        pass
    return state.plan, state.bounds


class _Search:
    def __init__(
        self, problem: Problem, plan: Plan, bounds: Bounds, budget: Budget
    ) -> None:
        self.problem = problem
        self.budget = budget
        self.plan = plan
        self.bounds = bounds
        self._measure_plan()

        self.rooms = get_rooms(problem)
        self.capacities = get_capacities(problem, self.rooms)
        boxes = problem.boxes
        self.order = sorted(range(len(boxes)), key=lambda n: (-boxes[n].volume, n))

        self.kept = 0  # see MOST_KEPT

        # Each group of boxes is looked at once for all the containers that are the same
        # inside, by the number of the first one. The door counts for the rules.
        insides = [
            (c.size, c.fixed, c.levels, c.taken, c.door) for c in problem.containers
        ]
        self.places = [insides.index(inside) for inside in insides]
        self.packable: dict[tuple[int, tuple[tuple[Size, ...], ...]], bool] = {}
        self.packings: dict[tuple[int, Content], tuple[Placed, ...] | None] = {}
        for load in plan:
            self._remember(load)

    def _measure_plan(self) -> None:
        score = self.problem.score(self.plan)
        self.volume = self.problem.volume - score.unplaced_volume
        self.cost = score.cost

    def _keep(self, numbers: int) -> None:
        """Count what goes to memory. What comes out is taken from kept."""
        self.kept += numbers
        if self.kept > MOST_KEPT:
            raise BudgetExhausted

    def _remember(self, load: Load) -> None:
        """Keep a load of the given plan, to not look for it again."""
        placed = sorted(load.placed, key=lambda p: self.order.index(p.box))
        content = tuple(p.box for p in placed)
        place, boxes = self._get_key(load.container, content)
        self.packable[place, boxes] = True
        self.packings[place, content] = tuple(placed)

    # Volume

    def run(self) -> None:
        is_proved = True  # nothing has more volume than the sets that are left
        for volume, box_sets in self._get_levels():
            if self.bounds == (self.volume, self.cost):
                return
            if volume > self.bounds.volume:
                continue
            if is_proved:
                self.bounds = self.bounds._replace(volume=volume)
            is_impossible = self._search_level(volume, box_sets, is_proved)
            if self.volume >= volume:
                return
            is_proved = is_proved and is_impossible

    def _get_levels(self) -> Iterator[tuple[int, list[Counts]]]:
        """Yield all the sets of boxes with the same volume, from the most volume."""
        boxes = self.problem.boxes
        everything = tuple(box.count for box in boxes)
        total = self.problem.volume
        level: list[Counts] = []
        level_left_out = 0

        limits = [(box.volume, box.count) for box in boxes]
        for left_out, _, counts in self._get_sets(limits, sum(everything)):
            if left_out > level_left_out:
                yield total - level_left_out, level
                self.kept -= len(level) * len(boxes)
                level = []
                level_left_out = left_out
            box_set = tuple(a - b for a, b in zip(everything, counts, strict=True))
            if self._keeps_together(box_set):
                self._keep(len(boxes))
                level.append(box_set)
        yield total - level_left_out, level

    def _keeps_together(self, box_set: Counts) -> bool:
        """Tell if each group that goes together is complete, or all of it is out."""
        parts: dict[int | None, set[str]] = {}
        for box, count in zip(self.problem.boxes, box_set, strict=True):
            if box.group in self.problem.together:
                part = "all" if count == box.count else "some" if count else "none"
                parts.setdefault(box.group, set()).add(part)
        return all(part in ({"all"}, {"none"}) for part in parts.values())

    def _get_sets(
        self, kinds: Sequence[tuple[int, int]], most: int
    ) -> Iterator[tuple[int, int, Counts]]:
        """Yield the value, the number of things and the counts of each set, in order.

        A kind is a value and how many there are. Each set comes from only one other:
        the same without one thing of its last kind.
        """
        size = len(kinds) + 3  # the numbers of each set
        heap: list[tuple[int, int, Counts]] = [(0, 0, (0,) * len(kinds))]
        self._keep(size)
        try:
            while heap:
                self.budget.spend(len(kinds) + 1)
                value, number, counts = heappop(heap)
                self.kept -= size
                yield value, number, counts
                if number == most:
                    continue
                last = max((n for n, count in enumerate(counts) if count), default=0)
                for n in range(last, len(kinds)):
                    more, available = kinds[n]
                    if counts[n] < available:
                        new = (*counts[:n], counts[n] + 1, *counts[n + 1 :])
                        self._keep(size)
                        heappush(heap, (value + more, number + 1, new))
        finally:  # also when the caller does not need the rest
            self.kept -= size * len(heap)

    # Cost

    def _search_level(
        self, volume: int, box_sets: list[Counts], is_proved: bool
    ) -> bool:
        """Look for the cheapest plan with this volume.

        Return True if there is none for sure. is_proved tells if there is none for sure
        with more volume, and so if a proof about this volume is about all the plans.
        """
        problem = self.problem
        available = tuple(container.count for container in problem.containers)
        if volume > self.volume and problem.max_containers == sum(available):
            box_sets = self._try_everything(box_sets, available)
            if not box_sets:
                return True

        lowest = get_lowest_cost(problem, self.rooms, self.capacities, volume)
        is_certain = True
        if self.volume == volume:
            self._claim(lowest)

        kinds = [(container.cost, container.count) for container in problem.containers]
        for cost, _, counts in self._get_sets(kinds, problem.max_containers):
            if self.volume == volume and cost >= self.cost:
                break
            if cost < lowest:
                continue
            if self.volume == volume and is_proved and is_certain:
                self._claim(cost)  # all the cheaper ones are impossible
            for box_set in box_sets:
                plan, is_impossible = self._share_out(box_set, counts)
                if plan is not None:
                    self._accept(plan)
                    self._claim(lowest)
                    break
                is_certain = is_certain and is_impossible

        if self.volume == volume and is_proved and is_certain:
            self._claim(self.cost)
        return is_certain and self.volume != volume

    def _try_everything(
        self, box_sets: list[Counts], available: Counts
    ) -> list[Counts]:
        """Return the sets of boxes that could fit when all the containers are used.

        One that does not fit in all of them does not fit in fewer. Stop at the first
        plan, because then only its cost is left to improve.
        """
        possible: list[Counts] = []
        for n, box_set in enumerate(box_sets):
            plan, is_impossible = self._share_out(box_set, available)
            if plan is not None:
                self._accept(plan)
                return possible + box_sets[n:]
            if not is_impossible:
                possible.append(box_set)
        return possible

    def _accept(self, plan: Plan) -> None:
        self.plan = plan
        self._measure_plan()

    def _claim(self, cost: int) -> None:
        """No plan with the volume of the best one, or more, costs less than this."""
        if cost > self.bounds.cost:
            self.bounds = self.bounds._replace(cost=cost)

    # Sharing out

    def _share_out(self, box_set: Counts, counts: Counts) -> tuple[Plan | None, bool]:
        """Put all the boxes of a set in a set of containers.

        Return a plan, or None and whether it is impossible for sure.
        """
        problem = self.problem
        self.budget.spend(len(box_set) + len(counts))
        boxes = [n for n in self.order for _ in range(box_set[n])]
        kinds = [n for n, count in enumerate(counts) for _ in range(count)]
        kinds.sort(key=lambda n: -self.capacities[n])

        volume = sum(problem.boxes[n].volume for n in boxes)
        weight = sum(problem.boxes[n].weight for n in boxes)
        limits = [problem.containers[n].max_weight for n in kinds]
        if sum(self.capacities[n] for n in kinds) < volume:
            return None, True
        if weight > sum(weight if limit is None else limit for limit in limits):
            return None, True

        sharing = _Sharing(self, boxes, kinds, volume)
        return sharing.place(0), sharing.is_certain

    def is_packable(self, kind: int, content: Content) -> bool:
        """Tell if the boxes fit in a container, without physical rules."""
        key = self._get_key(kind, content)
        if key not in self.packable:
            place, boxes = key
            spots = next(self._find_packings(place, boxes), None)
            self._keep(len(boxes) + 10)
            self.packable[key] = spots is not None
            if spots is not None:
                placed = self._follow_rules(place, content, spots)
                if placed is not None:
                    self._keep_packing(place, content, placed)
        return self.packable[key]

    def get_packing(self, kind: int, content: Content) -> tuple[Placed, ...] | None:
        """Return the boxes in a container, following the rules, or None if unknown."""
        place, boxes = self._get_key(kind, content)
        if (place, content) not in self.packings:
            placed = None
            for spots in islice(self._find_packings(place, boxes), MOST_ATTEMPTS):
                placed = self._follow_rules(place, content, spots)
                if placed is not None:
                    break
            self._keep_packing(place, content, placed)
        return self.packings[place, content]

    def _find_packings(
        self, place: int, boxes: Sequence[tuple[Size, ...]]
    ) -> Iterator[list[Spot]]:
        container = self.problem.containers[place]
        return find_packings(boxes, container.size, self.budget, container.taken)

    def _keep_packing(
        self, place: int, content: Content, placed: tuple[Placed, ...] | None
    ) -> None:
        self._keep(9 * len(content) + 10)  # a placed box has 8 numbers
        self.packings[place, content] = placed

    def _get_key(
        self, kind: int, content: Content
    ) -> tuple[int, tuple[tuple[Size, ...], ...]]:
        boxes = self.problem.boxes
        return (
            self.places[kind],
            tuple(sorted(boxes[n].sizes for n in content)),
        )

    def _follow_rules(
        self, place: int, content: Content, spots: Sequence[Spot]
    ) -> tuple[Placed, ...] | None:
        """Return a packing as placed boxes, or None if it breaks the rules."""
        # The spots are in the order of the sizes, as in the key.
        by_sizes = sorted(content, key=lambda n: self.problem.boxes[n].sizes)
        placed = [Placed(n, *spot) for n, spot in zip(by_sizes, spots, strict=True)]
        container = self.problem.containers[place]
        has_limits = any(level.max_weight is not None for level in container.levels)
        has_rules = self.problem.has_physics or has_limits
        if not has_rules and container.door is None:
            return tuple(placed)

        for option in _mirror(placed, container):
            if not has_rules:
                if loaded := self._make_loadable(container, option):
                    return tuple(loaded)
            # The physical rules need this. The order to load is tried without it, and
            # then with it: to fall can open some ways, and close others.
            self.budget.spend((len(container.taken) + len(placed)) ** 2)
            loaded = self._make_loadable(container, _drop(option, container.taken))
            if loaded and follows_rules(self.problem, loaded, container):
                return tuple(loaded)
        return None

    def _make_loadable(
        self, container: Container, placed: list[Placed]
    ) -> list[Placed] | None:
        """Exchange boxes of the same sizes, so that there is an order to load them.

        Return None if no way was found. Without a door they stay as they are.
        """
        if container.door is None:
            return placed
        boxes = self.problem.boxes
        turned = [turn(container.door, p.region) for p in placed]
        shapes = [boxes[p.box].sizes for p in placed]
        kinds = [shapes.index(shape) for shape in shapes]
        stops = share_stops(
            turned, kinds, [boxes[p.box].stop for p in placed], self.budget
        )
        if stops is None:
            return None
        waiting: defaultdict[tuple[int, int], list[int]] = defaultdict(list)
        for p, kind in zip(reversed(placed), reversed(kinds), strict=True):
            waiting[kind, boxes[p.box].stop].append(p.box)
        return [
            p._replace(box=waiting[kind, stop].pop())
            for p, kind, stop in zip(placed, kinds, stops, strict=True)
        ]


class _Sharing:
    """All the ways to put some boxes in some containers, without repeating any.

    Write a way as the list of the containers of each box. Exchanging equal boxes, or
    equal containers, gives a way that is as good. Among those the search needs only the
    first one in alphabetical order, and in it:
    - Equal boxes are in order. If not, exchanging two of them gives an earlier list.
    - A box is in the first one of the equal containers that have the same boxes at that
      moment. If not, exchanging the two containers from that box on gives an earlier
      list.
    """

    def __init__(
        self, search: _Search, boxes: list[int], kinds: list[int], volume: int
    ) -> None:
        self.search = search
        self.boxes = boxes
        self.kinds = kinds
        self.is_certain = True
        self.contents: list[Content] = [()] * len(kinds)
        self.missing_volume = volume
        self.volumes = [search.capacities[n] for n in kinds]  # what is left
        self.weights = [search.problem.containers[n].max_weight for n in kinds]

    def place(self, number: int, first: int = 0) -> Plan | None:
        """Place the boxes from a number on. The depth is the number of boxes."""
        if number == len(self.boxes):
            return self._finish()

        search = self.search
        search.budget.spend(len(self.kinds) + 1)
        kind = self.boxes[number]
        box = search.problem.boxes[kind]

        # Where the smallest box does not fit, the room is lost.
        smallest = search.problem.boxes[self.boxes[-1]].volume
        if sum(v for v in self.volumes if v >= smallest) < self.missing_volume:
            return None

        has_groups = search.problem.has_groups
        is_next_equal = self.boxes[number + 1 : number + 2] == [kind]
        seen = set()
        for n in range(first, len(self.kinds)):
            content = self.contents[n]
            state = (self.kinds[n], content)
            weight = self.weights[n]
            if state in seen or box.volume > self.volumes[n]:
                continue
            seen.add(state)
            if weight is not None and box.weight > weight:
                continue
            if has_groups and not self._can_join(box, n):
                continue
            if not search.is_packable(self.kinds[n], (*content, kind)):
                continue

            self.contents[n] = (*content, kind)
            self.volumes[n] -= box.volume
            self.missing_volume -= box.volume
            if weight is not None:
                self.weights[n] = weight - box.weight
            plan = self.place(number + 1, n if is_next_equal else 0)
            if plan is not None:
                return plan
            self.contents[n] = content
            self.volumes[n] += box.volume
            self.missing_volume += box.volume
            self.weights[n] = weight
        return None

    def _can_join(self, box: Box, number: int) -> bool:
        """Tell if the rules about groups accept a box in one of the containers."""
        problem = self.search.problem
        if not accepts(problem.containers[self.kinds[number]], box):
            return False
        if any(problem.are_apart(box, problem.boxes[n]) for n in self.contents[number]):
            return False
        return box.group not in problem.together or not any(
            problem.boxes[n].group == box.group
            for other, content in enumerate(self.contents)
            if other != number
            for n in content
        )

    def _finish(self) -> Plan | None:
        plan = []
        for kind, content in zip(self.kinds, self.contents, strict=True):
            if content:
                placed = self.search.get_packing(kind, content)
                if placed is None:
                    self.is_certain = False
                    return None
                plan.append(Load(kind, placed))
        return tuple(plan)


# The physical rules


def _mirror(placed: list[Placed], container: Container) -> Iterator[list[Placed]]:
    """Yield a packing, and the ones like it that can be better with a door.

    The feasibility search does not give them, because without a door they are the same.
    What is taken has no mirror image.
    """
    yield placed
    if container.door is None or container.taken:
        return
    width, height, depth = container.size
    upside_down = [p._replace(y=height - p.y - p.height) for p in placed]
    yield upside_down
    for option in (placed, upside_down):
        if container.door is Door.FRONT:
            yield [p._replace(z=depth - p.z - p.depth) for p in option]
        else:
            yield [p._replace(x=width - p.x - p.width) for p in option]


def _drop(placed: Sequence[Placed], taken: Sequence[Space]) -> list[Placed]:
    """Let the boxes fall until each one is on the floor or on something."""
    fallen: list[Placed] = []
    for box in sorted(placed, key=lambda p: p.y):
        regions = (*taken, *(p.region for p in fallen))
        below = (
            region[4]
            for region in regions
            if region[4] <= box.y and _get_shared_base(region, box.region)
        )
        fallen.append(box._replace(y=max(below, default=0)))
    return fallen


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
                top <= p.y < ceiling and _get_shared_base(low.region, p.region)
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
            and (area := _get_shared_base(low.region, box.region))
        }
        contact = sum(areas.values())
        needed = problem.min_support * box.width * box.depth
        if n < first_fixed and contact < needed:
            return False
        weight = boxes[box.box].weight + held[n]
        for m, area in areas.items():
            held[m] += weight * Fraction(area, contact)
    return True


def _get_shared_base(one: Space, other: Space) -> int:
    """Return the area that two regions share when they are seen from above."""
    width = min(one[3], other[3]) - max(one[0], other[0])
    depth = min(one[5], other[5]) - max(one[2], other[2])
    return width * depth if width > 0 and depth > 0 else 0
