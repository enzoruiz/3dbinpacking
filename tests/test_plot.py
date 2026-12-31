"""The optional 3D view."""

import subprocess
import sys
from decimal import Decimal

import matplotlib
import pytest

from py3dbp import Axle, Balance, Bin, Door, Item, Rotation, Shelf, Space
from py3dbp.result import PackedBin, Placement

matplotlib.use("Agg")

from matplotlib import pyplot
from mpl_toolkits.mplot3d.art3d import Poly3DCollection


@pytest.fixture(autouse=True)
def close_figures():
    yield
    pyplot.close("all")


def place(item, *position, rotation=Rotation.WHD):
    return Placement(item, tuple(map(Decimal, position)), rotation)


def get_boxes(figure):
    """Return the (low, high) corners of each drawn item, in drawing axes."""
    corners = []
    for collection in figure.axes[0].collections:
        if isinstance(collection, Poly3DCollection):
            faces = [[tuple(map(float, p)) for p in face] for face in collection._faces]
            for start in range(0, len(faces), 6):
                points = [p for face in faces[start : start + 6] for p in face]
                axes = list(zip(*points, strict=True))
                corners.append((tuple(map(min, axes)), tuple(map(max, axes))))
    return corners


@pytest.mark.parametrize("rotation", Rotation)
def test_items_are_drawn_with_their_rotated_size_and_the_height_up(rotation):
    placement = place(Item("a", 1, 2, 3), 4, 5, 6, rotation=rotation)
    packed = PackedBin(Bin("bin", 9, 9, 9), (placement,))
    width, height, depth = placement.size

    assert get_boxes(packed.plot()) == [((4, 6, 5), (4 + width, 6 + depth, 5 + height))]


def test_all_the_items_of_a_bin_are_drawn():
    names = [f"item {n}" for n in range(3)]
    row = [place(Item(name, 1.5, 1, 2), n * 2, 0, 0) for n, name in enumerate(names)]
    axes = PackedBin(Bin("My bin", 5.5, 4, 3), tuple(row)).plot().axes[0]

    assert len(get_boxes(axes.figure)) == 3
    assert axes.get_title() == "My bin"
    assert [text.get_text() for text in axes.texts] == names
    assert (axes.get_xlabel(), axes.get_ylabel(), axes.get_zlabel()) == (
        "width",
        "depth",
        "height",
    )
    assert (axes.get_xlim(), axes.get_ylim(), axes.get_zlim()) == (
        (0, 5.5),
        (0, 3),
        (0, 4),
    )


def test_the_figure_can_be_saved(tmp_path):
    # A lone $ or \\ must not be read as a formula.
    placement = place(Item("$1 \\frac$", 1, 1, 1), 0, 0, 0)
    packed = PackedBin(Bin("$bin", 2, 2, 2), (placement,))
    packed.plot().savefig(tmp_path / "bin.png")

    assert (tmp_path / "bin.png").read_bytes().startswith(b"\x89PNG")


def test_an_empty_bin_can_be_drawn(tmp_path):
    figure = PackedBin(Bin("bin", "2.5", 2, 1.5), ()).plot()
    figure.savefig(tmp_path / "bin.png")

    assert get_boxes(figure) == []


def test_without_matplotlib_the_error_says_how_to_install_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "matplotlib", None)

    with pytest.raises(ImportError, match=r'pip install "py3dbp\[plot\]"'):
        PackedBin(Bin("bin", 1, 1, 1), ()).plot()


