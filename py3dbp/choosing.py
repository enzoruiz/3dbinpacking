"""Chooses which sizes of bin to have, for some orders."""

from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from fractions import Fraction
from math import ceil
from operator import index
from time import monotonic
from typing import SupportsIndex

from ._numbers import Number, from_fraction
from ._search.budget import Budget, BudgetExhausted
from ._search.problem import get_unit, make_problem
from .models import Bin, Goal, Item
from .packing import (
    PackingError,
    Rules,
    check_stops,
    pack_unchecked,
    read_rules,
    read_time_limit,
)
from .result import BinChoice, PackingResult

# Without a time limit, the search stops after some work instead of some seconds.
EFFORT = 0.1  # for each order and group of sizes: 1 is what pack() does
UNITS = 3_000_000
UNITS_TO_PACK = 3_000  # how much packing one order counts
MOST_ROUNDS = 10  # it usually ends before, when nothing is better

# How many orders are not complete, what the others cost, and how many sizes.
_Value = tuple[int, int, int]


def choose_bins(
    orders: Iterable[Iterable[Item]],
    bins: Iterable[Bin],
    sizes: int,
    *,
    min_support: Number = 0,
    time_limit: float | None = None,
    apart: Iterable[tuple[str, str]] = (),
    together: Iterable[str] = (),
) -> BinChoice:
    """Choose which bins to have, so that some orders cost less.

    Each order has the items that are sent together: past orders say what the next ones
    will be like. bins has the ones that can be chosen, each with its cost. sizes is how
    many of them to have, at most. There are as many as needed of each chosen one.

    The best choice has the most orders with a place for all their items, and then the
    lowest cost for those.

    min_support, apart and together are the same as in pack(), for each order. With
    time_limit, it looks for a better choice, or for the proof that there is none, for
    up to that many seconds. The first choice always finishes.
    """
    owner = "choose_bins()"
    read = []
    for order in orders:
        if isinstance(order, Item):
            raise TypeError(f"{owner}: each order is a list of items, got {order!r}")
        read.append(tuple(order))
    bins = tuple(bins)
    for things, kind in ((bins, Bin), *((order, Item) for order in read)):
        for thing in things:
            if not isinstance(thing, kind):
                raise TypeError(f"expected {kind.__name__} objects, got {thing!r}")
    candidates = tuple(dict.fromkeys(bins))
    for bin in candidates:
        if bin.fixed:
            raise ValueError(f"{owner}: {bin.name} has fixed items, and it must be new")
    if isinstance(sizes, bool) or not isinstance(sizes, SupportsIndex):
        raise ValueError(f"{owner}: sizes must be a whole number, got {sizes!r}")
    sizes = index(sizes)
    if sizes < 1:
        raise ValueError(f"{owner}: sizes must be 1 or more, got {sizes}")

    rules = read_rules(owner, candidates, min_support, apart, together)
    for items in read:
        check_stops(owner, items, candidates)
    limit = read_time_limit(owner, time_limit)
    end = None if limit is None else monotonic() + limit

    search = _Search(read, candidates, min(sizes, len(candidates)), rules)
    chosen, is_optimal = search.run(end)
    choice = BinChoice(
        orders=tuple(read),
        candidates=candidates,
        sizes=sizes,
        bins=tuple(search.get_bins(chosen)),
        results=tuple(search.get_results(read, chosen)),
        is_optimal=is_optimal,
    )
    if problems := choice.check():
        raise PackingError("; ".join(problems))
    return choice


