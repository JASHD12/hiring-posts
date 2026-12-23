"use strict";
// Opens the encrypted list. The password and the opened list never leave this browser.
// Text from posts, forms and ads is only ever inserted with textContent, never as HTML.
const $ = id => document.getElementById(id);
const owner = location.hostname.split(".")[0], repo = location.pathname.split("/")[1];
const DATA = `https://raw.githubusercontent.com/${owner}/${repo}/state/`, API = `https://api.github.com/repos/${owner}/${repo}`;
const SALT = "hiring-posts/page/v1", BLOCK = 2048;                // the same as in posts/run.py and radar/vault.py
const PLACES = {DE: "Germany", IN: "India", US: "US", RE: "Remote", XX: "Other countries"};
const VERDICTS = {"good fit": "Good fit", gap: "Small gap", unsure: "Unsure", "long shot": "Long shot"};
const SOURCES = {hn: "Hacker News", hj: "hasjob.co", py: "python.org", add: "Added by you"};
const FLAGS = {visa: ["Visa offered", j => j.visa === "offered"], form: ["Google Form", j => j.form || j.is_form], long: ["Show low matches", null]};
const SORTS = {best: "Best first", date: "Newest first"};
const STEP = 40, BEST = 60, HOUR = 3600000, LATE = 4 * HOUR, WAIT = 7 * 60000;
let key = null, list = null, limit = STEP, timer = 0, since = "", only = null, busy = false;

// ---- the searches of the tab "Find". LinkedIn can change its addresses: then this is the only place to repair ----
const SEARCH = {
  linkedin: ["LinkedIn", (role, place, days, form) => "https://www.linkedin.com/search/results/content/?" + query({
    keywords: `hiring "${role}" ${place}${form ? " form" : ""}`.trim(), datePosted: `"past-${days === 1 ? "24h" : "week"}"`, sortBy: '"date_posted"', origin: "FACETED_SEARCH"})],
  google: ["Google", (role, place, days, form) => "https://www.google.com/search?" + query({
    q: `site:linkedin.com/posts hiring "${role}" ${place}${form ? ' "form"' : ""}`.trim(), tbs: `qdr:${days === 1 ? "d" : "w"}`})],
  forms: ["Google Forms", (role, place, days) => "https://www.google.com/search?" + query({q: `site:docs.google.com/forms "${role}" ${place}`.trim(), tbs: `qdr:${days === 1 ? "d" : "w"}`})],
};
const query = o => Object.entries(o).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
const FIND = {india: "India", germany: "Germany", us: "US", remote: "Remote", other: "Another country"};
const AGES = {1: "Last 24 hours", 7: "Last week"}, KINDS = {form: "Posts that mention a form", all: "All posts"};

// ---- storage of this browser. All websites of one GitHub account share it, so every name begins with hiring-posts ----
const store = {
  get(name, other) { try { return JSON.parse(localStorage.getItem(`hiring-posts.${name}`)) ?? other; } catch { return other; } },
  set(name, value) { try { localStorage.setItem(`hiring-posts.${name}`, JSON.stringify(value)); } catch { /* private window */ } },
  drop(name) { try { localStorage.removeItem(`hiring-posts.${name}`); } catch { /* private window */ } },
};
let marks = store.get("marks", {});
const kept = store.get("picked", {});
const picked = {where: new Set(kept.where), flags: new Set(kept.flags), mark: "open", sort: kept.sort === "date" ? "date" : "best"};
const finding = {where: "india", age: 1, kind: "form", country: "", ...store.get("find", {})};
const keepPicked = () => store.set("picked", {where: [...picked.where], flags: [...picked.flags], sort: picked.sort});

