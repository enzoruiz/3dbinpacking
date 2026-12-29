"""The optional 3D view."""

import subprocess
import sys

import matplotlib
import pytest

from py3dbp import Bin, Item, Packer, RotationType

matplotlib.use("Agg")

from matplotlib import pyplot
from mpl_toolkits.mplot3d.art3d import Poly3DCollection


@pytest.fixture(autouse=True)
def close_figures():
    yield
    pyplot.close("all")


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


@pytest.mark.parametrize("rotation", RotationType.ALL)
def test_items_are_drawn_with_their_rotated_size_and_the_height_up(rotation):
    bin = Bin("bin", 9, 9, 9, 9)
    item = Item("a", 1, 2, 3, 1, [rotation])
    assert bin.put_item(item, [4, 5, 6])
    width, height, depth = item.get_dimension()

    assert get_boxes(bin.plot()) == [((4, 6, 5), (4 + width, 6 + depth, 5 + height))]


def test_all_items_of_a_packed_bin_are_drawn():
    packer = Packer()
    packer.add_bin(Bin("My bin", 5.5, 4, 3, 99))
    packer.items = [Item(f"item {n}", 1.5, 1, 2, 1) for n in range(5)]
    packer.pack(min_support=1)
    bin = packer.bins[0]
    before = packer.to_dict()
    axes = bin.plot().axes[0]

    assert len(bin.items) == len(get_boxes(axes.figure)) == 5
    assert axes.get_title() == "My bin"
    assert [text.get_text() for text in axes.texts] == [i.name for i in bin.items]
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
    assert packer.to_dict() == before


def test_the_figure_can_be_saved(tmp_path):
    bin = Bin("$bin", 2, 2, 2, 9)  # a lone $ or \ must not be read as a formula
    bin.put_item(Item("$1 \\frac$", 1, 1, 1, 1), [0, 0, 0])
    bin.plot().savefig(tmp_path / "bin.png")

    assert (tmp_path / "bin.png").read_bytes().startswith(b"\x89PNG")


def test_an_empty_bin_that_was_not_packed_can_be_drawn(tmp_path):
    figure = Bin("bin", "2.5", 2, 1.5, 9).plot()
    figure.savefig(tmp_path / "bin.png")

    assert get_boxes(figure) == []


def test_without_matplotlib_the_error_says_how_to_install_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "matplotlib", None)

    with pytest.raises(ImportError, match=r'pip install "py3dbp\[plot\]"'):
        Bin("bin", 1, 1, 1, 1).plot()


def test_packing_does_not_need_matplotlib():
    code = (
        "import sys; sys.modules['matplotlib'] = None\n"
        "from py3dbp import Bin, Item, Packer\n"
        "packer = Packer()\n"
        "packer.add_bin(Bin('bin', 1, 1, 1, 1))\n"
        "packer.add_item(Item('item', 1, 1, 1, 1))\n"
        "packer.pack()\n"
        "print(len(packer.bins[0].items))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True
    )

    assert (result.stdout, result.stderr) == ("1\n", "")
