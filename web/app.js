"use strict";
const $ = id => document.getElementById(id);
const OPISI = {
  film: { top: "The highest rated films, ranked by official IMDb ratings and number of votes.", popularniNaziv: "Popular", popularni: "Films people are watching and searching for most on IMDb right now.",
    uskoroNaziv: "Coming to cinemas", uskoro: "Films that are not out yet, ordered by release date." },
  serija: { top: "The highest rated series and miniseries, ranked by official IMDb ratings and number of votes.", popularniNaziv: "Popular", popularni: "Series people are watching and searching for most right now.",
    uskoroNaziv: "Coming to TV", uskoro: "New series and new seasons, ordered by premiere date." },
};
const KRITICARI = {
  "sight-and-sound": ["Sight and Sound", "The greatest films of all time, voted by 1639 critics in 2022. Shared positions mean the same number of votes.", "https://www.bfi.org.uk/sight-and-sound/greatest-films-all-time"],
  metacritic: ["Metacritic", "Films with the highest average critic score. As of 24 December 2026.", "https://www.metacritic.com/browse/movie/"],
  "rotten-tomatoes": ["Rotten Tomatoes", "Their editors' selection, based on critic and audience scores. As of 24 December 2026.", "https://editorial.rottentomatoes.com/guide/best-movies-of-all-time/"],
  afi: ["AFI", "The hundred greatest American films according to the American Film Institute, from 2007. The list is taken from Wikipedia.", "https://en.wikipedia.org/wiki/AFI%27s_100_Years...100_Movies_(10th_Anniversary_Edition)"],
};
const RIJECI = {
  film: { sve: "films", program: "Radarr", uputa: "In Radarr: Settings, Lists, then StevenLu Custom (not Custom Lists). Radarr then reads the list from this address on its own." },
  serija: { sve: "series", program: "Sonarr", uputa: "In Sonarr: Settings, Import Lists, then Custom List. Sonarr then reads the list from this address on its own." },
};
const ZANROVI = ["Action", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary", "Drama", "Family", "Fantasy", "Film-Noir", "History", "Horror", "Music", "Musical", "Mystery", "Romance", "Sci-Fi", "Sport", "Thriller", "War", "Western"];
// u adresi za izvoz stoje engleska imena; ista tablica je u web.py
const ADRESA = { popularni: "popular", uskoro: "upcoming", moja: "my-list", "serije-top": "series-top", "serije-popularni": "series-popular", "serije-uskoro": "series-upcoming", "serije-moja": "series-my-list" };
// stanje iz Radarra i Sonarra: gumb ili oznaka na kartici
const STANJA = { have: "In library", partial: "Partly in library" };
let zbirka = {}, zahtjevi = [];
let ja = null; // prijavljeni korisnik
let LISTE = {}, podaci, lista = "top", biram = false, odabrani = new Map(), svi = new Map();

const el = (t, svojstva = {}, ...djeca) => { const e = Object.assign(document.createElement(t), svojstva); e.append(...djeca); return e; };
const broj = n => n.toLocaleString("en", { minimumFractionDigits: 1 });
const zanrovi = f => [...new Set((f.zanrovi || []).map(z => z === "Science Fiction" ? "Sci-Fi" : z))];
const jeMoja = k => k === "moja" || k === "serije-moja";
const vrstaOd = f => f.vrsta || LISTE[lista].vrsta; // na listama kritičara ima i pokoja serija
const R = () => RIJECI[LISTE[lista].vrsta];
const filmovi = k => jeMoja(k) ? [...odabrani].filter(([, f]) => (f.vrsta || "film") === LISTE[k].vrsta).map(([id, f]) => svi.get(id) || f) : podaci.liste[k];
const postavi = l => { odabrani = new Map(l.map(f => [f.id, f])); };
// istekla prijava: ponovno učitana stranica pokazuje obrazac za prijavu
const zahtjev = async (put, o) => { const r = await fetch(put, o); if (r.status === 401 && ja) location.reload(); return r; };
async function posalji(put, d) {
  let r, o;
  try { r = await zahtjev(put, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) }); o = await r.json(); } catch { throw "The server did not respond, please try again"; }
  if (!r.ok) throw o.error || "Not saved, please try again";
  return o;
}
let red = Promise.resolve();
// promjene idu jedna za drugom; ako spremanje ne uspije, vraća se ono što je stvarno spremljeno
function spremi(dodaj, makni) {
  red = red.then(async () => {
    await posalji("moja", { dodaj, makni });
  }).catch(async () => {
    poruka("The change was not saved, please try again");
    try { postavi((await (await zahtjev("filmovi.json")).json()).moja); prikazi(); } catch {}
  });
}
function poruka(t) { $("poruka").textContent = t; $("poruka").classList.add("vidi"); clearTimeout(poruka.t); poruka.t = setTimeout(() => $("poruka").classList.remove("vidi"), 2600); }

