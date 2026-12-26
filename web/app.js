"use strict";
const $ = id => document.getElementById(id);
const TEXTS = {
  film: { top: "The highest rated films, ranked by official IMDb ratings and number of votes.", popularName: "Popular", popular: "Films people are watching and searching for most on IMDb right now.",
    upcomingName: "Coming to cinemas", upcoming: "Films that are not out yet, ordered by release date." },
  series: { top: "The highest rated series and miniseries, ranked by official IMDb ratings and number of votes.", popularName: "Popular", popular: "Series people are watching and searching for most right now.",
    upcomingName: "Coming to TV", upcoming: "New series and new seasons, ordered by premiere date." },
};
const CRITICS = {
  "sight-and-sound": ["Sight and Sound", "The greatest films of all time, voted by 1639 critics in 2022. Shared positions mean the same number of votes.", "https://www.bfi.org.uk/sight-and-sound/greatest-films-all-time"],
  metacritic: ["Metacritic", "Films with the highest average critic score. As of 24 December 2026.", "https://www.metacritic.com/browse/movie/"],
  "rotten-tomatoes": ["Rotten Tomatoes", "Their editors' selection, based on critic and audience scores. As of 24 December 2026.", "https://editorial.rottentomatoes.com/guide/best-movies-of-all-time/"],
  afi: ["AFI", "The hundred greatest American films according to the American Film Institute, from 2007. The list is taken from Wikipedia.", "https://en.wikipedia.org/wiki/AFI%27s_100_Years...100_Movies_(10th_Anniversary_Edition)"],
};
const WORDS = {
  film: { all: "films", program: "Radarr", help: "In Radarr: Settings, Lists, then StevenLu Custom (not Custom Lists). Radarr then reads the list from this address on its own." },
  series: { all: "series", program: "Sonarr", help: "In Sonarr: Settings, Import Lists, then Custom List. Sonarr then reads the list from this address on its own." },
};
const GENRES = ["Action", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary", "Drama", "Family", "Fantasy", "Film-Noir", "History", "Horror", "Music", "Musical", "Mystery", "Romance", "Sci-Fi", "Sport", "Thriller", "War", "Western"];
// state from Radarr and Sonarr: a button or a label on the card
const STATES = { have: "In library", partial: "Partly in library" };
let library = {}, requests = [], syncs = {};
let me = null; // the signed-in user
let people = null; // in the cinema theme: { list, titles } of the person that was clicked
let person = null, found = { titles: [], count: 0 }; // the chosen person { id, name, roles } and the titles of the current search
let LISTS = {}, data, current = "top", selecting = false, selected = new Map(), all = new Map();

const el = (t, props = {}, ...children) => { const e = Object.assign(document.createElement(t), props); e.append(...children); return e; };
const oneDecimal = n => n.toLocaleString("en", { minimumFractionDigits: 1 });
const genres = f => [...new Set((f.genres || []).map(z => z === "Science Fiction" ? "Sci-Fi" : z))];
const isMine = k => k === "my-list" || k === "series-my-list";
const kindOf = f => f.kind || LISTS[current].kind; // critics' lists contain a few series too
const R = () => WORDS[LISTS[current].kind];
const titlesIn = k => k === "search" ? found.titles : k === "person" ? people.titles : isMine(k) ? [...selected].filter(([, f]) => (f.kind || "film") === LISTS[k].kind).map(([id, f]) => all.get(id) || f) : data.lists[k];
const setMine = l => { selected = new Map(l.map(f => [f.id, f])); };
// expired session: the reloaded page shows the sign-in form
const api = async (path, o) => { const r = await fetch(path, o); if (r.status === 401 && me) location.reload(); return r; };
async function send(path, d) {
  let r, o;
  try { r = await api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) }); o = await r.json(); } catch { throw "The server did not respond, please try again"; }
  if (!r.ok) throw o.error || "Not saved, please try again";
  return o;
}
let queue = Promise.resolve();
// changes go one after another; if saving fails, what is really saved comes back
function save(add, remove) {
  queue = queue.then(async () => {
    await send("my-list", { add, remove });
  }).catch(async () => {
    toast("The change was not saved, please try again");
    try { setMine((await (await api("titles.json")).json()).mine); render(); } catch {}
  });
}
function toast(t, time = 2600) { $("toast").textContent = t; $("toast").classList.add("visible"); clearTimeout(toast.t); toast.t = setTimeout(() => $("toast").classList.remove("visible"), time); }

