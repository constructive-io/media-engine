// The page `media photos serve` serves: go through a collection, name its faces, fix dates, put it in order.
"use strict";

const TOKEN = document.querySelector('meta[name="token"]').content;
const PAGE = 300;
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  for (const child of children) if (child != null) node.append(child);
  return node;
};

async function get(path) {
  const answer = await fetch(path);
  const body = await answer.json();
  if (!answer.ok) throw new Error(body.error || answer.statusText);
  return body;
}
async function post(path, body) {
  const answer = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Token": TOKEN }, body: JSON.stringify(body),
  });
  const reply = await answer.json();
  if (!answer.ok) { status(reply.error || answer.statusText, true); throw new Error(reply.error); }
  return reply;
}
function status(text, bad = false) {
  const node = $("status");
  node.textContent = text;
  node.style.color = bad ? "var(--warn)" : "";
}

// What there is ---------------------------------------------------------------------------------

let summary = null;
let names = [];

async function refresh() {
  [summary, names] = await Promise.all([get("/api/summary"), get("/api/names")]);
  $("count-groups").textContent = summary.groups || "";
  $("count-suggested").textContent = summary.suggested || "";
  $("count-unsorted").textContent = summary.unsorted || "";
  $("count-alike").textContent = summary.alike || "";
  status(`${summary.photos.toLocaleString()} photos · ${summary.faces.toLocaleString()} faces · ` +
         `${summary.named.toLocaleString()} named` + (summary.unlooked ? ` · ${summary.unlooked} not yet looked at` : ""));
  $("names").replaceChildren(...names.map((n) => el("option", { value: n.name })));
  for (const select of [$("f-who"), document.querySelector('#organize select[name="who"]')]) {
    const chosen = select.value;
    select.replaceChildren(select.firstElementChild, ...names.filter((n) => n.faces).map(
      (n) => el("option", { value: select.id === "f-who" ? n.id : n.name, textContent: `${n.name} (${n.faces})` })));
    select.value = chosen;
  }
  drawYears();
}

function personFor(text) {
  const wanted = text.trim().toLowerCase();
  return names.find((n) => n.name.toLowerCase() === wanted);
}

// Asks whether a name nobody has yet is someone new. Returns [who, new] or null.
function whoIs(text) {
  const who = text.trim();
  if (!who) return null;
  const known = personFor(who);
  if (known) return [known.id, false];
  if (!confirm(`Add ${who} as someone new?`)) return null;
  return [who, true];
}

// Tabs -------------------------------------------------------------------------------------------

const shown = {};
const VIEWS = { photos: drawGrid, groups: loadGroups, review: loadReview, people: loadPeople, sort: loadSort, alike: loadAlike, organize: loadBatches };

function show(view) {
  if (!(view in VIEWS)) view = "photos"; // an old or mistyped link
  for (const button of document.querySelectorAll("#tabs button")) button.classList.toggle("on", button.dataset.view === view);
  for (const section of document.querySelectorAll(".view")) section.classList.toggle("on", section.id === `view-${view}`);
  location.hash = view;
  VIEWS[view]();
  shown.view = view;
}
for (const button of document.querySelectorAll("#tabs button")) button.onclick = () => show(button.dataset.view);

// Photos: every photograph in the order it was taken, only those on screen drawn -----------------

const filter = { who: "", year: "", undated: false, unnamed: false, unsorted: false, folder: "" };
let total = 0;
let pages = new Map();
let wanted = new Set();

function query(offset) {
  const asks = new URLSearchParams({ offset, limit: PAGE });
  if (filter.who) asks.set("who", filter.who);
  if (filter.year) asks.set("year", filter.year);
  if (filter.undated) asks.set("undated", "1");
  if (filter.unsorted) asks.set("unsorted", "1");
  if (filter.unnamed) asks.set("unnamed", "1");
  if (filter.folder) asks.set("folder", filter.folder);
  return `/api/photos?${asks}`;
}

async function loadPage(number) {
  if (pages.has(number) || wanted.has(number)) return;
  wanted.add(number);
  try {
    const answer = await get(query(number * PAGE));
    total = answer.total;
    pages.set(number, answer.photos);
  } finally {
    wanted.delete(number);
  }
  drawGrid();
}

function photoAt(index) {
  const page = pages.get(Math.floor(index / PAGE));
  return page ? page[index % PAGE] : undefined;
}

async function resetGrid() {
  pages = new Map();
  total = 0;
  $("scroller").scrollTop = 0;
  await loadPage(0);
}

function layout() {
  const scroller = $("scroller");
  const tile = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--tile"));
  const gap = 6;
  const width = scroller.clientWidth - gap;
  const columns = Math.max(1, Math.floor(width / (tile + gap)));
  const side = (width - gap * columns) / columns;
  return { columns, row: side + gap, gap };
}

