"""The web page of a result: its data, and what it does in a real browser."""

import html
import json
import os
import random
import re
import subprocess
import sys
from decimal import Decimal
from time import perf_counter

import pytest
from browser import CHROME, Browser
from matplotlib import image

from py3dbp import (
    Axle,
    Balance,
    Bin,
    Door,
    Goal,
    Item,
    PackedBin,
    PackingResult,
    Placement,
    Rotation,
    Shelf,
    Space,
    pack,
)

FIXED = [Rotation.WHD]


def put(item, x, y, z):
    return Placement(item, (Decimal(x), Decimal(y), Decimal(z)), Rotation.WHD)


def make_result(bins, unplaced=()):
    items = [placement.item for packed in bins for placement in packed.placements]
    return PackingResult(
        items=(*items, *unplaced),
        given_bins=tuple(packed.bin for packed in bins),
        bins=tuple(bins),
        unplaced=tuple(unplaced),
        goal=Goal.FEWEST_BINS,
        min_support=Decimal(0),
        cost_bound=Decimal(1),
        volume_bound=Decimal(1000),
    )


def read_data(page):
    (text,) = re.findall(
        r'<script type="application/json" id="data">(.*?)</script>', page, re.DOTALL
    )
    return json.loads(text)


# One cube on another, at the back on the left, and a tower in front of both.
LOW = Item("low", 4, 4, 4, 2, rotations=FIXED)
HIGH = Item("high", 4, 4, 4, 1, rotations=FIXED)
FRONT = Item("front", 4, 8, 4, 3, rotations=FIXED)
SCENE = PackedBin(
    Bin("crate", 10, 10, 10, 20),
    (put(HIGH, 0, 4, 0), put(FRONT, 0, 0, 4), put(LOW, 0, 0, 0)),
)
OTHER = PackedBin(Bin("bag", 5, 5, 5), (put(LOW, 0, 0, 0),))


# The text of the page


def test_the_page_is_complete_ascii_and_always_the_same():
    items = [Item("Caja ñandú 箱", 1, 2, 3)] * 3
    page = pack(items, [Bin("caja", 4, 4, 4)]).to_html()

    assert page.startswith("<!DOCTYPE html>")
    assert page.rstrip().endswith("</html>")
    assert "{{" not in page
    assert page.isascii()
    assert page == pack(items, [Bin("caja", 4, 4, 4)]).to_html()
    assert read_data(page)["kinds"][0]["name"] == "Caja ñandú 箱"


def test_the_page_loads_nothing():
    page = SCENE.to_html()
    assert "default-src 'none'" in page
    for text in ("http:", "https:", "src=", "@import", "url(", "fetch(", "import("):
        assert text not in page


@pytest.mark.parametrize(
    "name", ["</script><script>alert(1)</script>", "<!--<script>", "{{DATA}}", "&lt;"]
)
def test_a_name_is_only_text(name):
    packed = PackedBin(Bin(name, 2, 2, 2), (put(Item(name, 1, 1, 1), 0, 0, 0),))
    page = packed.to_html()
    data = read_data(page)

    assert data["title"] == data["bins"][0]["name"] == data["kinds"][0]["name"] == name
    assert f"<title>{html.escape(name)}</title>" in page
    assert page.count("<script") == SCENE.to_html().count("<script")


def test_the_numbers_are_exact():
    item = Item("a", "0.1", "12345678901234567890.5", "2.50", "1e-20", rotations=FIXED)
    size = Bin("b", 1, "1e30", 3, "7.0", cost="2.10")
    data = read_data(PackedBin(size, (put(item, "0.30", 0, 0),)).to_html())

    assert data["summary"] is None
    assert data["kinds"][0]["weight"] == "0.00000000000000000001"
    (packed,) = data["bins"]
    assert packed["size"] == ["1", "1" + "0" * 30, "3"]
    assert packed["maxWeight"] == "7"
    assert "cost" not in packed  # the page does not show it, so it does not have it
    assert packed["items"] == [
        [0, ["0.3", "0", "0"], ["0.1", "12345678901234567890.5", "2.5"], "WHD"]
    ]


def test_the_data_of_a_result():
    left = Item("left", 9, 9, 9)
    data = read_data(make_result([SCENE, OTHER], [left, LOW, left]).to_html())

    assert data["summary"] == {"cost": "2", "costBound": "1", "isOptimal": False}
    # The same kind in two bins is one kind, so it has one color.
    assert [kind["name"] for kind in data["kinds"]] == ["high", "front", "low"]
    assert data["bins"][1]["items"][0][0] == 2
    assert data["bins"][1]["maxWeight"] is None
    assert [(o["name"], o["count"], o["reason"]) for o in data["unplaced"]] == [
        ("left", 2, "no room was found for it"),
        ("low", 1, "no room was found for it"),
    ]


@pytest.mark.parametrize("seed", range(10))
def test_an_item_comes_after_the_ones_below_it(seed):
    rng = random.Random(seed)
    items = [Item(str(n), *(rng.randint(1, 5) for _ in range(3))) for n in range(30)]
    result = pack(items, [Bin("box", 8, 8, 8)] * 9, min_support=0.6)

    for packed in read_data(result.to_html())["bins"]:
        boxes = [
            [*map(int, position), *map(int, size)]
            for _, position, size, _ in packed["items"]
        ]
        for n, (x, y, z, width, _, depth) in enumerate(boxes):
            for x2, y2, z2, width2, height2, depth2 in boxes[n + 1 :]:
                overlaps = x < x2 + width2 and x2 < x + width
                overlaps = overlaps and z < z2 + depth2 and z2 < z + depth
                assert not overlaps or y2 + height2 > y