function vidljivi() {
  const t = $("trazi").value.trim().toLowerCase(), z = $("zanr").value, od = +$("od").value || 0, o = +$("ocjena").value;
  return filmovi(lista).filter(f => f.naslov.toLowerCase().includes(t) && (!z || zanrovi(f).includes(z)) && (f.godina || 9999) >= od && (!o || (f.ocjena || 0) >= o));
}
// Liste po odjeljcima izbornika, spremljenim redoslijedom; ona koje u njemu nema ide iza svoje uobičajene prethodnice.
function poredak() {
  const spremljeno = podaci.postavke.redoslijed;
  return [k => LISTE[k].vrsta === "film" && !KRITICARI[k], k => LISTE[k].vrsta === "serija", k => KRITICARI[k]].map(pripada => {
    const uobicajeno = Object.keys(LISTE).filter(pripada), l = spremljeno.filter(k => uobicajeno.includes(k));
    uobicajeno.forEach((k, i) => { if (!l.includes(k)) l.splice(i ? l.indexOf(uobicajeno[i - 1]) + 1 : 0, 0, k); });
    return l;
  });
}
function poredakPostavke() {
  $("poredak").replaceChildren(...poredak().map((l, i) => {
    const redovi = el("ol");
    const osvjezi = () => [...redovi.children].forEach((r, n, svi) => { const [g, d] = r.querySelectorAll("button"); g.disabled = !n; d.disabled = n === svi.length - 1; });
    const pomak = (r, naziv, gore) => {
      const b = el("button", { type: "button", className: "gumb strelica", ariaLabel: `Move ${naziv} ${gore ? "up" : "down"}`, textContent: gore ? "↑" : "↓", onclick: () => {
        if (gore) r.previousElementSibling?.before(r); else r.nextElementSibling?.after(r);
        osvjezi(); (b.disabled ? r.querySelector("button:enabled") : b)?.focus();
      } });
      return b;
    };
    redovi.append(...l.map(k => { const r = el("li"); r.dataset.id = k; r.append(el("span", { textContent: LISTE[k].naziv }), pomak(r, LISTE[k].naziv, true), pomak(r, LISTE[k].naziv, false)); return r; }));
    osvjezi();
    return el("section", {}, el("h3", { textContent: ["Films", "Series", "Critics"][i] }), redovi);
  }));
}
function izbornik() {
  const gumb = k => {
    const b = el("button", { type: "button", onclick: () => otvori(k) }, LISTE[k].naziv, ...(k === "postavke" ? [] : [el("span", { textContent: k === "zahtjevi" ? zahtjevi.length : filmovi(k).length })]));
    if (k === lista) b.setAttribute("aria-current", "page");
    return b;
  };
  const [filmske, serijske, kriticari] = poredak().map(l => l.map(gumb));
  $("izbor").replaceChildren(el("section", {}, el("h2", { textContent: "Films" }), ...filmske), el("section", {}, el("h2", { textContent: "Series" }), ...serijske), el("section", {}, el("h2", { textContent: "Critics" }), ...kriticari), el("section", {}, ...(LISTE.zahtjevi ? [gumb("zahtjevi")] : []), gumb("postavke")));
}
const plakat = f => f.plakat || `https://images.metahub.space/poster/medium/${f.id}/img`;
const dan = d => new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
function veze(f) {
  const tvdb = f.tvdb ? `dereferrer/${vrstaOd(f) === "serija" ? "series" : "movie"}/${f.tvdb}` : `search?query=${encodeURIComponent(f.naslov)}`;
  const t = encodeURIComponent(f.naslov);
  return [["IMDb", "imdb", `https://www.imdb.com/title/${f.id}/`], ["TVDB", "tvdb", `https://thetvdb.com/${tvdb}`],
    ["Metacritic", "metacritic", `https://www.metacritic.com/${f.mc || `search/${t}`}/`], ["Rotten Tomatoes", "rotten-tomatoes", `https://www.rottentomatoes.com/${f.rt || `search?search=${t}`}`],
  ].map(([naziv, znak, href]) => el("a", { href, target: "_blank", rel: "noopener", className: "znak-veze", title: naziv, ariaLabel: `${naziv}: ${f.naslov}` }, el("img", { src: `${znak}.svg`, alt: "" })));
}
function sezone(m) {
  const sad = new Date().toISOString(), v = (m.videos || []).filter(e => e.season > 0 && e.released);
  const bilo = v.filter(e => e.released <= sad), iduca = v.filter(e => e.released > sad).sort((a, b) => a.released < b.released ? -1 : 1)[0];
  return [["Status", { Ended: "ended", Continuing: "still running" }[m.status]],
    ["Released so far", bilo.length && `seasons: ${new Set(bilo.map(e => e.season)).size}, episodes: ${bilo.length}`],
    ["Next episode", iduca && `${new Date(iduca.released).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}, season ${iduca.season}, episode ${iduca.episode || iduca.number}`]];
}
const podaciZa = async f => {
  const r = await fetch(`https://v3-cinemeta.strem.io/meta/${vrstaOd(f) === "serija" ? "series" : "movie"}/${f.id}.json`); if (!r.ok) throw 0;
  const m = (await r.json()).meta; if (!m) throw 0;
  return m;
};
const programZa = f => vrstaOd(f) === "serija" ? "sonarr" : "radarr";
function gumbDodaj(f) {
  const p = programZa(f), naziv = p === "sonarr" ? "Sonarr" : "Radarr";
  if (!zbirka[p] || zbirka[p].error) return [];
  const s = zbirka[p].titles[f.id] || (f.tvdb && p === "sonarr" && zbirka[p].titles[f.tvdb]);
  if (s) return [el("span", { className: "stanje " + s, textContent: STANJA[s] || `In ${naziv}` })];
  if (!ja.canAdd) return zatrazi(f);
  const b = el("button", { type: "button", className: "u-program", textContent: `Add to ${naziv}`, ariaLabel: `Add to ${naziv}: ${f.naslov}`, onclick: async () => {
    b.disabled = true; b.textContent = "Adding";
    try {
      const d = await posalji("add", { id: f.id });
      zbirka[p].titles[f.id] = d.state; poruka(`${f.naslov} is in ${naziv}`); osvjeziGumb(f); dohvatiZahtjeve();
    } catch (e) { b.disabled = false; b.textContent = `Add to ${naziv}`; poruka(e); }
  } });
  return [b];
}
const osvjeziGumb = f => document.querySelectorAll(`[data-dodaj="${f.id}"]`).forEach(m => m.replaceChildren(...gumbDodaj(f)));
/* Korisnik bez prava dodavanja šalje zahtjev administratoru. */
function zatrazi(f) {
  const z = zahtjevi.find(z => z.title.id === f.id);
  if (z?.state === "waiting") return [el("span", { className: "stanje", textContent: "Requested" })];
  const naziv = z ? "Declined, ask again" : "Request", b = el("button", { type: "button", className: "u-program", textContent: naziv, ariaLabel: `${naziv}: ${f.naslov}`, onclick: async () => {
    b.disabled = true;
    try { postaviZahtjeve(await posalji("requests", { action: "send", id: f.id })); poruka("The request has been sent"); osvjeziGumb(f); } catch (e) { b.disabled = false; poruka(e); }
  } });
  return [b];
}
function postaviZahtjeve(l) {
  if (JSON.stringify(l) === JSON.stringify(zahtjevi)) return;
  zahtjevi = l; lista === "zahtjevi" ? prikazi() : izbornik();
}
async function dohvatiZahtjeve() { try { const r = await zahtjev("requests", { cache: "no-cache" }); if (r.ok) postaviZahtjeve(await r.json()); } catch {} }
function redZahtjeva(z) {
  const f = z.title, naziv = programZa(f) === "sonarr" ? "Sonarr" : "Radarr";
  const gumb = (textContent, action, poslije, glavni) => { const b = el("button", { type: "button", className: "gumb" + (glavni ? " glavni" : ""), textContent, ariaLabel: `${textContent}: ${f.naslov}`, onclick: async () => {
    const svi = b.parentElement.querySelectorAll("button"); svi.forEach(x => { x.disabled = true; });
    try { const l = await posalji("requests", { action, id: f.id }); poruka(poslije); if (action === "approve") await dohvatiZbirku(); postaviZahtjeve(l); } catch (e) { svi.forEach(x => { x.disabled = false; }); poruka(e); }
  } }); return b; };
  return el("div", { className: "zahtjev staklo" }, el("img", { src: plakat(f), alt: "", loading: "lazy" }),
    el("div", {}, el("button", { type: "button", className: "naslov-zahtjeva", textContent: f.naslov + (f.godina ? ` (${f.godina})` : ""), onclick: () => detalji(f) }),
      el("p", { className: "tiho malo", textContent: ja.admin ? `${vrstaOd(f) === "serija" ? "Series" : "Film"}, requested by ${z.users.join(", ")}` : z.state === "waiting" ? "Waiting for approval" : "Declined" })),
    el("div", { className: "gumbi" }, ...(ja.admin ? [gumb("Approve", "approve", `${f.naslov} is in ${naziv}`, true), gumb("Decline", "decline", "The request has been declined")]
      : [gumb(z.state === "waiting" ? "Cancel request" : "Remove", "cancel", "The request has been removed")])));
}
const mjestoDodaj = f => { const m = el("div", { className: "dodavanje" }, ...gumbDodaj(f)); m.dataset.dodaj = f.id; return m; };
async function dohvatiZbirku() {
  try { const r = await zahtjev("library", { cache: "no-cache" }); if (!r.ok) throw 0; zbirka = await r.json(); } catch { return; }
  document.querySelectorAll("[data-dodaj]").forEach(m => { const f = svi.get(m.dataset.dodaj) || odabrani.get(m.dataset.dodaj); if (f) m.replaceChildren(...gumbDodaj(f)); });
  const g = Object.values(zbirka).find(z => z.error); if (g) poruka(g.error);
}
function program(ime, s) {
  const naziv = ime === "sonarr" ? "Sonarr" : "Radarr", polje = (t, e) => el("label", {}, t, e);
  const url = el("input", { type: "text", inputMode: "url", placeholder: `http://192.0.2.10:${ime === "sonarr" ? 8989 : 7878}`, value: s.url || "", required: true, autocomplete: "off", spellcheck: false });
  const kljuc = el("input", { type: "password", autocomplete: "new-password", placeholder: s.url ? "saved" : "" });
  const izbor = (l, v) => { const e = el("select", {}, ...l.map(([value, textContent]) => el("option", { value, textContent }))); e.value = v; return e; };
  const profil = s.profiles && izbor(s.profiles.map(p => [p.id, p.name]), s.profile), mapa = s.folders && izbor(s.folders.map(m => [m, m]), s.folder);
  const trazi = el("input", { type: "checkbox", checked: s.search !== false });
  const stanje = el("p", { className: "malo " + (s.error ? "lose" : s.version ? "dobro" : "tiho"), role: "status", textContent: s.error || (s.version ? `Connected, version ${s.version}` : "Not connected") });
  const gumb = el("button", { className: "gumb glavni", textContent: s.url ? "Save" : "Connect" });
  const salji = async d => {
    gumb.disabled = true; stanje.className = "malo tiho"; stanje.textContent = "Checking";
    try {
      const o = await posalji("programs", { program: ime, ...d });
      o.url && poruka(`${naziv} is connected`); novi.replaceWith(program(ime, o)); dohvatiZbirku();
    } catch (e) { gumb.disabled = false; stanje.className = "malo lose"; stanje.textContent = e; }
  };
  const novi = el("form", { className: "program", onsubmit: e => { e.preventDefault(); salji({ url: url.value, key: kljuc.value, ...(profil ? { profile: +profil.value, folder: mapa.value } : {}), search: trazi.checked }); } },
    el("h3", { textContent: naziv }), polje("Address", url), polje("API key", kljuc), ...(profil ? [polje("Quality profile", profil), polje("Folder", mapa)] : []),
    el("label", { className: "kvacica" }, trazi, "Start searching as soon as a title is added"), stanje,
    el("div", { className: "gumbi" }, gumb, ...(s.url ? [el("button", { type: "button", className: "gumb", textContent: "Disconnect", onclick: () => { if (confirm(`Disconnect ${naziv}? The saved API key will be deleted.`)) salji({ url: "" }); } })] : [])));
  return novi;
}
const unos = (naziv, svojstva) => { const i = el("input", { required: true, ...svojstva }); return [el("label", {}, naziv, i), i]; };
const NOVA = { type: "password", autocomplete: "new-password", minLength: 10, maxLength: 200 };
const IME = { type: "text", autocapitalize: "none", spellcheck: false, maxLength: 32 };
/* Obrazac koji šalje podatke i grešku pokaže u sebi. */
function obrazac(forma, gumb, posao, ...djeca) {
  const greska = el("p", { className: "malo lose", role: "alert" }), b = el("button", { className: "gumb glavni", textContent: gumb });
  forma.replaceChildren(...djeca, greska, b);
  forma.onsubmit = async e => { e.preventDefault(); greska.textContent = ""; b.disabled = true; try { await posao(); } catch (x) { greska.textContent = x; } b.disabled = false; };
}
function korisnik(k) {
  const r = el("div", { className: "korisnik" }, el("strong", { textContent: k.name }));
  if (k.admin) { r.append(el("span", { className: "tiho malo", textContent: "Administrator" })); return r; }
  const naredba = (action, d) => posalji("users", { action, id: k.id, ...d });
  const smije = el("input", { type: "checkbox", checked: k.canAdd, onchange: async () => { try { await naredba("rights", { canAdd: smije.checked }); poruka("Saved"); } catch (e) { smije.checked = !smije.checked; poruka(e); } } });
  const f = el("form", { hidden: true, className: "nova-lozinka" }), [polje, i] = unos(`New password for ${k.name}`, NOVA);
  obrazac(f, "Save password", async () => { await naredba("password", { password: i.value }); i.value = ""; f.hidden = true; poruka("The password has been changed"); }, polje);
  r.append(el("label", { className: "kvacica" }, smije, "Can add titles without approval"),
    el("button", { type: "button", className: "gumb", textContent: "New password", onclick: () => { f.hidden = !f.hidden; if (!f.hidden) i.focus(); } }),
    el("button", { type: "button", className: "gumb", textContent: "Remove", ariaLabel: `Remove ${k.name}`, onclick: async () => { if (confirm(`Remove ${k.name}? Their list will be deleted.`)) try { popisKorisnika(await naredba("remove")); } catch (e) { poruka(e); } } }), f);
  return r;
}
const popisKorisnika = l => $("popis-korisnika").replaceChildren(...l.map(korisnik));
async function prikaziRacune() {
  const [p1, stara] = unos("Current password", { type: "password", autocomplete: "current-password" }), [p2, nova] = unos("New password, at least 10 characters", NOVA);
  obrazac($("lozinka"), "Change password", async () => { await posalji("password", { old: stara.value, new: nova.value }); $("lozinka").reset(); poruka("The password has been changed"); }, p1, p2);
  if (!ja.admin) return;
  const [p3, ime] = unos("Username", { ...IME, autocomplete: "off" }), [p4, loz] = unos("Password, at least 10 characters", NOVA), smije = el("input", { type: "checkbox" });
  obrazac($("novi-korisnik"), "Add user", async () => { popisKorisnika(await posalji("users", { action: "add", name: ime.value, password: loz.value, canAdd: smije.checked })); poruka(`${ime.value} has been added`); $("novi-korisnik").reset(); },
    el("h3", { textContent: "Add a user" }), p3, p4, el("label", { className: "kvacica" }, smije, "Can add titles without approval"));
  try { const r = await zahtjev("users", { cache: "no-cache" }); if (!r.ok) throw 0; popisKorisnika(await r.json()); } catch { $("popis-korisnika").replaceChildren(el("p", { className: "lose", textContent: "The users could not be loaded. Refresh the page." })); }
}
async function prikaziPrograme() {
  $("veze-programa").replaceChildren(el("p", { className: "tiho", textContent: "Checking the connection" }));
  try { const r = await zahtjev("programs", { cache: "no-cache" }); if (!r.ok) throw 0; $("veze-programa").replaceChildren(...Object.entries(await r.json()).map(([k, s]) => program(k, s))); }
  catch { $("veze-programa").replaceChildren(el("p", { className: "lose", textContent: "The connection could not be checked. Refresh the page." })); }
}
const natpis = () => [el("img", { src: "youtube.svg", alt: "" }), el("span", { textContent: "Watch trailer" })];
async function najava(f) {
  const d = $("video"), okvir = el("div", { className: "platno" }, el("p", { textContent: "Loading the trailer" }));
  const trazi = `https://www.youtube.com/results?search_query=${encodeURIComponent(`${f.naslov} ${f.godina || ""} trailer`)}`;
  const veza = el("a", { className: "najava", href: trazi, target: "_blank", rel: "noopener" }, el("img", { src: "youtube.svg", alt: "" }), el("span", { textContent: "Open on YouTube" }));
  d.replaceChildren(el("div", { className: "traka" }, el("h2", { id: "video-naslov", textContent: f.naslov }), el("div", { className: "veze" }, veza, el("button", { type: "button", textContent: "Close", onclick: () => d.close() }))), okvir);
  d.showModal();
  const poruka = t => okvir.replaceChildren(el("p", { textContent: t }));
  const ids = await podaciZa(f).then(m => (m.trailerStreams || []).map(t => t.ytId).filter(Boolean)).catch(() => []);
  if (!okvir.isConnected || !d.open) return;
  const pusti = n => {
    if (!ids.length) return poruka("There is no trailer for this title. The button above opens a YouTube search.");
    veza.href = `https://www.youtube.com/watch?v=${encodeURIComponent(ids[n] || ids[0])}`;
    if (n >= ids.length) return poruka("This trailer cannot be played here. Open it on YouTube with the button above.");
    const v = el("iframe", { title: `Trailer: ${f.naslov}`, allow: "autoplay; encrypted-media; fullscreen; picture-in-picture", allowFullscreen: true, referrerPolicy: "strict-origin-when-cross-origin",
      src: `https://www.youtube-nocookie.com/embed/${encodeURIComponent(ids[n])}?autoplay=1&rel=0&enablejsapi=1&origin=${encodeURIComponent(location.origin)}` });
    v.onload = () => v.contentWindow.postMessage('{"event":"listening","id":1}', "https://www.youtube-nocookie.com");
    // YouTube javlja grešku kad je najava uklonjena ili je vlasnik ne da ugraditi; tada ide sljedeća
    naGresku = e => { if (e.source === v.contentWindow && e.origin === "https://www.youtube-nocookie.com" && /"event":"onError"/.test(e.data)) pusti(n + 1); };
    okvir.replaceChildren(v);
  };
  pusti(0);
}
let naGresku = null;
addEventListener("message", e => naGresku?.(e));
$("video").addEventListener("click", e => { if (e.target === $("video")) $("video").close(); });
$("video").addEventListener("close", () => { if (!$("video").open) { naGresku = null; $("video").replaceChildren(); } });
async function detalji(f) {
  const d = $("detalji"), serija = vrstaOd(f) === "serija", podaci = el("dl"), opis = el("p", { textContent: f.opis || "" }), mjesto = el("span");
  const popuni = redovi => podaci.replaceChildren(...redovi.filter(([, v]) => v).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { textContent: v })]));
  const osnovno = m => [["Rating", f.ocjena && `★ ${broj(f.ocjena)}${f.glasovi ? ` (${f.glasovi.toLocaleString("en")} votes)` : ""}`],
    ["Genre", zanrovi(m.genres ? { zanrovi: m.genres } : f).join(", ")], [serija ? "First episode" : "Released", (m.released || (!serija && f.izlazak)) && dan(m.released || f.izlazak)], ["Runtime", (m.runtime || f.trajanje || "").replace(/^(\d+) ?min$/, "$1 minutes")]];
  popuni(osnovno({}));
  const kadar = el("div", { className: "kadar" }, el("img", { alt: "", src: `https://images.metahub.space/background/medium/${f.id}/img`, onerror() { this.remove(); } }));
  const slika = el("img", { className: "mali", alt: "", src: plakat(f), onerror() { this.remove(); } });
  const stanje = el("p", { className: "tiho malo", textContent: "Loading details" });
  d.replaceChildren(el("button", { type: "button", className: "zatvori", textContent: "Close", onclick: () => d.close() }), kadar,
    el("div", { className: "sadrzaj" }, slika, el("div", { className: "tekst" }, el("h2", { id: "detalji-naslov", textContent: f.naslov + (f.godina ? ` (${f.godina})` : "") }), opis, podaci, stanje, el("div", { className: "veze" }, mjesto, ...veze(f), mjestoDodaj(f)))));
  d.dataset.id = f.id; d.showModal(); d.scrollTop = 0;
  try {
    const m = await podaciZa(f);
    if (d.dataset.id !== f.id) return;
    opis.textContent = m.description || f.opis || "No description."; stanje.remove();
    const popis = x => [x || []].flat().join(", ");
    popuni([...osnovno(m), ...(serija ? sezone(m) : []), ["Director", popis(m.director)], ["Writer", popis(m.writer)], ["Cast", popis(m.cast)], ["Country", m.country], ["Awards", m.awards]]);
    if (m.trailerStreams?.length) mjesto.replaceWith(el("button", { type: "button", className: "najava", onclick: () => najava(f) }, ...natpis()));
  } catch { stanje.textContent = "More details are not available right now."; }
}
$("detalji").addEventListener("click", e => { if (e.target === $("detalji")) $("detalji").close(); });
function kartica(f) {
  const slika = el("img", { alt: "", loading: "lazy", src: plakat(f), onerror() { this.remove(); } });
  const kvaka = el("span", { className: "kvaka", innerHTML: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3 8.5l3.4 3.4L13 4.8"/></svg>' });
  // pregled: plakat otvara detalje; biranje: plakat dodaje na listu ili miče s nje
  const b = el("button", { type: "button", className: "plakat", onclick: () => detalji(f) }, el("span", { className: "bez", textContent: f.naslov }), slika);
  if (f.opis) b.append(el("span", { className: "opis" }, el("span", { textContent: f.opis })));
  if (LISTE[lista].rang) b.append(el("span", { className: "mjesto", textContent: f.mjesto || podaci.liste[lista].indexOf(f) + 1 }));
  if (biram || (odabrani.has(f.id) && !jeMoja(lista))) b.append(kvaka);
  b.setAttribute("aria-label", biram ? f.naslov : f.naslov + (odabrani.has(f.id) ? ", on your list" : ""));
  if (biram) {
    b.setAttribute("aria-pressed", odabrani.has(f.id));
    b.onclick = () => {
      if (odabrani.delete(f.id)) spremi([], [f.id]); else { odabrani.set(f.id, { ...f, vrsta: vrstaOd(f) }); spremi([f.id], []); }
      b.setAttribute("aria-pressed", odabrani.has(f.id));
      izbornik(); if (jeMoja(lista)) prikazi(); else radnje(vidljivi());
    };
  } else if (odabrani.has(f.id)) kvaka.classList.add("na-listi");
  const datum = f.izlazak ? dan(f.izlazak) : "";
  const podatak = el("div", { className: "podaci" }, el("span", { textContent: LISTE[lista].uskoro ? datum || `${f.godina || ""} (no date)` : f.godina || "" }));
  if (f.ocjena) podatak.append(el("b", { textContent: "★ " + broj(f.ocjena) }));
  return el("article", { className: "film" }, b, el("h2", { textContent: f.naslov }),
    podatak, el("div", { className: "tiho malo", textContent: (f.sezona > 1 ? `Season ${f.sezona}, ` : f.sezona ? "New series, " : "") + zanrovi(f).slice(0, 2).join(", ") }),
    el("div", { className: "veze" }, el("button", { type: "button", className: "najava", ariaLabel: `Watch trailer: ${f.naslov}`, onclick: () => najava(f) }, ...natpis()), mjestoDodaj(f), ...veze(f)));
}
function radnje(v) {
  const g = (t, f, c = "") => el("button", { type: "button", className: "gumb " + c, textContent: t, onclick: f });
  const izvoz = g("Export list", () => { $("izvoz").hidden = !$("izvoz").hidden; }, "glavni");
  const nacin = t => g(t, () => { biram = !biram; if (biram) $("izvoz").hidden = true; prikazi(); }, biram ? "glavni" : "");
  if (!biram) return $("radnje").replaceChildren(...(filmovi(lista).length ? [nacin("Select"), izvoz] : []));
  const gumbi = [], sve = v.length && v.every(f => odabrani.has(f.id));
  if (jeMoja(lista)) {
    const moji = filmovi(lista).map(f => f.id);
    if (moji.length) gumbi.push(g("Clear list", () => { if (confirm(`Remove all ${R().sve} from your list?`)) { spremi([], moji); moji.forEach(i => odabrani.delete(i)); prikazi(); } }));
  } else if (v.length) gumbi.push(g(sve ? `Deselect all (${v.length})` : `Select all shown (${v.length})`, () => {
    v.forEach(f => sve ? odabrani.delete(f.id) : odabrani.set(f.id, { ...f, vrsta: vrstaOd(f) })); spremi(sve ? [] : v.map(f => f.id), sve ? v.map(f => f.id) : []); prikazi();
  }));
  $("radnje").replaceChildren(...gumbi, nacin("Done"));
}
function prikazi() {
  $("racun").hidden = lista !== "postavke"; ["postavke", "programi", "korisnici"].forEach(i => { $(i).hidden = lista !== "postavke" || !ja.admin; });
  if (lista === "postavke") {
    $("naslov").textContent = LISTE.postavke.naziv; $("opis").textContent = LISTE.postavke.opis;
    $("filteri").hidden = true; $("radnje").replaceChildren(); $("mreza").replaceChildren(); $("broj").value = podaci.postavke.top; $("broj-serija").value = podaci.postavke.serije_top; $("vlastite").replaceChildren(...podaci.postavke.liste.map(vlastita)); poredakPostavke();
    return izbornik();
  }
  if (lista === "zahtjevi") {
    $("naslov").textContent = LISTE.zahtjevi.naziv; $("opis").textContent = LISTE.zahtjevi.opis; $("filteri").hidden = true; $("radnje").replaceChildren();
    $("mreza").replaceChildren(zahtjevi.length ? el("div", { className: "zahtjevi" }, ...zahtjevi.map(redZahtjeva)) : el("p", { className: "prazno staklo tiho", textContent: ja.admin ? "No requests are waiting." : "You have no requests." }));
    return izbornik();
  }
  const v = vidljivi();
  $("naslov").textContent = LISTE[lista].naziv; $("opis").textContent = !biram ? LISTE[lista].opis : jeMoja(lista) ? "Click a poster to remove it from the list. When you are finished, click Done." : "Click a poster to add it to your list or remove it. When you are finished, click Done.";
  if (LISTE[lista].izvor) $("opis").append(" ", el("a", { href: LISTE[lista].izvor, target: "_blank", rel: "noopener", textContent: "Open source" }));
  $("filteri").hidden = !filmovi(lista).length;
  izbornik(); radnje(v);
  $("mreza").replaceChildren(...(v.length ? v.map(kartica) : [el("p", { className: "prazno staklo tiho", textContent:
    filmovi(lista).length ? `No ${R().sve} match the filters.` : jeMoja(lista) ? "This list is empty. Open one of the other lists, click Select, then click the posters you want." : "This list is empty right now." })]));
}
function otvori(k) {
  lista = k; $("filteri").reset(); $("izvoz").hidden = true; $("adresa").value = `${location.origin}/list/${jeMoja(k) ? ja.listKey + "/" : ""}${ADRESA[k] || k}.json`;
  if (k === "postavke") { if (ja.admin) prikaziPrograme(); prikaziRacune(); return prikazi(); }
  if (k === "zahtjevi") { dohvatiZahtjeve(); scrollTo(0, 0); return prikazi(); }
  const bezOznake = R().program === "Sonarr" ? filmovi(k).filter(f => !f.tvdb).length : 0;
  $("adresa-naziv").textContent = `List address for ${R().program}`;
  $("uputa").textContent = R().uputa + (jeMoja(k) ? " This address is only for your list, so do not share it." : "") + (bezOznake ? ` Left out of the export because they have no TVDB id: ${bezOznake}.` : "");
  const z = [...new Set(filmovi(k).flatMap(zanrovi))].sort();
  $("zanr").replaceChildren(el("option", { value: "", textContent: "all" }), ...z.map(x => el("option", { textContent: x })));
  scrollTo(0, 0); prikazi(); requestAnimationFrame(() => scrollTo(0, 0));
}
async function preuzmi() {
  let d;
  try { await red; const r = await fetch($("adresa").value); if (!r.ok) throw 0; d = await r.json(); } catch { return poruka("The download failed"); }
  const url = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }));
  el("a", { href: url, download: `catalogarr-${ADRESA[lista] || lista}.json` }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
  poruka(`Titles downloaded: ${d.length}`);
}
function pozadina() {
  const izbor = (podaci ? [...podaci.liste.popularni.slice(0, 20), ...podaci.liste.top.slice(0, 30), ...podaci.liste["serije-top"].slice(0, 30)] : ["tt0068646", "tt0468569", "tt1375666", "tt0133093", "tt0816692", "tt0172495", "tt0944947", "tt0903747"].map(id => ({ id }))).sort(() => Math.random() - .5); let i = 0;
  const dalje = () => {
    const s = el("img", { alt: "", src: `https://images.metahub.space/background/medium/${izbor[i++ % izbor.length].id}/img` });
    s.onload = () => { $("pozadina").append(s); requestAnimationFrame(() => requestAnimationFrame(() => s.classList.add("vidi"))); setTimeout(() => [...$("pozadina").children].slice(0, -1).forEach(x => x.remove()), 3000); };
  };
  dalje(); setInterval(() => document.hidden || dalje(), 25000);
}
$("datoteka").onclick = preuzmi;
$("kopiraj").onclick = async () => {
  $("adresa").select();
  try { if (navigator.clipboard) await navigator.clipboard.writeText($("adresa").value); else if (!document.execCommand("copy")) throw 0; poruka("Address copied"); }
  catch { poruka("The address is selected, copy it with Ctrl+C"); }
};
$("filteri").addEventListener("input", prikazi);
$("filteri").addEventListener("submit", e => e.preventDefault());
async function dohvati() {
  const r = await zahtjev("filmovi.json", { cache: "no-cache" }); if (!r.ok) throw 0;
  podaci = await r.json(); postavi(podaci.moja); svi.clear(); Object.values(podaci.liste).flat().forEach(f => svi.set(f.id, f));
  const p = podaci.postavke;
  LISTE = {};
  for (const [vrsta, ispred, broj] of [["film", "", p.top], ["serija", "serije-", p.serije_top]]) {
    const o = OPISI[vrsta];
    LISTE[ispred + "top"] = { vrsta, naziv: "Top " + broj, opis: o.top, rang: true };
    p.liste.filter(l => l.vrsta === vrsta).forEach(l => { LISTE[l.id] = { vrsta, naziv: l.naziv, opis: opisListe(l), rang: true }; });
    LISTE[ispred + "popularni"] = { vrsta, naziv: o.popularniNaziv, opis: o.popularni };
    LISTE[ispred + "uskoro"] = { vrsta, naziv: o.uskoroNaziv, opis: o.uskoro, uskoro: true };
    LISTE[ispred + "moja"] = { vrsta, naziv: "My list", opis: "Your own selection. Other users cannot see it." };
  }
  for (const [k, [naziv, opis, izvor]] of Object.entries(KRITICARI)) if (podaci.liste[k]) LISTE[k] = { vrsta: "film", naziv, opis, izvor, rang: true };
  if (ja.admin || !ja.canAdd) LISTE.zahtjevi = { naziv: "Requests", opis: ja.admin ? "Titles other users are asking for. When you approve one, it goes to Radarr or Sonarr, tagged with the name of the user." : "Titles you have asked for. The administrator approves or declines them." };
  LISTE.postavke = { naziv: "Settings", opis: ja.admin ? "Lists, their order, the connection to Radarr and Sonarr, and users." : "Your account." };
  return podaci;
}
function opisListe(l) {
  const g = l.od && l.do ? `${l.od} to ${l.do}` : l.od ? `from ${l.od}` : l.do ? `up to ${l.do}` : "";
  return `Your top list by IMDb rating${l.zanr ? ", genre: " + l.zanr : ""}${g ? ", years: " + g : ""}.`;
}
function vlastita(l = {}) {
  const polje = (naziv, e) => el("label", {}, naziv, e), godina = (k, v) => el("input", { name: k, type: "number", min: 1900, max: 2100, placeholder: "any", value: v || "" });
  const vrsta = el("select", { name: "vrsta", disabled: !!l.id }, el("option", { value: "film", textContent: "films" }), el("option", { value: "serija", textContent: "series" }));
  vrsta.value = l.vrsta || "film";
  const zanr = el("select", { name: "zanr" }, el("option", { value: "", textContent: "all" }),
    ...ZANROVI.map(z => el("option", { value: z, textContent: z })));
  zanr.value = l.zanr || "";
  // top lista filmova nema dokumentarce
  const dok = () => { const o = zanr.querySelector("[value=Documentary]"); o.hidden = o.disabled = vrsta.value === "film"; if (o.disabled && o.selected) zanr.value = ""; };
  vrsta.onchange = dok; dok();
  const r = el("div", { className: "vlastita" }, polje("Name", el("input", { name: "naziv", required: true, maxLength: 40, placeholder: "e.g. Top 100 horror", value: l.naziv || "" })),
    polje("Type", vrsta), polje("Number", el("input", { name: "broj", type: "number", min: 1, max: 1000, required: true, value: l.broj || 100 })), polje("Genre", zanr), polje("From year", godina("od", l.od)), polje("To year", godina("do", l.do)),
    el("button", { type: "button", className: "gumb", textContent: "Remove", onclick: () => r.remove() }));
  r.dataset.id = l.id || "";
  return r;
}
$("nova").onclick = () => { const r = vlastita(); $("vlastite").append(r); r.querySelector("input").focus(); };
$("postavke").addEventListener("submit", async e => {
  e.preventDefault();
  const liste = [...document.querySelectorAll(".vlastita")].map(r => {
    const v = k => r.querySelector(`[name=${k}]`).value;
    return { id: r.dataset.id, naziv: v("naziv"), vrsta: v("vrsta"), broj: +v("broj"), zanr: v("zanr"), od: +v("od") || null, do: +v("do") || null };
  });
  if (liste.some(l => l.od && l.do && l.od > l.do)) return poruka("From year must not be later than To year");
  try {
    await posalji("postavke", { top: +$("broj").value, serije_top: +$("broj-serija").value, liste, redoslijed: [...document.querySelectorAll("#poredak li")].map(r => r.dataset.id) });
    await dohvati(); prikazi(); poruka("Settings saved");
  } catch (e) { poruka(typeof e === "string" ? e : "Not saved, please try again"); }
});
$("odjava").onclick = async () => { try { await posalji("logout", { x: 1 }); location.reload(); } catch (e) { poruka(e); } };
/* Prijava, ili na početku stvaranje prvog računa. */
function ulaz(prvi) {
  const f = el("form", { className: "staklo ulaz" }), [p1, ime] = unos("Username", { ...IME, autocomplete: "username" });
  const [p2, loz] = unos(prvi ? "Password, at least 10 characters" : "Password", prvi ? NOVA : { type: "password", autocomplete: "current-password" }), [p3, jos] = unos("Repeat the password", NOVA);
  obrazac(f, prvi ? "Create account" : "Sign in", async () => {
    if (prvi && loz.value !== jos.value) throw "The passwords are not the same.";
    await posalji(prvi ? "setup" : "login", { name: ime.value, password: loz.value }); location.reload();
  }, el("div", { className: "marka" }, el("img", { src: "znak.svg", alt: "" }), "CatalogARR"), el("h1", { textContent: prvi ? "Create the first account" : "Sign in" }),
  ...(prvi ? [el("p", { className: "tiho malo", textContent: "This account manages the settings and the other users." })] : []), p1, p2, ...(prvi ? [p3] : []));
  $("ulaz").replaceChildren(f); $("ulaz").hidden = false; ime.focus(); pozadina();
}
const ucitajListe = () => dohvati().then(d => {
  $("stanje").textContent = "Updated " + new Date(d.osvjezeno).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) + (d.greske.length ? ". Some sources did not respond, so the last saved list is shown." : "");
  otvori(poredak()[0][0]); pozadina(); dohvatiZahtjeve().then(dohvatiZbirku);
  if (LISTE.zahtjevi) setInterval(() => document.hidden || dohvatiZahtjeve(), 60000);
}).catch(() => { $("naslov").textContent = "The lists did not load"; $("opis").textContent = "Refresh the page in a few minutes."; $("filteri").hidden = true; });
fetch("session", { cache: "no-cache" }).then(r => { if (!r.ok) throw 0; return r.json(); }).then(s => {
  if (!s.user) return ulaz(s.setup);
  ja = s.user; $("tko").querySelector("span").textContent = ja.name; document.querySelector(".okvir").hidden = false;
  return ucitajListe();
}).catch(() => { $("ulaz").hidden = false; $("ulaz").replaceChildren(el("p", { className: "staklo ulaz", textContent: "The page did not load. Refresh it in a few minutes." })); });