class _Order:
    """One order, that can be many times, and all that is known about it.

    A group of sizes is a number: its bit n tells if it has the candidate n. Each fact
    about a group says something about others:

    - A packing is also good for any group that has the sizes that it uses.
    - What no packing can do with a group, no packing can do with a part of it.
    """

    def __init__(self, items: tuple[Item, ...], number: int) -> None:
        self.items = items
        self.number = number
        self.hosts: list[int] = []  # for each different item, the sizes that hold it
        self.useful = 0  # the sizes that hold some item
        self.packings: dict[int, tuple[int, PackingResult]] = {}  # by sizes used
        self.bounds: dict[int, int] = {}  # no packing with that group costs less
        self.impossible: list[int] = []  # no packing with that group has all the items
        self.efforts: dict[int, float] = {}  # what was already tried
        self.lowest_costs: dict[int, int | None] = {}  # what _get_lowest_cost() found
        self.known: dict[int, tuple[int, int] | None] = {}  # what get_best() found

    def get_best(self, group: int) -> tuple[int, int] | None:
        """Return the lowest known cost with a group, and the sizes that it uses."""
        group &= self.useful
        if group not in self.known:
            self.known[group] = min(
                (
                    (cost, used)
                    for used, (cost, _) in self.packings.items()
                    if used & ~group == 0
                ),
                key=lambda pair: (pair[0], pair[1].bit_count(), pair[1]),
                default=None,
            )
        return self.known[group]