function drawGrid() {
  if (!pages.size) { loadPage(0); return; }
  const scroller = $("scroller");
  const { columns, row, gap } = layout();
  const rows = Math.ceil(total / columns);
  $("sizer").style.height = `${rows * row + gap}px`;
  const first = Math.max(0, Math.floor(scroller.scrollTop / row) - 2);
  const last = Math.min(rows, Math.ceil((scroller.scrollTop + scroller.clientHeight) / row) + 2);
  const grid = $("grid");
  grid.style.top = `${first * row}px`;
  const tiles = [];
  for (let index = first * columns; index < Math.min(total, last * columns); index += 1) {
    const photo = photoAt(index);
    if (!photo) { loadPage(Math.floor(index / PAGE)); tiles.push(el("div", { className: "tile" })); continue; }
    const guess = !photo.date || photo.source === "file" || photo.source === "folder";
    const tile = el("div", { className: "tile", title: `${photo.name}\n${photo.people.join(", ")}` },
      el("img", { src: `/thumb/${photo.id}?s=256`, loading: "lazy", alt: "" }),
      el("div", { className: `when${guess ? " guess" : ""}`, textContent: photo.date || "undated" }));
    if (photo.sorted) tile.append(el("span", { className: "sorted", textContent: "✓", title: "sorted" }));
    else if (photo.done) tile.append(el("span", { className: "done", textContent: "✓", title: "done, not sorted yet" }));
    if (photo.faces > photo.people.length) tile.append(el("span", { className: "badge", textContent: photo.faces - photo.people.length, title: "faces not named" }));
    tile.onclick = () => viewer.open(index);
    tiles.push(tile);
  }
  grid.replaceChildren(...tiles);
  if (!total) grid.replaceChildren(el("p", { className: "empty", textContent: "No photographs here. Add some with: media photos add FOLDER" }));
}
$("scroller").addEventListener("scroll", () => requestAnimationFrame(drawGrid), { passive: true });
addEventListener("resize", () => requestAnimationFrame(drawGrid));

function drawYears() {
  const items = [el("li", { className: filter.year || filter.undated ? "" : "on" }, el("span", { textContent: "All" }), el("span", { textContent: summary.photos.toLocaleString() }))];
  items[0].onclick = () => { filter.year = ""; filter.undated = false; $("f-undated").checked = false; drawYears(); resetGrid(); };
  for (const [year, count] of summary.years) {
    if (year == null) {
      const item = el("li", { className: filter.undated && !filter.year ? "on" : "" },
        el("span", { textContent: "Undated" }), el("span", { textContent: count.toLocaleString() }));
      item.onclick = () => { filter.year = ""; filter.undated = true; $("f-undated").checked = true; drawYears(); resetGrid(); };
      items.push(item);
      continue;
    }
    const item = el("li", { className: String(year) === filter.year ? "on" : "" },
      el("span", { textContent: year }), el("span", { textContent: count.toLocaleString() }));
    item.onclick = () => { filter.year = String(year); drawYears(); resetGrid(); };
    items.push(item);
  }
  $("years").replaceChildren(...items);
}

$("f-unnamed").onchange = (event) => { filter.unnamed = event.target.checked; resetGrid(); };
$("f-unsorted").onchange = (event) => { filter.unsorted = event.target.checked; resetGrid(); };
$("f-undated").onchange = (event) => { filter.undated = event.target.checked; drawYears(); resetGrid(); };
$("f-who").onchange = (event) => { filter.who = event.target.value; resetGrid(); };
let typing;
$("f-folder").oninput = (event) => { clearTimeout(typing); typing = setTimeout(() => { filter.folder = event.target.value; resetGrid(); }, 300); };

// The viewer: one photograph, its faces and its date ----------------------------------------------

const viewer = {
  index: -1, list: null, photo: null, drawing: false,

  // Open the photograph at `index` of the grid, or one of a list of photograph ids.
  async open(index, list = null) {
    this.index = index;
    this.list = list;
    const id = list ? list[index] : photoAt(index)?.id;
    if (!id) return;
    $("viewer").hidden = false;
    this.photo = await get(`/api/photo/${id}`);
    const img = $("v-img");
    img.onload = () => this.drawBoxes();
    img.src = `/thumb/${id}?s=1600`;
    $("v-name").textContent = this.photo.name;
    $("v-path").textContent = this.photo.path;
    $("v-date").textContent = this.photo.date || "undated";
    $("v-source").textContent = this.photo.source ? `from the ${this.photo.source}` : "";
    $("v-date-input").value = "";
    this.drawFaces();
    this.drawSort();
    if (img.complete) this.drawBoxes();
  },

  async reload() {
    this.photo = await get(`/api/photo/${this.photo.id}`);
    this.drawBoxes();
    this.drawFaces();
    this.drawSort();
  },

  drawSort() {
    const will = $("v-will");
    const photo = this.photo;
    will.className = `will${photo.sorted ? " sorted" : ""}`;
    will.textContent = photo.sorted ? `Sorted as ${photo.name}` : photo.willBe ? `Will be ${photo.willBe}` : "Not ready: add its folder again to give it an id";
    $("v-done").textContent = photo.sorted ? "Sorted ✓" : photo.done ? "Done ✓ (sort it)" : "Done";
    $("v-done").append(" ", el("kbd", { textContent: "D" }));
    $("v-done").disabled = photo.sorted || !photo.willBe;
  },

  // Done: marked, and sorted straight away when a sorted folder is set and that is asked for; then the next photo.
  async done() {
    const photo = this.photo;
    if (!photo || photo.sorted || !photo.willBe) return;
    const into = sortFolder();
    const auto = $("s-auto").checked && into;
    const answer = await post("/api/done", { photos: [photo.id], ...(auto ? { into } : {}) });
    if (answer.failed && answer.failed.length) { status(`Not sorted: ${answer.failed[0][1]}`, true); return this.reload(); }
    status(auto ? `Sorted as ${photo.willBe}` + (answer.aside ? ` · ${answer.aside} other file${answer.aside > 1 ? "s" : ""} set aside` : "") : "Done");
    refresh();
    const count = this.list ? this.list.length : total;
    if (this.index + 1 < count) this.step(1); else this.reload();
  },

  close() {
    $("viewer").hidden = true;
    namer.close();
    this.setDrawing(false);
    pages = new Map();
    drawGrid();
  },

  step(by) {
    const next = this.index + by;
    const count = this.list ? this.list.length : total;
    if (next >= 0 && next < count) this.open(next, this.list);
  },

  drawBoxes() {
    const img = $("v-img");
    const boxes = $("v-boxes");
    Object.assign(boxes.style, { left: `${img.offsetLeft}px`, top: `${img.offsetTop}px`, width: `${img.width}px`, height: `${img.height}px` });
    boxes.replaceChildren(...this.photo.faces.map((face) => {
      const kind = face.ignored ? "ignored" : face.name ? "named" : face.suggestedName ? "suggested" : face.clear ? "" : "unclear";
      const box = el("div", { className: `box ${kind}` },
        el("span", { textContent: face.name || (face.suggestedName ? `${face.suggestedName}?` : "?") }));
      Object.assign(box.style, { left: `${face.x * 100}%`, top: `${face.y * 100}%`, width: `${face.w * 100}%`, height: `${face.h * 100}%` });
      box.onclick = (event) => { event.stopPropagation(); namer.open(event.clientX, event.clientY, [face.id], face.suggestedName || face.name || "", () => this.reload()); };
      return box;
    }));
  },

  drawFaces() {
    $("v-faces").replaceChildren(...this.photo.faces.filter((face) => !face.ignored).map((face) => {
      const name = el("span", { className: "name" });
      if (face.name) name.textContent = face.name;
      else if (face.suggestedName) name.append(el("span", { className: "sugg", textContent: `${face.suggestedName}?` }));
      else name.textContent = face.clear ? "Who is this?" : "Unclear face";
      name.onclick = (event) => namer.open(event.clientX, event.clientY, [face.id], face.name || face.suggestedName || "", () => this.reload());
      const acts = el("span", { className: "acts" });
      if (!face.name && face.suggested) {
        const yes = el("button", { textContent: "✓", title: `Yes, ${face.suggestedName}` });
        yes.onclick = async () => { await post("/api/name", { faces: [face.id], who: face.suggested }); this.reload(); refresh(); };
        const no = el("button", { className: "quiet", textContent: "✗", title: `Not ${face.suggestedName}` });
        no.onclick = async () => { await post("/api/refuse", { faces: [face.id] }); this.reload(); refresh(); };
        acts.append(yes, " ", no);
      }
      return el("li", {}, el("img", { src: `/face/${face.id}`, alt: "" }), name, acts);
    }));
  },

  setDrawing(on) {
    this.drawing = on;
    $("stage").classList.toggle("draw", on);
    $("v-drawbtn").textContent = on ? "Drag over the face… (Esc to stop)" : "Mark a face it missed";
    $("v-draw").hidden = true;
  },
};

