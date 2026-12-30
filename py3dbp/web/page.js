"use strict";
(() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const get = (id) => document.getElementById(id);
  const TIMES = " \u00d7 ";
  // How much it turns, how much it looks down, and half of what it sees from top to
  // bottom at a distance of 1. With very little, it is far and there is no perspective:
  // what is behind looks as large as what is in front, as on a plan.
  const VIEWS = {
    "3d": [0.62, 0.48, 0.287],
    front: [0, 0, 0.01],
    side: [Math.PI / 2, 0, 0.01],
    top: [0, Math.PI / 2, 0.01],
  };

  // The state. Bins and items count from 0 here, and from 1 on the screen.
  let current = 0;
  let step = 0; // how many items are shown
  let selected = -1;
  let hovered = -1;
  let hidden = new Set(); // groups of items, stops, and types of extras
  let seeThrough = false;
  let byStop = true; // the colors, if the items have stops
  let viewName = "3d"; // empty when the user has turned the bin

  let bin = null;
  // After the items of the bin come the extras: what is fixed, the shelves and the zones
  // that stay empty. They count from the last item on, and they are not steps.
  let boxes = []; // each of them, from 0 to 1: [x1, y1, z1, x2, y2, z2]
  let room = [1, 1, 1]; // the size of the bin in the same unit
  let rows = []; // the buttons of the list, for the items and the extras
  let checks = []; // the boxes to hide something: [input, what it hides, its stop]
  let floor = { center: null, part: null, axles: [] }; // the marks of the weight
  let swatches = []; // the squares of color: [element, an item with its color]

  function make(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  function count(number, one, many) {
    return number + " " + (number === 1 ? one : many);
  }

  function percent(part) {
    // It never says 100% if something is empty.
    const value = Math.min(100, Math.round(part * 1000) / 10);
    return (part < 1 ? Math.min(99.9, value) : value) + "%";
  }

  /** Write a number with a comma every three digits. */
  function separate(text) {
    const [whole, ...rest] = text.split(".");
    return [whole.replace(/\B(?=(\d{3})+$)/g, ","), ...rest].join(".");
  }

  /** Write a number that is not exact. A large one has no decimals. */
  function round(number) {
    const isLarge = Math.abs(number) >= 100;
    return separate(isLarge ? number.toFixed() : String(Number(number.toPrecision(3))));
  }

  // Colors: some that are easy to tell apart, and then any number of others.

  const COLORS = [
    [76, 139, 217], [240, 162, 60], [92, 178, 112], [214, 96, 98], [148, 121, 205],
    [70, 182, 184], [232, 199, 75], [222, 131, 180], [150, 118, 94], [154, 168, 184],
  ].map((color) => color.map((value) => value / 255));

  // For the stops: also apart in how light they are, for the people who do not see all
  // the colors. Each one is lighter or darker than the one before.
  const STOP_COLORS = [
    [110, 120, 230], [230, 240, 90], [160, 60, 30], [240, 120, 80], [100, 250, 200],
    [180, 150, 250], [200, 90, 30], [250, 180, 50], [70, 170, 160], [180, 210, 255],
    [160, 90, 180], [100, 200, 150],
  ].map((color) => color.map((value) => value / 255));
  // A stop has the same color in all the bins.
  const STOPS = [
    ...new Set(data.bins.flatMap(({ items }) => items.flatMap((item) => item[4] ?? []))),
  ].sort((a, b) => a - b);

  function getColor(kind, colors = COLORS) {
    if (kind < colors.length) return colors[kind];
    const hue = (kind * 137.508) % 360;
    const light = [0.62, 0.5, 0.72][kind % 3];
    const strong = 0.55 * Math.min(light, 1 - light);
    return [0, 8, 4].map((n) => {
      const k = (n + hue / 30) % 12;
      return light - strong * Math.max(-1, Math.min(k - 3, 9 - k, 1));
    });
  }

  function toCss(color) {
    return "rgb(" + color.map((value) => Math.round(value * 255)).join(",") + ")";
  }

  const EXTRAS = { fixed: "Already there", shelf: "Shelves", zone: "Keep empty" };
  const FIXED_COLOR = [98, 103, 112].map((value) => value / 255);

  const DOORS = { front: "at the front", left: "on the left", right: "on the right" };
  const LOADING =
    "This is the order to load. From the end to the start, it is the order to unload.";
  const FROM_BELOW = get("order").textContent; // without a door

  /** Make the square with the color of an item or an extra. */
  function makeSwatch(number) {
    const swatch = make("i", undefined, "color");
    const extra = getExtra(number);
    if (extra) swatch.classList.add(extra.type);
    if (!extra || extra.type === "fixed") swatches.push([swatch, number]);
    return swatch;
  }

  function showColors() {
    for (const [swatch, number] of swatches) {
      swatch.style.background = toCss(getItemColor(number));
    }
    // With the color by kind, a stop has no color.
    get("kind-list").classList.toggle("by-kind", !byStop);
    get("color").textContent = byStop ? "Color by kind" : "Color by stop";
  }

  /** Return an extra, or undefined if the number is of an item. */
  const getExtra = (number) => bin.extras[number - bin.items.length];
  const getKind = (number) => getExtra(number)?.type ?? bin.items[number][0];
  const getStop = (number) => bin.items[number]?.[4];
  const getItemColor = (number) => {
    if (getExtra(number)) return FIXED_COLOR;
    const stop = getStop(number);
    return byStop && stop ? getColor(STOPS.indexOf(stop), STOP_COLORS) : getColor(getKind(number));
  };
  /** Return what is hidden together: a type of extra, or a kind of item of one stop. */
  const getGroup = (number) => {
    const stop = getStop(number);
    return stop ? getKind(number) + " of " + stop : getKind(number);
  };
  const nameStop = (stop) => (stop ? "Stop " + stop : "Without a stop");
  const getName = (number) => getExtra(number)?.name ?? data.kinds[bin.items[number][0]].name;

  // The lists

  function fillPage() {
    get("title").textContent = data.title;
    const summary = get("summary");
    const left = data.unplaced.reduce((total, item) => total + item.count, 0);
    if (data.summary) {
      const { cost, costBound, isOptimal } = data.summary;
      const add = (text, className) => summary.append(make("li", text, className));
      add(count(data.bins.length, "bin used", "bins used"));
      add("Cost " + cost + (cost === costBound ? "" : " (no packing costs less than " + costBound + ")"));
      if (left) add(count(left, "item without a place", "items without a place"), "warn");
      else add("All the items have a place", "good");
      if (isOptimal) add("Proved: no other packing is better", "good");
      else add("Not proved: a better packing may exist");
    }

    for (const item of data.unplaced) {
      const text = item.size.join(TIMES) + (item.stop ? " \u00b7 stop " + item.stop : "");
      const row = make("li", item.count + TIMES + item.name + " ");
      row.append(make("small", text + " \u00b7 " + item.reason));
      get("unplaced-list").append(row);
    }
    get("unplaced").hidden = !left;
    get("app").hidden = false;

    if (!data.bins.length) {
      get("nothing").hidden = false;
      get("scene").hidden = true;
      document.querySelector("aside").hidden = true;
      document.querySelector("main").className = "empty";
      return false;
    }
    if (data.bins.length > 1) {
      document.querySelector("main").className = "several";
      get("bins").hidden = false;
      data.bins.forEach((one, n) => {
        const button = make("button");
        const bar = make("div", undefined, "bar");
        const full = make("i");
        full.style.width = one.usage * 100 + "%";
        bar.append(full);
        button.type = "button";
        button.append(
          make("b", n + 1 + ". " + one.name),
          bar,
          make("span", percent(one.usage) + " full"),
          make("span", count(one.items.length, "item", "items")),
        );
        button.addEventListener("click", () => {
          showBin(n);
          changed();
        });
        const row = make("li");
        row.append(button);
        get("bin-list").append(row);
      });
    }
    return true;
  }

  /** Write where the weight is, and keep the places of its marks. */
  function showWeight(unit) {
    const { center, balance, axles = [] } = bin;
    const size = bin.size.map(Number);
    get("weight").hidden = center === undefined;
    let text = "Center of gravity: none, because nothing has weight";
    if (center) {
      const describe = (axis, limits) => {
        const part = center[axis] / size[axis];
        const place = round(center[axis]) + " from the " + (axis ? "back" : "left");
        if (!limits) return place + " (" + percent(part) + ")";
        const [low, high] = limits.map(Number);
        // The center is not exact, so it can be a very little out.
        const isOut = part < low - 1e-9 || part > high + 1e-9;
        const range = ", limits " + percent(low) + " to " + percent(high);
        return place + " (" + percent(part) + range + (isOut ? ", out of them" : "") + ")";
      };
      text =
        "Center of gravity: " + describe(0, balance?.[0]) + ", " + describe(2, balance?.[1]) +
        ", " + round(center[1]) + " from the floor";
    }
    get("center").textContent = text;
    const lines = axles.map(({ position, load, maxLoad }) => {
      const over = load - Number(maxLoad);
      const start = "Axle at " + separate(position);
      const loads = ": " + round(load) + " of " + separate(maxLoad);
      return {
        place: Number(position) / unit,
        isOver: over > 0,
        name: start + (over > 0 ? ", over its limit" : ""),
        text: start + loads + (over > 0 ? ", over its limit by " + round(over) : ""),
      };
    });
    get("axles").replaceChildren(
      ...lines.map((line) => make("li", line.text, line.isOver ? "over" : "")),
    );
    const notes = ["This is for when the bin is full."];
    if (center && balance) notes.unshift("It has to be over the green part of the floor.");
    if (center) notes.unshift("The ball is the center of gravity.");
    get("weight-note").textContent = notes.join(" ");

    const [x1, x2, z1, z2] = [0, 2].flatMap((axis, n) =>
      (balance?.[n] ?? [0, 1]).map((part) => Number(part) * room[axis]),
    );
    for (const { label } of floor.axles) label.remove();
    floor = {
      center: center?.map((value) => value / unit),
      part: balance && [x1, z1, x2, z2],
      // Only the ones that are inside the bin.
      axles: lines
        .filter(({ place }) => place >= 0 && place <= room[2])
        .map(({ place, name, isOver }) => {
          const label = make("span", name, isOver ? "axle over" : "axle");
          get("labels").append(label);
          return { place, label };
        }),
    };
    get("marks").toggleAttribute("hidden", !floor.center && !floor.part);
    return center === undefined ? [] : [text, ...lines.map((line) => line.text)];
  }

  function showBin(number) {
    current = number;
    bin = data.bins[number];
    step = bin.items.length;
    selected = hovered = -1;
    hidden = new Set();
    get("search").value = "";

    const size = bin.size.map(Number);
    const unit = Math.max(...size);
    room = size.map((side) => side / unit);
    const places = bin.items.map(([, position, sides]) => [position, sides]);
    places.push(...bin.extras.map((extra) => [extra.position, extra.size]));
    boxes = places.map(([position, sides]) => {
      const low = position.map((value) => Number(value) / unit);
      return [...low, ...sides.map((value, axis) => low[axis] + Number(value) / unit)];
    });

    get("bin-title").textContent = bin.name;
    const limit = bin.maxWeight === null ? "" : " of " + bin.maxWeight;
    const facts = [
      bin.size.join(TIMES),
      percent(bin.usage) + " full",
      "used size " + bin.usedSize.join(TIMES),
      count(bin.items.length, "item", "items"),
      "weight " + bin.weight + limit,
    ];
    const already = bin.extras.filter(({ type }) => type === "fixed").length;
    if (already) facts.splice(4, 0, already + " already there");
    if (bin.door) facts.push("door " + DOORS[bin.door]);
    get("bin-data").textContent = facts.join(" \u00b7 ");
    facts.push(...showWeight(unit));
    get("view").setAttribute("aria-label", "3D view of " + bin.name + ": " + facts.join(", "));
    for (const [n, button] of get("bin-list").querySelectorAll("button").entries()) {
      button.setAttribute("aria-current", n === number);
      if (n === number) button.scrollIntoView({ block: "nearest", inline: "nearest" });
    }

    get("order").textContent = bin.door ? LOADING : FROM_BELOW;

    const hasStops = bin.items.some((item) => item[4]);
    get("color").hidden = !hasStops;
    get("kinds-title").textContent = hasStops ? "Stops and kinds of items" : "Kinds of items";
    const groups = new Map(); // the numbers of what is in each one
    for (let n = 0; n < boxes.length; n++) {
      if (!groups.has(getGroup(n))) groups.set(getGroup(n), []);
      groups.get(getGroup(n)).push(n);
    }
    // With the name, and what else is needed to tell it from the others.
    const kinds = [...new Set(bin.items.map(([kind]) => kind))].map((kind) => data.kinds[kind]);
    const describe = ({ name, size, weight }) => {
      const equal = kinds.filter((other) => other.name === name);
      const sizes = new Set(equal.map((other) => other.size.join()));
      const text = sizes.size > 1 ? name + " " + size.join(TIMES) : name;
      return sizes.size < equal.length ? text + ", weight " + weight : text;
    };
    // A very long list is in the way, but the stops are always there.
    get("kinds").open = hasStops || groups.size <= 12;
    checks = [];
    swatches = [];
    const makeCheck = (what, text, number, amount, stop) => {
      const label = make("label", undefined, "check");
      const box = make("input");
      box.type = "checkbox";
      box.checked = true;
      box.dataset.kind = what;
      checks.push([box, what, stop]);
      box.addEventListener("change", () => {
        if (box.checked) hidden.delete(what);
        else hidden.add(what);
        if (selected >= 0 && !isShown(selected)) selected = -1;
        changed();
      });
      label.append(box, makeSwatch(number), make("span", text), make("em", String(amount)));
      return label;
    };
    const parts = new Map(); // the rows of each stop
    const others = [];
    for (const [group, numbers] of groups) {
      const [kind, stop] = [getKind(numbers[0]), getStop(numbers[0])];
      const text = EXTRAS[kind] ?? describe(data.kinds[kind]);
      const row = make("li");
      row.append(makeCheck(group, text, numbers[0], numbers.length, stop));
      if (!stop) others.push(row);
      else parts.set(stop, [...(parts.get(stop) ?? []), row]);
    }
    // The last stop is loaded first.
    const stops = [...parts].sort(([a], [b]) => b - a).map(([stop, kindRows]) => {
      const inStop = bin.items.flatMap((item, n) => (item[4] === stop ? [n] : []));
      const title = make("h3");
      title.append(makeCheck(nameStop(stop), nameStop(stop), inStop[0], inStop.length));
      const list = make("ul");
      list.append(...kindRows);
      const part = make("li", undefined, "stop");
      part.append(title, list);
      return part;
    });
    get("kind-list").replaceChildren(...stops, ...others);

    rows = places.map(([position, sides], n) => {
      const extra = getExtra(n);
      const kind = getKind(n);
      const button = make("button");
      button.type = "button";
      const weight = extra ? extra.weight : data.kinds[kind].weight;
      const heavy = weight === undefined ? "" : (kind === "shelf" ? ", holds " : ", weight ") + weight;
      button.append(
        makeSwatch(n),
        make("b", (extra ? "" : n + 1 + ". ") + getName(n)),
        make("small", "at " + position.join(", ")),
        make("small", "size " + sides.join(TIMES) + heavy),
      );
      button.addEventListener("click", () => {
        select(n === selected ? -1 : n);
        changed();
      });
      return button;
    });
    const getPart = (n) =>
      getExtra(n) ? EXTRAS[getKind(n)] : hasStops ? nameStop(getStop(n)) : undefined;
    get("item-list").replaceChildren(
      ...rows.flatMap((button, n) => {
        const row = make("li");
        row.append(button);
        const part = getPart(n);
        if (!part || (n && getPart(n - 1) === part)) return [row];
        const title = make("li", undefined, "part");
        title.append(make("h3", part));
        return [title, row];
      }),
    );
    showColors();
    get("step").max = bin.items.length;
    filterItems();
  }

  function filterItems() {
    const wanted = get("search").value.trim().toLowerCase();
    let found = 0;
    rows.forEach((button, n) => {
      const isFound = getName(n).toLowerCase().includes(wanted);
      button.parentElement.hidden = !isFound;
      found += isFound;
    });
    for (const title of get("item-list").querySelectorAll(".part")) {
      let row = title.nextElementSibling;
      while (row && row.hidden && row.className !== "part") row = row.nextElementSibling;
      title.hidden = !row || row.className === "part";
    }
    get("no-items").hidden = found > 0;
  }

  function isShown(number) {
    const isIn = number < step || number >= bin.items.length;
    return isIn && !hidden.has(getGroup(number)) && !hidden.has(nameStop(getStop(number)));
  }

  function select(number) {
    selected = number;
    if (number < 0) return;
    // An item that is selected has to be visible.
    if (!getExtra(number)) step = Math.max(step, number + 1);
    hidden.delete(getGroup(number));
    hidden.delete(nameStop(getStop(number)));
  }

  function setStep(value) {
    step = Math.max(0, Math.min(bin.items.length, value));
    if (selected >= 0 && !isShown(selected)) selected = -1;
    changed();
  }

  let announced = "";

  /** Show the state on the whole page, after any change. */
  function changed() {
    const total = bin.items.length;
    get("step").value = step;
    get("step-text").textContent = step + " of " + total + (total === 1 ? " item" : " items");
    get("less").disabled = step === 0;
    get("more").disabled = step === total;
    for (const [box, what, stop] of checks) {
      box.checked = !hidden.has(what);
      box.disabled = stop !== undefined && hidden.has(nameStop(stop)); // it does nothing now
    }
    rows.forEach((button, n) => {
      if (n === selected) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
      button.classList.toggle("later", !isShown(n));
    });

    get("selected").hidden = selected < 0;
    let status = "";
    if (selected >= 0) {
      const extra = getExtra(selected);
      const name = getName(selected);
      const [, position, sides, rotation] = bin.items[selected] ?? [
        extra.type, extra.position, extra.size, extra.rotation,
      ];
      get("selected-title").textContent = (extra ? "" : selected + 1 + ". ") + name;
      const stop = getStop(selected);
      const facts = {
        ...(stop && { Stop: stop }),
        "From the left": position[0],
        "From the floor": position[1],
        "From the back": position[2],
        Size: sides[0] + " wide" + TIMES + sides[1] + " high" + TIMES + sides[2] + " deep",
      };
      if (rotation) facts.Rotation = rotation;
      if (extra?.type === "shelf") {
        facts["Weight on it"] =
          extra.weight + (extra.maxWeight === null ? "" : " of " + extra.maxWeight);
      } else if (extra?.type !== "zone") {
        facts.Weight = (extra ?? data.kinds[getKind(selected)]).weight;
      }
      get("selected-data").replaceChildren(
        ...Object.entries(facts).flatMap(([term, value]) => [make("dt", term), make("dd", value)]),
      );
      status = name + " selected, at " + position.join(", ") + (stop ? ", stop " + stop : "");

      const row = rows[selected];
      const list = get("item-list");
      const top = row.offsetTop;
      if (top < list.scrollTop) list.scrollTop = top;
      const bottom = top + row.offsetHeight - list.clientHeight;
      if (bottom > list.scrollTop) list.scrollTop = bottom + 4;
    }
    if (status !== announced) get("status").textContent = announced = status;

    showView();
    writeAddress();
    needsBoxes = true;
    draw();
  }

  function showView() {
    for (const button of get("views").children) {
      button.setAttribute("aria-pressed", button.dataset.view === viewName);
    }
  }

  // The address, so that a page can be opened again as it is

  function writeAddress() {
    const parts = [];
    if (current) parts.push("bin=" + (current + 1));
    if (viewName && viewName !== "3d") parts.push("view=" + viewName);
    if (step < bin.items.length) parts.push("step=" + step);
    const extra = selected - bin.items.length;
    if (extra >= 0) parts.push("extra=" + (extra + 1));
    else if (selected >= 0) parts.push("item=" + (selected + 1));
    const address = parts.length ? "#" + parts.join("&") : "";
    if (address === location.hash) return;
    try {
      history.replaceState(null, "", address || location.pathname + location.search);
    } catch {
      // Some places where a page can be, such as a notebook, have no address.
    }
  }

  function readAddress() {
    const parts = new URLSearchParams(location.hash.slice(1));
    const read = (name, least, most) => {
      const text = parts.get(name);
      const value = /^\d{1,9}$/.test(text || "") ? Number(text) : -1;
      return value >= least && value <= most ? value : null;
    };
    showBin((read("bin", 1, data.bins.length) || 1) - 1);
    step = read("step", 0, bin.items.length) ?? step;
    const extra = read("extra", 1, bin.extras.length);
    select(extra ? bin.items.length + extra - 1 : (read("item", 1, bin.items.length) || 0) - 1);
    const wanted = parts.get("view");
    goTo(Object.hasOwn(VIEWS, wanted) ? wanted : "3d", false);
    changed();
  }

  // The camera. It looks at a point and goes around it. The width goes to the right, the
  // height up, and the depth from the back to the front.

  const canvas = get("view");
  const stage = get("stage");
  const camera = { turn: 0, tilt: 0, lens: 1, zoom: 1, move: [0, 0, 0] };
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let trip = null; // the change from one view to another

  function getAxes() {
    const { turn, tilt } = camera;
    const [st, ct, sp, cp] = [Math.sin(turn), Math.cos(turn), Math.sin(tilt), Math.cos(tilt)];
    return {
      right: [ct, 0, -st],
      up: [-st * sp, cp, -ct * sp],
      back: [st * cp, sp, ct * cp], // from the bin to the camera
    };
  }

  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const getAspect = () => Math.max(0.1, stage.clientWidth / Math.max(1, stage.clientHeight));

  /** Return where the camera is, and how far from what it looks at. */
  function getCamera() {
    const axes = getAxes();
    const aspect = getAspect();
    let first = 0; // the distance to see the whole bin
    for (let corner = 0; corner < 8; corner++) {
      const point = room.map((side, axis) => (corner >> axis & 1 ? side : -side) / 2);
      const nearer = dot(point, axes.back);
      first = Math.max(
        first,
        nearer + Math.abs(dot(point, axes.up)) / camera.lens,
        nearer + Math.abs(dot(point, axes.right)) / camera.lens / aspect,
      );
    }
    const distance = first * 1.38 * camera.zoom;
    const centre = room.map((side, axis) => side / 2 + camera.move[axis]);
    const eye = centre.map((value, axis) => value + axes.back[axis] * distance);
    return { ...axes, eye, distance, aspect };
  }

  /** Return the matrix that puts a point of the bin on the screen, column by column. */
  function getMatrix(view) {
    const { right, up, back, eye, distance, aspect } = view;
    const reach = 2 + Math.hypot(...camera.move);
    const near = Math.max(distance / 200, distance - reach);
    const far = distance + reach;
    const a = 1 / (camera.lens * aspect);
    const b = 1 / camera.lens;
    const c = (far + near) / (near - far);
    const d = (2 * far * near) / (near - far);
    const m = [];
    for (let axis = 0; axis < 3; axis++) {
      m.push(a * right[axis], b * up[axis], c * back[axis], -back[axis]);
    }
    const z = -dot(back, eye);
    m.push(-a * dot(right, eye), -b * dot(up, eye), c * z + d, -z);
    return m;
  }

  function toScreen(matrix, [x, y, z]) {
    const [a, b, , w] = [0, 1, 2, 3].map(
      (n) => matrix[n] * x + matrix[4 + n] * y + matrix[8 + n] * z + matrix[12 + n],
    );
    return [((a / w + 1) / 2) * stage.clientWidth, ((1 - b / w) / 2) * stage.clientHeight];
  }

  function moved() {
    trip = null;
    if (viewName) {
      viewName = "";
      showView();
      writeAddress();
    }
    draw();
  }

  function turn(x, y) {
    camera.turn -= x;
    camera.tilt = Math.max(0, Math.min(Math.PI / 2, camera.tilt + y));
    moved();
  }

  function shift(x, y) {
    const { right, up, distance } = getCamera();
    const scale = (2 * camera.lens * distance) / Math.max(1, stage.clientHeight);
    camera.move = camera.move.map((value, axis) =>
      Math.max(-1.2, Math.min(1.2, value + (up[axis] * y - right[axis] * x) * scale)),
    );
    draw();
  }

  function zoom(factor) {
    camera.zoom = Math.max(0.3, Math.min(12, camera.zoom * factor));
    draw();
  }

  function goTo(name, isSlow) {
    const [turnTo, tiltTo, lens] = VIEWS[name];
    // The shortest way around.
    const around = Math.round((camera.turn - turnTo) / (2 * Math.PI)) * 2 * Math.PI;
    const end = { turn: turnTo + around, tilt: tiltTo, lens, zoom: 1, move: [0, 0, 0] };
    viewName = name;
    if (isSlow && !reduced.matches) {
      trip = { start: { ...camera }, end, time: performance.now() };
    } else {
      trip = null;
      Object.assign(camera, end);
    }
  }

  function followTrip(now) {
    const part = Math.max(0, Math.min(1, (now - trip.time) / 260));
    const soft = 1 - (1 - part) ** 3;
    const mix = (a, b) => a + (b - a) * soft;
    const { start, end } = trip;
    camera.turn = mix(start.turn, end.turn);
    camera.tilt = mix(start.tilt, end.tilt);
    camera.lens = mix(start.lens, end.lens);
    camera.zoom = mix(start.zoom, end.zoom);
    camera.move = start.move.map((value, axis) => mix(value, end.move[axis]));
    if (part === 1) trip = null;
  }

  // The drawing

  const VERTEX = `#version 300 es
    in vec3 place; in vec3 side; in vec4 color; in vec4 face; in float mark;
    uniform mat4 matrix;
    out vec4 paint; out vec4 spot; flat out float strong;
    void main() {
      gl_Position = matrix * vec4(place, 1.0);
      float light = 0.8 + 0.2 * side.y + 0.08 * abs(side.z);
      paint = vec4(color.rgb * light, color.a);
      spot = face;
      strong = mark;
    }`;
  // The edges are painted on each side of a box, always with the same width on the screen.
  const FRAGMENT = `#version 300 es
    precision highp float;
    in vec4 paint; in vec4 spot; flat in float strong;
    uniform vec3 edge; uniform vec3 accent;
    out vec4 result;
    void main() {
      vec2 pixel = max(fwidth(spot.xy), vec2(1e-9));
      vec2 gap = min(spot.xy, spot.zw - spot.xy) / pixel;
      vec2 length = spot.zw / pixel;
      float width = min(strong > 0.5 ? 3.5 : 1.3, 0.16 * min(length.x, length.y));
      float line = 1.0 - smoothstep(width - 0.6, width + 0.6, min(gap.x, gap.y));
      vec3 ink = strong > 0.5 ? accent : mix(paint.rgb, edge, 0.8);
      float cover = mix(paint.a, max(paint.a, strong > 0.5 ? 1.0 : 0.42), line);
      result = vec4(mix(paint.rgb, ink, line) * cover, cover);
    }`;
  const VERTEX_LINE = `#version 300 es
    in vec3 place; uniform mat4 matrix;
    void main() { gl_Position = matrix * vec4(place, 1.0); }`;
  const FRAGMENT_LINE = `#version 300 es
    precision mediump float; uniform vec4 color; out vec4 result;
    void main() { result = vec4(color.rgb * color.a, color.a); }`;

  let gl = null;
  let boxProgram = null;
  let lineProgram = null;
  let solid = null;
  let clear = null;
  let frame = null;
  let zones = null;
  let door = null;
  let needsBoxes = true;
  let isWaiting = false;

  function makeProgram(vertex, fragment, names) {
    const program = gl.createProgram();
    for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
    }
    names.forEach((name, n) => gl.bindAttribLocation(program, n, name));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS) && !gl.isContextLost()) {
      throw new Error(gl.getProgramInfoLog(program));
    }
    return program;
  }

  function startDrawing() {
    boxProgram = makeProgram(VERTEX, FRAGMENT, ["place", "side", "color", "face", "mark"]);
    lineProgram = makeProgram(VERTEX_LINE, FRAGMENT_LINE, ["place"]);
    [solid, clear, frame, zones, door] = [0, 0, 0, 0, 0].map(() => ({
      buffer: gl.createBuffer(),
      size: 0,
    }));
    needsBoxes = true;
  }

  /** Add the six sides of a box: 15 numbers for each corner of each triangle. */
  function addBox(list, box, color, alpha, mark) {
    const corners = [[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]];
    for (let axis = 0; axis < 3; axis++) {
      const [u, v] = [(axis + 1) % 3, (axis + 2) % 3];
      const [lengthU, lengthV] = [box[u + 3] - box[u], box[v + 3] - box[v]];
      for (const end of [0, 1]) {
        for (const [i, j] of corners) {
          const place = [];
          place[axis] = box[axis + 3 * end];
          place[u] = box[u + 3 * i];
          place[v] = box[v + 3 * j];
          const side = [0, 0, 0];
          side[axis] = end ? 1 : -1;
          list.push(...place, ...side, ...color, alpha);
          list.push(i * lengthU, j * lengthV, lengthU, lengthV, mark);
        }
      }
    }
  }

  function send(target, numbers, each) {
    gl.bindBuffer(gl.ARRAY_BUFFER, target.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(numbers), gl.DYNAMIC_DRAW);
    target.size = numbers.length / each;
  }

  /** Return the boxes to draw, and how each one looks. */
  function listBoxes() {
    const last = step < bin.items.length && selected < 0 ? step - 1 : -1;
    return boxes.flatMap((box, n) => {
      const kind = getKind(n);
      if (!isShown(n) || kind === "zone") return [];
      const stands = n === selected || n === last;
      const isClear = !stands && (seeThrough || selected >= 0);
      const alpha = !isClear ? 1 : selected >= 0 ? 0.07 : 0.16;
      const mark = stands || n === hovered ? 1 : 0;
      // A shelf is always clear, to see what is under it.
      if (kind === "shelf") {
        const least = Math.min(alpha, stands ? 0.6 : 0.4);
        return [{ box, color: readColor("--shelf"), alpha: least, mark }];
      }
      return [{ box, color: getItemColor(n), alpha, mark }];
    });
  }

  const AXLE_OUT = 0.035; // how much the line of an axle goes out of the bin

  /** Return the marks that are on the floor, under the items. */
  function listFloor() {
    const bars = floor.axles.map(({ place }) => ({
      box: [-AXLE_OUT, -0.012, place - 0.004, room[0] + AXLE_OUT, 0, place + 0.004],
      color: readColor("--text"),
      alpha: 1,
      mark: 0,
    }));
    if (!floor.part) return bars;
    const [x1, z1, x2, z2] = floor.part;
    const box = [x1, -0.001, z1, x2, -0.001, z2];
    return [{ box, color: readColor("--good"), alpha: 0.2, mark: 0 }, ...bars];
  }

  const DOOR_OVER = 0.4; // how strong the door is where it is in front of an item

  /** Return the four bars around the door. They are out of the bin, next to its edges. */
  function listDoor(alpha) {
    if (!bin.door) return [];
    const [near, far] = [0.002, 0.024];
    const axis = bin.door === "front" ? 2 : 0;
    const across = 2 - axis;
    const [wide, high] = [room[across], room[1]];
    const start = bin.door === "left" ? -far : room[axis] + near;
    const color = readColor("--door");
    return [
      [-far, -far, -near, high + far],
      [wide + near, -far, wide + far, high + far],
      [-near, -far, wide + near, -near],
      [-near, high + near, wide + near, high + far],
    ].map(([from, low, to, top]) => {
      const box = [];
      [box[axis], box[axis + 3]] = [start, start + far - near];
      [box[across], box[across + 3]] = [from, to];
      [box[1], box[4]] = [low, top];
      return { box, color, alpha, mark: 0 };
    });
  }

  /** Return the lines of a zone: the edges, and both diagonals of each side. */
  function listLines(box) {
    const lines = [];
    for (let axis = 0; axis < 3; axis++) {
      const [u, v] = [(axis + 1) % 3, (axis + 2) % 3];
      const at = (end, i, j) => {
        const place = [];
        place[axis] = box[axis + 3 * end];
        place[u] = box[u + 3 * i];
        place[v] = box[v + 3 * j];
        return place;
      };
      for (const [i, j] of [[0, 0], [0, 1], [1, 0], [1, 1]]) lines.push([at(0, i, j), at(1, i, j)]);
      for (const end of [0, 1]) {
        lines.push([at(end, 0, 0), at(end, 1, 1)], [at(end, 0, 1), at(end, 1, 0)]);
      }
    }
    return lines;
  }

  /** Return the zones to draw. The ones that stand out go last. */
  function listZones() {
    const isStrong = (n) => n === selected || n === hovered;
    const shown = [...boxes.keys()].filter((n) => getKind(n) === "zone" && isShown(n));
    return shown
      .sort((a, b) => isStrong(a) - isStrong(b))
      .map((n) => ({ lines: listLines(boxes[n]), isStrong: isStrong(n) }));
  }

  function sendBoxes() {
    const [opaque, open] = [[], []];
    for (const { box, color, alpha, mark } of [...listFloor(), ...listBoxes()]) {
      addBox(alpha < 1 ? open : opaque, box, color, alpha, mark);
    }
    send(solid, opaque, 15);
    send(clear, open, 15);
    const bars = [];
    for (const { box, color, alpha, mark } of [...listDoor(1), ...listDoor(DOOR_OVER)]) {
      addBox(bars, box, color, alpha, mark);
    }
    send(door, bars, 15);

    const [w, h, d] = room;
    const out = 0.002; // so that it is not in the same place as the sides of the items
    const under = -out;
    const ground = [[0, 0], [w, 0], [w, d], [0, 0], [w, d], [0, d]];
    const lines = ground.flatMap(([x, z]) => [x, under, z]);
    for (let axis = 0; axis < 3; axis++) {
      const [u, v] = [(axis + 1) % 3, (axis + 2) % 3];
      for (const [i, j] of [[0, 0], [0, 1], [1, 0], [1, 1]]) {
        for (const end of [0, 1]) {
          const place = [];
          place[axis] = end ? room[axis] + out : -out;
          place[u] = i ? room[u] + out : -out;
          place[v] = j ? room[v] + out : -out;
          lines.push(...place);
        }
      }
    }
    send(frame, lines, 3);
    const crossed = listZones();
    send(zones, crossed.flatMap((zone) => zone.lines.flat(2)), 3);
    const weak = crossed.filter((zone) => !zone.isStrong);
    zones.weak = weak.flatMap((zone) => zone.lines.flat()).length;
    needsBoxes = false;
  }

  function readColor(name) {
    const text = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return [1, 3, 5].map((n) => parseInt(text.slice(n, n + 2), 16) / 255);
  }

  function useNumbers(sizes) {
    const total = sizes.reduce((a, b) => a + b, 0);
    let start = 0;
    for (let n = 0; n < 5; n++) {
      if (n >= sizes.length) {
        gl.disableVertexAttribArray(n);
        continue;
      }
      gl.enableVertexAttribArray(n);
      gl.vertexAttribPointer(n, sizes[n], gl.FLOAT, false, total * 4, start * 4);
      start += sizes[n];
    }
  }

  function drawNow(now) {
    isWaiting = false;
    if (!bin) return;
    if (trip) followTrip(now);
    const view = getCamera();
    const matrix = getMatrix(view);
    if (pen) {
      paint(matrix, view);
      placeLabels(matrix);
    } else if (gl && !gl.isContextLost()) {
      const density = window.devicePixelRatio || 1;
      const width = Math.max(1, Math.round(stage.clientWidth * density));
      const height = Math.max(1, Math.round(stage.clientHeight * density));
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      if (needsBoxes) sendBoxes();
      gl.viewport(0, 0, width, height);
      gl.clearColor(0, 0, 0, 0);
      gl.depthMask(true);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

      const paintLines = (mode, start, size, color, alpha) => {
        gl.uniform4f(gl.getUniformLocation(lineProgram, "color"), ...color, alpha);
        gl.drawArrays(mode, start, size);
      };
      gl.useProgram(boxProgram);
      gl.uniformMatrix4fv(gl.getUniformLocation(boxProgram, "matrix"), false, matrix);
      gl.uniform3f(gl.getUniformLocation(boxProgram, "edge"), ...readColor("--edge"));
      gl.uniform3f(gl.getUniformLocation(boxProgram, "accent"), ...readColor("--mark"));
      const paintDoor = (start) => {
        gl.bindBuffer(gl.ARRAY_BUFFER, door.buffer);
        useNumbers([3, 3, 4, 4, 1]);
        gl.drawArrays(gl.TRIANGLES, start, door.size / 2);
      };
      if (door.size) {
        // First of all, so that the items are over it. At the end it is painted again,
        // clear, where it is in front of them.
        paintDoor(0);
        gl.clear(gl.DEPTH_BUFFER_BIT);
      }
      gl.useProgram(lineProgram);
      gl.uniformMatrix4fv(gl.getUniformLocation(lineProgram, "matrix"), false, matrix);
      gl.bindBuffer(gl.ARRAY_BUFFER, frame.buffer);
      useNumbers([3]);
      paintLines(gl.TRIANGLES, 0, 6, readColor("--floor"), 1);
      paintLines(gl.LINES, 6, 24, readColor("--frame"), 1);
      gl.useProgram(boxProgram);
      for (const group of [solid, clear]) {
        // What is clear does not hide what is behind it.
        gl.depthMask(group === solid);
        gl.bindBuffer(gl.ARRAY_BUFFER, group.buffer);
        useNumbers([3, 3, 4, 4, 1]);
        gl.drawArrays(gl.TRIANGLES, 0, group.size);
      }
      gl.depthMask(true);
      if (door.size) {
        // Only what is nearest, or its sides would be one over another.
        gl.colorMask(false, false, false, false);
        paintDoor(door.size / 2);
        gl.colorMask(true, true, true, true);
        gl.depthFunc(gl.LEQUAL);
        paintDoor(door.size / 2);
        gl.depthFunc(gl.LESS);
      }
      if (zones.size) {
        gl.useProgram(lineProgram);
        gl.bindBuffer(gl.ARRAY_BUFFER, zones.buffer);
        useNumbers([3]);
        paintLines(gl.LINES, 0, zones.weak, readColor("--zone"), selected < 0 ? 0.8 : 0.3);
        paintLines(gl.LINES, zones.weak, zones.size - zones.weak, readColor("--mark"), 1);
      }
      placeLabels(matrix);
    }
    if (trip) draw();
  }

  // The same drawing without WebGL, which many browsers do not have: it is off, or the
  // graphics card is not good enough. It paints each point, and keeps how near it is.

  const MOST_POINTS = 1.4e6; // on large screens it is less sharp, but it still moves well
  let pen = null; // only without WebGL
  let picture = null;
  let nearness = null;

  function paint(matrix, view) {
    const [across, down] = [stage.clientWidth || 1, stage.clientHeight || 1];
    const sharp = Math.min(devicePixelRatio || 1, Math.sqrt(MOST_POINTS / across / down));
    const width = Math.max(1, Math.round(across * sharp));
    const height = Math.max(1, Math.round(down * sharp));
    if (!picture || canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
      picture = pen.createImageData(width, height);
      nearness = new Float32Array(width * height);
    }
    const points = picture.data;
    const toByte = (color) => color.map((value) => value * 255);
    const back = toByte(readColor("--back"));
    new Uint32Array(points.buffer).fill(
      new Uint32Array(new Uint8Array([...back.map(Math.round), 255]).buffer)[0],
    );
    nearness.fill(0);

    /** Return where a point is on the picture, and how near. Behind the camera, null. */
    const project = (x, y, z) => {
      const far = matrix[3] * x + matrix[7] * y + matrix[11] * z + matrix[15];
      if (far < 0.02) return null;
      const a = matrix[0] * x + matrix[4] * y + matrix[8] * z + matrix[12];
      const b = matrix[1] * x + matrix[5] * y + matrix[9] * z + matrix[13];
      return [((a / far + 1) / 2) * width, ((1 - b / far) / 2) * height, 1 / far];
    };

    /** Paint a side, with its four corners in order. An ink is the color of its edge. */
    const paintSide = (corners, color, alpha, ink, thick) => {
      if (corners.includes(null)) return;
      const [p, q, , s] = corners;
      const area = (q[0] - p[0]) * (s[1] - p[1]) - (q[1] - p[1]) * (s[0] - p[0]);
      if (Math.abs(area) < 1e-3) return;
      const sign = Math.sign(area);
      // How far a point is from each edge, inside: a * x + b * y + c.
      const edges = corners.map((from, n) => {
        const to = corners[(n + 1) % 4];
        const [x, y] = [to[0] - from[0], to[1] - from[1]];
        const long = (Math.hypot(x, y) || 1) * sign;
        return [-y / long, x / long, (y * from[0] - x * from[1]) / long];
      });
      const [[a0, b0, c0], [a1, b1, c1], [a2, b2, c2], [a3, b3, c3]] = edges;
      const [across1, across2] = [corners[2], corners[3]].map(
        ([x, y], n) => edges[n][0] * x + edges[n][1] * y + edges[n][2],
      );
      const line = Math.min(thick * sharp, 0.16 * Math.min(across1, across2));
      const edgeAlpha = Math.max(alpha, thick > 2 ? 1 : 0.42);
      // The nearness changes evenly along the picture.
      const nearX = ((q[2] - p[2]) * (s[1] - p[1]) - (s[2] - p[2]) * (q[1] - p[1])) / area;
      const nearY = ((s[2] - p[2]) * (q[0] - p[0]) - (q[2] - p[2]) * (s[0] - p[0])) / area;
      const nearC = p[2] - nearX * p[0] - nearY * p[1];

      const tops = corners.map((corner) => corner[1]);
      const first = Math.max(0, Math.ceil(Math.min(...tops) - 0.5));
      const last = Math.min(height - 1, Math.floor(Math.max(...tops) - 0.5));
      for (let row = first; row <= last; row++) {
        const y = row + 0.5;
        let [low, high] = [0, width];
        for (const [a, b, c] of edges) {
          const rest = b * y + c;
          if (a > 1e-12) low = Math.max(low, -rest / a);
          else if (a < -1e-12) high = Math.min(high, -rest / a);
          else if (rest < 0) high = -1;
        }
        const end = Math.min(width - 1, Math.floor(high - 0.5));
        for (let column = Math.max(0, Math.ceil(low - 0.5)); column <= end; column++) {
          const x = column + 0.5;
          const at = row * width + column;
          const near = nearX * x + nearY * y + nearC;
          if (near <= nearness[at]) continue;
          const gap = Math.min(
            a0 * x + b0 * y + c0,
            a1 * x + b1 * y + c1,
            a2 * x + b2 * y + c2,
            a3 * x + b3 * y + c3,
          );
          const inked = Math.max(0, Math.min(1, (line + 0.6 - gap) / 1.2));
          const cover = alpha + (edgeAlpha - alpha) * inked;
          const byte = at * 4;
          for (let n = 0; n < 3; n++) {
            const tone = color[n] + (ink[n] - color[n]) * inked;
            points[byte + n] += (tone - points[byte + n]) * cover;
          }
          if (alpha === 1) nearness[at] = near;
        }
      }
    };

    const paintLine = (from, to, color, cover = 1) => {
      if (!from || !to) return;
      const steps = Math.ceil(Math.max(Math.abs(to[0] - from[0]), Math.abs(to[1] - from[1])));
      for (let n = 0; n <= Math.min(steps, 4 * (width + height)); n++) {
        const [x, y, near] = from.map((value, axis) => value + ((to[axis] - value) * n) / steps);
        const [column, row] = [Math.floor(x), Math.floor(y)];
        if (!(column >= 0 && column < width && row >= 0 && row < height)) continue;
        const at = row * width + column;
        if (near <= nearness[at]) continue;
        for (let k = 0; k < 3; k++) points[at * 4 + k] += (color[k] - points[at * 4 + k]) * cover;
      }
    };

    const [edge, accent] = [toByte(readColor("--edge")), toByte(readColor("--mark"))];
    const paintBox = ({ box, color, alpha, mark }, isDoor = false) => {
      for (let axis = 0; axis < 3; axis++) {
        const [u, v] = [(axis + 1) % 3, (axis + 2) % 3];
        for (const end of [0, 1]) {
          const place = box[axis + 3 * end];
          const isInFront = end ? view.eye[axis] > place : view.eye[axis] < place;
          if ((alpha === 1 || isDoor) && !isInFront) continue;
          const corners = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([i, j]) => {
            const corner = [];
            corner[axis] = place;
            corner[u] = box[u + 3 * i];
            corner[v] = box[v + 3 * j];
            return project(...corner);
          });
          const light = 0.8 + (axis === 1 ? (end ? 0.2 : -0.2) : 0) + (axis === 2 ? 0.08 : 0);
          const tone = color.map((value) => value * 255 * light);
          const ink = mark ? accent : tone.map((value, n) => value + (edge[n] - value) * 0.8);
          paintSide(corners, tone, alpha, ink, mark ? 3.5 : 1.3);
        }
      }
    };

    // As with WebGL: the door goes under everything, and at the end over it, but clear.
    for (const bar of listDoor(1)) paintBox(bar, true);
    nearness.fill(0);
    const [w, h, d] = room;
    const out = 0.002;
    const floorColor = toByte(readColor("--floor"));
    const ground = [[0, 0], [w, 0], [w, d], [0, d]].map(([x, z]) => project(x, -out, z));
    paintSide(ground, floorColor, 1, floorColor, 0);

    const list = [...listFloor(), ...listBoxes()];
    list.filter(({ alpha }) => alpha === 1).forEach((one) => paintBox(one));
    const frameColor = toByte(readColor("--frame"));
    for (let axis = 0; axis < 3; axis++) {
      for (const [i, j] of [[0, 0], [0, 1], [1, 0], [1, 1]]) {
        const ends = [0, 1].map((end) => {
          const corner = [];
          corner[axis] = end;
          corner[(axis + 1) % 3] = i;
          corner[(axis + 2) % 3] = j;
          return project(...corner.map((one, n) => (one ? [w, h, d][n] + out : -out)));
        });
        paintLine(...ends, frameColor);
      }
    }
    list.filter(({ alpha }) => alpha < 1).forEach((one) => paintBox(one));
    for (const bar of listDoor(DOOR_OVER)) paintBox(bar, true);
    for (const { lines, isStrong } of listZones()) {
      const color = isStrong ? accent : toByte(readColor("--zone"));
      const cover = isStrong ? 1 : selected < 0 ? 0.8 : 0.3;
      for (const ends of lines) paintLine(...ends.map((end) => project(...end)), color, cover);
    }
    pen.putImageData(picture, 0, 0);
  }

  function draw() {
    if (isWaiting) return;
    isWaiting = true;
    requestAnimationFrame(drawNow);
  }

  const labels = ["width", "height", "depth", "corner"].map(() => {
    const label = make("span");
    get("labels").append(label);
    return label;
  });

  /** Put the sizes next to the edges of the bin that are in front. */
  function placeLabels(matrix) {
    const { back, right } = getCamera();
    const [w, h, d] = room;
    const x = back[0] >= -1e-9 ? w : 0;
    const z = back[2] >= -1e-9 ? d : 0;
    const y = camera.tilt > 1.1 ? h : 0; // from above, the floor can be covered
    // The depth goes in the middle, or where no axle seems to point at it.
    const isFree = (part) =>
      camera.tilt > 1.1 || floor.axles.every(({ place }) => Math.abs(place / d - part) > 0.24);
    const along = d * ([0.5, 0.25, 0.75].find(isFree) ?? 0.5);
    // The height goes on the vertical edge that is most to the left.
    const edges = [[0, 0], [w, 0], [0, d], [w, d]];
    edges.sort((a, b) => a[0] * right[0] + a[1] * right[2] - b[0] * right[0] - b[1] * right[2]);
    const places = [
      [[w / 2, y, z], "width " + bin.size[0], Math.abs(right[0]) > 0.15],
      [[edges[0][0], h / 2, edges[0][1]], "height " + bin.size[1], camera.tilt < 1.4],
      [[x, y, along], "depth " + bin.size[2], Math.abs(right[2]) > 0.15 || camera.tilt > 0.5],
      [[0, 0, 0], "0", step === 0],
    ];
    const middle = toScreen(matrix, [w / 2, h / 2, d / 2]);
    places.forEach(([place, text, isVisible], n) => {
      const label = labels[n];
      label.hidden = !isVisible;
      if (!isVisible) return;
      label.textContent = text;
      const [left, top] = toScreen(matrix, place);
      // A little out of the bin, to not cover it.
      const [toX, toY] = [left - middle[0], top - middle[1]];
      const far = Math.hypot(toX, toY) || 1;
      const space = 16 + (Math.abs(toX) / far) * (label.offsetWidth / 2);
      const keep = (at, half, most) => Math.max(half + 3, Math.min(most - half - 3, at));
      const atX = keep(left + (toX / far) * space, label.offsetWidth / 2, stage.clientWidth);
      const atY = keep(top + (toY / far) * space, label.offsetHeight / 2, stage.clientHeight);
      label.style.transform =
        "translate(" + atX.toFixed(1) + "px," + atY.toFixed(1) + "px) translate(-50%,-50%)";
    });
    const taken = [...labels, get("views"), get("zoom")];
    for (const { place, label } of floor.axles) {
      // At the end of its line that is in front, or else at the other one.
      const [one, other] = (x ? [1, 0] : [0, 1]).map((end) =>
        toScreen(matrix, [end ? w + AXLE_OUT : -AXLE_OUT, 0, place]),
      );
      const [toX, toY] = [one[0] - other[0], one[1] - other[1]];
      const long = Math.hypot(toX, toY);
      // First as if the line went on. From the side, it is only a point.
      const way = long > 1 ? [toX / long, toY / long] : [0, 1];
      const starts = [[...one, way], [...other, way.map((value) => -value)]];
      placeWord(matrix, label, starts, taken, [8, 34, 60]);
      taken.push(label);
    }
    doorLabel.hidden = !bin.door;
    if (bin.door) placeDoorLabel(matrix, taken);
    placeMarks(matrix);
  }

  /** Draw the center of gravity over the items, small, and the edge of its part. */
  function placeMarks(matrix) {
    const isInFront = ([x, y, z]) =>
      matrix[3] * x + matrix[7] * y + matrix[11] * z + matrix[15] > 0.02;
    const show = (id, places) => {
      const isShown = Boolean(places) && places.every(isInFront);
      get(id).toggleAttribute("hidden", !isShown);
      return isShown && places.map((place) => toScreen(matrix, place));
    };
    const [x1, z1, x2, z2] = floor.part ?? [];
    const edge = show("allowed", floor.part && [[x1, 0, z1], [x2, 0, z1], [x2, 0, z2], [x1, 0, z2]]);
    for (const line of get("allowed").children) if (edge) line.setAttribute("points", edge.join(" "));
    const { center } = floor;
    const ends = show("center-mark", center && [center, [center[0], 0, center[2]]]);
    if (!ends) return;
    const [ball, foot] = ends;
    get("ball").setAttribute("transform", "translate(" + ball + ")");
    get("foot").setAttribute("transform", "translate(" + foot + ")");
    for (const line of get("center-mark").querySelectorAll("line")) {
      const places = { x1: ball[0], y1: ball[1], x2: foot[0], y2: foot[1] };
      for (const [name, value] of Object.entries(places)) line.setAttribute(name, value);
    }
  }

  const doorLabel = make("span", "Door", "door");
  get("labels").append(doorLabel);

  /** Put the word next to the door. */
  function placeDoorLabel(matrix, taken) {
    const [w, h, d] = room;
    const at = (x, y, z) => toScreen(matrix, [x * w, y * h, z * d]);
    // Along the edges of the door, first above: how far across, and how high.
    const starts = [
      [0.5, 1], [0.25, 1], [0.75, 1], [0, 1], [1, 1], [0, 0.75], [1, 0.75],
      [0, 0.25], [1, 0.25], [0, 0], [1, 0], [0.25, 0], [0.75, 0], [0.5, 0],
    ].map(([across, up]) =>
      bin.door === "front" ? at(across, up, 1) : at(bin.door === "left" ? 0 : 1, up, across),
    );
    placeWord(matrix, doorLabel, starts, taken, [16]);
  }

  /** Put a word next to one of some points, the first where it covers nothing. */
  function placeWord(matrix, label, starts, others, gaps) {
    const [w, h, d] = room;
    const middle = toScreen(matrix, [w / 2, h / 2, d / 2]);
    const [halfWide, halfHigh] = [label.offsetWidth / 2, label.offsetHeight / 2];
    const area = stage.getBoundingClientRect();
    const taken = others
      .filter((element) => !element.hidden)
      .map((element) => element.getBoundingClientRect());
    const at = (x, y, z) => toScreen(matrix, [x * w, y * h, z * d]);
    const sides = [0, 1, 2].flatMap((axis) =>
      [0, 1].map((end) =>
        [[0, 0], [1, 0], [1, 1], [0, 1]].map(([i, j]) => {
          const corner = [];
          [corner[axis], corner[(axis + 1) % 3], corner[(axis + 2) % 3]] = [end, i, j];
          return at(...corner);
        }),
      ),
    );
    const isOverBin = (x, y) =>
      sides.some((corners) => {
        const turns = corners.map(([a, b], n) => {
          const [c, e] = corners[(n + 1) % 4];
          return (c - a) * (y - b) - (e - b) * (x - a);
        });
        return turns.every((one) => one >= 0) || turns.every((one) => one <= 0);
      });

    const keep = (value, half, most) => Math.max(half + 3, Math.min(most - half - 3, value));
    /** Return how much is under the word when its middle is at a point. */
    const measure = (x, y) => {
      let covered = 0;
      for (const i of [-1, 0, 1]) {
        for (const j of [-1, 0, 1]) covered += isOverBin(x + i * halfWide, y + j * halfHigh);
      }
      for (const other of taken) {
        const isApart =
          other.right - area.left < x - halfWide - 2 || other.left - area.left > x + halfWide + 2 ||
          other.bottom - area.top < y - halfHigh - 2 || other.top - area.top > y + halfHigh + 2;
        if (!isApart) covered += 10;
      }
      return covered;
    };
    // From each point it goes its own way, if it has one, or away from the bin, or else
    // only to one side, up or down.
    const places = starts.flatMap(([left, top, way]) => {
      const [toX, toY] = [left - middle[0], top - middle[1]];
      const far = Math.hypot(toX, toY) || 1;
      const ways = [[toX / far, toY / far], [Math.sign(toX), 0], [0, Math.sign(toY)]];
      if (way) ways.unshift(way);
      return gaps.flatMap((gap) =>
        ways.map(([x, y]) => {
          const space = gap + Math.abs(x) * halfWide + Math.abs(y) * halfHigh;
          return [
            keep(left + x * space, halfWide, stage.clientWidth),
            keep(top + y * space, halfHigh, stage.clientHeight),
          ];
        }),
      );
    });
    let best = places[0];
    let least = Infinity;
    for (const place of places) {
      const covered = measure(...place);
      if (covered < least) [best, least] = [place, covered];
      if (!covered) break;
    }
    label.style.transform =
      "translate(" + best[0].toFixed(1) + "px," + best[1].toFixed(1) + "px) translate(-50%,-50%)";
  }

  /** Return the item that is under a point of the view, or -1. */
  function findItem(event) {
    const area = canvas.getBoundingClientRect();
    const across = ((event.clientX - area.left) / area.width) * 2 - 1;
    const upwards = 1 - ((event.clientY - area.top) / area.height) * 2;
    const { right, up, back, eye, aspect } = getCamera();
    const way = [0, 1, 2].map(
      (axis) =>
        right[axis] * across * camera.lens * aspect + up[axis] * upwards * camera.lens - back[axis],
    );
    let found = -1;
    let nearest = Infinity;
    let isFoundZone = true; // a solid box always wins over a zone, also from behind
    boxes.forEach((box, n) => {
      if (!isShown(n)) return;
      let [enter, leave] = [0, Infinity];
      for (let axis = 0; axis < 3; axis++) {
        const a = (box[axis] - eye[axis]) / way[axis];
        const b = (box[axis + 3] - eye[axis]) / way[axis];
        if (way[axis] === 0) {
          if (eye[axis] < box[axis] || eye[axis] > box[axis + 3]) return;
          continue;
        }
        enter = Math.max(enter, Math.min(a, b));
        leave = Math.min(leave, Math.max(a, b));
      }
      if (enter >= leave) return;
      const isZone = getKind(n) === "zone";
      const isBetter = isZone === isFoundZone ? enter < nearest : isFoundZone;
      if (isBetter) {
        nearest = enter;
        found = n;
        isFoundZone = isZone;
      }
    });
    return found;
  }

  // What the user does

  function hover(number, event) {
    const tip = get("tip");
    tip.hidden = number < 0;
    if (number >= 0) {
      const stop = getStop(number);
      tip.textContent = getName(number) + (stop ? ", stop " + stop : "");
      const area = stage.getBoundingClientRect();
      const left = Math.min(event.clientX - area.left + 14, area.width - tip.offsetWidth - 4);
      const top = Math.min(event.clientY - area.top + 14, area.height - tip.offsetHeight - 4);
      tip.style.transform = "translate(" + Math.max(0, left) + "px," + Math.max(0, top) + "px)";
    }
    if (number !== hovered) {
      hovered = number;
      needsBoxes = true;
      draw();
    }
  }

  function listen() {
    const fingers = new Map();
    let start = [0, 0];
    let isDrag = false;

    canvas.addEventListener("pointerdown", (event) => {
      if (!fingers.size) {
        start = [event.clientX, event.clientY];
        isDrag = false;
      }
      fingers.set(event.pointerId, [event.clientX, event.clientY]);
      if (fingers.size > 1) isDrag = true; // two fingers never select
      canvas.setPointerCapture(event.pointerId);
      hover(-1);
    });
    canvas.addEventListener("pointermove", (event) => {
      const before = fingers.get(event.pointerId);
      if (!before) {
        if (event.pointerType === "mouse") hover(findItem(event), event);
        return;
      }
      const [x, y] = [event.clientX - before[0], event.clientY - before[1]];
      if (fingers.size === 1) {
        // A click is never perfectly still.
        isDrag ||= Math.hypot(event.clientX - start[0], event.clientY - start[1]) >= 5;
        if (!isDrag) return;
        if (event.shiftKey || event.buttons & 2) shift(x, y);
        else turn(x * 0.008, y * 0.008);
      } else if (fingers.size === 2) {
        const [other] = [...fingers].filter(([id]) => id !== event.pointerId).map(([, at]) => at);
        const from = Math.hypot(before[0] - other[0], before[1] - other[1]);
        const to = Math.hypot(event.clientX - other[0], event.clientY - other[1]);
        if (from > 0 && to > 0) zoom(from / to);
        shift(x / 2, y / 2);
      }
      fingers.set(event.pointerId, [event.clientX, event.clientY]);
    });
    canvas.addEventListener("pointerup", (event) => {
      const isClick = fingers.delete(event.pointerId) && !isDrag && event.button === 0;
      if (!isClick) return;
      const number = findItem(event);
      select(number === selected ? -1 : number);
      changed();
    });
    canvas.addEventListener("pointercancel", (event) => fingers.delete(event.pointerId));
    canvas.addEventListener("pointerleave", () => hover(-1));
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    canvas.addEventListener("dblclick", () => {
      goTo("3d", true);
      changed();
    });
    canvas.addEventListener(
      "wheel",
      (event) => {
        event.preventDefault();
        const lines = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 400 : 1;
        zoom(Math.exp(Math.max(-240, Math.min(240, event.deltaY * lines)) * 0.0015));
      },
      { passive: false },
    );

    canvas.addEventListener("keydown", (event) => {
      if (event.ctrlKey || event.altKey || event.metaKey) return;
      const arrows = {
        ArrowLeft: [-1, 0],
        ArrowRight: [1, 0],
        ArrowUp: [0, -1],
        ArrowDown: [0, 1],
      };
      const arrow = arrows[event.key];
      const view = { 0: "3d", 1: "3d", 2: "front", 3: "side", 4: "top" }[event.key];
      if (arrow && event.shiftKey) shift(arrow[0] * 30, arrow[1] * 30);
      else if (arrow) turn(arrow[0] * 0.12, arrow[1] * 0.12);
      else if (event.key === "+" || event.key === "=") zoom(1 / 1.2);
      else if (event.key === "-") zoom(1.2);
      else if (view) {
        goTo(view, true);
        changed();
      } else return;
      event.preventDefault();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || selected < 0) return;
      select(-1);
      changed();
    });

    for (const button of get("views").children) {
      button.addEventListener("click", () => {
        goTo(button.dataset.view, true);
        changed();
      });
    }
    get("reset").addEventListener("click", () => {
      goTo("3d", true);
      changed();
    });
    get("zoom-in").addEventListener("click", () => zoom(1 / 1.25));
    get("zoom-out").addEventListener("click", () => zoom(1.25));
    get("step").addEventListener("input", (event) => setStep(Number(event.target.value)));
    get("less").addEventListener("click", () => setStep(step - 1));
    get("more").addEventListener("click", () => setStep(step + 1));
    get("search").addEventListener("input", filterItems);
    get("through").addEventListener("change", (event) => {
      seeThrough = event.target.checked;
      changed();
    });
    get("color").addEventListener("click", () => {
      byStop = !byStop;
      showColors();
      changed();
    });
    get("clear").addEventListener("click", () => {
      const row = rows[selected];
      select(-1);
      changed();
      row.focus(); // the button that had the focus is gone
    });

    window.addEventListener("hashchange", readAddress);
    new ResizeObserver(draw).observe(stage);
    window.addEventListener("resize", draw);
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
      needsBoxes = true; // the door and the shelves have a color of the theme
      draw();
    });
    canvas.addEventListener("webglcontextlost", (event) => event.preventDefault());
    canvas.addEventListener("webglcontextrestored", () => {
      startDrawing();
      draw();
    });
  }

  if (!fillPage()) return;
  gl = canvas.getContext("webgl2", { antialias: true, premultipliedAlpha: true });
  if (gl) startDrawing();
  else pen = canvas.getContext("2d");
  if (!gl && !pen) {
    get("no-view").hidden = false;
    for (const id of ["view", "labels", "views", "zoom", "help"]) get(id).hidden = true;
  }
  listen();
  readAddress();
})();
