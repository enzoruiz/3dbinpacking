"""Makes one HTML page with a result: its data, its lists and a 3D view.

The page has everything inside and loads nothing. The files in the folder web are its
style and its program.
"""

import json
from base64 import b64encode
from collections import Counter
from collections.abc import Iterable, Sequence
from decimal import Decimal
from hashlib import sha256
from html import escape
from importlib.resources import files
from typing import TYPE_CHECKING, Any

from .models import Item
from .reasons import Reason

if TYPE_CHECKING:
    from .result import PackedBin, PackingResult

# Items of the same kind have the same color.
Kind = tuple[str, tuple[Decimal, Decimal, Decimal], Decimal]


def make_result_page(result: "PackingResult") -> str:
    summary = {
        "cost": _write(result.cost),
        "costBound": _write(result.cost_bound),
        "isOptimal": result.is_optimal,
    }
    reasons = result.unplaced_reasons
    unplaced = Counter((_get_kind(item), reasons[item]) for item in result.unplaced)
    return _make_page("Packing result", result.bins, summary, unplaced)


def make_bin_page(packed: "PackedBin") -> str:
    return _make_page(packed.bin.name, [packed], None, Counter())


def _make_page(
    title: str,
    bins: Sequence["PackedBin"],
    summary: dict[str, Any] | None,
    unplaced: Counter[tuple[Kind, Reason]],
) -> str:
    kinds: dict[Kind, int] = {}
    for packed in bins:
        for placement in packed.placements:
            kinds.setdefault(_get_kind(placement.item), len(kinds))

    data = {
        "title": title,
        "summary": summary,
        "kinds": [_describe_kind(kind) for kind in kinds],
        "bins": [_describe_bin(packed, kinds) for packed in bins],
        "unplaced": [
            {**_describe_kind(kind), "count": count, "reason": reason.value}
            for (kind, reason), count in unplaced.items()
        ],
    }

    folder = files(__package__) / "web"
    style, script, page = (
        (folder / name).read_text(encoding="ascii")
        for name in ("page.css", "page.js", "page.html")
    )
    parts = {
        "TITLE": escape(title),
        # Only this style and this program can run, whatever the names say.
        "STYLE_HASH": _get_hash(style),
        "SCRIPT_HASH": _get_hash(script),
        "STYLE": style,
        "SCRIPT": script,
        # Without "<" nothing in the data can close the element that has it.
        "DATA": json.dumps(data, separators=(",", ":")).replace("<", "\\u003c"),
    }
    # In one go, so that a name such as {{DATA}} is only text.
    pieces = page.split("{{")
    text = pieces[0]
    for piece in pieces[1:]:
        name, rest = piece.split("}}", 1)
        text += parts[name] + rest
    return text.encode("ascii", "xmlcharrefreplace").decode("ascii")


def _describe_bin(packed: "PackedBin", kinds: dict[Kind, int]) -> dict[str, Any]:
    bin = packed.bin
    # From the bottom up, so that each item comes after the ones below it.
    placements = sorted(
        packed.placements, key=lambda p: (p.position[1], p.position[2], p.position[0])
    )
    return {
        "name": bin.name,
        "size": _write_all(bin.size),
        "weight": _write(packed.total_weight),
        "maxWeight": None if bin.max_weight is None else _write(bin.max_weight),
        "usage": packed.volume_usage,
        "items": [
            [
                kinds[_get_kind(placement.item)],
                _write_all(placement.position),
                _write_all(placement.size),
                placement.rotation.name,
            ]
            for placement in placements
        ],
    }


def _get_kind(item: Item) -> Kind:
    return item.name, item.size, item.weight


def _describe_kind(kind: Kind) -> dict[str, Any]:
    name, size, weight = kind
    return {"name": str(name), "size": _write_all(size), "weight": _write(weight)}


def _write(number: Decimal) -> str:
    """Write a number exactly, without the zeros that say nothing."""
    text = f"{number:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _write_all(numbers: Iterable[Decimal]) -> list[str]:
    return [_write(number) for number in numbers]


def _get_hash(text: str) -> str:
    return "sha256-" + b64encode(sha256(text.encode("ascii")).digest()).decode("ascii")
