"""How long a search can go on."""

from time import monotonic


class BudgetExhausted(Exception):
    """The search has to stop with the best that it has."""


class Budget:
    """A limit of work, of time, or of both.

    Work is counted in units, not in seconds, so the same input always stops at the
    same point and gives the same result. Only a deadline depends on the computer.
    """

    __slots__ = ("deadline", "units")

    def __init__(self, units: float, deadline: float | None = None) -> None:
        self.units = units
        self.deadline = deadline

    def spend(self, units: float = 1) -> None:
        """Use some units, about one per simple step of an inner loop."""
        self.units -= units
        if self.units < 0:
            raise BudgetExhausted
        if self.deadline is not None and monotonic() >= self.deadline:
            raise BudgetExhausted
