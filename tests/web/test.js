// Browser test of the website, by hand: python3 tests/web/data.py /tmp/list && node tests/web/test.js /tmp/list /tmp/shots [folder docs of Job Radar and its made-up list]
// Needs Playwright with Chromium. No network: every address is answered from the folder.
const {chromium, devices} = require("playwright"), crypto = require("crypto"), fs = require("fs"), path = require("path"), zlib = require("zlib");
const [, , data, shots, radarDocs, radarList] = process.argv, DOCS = path.join(__dirname, "../../docs"), PW = "only-for-tests-0123456789-0123456789-abcdef";
const HOME = "https://example.github.io/", SITE = HOME + "hiring-posts/", STATE = "https://raw.githubusercontent.com/example/hiring-posts/state/", API = "https://api.github.com/repos/example/hiring-posts";
const TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json"}, HOUR = 3600000;
const KEY = crypto.pbkdf2Sync(PW, "hiring-posts/page/v1", 600000, 32, "sha256");
let bad = 0;
const ok = (name, good) => { if (!good) bad++; console.log(good ? "ok  " : "BAD ", name); };
const flat = s => s.replace(/\s+/g, " ").trim(), file = name => fs.readFileSync(path.join(data, name));

function open(raw) {                                              // as radar/vault.py does it
  const d = crypto.createDecipheriv("aes-256-gcm", KEY, raw.subarray(0, 12));
  d.setAuthTag(raw.subarray(-16));
  const plain = Buffer.concat([d.update(raw.subarray(12, -16)), d.final()]);
  return zlib.inflateSync(plain.subarray(4, 4 + plain.readUInt32BE(0))).toString();
}
function seal(text, block = 65536) {
  const small = zlib.deflateSync(text), plain = Buffer.alloc(Math.ceil((4 + small.length) / block) * block), iv = crypto.randomBytes(12), c = crypto.createCipheriv("aes-256-gcm", KEY, iv);
  plain.writeUInt32BE(small.length); small.copy(plain, 4);
  return Buffer.concat([iv, c.update(plain), c.final(), c.getAuthTag()]);
}

// options: list = file of the list, api = answers of GitHub, address = what stands after the site's address
async function world(browser, {list = "list.page", api = {}, address = "", run, ...options} = {}) {
  const c = await browser.newContext({ignoreHTTPSErrors: true, acceptDownloads: true, ...options}), other = [], errors = [], github = [];
  await c.route("**/*", async r => {
    const q = r.request(), u = q.url(), headers = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}, give = (body, contentType = "application/octet-stream", status = 200) => r.fulfill({status, body, contentType, headers});
    if (u.startsWith(API)) {
      if (q.method() === "OPTIONS") return r.fulfill({status: 204, headers});
      github.push([q.method(), u.slice(API.length), q.headers(), q.postData()]);
      const answer = Object.entries(api).find(([k]) => u.slice(API.length).startsWith(k))?.[1];
      const got = typeof answer === "function" ? answer(q) : answer;
      return got === undefined ? give("{}", "application/json", 404) : typeof got === "number" ? give("{}", "application/json", got) : Buffer.isBuffer(got) ? give(got) : give(JSON.stringify(got), "application/json");
    }
    if (radarDocs && u.startsWith(HOME + "job-radar/")) return give(fs.readFileSync(path.join(radarDocs, u.slice(HOME.length + 10).split("?")[0] || "index.html")), TYPES[path.extname(u)] || "text/html");
    if (radarDocs && u.startsWith(STATE.replace("hiring-posts", "job-radar"))) { const f = path.join(radarList, u.split("/state/")[1]); return fs.existsSync(f) ? give(fs.readFileSync(f)) : give("", "text/plain", 404); }
    const f = u.startsWith(SITE) ? path.join(DOCS, u.slice(SITE.length).split("?")[0] || "index.html") : u === STATE + "list.page" ? path.join(data, list) : u === STATE + "run.json" && run ? null : u.startsWith(STATE) ? path.join(data, u.slice(STATE.length)) : other.push(u) && null;
    if (u === STATE + "run.json" && run) return give(run);
    return f && fs.existsSync(f) ? give(fs.readFileSync(f), TYPES[path.extname(f)]) : give("", "text/plain", 404);
  });
  const p = await c.newPage(); p.setDefaultTimeout(8000);
  p.on("pageerror", e => errors.push(e.message));
  p.on("console", m => { if (m.type() === "error" && !/404|401/.test(m.text())) errors.push(m.text()); });
  await p.goto(SITE + address);
  return {c, p, other, errors, github};
}
async function enter(p, password = PW, remember) {
  await p.fill("#password", password);
  if (remember) await p.check("#remember");
  await p.click("#unlock >> text=Open");
}
const number = async p => parseInt(await p.innerText("#count")), views = async p => flat(await p.innerText("#mark")), narrow = p => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
const go = (p, tab) => p.click(`#tabs [data-tab="${tab}"]`);