$("v-close").onclick = () => viewer.close();
$("v-done").onclick = () => viewer.done();
$("v-drawbtn").onclick = () => viewer.setDrawing(!viewer.drawing);
$("v-date-form").onsubmit = async (event) => {
  event.preventDefault();
  const when = $("v-date-input").value.trim();
  if (!when) return;
  const answer = await post("/api/date", { photos: [viewer.photo.id], when });
  status(`Dated ${answer.date}`);
  viewer.reload();
  $("v-date").textContent = answer.date;
  $("v-source").textContent = "from a person";
  refresh();
};

// Drawing a face the model missed.
(() => {
  let start = null;
  const point = (event) => {
    const rect = $("v-img").getBoundingClientRect();
    return [Math.min(Math.max((event.clientX - rect.left) / rect.width, 0), 1), Math.min(Math.max((event.clientY - rect.top) / rect.height, 0), 1), rect];
  };
  $("stage").addEventListener("mousedown", (event) => {
    if (!viewer.drawing || event.target !== $("v-img")) return;
    event.preventDefault();
    start = point(event);
  });
  addEventListener("mousemove", (event) => {
    if (!start) return;
    const [x, y, rect] = point(event);
    const img = $("v-img");
    Object.assign($("v-draw").style, {
      left: `${img.offsetLeft + Math.min(x, start[0]) * rect.width}px`, top: `${img.offsetTop + Math.min(y, start[1]) * rect.height}px`,
      width: `${Math.abs(x - start[0]) * rect.width}px`, height: `${Math.abs(y - start[1]) * rect.height}px`,
    });
    $("v-draw").hidden = false;
  });
  addEventListener("mouseup", (event) => {
    if (!start) return;
    const [x, y] = point(event);
    const box = { x: Math.min(x, start[0]), y: Math.min(y, start[1]), w: Math.abs(x - start[0]), h: Math.abs(y - start[1]) };
    start = null;
    if (box.w < 0.01 || box.h < 0.01) { $("v-draw").hidden = true; return; }
    namer.open(event.clientX, event.clientY, null, "", async (who, isNew) => {
      if (!who) return;
      await post("/api/draw", { photo: viewer.photo.id, ...box, who, new: isNew });
      viewer.setDrawing(false);
      viewer.reload();
      refresh();
    }, true);
  });
})();

// Naming a face, wherever it is shown -------------------------------------------------------------