function visibleTitles() {
  const t = $("search").value.trim().toLowerCase(), z = $("genre").value, from = +$("from").value || 0, o = +$("rating").value, l = $("library-label").hidden ? "" : $("in-library").value;
  return titlesIn(current).filter(f => f.title.toLowerCase().includes(t) && (!z || genres(f).includes(z)) && (f.year || 9999) >= from && (!o || (f.rating || 0) >= o) && (!l || inLibrary(f) === (l === "yes")));
}
// Lists by menu section, in the saved order; one that is not in it goes after its usual predecessor.
function menuOrder() {
  const saved = data.settings.order;
  return [k => LISTS[k].kind === "film" && !CRITICS[k] && k !== "search" && k !== "person", k => LISTS[k].kind === "series" && k !== "search", k => CRITICS[k]].map(belongs => {
    const usual = Object.keys(LISTS).filter(belongs), l = saved.filter(k => usual.includes(k));
    usual.forEach((k, i) => { if (!l.includes(k)) l.splice(i ? l.indexOf(usual[i - 1]) + 1 : 0, 0, k); });
    return l;
  });
}
function renderOrder() {
  $("order").replaceChildren(...menuOrder().map((l, i) => {
    const rows = el("ol");
    const refresh = () => [...rows.children].forEach((r, n, all) => { const [g, d] = r.querySelectorAll("button"); g.disabled = !n; d.disabled = n === all.length - 1; });
    const moveButton = (r, name, up) => {
      const b = el("button", { type: "button", className: "btn arrow", ariaLabel: `Move ${name} ${up ? "up" : "down"}`, textContent: up ? "↑" : "↓", onclick: () => {
        if (up) r.previousElementSibling?.before(r); else r.nextElementSibling?.after(r);
        refresh(); (b.disabled ? r.querySelector("button:enabled") : b)?.focus();
      } });
      return b;
    };
    rows.append(...l.map(k => { const r = el("li"); r.dataset.id = k; r.append(el("span", { textContent: LISTS[k].name }), moveButton(r, LISTS[k].name, true), moveButton(r, LISTS[k].name, false)); return r; }));
    refresh();
    return el("section", {}, el("h3", { textContent: ["Films", "Series", "Critics"][i] }), rows);
  }));
}
function renderMenu() {
  const btn = k => {
    const b = el("button", { type: "button", onclick: () => openView(k) }, LISTS[k].name, ...(k === "settings" || k === "search" ? [] : [el("span", { textContent: k === "requests" ? requests.length : titlesIn(k).length })]));
    if (k === current) b.setAttribute("aria-current", "page");
    return b;
  };
  const [filmButtons, seriesButtons, critics] = menuOrder().map(l => l.map(btn));
  $("menu").replaceChildren(el("section", {}, el("h2", { textContent: "Films" }), ...filmButtons), el("section", {}, el("h2", { textContent: "Series" }), ...seriesButtons), el("section", {}, el("h2", { textContent: "Critics" }), ...critics), el("section", {}, btn("search"), ...(LISTS.requests ? [btn("requests")] : []), btn("settings")));
  cinema.menu();
}
const poster = f => f.poster || `https://images.metahub.space/poster/medium/${f.id}/img`;
const day = d => new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
function links(f) {
  const tvdb = f.tvdb ? `dereferrer/${kindOf(f) === "series" ? "series" : "movie"}/${f.tvdb}` : `search?query=${encodeURIComponent(f.title)}`;
  const t = encodeURIComponent(f.title);
  return [["IMDb", "imdb", `https://www.imdb.com/title/${f.id}/`], ["TVDB", "tvdb", `https://thetvdb.com/${tvdb}`],
    ["Metacritic", "metacritic", `https://www.metacritic.com/${f.mc || `search/${t}`}/`], ["Rotten Tomatoes", "rotten-tomatoes", `https://www.rottentomatoes.com/${f.rt || `search?search=${t}`}`],
  ].map(([name, icon, href]) => el("a", { href, target: "_blank", rel: "noopener", className: "link-icon", title: name, ariaLabel: `${name}: ${f.title}` }, el("img", { src: `${icon}.svg`, alt: "" })));
}
function seasons(m) {
  const now = new Date().toISOString(), v = (m.videos || []).filter(e => e.season > 0 && e.released);
  const aired = v.filter(e => e.released <= now), nextEpisode = v.filter(e => e.released > now).sort((a, b) => a.released < b.released ? -1 : 1)[0];
  return [["Status", { Ended: "ended", Continuing: "still running" }[m.status]],
    ["Released so far", aired.length && `seasons: ${new Set(aired.map(e => e.season)).size}, episodes: ${aired.length}`],
    ["Next episode", nextEpisode && `${new Date(nextEpisode.released).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}, season ${nextEpisode.season}, episode ${nextEpisode.episode || nextEpisode.number}`]];
}
const detailsFor = async f => {
  const r = await fetch(`https://v3-cinemeta.strem.io/meta/${kindOf(f) === "series" ? "series" : "movie"}/${f.id}.json`); if (!r.ok) throw 0;
  const m = (await r.json()).meta; if (!m) throw 0;
  return m;
};
const programFor = f => kindOf(f) === "series" ? "sonarr" : "radarr";
// the state of a title in Radarr or Sonarr; nothing when it is not there
const libraryState = f => {
  const p = programFor(f), t = library[p]?.titles;
  return t && (t[f.id] || (f.tvdb && p === "sonarr" && t[f.tvdb]));
};
const libraryKnown = () => { const p = library[R().program.toLowerCase()]; return !!p && !p.error; };
const inLibrary = f => ["have", "partial"].includes(libraryState(f));  // something is already downloaded
function addButton(f) {
  const p = programFor(f), name = p === "sonarr" ? "Sonarr" : "Radarr";
  if (!library[p] || library[p].error) return [];
  const s = libraryState(f);
  if (s) { const text = STATES[s] || `In ${name}`; return [el("span", { className: "status " + s, textContent: text, title: text })]; }
  if (!me.canAdd) return requestButton(f);
  const b = el("button", { type: "button", className: "to-program", textContent: `Add to ${name}`, title: `Add to ${name}`, ariaLabel: `Add to ${name}: ${f.title}`, onclick: async () => {
    if (!await sure(b, `Add to ${name}?`, "Add", f)) return;
    b.disabled = true; b.textContent = "Adding";
    try {
      const d = await send("add", { id: f.id });
      library[p].titles[f.id] = d.state; toast(`${f.title} is in ${name}`); refreshButton(f); fetchRequests(); follow(f);
    } catch (e) { b.disabled = false; b.textContent = `Add to ${name}`; toast(e); }
  } });
  return [b];
}
/* With chosen indexers the search takes from a few seconds to many minutes for a long series; its result is shown when it is finished. */
async function follow(f) {
  for (let n = 0; n < 450; n++) {
    await new Promise(r => setTimeout(r, 4000));
    try { const r = await api("found?id=" + f.id); if (!r.ok) return; const d = await r.json(); if (d.text) return toast(d.text, 9000); if (!d.searching) return; } catch {}
  }
}
const refreshButton = f => { document.querySelectorAll(`[data-add="${f.id}"]`).forEach(m => m.replaceChildren(...addButton(f))); showLegend(); };
/* On the cards of the cinema theme the button is only a small arrow, easy to hit by accident, so it asks first. */
function sure(b, question, yes, f) {
  if (!cinema.on || !b.closest("#grid")) return true;
  const d = $("ask"), btn = (textContent, value, c = "") => el("button", { type: "button", className: "btn" + c, textContent, onclick: () => d.close(value) });
  d.replaceChildren(el("div", { className: "asked" }, el("img", { alt: "", src: poster(f), onerror() { this.remove(); } }), el("div", {}, el("h2", { id: "ask-title", textContent: question }), el("p", { textContent: f.title + (f.year ? ` (${f.year})` : "") }))),
    el("div", { className: "answers" }, btn("Cancel", ""), btn(yes, "yes", " primary")));
  d.returnValue = ""; d.showModal(); d.querySelector("button").focus();
  return new Promise(done => { d.onclose = () => done(d.returnValue === "yes"); });
}
/* What the tick, the arrow and the ring on the cards mean; only what is on the page now. */
function showLegend() {
  const names = q => [...new Set([...$("grid").querySelectorAll(".add-spot > " + q)].map(e => e.title))].join(" / ");
  const l = cinema.on ? [["key-have", names(".have")], ["key-add", names(".to-program")], ["key-other", names(".status:not(.have)")]].filter(([, t]) => t) : [];
  $("legend").hidden = !l.length; $("legend").replaceChildren(...l.map(([className, t]) => el("li", {}, el("i", { className }), t)));
}
$("ask").addEventListener("click", e => { if (e.target === $("ask")) $("ask").close(""); });
/* A user who may not add titles sends a request to the administrator. */
function requestButton(f) {
  const z = requests.find(z => z.title.id === f.id);
  if (z?.state === "waiting") return [el("span", { className: "status", textContent: "Requested", title: "Requested" })];
  const name = z ? "Declined, ask again" : "Request", b = el("button", { type: "button", className: "to-program", textContent: name, title: name, ariaLabel: `${name}: ${f.title}`, onclick: async () => {
    if (!await sure(b, "Send a request?", "Send", f)) return;
    b.disabled = true;
    try { setRequests(await send("requests", { action: "send", id: f.id })); toast("The request has been sent"); refreshButton(f); } catch (e) { b.disabled = false; toast(e); }
  } });
  return [b];
}
function setRequests(l) {
  if (JSON.stringify(l) === JSON.stringify(requests)) return;
  requests = l; current === "requests" ? render() : renderMenu();
}
async function fetchRequests() { try { const r = await api("requests", { cache: "no-cache" }); if (r.ok) setRequests(await r.json()); } catch {} }
function requestRow(z) {
  const f = z.title, name = programFor(f) === "sonarr" ? "Sonarr" : "Radarr";
  const btn = (textContent, action, doneText, primary) => { const b = el("button", { type: "button", className: "btn" + (primary ? " primary" : ""), textContent, ariaLabel: `${textContent}: ${f.title}`, onclick: async () => {
    const all = b.parentElement.querySelectorAll("button"); all.forEach(x => { x.disabled = true; });
    try { const l = await send("requests", { action, id: f.id }); toast(doneText); if (action === "approve") { follow(f); await fetchLibrary(); } setRequests(l); } catch (e) { all.forEach(x => { x.disabled = false; }); toast(e); }
  } }); return b; };
  return el("div", { className: "request glass" }, el("img", { src: poster(f), alt: "", loading: "lazy" }),
    el("div", {}, el("button", { type: "button", className: "request-title", textContent: f.title + (f.year ? ` (${f.year})` : ""), onclick: () => details(f) }),
      el("p", { className: "muted small", textContent: me.admin ? `${kindOf(f) === "series" ? "Series" : "Film"}, requested by ${z.users.join(", ")}` : z.state === "waiting" ? "Waiting for approval" : "Declined" })),
    el("div", { className: "buttons" }, ...(me.admin ? [btn("Approve", "approve", `${f.title} is in ${name}`, true), btn("Decline", "decline", "The request has been declined")]
      : [btn(z.state === "waiting" ? "Cancel request" : "Remove", "cancel", "The request has been removed")])));
}
const addSpot = f => { const m = el("div", { className: "add-spot" }, ...addButton(f)); m.dataset.add = f.id; return m; };
async function fetchLibrary() {
  try { const r = await api("library", { cache: "no-cache" }); if (!r.ok) throw 0; library = await r.json(); } catch { return; }
  document.querySelectorAll("[data-add]").forEach(m => { const f = all.get(m.dataset.add) || selected.get(m.dataset.add); if (f) m.replaceChildren(...addButton(f)); });
  if (LISTS[current].kind) { const was = $("library-label").hidden; $("library-label").hidden = !libraryKnown(); if (was !== $("library-label").hidden || $("in-library").value) render(); }
  if (cinema.listing()) render();
  const g = Object.values(library).find(z => z.error); if (g) toast(g.error);
}
function programForm(id, s) {
  const name = id === "sonarr" ? "Sonarr" : "Radarr", field = (t, e) => el("label", {}, t, e);
  const url = el("input", { type: "text", inputMode: "url", placeholder: `http://192.0.2.10:${id === "sonarr" ? 8989 : 7878}`, value: s.url || "", required: true, autocomplete: "off", spellcheck: false });
  const key = el("input", { type: "password", autocomplete: "new-password", placeholder: s.url ? "saved" : "" });
  const choice = (l, v) => { const e = el("select", {}, ...l.map(([value, textContent]) => el("option", { value, textContent }))); e.value = v; return e; };
  const profile = s.profiles && choice(s.profiles.map(p => [p.id, p.name]), s.profile), folder = s.folders && choice(s.folders.map(m => [m, m]), s.folder);
  const search = el("input", { type: "checkbox", checked: s.search !== false });
  const saved = s.indexers || [], indexers = s.allIndexers && [...s.allIndexers, ...saved.filter(n => !s.allIndexers.some(i => i.name === n)).map(name => ({ name, gone: true }))].map(i => [i, el("input", { type: "checkbox", value: i.name, checked: saved.includes(i.name) })]);
  const summary = el("summary"), showChosen = () => { const l = (indexers || []).filter(([, box]) => box.checked).map(([i]) => i.name); summary.textContent = l.length > 3 ? `${l.length} indexers` : l.join(", ") || "All indexers"; };
  indexers?.forEach(([, box]) => { box.onchange = showChosen; }); showChosen();
  const limit = indexers?.length ? [el("fieldset", { className: "indexers" }, el("legend", { textContent: "Search only on these indexers" }), el("details", {}, summary, el("div", {}, ...indexers.map(([i, box]) => el("label", { className: "check" }, box, `${i.name} – ${i.gone ? `no longer in ${name}` : i.usenet ? "Usenet" : "torrent"}`)))),
    el("p", { className: "muted small", textContent: `This is for the first search, when a ${name === "Sonarr" ? "series" : "film"} is added from this page. What ${name} finds later by itself, and lists it reads by itself, can come from any indexer. If a chosen indexer has Interactive Search turned off in ${name}, it is turned on only while this page searches.` }))] : [];
  const showLimit = () => limit.forEach(e => { e.disabled = !search.checked; }); search.onchange = showLimit; showLimit();
  const status = el("p", { className: "small " + (s.error ? "bad" : s.version ? "good" : "muted"), role: "status", textContent: s.error || (s.version ? `Connected, version ${s.version}` : "Not connected") });
  const btn = el("button", { className: "btn primary", textContent: s.url ? "Save" : "Connect" });
  const submit = async d => {
    btn.disabled = true; status.className = "small muted"; status.textContent = "Checking";
    try {
      const o = await send("programs", { program: id, ...d });
      o.url && toast(`${name} is connected`); form.replaceWith(programForm(id, o)); fetchLibrary(); fetchSyncs();
    } catch (e) { btn.disabled = false; status.className = "small bad"; status.textContent = e; }
  };
  const form = el("form", { className: "program", onsubmit: e => { e.preventDefault(); submit({ url: url.value, key: key.value, ...(profile ? { profile: +profile.value, folder: folder.value } : {}), ...(indexers ? { indexers: indexers.filter(([, box]) => box.checked).map(([i]) => i.name) } : {}), search: search.checked }); } },
    el("h3", { textContent: name }), field("Address", url), field("API key", key), ...(profile ? [field("Quality profile", profile), field("Folder", folder)] : []),
    el("label", { className: "check" }, search, "Start searching as soon as a title is added"), ...limit, status,
    el("div", { className: "buttons" }, btn, ...(s.url ? [el("button", { type: "button", className: "btn", textContent: "Disconnect", onclick: () => { if (confirm(`Disconnect ${name}? The saved API key will be deleted.`)) submit({ url: "" }); } })] : [])));
  return form;
}
const labeled = (name, props) => { const i = el("input", { required: true, ...props }); return [el("label", {}, name, i), i]; };
const NEW_PASSWORD = { type: "password", autocomplete: "new-password", minLength: 10, maxLength: 200 };
const USERNAME = { type: "text", autocapitalize: "none", spellcheck: false, maxLength: 32 };
/* A form that sends its data and shows the error inside itself. */
function setupForm(form, btn, task, ...children) {
  const error = el("p", { className: "small bad", role: "alert" }), b = el("button", { className: "btn primary", textContent: btn });
  form.replaceChildren(...children, error, b);
  form.onsubmit = async e => { e.preventDefault(); error.textContent = ""; b.disabled = true; try { await task(); } catch (x) { error.textContent = x; } b.disabled = false; };
}
function userRow(k) {
  const r = el("div", { className: "user" }, el("strong", { textContent: k.name }));
  if (k.admin) { r.append(el("span", { className: "muted small", textContent: "Administrator" })); return r; }
  const command = (action, d) => send("users", { action, id: k.id, ...d });
  const allowed = el("input", { type: "checkbox", checked: k.canAdd, onchange: async () => { try { await command("rights", { canAdd: allowed.checked }); toast("Saved"); } catch (e) { allowed.checked = !allowed.checked; toast(e); } } });
  const f = el("form", { hidden: true, className: "new-password-form" }), [field, i] = labeled(`New password for ${k.name}`, NEW_PASSWORD);
  setupForm(f, "Save password", async () => { await command("password", { password: i.value }); i.value = ""; f.hidden = true; toast("The password has been changed"); }, field);
  r.append(el("label", { className: "check" }, allowed, "Can add titles without approval"),
    el("button", { type: "button", className: "btn", textContent: "New password", onclick: () => { f.hidden = !f.hidden; if (!f.hidden) i.focus(); } }),
    el("button", { type: "button", className: "btn", textContent: "Remove", ariaLabel: `Remove ${k.name}`, onclick: async () => { if (confirm(`Remove ${k.name}? Their list will be deleted.`)) try { showUsers(await command("remove")); } catch (e) { toast(e); } } }), f);
  return r;
}
const showUsers = l => $("user-list").replaceChildren(...l.map(userRow));
async function showAccounts() {
  const [p1, oldPassword] = labeled("Current password", { type: "password", autocomplete: "current-password" }), [p2, newPassword] = labeled("New password, at least 10 characters", NEW_PASSWORD);
  setupForm($("password-form"), "Change password", async () => { await send("password", { old: oldPassword.value, new: newPassword.value }); $("password-form").reset(); toast("The password has been changed"); }, p1, p2);
  if (!me.admin) return;
  const [p3, username] = labeled("Username", { ...USERNAME, autocomplete: "off" }), [p4, password] = labeled("Password, at least 10 characters", NEW_PASSWORD), allowed = el("input", { type: "checkbox" });
  setupForm($("new-user"), "Add user", async () => { showUsers(await send("users", { action: "add", name: username.value, password: password.value, canAdd: allowed.checked })); toast(`${username.value} has been added`); $("new-user").reset(); },
    el("h3", { textContent: "Add a user" }), p3, p4, el("label", { className: "check" }, allowed, "Can add titles without approval"));
  try { const r = await api("users", { cache: "no-cache" }); if (!r.ok) throw 0; showUsers(await r.json()); } catch { $("user-list").replaceChildren(el("p", { className: "bad", textContent: "The users could not be loaded. Refresh the page." })); }
}
async function showPrograms() {
  $("connections").replaceChildren(el("p", { className: "muted", textContent: "Checking the connection" }));
  try { const r = await api("programs", { cache: "no-cache" }); if (!r.ok) throw 0; $("connections").replaceChildren(...Object.entries(await r.json()).map(([k, s]) => programForm(k, s))); }
  catch { $("connections").replaceChildren(el("p", { className: "bad", textContent: "The connection could not be checked. Refresh the page." })); }
}
/* Jellyfin: the servers, and which lists become collections. */
const jellyfin = d => send("jellyfin", d);
function serverForm(s = {}) {
  const [p1, url] = labeled("Address", { type: "text", inputMode: "url", placeholder: "http://192.0.2.10:8096", value: s.url || "", autocomplete: "off", spellcheck: false });
  const [p2, key] = labeled("API key", { type: "password", autocomplete: "new-password", placeholder: s.id ? "saved" : "", required: !s.id });
  const when = s.time && new Date(s.time).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const status = el("p", { className: "small " + (s.error ? "bad" : s.time ? "good" : "muted"), role: "status", textContent: s.error || (s.time ? `${s.count} ${s.count === 1 ? "collection" : "collections"}${s.coming ? `, ${s.coming} announced ${s.coming === 1 ? "title" : "titles"}` : ""}, updated ${when}` : s.id ? "Connected. Collections are being made." : "Not connected") });
  const btn = el("button", { className: "btn primary", textContent: s.id ? "Save" : "Connect" });
  const f = el("form", { className: "program", onsubmit: async e => {
    e.preventDefault(); btn.disabled = true; status.className = "small muted"; status.textContent = "Checking";
    try { const d = await jellyfin({ action: "connect", id: s.id || "", url: url.value, key: key.value }); f.remove(); showJellyfin(d); toast("Jellyfin is connected"); }
    catch (x) { btn.disabled = false; status.className = "small bad"; status.textContent = x; }
  } }, el("h3", { textContent: s.id ? `${s.name} ${s.version}` : "New server" }), p1, p2, status,
    el("div", { className: "buttons" }, btn, el("button", { type: "button", className: "btn", textContent: s.id ? "Disconnect" : "Cancel", onclick: async () => {
      if (!s.id) return f.remove();
      if (confirm(`Disconnect ${s.url}? The collections stay in Jellyfin. To remove them, untick the lists first.`)) try { const d = await jellyfin({ action: "remove", id: s.id }); f.remove(); showJellyfin(d); } catch (x) { toast(x); }
    } })));
  f.dataset.id = s.id || ""; f.dataset.state = JSON.stringify(s);
  return f;
}
function showJellyfin(d) {
  const old = [...$("servers").children], edited = f => f.contains(document.activeElement) || f.querySelector("[type=password]").value;
  $("servers").replaceChildren(...d.servers.map(s => { const f = old.find(f => f.dataset.id === s.id); return f && (f.dataset.state === JSON.stringify(s) || edited(f)) ? f : serverForm(s); }), ...old.filter(f => !f.dataset.id));
  $("update-collections").hidden = !d.servers.length; $("update-collections").disabled = d.working; $("update-collections").textContent = d.working ? "Updating" : "Update now";
  if (!$("play-button").children.length) $("play-button").append(playForm(d.play));
  if (!$("coming").children.length) comingForm(d.coming);
  $("covers").checked = d.covers && d.canDraw; $("covers").disabled = !d.canDraw;
  $("collection-lists").replaceChildren(...d.lists.map(l => el("label", { className: "check" }, el("input", { type: "checkbox", value: l.id, checked: l.on, onchange: async () => {
    try { showJellyfin(await jellyfin({ action: "lists", off: [...document.querySelectorAll("#collection-lists input:not(:checked)")].map(i => i.value) })); toast("Saved"); } catch (x) { toast(x); fetchJellyfin(); }
  } }), l.name + (l.kind === "series" ? " (series)" : ""))));
  clearTimeout(showJellyfin.t);
  if (d.working && current === "settings") showJellyfin.t = setTimeout(fetchJellyfin, 3000);
}
async function fetchJellyfin() {
  try { const r = await api("jellyfin", { cache: "no-cache" }); if (!r.ok) throw 0; showJellyfin(await r.json()); }
  catch { $("servers").replaceChildren(el("p", { className: "bad", textContent: "The servers could not be loaded. Refresh the page." })); }
}
$("add-server").onclick = () => { const f = serverForm(); $("servers").append(f); f.querySelector("input").focus(); };
$("covers").onchange = async () => { try { showJellyfin(await jellyfin({ action: "covers", on: $("covers").checked })); toast("Saved"); } catch (x) { toast(x); fetchJellyfin(); } };
$("update-collections").onclick = async () => { try { showJellyfin(await jellyfin({ action: "update" })); } catch (x) { toast(x); } };
// a plain link: the server looks for a Jellyfin that responds only when it is clicked
const playButton = f => !data.play.ids.includes(f.id) ? [] : [el("a", { className: "play", href: "play?id=" + encodeURIComponent(f.id), target: "_blank", rel: "noopener" }, el("img", { src: data.play.logo, alt: "" }), el("span", { textContent: "Play on " + data.play.name }))];
function playForm(p) {
  const [p1, name] = labeled("Name on the button", { type: "text", required: false, maxLength: 30, placeholder: "name of the server", value: p.name });
  const [p2, url] = labeled("Address to open, if not the one above", { type: "text", required: false, inputMode: "url", placeholder: "https://jellyfin.example.com", value: p.url, autocomplete: "off", spellcheck: false });
  const [p3, logo] = labeled("Logo", { type: "file", required: false, accept: "image/*" });
  return el("form", { className: "program", onsubmit: async e => {
    e.preventDefault();
    try {
      const d = { action: "play", name: name.value, url: url.value };
      if (logo.files[0]) d.logo = await smallLogo(logo.files[0]);
      showJellyfin(await jellyfin(d)); await load(); toast("Saved"); logo.value = "";
    } catch (x) { toast(x); }
  } }, p1, p2, p3, el("div", { className: "buttons" }, el("button", { className: "btn primary", textContent: "Save button" })));
}
function comingForm(c) {
  const [p, path] = labeled("Folder, as Jellyfin sees it", { type: "text", required: !c.on, placeholder: "/media/coming", value: c.path, disabled: c.on, autocomplete: "off", spellcheck: false });
  $("coming").replaceChildren(p, el("div", { className: "buttons" }, el("button", { className: "btn" + (c.on ? "" : " primary"), textContent: c.on ? "Turn off" : "Turn on" })));
  $("coming").onsubmit = async e => {
    e.preventDefault();
    if (c.on && !confirm("Turn off announced titles? Both libraries are removed from Jellyfin.")) return;
    try { const d = await jellyfin({ action: "coming", on: !c.on, path: path.value }); comingForm(d.coming); showJellyfin(d); toast("Saved"); } catch (x) { toast(x); }
  };
}
async function smallLogo(file) {
  const im = await createImageBitmap(file).catch(() => { throw "This picture cannot be used."; }), k = Math.min(1, 128 / Math.max(im.width, im.height));
  const c = el("canvas", { width: Math.max(1, Math.round(im.width * k)), height: Math.max(1, Math.round(im.height * k)) });
  const g = c.getContext("2d"); g.imageSmoothingQuality = "high"; g.drawImage(im, 0, 0, c.width, c.height);
  return c.toDataURL("image/png").split(",")[1];
}
const trailerLabel = () => [el("img", { src: "youtube.svg", alt: "" }), el("span", { textContent: "Watch trailer" })];
async function trailer(f) {
  const d = $("video"), frame = el("div", { className: "screen" }, el("p", { textContent: "Loading the trailer" }));
  const search = `https://www.youtube.com/results?search_query=${encodeURIComponent(`${f.title} ${f.year || ""} trailer`)}`;
  const link = el("a", { className: "trailer", href: search, target: "_blank", rel: "noopener" }, el("img", { src: "youtube.svg", alt: "" }), el("span", { textContent: "Open on YouTube" }));
  d.replaceChildren(el("div", { className: "bar" }, el("h2", { id: "video-title", textContent: f.title }), el("div", { className: "links" }, link, el("button", { type: "button", textContent: "Close", onclick: () => d.close() }))), frame);
  d.showModal();
  const toast = t => frame.replaceChildren(el("p", { textContent: t }));
  const ids = await detailsFor(f).then(m => (m.trailerStreams || []).map(t => t.ytId).filter(Boolean)).catch(() => []);
  if (!frame.isConnected || !d.open) return;
  const play = n => {
    if (!ids.length) return toast("There is no trailer for this title. The button above opens a YouTube search.");
    link.href = `https://www.youtube.com/watch?v=${encodeURIComponent(ids[n] || ids[0])}`;
    if (n >= ids.length) return toast("This trailer cannot be played here. Open it on YouTube with the button above.");
    const v = el("iframe", { title: `Trailer: ${f.title}`, allow: "autoplay; encrypted-media; fullscreen; picture-in-picture", allowFullscreen: true, referrerPolicy: "strict-origin-when-cross-origin",
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(ids[n])}?autoplay=1&rel=0&enablejsapi=1&origin=${encodeURIComponent(location.origin)}` });
    v.onload = () => v.contentWindow.postMessage('{"event":"listening","id":1}', "https://www.youtube-nocookie.com");
    // YouTube reports an error when a trailer is removed or may not be embedded; then the next one plays
    onPlayerError = e => { if (e.source === v.contentWindow && e.origin === "https://www.youtube-nocookie.com" && /"event":"onError"/.test(e.data)) play(n + 1); };
    frame.replaceChildren(v);
  };
  play(0);
}
let onPlayerError = null;
addEventListener("message", e => onPlayerError?.(e));
$("video").addEventListener("click", e => { if (e.target === $("video")) $("video").close(); });
$("video").addEventListener("close", () => { if (!$("video").open) { onPlayerError = null; $("video").replaceChildren(); } });
// their source has no order, so the likely main one goes first
const languages = (f, m) => { const l = [...(f.lang || [])].sort(), here = /^(United States|USA|United Kingdom|UK|Canada|Australia|Ireland|New Zealand)/.test([m.country].flat()[0] || ""); return here && l.includes("English") ? ["English", ...l.filter(x => x !== "English")] : l; };
async function details(f) {
  const d = $("details"), series = kindOf(f) === "series", data = el("dl"), description = el("p", { textContent: f.description || "" }), trailerSpot = el("span");
  const fillRows = rows => data.replaceChildren(...rows.filter(([, v]) => v).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]));
  const basics = m => [["Rating", f.rating && `★ ${oneDecimal(f.rating)}${f.votes ? ` (${f.votes.toLocaleString("en")} votes)` : ""}`],
    ["Genre", genres(m.genres ? { genres: m.genres } : f).join(", ")], [series ? "First episode" : "Released", (m.released || (!series && f.released)) && day(m.released || f.released)], ["Runtime", (m.runtime || f.runtime || "").replace(/^(\d+) ?min$/, "$1 minutes")]];
  fillRows(basics({}));
  const still = el("div", { className: "still" }, el("img", { alt: "", src: `https://images.metahub.space/background/medium/${f.id}/img`, onerror() { this.remove(); } }));
  const image = el("img", { className: "thumb", alt: "", src: poster(f), onerror() { this.remove(); } });
  const status = el("p", { className: "muted small", textContent: "Loading details" });
  d.replaceChildren(el("button", { type: "button", className: "close", textContent: "Close", onclick: () => d.close() }), still,
    el("div", { className: "content" }, image, el("div", { className: "text" }, el("h2", { id: "details-title", textContent: f.title + (f.year ? ` (${f.year})` : "") }), description, data, status, el("div", { className: "links" }, ...playButton(f), trailerSpot, ...links(f), addSpot(f)))));
  d.dataset.id = f.id; d.showModal(); d.scrollTop = 0;
  try {
    const m = await detailsFor(f);
    if (d.dataset.id !== f.id) return;
    description.textContent = m.description || f.description || "No description."; status.remove();
    const names = x => [x || []].flat().join(", ");
    fillRows([...basics(m), ...(series ? seasons(m) : []), ["Director", names(m.director)], ["Writer", names(m.writer)], ["Cast", names(m.cast)], ["Country", m.country], [f.lang?.length > 1 ? "Languages" : "Language", languages(f, m).join(", ")], ["Awards", m.awards]]);
    if (m.trailerStreams?.length) trailerSpot.replaceWith(el("button", { type: "button", className: "trailer", onclick: () => trailer(f) }, ...trailerLabel()));
  } catch { status.textContent = "More details are not available right now."; }
}
$("details").addEventListener("click", e => { if (e.target === $("details")) $("details").close(); });
/* The critic scores, and the viewer rating of series, on the cards of the cinema theme. They are asked for in groups, when the cards come near the screen. */
const critics = new Map(), criticsAsked = new Set();
let criticsWatch, criticsTimer;
const criticsRow = f => { const e = el("div", { className: "critics" }); e.dataset.id = f.id; e.dataset.kind = kindOf(f); return e; };
function fillCritics(e) {
  const [rt, mc, viewers] = critics.get(e.dataset.id), one = (icon, name, v) => el("span", { title: name }, el("img", { src: icon + ".svg", alt: name }), String(v));
  e.replaceChildren(...(rt != null ? [one("rotten-tomatoes", "Rotten Tomatoes", rt + "%")] : []), ...(mc != null ? [one("metacritic", "Metacritic", mc)] : []), ...(viewers ? [one("tvmaze", "TVmaze viewers", oneDecimal(viewers))] : []));
}
function showCritics() {
  criticsWatch?.disconnect(); criticsAsked.clear();
  if (!cinema.on) return;
  criticsWatch = new IntersectionObserver((l, o) => {
    for (const x of l) if (x.isIntersecting) { o.unobserve(x.target); criticsAsked.add(x.target); }
    clearTimeout(criticsTimer); criticsTimer = setTimeout(() => { const rows = [...criticsAsked]; criticsAsked.clear(); askCritics(rows); }, 150);
  }, { rootMargin: "800px" });
  $("grid").querySelectorAll(".critics").forEach(e => critics.has(e.dataset.id) ? fillCritics(e) : criticsWatch.observe(e));
}
async function askCritics(rows, again = 0) {
  rows = rows.filter(e => e.isConnected);
  for (let i = 0; i < rows.length; i += 100) {
    const part = rows.slice(i, i + 100), ids = kind => part.filter(e => e.dataset.kind === kind).map(e => e.dataset.id).join(",");
    try { const r = await api(`scores?film=${ids("film")}&series=${ids("series")}`); if (r.ok) for (const [k, v] of Object.entries(await r.json())) critics.set(k, v); } catch { /* asked again below */ }
  }
  const [known, missing] = [true, false].map(y => rows.filter(e => critics.has(e.dataset.id) === y));
  known.forEach(fillCritics);
  if (missing.length && again < 6) setTimeout(() => askCritics(missing, again + 1), 3000 + 2000 * again); // the server is still asking for them
}
function card(f) {
  const image = el("img", { alt: "", loading: "lazy", src: poster(f), onerror() { this.remove(); } });
  const tick = el("span", { className: "tick", innerHTML: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5l3.4 3.4L13 4.8"/></svg>' });
  // browsing: a poster opens the details; selecting: a poster adds to the list or removes from it
  const b = el("button", { type: "button", className: "poster", onclick: () => details(f) }, el("span", { className: "fallback", textContent: f.title }), image);
  if (f.description) b.append(el("span", { className: "description" }, el("span", { textContent: f.description })));
  if (LISTS[current].ranked) b.append(el("span", { className: "rank", textContent: f.rank || data.lists[current].indexOf(f) + 1 }));
  if (selecting || (selected.has(f.id) && !isMine(current))) b.append(tick);
  b.setAttribute("aria-label", selecting ? f.title : f.title + (selected.has(f.id) ? ", on your list" : ""));
  if (selecting) {
    b.setAttribute("aria-pressed", selected.has(f.id));
    b.onclick = () => {
      if (selected.delete(f.id)) save([], [f.id]); else { selected.set(f.id, { ...f, kind: kindOf(f) }); save([f.id], []); }
      b.setAttribute("aria-pressed", selected.has(f.id));
      renderMenu(); if (isMine(current)) render(); else renderActions(visibleTitles());
    };
  } else if (selected.has(f.id)) tick.classList.add("on-list");
  const date = f.released ? day(f.released) : "";
  const item = el("div", { className: "data" }, el("span", { textContent: LISTS[current].upcoming ? date || `${f.year || ""} (no date)` : f.year || "" }));
  if (f.rating) item.append(el("b", { textContent: "★ " + oneDecimal(f.rating) }));
  return el("article", { className: "film" }, b, el("h2", { textContent: f.title }),
    item, el("div", { className: "muted small", textContent: (f.season > 1 ? `Season ${f.season}, ` : f.season ? "New series, " : "") + genres(f).slice(0, 2).join(", ") }), criticsRow(f),
    el("div", { className: "links" }, el("button", { type: "button", className: "trailer", ariaLabel: `Watch trailer: ${f.title}`, onclick: () => trailer(f) }, ...trailerLabel()), addSpot(f), ...links(f)));
}
function renderActions(v) {
  const box = $(cinema.listing() ? "c-actions" : "actions");
  const g = (t, f, c = "") => el("button", { type: "button", className: "btn " + c, textContent: t, onclick: f });
  if (current === "person") return box.replaceChildren();
  if (current === "search" && !selecting) return box.replaceChildren(...(v.length ? [g("Select", () => { selecting = true; render(); })] : []));
  const exportButton = g("Export list", () => { $("export").hidden = !$("export").hidden; }, "primary");
  const mode = t => g(t, () => { selecting = !selecting; if (selecting) $("export").hidden = true; render(); }, selecting ? "primary" : "");
  if (!selecting) return box.replaceChildren(...(titlesIn(current).length ? [mode("Select"), ...syncButton(g), exportButton] : []));
  const buttons = [], all = v.length && v.every(f => selected.has(f.id));
  if (isMine(current)) {
    const myIds = titlesIn(current).map(f => f.id);
    if (myIds.length) buttons.push(g("Clear list", () => { if (confirm(`Remove all ${R().all} from your list?`)) { save([], myIds); myIds.forEach(i => selected.delete(i)); render(); } }));
  } else if (v.length) buttons.push(g(all ? `Deselect all (${v.length})` : `Select all shown (${v.length})`, () => {
    v.forEach(f => all ? selected.delete(f.id) : selected.set(f.id, { ...f, kind: kindOf(f) })); save(all ? [] : v.map(f => f.id), all ? v.map(f => f.id) : []); render();
  }));
  box.replaceChildren(...buttons, mode("Done"));
}
const emptyText = () => titlesIn(current).length ? `No ${current === "person" ? "titles" : R().all} match the filters.` : current === "search" ? found.error || (found.loading ? "Searching" : `No ${R().all} match this search.`) : isMine(current) ? "This list is empty. Open one of the other lists, click Select, then click the posters you want." : "This list is empty right now.";
function render() { draw(); showLegend(); showCritics(); cinema.behind(current === "search" ? visibleTitles()[0] : null); }
function draw() {
  document.body.classList.toggle("listing", cinema.listing());
  $("appearance").hidden = $("my-account").hidden = current !== "settings"; ["settings", "programs", "jellyfin", "users"].forEach(i => { $(i).hidden = current !== "settings" || !me.admin; });
  $("search-panel").hidden = current !== "search"; $("filters").classList.toggle("short", current === "search");
  if (current === "settings") {
    $("title").textContent = LISTS.settings.name; $("description").textContent = LISTS.settings.description;
    $("filters").hidden = true; $("actions").replaceChildren(); $("grid").replaceChildren(); $("count").value = data.settings.top; $("count-series").value = data.settings.series_top; $("own-lists").replaceChildren(...data.settings.lists.map(ownList)); renderOrder();
    return renderMenu();
  }
  if (current === "requests") {
    $("title").textContent = LISTS.requests.name; $("description").textContent = LISTS.requests.description; $("filters").hidden = true; $("actions").replaceChildren();
    $("grid").replaceChildren(requests.length ? el("div", { className: "requests" }, ...requests.map(requestRow)) : el("p", { className: "empty glass muted", textContent: me.admin ? "No requests are waiting." : "You have no requests." }));
    return renderMenu();
  }
  if (current === "search") { $("save-search").hidden = !me.admin || selecting; }
  $("library-label").hidden = !libraryKnown();  // only with a connected program
  const v = visibleTitles();
  $("title").textContent = LISTS[current].name; $("description").textContent = !selecting ? LISTS[current].description : isMine(current) ? "Click a poster to remove it from the list. When you are finished, click Done." : "Click a poster to add it to your list or remove it. When you are finished, click Done.";
  if (current === "search") showSearch();
  if (LISTS[current].source) $("description").append(" ", el("a", { href: LISTS[current].source, target: "_blank", rel: "noopener", textContent: "Open source" }));
  $("filters").hidden = !titlesIn(current).length;
  renderMenu(); renderActions(v);
  if (cinema.listing()) { $("grid").replaceChildren(); return cinema.draw(v); }
  $("grid").replaceChildren(...(v.length ? v.map(card) : [el("p", { className: "empty glass muted", textContent: emptyText() })]));
}
function openView(k) {
  if (k !== "person") people = null;
  current = k; if (cinema.on) selecting = false; cinema.forget(); $("filters").reset(); $("export").hidden = true; $("address").value = `${location.origin}/list/${isMine(k) ? me.listKey + "/" : ""}${k}.json`;
  if (k === "settings") { if (me.admin) { showPrograms(); fetchJellyfin(); } showAccounts(); return render(); }
  if (k === "requests") { fetchRequests(); scrollTo(0, 0); return render(); }
  if (k === "search") { selecting = false; scrollTo(0, 0); fillChoices(); return runSearch(); }
  const missingId = R().program === "Sonarr" ? titlesIn(k).filter(f => !f.tvdb).length : 0;
  $("address-label").textContent = `List address for ${R().program}`;
  $("help").textContent = R().help + (isMine(k) ? " This address is only for your list, so do not share it." : "") + (missingId ? ` Left out of the export because they have no TVDB id: ${missingId}.` : "");
  fillGenres(); scrollTo(0, 0); render(); requestAnimationFrame(() => scrollTo(0, 0));
}
function showPerson(list, titles) { people = { list, titles }; LISTS.person = list; keepFound(); openView("person"); }
function fillGenres() {
  const z = [...new Set(titlesIn(current).flatMap(genres))].sort();
  $("genre").replaceChildren(el("option", { value: "", textContent: "all" }), ...z.map(x => el("option", { textContent: x })));
}
/* Search: a person and filters, in any combination. The server finds the titles. */
const ORDERS = { rating: "by rating", votes: "by popularity", year: "newest first", oldest: "oldest first" };
const ROLE_NAMES = { actor: "with", director: "directed by", writer: "written by", producer: "produced by", composer: "music by", cinematographer: "filmed by" };
const FORM_NAMES = { movie: "without TV films", tvMovie: "TV films", tvSeries: "without miniseries", tvMiniSeries: "miniseries" };
const searchField = n => $("search-form").elements[n];
const years = l => l.from && l.to ? (l.from === l.to ? `${l.from}` : `${l.from} to ${l.to}`) : l.from ? `from ${l.from}` : l.to ? `up to ${l.to}` : "";
const describeSearch = l => [l.title && `title “${l.title}”`, l.person && `${ROLE_NAMES[l.person.role] || "with or by"} ${l.person.name}`, l.form && FORM_NAMES[l.form], l.genre, years(l), l.rating && `rating ${oneDecimal(l.rating)} or more`, l.votes && `at least ${l.votes.toLocaleString("en")} votes`,
  (l.shortest || l.longest) && `${l.shortest && l.longest ? `${l.shortest} to ${l.longest}` : l.shortest ? `at least ${l.shortest}` : `up to ${l.longest}`} minutes`, l.language && `in ${l.language}`, l.country && `from ${l.country}`].filter(Boolean).join(", ");
function currentSearch() {
  const v = n => searchField(n).value, n = k => +v(k) || null;
  return { title: v("title").trim(), kind: v("kind"), genre: v("genre"), from: n("from"), to: n("to"), form: v("form"), rating: n("rating"), votes: n("votes"), shortest: n("shortest"), longest: n("longest"), language: v("language"), country: v("country"), sort: v("sort"),
    person: person && { id: person.id, name: person.name, role: v("role") } };
}
// a short name for the list, as long as nobody has typed another one
function suggestedName(s) {
  const y = s.from && s.to === s.from + 9 && !(s.from % 10) ? `${s.from}s` : years(s);
  const parts = [s.title, s.person && s.person.name + (s.person.role && s.person.role !== "actor" ? ` (${s.person.role})` : ""), s.form === "tvMovie" ? "TV films" : s.form === "tvMiniSeries" ? "Miniseries" : "", s.language, s.country, s.genre, y, s.rating && `${s.rating}+`].filter(Boolean);
  while (parts.length > 1 && parts.join(" ").length > 40) parts.pop();
  return (parts.join(" ") || (s.kind === "film" ? "Films" : "Series")).slice(0, 40);
}
const keepFound = () => [...found.titles, ...(people?.titles || [])].forEach(f => all.has(f.id) || all.set(f.id, f));
const options = (e, l, value = e.value) => { e.replaceChildren(...l.map(([value, textContent]) => el("option", { value, textContent }))); e.value = value; if (e.selectedIndex < 0) e.selectedIndex = 0; };
function fillForms() { options(searchField("form"), [["", "all"], ...(searchField("kind").value === "film" ? ["movie", "tvMovie"] : ["tvSeries", "tvMiniSeries"]).map(k => [k, FORM_NAMES[k]])]); }
function fillRoles() {
  const r = searchField("role"), count = k => person.roles[k][searchField("kind").value];
  r.parentElement.hidden = !person;
  options(r, person ? [["", "any role"], ...Object.keys(person.roles).filter(count).map(k => [k, `${k} (${count(k)})`])] : [["", "any role"]]);
}
async function fillChoices() {
  options(searchField("genre"), [["", "all"], ...GENRES.map(z => [z, z])]); fillForms();
  const now = new Date().getFullYear(); options(searchField("decade"), [["", "any"], ...Array.from({ length: Math.floor(now / 10) - 189 }, (_, i) => Math.floor(now / 10) * 10 - i * 10).map(y => [y, `${y}s`])]);
  try {
    const r = await api("choices"); if (!r.ok) return; const d = await r.json();
    for (const [n, l] of [["language", d.languages], ["country", d.countries]]) { options(searchField(n), [["", "any"], ...l.map(x => [x, x])]); searchField(n).disabled = !l.length; }
  } catch {}
}
let searchNumber = 0, personNumber = 0, typing, nameTyped = false;
async function runSearch() {
  const s = currentSearch(), n = ++searchNumber;
  LISTS.search.kind = s.kind; found = { ...found, titles: found.titles.filter(f => f.kind === s.kind), loading: true, error: "" }; render();
  let d;
  try {
    const r = await api("search?q=" + encodeURIComponent(JSON.stringify({ ...s, count: 250 }))); d = await r.json();
    if (!r.ok) throw r.status === 400 ? "Something in this search is not valid. Check the years, minutes and rating." : d.error;
  } catch (e) { d = { titles: [], count: 0, error: typeof e === "string" ? e : "The search did not work, please try again." }; }
  if (n !== searchNumber) return;
  found = d; keepFound(); if (d.play) data.play.ids = [...new Set([...data.play.ids, ...d.play])];
  if (current === "search") render();
}
function showSearch() {
  const s = currentSearch(), t = describeSearch(s);
  $("person-label").hidden = !!person; $("person-chosen").hidden = !person; if (person) $("person-chosen").querySelector("strong").textContent = person.name + (person.born ? ` (born ${person.born})` : "");
  if (!nameTyped) $("search-name").value = suggestedName(s);
  if (!selecting && !found.loading && !found.error) $("description").textContent = `${found.count.toLocaleString("en")} ${found.count === 1 && s.kind === "film" ? "film" : R().all}${t ? ": " + t : ""}.${found.count > found.titles.length ? ` The first ${found.titles.length} are shown.` : ""}`;
  $("search-help").textContent = (person ? "IMDb names only the main people of a title, about ten actors, so small and guest roles are missing. " : "") + (s.language || s.country ? "Languages and countries come from Wikidata and are not known for every title. " : "") + (me.admin ? "A saved list keeps this whole search and gets new titles by itself. Library below only filters what you see." : "");
}
async function searchPeople() {
  const q = $("person-search").value.trim(), n = ++personNumber, say = t => $("person-results").replaceChildren(el("p", { className: "muted", textContent: t }));
  if (q.length < 2) return $("person-results").replaceChildren();
  try {
    const r = await api("people?q=" + encodeURIComponent(q)), d = await r.json();
    if (n !== personNumber) return;
    if (!r.ok) return say(d.error || "The search did not work, please try again.");
    if (!d.length) return say("Nobody was found with this name.");
    $("person-results").replaceChildren(...d.map(p => el("button", { type: "button", className: "person", onclick: () => choosePerson(p) },
      el("strong", { textContent: p.name + (p.born ? ` (born ${p.born})` : "") }), el("span", { className: "muted small", textContent: p.known.join(", ") }), el("span", { className: "muted small", textContent: Object.entries(p.roles).map(([k, c]) => `${k} ${c.film + c.series}`).join(", ") }))));
  } catch { if (n === personNumber) say("The search did not work, please try again."); }
}
/* the titles of a person from the cinema theme, now as a search that can be filtered and saved as a list */
async function searchPerson(id, role) {
  let p;
  try { const r = await api("people?id=" + id); p = r.ok && (await r.json())[0]; } catch {}
  if (!p) return toast("The search did not work, please try again");
  const c = p.roles[role] || Object.values(p.roles)[0];
  $("search-form").reset(); $("search-count").value = 250; nameTyped = false; personNumber++; $("person-results").replaceChildren(); $("person-search").value = "";
  searchField("kind").value = c.film >= c.series ? "film" : "series"; fillForms();
  person = p; fillRoles(); searchField("role").value = p.roles[role] ? role : "";
  searchField("votes").value = "100"; searchField("sort").value = "votes";
  openView("search");
}
function choosePerson(p) {
  personNumber++; person = p; $("person-results").replaceChildren(); $("person-search").value = "";
  if (p) {
    const main = Object.keys(p.roles)[0], c = p.roles[main];
    if (!c[searchField("kind").value]) { searchField("kind").value = c.film ? "film" : "series"; fillForms(); }
    fillRoles(); searchField("role").value = main;
  } else fillRoles();
  runSearch(); $(p ? "search-name" : "person-search").focus({ preventScroll: true });
}
$("person-search").oninput = () => { clearTimeout(typing); typing = setTimeout(searchPeople, 250); };
$("person-chosen").querySelector("button").onclick = () => choosePerson(null);
$("search-form").onsubmit = e => e.preventDefault();
$("search-form").addEventListener("input", e => {
  if (e.target.name === "kind") { fillForms(); fillRoles(); }
  if (e.target.name === "decade") { searchField("from").value = e.target.value; searchField("to").value = e.target.value ? +e.target.value + 9 : ""; }
  if (["from", "to"].includes(e.target.name)) { searchField("decade").value = +searchField("from").value % 10 === 0 && +searchField("to").value === +searchField("from").value + 9 ? searchField("from").value : ""; if (e.target.value && e.target.value.length < 4) return; }
  clearTimeout(runSearch.t); runSearch.t = setTimeout(runSearch, e.target.tagName === "INPUT" ? 400 : 0);
});
$("clear-search").onclick = () => { $("search-form").reset(); $("search-count").value = 250; nameTyped = false; fillForms(); choosePerson(null); };
$("search-name").oninput = () => { nameTyped = !!$("search-name").value; };
$("save-search").onsubmit = async e => {
  e.preventDefault();
  const b = $("save-search").querySelector("button"), p = data.settings;
  b.disabled = true;
  try {
    const d = await send("settings", { ...p, lists: [...p.lists, { ...currentSearch(), name: $("search-name").value, count: +$("search-count").value }] });
    nameTyped = false; $("search-count").value = 250; await load(); openView(d.lists.at(-1).id); toast("The list has been saved");
  } catch (x) { toast(typeof x === "string" ? x : "Not saved, please try again"); }
  b.disabled = false;
};
/* An import list in Radarr or Sonarr, made and removed with one button. */
const listPath = k => `/list/${isMine(k) ? me.listKey + "/" : ""}${k}.json`;
function syncButton(make) {
  const name = R().program, s = syncs[name.toLowerCase()];
  if (!me.admin || !s || s.error) return [];
  return [make(s.lists[listPath(current)] ? `Synced with ${name}` : `Sync with ${name}`, openSync, s.lists[listPath(current)] ? "synced" : "")];
}
async function fetchSyncs() {
  if (!me.admin) return;
  try { const r = await api("sync", { cache: "no-cache" }); if (r.ok) showSyncs(await r.json()); } catch {}
}
function showSyncs(d) { syncs = d; if (LISTS[current].kind && !selecting) renderActions(visibleTitles()); }
async function openSync() {
  const k = current, kind = LISTS[k].kind, name = R().program, id = name.toLowerCase(), d = $("sync"), on = syncs[id].lists[listPath(k)], every = id === "radarr" ? "once a day" : "every 6 hours";
  const status = el("p", { className: "small bad", role: "alert" }), body = el("div", { className: "sync-body" }), btn = (textContent, className, onclick) => el("button", { type: "button", className: "btn " + className, textContent, onclick });
  const submit = async (b, data, done) => {
    b.disabled = true; status.textContent = "";
    try { showSyncs(await send("sync", { list: k, ...data })); d.close(); toast(done); setTimeout(fetchLibrary, 15000); } catch (e) { status.textContent = e; b.disabled = false; }
  };
  d.replaceChildren(el("h2", { id: "sync-title", textContent: `${LISTS[k].name} and ${name}` }), body); d.showModal();
  if (on) {
    const stop = btn("Stop syncing", "", () => submit(stop, { action: "off" }, `${name} no longer reads this list`));
    return body.replaceChildren(el("p", { textContent: `${name} reads this list ${every} and adds new titles by itself.${on.on ? "" : ` The list is turned off in ${name}.`}` }), el("p", { className: "muted small", textContent: `When you stop, everything that is already in ${name} stays there.` }), status, el("div", { className: "buttons" }, btn("Close", "primary", () => d.close()), stop));
  }
  body.replaceChildren(el("p", { className: "muted", textContent: `Asking ${name} for its profiles and folders` }));
  let s;
  try { const r = await api("programs", { cache: "no-cache" }); if (!r.ok) throw 0; s = (await r.json())[id]; if (s.error) throw s.error; } catch (e) { return body.replaceChildren(el("p", { className: "bad", textContent: typeof e === "string" ? e : `${name} could not be reached.` }), btn("Close", "", () => d.close())); }
  await fetchLibrary();
  const titles = titlesIn(k).filter(f => kind === "series" ? f.tvdb : kindOf(f) === "film"), n = titles.filter(f => !libraryState(f)).length, what = n === 1 && kind === "film" ? "film" : WORDS[kind].all;
  const choice = (l, v) => { const e = el("select"); options(e, l, v); return e; }, field = (t, e) => el("label", {}, t, e);
  const profile = choice(s.profiles.map(p => [p.id, p.name]), s.profile), folder = choice(s.folders.map(m => [m, m]), s.folder), search = el("input", { type: "checkbox", checked: s.search }), address = el("input", { type: "text", inputMode: "url", value: location.origin, required: true, spellcheck: false, autocomplete: "off" });
  const effect = el("p"), say = () => { effect.textContent = n ? `${n} ${what} from this list ${n === 1 && kind === "film" ? "is" : "are"} not in ${name} yet. ${name} will add ${n === 1 ? "it" : "all of them"}${search.checked ? " and start downloading" : ", but not search for them right away"}.` : `Everything on this list is already in ${name}.`; }; search.onchange = say; say();
  const start = btn("Start syncing", "primary", () => submit(start, { action: "on", address: address.value, profile: +profile.value, folder: folder.value, search: search.checked }, `${name} now reads this list`));
  body.replaceChildren(effect, el("p", { className: "muted small", textContent: `After that ${name} reads the list ${every} and adds new titles by itself. Titles that leave the list stay in ${name}.` }),
    field("Quality profile", profile), field("Folder", folder), el("label", { className: "check" }, search, el("span", { textContent: "Start searching as soon as a title is added" })), field(`Address of this page, as ${name} sees it`, address), status, el("div", { className: "buttons" }, start, btn("Cancel", "", () => d.close())));
}
$("sync").addEventListener("click", e => { if (e.target === $("sync")) $("sync").close(); });
async function downloadList() {
  let d;
  try { await queue; const r = await fetch($("address").value); if (!r.ok) throw 0; d = await r.json(); } catch { return toast("The download failed"); }
  const url = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }));
  el("a", { href: url, download: `catalogarr-${current}.json` }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
  toast(`Titles downloaded: ${d.length}`);
}
function backdrop() {
  if (cinema.on || backdrop.on) return; // the cinema theme has its own picture
  backdrop.on = true;
  const choice = (data ? [...data.lists.popular.slice(0, 20), ...data.lists.top.slice(0, 30), ...data.lists["series-top"].slice(0, 30)] : ["tt0068646", "tt0468569", "tt1375666", "tt0133093", "tt0816692", "tt0172495", "tt0944947", "tt0903747"].map(id => ({ id }))).sort(() => Math.random() - .5); let i = 0;
  const showNext = () => {
    const s = el("img", { alt: "", src: `https://images.metahub.space/background/medium/${choice[i++ % choice.length].id}/img` });
    s.onload = () => { $("backdrop").append(s); requestAnimationFrame(() => requestAnimationFrame(() => s.classList.add("visible"))); setTimeout(() => [...$("backdrop").children].slice(0, -1).forEach(x => x.remove()), 3000); };
  };
  showNext(); setInterval(() => document.hidden || cinema.on || showNext(), 25000);
}
$("download").onclick = downloadList;
$("copy").onclick = async () => {
  $("address").select();
  try { if (navigator.clipboard) await navigator.clipboard.writeText($("address").value); else if (!document.execCommand("copy")) throw 0; toast("Address copied"); }
  catch { toast("The address is selected, copy it with Ctrl+C"); }
};
$("filters").addEventListener("input", render);
$("filters").addEventListener("submit", e => e.preventDefault());
async function load() {
  const r = await api("titles.json", { cache: "no-cache" }); if (!r.ok) throw r.status;
  data = await r.json(); setMine(data.mine); all.clear(); Object.values(data.lists).flat().forEach(f => all.set(f.id, f)); keepFound();
  const p = data.settings;
  LISTS = { search: { kind: searchField("kind").value, name: "Search", description: "Combine any of these: a title, a person, genre, years, rating, runtime, language, country." } };
  for (const [kind, prefix, count] of [["film", "", p.top], ["series", "series-", p.series_top]]) {
    const o = TEXTS[kind];
    LISTS[prefix + "top"] = { kind, name: "Top " + count, description: o.top, ranked: true };
    p.lists.filter(l => l.kind === kind).forEach(l => { LISTS[l.id] = { kind, name: l.name, description: describeList(l), ranked: !l.sort || l.sort === "rating" }; });
    LISTS[prefix + "popular"] = { kind, name: o.popularName, description: o.popular };
    LISTS[prefix + "upcoming"] = { kind, name: o.upcomingName, description: o.upcoming, upcoming: true };
    LISTS[prefix + "my-list"] = { kind, name: "My list", description: "Your own selection. Other users cannot see it." };
  }
  for (const [k, [name, description, source]] of Object.entries(CRITICS)) if (data.lists[k]) LISTS[k] = { kind: "film", name, description, source, ranked: true };
  if (me.admin || !me.canAdd) LISTS.requests = { name: "Requests", description: me.admin ? "Titles other users are asking for. When you approve one, it goes to Radarr or Sonarr, tagged with the name of the user." : "Titles you have asked for. The administrator approves or declines them." };
  if (people) LISTS.person = people.list;
  LISTS.settings = { name: "Settings", description: me.admin ? "Lists, their order, the connection to Radarr, Sonarr and Jellyfin, and users." : "Your account." };
  return data;
}
function describeList(l) {
  const g = l.from && l.to ? `${l.from} to ${l.to}` : l.from ? `from ${l.from}` : l.to ? `up to ${l.to}` : "";
  if (l.sort) { const t = describeSearch(l); return `Your search${t ? ": " + t : ""}. Ordered ${ORDERS[l.sort]}.`; }
  return `Your top list by IMDb rating${l.genre ? ", genre: " + l.genre : ""}${g ? ", years: " + g : ""}.`;
}
function ownList(l = {}) {
  const field = (name, e) => el("label", {}, name, e), year = (k, v) => el("input", { name: k, type: "number", min: 1900, max: 2100, placeholder: "any", value: v || "" });
  const kind = el("select", { name: "kind", disabled: !!l.id }, el("option", { value: "film", textContent: "films" }), el("option", { value: "series", textContent: "series" }));
  kind.value = l.kind || "film";
  const genre = el("select", { name: "genre" }, el("option", { value: "", textContent: "all" }),
    ...GENRES.map(z => el("option", { value: z, textContent: z })));
  genre.value = l.genre || "";
  // the film ranking has no documentaries
  const syncDocumentary = () => { const o = genre.querySelector("[value=Documentary]"); o.hidden = o.disabled = kind.value === "film" && !l.sort; if (o.disabled && o.selected) genre.value = ""; };
  kind.onchange = syncDocumentary; syncDocumentary();
  const r = el("div", { className: "own-list" }, field("Name", el("input", { name: "name", required: true, maxLength: 40, placeholder: "e.g. Top 100 horror", value: l.name || "" })),
    field("Type", kind), field("Number", el("input", { name: "count", type: "number", min: 1, max: 1000, required: true, value: l.count || 100 })), field("Genre", genre), field("From year", year("from", l.from)), field("To year", year("to", l.to)),
    el("button", { type: "button", className: "btn", textContent: "Remove", onclick: () => r.remove() }));
  r.dataset.id = l.id || "";
  if (l.sort) {
    const sort = el("select", { name: "sort" }, ...Object.entries(ORDERS).map(([value, textContent]) => el("option", { value, textContent }))); sort.value = l.sort;
    r.append(el("p", { className: "muted small", textContent: describeSearch({ ...l, genre: "", from: null, to: null }) || "All titles" }), field("Order", sort));
  }
  return r;
}
$("add-list").onclick = () => { const r = ownList(); $("own-lists").append(r); r.querySelector("input").focus(); };
$("settings").addEventListener("submit", async e => {
  e.preventDefault();
  const lists = [...document.querySelectorAll(".own-list")].map(r => {
    const v = k => r.querySelector(`[name=${k}]`).value;
    return { id: r.dataset.id, name: v("name"), kind: v("kind"), count: +v("count"), genre: v("genre"), from: +v("from") || null, to: +v("to") || null, ...(r.querySelector("[name=sort]") ? { sort: v("sort") } : {}) };
  });
  if (lists.some(l => l.from && l.to && l.from > l.to)) return toast("From year must not be later than To year");
  try {
    await send("settings", { top: +$("count").value, series_top: +$("count-series").value, lists, order: [...document.querySelectorAll("#order li")].map(r => r.dataset.id) });
    await load(); render(); fetchSyncs(); toast("Settings saved");
  } catch (e) { toast(typeof e === "string" ? e : "Not saved, please try again"); }
});
$("themes").onchange = async e => {
  const theme = e.target.value;
  try { await send("theme", { theme }); me.theme = theme; useTheme(); render(); toast("Saved"); } catch (x) { useTheme(); toast(x); }
};
function useTheme() { cinema.use(me.theme !== "classic"); document.querySelector(`#themes [value=${cinema.on ? "cinema" : "classic"}]`).checked = true; if (data) backdrop(); }
$("sign-out").onclick = async () => { try { await send("logout", { x: 1 }); location.reload(); } catch (e) { toast(e); } };
/* Sign-in, or creating the first account at the start. */
function signIn(first) {
  const f = el("form", { className: "glass sign-in" }), [p1, username] = labeled("Username", { ...USERNAME, autocomplete: "username" });
  const [p2, password] = labeled(first ? "Password, at least 10 characters" : "Password", first ? NEW_PASSWORD : { type: "password", autocomplete: "current-password" }), [p3, repeat] = labeled("Repeat the password", NEW_PASSWORD);
  setupForm(f, first ? "Create account" : "Sign in", async () => {
    if (first && password.value !== repeat.value) throw "The passwords are not the same.";
    await send(first ? "setup" : "login", { name: username.value, password: password.value }); location.reload();
  }, el("div", { className: "brand" }, el("img", { src: "logo.svg", alt: "" }), "CatalogARR"), el("h1", { textContent: first ? "Create the first account" : "Sign in" }),
  ...(first ? [el("p", { className: "muted small", textContent: "This account manages the settings and the other users." })] : []), p1, p2, ...(first ? [p3] : []));
  $("sign-in").replaceChildren(f); $("sign-in").hidden = false; username.focus(); backdrop();
}
// on the first run the lists fill up in steps, so the page asks again until they are complete
function showUpdated(d) {
  clearTimeout(refill);
  if (d.partial) { $("updated").textContent = "Descriptions and links are still being downloaded. This page updates by itself."; refill = setTimeout(() => load().then(n => { showUpdated(n); if (!selecting && !["settings", "requests"].includes(current)) render(); else renderMenu(); }).catch(() => showUpdated(d)), 15000); return; }
  $("updated").textContent = "Updated " + new Date(d.refreshed).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) + (d.errors.length ? ". Some sources did not respond, so the last saved list is shown." : "");
}
let refill;
const start = () => load().then(d => {
  showUpdated(d);
  openView(menuOrder()[0][0]); backdrop(); fetchRequests().then(fetchLibrary); fetchSyncs();
  if (LISTS.requests) setInterval(() => document.hidden || fetchRequests(), 60000);
}).catch(e => {
  $("filters").hidden = true;
  if (e === 503) { $("title").textContent = "Downloading the lists"; $("description").textContent = "The first films appear in about a minute. This page opens them by itself."; refill = setTimeout(start, 5000); return; }
  $("title").textContent = "The lists did not load"; $("description").textContent = "Refresh the page in a few minutes.";
});
fetch("session", { cache: "no-cache" }).then(r => { if (!r.ok) throw 0; return r.json(); }).then(s => {
  if (!s.user) return signIn(s.setup);
  me = s.user; $("who").querySelector("span").textContent = me.name; useTheme(); document.querySelector(".frame").hidden = false;
  return start();
}).catch(() => { $("sign-in").hidden = false; $("sign-in").replaceChildren(el("p", { className: "glass sign-in", textContent: "The page did not load. Refresh it in a few minutes." })); });