function keyStore(mode, work) {
  return new Promise((done, fail) => {
    const open = indexedDB.open("hiring-posts", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("keys");
    open.onerror = () => fail(open.error);
    open.onsuccess = () => {
      const db = open.result, ask = work(db.transaction("keys", mode).objectStore("keys"));
      ask.onsuccess = () => { done(ask.result); db.close(); };
      ask.onerror = () => { fail(ask.error); db.close(); };
    };
  });
}
const savedKey = () => keyStore("readonly", s => s.get("page")).catch(() => null);
const saveKey = k => keyStore("readwrite", s => s.put(k, "page")).catch(() => {});
const forgetKey = () => keyStore("readwrite", s => s.delete("page")).catch(() => {});

// ---- lock: the same steps as page_seal() and page_open() in radar/vault.py ----
async function makeKey(password) {
  const raw = await crypto.subtle.importKey("raw", new TextEncoder().encode(password.trim()), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({name: "PBKDF2", hash: "SHA-256", salt: new TextEncoder().encode(SALT), iterations: 600000},
    raw, {name: "AES-GCM", length: 256}, false, ["encrypt", "decrypt"]);
}
const through = (data, stream) => new Response(new Blob([data]).stream().pipeThrough(stream)).arrayBuffer();

async function seal(text) {
  const small = new Uint8Array(await through(text, new CompressionStream("deflate"))), plain = new Uint8Array(Math.ceil((4 + small.length) / BLOCK) * BLOCK);
  new DataView(plain.buffer).setUint32(0, small.length);
  plain.set(small, 4);
  const iv = crypto.getRandomValues(new Uint8Array(12)), locked = new Uint8Array(await crypto.subtle.encrypt({name: "AES-GCM", iv}, key, plain));
  let out = "";
  for (const part of [iv, locked]) for (let i = 0; i < part.length; i += 8192) out += String.fromCharCode(...part.subarray(i, i + 8192));
  return btoa(out);
}
async function unseal(data) {
  let plain;
  try {
    plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: data.slice(0, 12)}, key, data.slice(12));
  } catch { throw new WrongKey(); }
  return new TextDecoder().decode(await through(plain.slice(4, 4 + new DataView(plain).getUint32(0)), new DecompressionStream("deflate")));
}

class NotThere extends Error {}
class WrongKey extends Error {}
class Refused extends Error {}

async function load(url, options = {}) {
  const answer = await fetch(url, {credentials: "omit", cache: "no-cache", ...options});
  if (answer.status === 404) throw new NotThere();
  if (!answer.ok) throw new Error(`GitHub answered ${answer.status}`);
  return answer.arrayBuffer();
}
const open = async name => unseal(await load(DATA + name));
const openFresh = async name => unseal(await load(`${API}/contents/${name}?ref=state`, {cache: "no-store", headers: {Accept: "application/vnd.github.raw+json"}}));      // the other address can be five minutes old

// ---- small helpers ----
function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function button(text, work, pressed) {
  const b = el("button", text);
  b.type = "button";
  if (pressed !== undefined) b.setAttribute("aria-pressed", String(pressed));
  b.addEventListener("click", () => work(b));
  return b;
}
function labelled(name, text, cls) {
  const p = el("p", "", cls);
  p.append(el("span", `${name}: `, "label"), text);
  return p;
}
function anchor(text, url, cls = "") {
  const a = el("a", text, cls);
  a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}
const safe = url => /^https:\/\//.test(url ?? "");
const iso = t => new Date(t).toISOString().replace(/\.\d+Z$/, "Z");
const day = s => s ? new Date(s).toLocaleDateString("en-GB", {day: "numeric", month: "short"}) : "";
const plural = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
function ago(s) {
  const m = Math.max(0, Math.round((Date.now() - new Date(s)) / 60000));
  return m < 60 ? `${m} min ago` : m < 2880 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
}
function download(name, text) {
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([text], {type: "text/plain"}));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function copier(name, text) {
  return button(name, async b => {
    try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; } catch { b.textContent = "Not possible"; }
    setTimeout(() => { b.textContent = name; }, 2000);
  });
}