const namer = {
  faces: null, done: null, raw: false,

  // `done` is called after the faces are named; with `raw`, it is given the name to use instead.
  open(x, y, faces, value, done, raw = false) {
    Object.assign(this, { faces, done, raw });
    const box = $("namer");
    box.hidden = false;
    box.style.left = `${Math.min(x, innerWidth - 300)}px`;
    box.style.top = `${Math.min(y + 10, innerHeight - 120)}px`;
    $("namer-input").value = value;
    $("namer-nobody").hidden = $("namer-clear").hidden = raw;
    $("namer-input").focus();
    $("namer-input").select();
  },

  close() { $("namer").hidden = true; },

  async name(text) {
    const asked = whoIs(text);
    if (!asked) return;
    const [who, isNew] = asked;
    this.close();
    if (this.raw) return this.done(who, isNew);
    await post("/api/name", { faces: this.faces, who, new: isNew });
    status(`Named ${text.trim()}`);
    await refresh();
    this.done?.();
  },
};
$("namer-form").onsubmit = (event) => { event.preventDefault(); namer.name($("namer-input").value); };
$("namer-nobody").onclick = async () => { namer.close(); await post("/api/ignore", { faces: namer.faces }); await refresh(); namer.done?.(); };
$("namer-clear").onclick = async () => { namer.close(); await post("/api/name", { faces: namer.faces, who: null }); await refresh(); namer.done?.(); };
document.addEventListener("mousedown", (event) => { if (!$("namer").hidden && !$("namer").contains(event.target)) namer.close(); });

// Who is this? Groups of faces nobody has named ---------------------------------------------------

async function loadGroups() {
  const groups = await get("/api/groups");
  const regroup = el("button", { className: "quiet", textContent: "Group again" });
  regroup.onclick = async () => { status("Grouping…"); const answer = await post("/api/regroup", {}); status(`${answer.groups} groups`); await refresh(); loadGroups(); };
  const cards = groups.map((group) => {
    const out = new Set();
    const faces = group.faceIds.map((id) => {
      const face = el("div", { className: "face", title: "Click to leave out" }, el("img", { src: `/face/${id}`, loading: "lazy", alt: "" }));
      face.onclick = () => { out.has(id) ? out.delete(id) : out.add(id); face.classList.toggle("out", out.has(id)); };
      return face;
    });
    const input = el("input", { placeholder: "Who is this?", value: group.like || "", spellcheck: false });
    input.setAttribute("list", "names");
    const form = el("form", {}, input, el("button", { textContent: "Name" }));
    const nobody = el("button", { className: "quiet", type: "button", textContent: "Nobody to name" });
    const card = el("div", { className: "group" },
      el("header", {}, el("strong", { textContent: `${group.faces} faces` }),
        group.like ? el("span", { className: "like", textContent: `looks like ${group.like}` }) : null,
        form, nobody),
      el("div", { className: "faces" }, ...faces),
      group.faces > group.faceIds.length ? el("p", { className: "empty", textContent: `and ${group.faces - group.faceIds.length} more` }) : null);
    form.onsubmit = async (event) => {
      event.preventDefault();
      const asked = whoIs(input.value);
      if (!asked) return;
      const answer = await post("/api/name-group", { group: group.number, who: asked[0], new: asked[1], leaveOut: [...out] });
      status(`${answer.named} faces named ${input.value.trim()} · ${answer.suggested} suggested`);
      card.remove();
      refresh();
    };
    nobody.onclick = async () => {
      await post("/api/ignore", { faces: group.faceIds.filter((id) => !out.has(id)) });
      card.remove();
      refresh();
    };
    return card;
  });
  $("groups").replaceChildren(el("p", {}, regroup), ...(cards.length ? cards : [el("p", { className: "empty", textContent: "No groups to name. Every clear face is named, suggested, or alone." })]));
}

// Confirm: the faces suggested to be someone's, one key each ---------------------------------------

let reviewFaces = [];
let focus = 0;

async function loadReview() {
  const select = $("r-who");
  const people = (await get("/api/people")).filter((p) => p.suggested);
  const chosen = select.value;
  select.replaceChildren(el("option", { value: "", textContent: `Everyone (${summary?.suggested ?? ""})` }),
    ...people.map((p) => el("option", { value: p.id, textContent: `${p.name} (${p.suggested})` })));
  select.value = chosen;
  reviewFaces = await get(`/api/faces?kind=suggested&person=${select.value}&limit=120`);
  focus = 0;
  drawReview();
}
$("r-who").onchange = loadReview;

function drawReview() {
  const cards = reviewFaces.map((face, index) => {
    const card = el("div", { className: `face${index === focus ? " focus" : ""}` },
      el("img", { src: `/face/${face.id}`, loading: "lazy", alt: "" }),
      el("div", { className: "who" }, el("span", { textContent: `${face.suggestedName}?` }), el("small", { textContent: Math.round(face.likeness * 100) })));
    const yes = el("button", { textContent: "Y", title: "Yes" });
    const no = el("button", { className: "quiet", textContent: "N", title: "No" });
    yes.onclick = (event) => { event.stopPropagation(); focus = index; answer("yes"); };
    no.onclick = (event) => { event.stopPropagation(); focus = index; answer("no"); };
    card.append(el("div", { className: "acts" }, yes, no));
    card.onclick = () => viewer.open(0, [face.photo]);
    return card;
  });
  $("review").replaceChildren(...(cards.length ? cards : [el("p", { className: "empty", textContent: "Nothing to confirm. Name more faces, and the rest are suggested here." })]));
  $("review").children[focus]?.scrollIntoView({ block: "nearest" });
}

async function answer(what) {
  const face = reviewFaces[focus];
  if (!face) return;
  reviewFaces.splice(focus, 1);
  focus = Math.min(focus, reviewFaces.length - 1);
  drawReview();
  if (what === "yes") await post("/api/name", { faces: [face.id], who: face.suggested });
  if (what === "no") await post("/api/refuse", { faces: [face.id] });
  if (what === "ignore") await post("/api/ignore", { faces: [face.id] });
  refresh();
  if (!reviewFaces.length) loadReview();
}

