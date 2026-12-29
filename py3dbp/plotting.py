from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from matplotlib.figure import Figure

    from .result import PackedBin


def plot_bin(packed: "PackedBin") -> "Figure":
    """Draw a bin and its items with matplotlib, which is an optional dependency."""
    try:
        import matplotlib
        from matplotlib import pyplot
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
    for placement in packed.placements:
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

    if boxes:
        # In a single call, so that matplotlib sorts what is in front.
        axes.bar3d(
            *zip(*boxes, strict=True),
            color=[colors[n % len(colors)] for n in range(len(boxes))],
            alpha=0.6,
            edgecolor="black",
            linewidth=0.5,
            zorder=1,
        )

    axes.set(xlim=(0, width), ylim=(0, depth), zlim=(0, height))
    axes.set(xlabel="width", ylabel="depth", zlabel="height")
    axes.set_box_aspect((width, depth, height))
    axes.set_title(bin.name, parse_math=False)

    return figure
