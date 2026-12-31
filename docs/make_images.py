"""Take the pictures of README.md: example.py, a van and two trucks. It needs Chrome.

python docs/make_images.py
"""

import io
import runpy
import sys
from pathlib import Path

from PIL import Image

from py3dbp import (
    UPRIGHT_ROTATIONS,
    Axle,
    Balance,
    Bin,
    Door,
    Item,
    PackingResult,
    Placement,
    Shelf,
    Space,
    pack,
)

DOCS = Path(__file__).parent
sys.path.insert(0, str(DOCS.parent / "tests"))

from browser import Browser  # noqa: E402

STAGE = (
    "(() => { const r = document.querySelector('#stage').getBoundingClientRect();"
    "return [r.left, r.top, r.right, r.bottom]; })()"
)


def take(browser: Browser, area: list[float] | None = None) -> Image.Image:
    path = DOCS / "photo.png"
    browser.photo(path)
    photo = Image.open(io.BytesIO(path.read_bytes())).convert("RGB")
    path.unlink()
    return photo.crop([round(side) for side in area]) if area else photo


def save(photo: Image.Image, name: str) -> None:
    colors = photo.quantize(128, dither=Image.Dither.NONE)
    colors.save(DOCS / name, optimize=True)


def pack_van() -> PackingResult:
    """Return a van with a fridge inside, a shelf and room to walk."""
    fridge = Item("Fridge", 60, 120, 60, 70)
    van = Bin(
        "Van",
        180,
        190,
        300,
        fixed=[Placement(fridge, (0, 0, 240))],
        shelves=[Shelf(height=125, thickness=3, max_weight=200)],
        blocked=[Space((60, 0, 0), (50, 190, 300))],
    )
    boxes = [Item("Large box", 60, 40, 60, 12)] * 12
    boxes += [Item("Small box", 35, 30, 50, 5)] * 12
    return pack(boxes, [van], min_support=0.8)


def pack_truck() -> PackingResult:
    """Return a truck with a door and what goes out at each of three stops."""
    items = []
    for stop, fridges, large, small in ((1, 1, 6, 6), (2, 2, 6, 8), (3, 1, 8, 8)):
        fridge = Item("Fridge", 60, 180, 65, 70, rotations=UPRIGHT_ROTATIONS, stop=stop)
        items += [fridge] * fridges
        items += [Item("Large box", 60, 50, 60, 12, stop=stop)] * large
        items += [Item("Small box", 40, 30, 40, 5, stop=stop)] * small
    truck = Bin("Truck", 210, 210, 360, 3000, door=Door.FRONT)
    return pack(items, [truck], min_support=0.8)


def pack_heavy_truck() -> PackingResult:
    """Return a truck with heavy items, its two axles and where its weight can be."""
    engine = Item("Engine", 80, 90, 100, 450, rotations=UPRIGHT_ROTATIONS)
    pallet = Item("Pallet", 80, 110, 120, 280, rotations=UPRIGHT_ROTATIONS)
    crate = Item("Crate", 60, 60, 80, 90, rotations=UPRIGHT_ROTATIONS)
    truck = Bin(
        "Truck",
        240,
        240,
        600,
        door=Door.FRONT,
        balance=Balance(width=(0.45, 0.55), depth=(0.35, 0.55)),
        axles=[
            Axle(-100, 7100, empty_load=4300),
            Axle(420, 11500, empty_load=3200),
        ],
    )
    return pack([engine] * 6 + [pallet] * 7 + [crate] * 12, [truck], min_support=0.8)


def take_truck(browser: Browser, result: PackingResult, name: str) -> None:
    browser.open(result.to_html(), width=1180, height=760)
    browser.run("document.querySelector('#help').hidden = true")
    browser.wait()
    save(take(browser), name)


def main() -> None:
    result = runpy.run_path(str(DOCS.parent / "example.py"))["result"]
    page = result.to_html()
    browser = Browser()
    try:
        browser.open(page, "#bin=2", width=1280, height=780)
        save(take(browser), "page.png")

        size = {"width": 1180, "height": 640}
        shoes = 1 + next(
            n
            for n, placement in enumerate(result.bins[1].placements)
            if placement.item.name == "Shoes"
        )
        for name, address in (
            ("find-item.png", f"#bin=2&item={shoes}"),
            ("from-the-top.png", "#bin=2&view=top"),
        ):
            browser.open(page, address, **size)
            browser.run("document.querySelector('#help').hidden = true")
            browser.wait()
            save(take(browser, browser.run(STAGE)), name)

        browser.open(pack_van().to_html(), **size)
        browser.run("document.querySelector('#help').hidden = true")
        browser.wait()
        save(take(browser), "van.png")
        take_truck(browser, pack_truck(), "truck.png")
        take_truck(browser, pack_heavy_truck(), "axles.png")

        browser.open(page, "#bin=2&step=0", **size)
        # The picture has no buttons, because in a picture they do nothing.
        browser.run(
            "for (const id of ['help', 'views', 'zoom'])"
            "document.querySelector('#' + id).hidden = true"
        )
        left, top, right, bottom = browser.run(STAGE)
        area = [left, top + 60, right, bottom - 40]
        frames, times = [], []

        def add(time: int) -> None:
            frames.append(take(browser, area))
            times.append(time)

        browser.wait()
        add(500)
        for _ in result.bins[1].placements:
            browser.run("document.querySelector('#more').click()")
            browser.wait()
            add(280)
        # From the page, so that the view does not show that it has the focus.
        turn = (
            "document.querySelector('#view')"
            ".dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft'}))"
        )
        for _ in range(52):  # once around
            browser.run(turn)
            browser.wait()
            add(70)
        times[-1] = 1200
        first = frames[-1].quantize(96, dither=Image.Dither.NONE)
        images = [
            frame.quantize(palette=first, dither=Image.Dither.NONE) for frame in frames
        ]
        images[0].save(
            DOCS / "step-by-step.gif",
            save_all=True,
            append_images=images[1:],
            duration=times,
            loop=0,
            optimize=True,
        )
    finally:
        browser.close()


if __name__ == "__main__":
    main()