$("r-all").onclick = async () => {
  if (!reviewFaces.length || !confirm(`Say yes to all ${reviewFaces.length} faces on screen?`)) return;
  const byPerson = new Map();
  for (const face of reviewFaces) byPerson.set(face.suggested, [...(byPerson.get(face.suggested) || []), face.id]);
  for (const [who, faces] of byPerson) await post("/api/name", { faces, who });
  await refresh();
  loadReview();
};

// People ------------------------------------------------------------------------------------------

async function loadPeople() {
  $("person").hidden = true;
  $("people").hidden = false;
  const people = await get("/api/people");
  $("people").replaceChildren(...(people.length ? people.map((p) => {
    const card = el("div", { className: "card" },
      el("img", { src: p.faceId ? `/face/${p.faceId}` : "", alt: "" }),
      el("div", {}, el("strong", { textContent: p.name }), el("small", { textContent: `${p.faces} named · ${p.suggested} to confirm` })));
    card.onclick = () => openPerson(p);
    return card;
  }) : [el("p", { className: "empty", textContent: "Nobody is named yet. Start with Who is this?" })]));
}

async function openPerson(person) {
  const [named, suggested] = await Promise.all([
    get(`/api/faces?kind=named&person=${person.id}&limit=600`), get(`/api/faces?kind=suggested&person=${person.id}&limit=600`)]);
  const back = el("button", { className: "quiet", textContent: "← People" });
  back.onclick = loadPeople;
  const show = (faces, list) => el("div", { className: "faces" }, ...faces.map((face, index) => {
    const card = el("div", { className: "face" }, el("img", { src: `/face/${face.id}`, loading: "lazy", alt: "" }));
    card.onclick = () => viewer.open(index, list);
    return card;
  }));
  const fullName = el("input", { value: person.name, size: 28, spellcheck: false });
  const shortName = el("input", { value: person.short || "", placeholder: person.defaultShort || "", size: 14, spellcheck: false });
  const keep = el("button", { textContent: "Save" });
  keep.onclick = async () => {
    const answer = await post("/api/person", { person: person.id, name: fullName.value, short: shortName.value });
    status(`Saved · ${answer.short} in file names` + (answer.renamed ? ` · ${answer.renamed} sorted photos renamed` : ""));
    person.name = fullName.value;
    await refresh();
  };
  const naming = el("div", { className: "person-names" },
    el("label", {}, "Name", fullName), el("label", {}, "In file names", shortName), keep);
  const confirmAll = el("button", { textContent: `Yes, all ${suggested.length} are ${person.name}` });
  confirmAll.onclick = async () => {
    if (!confirm(`Name all ${suggested.length} suggested faces ${person.name}?`)) return;
    await post("/api/name", { faces: suggested.map((f) => f.id), who: person.id });
    await refresh();
    openPerson(person);
  };
  $("person").replaceChildren(back, el("h2", { textContent: person.name }), naming,
    el("h3", { textContent: `${named.length} faces named` }), show(named, named.map((f) => f.photo)),
    suggested.length ? el("h3", {}, `${suggested.length} suggested `, confirmAll) : null,
    suggested.length ? show(suggested, suggested.map((f) => f.photo)) : null);
  $("people").hidden = true;
  $("person").hidden = false;
}

// Organize ----------------------------------------------------------------------------------------

function organizeAsk() {
  const form = new FormData($("organize"));
  return { rename: form.get("mode") === "rename", into: form.get("into"), pattern: form.get("pattern"), who: form.get("who"), match: form.get("match") };
}
for (const radio of document.querySelectorAll('#organize input[name="mode"]')) {
  radio.onchange = () => {
    const rename = organizeAsk().rename;
    $("into-row").hidden = rename;
    document.querySelector('#organize input[name="pattern"]').placeholder = rename ? "{date} {people} {name}" : "{year}/{date} {people} {name}";
    $("o-apply").disabled = true;
  };
}
$("organize").oninput = () => { $("o-apply").disabled = true; };
$("organize").onsubmit = async (event) => {
  event.preventDefault();
  const plan = await post("/api/organize/plan", organizeAsk());
  const rows = plan.moves.map((move) => el("tr", {}, el("td", { textContent: move.name, title: move.from }), el("td", { textContent: "→" }), el("td", { textContent: move.target, title: move.to })));
  $("plan").replaceChildren(
    el("p", { textContent: `${plan.count} photos would be ${organizeAsk().rename ? "renamed" : "copied"}` + (plan.count > plan.moves.length ? ` (the first ${plan.moves.length} shown)` : "") + ". Nothing has changed yet." }),
    el("table", {}, ...rows));
  $("o-apply").disabled = !plan.count;
};
$("o-apply").onclick = async () => {
  const ask = organizeAsk();
  if (!confirm(ask.rename ? "Rename these photos where they are? (They can be put back.)" : `Copy these photos into ${ask.into}?`)) return;
  $("o-apply").disabled = true;
  status("Working…");
  const done = await post("/api/organize/apply", ask);
  $("plan").replaceChildren(el("p", { textContent: `${done.moved} photos ${ask.rename ? "renamed" : "copied"}.` + (done.failed.length ? ` ${done.failed.length} failed: ${done.failed.map((f) => f.join(": ")).join("; ")}` : "") }));
  status(`Batch ${done.batch.slice(0, 8)} done`);
  pages = new Map();
  loadBatches();
};
$("o-undo").onclick = async () => {
  if (!confirm("Put back the last batch?")) return;
  const done = await post("/api/organize/undo", {});
  status(`${done.undone} photos put back`);
  $("plan").replaceChildren(el("p", { textContent: `${done.undone} photos of batch ${done.batch.slice(0, 8)} put back.` + (done.failed.length ? ` ${done.failed.length} left as they were.` : "") }));
  pages = new Map();
  loadBatches();
};
async function loadBatches() {
  const batches = await get("/api/batches");
  $("batches").replaceChildren(...(batches.length ? batches.map((b) => el("li", { textContent: `${b.doneAt} · ${b.mode} · ${b.files} photos · ${b.batch.slice(0, 8)}${b.undone ? " · put back" : ""}` })) : [el("li", { textContent: "None yet." })]));
}

