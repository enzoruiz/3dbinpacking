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
    bounds = get_bounds(problem, _get_placed_volume(problem, plan))
    rounds = [(Budget(PROOF_UNITS * effort, end), Budget(IMPROVE_UNITS * effort, end))]
    if time_limit is not None:
        middle = start + time_limit / 2
        rounds.append((Budget(NO_LIMIT, middle), Budget(NO_LIMIT, end)))

    for number, (proof, rest) in enumerate(rounds):
        if not _is_proved(problem, plan, bounds):
            plan, bounds = search(problem, plan, bounds, proof)
        if not _is_proved(problem, plan, bounds):
            target = (problem.volume - bounds.volume, bounds.cost)
            plan = improve(problem, plan, rest, Random(number), target)
            bounds = _join(
                bounds, get_bounds(problem, _get_placed_volume(problem, plan))
            )
    return plan, bounds


def _join(one: Bounds, other: Bounds) -> Bounds:
    """What was proved still holds for a plan that places more: it places enough."""
    return Bounds(min(one.volume, other.volume), max(one.cost, other.cost))


def _get_placed_volume(problem: Problem, plan: Plan) -> int:
    return problem.volume - problem.score(plan).unplaced_volume


def _is_proved(problem: Problem, plan: Plan, bounds: Bounds) -> bool:
    unplaced_volume, cost, _ = problem.score(plan)
    return problem.volume - unplaced_volume == bounds.volume and cost == bounds.cost
