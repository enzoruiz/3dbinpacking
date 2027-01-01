"""Puts the search together: a fast plan, a proof if possible, and improvements."""

from random import Random
from time import monotonic

from .bounds import Bounds, get_bounds
from .budget import Budget
from .exact import search
from .heuristics import build_plans, improve
from .problem import Plan, Problem

# Without a time limit, each step stops after some work instead of some seconds. So
# the same input gives the same result on every computer.
BUILD_UNITS = 100_000
PROOF_UNITS = 100_000
IMPROVE_UNITS = 100_000

NO_LIMIT = float("inf")


def solve(
    problem: Problem,
    time_limit: float | None = None,
    effort: float = 1,
    deadline: float | None = None,
) -> tuple[Plan, Bounds]:
    """Return a plan, and what is proved about any other plan.

    effort multiplies the work of each step. A deadline only stops before: unlike
    time_limit, it never asks for more work. Give only one of them.
    """
    if not problem.boxes:
        return (), Bounds(0, 0)

    # The quick answer comes first, so more time never gives a worse one.
    start = monotonic()
    end = deadline if time_limit is None else start + time_limit
    plan = build_plans(problem, Budget(BUILD_UNITS * effort, end))
    bounds = get_bounds(problem, _get_placed_worth(problem, plan))
    rounds = [(Budget(PROOF_UNITS * effort, end), Budget(IMPROVE_UNITS * effort, end))]
    if time_limit is not None:
        middle = start + time_limit / 2
        rounds.append((Budget(NO_LIMIT, middle), Budget(NO_LIMIT, end)))

    for number, (proof, rest) in enumerate(rounds):
        if not _is_proved(problem, plan, bounds):
            plan, bounds = search(problem, plan, bounds, proof)
        if not _is_proved(problem, plan, bounds):
            target = (
                problem.worth - bounds.worth,
                _get_target_cost(problem, plan, bounds),
            )
            before = _get_placed_worth(problem, plan)
            plan = improve(problem, plan, rest, Random(number), target)
            after = _get_placed_worth(problem, plan)
            bounds = _join(problem, bounds, get_bounds(problem, after), before == after)
    return plan, bounds


def _join(problem: Problem, old: Bounds, new: Bounds, is_same_worth: bool) -> Bounds:
    """Put together what was proved for two plans, the second one as good or better.

    With only one priority, a better plan places more volume, and the old bound of the
    cost is also for it. With more, it can place less in all.
    """
    cost = new.cost
    if is_same_worth or not problem.has_priorities:
        cost = max(old.cost, cost)
    return Bounds(min(old.worth, new.worth), cost)


def _get_target_cost(problem: Problem, plan: Plan, bounds: Bounds) -> int:
    """Return a cost that is good enough to stop, for a plan with the best worth."""
    if problem.has_priorities and _get_placed_worth(problem, plan) < bounds.worth:
        return 0  # nothing is known about the cost of a better plan
    return bounds.cost


def _get_placed_worth(problem: Problem, plan: Plan) -> int:
    return problem.worth - problem.score(plan).unplaced_worth


def _is_proved(problem: Problem, plan: Plan, bounds: Bounds) -> bool:
    cost = problem.score(plan).cost
    return bounds == (_get_placed_worth(problem, plan), cost)