// Sort --------------------------------------------------------------------------------------------

const sortState = { list: "ready", rows: [], chosen: new Set() };
$("s-into").value = localStorage.getItem("sortInto") || "";
$("s-auto").checked = localStorage.getItem("sortAuto") !== "0";
$("s-into").onchange = () => localStorage.setItem("sortInto", $("s-into").value.trim());
$("s-auto").onchange = () => localStorage.setItem("sortAuto", $("s-auto").checked ? "1" : "0");
$("sort-where").onsubmit = (event) => event.preventDefault();

function sortFolder() {
  return $("s-into").value.trim();
}
function needFolder() {
  const into = sortFolder();
  if (!into) { status("Say the sorted folder first, on the Sort tab", true); show("sort"); $("s-into").focus(); }
  return into;
}

async function loadSort() {
  const answer = await get(`/api/sort?kind=${sortState.list}`);
  sortState.rows = answer.list;
  sortState.chosen = new Set([...sortState.chosen].filter((id) => answer.list.some((row) => row.id === id)));
  $("s-counts").textContent = `${answer.sorted.toLocaleString()} sorted · ${answer.unsorted.toLocaleString()} not sorted yet` +
    (answer.duplicates ? ` · ${answer.duplicates.toLocaleString()} other files of the same photos` : "");
  for (const kind of ["ready", "done", "facesLeft", "undated"]) $(`n-${kind}`).textContent = answer[kind] ? answer[kind].toLocaleString() : "";
  for (const button of document.querySelectorAll("#s-lists button")) button.classList.toggle("on", button.dataset.list === sortState.list);
  $("s-ready-all").textContent = `Mark every ready photo done (${answer.ready})`;
  $("s-ready-all").disabled = !answer.ready;
  $("s-sort-all").textContent = `Sort everything done (${answer.done})`;
  $("s-sort-all").disabled = !answer.done;
  drawSortRows();
}

function drawSortRows() {
  const rows = sortState.rows;
  const ids = rows.map((row) => row.id);
  $("s-table").replaceChildren(...(rows.length ? rows.map((row, index) => {
    const tick = el("input", { type: "checkbox", checked: sortState.chosen.has(row.id) });
    tick.onchange = () => { if (tick.checked) sortState.chosen.add(row.id); else sortState.chosen.delete(row.id); drawSortButtons(); };
    const picture = el("img", { src: `/thumb/${row.id}?s=256`, loading: "lazy", alt: "" });
    picture.onclick = () => viewer.open(index, ids);
    return el("tr", {}, el("td", {}, tick), el("td", {}, picture),
      el("td", { className: "from", textContent: row.name, title: row.path }), el("td", { textContent: "→" }),
      el("td", { className: "to", textContent: row.willBe }));
  }) : [el("tr", {}, el("td", { className: "empty", textContent: "Nothing here." }))]));
  $("s-all").checked = rows.length > 0 && sortState.chosen.size === rows.length;
  drawSortButtons();
}

function drawSortButtons() {
  const n = sortState.chosen.size;
  $("s-done").disabled = !n;
  $("s-sort").disabled = !n;
  $("s-done").textContent = `Mark ${n || ""} selected done`.replace("  ", " ");
  $("s-sort").textContent = `Sort ${n || ""} selected`.replace("  ", " ");
}

function sortResult(answer) {
  const parts = [`${answer.sorted} sorted`];
  if (answer.aside) parts.push(`${answer.aside} other files set aside in Duplicates`);
  if (answer.renamed) parts.push(`${answer.renamed} renamed`);
  if (answer.failed && answer.failed.length) parts.push(`${answer.failed.length} not moved: ${answer.failed.slice(0, 3).map((f) => f.join(": ")).join("; ")}`);
  $("s-result").textContent = parts.join(" · ") + (answer.batch ? ` · batch ${answer.batch.slice(0, 8)}` : "");
}

for (const button of document.querySelectorAll("#s-lists button")) {
  button.onclick = () => { sortState.list = button.dataset.list; sortState.chosen.clear(); loadSort(); };
}
$("s-all").onchange = () => {
  sortState.chosen = $("s-all").checked ? new Set(sortState.rows.map((row) => row.id)) : new Set();
  drawSortRows();
};
$("s-done").onclick = async () => {
  const answer = await post("/api/done", { photos: [...sortState.chosen] });
  $("s-result").textContent = `${answer.done} marked done`;
  sortState.chosen.clear();
  await refresh();
  loadSort();
};
$("s-sort").onclick = async () => {
  const into = needFolder();
  if (!into || !confirm(`Move ${sortState.chosen.size} photos into ${into}? (They can be put back.)`)) return;
  status("Sorting…");
  const answer = await post("/api/done", { photos: [...sortState.chosen], into });
  sortResult(answer);
  status("Sorted");
  sortState.chosen.clear();
  pages = new Map();
  await refresh();
  loadSort();
};
$("s-ready-all").onclick = async () => {
  if (!confirm("Mark every ready photo done? (Each has all its clear faces named or set aside.)")) return;
  const answer = await post("/api/done/ready", {});
  $("s-result").textContent = `${answer.done} marked done`;
  sortState.list = "done";
  await refresh();
  loadSort();
};
$("s-sort-all").onclick = async () => {
  const into = needFolder();
  if (!into) return;
  const plan = await post("/api/sort/plan", { into });
  if (!confirm(`Move ${plan.sort} photos into ${into}, and ${plan.aside} other files of them into Duplicates? (They can be put back.)`)) return;
  status("Sorting…");
  sortResult(await post("/api/sort/apply", { into }));
  status("Sorted");
  pages = new Map();
  await refresh();
  loadSort();
};
$("s-undo").onclick = async () => {
  if (!confirm("Put back the last batch?")) return;
  const done = await post("/api/organize/undo", {});
  $("s-result").textContent = `${done.undone} files of batch ${done.batch.slice(0, 8)} put back` + (done.failed.length ? ` · ${done.failed.length} left as they were` : "");
  pages = new Map();
  await refresh();
  loadSort();
};