// ---- jobs ----
const isLong = j => j.verdict === "long shot", isWeak = j => j.weak ?? isLong(j), isWarning = j => j.trust === "warning";
const isNew = j => j.first > since;
const best = j => !isWeak(j) && !j.abroad && !isWarning(j) && (j.ai?.fit === "strong" || (j.score >= BEST && j.ai?.fit !== "weak"));
const standing = j => marks[j.key] ?? (j.applied ? "applied" : "open");      // the kit knows applications too
const posted = j => (j.date || j.first).slice(0, 10);
const allowed = j => !isWeak(j) || picked.flags.has("long") || j.source === "add";
const VIEWS = {
  open: ["To do", j => standing(j) === "open"], fresh: ["New", j => standing(j) === "open" && isNew(j)],
  applied: ["Applied", j => standing(j) === "applied"], hidden: ["Hidden", j => standing(j) === "hidden"],
};

function mark(job, value) {
  marks = store.get("marks", {});                                // another tab may have changed them
  const next = standing(job) === value ? "open" : value;
  if (next === (job.applied ? "applied" : "open")) delete marks[job.key]; else marks[job.key] = next;
  store.set("marks", marks);
  draw();
}

function trust(job) {
  const p = el("p", "", `trust ${job.trust}`), why = job.trust_why.join("; ");
  if (isWarning(job)) p.append(el("b", "Warning: "), `${why}. A real employer does not do this.`);
  else if (job.trust === "confirmed") p.append(el("b", "Company confirmed: "), `${why}.`);
  else {
    p.append(el("b", "Not confirmed"), why ? `: ${why}. ` : ". ");
    if (job.company) p.append(anchor("Search the career page", "https://www.google.com/search?" + query({q: `"${job.company}" careers "${job.title}"`})));
  }
  return p;
}

function card(job) {
  const li = el("li", "", "job"), top = el("div", "", "top"), h = el("h3", job.title), now = standing(job), score = el("span", String(job.score), `score ${job.verdict.split(" ")[0]}`);
  if (isNew(job)) h.append(el("span", "New", "new"));
  score.title = "How close the job is to the jobs you apply to, out of 100";
  top.append(h, score);
  li.append(top, el("p", [job.company || "Company not named", job.place].filter(Boolean).join(", "), "firm"));
  const tags = el("p", "", "tags");
  for (const s of job.spots) tags.append(el("span", PLACES[s], "tag"));
  if (job.visa === "offered") tags.append(el("span", "Visa offered", "tag yes"));
  if (job.pay) tags.append(el("span", job.pay, "tag"));
  if (job.until) tags.append(el("span", `Apply by ${job.until}`, "tag"));
  if (tags.childNodes.length) li.append(tags);
  li.append(el("p", [VERDICTS[job.verdict], job.date ? `posted ${day(job.date)}` : `found ${day(job.first)}`, SOURCES[job.source]].join(", "), "meta"), trust(job));
  if (job.ai) li.append(labelled(`AI check, ${job.ai.fit} match`, job.ai.summary));
  if (job.gaps.length) li.append(labelled(isLong(job) ? "Why it does not fit" : "Gaps", job.gaps.join(", "), "gaps"));
  if (job.skills.length) li.append(labelled(`Your skills, ${job.known[0]} of ${job.known[1]} in the text`, job.skills.join(", ")));
  if (job.missing.length) li.append(labelled("Not in your kit", job.missing.join(", ")));
  if (job.also?.length) li.append(labelled("Also in this post", job.also.join(", ")));
  if (job.like) li.append(labelled("Close to your application", job.like));
  if (job.notes.length) li.append(labelled("Good to know", job.notes.join(", ")));
  const main = el("div", "", "actions"), small = el("div", "", "links"), others = job.more.filter(([, url]) => safe(url));
  if (safe(job.url) && !isWarning(job)) main.append(anchor(job.is_form ? "Open form" : job.url === job.post ? "Open post" : "Open ad", job.url, "main"));
  main.append(button("Applied", () => mark(job, "applied"), now === "applied"), button(now === "hidden" ? "Hidden" : "Hide", () => mark(job, "hidden"), now === "hidden"));
  small.append(button("Read text", () => showText(job)));
  if (safe(job.post) && (job.post !== job.url || isWarning(job))) small.append(anchor("Open post", job.post));
  small.append(copier("Copy kit command", job.command));
  if (job.ask.length) small.append(copier("Copy form questions", `Questions of the form for "${job.title}"${job.company ? `, ${job.company}` : ""}\n` + job.ask.map(q => `- ${q}`).join("\n")));
  others.forEach(([name, url]) => small.append(anchor(`Also on ${name}`, url)));
  li.append(main, small);
  return li;
}

