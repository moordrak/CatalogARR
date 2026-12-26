"use strict";
/* The cinema theme: one title at a time on a big picture, with a row of posters below. The lists, filters and buttons are the ones from app.js. */
const cinema = (() => {
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches, mod = (i, n) => (i % n + n) % n;
  const image = (f, k, s = "medium") => `https://images.metahub.space/${k}/${s}/${f.id}/img`;
  let on = false, titles = [], at = 0, list = "", wanted = "", tiles = new Map(), layer = 0, wait, group = 0, size = 100, back = null;
  const known = new Map(); // id: { m: details from Cinemeta, t: people and scores from the server }
  const listing = () => on && !!data && !!LISTS[current]?.kind && current !== "search" && !selecting;
  const icon = (d, props = {}) => Object.assign(el("button", { type: "button", className: "round", ...props }), { innerHTML: `<svg viewBox="0 0 24 24" aria-hidden="true">${d}</svg>` });

  /* the header */
  function press(box, l) {
    $(box).replaceChildren(...l.map(([textContent, active, onclick]) => { const b = el("button", { type: "button", textContent, onclick }); if (active) b.setAttribute("aria-current", "page"); return b; }));
  }
  function menu() {
    if (!on || !data) return;
    const groups = menuOrder(), here = current === "person" ? back.list : current, g = groups.findIndex(l => l.includes(here));
    if (g >= 0) group = g;
    press("c-tabs", ["Films", "Series", "Critics"].map((n, i) => [n, i === g, () => openView(groups[i][0])]));
    press("c-lists", groups[group].map(k => [LISTS[k].name, k === current, () => openView(k)]));
    if (current === "person") $("c-lists").prepend(el("button", { type: "button", className: "backto", textContent: "‹ Back to " + LISTS[back.list].name, onclick: leave }));
    $("c-requests").hidden = !LISTS.requests; $("c-requests").setAttribute("aria-label", requests.length ? `Requests, ${requests.length}` : "Requests"); $("c-requests").dataset.count = requests.length || "";
    for (const k of ["requests", "settings"]) current === k ? $("c-" + k).setAttribute("aria-current", "page") : $("c-" + k).removeAttribute("aria-current");
    const f = ["genre", "from", "in-library"].some(i => $(i).value) || +$("rating").value;
    $("c-filter").classList.toggle("on", !!f); $("clear-filters").disabled = !f; $("c-filter").hidden = !listing();
    if (!listing()) { open("c-finder", "c-find", false); showFilters(false); }
  }
  const open = (box, button, yes) => { $(box).hidden = !yes; $(button).setAttribute("aria-expanded", yes); };
  const showFilters = yes => { document.body.classList.toggle("filtering", yes); $("c-filter").setAttribute("aria-expanded", yes); };
  const filtering = () => document.body.classList.contains("filtering");
  const phone = matchMedia("(max-width: 700px)"); // there 100% is a smaller text, so that more fits on the screen
  function resize(n) {
    size = Math.min(150, Math.max(80, n)); const h = document.documentElement;
    h.style.setProperty("--z", size / 100 * (phone.matches ? .85 : 1)); h.classList.toggle("big", size > 100);
    $("c-now").textContent = size + "%"; $("c-less").disabled = size === 80; $("c-plus").disabled = size === 150;
    try { localStorage.setItem("textsize", size); } catch {}
  }

  /* the row of posters */
  function tile(f, i, top) {
    return el("button", { type: "button", className: "tile", onclick: () => { choose(i); if (top) scrollTo({ top: 0, behavior: still ? "auto" : "smooth" }); } },
      el("span", { className: "pic" }, el("b", { textContent: f.title }), el("img", { alt: "", loading: "lazy", src: poster(f), onerror() { this.remove(); } })),
      el("span", { className: "t" }, ...(inLibrary(f) ? [el("span", { className: "ok", textContent: "✓", title: "In library" })] : []), f.title));
  }
  const mark = (e, yes) => yes ? e.setAttribute("aria-current", "true") : e.removeAttribute("aria-current");
  function turn(step, drag = 0) { // drag: how far a finger has already moved the row
    const n = titles.length, count = Math.min(n, 24), left = n > 16 ? 4 : n > 2 ? 1 : 0, s = $("c-strip"), old = new Map([...tiles].map(([k, e]) => [k, e.getBoundingClientRect()])), now = new Map();
    s.style.transform = "";
    for (let k = -left; k < count - left; k++) { const j = mod(at + k, n), e = tiles.get(j) || tile(titles[j], j); mark(e, !k); e.getAnimations().forEach(a => a.cancel()); now.set(j, e); }
    const focus = document.activeElement; s.style.setProperty("--left", left); s.replaceChildren(...now.values()); tiles = now; if (s.contains(focus)) focus.focus({ preventScroll: true });
    if (!step && !drag || still) return;
    const l = [...now.values()], x = e => e.getBoundingClientRect().left, pitch = l.length > 2 ? x(l.at(-1)) - x(l.at(-2)) : 0, shift = step * pitch + drag;
    for (const [j, e] of now) {
      const b = e.getBoundingClientRect(), o = old.get(j), d = o ? o.left - b.left : NaN, same = Number.isFinite(d) && (drag ? Math.abs(d - shift) < pitch || !pitch : Math.sign(d || step) === Math.sign(step));
      e.animate([{ transform: `translateX(${same ? d : shift}px) scale(${same ? o.width / b.width : 1})` }, { transform: "none" }], { duration: 380, easing: "cubic-bezier(.2,.75,.25,1)" });
    }
  }
  function choose(i, first, drag) {
    const n = titles.length; let step = first ? 0 : mod(i, n) - at;
    if (step > n / 2) step -= n; else if (step < -n / 2) step += n;
    at = mod(i, n); wanted = titles[at].id; turn(step, drag);
    [...$("c-all").children].forEach((e, k) => mark(e, k === at));
    show(titles[at], first);
  }

  /* everything about the chosen title */
  const now = f => titles[at] === f && listing();
  function show(f, first) {
    const layers = $("c-back").children, next = layers[layer ^= 1], last = layers[layer ^ 1];
    next.classList.remove("on"); next.onload = () => { if (now(f)) { next.classList.add("on"); last.classList.remove("on"); } }; next.onerror = () => { if (now(f)) last.classList.remove("on"); };
    const h = el("h1", { textContent: f.title }), logo = el("div", { className: "logo", ariaLive: "polite" }, h), im = new Image();
    im.alt = f.title; im.onload = () => h.replaceWith(im); im.src = image(f, "logo");
    $("c-info").replaceChildren(logo, ...["scores", "facts", "do", "desc", "more", "people"].map(className => el("div", { className })));
    fill(f);
    clearTimeout(wait); wait = setTimeout(async () => { next.src = image(f, "background", "big"); await learn(f); const n = titles.length; for (const k of [1, -1]) if (now(f) && n > 2) learn(titles[mod(at + k, n)]); }, first ? 0 : 160);
  }
  async function learn(f, again = 0) {
    const k = known.get(f.id) || known.set(f.id, {}).get(f.id), kind = kindOf(f), tell = () => { if (now(f)) fill(f); };
    await Promise.all([k.m || detailsFor(f).then(m => { k.m = m; tell(); }).catch(() => {}),
      k.t && !k.t.pending ? 0 : api(`title?id=${f.id}&kind=${kind}`).then(async r => { if (r.ok) { k.t = await r.json(); tell(); } }).catch(() => {})]);
    // the server is still asking for the scores and photos of this title
    if (k.t?.pending && again < 6 && now(f)) setTimeout(() => now(f) && learn(f, again + 1), 3000 + 2000 * again);
  }
  const score = (icon, name, value, href) => el("a", { className: "score", title: name, href, target: "_blank", rel: "noopener" }, el("img", { src: icon + ".svg", alt: name }), String(value));
  function fill(f) {
    const { m = {}, t = {} } = known.get(f.id) || {}, series = kindOf(f) === "series", q = encodeURIComponent(f.title), box = c => $("c-info").querySelector("." + c), put = (c, ...l) => { box(c).replaceChildren(...l.filter(Boolean)); box(c).hidden = !box(c).childNodes.length; };
    const stars = el("span", { className: "starbar", textContent: "★★★★★", ariaHidden: "true" }), lit = el("i", { textContent: "★★★★★" }); lit.style.width = (f.rating || 0) * 10 + "%"; stars.append(lit);
    put("scores", f.rating && stars, f.rating && score("imdb", "IMDb", oneDecimal(f.rating), `https://www.imdb.com/title/${f.id}/`), t.viewers && score("tvmaze", "TVmaze viewers", oneDecimal(t.viewers), t.viewersPage || "https://www.tvmaze.com/"),
      t.mc != null && score("metacritic", "Metacritic", t.mc, `https://www.metacritic.com/${f.mc || t.mcPage || `search/${q}`}/`), t.rt != null && score("rotten-tomatoes", "Rotten Tomatoes", t.rt + "%", `https://www.rottentomatoes.com/${f.rt || t.rtPage || `search?search=${q}`}`));
    const minutes = (m.runtime || f.runtime || "").replace(/^(\d+) ?min$/, "$1 minutes");
    const today = new Date().toISOString(), seasons = series ? new Set((m.videos || []).filter(e => e.season > 0 && e.released && e.released <= today).map(e => e.season)).size : 0; // only what has already started
    put("facts", ...[LISTS[current].upcoming && (f.released ? day(f.released) : "No date yet"), f.season > 1 && `Season ${f.season}`, !(LISTS[current].upcoming && f.released) && f.year, seasons && `${seasons} ${seasons === 1 ? "season" : "seasons"}`, minutes, ...genres(f.genres?.length ? f : m).slice(0, 4)].filter(Boolean).map(x => el("span", { textContent: x })));
    const play = playButton(f);
    if (!box("do").childNodes.length) put("do", el("div", { className: "pair" }, el("button", { type: "button", onclick: () => trailer(f) }, "▶  Trailer"), ...(play.length ? play : [addSpot(f)]), el("button", { type: "button", onclick: () => details(f) }, "Details")));
    const text = f.description || m.description || ""; box("desc").textContent = text; box("desc").hidden = !text;
    const people = (l, names, role, how) => l?.length ? l.map(p => el("button", { type: "button", className: "who", textContent: p.name, title: `${how} ${p.name}`, onclick: () => openPerson(p, role, how) })) : [names || []].flat().slice(0, 2);
    const released = m.released || (!series && f.released), country = [m.country || []].flat().join(", ").split(", ").filter(Boolean).slice(0, 2);
    const rows = [["Director", people(t.director, m.director, "director", "Directed by")], ["Writer", people(t.writer, m.writer, "", "Everything by")], ["Cast", t.cast?.length ? [] : (m.cast || []).slice(0, 4)],
      ["Released", released ? [new Date(released.slice(0, 10) + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })] : []], ["Country", country]].filter(r => r[1].length);
    put("more", rows.length && el("dl", {}, ...rows.flatMap(([k, l]) => [el("dt", { textContent: k }), el("dd", {}, ...l.flatMap((x, i) => i ? [", ", x] : [x]))])));
    put("people", t.cast?.length && el("ul", { className: "cast" }, ...t.cast.map(p => el("li", {}, el("button", { type: "button", title: "With " + p.name, onclick: () => openPerson(p, "actor", "With") },
      el("span", { className: "face" }, p.name.split(" ").map(x => x[0]).slice(0, 2).join(""), ...(p.photo ? [el("img", { alt: "", src: `https://commons.wikimedia.org/wiki/Special:FilePath/${encodeURIComponent(p.photo)}?width=200`, onerror() { this.remove(); } })] : [])), el("span", { textContent: p.name }))))));
  }

  /* everything one person worked on */
  async function openPerson(p, role, how) {
    const find = async kind => { const r = await api("search?q=" + encodeURIComponent(JSON.stringify({ kind, sort: "votes", votes: 100, count: 500, person: { id: p.id, name: p.name, role } }))), d = await r.json(); if (!r.ok) throw d.error; return d; };
    let l;
    try { l = await Promise.all([find("film"), find("series")]); } catch (e) { return toast(typeof e === "string" ? e : "The search did not work, please try again"); }
    const found = l.flatMap(d => d.titles).sort((a, b) => b.votes - a.votes);
    if (!found.length) return toast("Nothing else was found for " + p.name);
    if (current !== "person") back = { list: current, id: wanted, fields: ["search", "genre", "from", "rating", "in-library"].map(i => [i, $(i).value]) };
    data.play.ids = [...new Set([...data.play.ids, ...l.flatMap(d => d.play)])];
    showPerson({ kind: "film", name: `${how} ${p.name}`, description: "", photo: p.photo, person: [p.id, role] }, found);
  }
  function leave() {
    const b = back; openView(b.list); wanted = b.id;
    b.fields.forEach(([i, v]) => { $(i).value = v; }); $("c-q").value = $("search").value; render();
  }

  function draw(l) {
    const same = list === current, i = l.findIndex(f => f.id === wanted), all = titlesIn(current);
    if (same && l.length && titles.length === l.length && titles.every((f, k) => f === l[k]) && i === at) { // only the library or a button has changed
      tiles = new Map(); turn(0); fillAll(); $("c-info").querySelector(".do")?.replaceChildren(); return $("c-info").querySelector(".do") ? fill(l[at]) : show(l[at], true);
    }
    list = current; titles = l; tiles = new Map(); at = 0;
    $("c-name").textContent = LISTS[current].name; $("c-count").textContent = `${l.length < all.length ? l.length + " of " : ""}${all.length} ${all.length === 1 ? "title" : "titles"}`;
    $("c-search").hidden = !LISTS[current].person;
    $("c-credit").hidden = !LISTS[current].photo; if (LISTS[current].photo) $("c-credit").href = "https://commons.wikimedia.org/wiki/File:" + encodeURIComponent(LISTS[current].photo);
    $("c-more").hidden = $("c-prev").hidden = $("c-next").hidden = l.length < 2; fillAll();
    if (l.length) return choose(Math.max(i, 0), true);
    clearTimeout(wait); [...$("c-back").children].forEach(e => { e.onload = null; e.classList.remove("on"); }); $("c-strip").replaceChildren(); $("c-info").replaceChildren(el("p", { className: "nothing", textContent: emptyText() }));
  }
  const fillAll = () => { $("c-all").replaceChildren(...($("c-all").hidden ? [] : titles.map((f, i) => { const e = tile(f, i, true); mark(e, i === at); return e; }))); };
  function showAll(yes) { $("c-all").hidden = !yes; $("c-more").textContent = yes ? "Hide all" : "Show all"; $("c-more").setAttribute("aria-expanded", yes); fillAll(); }

  /* a finger moves the row of posters, on the row itself or on everything above it; up and down the page scrolls as usual */
  function swipe(area) {
    let start = null, dx = 0; const s = $("c-strip");
    const pitch = () => { const l = [...s.children].slice(-2).map(e => e.getBoundingClientRect().left); return l.length > 1 && l[1] - l[0] || 170; };
    const end = gone => {
      const g = start; start = null;
      if (!g?.sideways) return;
      const speed = Math.abs(dx - g.before) > 4, steps = gone || Math.abs(dx) < 30 && !speed ? 0 : Math.sign(-dx) * Math.max(1, Math.round(Math.abs(dx) / g.pitch));
      steps ? choose(at + steps, false, dx) : turn(0, dx);
    };
    area.addEventListener("touchstart", e => {
      if (start) return end(true); // a second finger
      const t = e.touches[0];
      if (e.touches.length > 1 || !listing() || titles.length < 2 || t.clientX < 24 || e.target.closest("header, nav, input, select, dialog")) return; // from the edge the browser goes back
      start = { x: t.clientX, y: t.clientY, before: 0 }; dx = 0;
    }, { passive: true });
    area.addEventListener("touchmove", e => {
      if (!start) return;
      const t = e.touches[0], x = t.clientX - start.x, y = t.clientY - start.y;
      if (!start.sideways) {
        if (Math.max(Math.abs(x), Math.abs(y)) < 8) return;
        if (Math.abs(x) <= Math.abs(y)) return void (start = null);
        start.sideways = true; start.pitch = pitch(); [...s.children].forEach(e => e.getAnimations().forEach(a => a.finish()));
      }
      if (e.cancelable) e.preventDefault();
      start.before = dx; dx = x; if (!still) s.style.transform = `translateX(${dx}px)`;
    }, { passive: false });
    area.addEventListener("touchend", () => end(false)); area.addEventListener("touchcancel", () => end(true));
  }

  function init() {
    try { size = +localStorage.getItem("textsize") || 100; } catch {}
    const right = $("c-right");
    right.prepend(icon('<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>', { id: "c-find", ariaLabel: "Search", title: "Search", ariaExpanded: "false" }),
      icon('<path stroke-linejoin="round" d="M4 5h16l-6.2 7.4V19l-3.6-2v-4.6z"/>', { id: "c-filter", ariaLabel: "Filters", title: "Filters", ariaExpanded: "false" }));
    right.append(icon('<path stroke-linejoin="round" d="M4 13l2.5-8h11L20 13v6H4zM4 13h5l1.2 2.5h3.6L15 13h5"/>', { id: "c-requests", title: "Requests", hidden: true, onclick: () => openView("requests") }),
      icon('<path d="M4 7h9m5 0h2M4 17h2m5 0h9"/><circle cx="15.5" cy="7" r="2.5"/><circle cx="8.5" cy="17" r="2.5"/>', { id: "c-settings", ariaLabel: "Settings", title: "Settings", onclick: () => openView("settings") }));
    $("c-find").onclick = () => { if (!listing()) return data && openView("search"); const yes = $("c-finder").hidden; open("c-finder", "c-find", yes); if (yes) $("c-q").focus(); else if ($("c-q").value) { $("c-q").value = $("search").value = ""; again(); } };
    const everywhere = () => {
      const q = $("c-q").value.trim(), kind = LISTS[current].kind;
      if (q) { $("search-form").reset(); person = null; searchField("kind").value = kind; fillRoles(); searchField("title").value = q; searchField("sort").value = "votes"; searchField("votes").value = "100"; }
      openView("search");
    };
    $("c-search").onclick = () => searchPerson(...LISTS.person.person);
    $("c-everywhere").onclick = everywhere; $("c-q").onkeydown = e => { if (e.key === "Enter") everywhere(); };
    const again = () => { wanted = ""; render(); };
    $("c-q").oninput = () => { $("search").value = $("c-q").value; again(); };
    $("filters").addEventListener("input", () => { if (listing()) wanted = ""; }, true); // the form itself draws the page again
    $("clear-filters").onclick = () => { const q = $("search").value; $("filters").reset(); $("search").value = q; again(); };
    $("c-filter").onclick = () => showFilters(!filtering());
    $("c-aa").onclick = () => open("c-sizes", "c-aa", $("c-sizes").hidden);
    $("c-less").onclick = () => resize(size - 10); $("c-plus").onclick = () => resize(size + 10); $("c-now").onclick = () => resize(100); phone.onchange = () => resize(size); resize(size);
    addEventListener("click", e => { if (!e.target.closest?.("#c-sizes, #c-aa")) open("c-sizes", "c-aa", false); if (!e.target.closest?.("#filters, #c-filter")) showFilters(false); if (on && listing() && !e.target.closest?.("#export, #c-actions, #toast")) $("export").hidden = true; });
    $("c-prev").onclick = () => choose(at - 1); $("c-next").onclick = () => choose(at + 1);
    $("c-more").onclick = () => { const yes = $("c-all").hidden; showAll(yes); scrollTo({ top: yes ? innerHeight - 90 : 0, behavior: still ? "auto" : "smooth" }); };
    addEventListener("keydown", e => {
      if (!on || document.querySelector("dialog[open]")) return;
      if (e.key === "Escape") { for (const [shown, close, button] of [[filtering(), () => showFilters(false), "c-filter"], [!$("c-sizes").hidden, () => open("c-sizes", "c-aa", false), "c-aa"]]) if (shown) { close(); $(button).focus(); } if (listing()) $("export").hidden = true; }
      if (listing() && titles.length > 1 && !e.target.closest?.("input, select") && (e.key === "ArrowRight" || e.key === "ArrowLeft")) { e.preventDefault(); choose(at + (e.key === "ArrowRight" ? 1 : -1)); }
    });
    let last = 0; const s = $("c-strip");
    s.addEventListener("wheel", e => { const d = e.deltaY || e.deltaX; if (!d || e.ctrlKey || titles.length < 2) return; e.preventDefault(); if (e.timeStamp - last < 110) return; last = e.timeStamp; choose(at + Math.sign(d)); }, { passive: false });
    swipe($("cinema").querySelector(".stage"));
  }
  /* turns the theme on or off; the classic one stays exactly as it was */
  function use(yes) {
    if (!init.done) { init(); init.done = true; }
    on = yes; list = ""; $("cinema-style").media = yes ? "all" : "not all"; $("cinema").hidden = !yes; document.body.classList.toggle("cinema", yes);
    yes ? $("my-account").append($("who"), $("updated")) : document.querySelector("aside").append($("updated"), $("who"));
    if (!yes) { document.body.classList.remove("listing", "filtering"); if (current === "person") openView(back.list); }
  }
  /* the picture behind the search: that of the first title found */
  function behind(f) {
    const b = $("search-back"), im = b.firstElementChild;
    b.classList.toggle("shown", on && current === "search");
    if (!on || !f || im.dataset.id === f.id) return;
    im.dataset.id = f.id; im.classList.remove("on"); im.onload = () => im.classList.add("on"); im.src = image(f, "background", "big");
  }
  const forget = () => { wanted = ""; $("c-q").value = ""; open("c-finder", "c-find", false); showFilters(false); showAll(false); };
  return { use, listing, menu, draw, behind, forget, get on() { return on; } };
})();