// Look-alikes -------------------------------------------------------------------------------------

const alikeState = { sets: [], focus: 0, keep: new Map() };
$("a-aside").value = localStorage.getItem("alikeAside") || "";
for (const radio of document.querySelectorAll('#alike-where input[name="a-to"]')) {
  radio.checked = radio.value === (localStorage.getItem("alikeTo") || "aside");
  radio.onchange = () => localStorage.setItem("alikeTo", radio.value);
}
$("a-aside").onchange = () => localStorage.setItem("alikeAside", $("a-aside").value.trim());
$("alike-where").onsubmit = (event) => event.preventDefault();

// Where the other copies go: the trash, or a folder (by default Duplicates beside the sorted folder).
function alikeWhere() {
  if (document.querySelector('#alike-where input[name="a-to"]:checked').value === "trash") return { trash: true };
  let aside = $("a-aside").value.trim();
  if (!aside && sortFolder()) {
    aside = sortFolder().replace(/\/+$/, "").replace(/\/[^/]*$/, "") + "/Duplicates";
    $("a-aside").value = aside;
  }
  if (!aside) { status("Say the folder the other copies go to, or choose the Trash", true); $("a-aside").focus(); return null; }
  return { aside };
}

const kb = (n) => n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} KB`;

async function loadAlike() {
  alikeState.sets = await get("/api/alike");
  alikeState.focus = Math.min(alikeState.focus, Math.max(alikeState.sets.length - 1, 0));
  const sure = alikeState.sets.filter((set) => set.sure && !set.differ).length;
  $("a-sure").textContent = `Keep ★ in every sure set (${sure})`;
  $("a-sure").disabled = !sure;
  drawAlike();
}

function drawAlike() {
  const sets = alikeState.sets;
  if (!sets.length) {
    $("alike").replaceChildren(el("p", { className: "empty", textContent: "No look-alikes waiting. Look for them, or they are all settled." }));
    return;
  }
  $("alike").replaceChildren(...sets.map((set, index) => {
    const keep = alikeState.keep.get(set.number) || set.best;
    const copies = set.copies.map((copy, n) => {
      const card = el("div", { className: `copy${copy.id === keep ? " keep" : ""}`, title: copy.path },
        el("img", { src: `/thumb/${copy.id}?s=256`, loading: "lazy", alt: "" }),
        el("div", {}, el("span", { className: "n", textContent: `${n + 1} ` }), copy.id === set.best ? "★ " : "", copy.name),
        el("small", { textContent: `${copy.width}×${copy.height} · ${kb(copy.bytes)}${copy.date ? " · " + copy.date : ""}${copy.named ? ` · ${copy.named} named` : ""}` }),
        copy.reasons.length ? el("div", { className: "why", textContent: copy.reasons.join(", ") }) : null);
      card.onclick = () => { alikeState.keep.set(set.number, copy.id); alikeState.focus = index; drawAlike(); };
      card.ondblclick = () => viewer.open(n, set.copies.map((c) => c.id));
      return card;
    });
    const keepButton = el("button", { textContent: "Keep this one" });
    keepButton.onclick = () => keepSet(index);
    const notSame = el("button", { className: "quiet", textContent: "Not the same photo" });
    notSame.onclick = () => notSameSet(index);
    const head = el("div", { className: "set-head" },
      el("strong", { textContent: `${set.copies.length} copies` }),
      el("span", { className: `tag${set.sure ? " sure" : ""}`, textContent: set.sure ? "sure" : "maybe" }),
      set.differ ? el("span", { className: "tag differ", textContent: "they differ a little: a caption, a crop, writing?" }) : null,
      el("span", { className: "spacer" }), keepButton, notSame);
    const box = el("div", { className: `set${index === alikeState.focus ? " focus" : ""}` }, head, el("div", { className: "copies" }, ...copies));
    box.onclick = () => { if (alikeState.focus !== index) { alikeState.focus = index; drawAlike(); } };
    return box;
  }));
  document.querySelector(".set.focus")?.scrollIntoView({ block: "nearest" });
}

function alikeDone(answer) {
  const parts = [`${answer.sets} set${answer.sets === 1 ? "" : "s"} settled`, `${answer.files} files ${answer.trash ? "in the Trash" : "set aside"}`];
  if (answer.names) parts.push(`${answer.names} names carried over`);
  if (answer.failed && answer.failed.length) parts.push(`${answer.failed.length} not moved: ${answer.failed.slice(0, 2).map((f) => f.join(": ")).join("; ")}`);
  $("a-result").textContent = parts.join(" · ");
}

async function keepSet(index) {
  const set = alikeState.sets[index];
  const where = alikeWhere();
  if (!set || !where) return;
  const keeper = alikeState.keep.get(set.number) || set.best;
  const answer = await post("/api/alike/keep", { keeper, others: set.copies.map((c) => c.id).filter((id) => id !== keeper), ...where });
  alikeDone({ ...answer, trash: where.trash });
  alikeState.keep.delete(set.number);
  pages = new Map();
  await refresh();
  await loadAlike();
}

async function notSameSet(index) {
  const set = alikeState.sets[index];
  if (!set) return;
  await post("/api/alike/different", { photos: set.copies.map((c) => c.id) });
  $("a-result").textContent = "Kept apart: not asked again";
  await refresh();
  await loadAlike();
}

$("a-find").onclick = async () => {
  status("Looking at every photo… (the first time takes a minute or two)");
  $("a-find").disabled = true;
  try {
    const found = await post("/api/alike/find", {});
    $("a-result").textContent = `${found.pairs} pairs look alike, ${found.sure} of them surely` + (found.fingerprinted ? ` · ${found.fingerprinted} photos fingerprinted` : "");
    status("Done looking");
  } finally { $("a-find").disabled = false; }
  await refresh();
  loadAlike();
};
$("a-sure").onclick = async () => {
  const where = alikeWhere();
  if (!where) return;
  const sure = alikeState.sets.filter((set) => set.sure && !set.differ).length;
  if (!confirm(`Keep the ★ copy in each of ${sure} sure sets, and move the others ${where.trash ? "to the Trash" : "to " + where.aside}? (They can be put back.)`)) return;
  status("Working…");
  alikeDone({ ...(await post("/api/alike/keep-sure", where)), trash: where.trash });
  status("Done");
  pages = new Map();
  await refresh();
  loadAlike();
};
$("a-empty").onclick = async () => {
  const folder = $("a-aside").value.trim() || (sortFolder() ? sortFolder().replace(/\/+$/, "").replace(/\/[^/]*$/, "") + "/Duplicates" : "");
  if (!folder) { status("Say the duplicates folder first", true); $("a-aside").focus(); return; }
  const plan = await post("/api/alike/empty", { folder });
  if (!plan.trashed) { $("a-result").textContent = `Nothing in ${folder} is a copy of a photo kept elsewhere` + (plan.keptCount ? ` (${plan.keptCount} left as they are)` : ""); return; }
  if (!confirm(`Move ${plan.trashed} files from ${folder} to the Trash? Each is checked to be a copy of a photo kept elsewhere.` + (plan.keptCount ? ` ${plan.keptCount} others are not, and are left.` : ""))) return;
  const done = await post("/api/alike/empty", { folder, apply: true });
  $("a-result").textContent = `${done.trashed} files moved to the Trash` + (done.keptCount ? ` · ${done.keptCount} left: ${done.kept.slice(0, 2).map((k) => k.join(": ")).join("; ")}` : "");
};
$("a-undo").onclick = async () => {
  if (!confirm("Put back the last batch?")) return;
  const done = await post("/api/organize/undo", {});
  $("a-result").textContent = `${done.undone} files of batch ${done.batch.slice(0, 8)} put back` + (done.failed.length ? ` · ${done.failed.length} left as they were` : "") +
    ". Copies put back are photos of their own again once their folder is added.";
  pages = new Map();
  await refresh();
  loadAlike();
};

// Keys --------------------------------------------------------------------------------------------

addEventListener("keydown", (event) => {
  if (event.target.matches("input, select, textarea")) {
    if (event.key === "Escape") { namer.close(); event.target.blur(); }
    return;
  }
  if (!$("viewer").hidden) {
    if (event.key === "Escape") { if (viewer.drawing) viewer.setDrawing(false); else if (!$("namer").hidden) namer.close(); else viewer.close(); }
    if (event.key === "ArrowRight") viewer.step(1);
    if (event.key === "ArrowLeft") viewer.step(-1);
    if (event.key.toLowerCase() === "d" && !event.metaKey && !event.ctrlKey) viewer.done();
    return;
  }
  if (shown.view === "alike" && alikeState.sets.length) {
    const set = alikeState.sets[alikeState.focus];
    if (/^[1-9]$/.test(event.key) && set && set.copies[Number(event.key) - 1]) { alikeState.keep.set(set.number, set.copies[Number(event.key) - 1].id); drawAlike(); }
    else if (event.key === "Enter") { event.preventDefault(); keepSet(alikeState.focus); }
    else if (event.key.toLowerCase() === "k") notSameSet(alikeState.focus);
    else if (event.key === "ArrowDown") { event.preventDefault(); alikeState.focus = Math.min(alikeState.focus + 1, alikeState.sets.length - 1); drawAlike(); }
    else if (event.key === "ArrowUp") { event.preventDefault(); alikeState.focus = Math.max(alikeState.focus - 1, 0); drawAlike(); }
    return;
  }
  if (shown.view === "review") {
    const key = event.key.toLowerCase();
    if (key === "y") answer("yes");
    else if (key === "n") answer("no");
    else if (key === "i") answer("ignore");
    else if (event.key === "ArrowRight") { focus = Math.min(focus + 1, reviewFaces.length - 1); drawReview(); }
    else if (event.key === "ArrowLeft") { focus = Math.max(focus - 1, 0); drawReview(); }
  }
});
addEventListener("resize", () => { if (!$("viewer").hidden) viewer.drawBoxes(); });

// `#photo/ID` opens one photograph, over the grid.
refresh().then(() => {
  const [view, id] = location.hash.slice(1).split("/");
  if (view === "photo" && id) { show("photos"); viewer.open(0, [id]); } else show(view || "photos");
});