async function showText(job) {
  $("ad-title").textContent = [job.title, job.company].filter(Boolean).join(", ");
  $("ad-text").textContent = "Loading…";
  $("ad-save").hidden = true;
  $("ad").showModal();
  try {
    const text = await open(job.text).catch(e => { if (e instanceof NotThere) return openFresh(job.text); throw e; });       // a new text can be missing at the first address for five minutes
    $("ad-text").textContent = text;
    $("ad-save").hidden = false;
    $("ad-save").onclick = () => download(job.file, text);
  } catch { $("ad-text").textContent = "The text could not be loaded. Please try again."; }
}

function group(id, names, isOn, work) {
  const box = $(id), at = box.contains(document.activeElement) ? [...box.children].indexOf(document.activeElement) : -1;
  box.replaceChildren(...Object.entries(names).map(([v, name]) => button(name, () => work(v), isOn(v))));
  if (at >= 0) box.children[at]?.focus();
}

function draw() {
  const again = () => { limit = STEP; keepPicked(); draw(); }, flip = (set, v) => { if (!set.delete(v)) set.add(v); again(); };
  const base = list.jobs.filter(allowed);
  group("where", PLACES, v => picked.where.has(v), v => flip(picked.where, v));
  group("flags", Object.fromEntries(Object.entries(FLAGS).map(([v, [name]]) => [v, v === "long" ? `${name} (${list.jobs.filter(j => isWeak(j) && j.source !== "add").length})` : name])), v => picked.flags.has(v), v => flip(picked.flags, v));
  group("mark", Object.fromEntries(Object.entries(VIEWS).map(([v, [name, test]]) => [v, `${name} ${base.filter(test).length}`])), v => picked.mark === v, v => { picked.mark = v; again(); });
  group("sort", SORTS, v => picked.sort === v, v => { picked.sort = v; again(); });
  const words = $("search").value.toLowerCase().split(/\s+/).filter(Boolean), newest = picked.sort === "date";
  const hits = only ? list.jobs.filter(j => only.has(j.key)) : base.filter(j => VIEWS[picked.mark][1](j) && (!picked.where.size || j.spots.some(s => picked.where.has(s)))
    && Object.entries(FLAGS).every(([v, [, test]]) => !test || !picked.flags.has(v) || test(j)) && words.every(w => [j.title, j.company, j.place, ...j.skills].join(" ").toLowerCase().includes(w)));
  if (newest) hits.sort((a, b) => isWarning(a) - isWarning(b) || posted(b).localeCompare(posted(a)));                  // the same day: best first
  const active = picked.where.size + picked.flags.size;
  $("filter").textContent = active ? `Filters (${active})` : "Filters";
  $("only").hidden = !only;
  $("only").replaceChildren("Only the jobs of one post you added. ", button("Show all jobs", () => { only = null; draw(); }));
  $("count").textContent = hits.length ? `${plural(hits.length, "job")}, ${newest ? "newest" : "best"} first` : list.jobs.length ? "No job matches these filters." : "No jobs yet. They appear here after the first search.";
  const rows = [], show = hits.slice(0, limit);
  if (newest || only) rows.push(...show.map(card));
  else for (const [name, test] of [["Best matches", best], ["More jobs", j => !best(j) && !isWeak(j) && !j.abroad && !isWarning(j)],
    ["Other countries, visa not stated", j => j.abroad && !isWeak(j) && !isWarning(j)], ["Low matches", j => isWeak(j) && !isWarning(j)], ["Be careful", isWarning]]) {
    const cards = show.filter(test).map(card), head = el("li", "", "group");
    head.append(el("h2", `${name}: ${hits.filter(test).length}`));
    if (cards.length) rows.push(head, ...cards);
  }
  $("jobs").replaceChildren(...rows);
  $("more").hidden = hits.length <= limit;
  $("silent").hidden = !list.ai_silent;
  for (const id of ["dropped", "sources"]) {
    $(id).hidden = !list[id].length;
    $(id).querySelector("ul").replaceChildren(...list[id].map(x => el("li", x)));
  }
  drawFind(); drawAdded();
}