def test_a_page_with_many_items_is_small_and_fast():
    placements = tuple(
        put(Item(f"item {n}", 1, 1, 1, 1), n % 10, n // 100, n // 10 % 10)
        for n in range(1000)
    )
    packed = PackedBin(Bin("box", 10, 10, 10), placements)
    start = perf_counter()
    page = packed.to_html()

    assert perf_counter() - start < 1  # about 0.01 s
    assert len(page) < 1_000_000


def test_the_page_does_not_need_matplotlib():
    code = (
        "import sys; sys.modules['matplotlib'] = None\n"
        "from py3dbp import *\n"
        "print(len(pack([Item('a', 1, 1, 1)], [Bin('b', 1, 1, 1)]).to_html()))"
    )
    answer = subprocess.run([sys.executable, "-c", code], capture_output=True)
    assert answer.returncode == 0, answer.stderr
    assert int(answer.stdout) > 1000


# In the browser. CI always has Chrome, so there these tests always run.

needs_chrome = pytest.mark.skipif(
    not CHROME and not os.environ.get("CI"), reason="needs Chrome, on Linux or macOS"
)


@pytest.fixture(scope="module", params=["webgl", "without webgl"])
def browser(request):
    """Many browsers have no WebGL, and there the page has to do the same."""
    options = ["--disable-3d-apis"] if request.param == "without webgl" else []
    browser = Browser(*options)
    has_webgl = "!!document.createElement('canvas').getContext('webgl2')"
    assert browser.run(has_webgl) == (not options)
    yield browser
    browser.close()


def take_photo(browser, tmp_path):
    browser.photo(tmp_path / "photo.png")
    return image.imread(tmp_path / "photo.png")[:, :, :3]


def get_middle(browser):
    """Return the middle of the 3D view, which is the middle of the bin."""
    return browser.run(
        "(() => { const r = document.querySelector('#view').getBoundingClientRect();"
        "return [r.x + r.width / 2, r.y + r.height / 2]; })()"
    )


def get_colors(browser):
    """Return the color of each kind, by its name."""
    colors = browser.run(
        "Object.fromEntries([...document.querySelectorAll('#kind-list label')].filter("
        "e => getComputedStyle(e.children[1]).visibility === 'visible').map(e =>"
        "[e.children[2].textContent, getComputedStyle(e.children[1]).backgroundColor]))"
    )
    return {
        name: [int(value) / 255 for value in re.findall(r"\d+", color)]
        for name, color in colors.items()
        if color != "rgba(0, 0, 0, 0)"  # a shelf or a zone, which are not one color
    }


def find_name(photo, colors, x, y):
    """Return the kind that has the color of a point, or None. The light changes it."""
    found = photo[round(y), round(x)]
    for name, color in colors.items():
        part = max(found) / max(color)
        near = (abs(a - b * part) for a, b in zip(found, color, strict=True))
        if 0.7 < part < 1.15 and max(near) < 0.03:
            return name
    return None


def get_place(browser, x, y):
    """Return where a point is in the front view, from 0 to 1 of the bin."""
    middle_x, middle_y = get_middle(browser)
    # The bin takes a part of the height of the view, with a margin around it.
    size = 1 / 1.38 * browser.run("document.querySelector('#view').clientHeight")
    return middle_x + (x - 0.5) * size, middle_y - (y - 0.5) * size


def is_nothing_selected(browser):
    return browser.run("document.querySelector('#selected').hidden")


def hide_the_tower(browser):
    browser.run("document.querySelectorAll('#kind-list input')[1].click()")
    browser.wait()


@pytest.fixture
def front(browser):
    """The scene from the front."""
    browser.open(SCENE.to_html(), "#view=front")
    return browser


@needs_chrome
def test_the_texts_of_the_page(browser):
    result = make_result([SCENE, OTHER], [Item("left", 9, 9, 9)] * 2)
    browser.open(result.to_html())

    assert browser.text("#summary").splitlines() == [
        "2 bins used",
        "Cost 2 (no packing costs less than 1)",
        "2 items without a place",
        "Not proved: a better packing may exist",
    ]
    assert browser.text("#bin-list").splitlines() == [
        "1. crate",
        "25.6% full",
        "3 items",
        "2. bag",
        "51.2% full",
        "1 item",
    ]
    assert browser.text("#bin-data") == (
        "10 × 10 × 10 · 25.6% full · used size 4 × 8 × 8 · 3 items · weight 6 of 20"
    )
    assert browser.text("#unplaced-list") == (
        "2 × left 9 × 9 × 9 · no room was found for it"
    )
    assert browser.text("#item-list").splitlines()[:3] == [
        "1. low",
        "at 0, 0, 0",
        "size 4 × 4 × 4, weight 2",
    ]

    browser.press("#bin-list li:nth-child(2) button")
    assert browser.text("#bin-title") == "bag"
    assert browser.text("#bin-data").endswith("weight 2")
    assert browser.run("location.hash") == "#bin=2"


@needs_chrome
def test_a_proved_result_and_one_without_bins(browser):
    browser.open(pack([Item("a", 1, 1, 1)], [Bin("b", 1, 1, 1)]).to_html())
    assert browser.text("#summary").splitlines() == [
        "1 bin used",
        "Cost 1",
        "All the items have a place",
        "Proved: no other packing is better",
    ]
    assert browser.run("document.querySelector('#bins').hidden")

    browser.open(pack([Item("a", 5, 1, 1)], [Bin("b", 1, 1, 1)]).to_html())
    assert "No bin was used." in browser.text("main")
    assert "1 item without a place" in browser.text("#summary")
    assert "1 × a" in browser.text("main")


@needs_chrome
def test_names_in_the_browser(browser):
    name = "</script><script>document.title = 'broken'</script><b>Caja ñandú 箱</b>"
    packed = PackedBin(Bin("b", 2, 2, 2), (put(Item(name, 1, 1, 1), 0, 0, 0),))
    browser.open(packed.to_html(), "#item=1")

    assert browser.run("document.title") == "b"
    assert browser.text("#selected-title") == f"1. {name}"


@needs_chrome
def test_each_item_is_drawn_in_its_place(front, tmp_path):
    photo, colors = take_photo(front, tmp_path), get_colors(front)
    assert list(colors) == ["low", "front", "high"]

    # From the front, the tower hides the two cubes.
    assert find_name(photo, colors, *get_place(front, 0.2, 0.2)) == "front"
    assert find_name(photo, colors, *get_place(front, 0.2, 0.6)) == "front"
    assert find_name(photo, colors, *get_place(front, 0.7, 0.3)) is None

    hide_the_tower(front)
    photo = take_photo(front, tmp_path)
    assert find_name(photo, colors, *get_place(front, 0.2, 0.2)) == "low"
    assert find_name(photo, colors, *get_place(front, 0.2, 0.6)) == "high"


@needs_chrome
def test_the_views(browser, tmp_path):
    seen = {}
    for view in ("front", "side", "top"):
        browser.open(SCENE.to_html(), f"#view={view}")
        photo, colors = take_photo(browser, tmp_path), get_colors(browser)
        # Below on the left and on the right, and above on the left and on the right.
        seen[view] = [
            find_name(photo, colors, *get_place(browser, x, y))
            for x, y in ((0.3, 0.3), (0.75, 0.3), (0.3, 0.65), (0.75, 0.65))
        ]
        pressed = "document.querySelector('#views [aria-pressed=true]').dataset.view"
        assert browser.run(pressed) == view

    # From the side, the front of the bin is on the left. From the top, it is below.
    assert seen["front"] == ["front", None, "front", None]
    assert seen["side"] == ["front", "low", "front", "high"]
    assert seen["top"] == ["front", None, "high", None]


@needs_chrome
def test_a_bin_of_any_size_looks_the_same(browser, tmp_path):
    photos = []
    for scale in map(Decimal, ("1", "0.001", "1000000", "1e90")):
        item = Item("a", 4 * scale, 5 * scale, 6 * scale, rotations=FIXED)
        size = Bin("b", *[10 * scale] * 3)
        browser.open(PackedBin(size, (put(item, 2 * scale, 0, 0),)).to_html())
        # Only the texts are different, and they can change the size of the view.
        for part in ("#labels", ".bin-head"):
            browser.run(f"document.querySelector('{part}').hidden = true")
        browser.wait()
        x, y = map(round, get_middle(browser))
        photo = take_photo(browser, tmp_path)
        photos.append(photo[y - 100 : y + 100, x - 200 : x + 200])
    assert all(abs(photo - photos[0]).max() < 0.05 for photo in photos)


@needs_chrome
def test_the_camera_moves_and_has_limits(browser, tmp_path):
    browser.open(SCENE.to_html())
    x, y = get_middle(browser)

    def look():
        browser.mouse("mouseMoved", 5, 5)  # so that the mouse is over no item
        browser.wait()
        photo = take_photo(browser, tmp_path)
        return photo[round(y) - 90 : round(y) + 90, round(x) - 150 : round(x) + 150]

    def is_same(one, other):
        return abs(one - other).max() < 0.05

    first = look()
    browser.drag((x, y), (x + 60, y + 30), (x + 90, y + 40))
    assert not is_same(look(), first)
    assert is_nothing_selected(browser)
    assert not browser.run("!!document.querySelector('#views [aria-pressed=true]')")

    # It cannot go under the floor or past the top.
    for way in (-900, 900):
        browser.drag((x, y), (x, y + way))
        there = look()
        browser.drag((x, y), (x, y + way))
        assert is_same(look(), there)

    for way in (-3000, 3000):
        for _ in range(12):
            browser.mouse("mouseWheel", x, y, deltaX=0, deltaY=way)
        there = look()
        browser.mouse("mouseWheel", x, y, deltaX=0, deltaY=way)
        assert is_same(look(), there)
        assert there.std() > 0.005  # there is something to see

    for start_again in (
        lambda: browser.press("#reset"),
        lambda: browser.type("0"),
    ):
        browser.run("document.querySelector('#view').focus()")
        for name in ("ArrowLeft", "ArrowUp", "+", "+"):
            before = look()
            browser.type(name)
            assert not is_same(look(), before)
        before = look()
        browser.drag((x, y), (x + 50, y + 50), modifiers=8)  # Shift
        assert not is_same(look(), before)
        browser.run("document.querySelector('#view').focus()")
        start_again()
        assert is_same(look(), first)


@needs_chrome
def test_two_fingers_zoom_and_do_not_select(browser, tmp_path):
    browser.open(SCENE.to_html(), "#view=front")
    x, y = get_middle(browser)
    first, colors = take_photo(browser, tmp_path), get_colors(browser)
    outside = get_place(browser, 0.2, 0.9)  # over the tower
    assert find_name(first, colors, *outside) is None

    def touch(kind, *points):
        points = [{"x": a, "y": b, "id": n} for n, (a, b) in enumerate(points)]
        browser.call("Input.dispatchTouchEvent", type=kind, touchPoints=points)

    touch("touchStart", (x - 40, y), (x + 40, y))
    touch("touchMove", (x - 100, y), (x + 100, y))
    touch("touchEnd")
    browser.wait()

    # Now the tower is larger, and it is there.
    assert find_name(take_photo(browser, tmp_path), colors, *outside) == "front"
    assert is_nothing_selected(browser)


@needs_chrome
def test_a_click_selects_what_is_visible(front):
    place = get_place(front, 0.2, 0.2)
    front.click(*place)
    assert front.text("#tip") == "front"
    assert front.text("#selected-title") == "2. front"
    data = "[...document.querySelectorAll('#selected-data > *')].map(e => e.innerText)"
    assert front.run(data) == [
        *("From the left", "0"),
        *("From the floor", "0"),
        *("From the back", "4"),
        *("Size", "4 wide × 8 high × 4 deep"),
        *("Rotation", "WHD"),
        *("Weight", "3"),
    ]
    assert front.text("#item-list [aria-current=true] b") == "2. front"
    assert front.run("location.hash") == "#view=front&item=2"

    front.type("Escape")
    assert is_nothing_selected(front)

    hide_the_tower(front)
    front.click(*place)
    assert front.text("#selected-title") == "1. low"
    front.click(*get_place(front, 0.8, 0.8))  # there is nothing there
    assert is_nothing_selected(front)


@needs_chrome
def test_a_click_that_is_not_still_is_a_click(front, tmp_path):
    x, y = get_place(front, 0.2, 0.2)
    front.drag((x, y), (x + 2, y), (x + 1, y + 2), (x + 2, y + 1), (x + 1, y))
    assert front.text("#selected-title") == "2. front"
    assert front.run("location.hash") == "#view=front&item=2"  # and it has not turned


@needs_chrome
def test_kinds_with_the_same_name(browser):
    sizes = [(1, 1), (2, 1), (2, 5), (3, 1)]
    items = [Item("box", side, 1, 1, weight, rotations=FIXED) for side, weight in sizes]
    items.append(Item("bag", 1, 1, 1))
    placements = [put(item, 0, n, 0) for n, item in enumerate(items)]
    browser.open(PackedBin(Bin("b", 5, 5, 5), tuple(placements)).to_html())
    assert list(get_colors(browser)) == [
        "box 1 × 1 × 1, weight 1",
        "box 2 × 1 × 1, weight 1",
        "box 2 × 1 × 1, weight 5",
        "box 3 × 1 × 1, weight 1",
        "bag",
    ]


@needs_chrome
def test_what_is_selected_is_visible_behind_other_items(front, tmp_path):
    front.press("#item-list li:nth-child(1) button")
    assert front.text("#selected-title") == "1. low"

    x, y = get_place(front, 0.2, 0.25)
    found = take_photo(front, tmp_path)[round(y), round(x)]
    colors = get_colors(front)

    def get_distance(name):
        return sum(abs(a - b) for a, b in zip(found, colors[name], strict=True))

    assert get_distance("low") < get_distance("front") / 2


@needs_chrome
def test_see_through(front, tmp_path):
    place = get_place(front, 0.2, 0.25)
    front.run("document.querySelector('#through').click()")
    front.wait()
    photo, colors = take_photo(front, tmp_path), get_colors(front)
    assert find_name(photo, colors, *place) is None


@needs_chrome
def test_step_by_step(front, tmp_path):
    assert front.text("#step-text") == "3 of 3 items"
    front.press("#less")
    front.press("#less")
    assert front.text("#step-text") == "1 of 3 items"
    assert front.run("location.hash") == "#view=front&step=1"
    photo, colors = take_photo(front, tmp_path), get_colors(front)
    assert find_name(photo, colors, *get_place(front, 0.2, 0.2)) == "low"
    assert find_name(photo, colors, *get_place(front, 0.2, 0.65)) is None

    # What is selected in the list is always shown.
    front.press("#item-list li:nth-child(2) button")
    assert front.text("#step-text") == "2 of 3 items"
    front.press("#less")
    assert is_nothing_selected(front)
    front.press("#less")
    assert front.run("document.querySelector('#less').disabled")


@needs_chrome
def test_another_bin_starts_with_everything_visible(browser):
    browser.open(make_result([SCENE, OTHER]).to_html(), "#step=2&item=1")
    hide_the_tower(browser)
    browser.press("#bin-list li:nth-child(2) button")
    assert is_nothing_selected(browser)
    browser.press("#bin-list li:nth-child(1) button")
    assert browser.text("#step-text") == "3 of 3 items"
    boxes = "[...document.querySelectorAll('#kind-list input')].map(e => e.checked)"
    assert browser.run(boxes) == [True] * 3


@needs_chrome
def test_the_search(browser):
    browser.open(make_result([SCENE, OTHER]).to_html())

    def search(text):
        browser.run(
            "(() => { const e = document.querySelector('#search');"
            f"e.value = {json.dumps(text)}; e.dispatchEvent(new Event('input')); }})()"
        )
        return browser.text("#item-list").splitlines()[::3]

    assert search("LOW") == ["1. low"]
    assert search("o") == ["1. low", "2. front"]
    assert search("zzz") == []
    assert browser.text("#no-items") == "No item has this name."
    assert len(search("")) == 3
    assert browser.run("document.querySelector('#no-items').hidden")


@needs_chrome
def test_the_address(browser):
    page = make_result([SCENE, OTHER]).to_html()
    browser.open(page, "#bin=2&item=1&view=top")
    assert browser.text("#bin-title") == "bag"
    assert browser.text("#selected-title") == "1. low"

    for wrong in ("#bin=99&step=abc", "#bin=0&item=-1&view=toString", "#%", "#step=4"):
        browser.open(page, wrong)
        assert browser.text("#bin-title") == "crate"
        assert browser.text("#step-text") == "3 of 3 items"
        assert is_nothing_selected(browser)


@needs_chrome
def test_a_narrow_screen(browser):
    name = "A very long name without any space:" + "x" * 80
    packed = PackedBin(Bin(name, 2, 2, 2), (put(Item(name, 1, 1, 1), 0, 0, 0),))
    page = make_result([packed, SCENE], [Item(name, 9, 9, 9)]).to_html()
    browser.open(page, "#item=1", width=360, height=740, mobile=True)
    assert browser.run("document.documentElement.scrollWidth") <= 360


@needs_chrome
def test_without_any_drawing_the_lists_still_work(browser):
    page = SCENE.to_html()
    browser.call(
        "Page.addScriptToEvaluateOnNewDocument",
        source="if (location.search === '?off')"
        "HTMLCanvasElement.prototype.getContext = () => null",
    )
    browser.open(page, "?off")
    text = "This browser cannot show the 3D view. The list below has all the data."
    assert browser.text("#no-view") == text
    browser.press("#item-list li:nth-child(2) button")
    assert browser.text("#selected-title") == "2. front"


@needs_chrome
def test_both_ways_to_draw_give_the_same(tmp_path):
    result = make_result([SCENE, OTHER])
    photos = []
    for options in ([], ["--disable-3d-apis"]):
        browser = Browser(*options)
        try:
            taken = []
            for address in ("", "#item=1", "#step=2", "#view=top", "#view=side&item=3"):
                browser.open(result.to_html(), address)
                taken.append(take_photo(browser, tmp_path))
            photos.append(taken)
        finally:
            browser.close()
    for one, other in zip(*photos, strict=True):
        different = abs(one - other).max(axis=2) > 0.1
        assert different.mean() < 0.01  # only some points of the edges


# What is already in the bin, the shelves and the zones that stay empty.

SAFE = Item("safe", 4, 4, 4, 9, rotations=FIXED)
FULL = PackedBin(
    Bin(
        "crate",
        10,
        10,
        10,
        50,
        fixed=[put(SAFE, 6, 0, 6)],
        shelves=[Shelf(5, "0.5", 7)],
        blocked=[Space((0, 6, 0), (4, 4, 10))],
    ),
    (put(LOW, 0, 0, 6), put(HIGH, 6, "5.5", 6)),
)


def test_the_data_of_what_is_in_the_bin():
    (packed,) = read_data(FULL.to_html())["bins"]
    assert packed["extras"] == [
        {
            "type": "fixed",
            "name": "safe",
            "position": ["6", "0", "6"],
            "size": ["4", "4", "4"],
            "weight": "9",
            "rotation": "WHD",
        },
        {
            "type": "shelf",
            "name": "Shelf at 5",
            "position": ["0", "5", "0"],
            "size": ["10", "0.5", "10"],
            "weight": "1",
            "maxWeight": "7",
        },
        {
            "type": "zone",
            "name": "Keep empty",
            "position": ["0", "6", "0"],
            "size": ["4", "4", "10"],
        },
    ]
    assert len(packed["items"]) == 2
    assert read_data(SCENE.to_html())["bins"][0]["extras"] == []


def test_each_shelf_has_only_the_weight_that_is_on_it():
    shelves = [Shelf(6, 1), Shelf(2, 1)]
    fixed = [put(Item("fixed", 1, 1, 1, 5), 9, 3, 9)]
    crate = Bin("crate", 10, 10, 10, shelves=shelves, fixed=fixed)
    new = [put(Item(f"{y}", 1, 1, 1, w), 0, y, 0) for y, w in ((0, 1), (3, 2), (7, 4))]
    (packed,) = read_data(PackedBin(crate, tuple(new)).to_html())["bins"]
    weights = {one["name"]: one["weight"] for one in packed["extras"][1:]}
    assert weights == {"Shelf at 6": "4", "Shelf at 2": "7"}


@needs_chrome
def test_the_lists_have_what_is_in_the_bin(browser):
    browser.open(FULL.to_html())
    assert browser.text("#bin-data") == (
        "10 × 10 × 10 · 19.2% full · used size 10 × 9.5 × 4 · 2 items"
        " · 1 already there · weight 12 of 50"
    )
    assert browser.text("#step-text") == "2 of 2 items"
    lines = browser.text("#item-list").splitlines()
    titles = ["1. low", "2. high", "Already there", "safe"]
    titles += ["Shelves", "Shelf at 5", "Keep empty", "Keep empty"]
    assert [line for line in lines if not line.startswith(("at ", "size "))] == titles

    browser.run("document.querySelector('#search').value = 'safe'")
    browser.run("document.querySelector('#search').dispatchEvent(new Event('input'))")
    lines = browser.text("#item-list").splitlines()
    assert lines[:2] == ["Already there", "safe"]
    assert len(lines) == 4

    browser.open(SCENE.to_html())
    assert "Already there" not in browser.text("#item-list")
    assert "Already there" not in browser.text("#kind-list")


@needs_chrome
def test_a_click_in_the_list_shows_what_it_is(browser):
    browser.open(FULL.to_html())
    browser.press("#item-list li:nth-child(6) button")
    assert browser.text("#selected-title") == "Shelf at 5"
    assert browser.text("#selected-data").splitlines()[-2:] == [
        "Weight on it",
        "1 of 7",
    ]
    assert browser.run("location.hash") == "#extra=2"
    browser.press("#item-list li:nth-child(8) button")
    assert browser.text("#selected-title") == "Keep empty"
    assert "Weight" not in browser.text("#selected-data")

    browser.open(FULL.to_html(), "#extra=1")
    assert browser.text("#selected-title") == "safe"
    assert browser.text("#selected-data").splitlines()[-1] == "9"
    browser.type("Escape")
    assert is_nothing_selected(browser)


@needs_chrome
def test_a_click_in_the_drawing_selects_what_is_in_the_bin(browser):
    browser.open(FULL.to_html(), "#view=front")
    for x, y, name in (
        (0.8, 0.2, "safe"),
        (0.2, 0.525, "Shelf at 5"),
        (0.2, 0.8, "Keep empty"),
        (0.2, 0.2, "1. low"),
    ):
        browser.click(*get_place(browser, x, y))
        assert browser.text("#selected-title") == name


@needs_chrome
def test_what_is_in_the_bin_is_not_a_step(browser, tmp_path):
    browser.open(FULL.to_html(), "#view=front&step=0")
    colors = get_colors(browser)
    photo = take_photo(browser, tmp_path)
    assert find_name(photo, colors, *get_place(browser, 0.7, 0.2)) == "Already there"
    assert find_name(photo, colors, *get_place(browser, 0.2, 0.2)) is None

    browser.press("#more")
    assert browser.text("#step-text") == "1 of 2 items"
    photo = take_photo(browser, tmp_path)
    assert find_name(photo, colors, *get_place(browser, 0.2, 0.2)) == "low"


@needs_chrome
def test_each_part_can_be_hidden(browser, tmp_path):
    browser.open(FULL.to_html(), "#view=front")
    count_inputs = "document.querySelectorAll('#kind-list input').length"
    assert browser.run(count_inputs) == 5
    points = {"fixed": (0.7, 0.2), "shelf": (0.3, 0.525), "zone": (0.2, 0.8)}
    empty = take_photo(browser, tmp_path)[
        tuple(round(v) for v in reversed(get_place(browser, 0.5, 0.8)))
    ]
    for kind, point in points.items():
        x, y = map(round, get_place(browser, *point))

        def differs(x=x, y=y):
            area = take_photo(browser, tmp_path)[y - 2 : y + 3, x - 2 : x + 3]
            return abs(area - empty).max() > 0.05

        assert differs(), kind
        browser.press(f"#kind-list input[data-kind={kind}]")
        assert not differs(), kind
        browser.press(f"#kind-list input[data-kind={kind}]")
        assert differs(), kind


@needs_chrome
def test_what_is_under_a_shelf_can_be_seen(browser, tmp_path):
    browser.open(FULL.to_html(), "#view=top")
    x, y = map(round, get_place(browser, 0.2, 0.2))
    with_low = take_photo(browser, tmp_path)[y, x].copy()
    browser.press("#kind-list input")  # the first kind is "low"
    without = take_photo(browser, tmp_path)[y, x]
    assert abs(with_low - without).max() > 0.05


# The door and the stops of the route.

BOX = {stop: Item("box", 4, 4, 4, 1, rotations=FIXED, stop=stop) for stop in (1, 2)}
SOFA = Item("sofa", 4, 8, 4, 5, rotations=FIXED, stop=3)
CUP = Item("cup", 4, 4, 2, 1, rotations=FIXED, stop=1)


def make_route(door=Door.FRONT):
    """A sofa at the back, a box and a cup in front of it, and a box on the right."""
    placements = (
        put(SOFA, 0, 0, 0),
        put(BOX[2], 0, 0, 4),
        put(CUP, 0, 0, 8),
        put(BOX[1], 6, 0, 0),
    )
    return PackedBin(Bin("truck", 10, 10, 10, door=door), placements)


ROUTE = make_route()
STOPS = ["Stop 3", "Stop 2", "Stop 1"]
IN_LIST = "document.querySelectorAll('#kind-list input')"


def make_stops(count):
    """A truck with one item for each stop, one behind another."""
    placements = [
        put(Item(f"item {stop}", 9, 9, 1, stop=stop), 0, 0, count - stop)
        for stop in range(count, 0, -1)
    ]
    return PackedBin(Bin("truck", 10, 10, count, door=Door.FRONT), tuple(placements))


def get_stop_colors(browser):
    colors = get_colors(browser)
    return {name: color for name, color in colors.items() if name in STOPS}


def get_lightness(color):
    red, green, blue = (value**2.2 for value in color)
    return (0.2126 * red + 0.7152 * green + 0.0722 * blue) ** (1 / 2.4)


def get_shown(browser):
    """Return the items of the list that are in the drawing now."""
    return browser.run(
        "[...document.querySelectorAll('#item-list button:not(.later) b')]"
        ".map(e => e.textContent)"
    )


def get_boxes_of(browser, selector):
    return browser.run(
        f"[...document.querySelectorAll('{selector}')].filter(e => !e.hidden).map(e =>"
        "{ const r = e.getBoundingClientRect();"
        "return [r.left, r.top, r.right, r.bottom]; })"
    )


@pytest.mark.parametrize("door", Door)
def test_the_data_of_the_door_and_the_stops(door):
    data = read_data(make_route(door).to_html())
    (packed,) = data["bins"]
    assert packed["door"] == door.value
    # In the order of the placements, and each one with its stop at the end.
    assert [item[1:] for item in packed["items"]] == [
        [["0", "0", "0"], ["4", "8", "4"], "WHD", 3],
        [["0", "0", "4"], ["4", "4", "4"], "WHD", 2],
        [["0", "0", "8"], ["4", "4", "2"], "WHD", 1],
        [["6", "0", "0"], ["4", "4", "4"], "WHD", 1],
    ]
    # A box is of the same kind at each stop, so it has one color.
    assert [data["kinds"][item[0]]["name"] for item in packed["items"]] == [
        *("sofa", "box", "cup", "box")
    ]
    assert len(data["kinds"]) == 3


def test_the_items_without_a_place_have_their_stop():
    truck = Bin("truck", 1, 1, 1, door=Door.FRONT)
    items = [Item("box", 5, 5, 5, stop=stop) for stop in (1, 2, 2)]
    data = read_data(pack(items, [truck]).to_html())
    assert [(one["count"], one["stop"]) for one in data["unplaced"]] == [(1, 1), (2, 2)]


def test_the_data_without_a_door_is_the_same_as_before():
    left = Item("left", 9, 9, 9)
    data = read_data(make_result([SCENE, OTHER], [left]).to_html())
    for packed in data["bins"]:
        assert list(packed) == [
            *("name", "size", "usedSize", "weight", "maxWeight", "usage"),
            *("items", "extras"),
        ]
        assert all(len(item) == 4 for item in packed["items"])
    for kind in data["kinds"]:
        assert list(kind) == ["name", "size", "weight"]
    assert list(data["unplaced"][0]) == ["name", "size", "weight", "count", "reason"]


@needs_chrome
def test_without_a_door_the_page_says_nothing_about_it(browser):
    browser.open(SCENE.to_html(), "#item=1")
    text = browser.text("body")
    assert "From the bottom up. It does not consider the door or the unloading." in text
    assert "Door" not in text
    assert "Stop" not in text
    assert "Color by" not in text


@needs_chrome
@pytest.mark.parametrize("door", Door)
def test_the_door_is_a_frame_on_its_side(browser, tmp_path, door):
    # Next to each edge of the bin: on the left, on the right, below and above. Not in
    # the middle, where the sizes are. From far, it is a little smaller.
    outs = (0.008, 0.013)
    points = [
        [(-out, 0.2) for out in outs],
        [(1 + out, 0.2) for out in outs],
        [(0.2, -out) for out in outs],
        [(0.2, 1 + out) for out in outs],
    ]
    # In the view from its own side, it is all around. In the others, at one edge.
    seen = {
        Door.FRONT: {"side": 0, "top": 2},
        Door.LEFT: {"front": 0, "top": 0},
        Door.RIGHT: {"front": 1, "top": 1},
    }[door]
    for dark in (False, True):
        for view in ("front", "side", "top"):
            page = make_route(door).to_html()
            browser.open(page, f"#view={view}", dark=dark)
            text = browser.run(
                "getComputedStyle(document.documentElement).getPropertyValue('--door')"
            ).strip()
            color = [int(text[n : n + 2], 16) / 255 for n in (1, 3, 5)]
            photo = take_photo(browser, tmp_path)
            found = [
                any(
                    find_name(photo, {"Door": color}, *get_place(browser, x, y))
                    for x, y in places
                )
                for places in points
            ]
            expected = [seen.get(view, n) == n for n in range(4)]
            assert found == expected, (view, dark)
            assert "Door" in browser.text("#labels")


@needs_chrome
def test_the_door_covers_no_item_and_takes_no_click(browser, tmp_path):
    browser.open(ROUTE.to_html(), "#view=front")
    colors = get_stop_colors(browser)
    photo = take_photo(browser, tmp_path)
    for x, y, stop, name in (
        (0.02, 0.2, "Stop 1", "3. cup"),
        (0.98, 0.02, "Stop 1", "4. box"),
        (0.2, 0.6, "Stop 3", "1. sofa"),
    ):
        assert find_name(photo, colors, *get_place(browser, x, y)) == stop
        browser.click(*get_place(browser, x, y))
        assert browser.text("#selected-title") == name
        browser.type("Escape")
    browser.click(*get_place(browser, -0.013, 0.5))
    assert is_nothing_selected(browser)


@needs_chrome
@pytest.mark.parametrize("door", Door)
@pytest.mark.parametrize("width", [1280, 360])
def test_the_word_of_the_door_is_over_nothing_else(browser, door, width):
    for sides in ((10, 10, 10), (240, 240, 600), (10, 30, 10)):
        full = put(Item("full", *sides, rotations=FIXED), 0, 0, 0)
        page = PackedBin(Bin("truck", *sides, door=door), (full,)).to_html()
        for view in ("3d", "front", "side", "top"):
            browser.open(page, f"#view={view}", width=width, height=800)
            (word,) = get_boxes_of(browser, "#labels .door")
            others = get_boxes_of(browser, "#labels span:not(.door), .buttons")
            for left, top, right, bottom in others:
                apart = right <= word[0] or word[2] <= left
                assert apart or bottom <= word[1] or word[3] <= top, (sides, view)
            for x in (word[0], word[2]):
                for y in (word[1], word[3]):
                    browser.mouse("mouseMoved", x, y)
                    hidden = "document.querySelector('#tip').hidden"
                    assert browser.run(hidden), (sides, view)


@needs_chrome
def test_the_steps_are_the_order_to_load(browser):
    browser.open(ROUTE.to_html(), "#step=0")
    assert "This is the order to load." in browser.text("#steps")
    assert "It does not consider the door" not in browser.text("body")
    assert browser.text("#bin-data").endswith("door at the front")
    for shown in (["1. sofa"], ["1. sofa", "2. box"], ["1. sofa", "2. box", "3. cup"]):
        browser.press("#more")
        assert get_shown(browser) == shown

    # Each bin says its own.
    browser.open(make_result([ROUTE, SCENE]).to_html(), "#bin=2")
    assert "It does not consider the door" in browser.text("#steps")
    assert "Stop" not in browser.text("aside")
    assert "Door" not in browser.text("#labels")
    browser.press("#bin-list button")
    assert "This is the order to load." in browser.text("#steps")
    assert "Stop 3" in browser.text("aside")


@needs_chrome
def test_a_door_without_stops(browser):
    items = [Item("a", 1, 1, 1)] * 2
    page = pack(items, [Bin("truck", 1, 1, 2, door=Door.LEFT)]).to_html()
    browser.open(page, "#item=1")
    assert "This is the order to load." in browser.text("#steps")
    assert "Door" in browser.text("#labels")
    assert "Stop" not in browser.text("aside")
    assert "Color by" not in browser.text("aside")


@needs_chrome
def test_the_lists_have_one_part_for_each_stop(browser):
    browser.open(ROUTE.to_html())
    headings = "[...document.querySelectorAll('%s h3')].map(e => e.innerText.trim())"
    assert browser.run(headings % "#item-list") == STOPS
    names = "[...document.querySelectorAll('#kind-list label span')]"
    assert browser.run(names + ".map(e => e.textContent)") == [
        *("Stop 3", "sofa", "Stop 2", "box", "Stop 1", "cup", "box")
    ]
    amounts = "[...document.querySelectorAll('#kind-list em')].map(e => e.textContent)"
    assert browser.run(amounts) == ["1", "1", "1", "1", "2", "1", "1"]

    # A part without any item that has the name is not there.
    browser.run("document.querySelector('#search').value = 'box'")
    browser.run("document.querySelector('#search').dispatchEvent(new Event('input'))")
    lines = browser.text("#item-list").splitlines()
    assert [line for line in lines if not line.startswith(("at ", "size "))] == [
        *("Stop 2", "2. box", "Stop 1", "4. box")
    ]


@needs_chrome
def test_the_color_is_of_the_stop_or_of_the_kind(browser, tmp_path):
    browser.open(ROUTE.to_html(), "#view=front")
    cup, sofa, box = (
        get_place(browser, *point) for point in ((0.2, 0.2), (0.2, 0.6), (0.8, 0.2))
    )
    assert browser.text("#color") == "Color by kind"
    photo, colors = take_photo(browser, tmp_path), get_stop_colors(browser)
    seen = [find_name(photo, colors, *place) for place in (cup, sofa, box)]
    assert seen == ["Stop 1", "Stop 3", "Stop 1"]

    browser.press("#color")
    assert browser.text("#color") == "Color by stop"
    photo, colors = take_photo(browser, tmp_path), get_colors(browser)
    assert list(colors) == ["sofa", "box", "cup"]
    seen = [find_name(photo, colors, *place) for place in (cup, sofa, box)]
    assert seen == ["cup", "sofa", "box"]

    browser.press("#color")
    assert list(get_colors(browser))[0] == "Stop 3"


@needs_chrome
@pytest.mark.parametrize("dark", [False, True])
def test_many_stops_have_colors_that_are_easy_to_tell_apart(browser, dark):
    browser.open(make_stops(40).to_html(), dark=dark)
    colors = get_colors(browser)
    colors = [colors[f"Stop {stop}"] for stop in range(1, 41)]
    assert len(set(map(tuple, colors))) == 40
    for n, color in enumerate(colors[:12]):
        for other in colors[:n]:
            assert sum(abs(a - b) for a, b in zip(color, other, strict=True)) > 0.2
    for one, other in zip(colors, colors[1:12], strict=False):
        assert abs(get_lightness(one) - get_lightness(other)) > 0.05


@needs_chrome
def test_what_is_selected_says_its_stop(browser):
    browser.open(ROUTE.to_html(), "#view=front&item=2")
    assert browser.text("#selected-data").splitlines()[:2] == ["Stop", "2"]
    assert browser.text("#status") == "box selected, at 0, 0, 4, stop 2"
    x, y = get_place(browser, 0.2, 0.2)
    browser.mouse("mouseMoved", x, y)
    assert browser.text("#tip") == "cup, stop 1"


@needs_chrome
def test_a_stop_can_be_hidden(browser, tmp_path):
    browser.open(ROUTE.to_html(), "#view=front")
    place, colors = get_place(browser, 0.2, 0.2), get_stop_colors(browser)

    def look():
        return find_name(take_photo(browser, tmp_path), colors, *place)

    def press(number):
        browser.run(IN_LIST + f"[{number}].click()")
        browser.wait()

    # The checks: stop 3, sofa, stop 2, box, stop 1, cup, box.
    assert look() == "Stop 1"
    press(4)
    assert get_shown(browser) == ["1. sofa", "2. box"]
    assert look() == "Stop 2"

    # The box of stop 2 is hidden alone, and then both stops come back.
    press(3)
    assert get_shown(browser) == ["1. sofa"]
    assert look() == "Stop 3"
    press(4)
    assert get_shown(browser) == ["1. sofa", "3. cup", "4. box"]

    # A kind that was hidden stays hidden when its stop comes back.
    press(2)
    press(2)
    assert get_shown(browser) == ["1. sofa", "3. cup", "4. box"]

    # With the steps, only what is loaded and not hidden is there.
    press(4)
    browser.press("#less")
    press(4)
    assert get_shown(browser) == ["1. sofa", "3. cup"]

    # What is selected in the list is always shown, also from a stop that is hidden.
    press(2)
    browser.press("#item-list li:nth-child(4) button")
    assert browser.text("#selected-title") == "2. box"
    assert "2. box" in get_shown(browser)
    assert browser.run(IN_LIST + "[2].checked && " + IN_LIST + "[3].checked")
    press(2)
    assert is_nothing_selected(browser)

    browser.press("#color")
    browser.press("#through")
    assert get_shown(browser) == ["1. sofa", "3. cup"]


@needs_chrome
def test_the_stops_with_only_the_keyboard(browser):
    browser.open(ROUTE.to_html())
    browser.run("document.querySelector('#through').focus()")
    focus = "document.activeElement"
    browser.type("Tab")
    assert browser.run(focus + ".id") == "color"
    browser.type("Enter")
    assert browser.text("#color") == "Color by stop"
    browser.type(" ")
    assert browser.text("#color") == "Color by kind"

    browser.type("Tab")
    assert browser.run(focus + ".closest('label').innerText").startswith("Stop 3")
    browser.type(" ")
    assert get_shown(browser) == ["2. box", "3. cup", "4. box"]
    assert browser.run(focus + ".checked") is False
    browser.type(" ")
    assert len(get_shown(browser)) == 4


@needs_chrome
def test_a_route_on_a_narrow_screen(browser):
    page = make_stops(12).to_html()
    browser.open(page, "#item=1", width=360, height=740, mobile=True)
    assert browser.run("document.documentElement.scrollWidth") <= 360


@needs_chrome
def test_both_ways_to_draw_a_route_give_the_same(tmp_path):
    photos = []
    for options in ([], ["--disable-3d-apis"]):
        browser = Browser(*options)
        try:
            taken = []
            for door in Door:
                for address in ("", "#item=2", "#view=top", "#view=side"):
                    browser.open(make_route(door).to_html(), address)
                    taken.append(take_photo(browser, tmp_path))
            photos.append(taken)
        finally:
            browser.close()
    for one, other in zip(*photos, strict=True):
        different = abs(one - other).max(axis=2) > 0.1
        assert different.mean() < 0.01  # only some points of the edges


# The weight: the center of gravity, where it can be, and the axles.

HEAVY = [
    put(Item("low", 4, 4, 4, 2000, rotations=FIXED), 0, 0, 0),
    put(Item("high", 4, 4, 4, 1000, rotations=FIXED), 0, 4, 0),
    put(Item("front", 4, 8, 4, 3000, rotations=FIXED), 0, 0, 4),
]
AXLES = [Axle(-2, 3000, empty_load=500), Axle(8, 11500, empty_load=1000)]


def make_loaded(**options):
    """The center of gravity is at 2 from the left, 4 from the back and 3.67 high."""
    options = {"balance": Balance(width=(0.1, 0.6)), "axles": AXLES, **options}
    return PackedBin(Bin("truck", 10, 10, 10, **options), tuple(HEAVY))


LOADED = make_loaded()
CENTER = "Center of gravity: 2 from the left (20%, limits 10% to 60%), "
CENTER += "4 from the back (40%), 3.67 from the floor"


def read_color(browser, name):
    text = browser.run(
        f"getComputedStyle(document.documentElement).getPropertyValue('{name}')"
    ).strip()
    return [int(text[n : n + 2], 16) / 255 for n in (1, 3, 5)]


def get_weight(browser):
    return list(filter(None, browser.text("#weight").splitlines()))


def get_center_of(browser, selector):
    return browser.run(
        f"(() => {{ const r = document.querySelector('{selector}')"
        ".getBoundingClientRect();"
        "return [r.x + r.width / 2, r.y + r.height / 2]; })()"
    )


def test_the_data_of_the_weight():
    (packed,) = read_data(LOADED.to_html())["bins"]
    assert packed["usedSize"] == ["4", "8", "8"]
    assert packed["center"] == pytest.approx([2, 11 / 3, 4])
    assert packed["balance"] == [["0.1", "0.6"], None]
    assert packed["axles"] == [
        {"position": "-2", "load": 2900, "maxLoad": "3000"},
        {"position": "8", "load": 4600, "maxLoad": "11500"},
    ]

    (packed,) = read_data(make_loaded(axles=()).to_html())["bins"]
    assert "center" in packed and "balance" in packed and "axles" not in packed
    (packed,) = read_data(make_loaded(balance=None).to_html())["bins"]
    assert "center" in packed and "axles" in packed and "balance" not in packed


@needs_chrome
def test_the_weight_in_text(browser):
    browser.open(LOADED.to_html())
    assert "used size 4 × 8 × 8" in browser.text("#bin-data")
    *lines, note = get_weight(browser)
    assert lines == [CENTER, "Axle at -2: 2,900 of 3,000", "Axle at 8: 4,600 of 11,500"]
    assert "when the bin is full" in note
    assert "part of the floor" in note
    # Also for who does not see the drawing.
    label = browser.run("document.querySelector('#view').getAttribute('aria-label')")
    assert all(line in label for line in lines)
    # Only the axle that is inside has its line, and its word.
    assert "Axle at 8" in browser.text("#labels")
    assert "Axle at -2" not in browser.text("#labels")

    # It is of the full bin, also when not everything is in the drawing.
    browser.press("#less")
    hide_the_tower(browser)
    assert get_weight(browser) == [*lines, note]

    # Each bin has its own.
    browser.open(make_result([LOADED, make_loaded(axles=())]).to_html())
    browser.press("#bin-list li:nth-child(2) button")
    assert get_weight(browser)[0] == CENTER
    assert "Axle" not in browser.text("#scene")


@needs_chrome
def test_what_is_over_its_limit_says_it(browser):
    balance = Balance(width=(0.5, 0.6), depth=(0.4, 0.5))
    axles = [Axle(0, 3500), Axle(8, "2999.5")]
    browser.open(make_loaded(balance=balance, axles=axles).to_html())
    assert get_weight(browser)[:3] == [
        "Center of gravity: 2 from the left (20%, limits 50% to 60%, out of them), "
        "4 from the back (40%, limits 40% to 50%), 3.67 from the floor",
        "Axle at 0: 3,000 of 3,500",
        "Axle at 8: 3,000 of 2,999.5, over its limit by 0.5",
    ]
    assert "Axle at 8, over its limit" in browser.text("#labels")


@needs_chrome
def test_without_any_weight_there_is_no_center(browser):
    packed = PackedBin(Bin("b", 2, 2, 2, balance=Balance(depth=(0, 0.5))), ())
    browser.open(packed.to_html())
    text = "Center of gravity: none, because nothing has weight"
    assert get_weight(browser)[0] == text
    assert get_boxes_of(browser, "#center-mark") == [[0, 0, 0, 0]]


@needs_chrome
@pytest.mark.parametrize("dark", [False, True])
def test_the_marks_of_the_weight(browser, tmp_path, dark):
    browser.open(LOADED.to_html(), "#view=front", dark=dark)
    place = get_place(browser, 0.2, 11 / 30)
    assert get_center_of(browser, "#ball") == pytest.approx(place, abs=2)
    foot = get_place(browser, 0.2, 0)
    assert get_center_of(browser, "#foot") == pytest.approx(foot, abs=2)
    # It is seen through the tower, and it takes neither its place nor its click.
    photo, colors = take_photo(browser, tmp_path), get_colors(browser)
    x, y = map(round, place)
    assert max(photo[y - 3, x + 3]) < 0.1 and min(photo[y - 3, x - 3]) > 0.9
    for out in (-14, 14):
        assert find_name(photo, colors, x + out, y) == "front"
    browser.click(*place)
    assert browser.text("#selected-title") == "2. front"

    browser.open(LOADED.to_html(), "#view=top", dark=dark)
    photo, colors = take_photo(browser, tmp_path), get_colors(browser)

    def look(x, y):
        x, y = map(round, get_place(browser, x, y))
        return photo[y, x]

    # The whole depth, because it has no limit, but not on the items.
    good, floor = read_color(browser, "--good"), look(0.8, 0.5)
    for y in (0.05, 0.5, 0.95):
        inside = look(0.5, y)
        assert abs(look(0.8, y) - floor).max() < 0.02
        assert abs(inside - floor).max() > 0.1
        assert abs(inside - good).sum() < abs(floor - good).sum()
    assert find_name(photo, colors, *get_place(browser, 0.3, 0.3)) == "front"

    # The line of the axle goes from side to side, and a little out.
    text = read_color(browser, "--text")
    for x in (-0.02, 0.8, 1.02):
        x, y = map(round, get_place(browser, x, 0.2))
        area = photo[y - 3 : y + 4, x].astype(float)
        assert abs(area - text).max(axis=1).min() < 0.25


@needs_chrome
@pytest.mark.parametrize("width", [1280, 360])
def test_the_words_of_the_axles_are_over_no_other(browser, width):
    axles = [Axle(200, 9000), Axle(420, 9000)]
    truck = Bin("truck", 240, 240, 600, door=Door.FRONT, axles=axles)
    page = PackedBin(truck, (put(Item("a", 9, 9, 9, 9), 0, 0, 0),)).to_html()
    for view in ("3d", "front", "side", "top"):
        browser.open(page, f"#view={view}", width=width, height=800)
        axles = get_boxes_of(browser, "#labels .axle")
        assert len(axles) == 2
        others = get_boxes_of(browser, "#labels span:not(.axle), .buttons")
        for n, (left, top, right, bottom) in enumerate(axles):
            for other in (*others, *axles[:n]):
                apart = right <= other[0] or other[2] <= left
                assert apart or bottom <= other[1] or other[3] <= top, view
    assert browser.run("document.documentElement.scrollWidth") <= width


@needs_chrome
def test_the_weight_with_only_the_keyboard(browser):
    browser.open(LOADED.to_html())
    browser.run("document.querySelector('#view').focus()")
    before = get_center_of(browser, "#ball")
    browser.type("ArrowLeft")
    assert get_center_of(browser, "#ball") != before
    browser.type("2")
    place = get_place(browser, 0.2, 11 / 30)
    assert get_center_of(browser, "#ball") == pytest.approx(place, abs=2)


@needs_chrome
def test_without_balance_and_axles_the_page_has_no_marks(browser):
    for packed in (SCENE, FULL, ROUTE):
        assert not {"center", "balance", "axles"} & set(
            read_data(packed.to_html())["bins"][0]
        )
        # Also after another bin that has them.
        browser.open(make_result([LOADED, packed]).to_html(), "#bin=1")
        browser.press("#bin-list li:nth-child(2) button")
        assert browser.run("document.querySelector('#weight').hidden")
        assert get_boxes_of(browser, "#marks") == [[0, 0, 0, 0]]
        assert "Axle" not in browser.text("body")
        assert "gravity" not in browser.text("body")


@needs_chrome
def test_both_ways_to_draw_the_weight_give_the_same(tmp_path):
    photos = []
    for options in ([], ["--disable-3d-apis"]):
        browser = Browser(*options)
        try:
            taken = []
            for address in ("", "#item=1", "#step=0", "#view=top", "#view=side"):
                browser.open(LOADED.to_html(), address)
                taken.append(take_photo(browser, tmp_path))
            photos.append(taken)
        finally:
            browser.close()
    for one, other in zip(*photos, strict=True):
        different = abs(one - other).max(axis=2) > 0.1
        assert different.mean() < 0.01  # only some points of the edges