def test_only_plot_needs_matplotlib():
    code = (
        "import sys; sys.modules['matplotlib'] = None\n"
        "from py3dbp import Bin\n"
        "from py3dbp.checker import find_bin_problems\n"
        "from py3dbp.result import PackedBin\n"
        "packed = PackedBin(Bin('bin', 1, 1, 1), ())\n"
        "print(len(packed.empty_spaces()), len(find_bin_problems(packed)))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )

    assert (result.stdout, result.stderr) == ("1 1\n", "")


def test_what_is_in_the_bin_is_drawn_too():
    fixed = place(Item("safe", 2, 2, 2), 0, 0, 0)
    bin = Bin(
        "bin",
        9,
        8,
        7,
        fixed=[fixed],
        shelves=[Shelf(4, 1)],
        blocked=[Space((5, 5, 0), (4, 3, 7))],
    )
    figure = PackedBin(bin, (place(Item("a", 1, 1, 1), 3, 0, 0),)).plot()
    assert get_boxes(figure) == [
        ((3, 0, 0), (4, 1, 1)),
        ((0, 0, 0), (2, 2, 2)),
        ((0, 0, 4), (9, 7, 5)),
    ]
    assert [text.get_text() for text in figure.axes[0].texts] == ["a", "safe"]
    ends = [line.get_data_3d() for line in figure.axes[0].lines]
    sides = [
        (min(map(min, axis)), max(map(max, axis))) for axis in zip(*ends, strict=True)
    ]
    assert sides == [(5, 9), (0, 7), (5, 8)]


def get_sides(line):
    return [(min(axis), max(axis)) for axis in line.get_data_3d()]


@pytest.mark.parametrize(
    ("door", "sides"),
    [
        (Door.FRONT, [(0, 9), (7, 7), (0, 8)]),
        (Door.LEFT, [(0, 0), (0, 7), (0, 8)]),
        (Door.RIGHT, [(9, 9), (0, 7), (0, 8)]),
    ],
)
def test_the_door_is_a_frame_with_its_name(tmp_path, door, sides):
    packed = PackedBin(
        Bin("bin", 9, 8, 7, door=door), (place(Item("a", 1, 1, 1), 0, 0, 0),)
    )
    axes = packed.plot().axes[0]
    (frame,) = axes.lines
    assert get_sides(frame) == sides
    # Behind the items, so that it does not cover them.
    (items,) = (c for c in axes.collections if isinstance(c, Poly3DCollection))
    assert frame.get_zorder() < items.get_zorder()
    assert [text.get_text() for text in axes.texts] == ["a", "Door"]
    assert axes.get_legend() is None
    axes.figure.savefig(tmp_path / "bin.png")


def test_the_stops_have_a_color_and_a_legend(tmp_path):
    stops = [3, 3, 2, 1]
    items = [Item(f"{n}", 1, 1, 1, stop=stop) for n, stop in enumerate(stops)]
    truck = Bin(
        "truck", 1, 1, 5, door=Door.FRONT, fixed=[place(Item("f", 1, 1, 1), 0, 0, 4)]
    )
    packed = PackedBin(
        truck, tuple(place(item, 0, 0, n) for n, item in enumerate(items))
    )
    figure = packed.plot()
    axes = figure.axes[0]
    legend = axes.get_legend()
    assert [text.get_text() for text in legend.get_texts()] == [
        *("Stop 3", "Stop 2", "Stop 1")
    ]
    in_legend = [tuple(patch.get_facecolor()[:3]) for patch in legend.get_patches()]
    assert len(set(in_legend)) == 3

    (boxes,) = (c for c in axes.collections if isinstance(c, Poly3DCollection))
    faces = boxes._facecolor3d[:, :3]
    drawn = [faces[n * 6 : n * 6 + 6] for n in range(5)]
    assert (drawn[0] == drawn[1]).all()
    for n, color in ((0, in_legend[0]), (2, in_legend[1]), (3, in_legend[2])):
        for face in drawn[n]:  # the light changes only how dark it is
            assert face / max(face) == pytest.approx(
                [value / max(color) for value in color], abs=0.02
            )
    figure.savefig(tmp_path / "truck.png")


def test_without_a_door_the_figure_has_no_door_and_no_legend():
    packed = PackedBin(Bin("bin", 9, 8, 7), (place(Item("a", 1, 1, 1), 0, 0, 0),))
    axes = packed.plot().axes[0]
    assert list(axes.lines) == []
    assert axes.get_legend() is None
    assert [text.get_text() for text in axes.texts] == ["a"]


@pytest.mark.parametrize(
    "limits",
    [{"balance": Balance(width=(0, 1))}, {"axles": [Axle(0, 9), Axle(5, 9)]}],
)
def test_the_center_of_gravity_is_a_point_over_the_items(tmp_path, limits):
    items = (place(Item("a", 2, 2, 2, 3), 0, 0, 0), place(Item("b", 2, 2, 2), 2, 0, 0))
    truck = Bin("bin", 9, 8, 7, **limits)
    axes = PackedBin(truck, items).plot().axes[0]
    (mark,) = axes.lines
    # From the center down to the floor. The third axis is the height.
    assert [list(axis) for axis in mark.get_data_3d()] == [[1, 1], [1, 1], [1, 0]]
    (boxes,) = (c for c in axes.collections if isinstance(c, Poly3DCollection))
    assert mark.get_zorder() > boxes.get_zorder()
    assert [text.get_text() for text in axes.get_legend().get_texts()] == [
        "Center of gravity"
    ]
    axes.figure.savefig(tmp_path / "bin.png")

    # Without weight there is no center, and without limits it is not drawn.
    for packed in (PackedBin(truck, ()), PackedBin(Bin("bin", 9, 8, 7), items)):
        axes = packed.plot().axes[0]
        assert list(axes.lines) == []
        assert axes.get_legend() is None


def test_the_center_of_gravity_is_in_the_legend_of_the_stops():
    truck = Bin("bin", 9, 8, 7, door=Door.FRONT, balance=Balance(width=(0, 1)))
    packed = PackedBin(truck, (place(Item("a", 1, 1, 1, 1, stop=1), 0, 0, 0),))
    legend = packed.plot().axes[0].get_legend()
    assert [text.get_text() for text in legend.get_texts()] == [
        *("Stop 1", "Center of gravity")
    ]