// ---- find ----
function drawFind() {
  const keep = (name, v) => { finding[name] = v; store.set("find", finding); drawFind(); }, today = iso(Date.now()).slice(0, 10);
  group("find-where", FIND, v => finding.where === v, v => keep("where", v));
  group("find-age", AGES, v => String(finding.age) === v, v => keep("age", Number(v)));
  group("find-form", KINDS, v => finding.kind === v, v => keep("kind", v));
  $("country-box").hidden = finding.where !== "other";
  if (document.activeElement !== $("country")) $("country").value = finding.country;
  const place = finding.where === "other" ? finding.country.trim() : finding.where === "us" ? "USA" : FIND[finding.where], seen = store.get("visited", {});
  const done = new Set(seen.day === today ? seen.ids : []);
  $("searches").replaceChildren(...list.titles.map(role => {
    const li = el("li"), box = el("div", "", "links");
    for (const [id, [name, make]] of Object.entries(SEARCH)) {
      const at = [id, role, place, finding.age, finding.kind].join("|"), a = anchor(name, make(role, place, Number(finding.age), finding.kind === "form"), done.has(at) ? "go done" : "go");
      if (done.has(at)) a.append(el("span", " opened today", "hush"));
      a.addEventListener("click", () => { done.add(at); store.set("visited", {day: today, ids: [...done]}); setTimeout(drawFind); });
      box.append(a);
    }
    li.append(el("h3", (role[0].toUpperCase() + role.slice(1)).replace(/\b(?:ai|ml|nlp|llm|qa)\b/gi, x => x.toUpperCase())), box);
    return li;
  }));
}

// ---- add ----
function drawAdded() {
  $("added-title").hidden = !list.added.length;
  $("added").replaceChildren(...list.added.map(a => {
    const li = el("li"), keys = a.keys.filter(k => list.jobs.some(j => j.key === k));
    li.append(el("p", a.head || "Post without text", "firm"), el("p", `${ago(a.at)}. ${a.say}`, "meta"));
    if (keys.length) li.append(button(keys.length === 1 ? "Show the job" : `Show ${keys.length} jobs`, () => { only = new Set(keys); limit = STEP; tab("jobs"); draw(); }));
    return li;
  }));
  const has = Boolean(store.get("token", ""));
  $("token-state").textContent = has ? "A token is saved." : "";
  $("token-remove").hidden = !has;
}

