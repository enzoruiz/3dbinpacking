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
BUILD_UNITS = 1_000_000
PROOF_UNITS = 300_000
IMPROVE_UNITS = 1_000_000

NO_LIMIT = float("inf")


def solve(problem: Problem, time_limit: float | None = None) -> tuple[Plan, Bounds]:
    """Return a plan, and what is proved about any other plan."""
    if not problem.boxes:
        return (), Bounds(0, 0)

    if time_limit is None:
        build = Budget(BUILD_UNITS)
        proof = Budget(PROOF_UNITS)
        rest = Budget(IMPROVE_UNITS)
    else:
        start = monotonic()
        build = Budget(BUILD_UNITS, start + time_limit)
        proof = Budget(NO_LIMIT, start + time_limit / 2)
        rest = Budget(NO_LIMIT, start + time_limit)

    plan = build_plans(problem, build)
    bounds = get_bounds(problem, _get_placed_volume(problem, plan))
    if not _is_proved(problem, plan, bounds):
        plan, bounds = search(problem, plan, bounds, proof)
    if not _is_proved(problem, plan, bounds):
        target = (problem.volume - bounds.volume, bounds.cost)
        plan = improve(problem, plan, rest, Random(0), target)

    # What was proved still holds: a plan that places more is one that places enough.
    last = get_bounds(problem, _get_placed_volume(problem, plan))
    return plan, Bounds(min(bounds.volume, last.volume), max(bounds.cost, last.cost))


def _get_placed_volume(problem: Problem, plan: Plan) -> int:
    return problem.volume - problem.score(plan).unplaced_volume


def _is_proved(problem: Problem, plan: Plan, bounds: Bounds) -> bool:
    unplaced_volume, cost, _ = problem.score(plan)
    return problem.volume - unplaced_volume == bounds.volume and cost == bounds.cost
