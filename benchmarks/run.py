"""Measure py3dbp, and compare it with version 1.x.

python benchmarks/run.py                           all the groups, 20 cases of each
python benchmarks/run.py cut-50 thpack9 --cases 5  only some of them
python benchmarks/run.py --time-limit 10           with more time
python benchmarks/run.py --old DIR                 measure 1.x instead

To have 1.x in DIR: pip install --target DIR py3dbp==1.4.1

Every answer goes through the independent check, also those of 1.x.
"""

import argparse
import importlib.util
import sys
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from statistics import mean
from time import perf_counter
from typing import Any

from cases import GROUPS, Case

from py3dbp import (
    PackedBin,
    Placement,
    Rotation,
    find_bin_problems,
    pack,
)


@dataclass(frozen=True)
class Measure:
    seconds: float
    bins: int
    cost: float
    fill: float  # of the fullest bin, from 0 to 1
    unplaced: int
    is_optimal: bool
    is_valid: bool


def measure(case: Case, time_limit: float | None) -> Measure:
    start = perf_counter()
    result = pack(
        case.items, case.bins, goal=case.goal, time_limit=time_limit, **case.options
    )
    seconds = perf_counter() - start
    return describe(
        seconds,
        result.bins,
        len(result.unplaced),
        result.is_optimal,
        result.is_valid,
    )


def measure_old(case: Case, folder: str) -> Measure:
    old = load_old(folder)
    packer = old.Packer()
    for bin in case.bins:
        packer.add_bin(old.Bin(bin.name, *bin.size, bin.max_weight or 10**9))
    given = {}
    for item in case.items:
        rotations = [list(Rotation).index(rotation) for rotation in item.rotations]
        copy = old.Item(
            item.name,
            *item.size,
            item.weight,
            allowed_rotations=rotations,
            stackable=item.stackable,
            max_weight_on_top=item.max_weight_on_top,
        )
        given[id(copy)] = item
        packer.add_item(copy)

    start = perf_counter()
    packer.pack(bigger_first=True, distribute_items=True, **case.options)
    seconds = perf_counter() - start

    # In 1.x the bins do not keep the order of the list, but they keep their name.
    bins = {bin.name: bin for bin in case.bins}
    packed = [
        PackedBin(
            bins[used.name],
            tuple(
                Placement(
                    given[id(item)],
                    tuple(item.position),
                    list(Rotation)[item.rotation_type],
                )
                for item in used.items
            ),
        )
        for used in packer.bins
        if used.items
    ]
    placed = sum(len(used.placements) for used in packed)
    support = case.options.get("min_support", 0)
    is_valid = not any(find_bin_problems(used, support) for used in packed)
    return describe(seconds, packed, len(case.items) - placed, False, is_valid)


def load_old(folder: str) -> Any:
    """Import 1.x with another name, so both versions can be in memory."""
    name = "py3dbp_1"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, Path(folder) / "py3dbp" / "__init__.py"
        )
        assert spec and spec.loader
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


def describe(
    seconds: float,
    bins: Iterable[PackedBin],
    unplaced: int,
    is_optimal: bool,
    is_valid: bool,
) -> Measure:
    bins = list(bins)
    return Measure(
        seconds,
        len(bins),
        float(sum(packed.bin.cost for packed in bins)),
        max((packed.volume_usage for packed in bins), default=0.0),
        unplaced,
        is_optimal,
        is_valid,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("groups", nargs="*", metavar="group", help=", ".join(GROUPS))
    parser.add_argument("--cases", type=int, default=20, help="of each group")
    parser.add_argument("--time-limit", type=float, help="seconds for each case")
    parser.add_argument("--old", metavar="DIR", help="measure the 1.x that is there")
    parser.add_argument("--jobs", type=int, default=1, help="cases at the same time")
    arguments = parser.parse_args()
    if unknown := set(arguments.groups) - set(GROUPS):
        parser.error(f"unknown groups: {', '.join(sorted(unknown))}")

    if arguments.old and arguments.time_limit:
        parser.error("1.x has no time limit")

    if arguments.old:
        run = partial(measure_old, folder=arguments.old)
    else:
        run = partial(measure, time_limit=arguments.time_limit)

    print(
        "| Group | Cases | Fullest bin | Bins | Cost | Unplaced | Optimal | Invalid |",
        end="",
    )
    print(" Mean time | Longest |")
    print("|---" * 10 + "|")
    with ProcessPoolExecutor(arguments.jobs) as pool:
        for name in arguments.groups or GROUPS:
            measures = list(pool.map(run, GROUPS[name](arguments.cases)))
            cells = [
                name,
                len(measures),
                f"{mean(m.fill for m in measures):.1%}",
                f"{mean(m.bins for m in measures):.2f}",
                f"{mean(m.cost for m in measures):.2f}",
                f"{mean(m.unplaced for m in measures):.1f}",
                sum(m.is_optimal for m in measures),
                sum(not m.is_valid for m in measures),
                f"{mean(m.seconds for m in measures):.2f} s",
                f"{max(m.seconds for m in measures):.2f} s",
            ]
            print("| " + " | ".join(map(str, cells)) + " |", flush=True)


if __name__ == "__main__":
    main()