async function github(path, token, body) {
  const answer = await fetch(API + path, {method: body ? "POST" : "GET", credentials: "omit", cache: "no-store", body: body && JSON.stringify(body),
    headers: {Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", ...(body && {"Content-Type": "application/json"})}});
  if ([401, 403, 404].includes(answer.status)) throw new Refused();
  if (!answer.ok) throw new Error(`GitHub answered ${answer.status}`);
  return answer.status === 204 ? {} : answer.json();
}
const sleep = ms => new Promise(done => setTimeout(done, ms));

async function check(text) {
  const say = s => { $("progress").textContent = s; }, id = crypto.randomUUID();
  let token = "";
  try { token = await unseal(Uint8Array.from(atob(store.get("token", "")), c => c.charCodeAt(0)).buffer); } catch { /* none, or saved with another password */ }
  if (!token) { $("token-box").open = true; $("token").focus(); say("Please save a token first, see below."); return false; }
  say("Sending…");
  const post = await seal(JSON.stringify({id, text}));
  if (post.length > 60000) { say("This text is too long. Please send a shorter part."); return false; }
  const start = Date.now(), got = await github("/actions/workflows/scan.yml/dispatches", token, {ref: "main", inputs: {mode: "paste", post}, return_run_details: true});
  let run = got.workflow_run_id;
  while (Date.now() - start < WAIT) {
    say(`GitHub checks the post, ${Math.round((Date.now() - start) / 1000)} s. This often takes one to two minutes.`);
    await sleep(5000);
    if (!key) return false;                                      // locked in the meantime
    try {
      if (!run) {
        const {workflow_runs: runs} = await github("/actions/workflows/scan.yml/runs?event=workflow_dispatch&per_page=5", token);
        run = runs.find(r => new Date(r.created_at) >= start - 60000)?.id;
        continue;
      }
      const {status, conclusion} = await github(`/actions/runs/${run}`, token);
      if (status !== "completed") continue;
      if (conclusion !== "success") { say("The check failed on GitHub. The page Actions of the repository shows the reason."); return false; }
      const now = JSON.parse(await openFresh("list.page")), mine = now.added.find(a => a.id === id);
      if (!mine) continue;
      list = now; draw();
      say(`Done. ${mine.say}`);
      return true;
    } catch (e) { if (e instanceof Refused) throw e; /* a short break of the network: try again */ }
  }
  say("GitHub is slow today. The result will appear below when it is ready.");
  return true;
}

$("send").addEventListener("submit", async event => {
  event.preventDefault();
  const text = $("text").value.trim(), send = $("send").querySelector("button");
  if (busy || !text) return;
  busy = send.disabled = true;
  try {
    if (await check(text)) $("text").value = "";
  } catch (e) {
    $("progress").textContent = e instanceof Refused ? "GitHub refused the token. Has it run out, or does it lack the permission \"Actions: read and write\" for this repository?" : "GitHub could not be reached. Check your connection and try again.";
    if (e instanceof Refused) $("token-box").open = true;
  }
  busy = send.disabled = false;
});
$("token-form").addEventListener("submit", async event => {
  event.preventDefault();
  store.set("token", await seal($("token").value.trim()));
  $("token").value = "";
  drawAdded();
  $("token-box").open = false;
  $("progress").textContent = "The token is saved. Now you can check the post.";
});
$("token-remove").addEventListener("click", () => { store.drop("token"); drawAdded(); });
$("token-link").href = "https://github.com/settings/personal-access-tokens/new?" + query({name: "Hiring Posts", description: "Starts the check of a pasted post", target_name: owner, expires_in: 366, actions: "write"});

// ---- pages ----
function tab(name) {
  for (const b of $("tabs").children) {
    const on = b.dataset.tab === name;
    if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    $(`${b.dataset.tab}-tab`).hidden = !on;
  }
  scrollTo(0, 0);
}
for (const b of $("tabs").children) b.addEventListener("click", () => { only = null; tab(b.dataset.tab); draw(); });

async function status() {
  let text = list.kit ? `Kit from ${day(list.kit)}` : "No search yet", late = false;
  try {
    const run = JSON.parse(new TextDecoder().decode(await load(DATA + "run.json")));
    late = Boolean(run.last) && Date.now() - new Date(run.last) > LATE;
    if (run.last) text = `Last search ${ago(run.last)}${late ? ", the timer does not run" : ""}. ${text}`;
  } catch { /* before the first search */ }
  if (!key) return;
  $("status").textContent = text;
  $("status").classList.toggle("late", late);
}

async function refresh() {
  const now = JSON.parse(await open("list.page"));
  if (!key) return;                                              // locked in the meantime
  const newer = l => l?.added[0]?.at ?? "";
  if (!list || newer(now) >= newer(list) && JSON.stringify(now) !== JSON.stringify(list)) { list = now; draw(); }       // a result that is here already does not go away
  await status();
}

async function enter(k, remember) {
  key = k;
  const now = Date.now();
  let [before, last] = store.get("visits", ["", ""]);
  if (now - new Date(last || 0) > HOUR) before = last;            // a reload within one hour belongs to the same visit
  since = before && before < iso(now - 24 * HOUR) ? before : iso(now - 24 * HOUR);          // New: since the visit before, at least the last 24 hours
  await refresh();
  if (remember) { store.set("remember", true); await saveKey(k); }
  store.set("visits", [before, iso(now)]);
  $("gate").hidden = true;
  for (const id of ["app", "lock", "tabs"]) $(id).hidden = false;
  $("password").value = "";
  if (shared) { $("text").value = shared; shared = ""; tab("add"); }
  clearInterval(timer);
  timer = setInterval(() => { if (!document.hidden && !busy) refresh().catch(() => {}); }, 5 * 60000);
}

function lock() {
  key = list = only = null;
  clearInterval(timer);
  for (const id of ["jobs", "added", "searches", "only", "mark"]) $(id).replaceChildren();
  for (const id of ["count", "status", "ad-text", "ad-title", "progress"]) $(id).textContent = "";
  for (const id of ["dropped", "sources"]) $(id).querySelector("ul").replaceChildren();
  $("search").value = $("text").value = "";
  $("gate").hidden = false;
  for (const id of ["app", "lock", "tabs"]) $(id).hidden = true;
}

function explain(e) {
  return e instanceof WrongKey ? "This password does not open the list." : e instanceof NotThere ? "GitHub does not show the list yet. If the set-up has just finished, try again in five minutes. Otherwise run the workflow once with mode setup."
    : "The list could not be loaded. Check your connection and try again.";
}

$("unlock").addEventListener("submit", async event => {
  event.preventDefault();
  $("problem").textContent = "Opening…";
  try {
    await enter(await makeKey($("password").value), $("remember").checked);
    $("problem").textContent = "";
  } catch (e) { lock(); $("problem").textContent = explain(e); }
});
$("lock").addEventListener("click", async () => { store.set("remember", false); lock(); await forgetKey(); $("password").focus(); });
$("search").addEventListener("input", () => { limit = STEP; only = null; draw(); });
$("country").addEventListener("input", () => { finding.country = $("country").value; store.set("find", finding); drawFind(); });
$("filter").addEventListener("click", () => $("filter").setAttribute("aria-expanded", String($("filters").classList.toggle("open"))));
$("more").addEventListener("click", () => { limit += STEP; draw(); });
$("ad-close").addEventListener("click", () => $("ad").close());

// Android can share a page or a text to the installed site: it arrives in the address
let shared = (() => {
  const q = new URLSearchParams(location.search), text = ["title", "text", "url"].map(n => q.get(n)).filter(Boolean).join("\n").slice(0, 40000);
  if (location.search) history.replaceState(null, "", location.pathname);
  return text;
})();
tab("jobs");
savedKey().then(async k => {
  if (!k) return;
  if (!store.get("remember", false)) return forgetKey();         // Lock counts at once, also when the page was closed before the key was gone
  try { await enter(k, false); } catch (e) {
    lock();
    if (e instanceof WrongKey) await forgetKey();
    $("problem").textContent = explain(e);
  }
});