async function jobs(b) {
  const {c, p, other, errors} = await world(b, {viewport: {width: 1200, height: 900}, deviceScaleFactor: 2}), all = p.locator("#jobs > .job"), first = all.first(), one = name => all.filter({has: p.locator("h3", {hasText: name})}).first();
  ok("locked page shows no job", !(await p.innerText("body")).includes("Engineer") && await p.isHidden("#tabs")); await p.screenshot({path: shots + "/gate.png"});
  await enter(p, PW + "x"); await p.waitForSelector("text=does not open the list"); ok("wrong password", await p.isHidden("#app"));
  await enter(p, PW, true); await p.waitForSelector("#jobs .job");
  ok("long shots are off at first", await number(p) === 44 && await views(p) === "To do 44 New 6 Applied 1 Hidden 0" && !(await p.innerText("#jobs")).includes("Long shot"));
  ok("40 jobs at first, then all", await all.count() === 40 && (await p.click("#more"), await all.count() === 44) && await p.isHidden("#more"));
  const heads = await p.locator("#jobs h2").allInnerTexts(); ok("groups, warnings last: " + heads, heads.length === 4 && heads[0].startsWith("Best matches") && heads[2].startsWith("Other countries, visa not stated") && heads[3] === "Be careful: 1");
  const warn = all.last(); ok("a warning has no button to apply", (await warn.innerText()).includes("asks for money: registration fee. A real employer does not do this.") && await warn.locator("a.main").count() === 0 && await warn.locator("a", {hasText: "Open post"}).count() === 1);
  const card = flat(await all.filter({hasText: "Apply by"}).innerText());
  ok("card", ["Machine Learning Engineer", "Acorn Example, Bengaluru, India", "India", "20-30 LPA", "Apply by 15 January", "Good fit, posted", "Company confirmed: the form belongs to Acorn Example", "AI check, strong match", "Your skills, 2 of 3 in the text: Python, Kafka", "Not in your kit: Scala", "Also in this post: Data Engineer", "Close to your application: Data Engineer, Oak Example", "Open form", "Copy form questions"].every(x => card.includes(x)));
  ok("html in a title stays text", await p.locator("#jobs img").count() === 0 && await p.locator("h3", {hasText: "<img src=x"}).count() > 0);
  ok("a post without a company says so", (await one("AI Engineer").innerText()).includes("Company not named"));
  ok("javascript link is no link", await p.locator('#jobs a[href^="javascript"]').count() === 0); ok("links open safely", await p.locator('#jobs a:not([rel="noopener noreferrer"])').count() === 0);
  await p.click("#flags >> text=Show low matches"); await p.click("#more"); ok("long shots on", await number(p) === 59 && (await p.locator("#jobs h2").allInnerTexts()).some(x => x.startsWith("Low matches")) && (await p.locator("#jobs h2").allInnerTexts()).at(-1).startsWith("Be careful"));
  await p.click("#flags >> text=Show low matches");
  await p.click("#where >> text=Germany"); const n = await number(p); await p.click("#where >> text=India"); const two = await number(p); ok("places add up", n > 0 && two > n && two < 44);
  await p.reload(); await p.waitForSelector("#jobs .job"); ok("filters stay after a reload", await number(p) === two); await p.click("#where >> text=Germany"); await p.click("#where >> text=India");
  await p.click("#flags >> text=Visa offered"); ok("visa filter", await number(p) > 0 && await all.count() === await all.filter({hasText: "Visa offered"}).count()); await p.click("#flags >> text=Visa offered");
  await p.click("#flags >> text=Google Form"); ok("form filter", await number(p) > 0 && await all.count() === await all.filter({hasText: "Copy form questions"}).count()); await p.click("#flags >> text=Google Form");
  await p.click("#sort >> text=Newest first"); const top = await first.innerText(); ok("newest first", (await p.innerText("#count")).endsWith("newest first") && await p.locator("#jobs h2").count() === 0 && top.includes("New")); await p.click("#sort >> text=Best first");
  await p.fill("#search", "cedar kafka"); ok("search", await number(p) > 0 && await number(p) < 20); await p.fill("#search", "zzz"); ok("nothing found", (await p.innerText("#count")) === "No job matches these filters."); await p.fill("#search", "");
  await first.getByRole("button", {name: "Applied"}).click(); await first.getByRole("button", {name: "Hide"}).click(); ok("marks", /^To do 42 New \d Applied 2 Hidden 1$/.test(await views(p)));
  await p.click("#mark >> text=Hidden"); await first.getByRole("button", {name: "Hidden"}).click(); await p.click("#mark >> text=To do"); ok("a hidden job can come back", /^To do 43 .*Hidden 0$/.test(await views(p)));
  await first.getByRole("button", {name: "Read text"}).click(); await p.waitForSelector("#ad-save:visible"); ok("text is text", (await p.innerText("#ad-text")).includes("<script>"));
  const [d] = await Promise.all([p.waitForEvent("download"), p.click("#ad-save")]); ok("download " + d.suggestedFilename(), /^jobs_\w+\.txt$/.test(d.suggestedFilename())); await p.click("#ad-close");
  await one(/Catalogues(New)?$/).getByRole("button", {name: "Read text"}).click(); await p.waitForSelector("text=The text could not be loaded"); ok("missing text", true); await p.click("#ad-close");
  await p.context().grantPermissions(["clipboard-read", "clipboard-write"]); await all.filter({hasText: "Copy form questions"}).first().getByRole("button", {name: "Copy form questions"}).click();
  await p.waitForSelector("text=Copied"); const copied = await p.evaluate(() => navigator.clipboard.readText()); ok("form questions", copied.includes("- Years with Python *") && copied.startsWith("Questions of the form for"));
  ok("dropped titles and sources", (await p.locator("#dropped").textContent()).includes("Sales Engineer") && (await p.locator("#sources").textContent()).includes("hasjob.co"));
  const before = await views(p); await p.reload(); await p.waitForSelector("#jobs .job"); ok("everything stays after a reload, also New", await views(p) === before && !before.includes("New 0"));
  ok("password not stored", !(await p.evaluate(() => JSON.stringify(localStorage))).includes("only-for"));
  ok("key cannot be exported", await p.evaluate(() => new Promise(r => { const o = indexedDB.open("hiring-posts", 1); o.onsuccess = () => { const g = o.result.transaction("keys").objectStore("keys").get("page"); g.onsuccess = () => { o.result.close(); r(g.result.extractable); }; }; })) === false);
  ok("no sideways scroll", await narrow(p)); await p.evaluate(() => scrollTo(0, 0)); await p.screenshot({path: shots + "/jobs.png"});
  await p.click("#lock"); ok("lock", await p.isVisible("#gate") && !/Engineer|hiring "/.test(await p.innerText("body"))); await p.reload(); await p.waitForTimeout(400); ok("still locked after a reload", await p.isVisible("#gate"));
  ok("no script from posts ran", !(await p.evaluate(() => window.hacked))); ok("no other address called " + other, other.length === 0); ok("no errors " + errors.join(" | "), errors.length === 0); await c.close();
}

async function find(b) {
  const {c, p, other, errors} = await world(b, {viewport: {width: 1100, height: 900}, deviceScaleFactor: 2}); await c.route(/linkedin|google\.com/, r => r.fulfill({body: "ok"})); await enter(p); await p.waitForSelector("#jobs .job"); await go(p, "find");
  const link = (role, name) => p.locator("#searches li", {has: p.locator("h3", {hasText: role})}).locator("a", {hasText: name}), href = async a => new URL(await a.getAttribute("href"));
  const u = await href(link(/^Data engineer/, "LinkedIn")); ok("LinkedIn search", u.origin + u.pathname === "https://www.linkedin.com/search/results/content/" && u.searchParams.get("keywords") === 'hiring "data engineer" India form' && u.searchParams.get("datePosted") === '"past-24h"' && u.searchParams.get("sortBy") === '"date_posted"');
  await p.click("#find-where >> text=Another country"); await p.fill("#country", "Netherlands & Belgium"); await p.click("#find-age >> text=Last week"); await p.click("#find-form >> text=All posts");
  const g = await href(link(/^AI engineer/, /^Google$/)); ok("Google search " + g.search, g.searchParams.get("q") === 'site:linkedin.com/posts hiring "ai engineer" Netherlands & Belgium' && g.searchParams.get("tbs") === "qdr:w");
  const [page] = await Promise.all([c.waitForEvent("page"), link(/^Data scientist/, /^Google$/).click()]); await page.close(); await p.waitForSelector("a.done"); ok("tick for today", (await p.locator("a.done").innerText()).includes("opened today") && await p.locator("a.done").count() === 1);
  await p.reload(); await enter(p); await p.waitForSelector("#jobs .job"); await go(p, "find"); ok("choice and tick stay", await p.inputValue("#country") === "Netherlands & Belgium" && await p.locator("a.done").count() === 1); await p.screenshot({path: shots + "/find.png"});
  ok("find: nothing else called " + other, other.length === 0); ok("find: no errors " + errors, errors.length === 0); await c.close();
}

async function add(b) {
  let state = 0, sent = null, refuse = false;
  const api = {"/actions/workflows/scan.yml/dispatches": q => { if (refuse) return 401; sent = JSON.parse(q.postData()); return {workflow_run_id: 7, run_url: "", html_url: ""}; }, "/actions/runs/7": () => ({status: state++ ? "completed" : "in_progress", conclusion: "success"}),
    "/contents/list.page?ref=state": () => { const v = JSON.parse(open(file("after.page"))); v.added[0].id = JSON.parse(open(Buffer.from(sent.inputs.post, "base64"))).id; return seal(JSON.stringify(v)); }};
  const {c, p, other, errors, github} = await world(b, {viewport: {width: 1100, height: 900}, deviceScaleFactor: 2, api}); await enter(p, PW, true); await p.waitForSelector("#jobs .job"); await go(p, "add");
  ok("last results, html stays text", (await p.innerText("#added")).includes("A link <b>without</b> text") && (await p.innerText("#added")).includes("LinkedIn does not allow programs"));
  const text = "We are hiring in Bengaluru 🚀 ü\nApply: https://forms.gle/madeupShort1"; await p.fill("#text", text); await p.click("text=Check this post"); await p.waitForSelector("text=Please save a token first");
  ok("no token: the help opens and the text stays", await p.isVisible("#token") && await p.inputValue("#text") === text && github.length === 0);
  const t = new URL(await p.getAttribute("#token-link", "href")); ok("ready-made form for the token", t.pathname === "/settings/personal-access-tokens/new" && t.searchParams.get("actions") === "write" && t.searchParams.get("target_name") === "example" && [...t.searchParams.keys()].length === 5);
  await p.fill("#token", "github_pat_madeup"); await p.click("text=Save token"); await p.waitForSelector("text=The token is saved."); const kept = await p.evaluate(() => JSON.stringify(localStorage)); ok("the token is stored only encrypted", kept.includes("hiring-posts.token") && !kept.includes("github_pat"));
  await p.screenshot({path: shots + "/add.png"}); await p.click("text=Check this post"); await p.waitForSelector("text=Done. 2 jobs found.", {timeout: 20000});
  ok("start of the workflow", github[0][0] === "POST" && github[0][2].authorization === "Bearer github_pat_madeup" && sent.ref === "main" && sent.inputs.mode === "paste" && Object.keys(sent.inputs).length === 2);
  const box = Buffer.from(sent.inputs.post, "base64"); ok("the post arrives encrypted and whole", box.length === 2048 + 28 && JSON.parse(open(box)).text === text && !sent.inputs.post.includes("hiring"));
  fs.writeFileSync(path.join(data, "sent.txt"), sent.inputs.post);
  ok("the list is read without the token", github.filter(x => x[1].startsWith("/contents")).every(x => !x[2].authorization) && await p.inputValue("#text") === "");
  await p.click("text=Show 2 jobs"); ok("the cards of this post", await p.isVisible("#jobs-tab") && await p.locator("#jobs .job").count() === 2 && (await p.innerText("#jobs")).includes("Pasted ML Engineer")); await p.click("text=Show all jobs"); ok("all jobs again", await number(p) === 46);
  await go(p, "add"); refuse = true; await p.fill("#text", "another post"); await p.click("text=Check this post"); await p.waitForSelector("text=GitHub refused the token"); ok("refused token", await p.inputValue("#text") === "another post");
  await p.fill("#text", crypto.randomBytes(19900).toString("hex").slice(0, 39800)); refuse = false; state = 0; const calls = github.length; await p.click("text=Check this post"); await p.waitForFunction(() => /Done|too long/.test(document.getElementById("progress").textContent), null, {timeout: 20000}); ok("the longest text fits into GitHub's limit", github.length > calls && sent.inputs.post.length < 65535);
  await p.click("text=Remove token"); ok("token removed", !(await p.evaluate(() => JSON.stringify(localStorage))).includes("token")); ok("add: nothing else called " + other, other.length === 0); ok("add: no errors " + errors, errors.length === 0); await c.close();
}

async function phone(b) {
  const {deviceScaleFactor, defaultBrowserType, ...small} = devices["iPhone 13"], m = await world(b, {...small, deviceScaleFactor: 2, address: "?title=Form&text=" + encodeURIComponent("Look at this") + "&url=" + encodeURIComponent("https://forms.gle/madeupShort1")}), p = m.p;
  ok("phone: a shared link leaves the address", p.url() === SITE); await enter(p); await p.waitForSelector("#add-tab:visible"); ok("phone: a shared form stands in the field", await p.inputValue("#text") === "Form\nLook at this\nhttps://forms.gle/madeupShort1");
  for (const tab of ["add", "find", "jobs"]) { await go(p, tab); ok(`phone: ${tab} without sideways scroll`, await narrow(p)); await p.screenshot({path: `${shots}/phone-${tab}.png`}); }
  ok("phone: the first job is on the first screen", (await p.locator("#jobs > .job").first().boundingBox()).y < 450 && await p.isHidden("#where")); await p.click("#filter"); await p.click("#where >> text=India"); ok("phone: filters open on demand", (await p.innerText("#filter")) === "Filters (1)" && await narrow(p)); await p.screenshot({path: shots + "/phone-filters.png"});
  const bar = await p.locator("#tabs").boundingBox(), height = p.viewportSize().height; ok("phone: tabs at the bottom", Math.abs(bar.y + bar.height - height) < 2);
  await p.locator("#jobs > .job").first().getByRole("button", {name: "Read text"}).click(); await p.waitForSelector("#ad-save:visible"); ok("phone: dialog without sideways scroll", await narrow(p)); await p.click("#ad-close");
  await p.reload(); await p.waitForTimeout(400); ok("phone: not remembered without the tick", await p.isVisible("#gate")); ok("phone: no errors " + m.errors, m.errors.length === 0); await m.c.close();
  const dark = await world(b, {...small, deviceScaleFactor: 2, colorScheme: "dark"}); await enter(dark.p); await dark.p.waitForSelector("#jobs .job"); await dark.p.screenshot({path: shots + "/phone-dark.png"}); ok("dark: other colours", await dark.p.evaluate(() => getComputedStyle(document.body).backgroundColor) === "rgb(15, 18, 32)"); await dark.c.close();
}

async function states(b) {
  const empty = await world(b, {list: "empty.page"}); await enter(empty.p); await empty.p.waitForSelector("#app:visible"); ok("before the first search", (await empty.p.innerText("#count")).startsWith("No jobs yet") && empty.errors.length === 0); await empty.c.close();
  const none = await world(b, {list: "nothing"}); await enter(none.p); await none.p.waitForSelector("text=GitHub does not show the list yet"); ok("before the set-up", await none.p.isHidden("#app")); await none.c.close();
  const late = await world(b, {list: "silent.page", run: JSON.stringify({last: new Date(Date.now() - 5 * HOUR).toISOString()})}); await late.p.evaluate(t => localStorage.setItem("hiring-posts.visits", JSON.stringify([t, t])), new Date(Date.now() - 72 * HOUR).toISOString());
  await enter(late.p); await late.p.waitForSelector("#status.late"); ok("late search is told", (await late.p.innerText("#status")).startsWith("Last search 5 h ago, the timer does not run.")); ok("notice when Claude is silent", await late.p.isVisible("#silent")); ok("New since the visit before", (await views(late.p)).includes("New 3")); await late.c.close();
}

async function neighbours(b) {                                     // Job Radar and this site share the storage of one browser
  if (!radarDocs) return console.log("--   side by side with Job Radar: not asked for");
  const {c, p, errors} = await world(b); await enter(p, PW, true); await p.waitForSelector("#jobs .job"); await p.locator("#jobs > .job").first().getByRole("button", {name: "Hide"}).click(); const mine = await views(p);
  const r = await c.newPage(); r.on("pageerror", e => errors.push(e.message)); await r.goto(HOME + "job-radar/"); await r.fill("#password", PW); await r.check("#remember"); await r.click("text=Open"); await r.waitForSelector("#jobs .job"); const theirs = flat(await r.innerText("#mark"));
  await r.locator("#jobs > .job").first().getByRole("button", {name: "Hide"}).click(); await p.reload(); await p.waitForSelector("#jobs .job"); ok("side by side: own marks", await views(p) === mine && flat(await r.innerText("#mark")) !== theirs);
  await p.click("#lock"); await r.reload(); await r.waitForSelector("#jobs .job"); ok("side by side: a lock here does not lock Job Radar", await p.isVisible("#gate")); ok("side by side: no errors " + errors, errors.length === 0); await c.close();
}

(async () => {
  const b = await chromium.launch();
  await Promise.all([jobs, find, add, phone, states, neighbours].map(part => part(b).catch(e => ok(`${part.name}: ${e.message.split("\n").slice(0, 3).join(" ")}`, false))));
  await b.close(); console.log(bad ? `${bad} BAD` : "all good"); process.exit(bad ? 1 : 0);
})();