class _Search:
    def __init__(
        self,
        orders: Sequence[tuple[Item, ...]],
        candidates: tuple[Bin, ...],
        sizes: int,
        rules: Rules,
    ) -> None:
        self.candidates = candidates
        self.sizes = sizes
        self.rules = rules
        self.unit = get_unit(Fraction(bin.cost) for bin in candidates)
        self.costs = [int(Fraction(bin.cost) / self.unit) for bin in candidates]
        self.per_volume = [
            cost / Fraction(bin.volume)
            for cost, bin in zip(self.costs, candidates, strict=True)
        ]
        # A bin that holds no weight only holds items without it: nothing to learn.
        self.per_weight = [
            cost / Fraction(bin.max_weight) if bin.max_weight else Fraction(0)
            for cost, bin in zip(self.costs, candidates, strict=True)
        ]
        self.budget = Budget(float("inf"))  # the first choice always finishes
        self.effort = EFFORT

        # Equal orders are packed once. The order of the items does not matter.
        same: dict[frozenset[tuple[Item, int]], list[tuple[Item, ...]]] = {}
        for items in orders:
            same.setdefault(_get_key(items), []).append(items)
        self.orders = {key: _Order(equal[0], len(equal)) for key, equal in same.items()}
        self.heaviest = sorted(self.orders.values(), key=lambda o: -o.number)
        self.empty_value = sum(1 for items in orders if items), 0, 0
        self.best = self.empty_value
        self.chosen = 0
        self._find_hosts()

    def _find_hosts(self) -> None:
        hosts: dict[Item, int] = {}
        for order in self.heaviest:
            for item in dict.fromkeys(order.items):
                if item not in hosts:
                    hosts[item] = sum(
                        1 << n
                        for n, bin in enumerate(self.candidates)
                        if make_problem([item], [bin]).boxes
                    )
                order.useful |= hosts[item]
                order.hosts.append(hosts[item])
            order.hosts = list(dict.fromkeys(order.hosts))

    def run(self, end: float | None) -> tuple[int, bool]:
        """Return the best group of sizes, and if it is proved to be the best."""
        everything = (1 << len(self.candidates)) - 1
        for order in self.heaviest:
            for n in _get_bits(order.useful):
                self._pack(order, 1 << n)
            self._pack(order, everything)

        self._accept(self._climb())

        self.budget = Budget(UNITS, end)
        is_proved = False
        while True:
            try:
                self._improve()
                is_proved = self._look_at_all()
            except BudgetExhausted:
                pass
            self._tidy()
            # It is also a proof if not even with all the sizes it can be better.
            is_proved = is_proved or self._get_lowest(everything) >= self.best[:2]
            if is_proved or end is None or monotonic() >= end:
                return self.chosen, is_proved
            self.effort *= 4
            self.budget = Budget(float("inf"), end)

    # Groups of sizes

    def _get_value(self, group: int) -> tuple[_Value, int]:
        """Return how good a group is with what is known, and the sizes that it uses."""
        incomplete = cost = used = 0
        for order in self.heaviest:
            if order.items:
                if (best := order.get_best(group)) is None:
                    incomplete += order.number
                else:
                    cost += best[0] * order.number
                    used |= best[1]
        return (incomplete, cost, used.bit_count()), used

    def _get_lowest(self, group: int) -> tuple[int, int]:
        """Return a value that no group with only these sizes can be under."""
        incomplete = cost = 0
        for order in self.heaviest:
            lowest = self._get_lowest_cost(order, group)
            if lowest is None:
                incomplete += order.number
            else:
                cost += lowest * order.number
        return incomplete, cost

    def _accept(self, group: int) -> None:
        value, used = self._get_value(group)
        if value < self.best:
            self.best, self.chosen = value, used

    def _climb(self) -> int:
        """Change the sizes while it helps, with the packings that are known."""
        group = 0
        value = self.empty_value
        while True:
            for find_options in (self._find_steps, self._find_jumps):
                options = find_options(group)
                self.budget.spend(len(options) * len(self.heaviest))
                best = min(
                    ((self._get_value(option)[0], option) for option in options),
                    default=(value, group),
                )
                if best[0] < value:
                    value, group = best
                    break
            else:
                return group

    def _find_steps(self, group: int) -> list[int]:
        """Return the groups with one more size, or with one changed for another."""
        missing = [n for n in range(len(self.costs)) if not group >> n & 1]
        steps = [
            group & ~(1 << old) | 1 << n for old in _get_bits(group) for n in missing
        ]
        if group.bit_count() < self.sizes:
            steps += [group | 1 << n for n in missing]
        return steps

    def _find_jumps(self, group: int) -> list[int]:
        """Return the groups that can hold an order that needs several more sizes."""
        jumps = {group | used for order in self.heaviest for used in order.packings}
        return [jump for jump in jumps if jump.bit_count() <= self.sizes]

    def _improve(self) -> None:
        """Choose with what is known, and pack to know more, while it helps."""
        for _ in range(MOST_ROUNDS):
            before = self.best
            group = self._climb()
            for order in self.heaviest:
                self._try(order, group)
            self._accept(group)
            if self.best >= before:
                return

    def _look_at_all(self) -> bool:
        """Look at every group that can be better. Tell if none is left in doubt."""
        doubts = []

        def look(chosen: int, first: int, missing: int, size: int) -> None:
            rest = (1 << len(self.candidates)) - (1 << first) if missing else 0
            self.budget.spend(len(self.heaviest))
            lowest = self._get_lowest(chosen | rest)
            if (*lowest, size) >= self.best:
                return
            if missing:
                for n in range(first, len(self.candidates) - missing + 1):
                    look(chosen | 1 << n, n + 1, missing - 1, size)
                return

            for order in self.heaviest:
                if self._try(order, chosen):
                    lowest = self._get_lowest(chosen)
                    if (*lowest, size) >= self.best:
                        return
            self._accept(chosen)
            doubts.append(lowest)

        for size in range(1, self.sizes + 1):
            look(0, 0, size, size)
        return all(lowest >= self.best[:2] for lowest in doubts)

    def _tidy(self) -> None:
        """Take out the sizes that no complete order uses, and pack with the rest."""
        while True:
            for order in self.heaviest:
                self._pack(order, self.chosen)
            value, used = self._get_value(self.chosen)
            if value == self.best:
                return
            self.best, self.chosen = value, used

    # One order

    def _get_lowest_cost(self, order: _Order, group: int) -> int | None:
        """Return a cost that no packing can be under, or None if there is none."""
        group &= order.useful
        if group not in order.lowest_costs:
            order.lowest_costs[group] = self._find_lowest_cost(order, group)
        return order.lowest_costs[group]

    def _find_lowest_cost(self, order: _Order, group: int) -> int | None:
        if not order.items:
            return 0
        if any(not hosts & group for hosts in order.hosts):
            return None
        if any(group & ~other == 0 for other in order.impossible):
            return None

        # With only one size, what is known of it. With more, at least one of each.
        ways = [
            order.bounds.get(1 << n, 0)
            for n in _get_bits(group)
            if 1 << n not in order.impossible
        ]
        if group.bit_count() > 1:
            sizes = list(_get_bits(group))
            volume = sum(Fraction(item.volume) for item in order.items)
            weight = sum(Fraction(item.weight) for item in order.items)
            ways.append(
                max(
                    sum(sorted(self.costs[n] for n in sizes)[:2]),
                    ceil(volume * min(self.per_volume[n] for n in sizes)),
                    ceil(weight * min(self.per_weight[n] for n in sizes)),
                    *(
                        min(self.costs[n] for n in _get_bits(hosts & group))
                        for hosts in order.hosts
                    ),
                )
            )
        if not ways:
            return None
        known = (cost for other, cost in order.bounds.items() if group & ~other == 0)
        return max(min(ways), max(known, default=0))

    def _try(self, order: _Order, group: int) -> bool:
        """Pack an order if it can still be better. Tell if something was done."""
        lowest = self._get_lowest_cost(order, group)
        best = order.get_best(group)
        if lowest is None or (best is not None and best[0] <= lowest):
            return False
        if order.efforts.get(group & order.useful, 0) >= self.effort:
            return False
        self.budget.spend(UNITS_TO_PACK)
        self._pack(order, group)
        return True

    def _pack(self, order: _Order, group: int) -> None:
        """Pack an order with a group of sizes, and write down what it teaches."""
        group &= order.useful
        if not group or order.efforts.get(group, 0) >= self.effort:
            return
        result = pack_unchecked(
            order.items,
            self._repeat(order.items, group),
            Goal.FEWEST_BINS,
            self.rules,
            effort=self.effort,
            deadline=self.budget.deadline,
        )
        order.efforts[group] = self.effort
        order.lowest_costs.clear()
        order.known.clear()

        bound = ceil(Fraction(result.cost_bound) / self.unit)
        order.bounds[group] = max(bound, order.bounds.get(group, 0))
        if result.is_complete:
            cost = int(Fraction(result.cost) / self.unit)
            bins = {packed.bin for packed in result.bins}
            used = sum(1 << n for n, b in enumerate(self.candidates) if b in bins)
            if used not in order.packings or cost < order.packings[used][0]:
                order.packings[used] = cost, result
        elif Fraction(result.volume_bound) < sum(
            Fraction(item.volume) for item in order.items
        ):
            order.impossible.append(group)

    # The answer

    def get_bins(self, group: int) -> list[Bin]:
        return [self.candidates[n] for n in _get_bits(group)]

    def _repeat(self, items: tuple[Item, ...], group: int) -> tuple[Bin, ...]:
        """Return enough bins of each size: each one has an item at least."""
        return tuple(bin for bin in self.get_bins(group) for _ in items)

    def get_results(
        self, orders: Sequence[tuple[Item, ...]], group: int
    ) -> Iterator[PackingResult]:
        incomplete: dict[int, PackingResult] = {}
        for items in orders:
            order = self.orders[_get_key(items)]
            bins = self._repeat(items, group)
            if items and (best := order.get_best(group)) is not None:
                _, result = order.packings[best[1]]
                lowest = self._get_lowest_cost(order, group)
                assert lowest is not None
                cost_bound = from_fraction(lowest * self.unit)
                yield replace(
                    result, items=items, given_bins=bins, cost_bound=cost_bound
                )
                continue
            if id(order) not in incomplete:
                # With a time limit, self.effort can be large, and the time is over.
                incomplete[id(order)] = pack_unchecked(
                    order.items,
                    bins,
                    Goal.FEWEST_BINS,
                    self.rules,
                    effort=EFFORT,
                    deadline=self.budget.deadline,
                )
            yield replace(incomplete[id(order)], items=items)


def _get_key(items: tuple[Item, ...]) -> frozenset[tuple[Item, int]]:
    return frozenset(Counter(items).items())


def _get_bits(number: int) -> Iterator[int]:
    n = 0
    while number:
        if number & 1:
            yield n
        number >>= 1
        n += 1
