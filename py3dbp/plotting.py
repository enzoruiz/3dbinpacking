from itertools import combinations, product
from typing import TYPE_CHECKING

from .models import Door
from .webpage import get_stops, has_center

if TYPE_CHECKING:
    from matplotlib.artist import Artist
    from matplotlib.figure import Figure

    from .result import PackedBin


def plot_bin(packed: "PackedBin") -> "Figure":
    """Draw a bin and its items with matplotlib, which is an optional dependency."""
    try:
        import matplotlib
        from matplotlib import pyplot
        from matplotlib.patches import Patch
    except ImportError as error:
        raise ImportError(
            'plot() needs matplotlib. Install it with: pip install "py3dbp[plot]"'
        ) from error

    # matplotlib draws its third axis up, so the height goes last.
    bin = packed.bin
    width, height, depth = float(bin.width), float(bin.height), float(bin.depth)
    colors = matplotlib.colormaps["tab20"].colors  # type: ignore[attr-defined]

    figure = pyplot.figure()
    axes = figure.add_subplot(projection="3d")

    axes.computed_zorder = False  # so the names stay in front of the boxes

    boxes = []
    for placement in (*packed.placements, *bin.fixed):
        x, z, y = map(float, placement.position)
        dx, dz, dy = map(float, placement.size)
        boxes.append((x, y, z, dx, dy, dz))
        axes.text(
            x + dx / 2,
            y + dy / 2,
            z + dz / 2,
            placement.item.name,
            ha="center",
            va="center",
            fontsize="small",
            parse_math=False,
            zorder=2,
        )

    items = [colors[n % len(colors)] for n in range(len(packed.placements))]
    stops = get_stops(packed)
    legend: list[Artist] = []
    order = sorted({stop for stop in stops if stop is not None}, reverse=True)
    if order:
        # From dark to light, so that they are different for all eyes.
        ramp = matplotlib.colormaps["viridis"]
        last = max(1, len(order) - 1)
        of_stop = {stop: ramp(0.2 + 0.8 * n / last)[:3] for n, stop in enumerate(order)}
        items = ["silver" if stop is None else of_stop[stop] for stop in stops]
        legend += [
            Patch(facecolor=color, edgecolor="black", label=f"Stop {stop}")
            for stop, color in of_stop.items()
        ]

    if boxes:
        # In a single call, so that matplotlib sorts what is in front.
        axes.bar3d(
            *zip(*boxes, strict=True),
            color=[*items, *["dimgray"] * len(bin.fixed)],
            alpha=0.6,
            edgecolor="black",
            linewidth=0.5,
            zorder=1,
        )

    for shelf in bin.shelves:
        place = 0, 0, float(shelf.height), width, depth, float(shelf.thickness)
        axes.bar3d(*place, color="peru", alpha=0.25, edgecolor="peru", zorder=1)
    for zone in bin.blocked:
        x, z, y = map(float, zone.position)
        dx, dz, dy = map(float, zone.size)
        corners = list(product((x, x + dx), (y, y + dy), (z, z + dz)))
        # The edges, and the diagonals of each side.
        for one, other in combinations(corners, 2):
            changes = sum(a != b for a, b in zip(one, other, strict=True))
            if changes < 3:
                ends = zip(one, other, strict=True)
                axes.plot(*ends, color="firebrick", linewidth=0.7, linestyle="--")

    if bin.door is not None:
        around = (0, 1, 1, 0, 0), (0, 0, 1, 1, 0)
        if bin.door is Door.FRONT:
            xs, ys = [width * part for part in around[0]], [depth] * 5
        else:
            xs = [width if bin.door is Door.RIGHT else 0.0] * 5
            ys = [depth * part for part in around[0]]
        zs = [height * part for part in around[1]]
        # Behind the items, to not cover them.
        axes.plot(xs, ys, zs, color="mediumvioletred", linewidth=4, zorder=0.5)
        axes.text(
            sum(xs[:2]) / 2,
            sum(ys[:2]) / 2,
            height * 1.07,
            "Door",
            ha="center",
            va="bottom",
            color="mediumvioletred",
            weight="bold",
        )

    center = packed.center_of_gravity if has_center(packed) else None
    if center is not None:
        x, z, y = center
        # Over the items, with a thin line down to its place on the floor.
        legend += axes.plot(
            [x, x],
            [y, y],
            [z, 0],
            color="black",
            linewidth=1,
            marker="o",
            markerfacecolor="white",
            markeredgewidth=2,
            markevery=[0],
            label="Center of gravity",
            zorder=3,
        )
    if legend:
        axes.legend(handles=legend, loc="upper left", bbox_to_anchor=(-0.25, 1))

    axes.set(xlim=(0, width), ylim=(0, depth), zlim=(0, height))
    axes.set(xlabel="width", ylabel="depth", zlabel="height")
    axes.set_box_aspect((width, depth, height))
    axes.set_title(bin.name, parse_math=False)

    return figure
