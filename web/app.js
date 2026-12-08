// HIRED felület – sima JavaScript, build lépés nélkül.
// A szerver eseményeit (SSE) élőben rajzolja ki: ügynökök állapota, körök, eredmény.

const $ = (id) => document.getElementById(id);

const AGENTS = [
  { id: "scout", name: "Állásfelderítő", role: "értesítő e-mailek vagy weboldalak" },
  { id: "analyzer", name: "Hirdetéselemző", role: "követelmények, kulcsszavak" },
  { id: "matcher", name: "Illesztő", role: "bizonyíték vagy hiány" },
  { id: "writer", name: "Író", role: "átírja a CV-t és a levelet", loop: true },
  { id: "fact_checker", name: "Tényellenőr", role: "kitalált állítások kiszűrése", loop: true },
  { id: "critic", name: "HR-kritikus", role: "1–10 pont, indoklással", loop: true },
  { id: "proofreader", name: "Nyelvi ellenőr", role: "helyesírás, nyelvtan, fordítás", after: true },
];
const PROOF_KIND = { helyesiras: "helyesírás", nyelvtan: "nyelvtan", kozpontozas: "központozás", forditas: "fordítás" };
const AGENT_NAME = Object.fromEntries(AGENTS.map((agent) => [agent.id, agent.name]));

const STATUS_LABEL = { bizonyitek: "bizonyíték", reszleges: "részleges", hianyzik: "hiányzik" };
const KIND_LABEL = { kotelezo: "kötelező", elony: "előny" };

const state = {
  selectedJob: null,
  result: null,
  proofFixes: [],   // a nyelvi ellenőr beírt javításai (ami csak ettől változott, nem zöld)
  stream: null,
  started: {},      // ügynök → mikor indult (a futásidő kiírásához)
  runStarted: 0,
  scores: [],
  scout: null,      // az állásfelderítés eredménye, hogy a jelentkezési futás alatt is látszódjon
  webSearch: false, // a böngészőügynök keresett-e (a „nincs találat” üzenethez)
  tickerTimer: null,
  running: false,   // fut-e egy futás (egy második Enter/kattintás ne indítson párhuzamosat)
  runId: null,      // a futó futás azonosítója (a megszakításhoz)
  runKind: null,    // "search" (állásfelderítés) vagy "apply" (jelentkezési anyag)
  log: { pages: 0, found: 0, skipped: 0 },  // a böngészési napló összesítője
  autoKeyword: "",  // az önéletrajzból kitöltött keresőszó (a kézzel beírtat nem írjuk felül)
  keywordRequest: 0,
  maxRounds: 3,     // a szerver beállítása; e fölött a kör „javító kör”
  step: 1,          // a varázsló éppen nyitott lépése (1–4)
  maxStep: 1,       // eddig a lépésig lehet előre ugrani
};

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

function roundTitle(round) {
  return round > state.maxRounds ? "Javító kör" : `${round}. kör`;
}

// --- apró segédek ---------------------------------------------------------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  // A FastAPI érvényesítési hibája (422) lista: a felületen az üzenetei jelenjenek meg, ne „[object Object]”.
  const detail = Array.isArray(data.detail) ? data.detail.map((item) => item.msg).join("; ") : data.detail;
  if (!response.ok) throw new Error(detail || `Hiba (${response.status})`);
  return data;
}

// Word-fájl a szerverről (a Markdownból készül), letöltésként.
async function downloadDocx(filename, markdown, title) {
  const response = await fetch("/api/export/docx", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ markdown, title }),
  });
  if (!response.ok) throw new Error(`Hiba (${response.status})`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function seconds(milliseconds) {
  return `${(milliseconds / 1000).toFixed(1).replace(".", ",")} mp`;
}

// Csak http(s) link kerülhet az oldalra: a hirdetések linkje külső (modell, weboldal) adat,
// egy javascript: vagy data: link kattintásra kódot futtatna az oldalunkon.
function safeHref(url) {
  return /^https?:\/\//i.test(url || "") ? url : "#";
}

function escapeHtml(text) {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// Minimális Markdown-megjelenítő (címsor, felsorolás, félkövér). Előbb mindent
// escape-elünk, így a modell kimenete nem tud HTML-t becsempészni az oldalba.
// A classFor minden sorhoz adhat egy CSS-osztályt (a változások kiemeléséhez).
function renderMarkdown(markdown, classFor = () => "") {
  const inline = (text) => escapeHtml(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const attr = (text) => { const name = classFor(text); return name ? ` class="${name}"` : ""; };
  const html = [];
  let inList = false;
  const closeList = () => { if (inList) { html.push("</ul>"); inList = false; } };
  for (const raw of markdown.split("\n")) {
    const line = raw.trim();
    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    if (bullet) {
      if (!inList) { html.push("<ul>"); inList = true; }
      html.push(`<li${attr(bullet[1])}>${inline(bullet[1])}</li>`);
      continue;
    }
    closeList();
    if (heading) html.push(`<h${heading[1].length}${attr(heading[2])}>${inline(heading[2])}</h${heading[1].length}>`);
    else if (line) html.push(`<p${attr(line)}>${inline(line)}</p>`);
  }
  closeList();
  return html.join("");
}

// Két sor akkor „ugyanaz”, ha a jelölések és a szóközök nélkül megegyezik.
function normalizeLine(text) {
  return text.replace(/\*\*/g, "").replace(/^[#\-*•\s]+/, "").replace(/\s+/g, " ").trim().toLowerCase();
}

function lineSet(markdown) {
  return new Set(markdown.split("\n").map(normalizeLine).filter(Boolean));
}

function download(filename, text) {
  const link = el("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

// PDF: a böngésző nyomtatási nézetében csak a kiválasztott dokumentum látszik,
// onnan „Mentés PDF-ként”. Így nem kell hozzá szerveroldali PDF-készítő.
//
// A böngésző a saját élőfejébe/élőlábába kiírná a lap címét és a webcímet (localhost:8000);
// ezt csak 0-s lapmargóval lehet elkerülni. A margót ezért egy táblázat fej- és láblécében lévő
// üres sáv adja, mert a táblázat fejlécét és láblécét a böngésző minden nyomtatott oldalon megismétli.
function printDocument(markdown, title) {
  const spacer = '<tr><td><div class="print-space"></div></td></tr>';
  $("print-root").innerHTML =
    `<table class="print-page"><thead>${spacer}</thead><tfoot>${spacer}</tfoot>` +
    `<tbody><tr><td>${renderMarkdown(markdown)}</td></tr></tbody></table>`;
  // A „Mentés PDF-ként” ezt ajánlja fel fájlnévnek.
  const previousTitle = document.title;
  document.title = title;
  window.print();
  document.title = previousTitle;
}

function documentTitle(kind, markdown) {
  const name = (markdown.match(/^#\s+(.+)$/m) || [])[1];
  return name ? `${kind} – ${name.replace(/[*_`]/g, "").trim()}` : kind;
}

function reveal(node, block = "start") {
  if ($("follow").checked) node.scrollIntoView({ behavior: "smooth", block });
}

// --- lépésről lépésre (varázsló) ----------------------------------------------

// Egyszerre egy lépés van nyitva; a korábbiak összefoglaló sorként, a későbbiek zárolva látszanak.
// A lépéssor, a blokkok és az alsó sáv mind ebből a függvényből frissül.
function updateNav() {
  const cv = $("cv-text").value.trim();
  const hasPosting = Boolean($("posting-text").value.trim());
  const applying = state.running && state.runKind === "apply";
  const searching = state.running && state.runKind === "search";
  const name = (cv.match(/^#\s+(.+)$/m) || [])[1];
  const job = state.selectedJob;
  const summaries = {
    1: cv ? (name ? name.replace(/[*_`]/g, "").trim() : "Önéletrajz betöltve") : "Még nincs önéletrajz",
    2: job ? [job.title, job.company].filter(Boolean).join(" · ") : hasPosting ? "Beillesztett hirdetés" : "Még nincs hirdetés",
    3: applying ? ($("round-label").textContent || "Fut…") : state.result ? $("round-label").textContent : "Még nem indult",
    4: state.result ? "Igazított önéletrajz, motivációs levél és hiánylista" : "",
  };
  const metas = {
    1: cv ? "kész" : "hiányzik",
    2: searching ? "keresés…" : hasPosting ? "kész" : "keresés vagy beillesztés",
    3: applying ? "fut" : state.result ? "kész" : "7 ügynök",
    4: state.result ? "kész" : "CV, levél, hiánylista",
  };
  ["nav-cv", "nav-posting", "nav-agents", "nav-result"].forEach((id, index) => {
    const n = index + 1;
    const status = n === state.step ? "active" : n <= state.maxStep ? "done" : "locked";
    const link = $(id);
    link.dataset.state = status;
    link.querySelector(".nav-icon").textContent = status === "done" ? "✓" : String(n);
    link.querySelector(".nav-meta").textContent = n === state.step ? "most itt tartasz" : metas[n];
    if (status === "locked") link.setAttribute("aria-disabled", "true");
    else link.removeAttribute("aria-disabled");
    if (status === "active") link.setAttribute("aria-current", "step");
    else link.removeAttribute("aria-current");
    const block = document.querySelector(`[data-block="${n}"]`);
    block.dataset.state = status;
    $(`summary-${n}`).textContent = summaries[n];
  });
  // Alsó sáv: a lépés fő művelete.
  $("wizard-back").hidden = state.step === 1;
  $("wizard-next").hidden = state.step === 2 || state.step === 4;
  $("apply").hidden = state.step !== 2;
  $("wizard-next").textContent = state.step === 1 ? "Tovább: álláshirdetés →" : "Tovább: kész anyag →";
  $("wizard-next").disabled = state.step === 3 && !state.result;
  $("wizard-info").textContent = state.step === 2 && job
    ? `Kiválasztva: ${[job.title, job.company].filter(Boolean).join(" · ")}`
    : `${state.step}. lépés a 4-ből`;
}

function goStep(step) {
  state.step = step;
  state.maxStep = Math.max(state.maxStep, step);
  $("form-error").textContent = "";
  updateNav();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function setHeadline(title, sub) {
  if (!title) return;
  $("headline").textContent = title;
  $("headline-sub").textContent = sub || "";
}

// Az ügynökpanel pontszámköre: a HR-kritikus utolsó pontszáma, a célpontszám jelével.
function showRunScore(score, target) {
  const ring = $("run-ring");
  ring.classList.remove("pending", "low", "mid", "high");
  if (score === null) {
    ring.classList.add("pending");
    ring.style.setProperty("--value", "0");
    $("run-ring-value").textContent = "–";
    $("run-rounds").textContent = "";
    return;
  }
  ring.classList.add(score >= target ? "high" : score >= 6 ? "mid" : "low");
  ring.style.setProperty("--value", String(score * 10));
  $("run-ring-value").textContent = String(score);
  $("run-rounds").textContent = `körök: ${state.scores.join(" → ")}`;
}

// --- lebegő állapotsáv ----------------------------------------------------

function ticker(text, mode) {
  clearTimeout(state.tickerTimer);
  const bar = $("ticker");
  bar.hidden = false;
  bar.dataset.mode = mode;
  $("ticker-text").textContent = text;
  $("ticker-scores").textContent = state.scores.join(" → ");
  if (mode !== "running") state.tickerTimer = setTimeout(() => { bar.hidden = true; }, 8000);
}

// --- ügynöksáv ------------------------------------------------------------

// Az első három ügynök egy sorban, a hurokban dolgozó három közös keretben, a nyelvi ellenőr a hurok után.
function drawPipeline() {
  const pipeline = $("pipeline");
  pipeline.replaceChildren();
  const loop = el("div", "loop-group");
  loop.append(el("span", "loop-tag", "Hurok · író, tényellenőr, HR-kritikus"));
  const after = [];
  AGENTS.forEach((agent, index) => {
    const box = el("div", "agent");
    box.id = `agent-${agent.id}`;
    box.dataset.number = String(index + 1);
    box.append(
      el("span", "num", String(index + 1)),
      el("span", "time"),
      el("div", "name", agent.name),
      el("div", "role", agent.role),
      el("div", "detail"),
    );
    if (agent.after) {
      after.push(box);
      return;
    }
    const target = agent.loop ? loop : pipeline;
    if (target === loop ? loop.children.length > 1 : index > 0) target.append(el("span", "connector", "→"));
    target.append(box);
  });
  pipeline.append(el("span", "connector", "→"), loop);
  for (const box of after) pipeline.append(el("span", "connector", "→"), box);
}

function setAgent(id, status, detail, timeText) {
  const box = $(`agent-${id}`);
  if (!box) return;
  box.classList.remove("running", "done");
  if (status) box.classList.add(status);
  box.querySelector(".num").textContent = status === "done" ? "✓" : box.dataset.number;
  box.querySelector(".detail").textContent = detail || "";
  box.querySelector(".detail").title = detail || "";
  const time = box.querySelector(".time");
  if (status === "running") {
    state.started[id] = performance.now();
    time.textContent = "";
  } else if (status === "done") {
    time.textContent = timeText || (state.started[id] ? seconds(performance.now() - state.started[id]) : "");
  } else {
    time.textContent = "";
  }
}

// Futás közben a dolgozó ügynök dobozán másodpercre pontosan látszik, mióta dolgozik, és ha
// sokáig vár a modellre, a lebegő sáv ki is írja – ne tűnjön úgy, mintha beragadt volna.
const SLOW_AFTER_MS = 45000;
setInterval(() => {
  for (const box of document.querySelectorAll(".agent.running")) {
    const started = state.started[box.id.replace("agent-", "")];
    if (!started) continue;
    const elapsed = performance.now() - started;
    box.querySelector(".time").textContent = `${Math.floor(elapsed / 1000)} mp…`;
    const text = $("ticker-text");
    if (elapsed > SLOW_AFTER_MS && state.running && !text.textContent.includes("lassan válaszol")) {
      text.textContent += " – a modell lassan válaszol, várok rá (megszakíthatod)";
    }
  }
}, 1000);

function resetRunView({ keepRecommendations }) {
  drawPipeline();
  $("run-error").textContent = "";
  $("round-label").textContent = "";
  $("round-label").classList.remove("done");
  if (!keepRecommendations) $("recommendations").replaceChildren();
  for (const id of ["match-card", "rounds-card", "result-card"]) $(id).hidden = true;
  $("rounds").replaceChildren();
  $("match-table").querySelector("tbody").replaceChildren();
  state.result = null;
  state.proofFixes = [];
  state.scores = [];
  state.started = {};
  state.runStarted = performance.now();
  showRunScore(null);
  updateNav();
}

// --- állásfelderítés ------------------------------------------------------

function showRecommendations(event) {
  const list = $("recommendations");
  list.replaceChildren();
  if (!event.jobs.length) {
    list.append(el("p", "hint", state.webSearch
      ? "Nincs találat ezekkel a feltételekkel. Próbálj tágabb szűrőt (pl. munkavégzés: Mindegy) vagy másik keresőszót, esetleg a cég „Karrier” oldalának címét."
      : "Nem találtam hirdetést az értesítőkben."));
    return;
  }
  list.append(el("p", "hint", `${event.total} hirdetésből a legjobb ${event.jobs.length}:`));
  $("browser-log-wrap").open = false;  // a lista a lényeg; a napló összecsukva megmarad
  for (const job of event.jobs) {
    const card = el("div", "job");
    const info = el("div");
    const meta = el("div", "meta", [job.company, job.location].filter(Boolean).join(" · "));
    if (job.location_note) meta.append(meta.textContent ? " · " : "", el("span", "warn", job.location_note));
    if (job.source !== "web" && job.has_saved_text === false) {
      meta.append(meta.textContent ? " · " : "", el("span", "warn", "csak cím – a hirdetés szövegét be kell másolni"));
    }
    if (job.source === "web" || (job.has_saved_text === false && /^https:\/\/www\.linkedin\.com\//.test(job.url || ""))) {
      const link = el("a", "", "megnyitás ↗");
      link.href = safeHref(job.url);
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      meta.append(meta.textContent ? " · " : "", link);
    }
    const title = el("div", "title", job.title);
    if (job.remote) title.append(el("span", "pill remote", "távmunka / home office"));
    info.append(title, meta, el("div", "reason", job.reason));
    const choose = el("button", "button", "Ezt választom");
    choose.addEventListener("click", () => selectJob(job, card));
    const score = el("div", "score", String(job.score));
    score.title = "Gyors illeszkedési pontszám (0–100)";
    card.append(score, info, choose);
    list.append(card);
  }
}

async function selectJob(job, card) {
  document.querySelectorAll(".job").forEach((node) => node.classList.remove("selected"));
  card.classList.add("selected");
  state.selectedJob = job;
  $("form-error").textContent = "";
  setHeadline(job.title, [job.company, job.location].filter(Boolean).join(" · "));
  if (job.source === "web") {
    // A böngészőügynök megnyitja a hirdetés oldalát, és kiolvassa a szövegét.
    const posting = $("posting-text");
    posting.value = "";
    posting.placeholder = "A böngészőügynök beolvassa a hirdetést…";
    card.classList.add("loading");
    try {
      const page = await api("/api/postings/fetch", { url: job.url });
      if (state.selectedJob !== job) return;
      posting.value = page.text;
      if (!page.is_job_posting) $("form-error").textContent = "Ez az oldal nem tűnik egyetlen hirdetésnek – nézd át a szöveget.";
    } catch (error) {
      if (state.selectedJob === job) $("form-error").textContent = `${error.message} Nyisd meg a hirdetést, és másold be a szövegét.`;
    } finally {
      card.classList.remove("loading");
      posting.placeholder = "A hirdetés teljes szövege.";
      updateNav();
    }
    return;
  }
  try {
    $("posting-text").value = (await api(`/api/postings/${encodeURIComponent(job.id)}`)).text;
  } catch {
    // Az értesítő csak címet és linket tartalmaz; a teljes szöveget a felhasználó másolja be.
    $("posting-text").value = "";
    $("form-error").textContent = "Ehhez a hirdetéshez nincs elmentett szöveg – nyisd meg a LinkedInen, és másold be.";
  }
  updateNav();
}

// A böngészési napló: oldalanként mit nézett meg az ügynök, és mennyi hirdetést talált.
// (A találati oldalak címe a Profession.hu-n mind ugyanaz, ezért nem azt írjuk ki linkként.)
function showBrowserStep(event) {
  const host = (() => { try { return new URL(event.url).hostname.replace(/^www\./, ""); } catch { return ""; } })();
  const item = el("li");
  const page = el("span", "page", `${host || "oldal"} · ${event.keyword ? `„${event.keyword}” · ` : ""}${event.step}. találati oldal`);
  const link = el("a", "", "↗");
  link.href = safeHref(event.url);
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.title = `Az oldal megnyitása: ${event.url}`;
  page.append(link);
  const found = el("span", "found");
  found.append(el("b", "", `+${event.found} új`));
  if (event.skipped) found.append(` · ${event.skipped} kiszűrve`);
  item.append(el("span", "step", `${event.step}.`), page, found);
  if (event.note) item.append(el("span", "note", event.note));
  $("browser-log").append(item);
  state.log.pages += 1;
  state.log.found += event.found;
  state.log.skipped += event.skipped || 0;
  const { pages, found: total, skipped } = state.log;
  $("browser-log-wrap").hidden = false;
  $("browser-log-summary").textContent =
    `Böngészési napló: ${pages} oldal, ${total} hirdetés` + (skipped ? `, ${skipped} kiszűrve (szűrők)` : "");
}

// --- követelmények és illesztés --------------------------------------------

function showAnalysis({ analysis }) {
  const card = $("match-card");
  card.hidden = false;
  setHeadline(analysis.title, analysis.company);
  $("analysis-meta").textContent =
    `${analysis.title}${analysis.company ? " – " + analysis.company : ""} · szint: ${analysis.level} · ` +
    `nyelv: ${analysis.language} · kulcsszavak: ${analysis.keywords.join(", ") || "–"}`;
  $("match-summary").textContent = "";
  const body = $("match-table").querySelector("tbody");
  body.replaceChildren();
  for (const requirement of analysis.requirements) {
    const row = el("tr");
    row.id = `req-${requirement.id}`;
    const kind = el("td");
    kind.append(el("span", `pill ${requirement.kind}`, KIND_LABEL[requirement.kind]));
    const pending = el("td", "pending", "…");
    pending.colSpan = 3;
    row.append(el("td", "", requirement.text), kind, pending);
    body.append(row);
  }
  reveal(card);
}

function showMatch({ table }) {
  $("match-summary").textContent = table.summary;
  for (const match of table.rows) {
    const row = $(`req-${match.requirement_id}`);
    if (!row) continue;
    row.lastChild.remove();
    const status = el("td");
    status.append(el("span", `pill ${match.status}`, STATUS_LABEL[match.status]));
    row.append(status, el("td", "", match.evidence || "–"), el("td", "", match.suggestion));
  }
}

// --- körök: író → tényellenőr → HR-kritikus --------------------------------

function roundCard(round) {
  let card = $(`round-${round}`);
  if (card) return card;
  const rounds = $("rounds");
  if (rounds.children.length) rounds.append(el("div", "arrow", "→"));
  card = el("div", "round pending");
  card.id = `round-${round}`;
  const head = el("div", "head");
  const gauge = el("div", "gauge");
  // Ugyanaz az SVG Activity-gyűrű, mint a #run-ring (állandó jelölés, nincs benne külső adat).
  gauge.innerHTML = '<svg viewBox="0 0 100 100" aria-hidden="true"><circle class="ring-track" cx="50" cy="50" r="42"></circle>'
    + '<circle class="ring-fill" cx="50" cy="50" r="42" pathLength="100"></circle></svg><span>…</span>';
  const heading = el("div");
  heading.append(el("div", "title", roundTitle(round)), el("p", "summary", "Folyamatban…"));
  head.append(gauge, heading);
  card.append(head);
  rounds.append(card);
  return card;
}

// Egy kör kártyáján belül az egyes ügynökök munkája külön blokkban jelenik meg.
function stage(round, agent) {
  const card = roundCard(round);
  let block = card.querySelector(`[data-stage="${agent}"]`);
  if (!block) {
    block = el("div", "stage");
    block.dataset.stage = agent;
    block.append(el("div", "stage-title", AGENT_NAME[agent]));
    card.append(block);
  }
  return block;
}

function startRound({ round }) {
  $("round-label").textContent = roundTitle(round);
  for (const id of ["writer", "fact_checker", "critic"]) setAgent(id, "", "");
  const card = roundCard(round);
  $("rounds-card").hidden = false;
  if (round === 1) reveal($("rounds-card"));
  else reveal(card, "nearest");
}

function showPlanted(event) {
  stage(event.round, "fact_checker").append(
    el("div", "planted", `Demó – szándékosan beültetett, kitalált állítás az író tervezetében: „${event.text}”`),
  );
}

function showWriterRemoved(event) {
  const block = stage(event.round, "writer");
  block.append(el("div", "hint", "Kihagyva az eredetiből (az író szerint nincs köze a hirdetéshez):"));
  for (const item of event.items) {
    const row = el("div", "omitted");
    row.append(el("span", "", item.text), el("span", "why", item.reason));
    block.append(row);
  }
}

function showFactcheck(event) {
  const block = stage(event.round, "fact_checker");
  for (const item of event.wrongly_removed || []) {
    const row = el("div", "restore");
    row.append(el("span", "", "Tévesen kihagyva, vissza kell tenni: "), el("strong", "", item.text), el("span", "why", item.reason));
    block.append(row);
  }
  for (const issue of event.letter_issues || []) {
    block.append(el("div", "restore", `Levél – javítandó a következő körben: ${issue}`));
  }
  if (!event.unsupported.length) {
    block.append(el("div", "fc-ok", "Minden állítás visszakereshető az eredeti önéletrajzban."));
    return;
  }
  for (const claim of event.unsupported) {
    const removed = el("div", "removed");
    removed.append(
      el("span", "", `Törölve (${claim.where === "cv" ? "önéletrajz" : "levél"}): `),
      el("del", "", claim.text),
      el("span", "why", claim.reason),
    );
    block.append(removed);
  }
}

function showReview(event) {
  state.scores.push(event.overall);
  const card = roundCard(event.round);
  const level = event.overall >= event.target ? "high" : event.overall >= 6 ? "mid" : "low";
  card.className = `round ${level}`;
  const gauge = card.querySelector(".gauge");
  gauge.style.setProperty("--value", String(event.overall * 10));
  gauge.title = `${event.overall} / 10`;
  gauge.querySelector("span").textContent = String(event.overall);
  card.querySelector(".summary").textContent = event.review.summary;

  const block = stage(event.round, "critic");
  for (const item of event.review.criteria) {
    const criterion = el("div", "criterion");
    const label = el("div", "label");
    label.append(el("span", "", item.criterion), el("strong", "", String(item.score)));
    const bar = el("div", "bar");
    const fill = el("span");
    fill.style.width = `${item.score * 10}%`;
    bar.append(fill);
    criterion.append(label, bar, el("div", "why", item.reasoning));
    block.append(criterion);
  }
  if (event.review.improvements.length) {
    const list = el("ul");
    for (const improvement of event.review.improvements) list.append(el("li", "", improvement));
    block.append(el("div", "hint", "Javaslatok az írónak a következő körre:"), list);
  }
  $("ticker-scores").textContent = state.scores.join(" → ");
  showRunScore(event.overall, event.target);
}

// Végső pontozás a végleges anyagon (a záró ellenőrzés, a visszaírás és a nyelvi ellenőr után): a
// pontszámkör ezt mutatja, a körök kártyái maradnak, az utolsó kártyára egy sor kerül róla.
function showFinalReview(event) {
  showRunScore(event.overall, event.target);
  $("run-rounds").textContent += event.skipped
    ? ` · végső pontozás kimaradt, a legjobb kör: ${event.overall}`
    : ` · végleges anyag: ${event.overall}`;
  const cards = document.querySelectorAll(".round");
  if (!cards.length) return;
  const block = stage(cards[cards.length - 1].id.replace("round-", ""), "critic");
  if (event.skipped) {
    block.append(el("div", "restore", `A végső pontozás kimaradt (a modell nem válaszolt időben, vagy hibázott): a legjobb kör pontszáma (${event.overall}/10) maradt.`));
    return;
  }
  block.append(el("div", "note", `Végső pontozás a végleges anyagon: ${event.overall}/10. ${event.review.summary}`));
}

// --- kész anyag -----------------------------------------------------------

function showResult(event) {
  state.result = event;
  const card = $("result-card");
  card.hidden = false;

  // Változások: az igazítottban kiemeljük, ami az eredetiben nem szerepelt szó szerint,
  // az eredetiben pedig azt, ami az igazítottból kimaradt.
  // A nyelvi ellenőr javításait az eredetin is elvégezzük: ami csak ettől tér el (elírás, írásjel),
  // az nem átírt sor.
  const original = $("cv-text").value;
  const fixes = state.proofFixes.filter((item) => item.where === "cv" && item.original);
  const proofed = (line) => fixes.reduce((text, item) => text.split(item.original).join(item.corrected), line);
  const rawOriginalLines = lineSet(original);
  const originalLines = new Set(original.split("\n").map((line) => normalizeLine(proofed(line))).filter(Boolean));
  const tailoredLines = lineSet(event.cv_markdown);
  $("original-cv").innerHTML = renderMarkdown(original, (line) => (tailoredLines.has(normalizeLine(proofed(line))) ? "" : "dropped"));
  $("tailored-cv").innerHTML = renderMarkdown(event.cv_markdown, (line) => (originalLines.has(normalizeLine(line)) ? "" : "added"));
  const added = [...tailoredLines].filter((line) => !originalLines.has(line)).length;
  const dropped = [...originalLines].filter((line) => !tailoredLines.has(line)).length;
  const proofOnly = [...tailoredLines].filter((line) => originalLines.has(line) && !rawOriginalLines.has(line)).length;
  $("diff-stats").textContent = `${added} új vagy átírt sor · ${dropped} kimaradt sor`
    + (proofOnly ? ` · ${proofOnly} sorban csak nyelvi javítás (nincs kiemelve)` : "");
  const omitted = $("omitted");
  omitted.replaceChildren();
  const restoredItems = event.restored_items || [];
  if (event.removed_items.length || event.still_missing.length || restoredItems.length) {
    omitted.append(el("div", "stage-title", "Kihagyott elemek az eredetiből"));
    if (!event.removed_items.length) omitted.append(el("div", "omitted", "Az író semmit nem hagyott ki."));
    for (const item of event.removed_items) {
      const row = el("div", "omitted");
      row.append(el("span", "", item.text), el("span", "why", item.reason));
      omitted.append(row);
    }
    for (const item of restoredItems) {
      const row = el("div", "restore");
      row.append(el("span", "", "A modell kihagyta, a kód szó szerint visszaírta: "), el("strong", "", item.text));
      omitted.append(row);
    }
    for (const item of event.still_missing) {
      const row = el("div", "restore");
      row.append(el("span", "", "Kapcsolódik a hirdetéshez, mégis kimaradt – tedd vissza kézzel: "), el("strong", "", item.text));
      omitted.append(row);
    }
  }

  $("letter").innerHTML = renderMarkdown(event.cover_letter_markdown);
  // Ha a levél a körök után is túl rövid, vagy a saját levél egy gondolata kimaradt: jól látható jelzés.
  for (const warning of event.letter_warnings || []) {
    $("letter").prepend(el("div", "restore", `Figyelem: ${warning} Nézd át, vagy futtasd újra.`));
  }
  const gaps = $("gaps");
  gaps.replaceChildren();
  if (!event.gaps.length) gaps.append(el("li", "", "Minden követelményre van bizonyíték az önéletrajzban."));
  for (const gap of event.gaps) {
    const item = el("li");
    const head = el("div", "row");
    head.append(
      el("span", `pill ${gap.status}`, STATUS_LABEL[gap.status]),
      el("span", `pill ${gap.kind}`, KIND_LABEL[gap.kind]),
      el("strong", "", gap.requirement),
    );
    item.append(head, el("div", "suggestion", gap.suggestion));
    gaps.append(item);
  }
  $("gaps-count").textContent = event.gaps.length ? String(event.gaps.length) : "";

  // A megtartott változat a legjobb kör eredménye, nem feltétlenül az utolsóé. A végső pontszám a
  // végleges anyagra szól; ha a végső pontozás kimaradt, a legjobb kör pontszáma.
  const last = event.scores[event.scores.length - 1];
  const best = event.best_round_score ?? event.final_score ?? last;
  const final = event.final_score ?? best;
  const kept = best !== last ? ` · a legjobb (${best} pontos) kör változata maradt` : "";
  const finalText = event.final_review_skipped
    ? ` · a végső pontozás kimaradt, a legjobb kör pontszáma: ${final}`
    : ` · végleges anyag: ${final}/10`;
  $("round-label").textContent = event.reached_target
    ? `Kész: ${event.scores.join(" → ")}${kept}${finalText} (elérte a ${event.target}-at)`
    : `Kész: ${event.scores.join(" → ")}${kept}${finalText} (a ${event.target} pontot nem érte el)`;
  $("round-label").classList.add("done");
  goStep(4);
}

// A javítás teljes szövege jön (az összehasonlításhoz kell); kiírni csak az elejét.
const clip = (text, limit = 140) => (text.length <= limit ? text : `${text.slice(0, limit - 1)}…`);

// Nyelvi ellenőr: a beírt javítások, a jelzett (nem javított) sorok és az elvetett javaslatok az
// utolsó kör kártyáján.
function showProofread(e) {
  state.proofFixes = e.applied;
  const cards = document.querySelectorAll(".round");
  if (!cards.length) return;
  const block = stage(cards[cards.length - 1].id.replace("round-", ""), "proofreader");
  if (e.skipped) {
    block.append(el("div", "restore", "A modell nem válaszolt időben: csak a szabályalapú javítások (írásjel, szóköz, ismétlődő szó, címek nyelve) futottak le."));
  }
  if (!e.applied.length && !e.warnings.length && !e.removed.length && !e.skipped) {
    block.append(el("div", "fc-ok", "Nem talált helyesírási, nyelvtani vagy fordítási hibát."));
  }
  for (const item of e.applied) {
    const row = el("div", "proof-fix");
    const where = item.where === "level" ? "levél" : "önéletrajz";
    row.append(
      el("span", "proof-kind", `${PROOF_KIND[item.kind] || item.kind} · ${where}`),
      el("del", "", clip(item.original)),
      el("span", "proof-arrow", "→"),
      el("ins", "", clip(item.corrected)),
      el("span", "why", item.reason),
    );
    block.append(row);
  }
  for (const text of e.warnings) block.append(el("div", "restore", text));
  for (const claim of e.removed) {
    const removed = el("div", "removed");
    removed.append(el("span", "", "Javítás után törölve: "), el("del", "", claim.text), el("span", "why", claim.reason));
    block.append(removed);
  }
  if (e.rejected.length) {
    const list = el("details", "proof-rejected");
    list.append(el("summary", "", `${e.rejected.length} javaslatot a kód nem írt be (új tényt hozott volna, vagy nem találta a szövegben)`));
    for (const item of e.rejected) list.append(el("div", "omitted", `„${clip(item.original)}” → „${clip(item.corrected)}” – ${item.reason}`));
    block.append(list);
  }
}

// --- eseményfolyam --------------------------------------------------------

const HANDLERS = {
  agent_start: (e) => {
    setAgent(e.agent, "running", e.detail);
    ticker(`${e.round ? `${roundTitle(e.round)} · ` : ""}${AGENT_NAME[e.agent]} – ${e.detail}`, "running");
  },
  agent_done: (e) => {
    setAgent(e.agent, "done", e.detail);
    if (e.agent === "scout") state.scout = { detail: e.detail, time: $("agent-scout").querySelector(".time").textContent };
    if (e.agent === "writer" && e.round) stage(e.round, "writer").append(el("div", "note", e.detail));
  },
  browser_step: showBrowserStep,
  round_start: startRound,
  recommendations: showRecommendations,
  analysis: showAnalysis,
  match: showMatch,
  planted: showPlanted,
  factcheck: showFactcheck,
  writer_removed: showWriterRemoved,
  final_check: (e) => {
    const cards = document.querySelectorAll(".round");
    if (!cards.length) return;
    const round = cards[cards.length - 1].id.replace("round-", "");
    const block = stage(round, "fact_checker");
    if (e.skipped) {
      block.append(el("div", "restore", "Záró ellenőrzés kihagyva: a modell nem válaszolt időben. A körben már ellenőrzött változat maradt."));
    }
    if (!e.unsupported.length) {
      if (!e.skipped) block.append(el("div", "fc-ok", "Záró ellenőrzés a végleges anyagon: minden állítás igazolható."));
      return;
    }
    for (const claim of e.unsupported) {
      const removed = el("div", "removed");
      removed.append(el("span", "", "Záró ellenőrzés – törölve: "), el("del", "", claim.text), el("span", "why", claim.reason));
      block.append(removed);
    }
  },
  auto_restored: (e) => {
    const cards = document.querySelectorAll(".round");
    if (!cards.length) return;
    const block = stage(cards[cards.length - 1].id.replace("round-", ""), "fact_checker");
    for (const item of e.items) {
      const row = el("div", "restore");
      row.append(el("span", "", "A modell nem tette vissza, a kód szó szerint visszaírta: "), el("strong", "", item.text));
      block.append(row);
    }
  },
  proofread: showProofread,
  review: showReview,
  final_review: showFinalReview,
  result: showResult,
  keyword: (e) => {
    $("web-keyword").value = e.keyword;
    state.autoKeyword = e.keyword;
    const others = (e.alternatives || []).map((k) => `„${k}”`).join(", ");
    $("keyword-note").textContent = `Keresőszó az önéletrajzod alapján: „${e.keyword}”`
      + (others ? `, és a rokon keresőszavak: ${others}` : "")
      + `${e.reason ? ` – ${e.reason}` : "."} Ha saját keresőszót írsz be, pontosan arra keresek.`;
  },
  error: (e) => {
    if (state.runKind === "search") $("form-error").textContent = e.message;
    else $("run-error").textContent = e.message;
  },
};

// Futás közben látszik a „Megszakítás” gomb: keresésnél a keresőpanelen (pl. a szűrők
// módosításához), jelentkezési futásnál az ügynökök kártyáján.
function showRunning(kind) {
  $("search-running").hidden = kind !== "search";
  $("cancel-run").hidden = kind !== "apply";
  $("cancel-search").disabled = false;
  $("cancel-run").disabled = false;
}

async function cancelRun() {
  if (!state.runId) return;
  $("cancel-search").disabled = true;
  $("cancel-run").disabled = true;
  $("search-running-text").textContent = "Megszakítás…";
  try {
    await api(`/api/runs/${encodeURIComponent(state.runId)}/cancel`, {});
  } catch (error) {
    $("form-error").textContent = error.message;
  }
}

function listen(runId, buttons) {
  if (state.stream) state.stream.close();
  buttons.forEach((button) => { button.disabled = true; });
  state.runId = runId;
  showRunning(state.runKind);
  const finish = (errorMessage, cancelled = false) => {
    stream.close();
    buttons.forEach((button) => { button.disabled = false; });
    document.querySelectorAll(".agent.running").forEach((node) => node.classList.remove("running"));
    if (cancelled) {
      ticker("Megszakítva – módosíthatod a beállításokat, és indíthatod újra.", "done");
      if (state.runKind === "search") $("form-error").textContent = "Keresés megszakítva – módosítsd a szűrőket, és keress újra.";
    } else if (errorMessage) ticker(errorMessage, "error");
    else ticker(`Kész · ${seconds(performance.now() - state.runStarted)}`, "done");
    state.running = false;
    state.runId = null;
    showRunning(null);
    $("search-running-text").textContent = "Keresés folyamatban…";
    updateNav();
    showFallbacks();
  };
  const stream = new EventSource(`/api/runs/${runId}/events`);
  state.stream = stream;
  stream.onmessage = (message) => {
    const event = JSON.parse(message.data);
    if (HANDLERS[event.type]) HANDLERS[event.type](event);
    if (event.type === "run_done") finish();
    if (event.type === "error") finish(event.message);
    if (event.type === "cancelled") finish(event.message, true);
    updateNav();
  };
  stream.onerror = () => {
    $("run-error").textContent = "Megszakadt a kapcsolat a szerverrel.";
    finish("Megszakadt a kapcsolat a szerverrel.");
  };
}

// Demóbiztosíték (HIRED_FALLBACK=mock): ha egy ügynöknél az éles hívás elbukott és a mock
// futott helyette, azt a módjelzőn jelezzük – a bemutatón ne tűnjön AI-nak, ami nem az.
// Minden futás után frissül: mock tartalék és a ténylegesen válaszoló modell (showMode).
async function showFallbacks() {
  const config = await api("/api/config").catch(() => null);
  if (config) showMode(config);
}

// --- módjelző és saját API-kulcs --------------------------------------------

function showMode(config) {
  const badge = $("mode");
  badge.textContent = config.mode === "mock"
    ? "Mock mód · szabályalapú ügynökök, nem AI"
    : `Élő · ${config.provider && config.mode !== "claude" ? `${config.provider} · ` : ""}${config.model}`;
  badge.title = `Ügynökök: ${config.mode} · böngésző: ${config.browser}`
    + (config.fallback ? " · hibánál mock tartalék" : "");
  badge.classList.toggle("mock", config.mode === "mock");
  // Demóbiztosíték: hányszor futott mock tartalék egy sikertelen éles hívás helyett.
  if (config.fallbacks) {
    badge.textContent += ` · mock tartalék: ${config.fallbacks}×`;
    badge.title += `\nUtolsó éles hiba: ${config.last_error}`;
    badge.classList.add("mock");
  }
  // A gateway csendben más modellcsaládra válthat (valós eset: auto/claude-sonnet → qwen): a demón
  // ne higgyük Claude-nak, ami nem az.
  const served = Object.entries(config.served || {}).map(([name, count]) => `${name}: ${count}×`);
  if (served.length) badge.title += `\nTénylegesen válaszolt: ${served.join(", ")}`;
  if ((config.served_other || []).length) {
    badge.textContent += ` · ténylegesen: ${config.served_other.join(", ")}`;
    badge.classList.add("mock");
  }
  // Adatvédelem: élő módban az önéletrajz (és a hirdetés, a levél) a modellszolgáltatóhoz kerül.
  $("privacy-note").textContent = config.mode === "mock"
    ? "Adatvédelem: mock módban az önéletrajzod nem hagyja el ezt a gépet."
    : `Adatvédelem: élő módban az önéletrajzod, a projektjeid, a saját leveled és a hirdetés feldolgozásra a modellszolgáltatóhoz kerül (${config.provider || config.mode}). Ne tegyél bele olyat, amit nem adnál ki harmadik félnek.`;
}

// Bárki a saját kulcsát adhatja meg: a szerver kipróbálja (ugyanaz a próba, mint a
// kulcs_beallitas.bat-é), és újraindítás nélkül átvált rá. A kulcs nem jön vissza a felületre.
function setupKeyDialog() {
  const dialog = $("key-dialog");
  const log = $("key-log");
  const showLog = (lines) => {
    log.replaceChildren(...lines.map((line) => el("li", "", line)));
    log.hidden = !lines.length;
  };
  dialog.addEventListener("close", () => { $("key-input").value = ""; });  // kulcs ne maradjon az oldalon
  $("key-open").addEventListener("click", () => {
    $("key-error").textContent = "";
    showLog([]);
    dialog.showModal();
    $("key-input").focus();
  });
  const busy = (on) => {
    for (const id of ["key-try", "key-mock"]) $(id).disabled = on;
    $("key-try").textContent = on ? "Kipróbálom… (akár egy perc)" : "Kipróbálás és használat";
  };
  const tryKey = async () => {
    const key = $("key-input").value.trim();
    $("key-error").textContent = "";
    if (!key) { $("key-error").textContent = "Másold be a kulcsot."; return; }
    if (state.running) { $("key-error").textContent = "Előbb várd meg, amíg a mostani futás befejeződik."; return; }
    busy(true);
    showLog([]);
    try {
      const result = await api("/api/settings/llm", {
        api_key: key,
        base_url: $("key-base-url").value.trim(),
        model: $("key-model").value.trim(),
        remember: $("key-remember").checked,
      });
      showLog(result.log || []);
      if (!result.ok) {
        $("key-error").textContent = "Ezzel a kulccsal nem sikerült – a részletek fent.";
        return;
      }
      $("key-input").value = "";  // ne maradjon a mezőben
      showMode(await api("/api/config"));
      $("key-error").textContent = "";
      log.append(el("li", "", `Kész: mostantól ${result.provider} · ${result.model} fut`
        + (result.saved ? " (ezen a gépen megjegyezve)." : " (a HIRED újraindításáig).")));
    } catch (error) {
      $("key-error").textContent = error.message;
    } finally {
      busy(false);
    }
  };
  $("key-try").addEventListener("click", tryKey);
  $("key-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); tryKey(); }
  });
  $("key-mock").addEventListener("click", async () => {
    if (state.running) { $("key-error").textContent = "Előbb várd meg, amíg a mostani futás befejeződik."; return; }
    try {
      await api("/api/settings/mock", {});
      showMode(await api("/api/config"));
      dialog.close();
    } catch (error) {
      $("key-error").textContent = error.message;
    }
  });
}

// Saját postafiók (IMAP, csak olvasás): a szerver kipróbálja, és ha megy, a felderítés ezt használja.
function setupMailboxDialog(configured) {
  const dialog = $("mailbox-dialog");
  const select = $("discover-source");
  const describe = (address) => {
    select.options[1].textContent = address ? `saját postafiók (${address})` : "saját postafiók (nincs beállítva)";
  };
  describe(configured);
  if (configured) select.value = "mailbox";
  dialog.addEventListener("close", () => { $("mailbox-password").value = ""; });
  $("mailbox-open").addEventListener("click", () => {
    $("mailbox-error").textContent = "";
    $("mailbox-status").textContent = configured ? `Most beállítva: ${configured}` : "";
    dialog.showModal();
    $("mailbox-address").focus();
  });
  $("mailbox-nav").addEventListener("click", () => $("mailbox-open").click());
  select.addEventListener("change", () => {
    if (select.value === "mailbox" && !configured) $("mailbox-open").click();
  });
  $("mailbox-try").addEventListener("click", async () => {
    $("mailbox-error").textContent = "";
    const address = $("mailbox-address").value.trim();
    const password = $("mailbox-password").value;
    if (!address || !password) { $("mailbox-error").textContent = "Add meg az e-mail-címet és az alkalmazásjelszót."; return; }
    $("mailbox-try").disabled = true;
    $("mailbox-status").textContent = "Belépés és keresés… (csak olvasás)";
    try {
      const result = await api("/api/settings/mailbox", {
        address, password, host: $("mailbox-host").value.trim(), remember: $("mailbox-remember").checked,
      });
      if (!result.ok) {
        $("mailbox-status").textContent = "";
        $("mailbox-error").textContent = result.message;
        return;
      }
      configured = result.address;
      describe(configured);
      select.value = "mailbox";
      $("mailbox-password").value = "";
      $("mailbox-status").textContent = `Kész: ${result.found} állásértesítő az utolsó ${result.days} napból`
        + (result.saved ? " (ezen a gépen megjegyezve)." : ".")
        + (result.found ? "" : " Ha nincs LinkedIn-értesítőd, kapcsold be a LinkedInen az állásértesítőket.");
    } catch (error) {
      $("mailbox-status").textContent = "";
      $("mailbox-error").textContent = error.message;
    } finally {
      $("mailbox-try").disabled = false;
    }
  });
}

// --- keresőszó az önéletrajzból ---------------------------------------------

// Az önéletrajz betöltésekor (feltöltés, beillesztés, átírás) a keresőmezőbe a szakmához illő
// keresőszó kerül (pl. villamosmérnök → „villamosmérnök”). Ha a felhasználó maga írt be
// keresőszót, azt nem írjuk felül.
async function suggestKeyword() {
  const input = $("web-keyword");
  const own = input.value.trim() && input.value.trim() !== state.autoKeyword;
  const cv = $("cv-text").value.trim();
  if (own || !cv) return;
  const request = ++state.keywordRequest;
  input.placeholder = "Keresőszó kiválasztása az önéletrajzból…";
  try {
    const result = await api("/api/cv/keyword", { cv_text: cv });
    const stillAuto = !input.value.trim() || input.value.trim() === state.autoKeyword;
    if (request !== state.keywordRequest || !stillAuto || !result.keyword) return;
    input.value = result.keyword;
    state.autoKeyword = result.keyword;
    $("keyword-note").textContent = `Keresőszó az önéletrajzod alapján: „${result.keyword}” – átírhatod, ha mást keresnél.`;
  } catch {
    // nem baj: üres keresőszónál a keresés maga is választ egyet
  } finally {
    if (request === state.keywordRequest) input.placeholder = "Keresőszó – üresen az önéletrajzod alapján keres";
  }
}

// --- önéletrajz készítése beszélgetéssel --------------------------------------

// Akinek nincs önéletrajza, a HIRED kikérdezi, és a válaszaiból összeállítja. A beszélgetést itt,
// a böngészőben tartjuk, és minden körben az egészet küldjük el (a szerver nem tárol semmit).
// Ha a felhasználó bezárja az ablakot, a beszélgetés megmarad, és ott folytathatja.
function setupCvChat(onUse) {
  const dialog = $("cv-chat-dialog");
  // done: a bot szerint kész az önéletrajz. Betölteni és letölteni csak akkor lehet, ha a felhasználó
  // a kész önéletrajzot kifejezetten jóváhagyta; ha utána bármi változik, a jóváhagyás elvész.
  const chat = { messages: [], cv: "", data: {}, busy: false, started: false, done: false, progress: "", saved: false };
  // A beszélgetés csak ebben a böngészőben marad meg (localStorage), a szerver nem tárol semmit.
  const STORE = "hired.cvChat";
  const persist = () => {
    try {
      const { messages, cv, data, done, progress, saved } = chat;
      localStorage.setItem(STORE, JSON.stringify({ messages, cv, data, done, progress, saved }));
    } catch { /* tele a tároló, vagy tiltott: a beszélgetés így is megy, csak nem marad meg */ }
  };
  const forget = () => { try { localStorage.removeItem(STORE); } catch { /* nincs mit törölni */ } };
  const friendly = (error) => {
    const text = String(error?.message || error || "");
    if (/failed to fetch|networkerror|load failed/i.test(text)) {
      return "Nem érem el a HIRED-et: a program nem fut, vagy megszakadt a kapcsolat. A válaszod a beviteli " +
        "mezőben maradt – indítsd újra a HIRED-et, és küldd el újra.";
    }
    if (/^Hiba \(5\d\d\)/.test(text)) {
      return "A HIRED belső hibát jelzett. A válaszod a beviteli mezőben maradt – küldd el újra; ha nem megy, " +
        "kezdd újra a beszélgetést.";
    }
    return `${text} A válaszod a beviteli mezőben maradt – javítsd, és küldd el újra.`;
  };

  const addBubble = (role, text) => {
    const bubble = el("div", `chat-msg ${role}`);
    for (const [index, paragraph] of text.split("\n").entries()) {
      if (index) bubble.append(el("br"));
      bubble.append(document.createTextNode(paragraph));
    }
    $("cv-chat-log").append(bubble);
    $("cv-chat-log").scrollTop = $("cv-chat-log").scrollHeight;
    return bubble;
  };
  const approved = () => chat.done && !chat.busy && Boolean(chat.cv.trim()) && $("cv-chat-approve").checked;
  const syncApproval = () => {
    const ok = approved();
    for (const id of ["cv-chat-use", "cv-chat-pdf", "cv-chat-docx"]) $(id).disabled = !ok;
    $("cv-chat-approve").disabled = !(chat.done && !chat.busy && chat.cv.trim());
    $("cv-chat-approve-row").classList.toggle("ready", chat.done && !ok);
    const draft = chat.progress ? `Vázlat · ${chat.progress} téma` : "Vázlat – még nincs jóváhagyva";
    $("cv-chat-status").textContent = ok ? "Jóváhagyva" : chat.done ? "Kész – nézd át és hagyd jóvá" : draft;
    $("cv-chat-status").classList.toggle("approved", ok);
  };
  const showCv = () => {
    $("cv-chat-preview").innerHTML = chat.cv.trim()
      ? renderMarkdown(chat.cv)
      : '<p class="hint">Itt jelenik meg az önéletrajzod, ahogy válaszolsz.</p>';
    $("cv-chat-approve").checked = false;  // új tartalom: újra át kell nézni
    syncApproval();
  };
  const setBusy = (busy) => {
    chat.busy = busy;
    $("cv-chat-send").disabled = busy;
    $("cv-chat-text").disabled = busy;
    syncApproval();
  };

  // A bot válasza soronként érkezik (NDJSON): gépelés közben a „reply” darabok, a végén a teljes kör.
  async function chatTurn(body, onReply) {
    const response = await fetch("/api/cv/chat/stream", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!response.ok || !response.body) {
      const data = await response.json().catch(() => ({}));
      const detail = Array.isArray(data.detail) ? data.detail.map((item) => item.msg).join("; ") : data.detail;
      throw new Error(detail || `Hiba (${response.status})`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let turn = null;
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, index);
        buffer = buffer.slice(index + 1);
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "reply") onReply(event.text);
        else if (event.type === "turn") turn = event;
        else if (event.type === "error") throw new Error(event.detail);
      }
    }
    if (!turn) throw new Error("A válasz megszakadt.");
    return turn;
  }

  async function step() {
    setBusy(true);
    const typing = addBubble("bot typing", "…");
    try {
      const turn = await chatTurn({ messages: chat.messages, cv_markdown: chat.cv, cv_data: chat.data }, (text) => {
        typing.classList.remove("typing");
        typing.textContent = text;
        $("cv-chat-log").scrollTop = $("cv-chat-log").scrollHeight;
      });
      typing.remove();
      // Ékezet nélkül beírt válasz: a beszélgetésben az ékezetes alak marad (a buborék a beírtat mutatja).
      if (turn.accented_user_text && chat.messages.at(-1)?.role === "user") {
        chat.messages.at(-1).text = turn.accented_user_text;
      }
      chat.messages.push({ role: "bot", text: turn.reply, topic: turn.topic });
      addBubble("bot", turn.reply);
      chat.cv = turn.cv_markdown;
      chat.data = turn.cv_data || {};
      chat.done = Boolean(turn.done);
      chat.progress = turn.progress || "";
      chat.saved = false;  // új tartalom: még nincs letöltve
      $("cv-chat-note").textContent = turn.note || "";
      showCv();
      persist();
    } catch (error) {
      typing.remove();
      // A sikertelen válasz ne maradjon a beszélgetésben: így újraküldhető.
      if (chat.messages.at(-1)?.role === "user") {
        $("cv-chat-text").value = chat.messages.pop().text;
        $("cv-chat-log").lastElementChild?.remove();
      } else {
        chat.started = false;  // az üdvözlés sem jött meg: a következő megnyitáskor újrapróbáljuk
      }
      addBubble("bot error", friendly(error));
    } finally {
      setBusy(false);
      $("cv-chat-text").focus();
    }
  }

  const start = () => {
    chat.messages = [];
    chat.cv = "";
    chat.data = {};
    chat.done = false;
    chat.progress = "";
    chat.saved = false;
    forget();
    $("cv-chat-log").replaceChildren();
    $("cv-chat-note").textContent = "";
    showCv();
    chat.started = true;
    step();
  };

  // Mentett beszélgetés visszatöltése (ugyanebben a böngészőben, újratöltés vagy bezárás után).
  const restore = () => {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(STORE) || "null"); } catch { saved = null; }
    if (!saved?.messages?.length) return false;
    Object.assign(chat, saved, { busy: false, started: true });
    $("cv-chat-log").replaceChildren();
    for (const message of chat.messages) addBubble(message.role, message.text);
    showCv();
    return true;
  };

  $("cv-chat-open").addEventListener("click", () => {
    dialog.showModal();
    if (!chat.started && !restore()) start();
    else $("cv-chat-text").focus();
  });
  $("cv-chat-forget").addEventListener("click", () => {
    if (chat.busy) return;
    if (!confirm("Törlöd a beszélgetést és az önéletrajzot ebből a böngészőből? Ez nem vonható vissza.")) return;
    forget();
    start();
  });
  // Figyelmeztetés bezáráskor, ha van önéletrajz, de még nincs letöltve vagy betöltve.
  window.addEventListener("beforeunload", (event) => {
    if (chat.cv.trim() && !chat.saved) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  $("cv-chat-close").addEventListener("click", () => dialog.close());
  $("cv-chat-reset").addEventListener("click", () => {
    if (chat.busy) return;
    if (chat.messages.some((message) => message.role === "user") && !confirm("Elölről kezded? Az eddigi válaszaid elvesznek.")) return;
    start();
  });
  $("cv-chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = $("cv-chat-text").value.trim();
    if (!text || chat.busy) return;
    chat.messages.push({ role: "user", text });
    addBubble("user", text);
    $("cv-chat-text").value = "";
    step();
  });
  $("cv-chat-text").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      $("cv-chat-form").requestSubmit();
    }
  });
  $("cv-chat-approve").addEventListener("change", syncApproval);
  const markSaved = () => { chat.saved = true; persist(); };
  $("cv-chat-pdf").addEventListener("click", () => {
    if (!approved()) return;
    printDocument(chat.cv, documentTitle("Önéletrajz", chat.cv));
    markSaved();
  });
  $("cv-chat-docx").addEventListener("click", async () => {
    if (!approved()) return;
    try {
      await downloadDocx("oneletrajz.docx", chat.cv, documentTitle("Önéletrajz", chat.cv));
      markSaved();
    } catch (error) {
      $("cv-chat-note").textContent = friendly(error);
    }
  });
  $("cv-chat-use").addEventListener("click", () => {
    if (!approved()) return;
    markSaved();
    dialog.close();
    onUse(chat.cv);
  });
}

// --- interjúfigyelő --------------------------------------------------------
// A szerver (amíg fut) időközönként átnézi a saját postafiókot; itt a lista, a kézi átnézés,
// a jóváhagyás/elvetés és a naptárfeed címe látszik.

const IV_STATUS = {
  naptarban: "naptárban",
  ellenorizendo: "ellenőrizendő",
  idopontvalasztas: "időpontot kell választani",
  lemondva: "lemondva",
};
const HU_DAYS = ["vasárnap", "hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat"];
const HU_MONTHS = ["január", "február", "március", "április", "május", "június", "július", "augusztus",
  "szeptember", "október", "november", "december"];

function interviewWhen(item) {
  if (!item.start) return "";
  const [day, time] = item.start.split("T");
  const [year, month, date] = day.split("-").map(Number);
  const weekday = HU_DAYS[new Date(year, month - 1, date).getDay()];
  const end = item.end && item.end.startsWith(day) ? `–${item.end.split("T")[1]}` : "";
  return `${year}. ${HU_MONTHS[month - 1]} ${date}., ${weekday} ${time}${end}`;
}

function setupInterviews() {
  const dialog = $("interviews-dialog");
  const source = () => $("interviews-source").value;
  const safeHttp = (url) => /^https?:\/\//i.test(url || "");

  const link = (text, href, download) => {
    const node = el("a", "button small", text);
    node.href = href;
    if (download) node.download = download;
    else { node.target = "_blank"; node.rel = "noopener noreferrer"; }
    return node;
  };

  // Az adatkezelés megerősítése az első lépés: amíg nincs meg, a saját postafiókot semmi nem olvassa,
  // és a felületen csak a tájékoztató látszik (átnézés és postafiók-beállítás nélkül).
  let consent = { granted: true, stored_items: 0 };
  const renderConsent = (data) => {
    consent = data.consent;
    const mine = source() === "mailbox";
    const needed = mine && !consent.granted;
    $("interviews-consent").hidden = !needed;
    $("interviews-scan").hidden = needed;
    $("interviews-mailbox").hidden = !mine || needed;
    $("consent-outdated").hidden = !consent.outdated;
    $("consent-address").textContent = consent.address || "a következő lépésben megadott";
    $("consent-days").textContent = consent.days;
    const recipient = $("consent-recipient");
    recipient.replaceChildren(el("b", "", "Mi kerül ki a gépről: "));
    recipient.append(consent.recipient
      ? `az interjúra utaló levelek feladója, tárgya és szövegének első ${consent.max_chars} karaktere a beállított `
        + `modellszolgáltatóhoz: ${consent.recipient}, kizárólag az interjú adatainak kiolvasásához.`
      : "semmi. A HIRED most szabályalapú (mock) módban fut, a levelek nem hagyják el a gépet. Ha később "
        + "modellszolgáltatót állítasz be, újra meg kell erősítened.");
    $("consent-grant").textContent = consent.address ? "Megerősítés és a figyelés indítása" : "Megerősítés, tovább a postafiókhoz…";
    $("consent-grant").disabled = !$("consent-check").checked;
    if (consent.pending) {
      $("consent-check").checked = true;
      $("consent-grant").disabled = false;
    }
    $("interviews-consent-ok").hidden = !(mine && consent.granted);
    if (mine && consent.granted) {
      const where = consent.recipient ? ` → ${consent.recipient}` : " (mock mód: a levelek nem hagyják el a gépet)";
      $("consent-ok-text").textContent =
        `Adatkezelés megerősítve: ${consent.granted_at.replace("T", " ")} · ${consent.address}${where}.`;
    }
  };

  const render = (data) => {
    const feed = `${location.origin}${data.feed_path}`;
    $("interviews-feed").value = feed;
    $("interviews-download").href = data.feed_path;
    $("interviews-poll").textContent = data.poll_minutes ? `${data.poll_minutes} percenként` : "gombnyomásra";
    renderConsent(data);
    const parts = [];
    if (source() === "mailbox") parts.push(data.mailbox ? `Postafiók: ${data.mailbox}.` : "Nincs beállítva saját postafiók.");
    if (data.last_scan) parts.push(`Utolsó átnézés: ${data.last_scan.replace("T", " ")}.`);
    if (!data.items.length && data.last_scan) parts.push("Nem találtam interjúmeghívót.");
    $("interviews-status").textContent = parts.join(" ");
    $("interviews-error").textContent = data.last_error || "";

    $("interviews-list").replaceChildren(...data.items.map((item) => {
      const row = el("li", `interview ${item.status}`);
      const head = el("div", "iv-head");
      head.append(el("span", `iv-chip ${item.status}`, IV_STATUS[item.status] || item.status), el("b", "", item.company));
      if (item.position) head.append(el("span", "hint", item.position));
      row.append(head);
      if (item.start) row.append(el("div", "iv-when", interviewWhen(item)));
      const where = el("p", "iv-where");
      if (item.location) where.append(item.location);
      if (safeHttp(item.online_link)) {
        if (item.location) where.append(" · ");
        const online = el("a", "", "online csatlakozás");
        online.href = item.online_link;
        online.target = "_blank";
        online.rel = "noopener noreferrer";
        where.append(online);
      }
      if (where.childNodes.length) row.append(where);
      if (item.note) row.append(el("p", "iv-note", item.note));
      if (item.evidence) row.append(el("p", "iv-quote", `„${item.evidence}”`));
      row.append(el("p", "iv-quote", `Levél: ${item.subject} – ${item.sender}`));

      const actions = el("div", "iv-actions");
      if (item.start && item.status !== "lemondva") {
        if (safeHttp(item.google_url)) actions.append(link("Google Naptár", item.google_url));
        actions.append(link(".ics", `/api/interviews/${item.id}.ics?source=${source()}`, `interju-${item.id}.ics`));
      }
      if (item.status === "ellenorizendo" && item.start) {
        const confirm = el("button", "button small primary", "Felvétel a naptárba");
        confirm.type = "button";
        confirm.addEventListener("click", () => act(item.id, "confirm"));
        actions.append(confirm);
      }
      const dismiss = el("button", "button small", "Elvetés");
      dismiss.type = "button";
      dismiss.title = "Téves találat: eltűnik a listából és a naptárból";
      dismiss.addEventListener("click", () => act(item.id, "dismiss"));
      actions.append(dismiss);
      row.append(actions);
      return row;
    }));
    if (source() === "mailbox") showCount(data.items);
  };

  const showCount = (items) => {
    const today = new Date().toISOString().slice(0, 10);
    const open = items.filter((item) => item.status !== "lemondva" && (!item.start || item.start.slice(0, 10) >= today));
    $("interviews-count").textContent = open.length;
    $("interviews-count").hidden = !open.length;
  };

  const load = async () => {
    try {
      render(await api(`/api/interviews?source=${source()}`));
    } catch (error) {
      $("interviews-error").textContent = error.message;
    }
  };

  const act = async (id, action) => {
    try {
      render(await api(`/api/interviews/${id}/${action}`, { source: source() }));
    } catch (error) {
      $("interviews-error").textContent = error.message;
    }
  };

  $("interviews-open").addEventListener("click", () => {
    $("interviews-error").textContent = "";
    dialog.showModal();
    load();
  });
  $("interviews-source").addEventListener("change", load);
  $("consent-check").addEventListener("change", () => {
    $("consent-grant").disabled = !$("consent-check").checked;
  });
  $("consent-grant").addEventListener("click", async () => {
    if (!$("consent-check").checked) return;
    $("interviews-error").textContent = "";
    try {
      const data = await api("/api/interviews/consent", { grant: true });
      render(data);
      if (!data.mailbox) {
        // Megerősítés után jön a postafiók megadása; a hozzájárulás arra a postafiókra szól.
        dialog.close();
        $("mailbox-open").click();
      } else {
        $("interviews-status").textContent += " Az első átnézés elindult.";
        setTimeout(load, 4000);
      }
    } catch (error) {
      $("interviews-error").textContent = error.message;
    }
  });
  $("consent-revoke").addEventListener("click", async () => {
    if (!confirm("Visszavonod a hozzájárulást? Az interjúfigyelő azonnal abbahagyja a postafiók olvasását.")) return;
    const deleteData = consent.stored_items > 0 && confirm(
      `Töröljem a tárolt interjúadatokat is (${consent.stored_items} interjú és az átnézett levelek listája)? `
      + "A Mégse gombbal megmaradnak ezen a gépen.");
    try {
      $("consent-check").checked = false;
      render(await api("/api/interviews/consent", { grant: false, delete_data: deleteData }));
      $("interviews-status").textContent = deleteData
        ? "Hozzájárulás visszavonva, a tárolt adatok törölve."
        : "Hozzájárulás visszavonva. A figyelés leállt.";
    } catch (error) {
      $("interviews-error").textContent = error.message;
    }
  });
  $("interviews-mailbox").addEventListener("click", () => {
    dialog.close();
    $("mailbox-open").click();
  });
  $("interviews-copy").addEventListener("click", async () => {
    $("interviews-feed").select();
    try {
      await navigator.clipboard.writeText($("interviews-feed").value);
      $("interviews-copy").textContent = "Kimásolva";
      setTimeout(() => { $("interviews-copy").textContent = "Másolás"; }, 1500);
    } catch {
      document.execCommand("copy");
    }
  });
  $("interviews-scan").addEventListener("click", async () => {
    const button = $("interviews-scan");
    button.disabled = true;
    button.textContent = "Átnézés…";
    $("interviews-error").textContent = "";
    try {
      const data = await api("/api/interviews/scan", { source: source() });
      render(data);
      if (!data.ok) $("interviews-error").textContent = data.message;
      else $("interviews-status").textContent += ` Most ${data.checked} levelet néztem át, ${data.candidates} szólt interjúról, ${data.changed} változás.`;
    } catch (error) {
      $("interviews-error").textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = "Átnézés most";
    }
  });

  // A fejléc számlálója (a saját postafiók közelgő interjúi) induláskor és 5 percenként frissül.
  const refreshCount = async () => {
    try {
      showCount((await api("/api/interviews?source=mailbox")).items);
    } catch { /* a számláló nem fontos */ }
  };
  refreshCount();
  setInterval(refreshCount, 5 * 60 * 1000);
}

// --- indulás --------------------------------------------------------------

async function init() {
  drawPipeline();

  const config = await api("/api/config");
  showMode(config);
  setupKeyDialog();
  setupMailboxDialog(config.mailbox);
  setupInterviews();
  for (const region of config.regions || []) {
    $("filter-region").append(new Option(region.label, region.id));
  }
  $("max-rounds").textContent = config.max_rounds;
  state.maxRounds = config.max_rounds;
  $("target").textContent = config.target_score;
  $("run-target").textContent = config.target_score;
  $("run-ring").style.setProperty("--target", String(config.target_score * 10));
  showRunScore(null);

  // Demó önéletrajzok szakmák szerint csoportosítva; a választás a javasolt keresőszót is kitölti.
  const demoSelect = $("demo-cvs");
  const demoCvs = new Map();
  const groups = new Map();
  for (const cv of await api("/api/demo/cvs")) {
    demoCvs.set(cv.id, cv);
    if (!groups.has(cv.group)) {
      const group = document.createElement("optgroup");
      group.label = cv.group;
      groups.set(cv.group, group);
      demoSelect.append(group);
    }
    groups.get(cv.group).append(new Option(cv.label, cv.id));
  }
  const forgetJob = () => {
    state.selectedJob = null;
    state.scout = null;
    document.querySelectorAll(".job.selected").forEach((node) => node.classList.remove("selected"));
  };
  $("posting-text").addEventListener("input", forgetJob);
  // Beillesztett vagy átírt önéletrajz: amikor a mező elveszti a fókuszt („change”).
  $("cv-text").addEventListener("change", () => {
    if (demoSelect.value) clearDemo();
    suggestKeyword();
  });

  demoSelect.addEventListener("change", () => {
    const cv = demoCvs.get(demoSelect.value);
    if (!cv) return;
    forgetJob();
    $("cv-text").value = cv.text;
    $("cv-note").textContent = "";
    $("web-keyword").value = cv.keyword;
    state.autoKeyword = cv.keyword;
    state.keywordRequest += 1;  // egy folyamatban lévő javaslat ne írja felül
    $("keyword-note").textContent = "";
    demoSelect.classList.add("selected");
    updateNav();
  });
  const clearDemo = () => { demoSelect.value = ""; demoSelect.classList.remove("selected"); };

  setupCvChat((cv) => {
    $("cv-text").value = cv;
    $("cv-note").textContent = "Az általad jóváhagyott önéletrajz betöltve – itt is átírhatod, mielőtt továbblépsz.";
    $("form-error").textContent = "";
    clearDemo();
    forgetJob();
    suggestKeyword();
    updateNav();
    reveal($("cv-text"), "center");
  });

  $("letter-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    $("form-error").textContent = "";
    if (file.size > MAX_UPLOAD_BYTES) {
      $("form-error").textContent = "A fájl túl nagy (legfeljebb 10 MB).";
      event.target.value = "";
      return;
    }
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      $("letter-note").textContent = `„${file.name}” beolvasása…`;
      const parsed = await api("/api/cv/parse", { filename: file.name, content_base64: btoa(binary), kind: "letter" });
      $("own-letter").value = parsed.text;
      $("letter-note").textContent = `„${file.name}” betöltve – a HIRED ezt igazítja majd a kiválasztott hirdetéshez.`;
    } catch (error) {
      $("letter-note").textContent = "";
      $("form-error").textContent = error.message;
    }
    event.target.value = "";
  });

  $("cv-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    $("form-error").textContent = "";
    if (file.size > MAX_UPLOAD_BYTES) {
      $("form-error").textContent = "A fájl túl nagy (legfeljebb 10 MB).";
      event.target.value = "";
      return;
    }
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      $("cv-note").textContent = `„${file.name}” beolvasása és átalakítása…`;
      const parsed = await api("/api/cv/parse", { filename: file.name, content_base64: btoa(binary) });
      $("cv-text").value = parsed.text;
      const how = parsed.method === "ai"
        ? "a modell rendezte; a kód ellenőrizte, hogy minden szó és minden sor változatlanul megmaradt, és semmi nem került hozzá"
        : "szabályok alapján";
      $("cv-note").textContent = (parsed.converted
        ? `„${file.name}” Markdownná alakítva (${how}) – nézd át, és javítsd, ha valami elcsúszott.`
        : `„${file.name}” betöltve.`) + (parsed.note ? ` (${parsed.note})` : "");
      clearDemo();
      forgetJob();
      suggestKeyword();
      updateNav();
    } catch (error) {
      $("cv-note").textContent = "";
      $("form-error").textContent = error.message;
    }
    event.target.value = "";
  });

  const buttons = [$("discover"), $("discover-keyword"), $("discover-url"), $("apply")];
  // Egyszerre egy futás: a gombok már a kérés elküldésekor tiltottak (lassú hálózaton a válaszig
  // is eltelhet pár másodperc), és az Enter sem indít újat, amíg az előző fut.
  const begin = () => {
    if (state.running) return false;
    state.running = true;
    buttons.forEach((button) => { button.disabled = true; });
    return true;
  };
  const abort = (error) => {
    state.running = false;
    showRunning(null);
    buttons.forEach((button) => { button.disabled = false; });
    $("form-error").textContent = error.message;
    updateNav();
  };
  // Gépelés (önéletrajz, hirdetés) közben is frissül az oldalsáv.
  document.addEventListener("input", updateNav);
  updateNav();

  // Állásfelderítés: az értesítő e-mailekből, vagy a böngészőügynökkel egy weboldalról.
  async function discover(path, body, web) {
    $("form-error").textContent = "";
    if (!$("cv-text").value.trim()) { $("form-error").textContent = "Előbb adj meg egy önéletrajzot."; return; }
    if (!begin()) return;
    resetRunView({ keepRecommendations: false });
    $("browser-log").replaceChildren();
    $("browser-log-wrap").hidden = true;
    $("browser-log-wrap").open = true;
    state.log = { pages: 0, found: 0, skipped: 0 };
    $("results").dataset.source = web ? "web" : "mail";
    $("results").hidden = false;
    state.selectedJob = null;
    state.scout = null;
    state.webSearch = web;
    state.runKind = "search";
    $("search-running-text").textContent = web ? "A böngészőügynök keres…" : "Értesítők olvasása…";
    showRunning("search");
    try {
      const started = await api(path, { cv_text: $("cv-text").value, ...body });
      // Település megadva: a szerver a település megyéjére keres (a Profession.hu településre nem
      // szűr), akkor is, ha előtte más megye volt kiválasztva. A választó ezt mutassa; ismeretlen
      // településnél „Mindegy”.
      const region = $("filter-region");
      const city = body.filters && body.filters.city;
      if (web && city && !body.url) {
        if (started.city_unknown) {
          region.value = "";
          $("keyword-note").textContent = `„${city}” települést nem ismertem fel, ezért a megye: Mindegy, és településre sem szűrök. `
            + "Ha elírás, javítsd, és keress újra.";
        } else if (started.region) {
          region.value = started.region;
          const label = region.selectedOptions[0] ? region.selectedOptions[0].textContent : started.region;
          $("keyword-note").textContent = `${city} → ${label}: a Profession.hu csak megyére tud szűrni, ezért ott keresek; `
            + `a(z) ${city} helyszínű hirdetések kerülnek előre.`;
        }
      }
      listen(started.run_id, buttons);
    } catch (error) {
      abort(error);
    }
  }

  $("discover").addEventListener("click", () => discover("/api/discover", { source: $("discover-source").value }, false));
  const searchFilters = () => ({
    region: $("filter-region").value,
    city: $("filter-city").value.trim(),
    work_mode: $("filter-work-mode").value,
    hours: $("filter-hours").value,
  });
  // Üres keresőszónál a szerver az önéletrajzból választ egyet (és visszaküldi, hogy látszódjon).
  // Üres vagy az önéletrajzból magától kitöltött keresőszó: a szerver rokon keresőszavakkal is keres
  // (a Profession.hu pontos egyezést keres). A kézzel beírt keresőszóra pontosan arra keres.
  const searchKeyword = () => {
    $("keyword-note").textContent = "";
    const keyword = $("web-keyword").value.trim();
    const auto = !keyword || keyword === state.autoKeyword;
    discover("/api/discover/web", { keyword, auto_keyword: auto, filters: searchFilters() }, true);
  };
  const searchUrl = () => {
    const url = $("web-url").value.trim();
    if (!url) { $("form-error").textContent = "Add meg az oldal címét."; return; }
    discover("/api/discover/web", { url, filters: searchFilters() }, true);
  };
  $("discover-keyword").addEventListener("click", searchKeyword);
  $("cancel-search").addEventListener("click", cancelRun);
  $("cancel-run").addEventListener("click", cancelRun);

  // Két külön keresési mód: webes keresés és a postafiók (LinkedIn-értesítők). Az eredménylista
  // csak annál a fülnél látszik, amelyikből jött.
  $("source-tabs").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-source]");
    if (!button) return;
    $("source-tabs").querySelectorAll("button").forEach((node) => node.classList.toggle("active", node === button));
    document.querySelectorAll(".source-panel").forEach((panel) => { panel.hidden = panel.dataset.sourcePanel !== button.dataset.source; });
    const results = $("results");
    results.hidden = Boolean(results.dataset.source) && results.dataset.source !== button.dataset.source;
  });
  $("discover-url").addEventListener("click", searchUrl);
  $("web-keyword").addEventListener("keydown", (event) => { if (event.key === "Enter") searchKeyword(); });
  $("web-url").addEventListener("keydown", (event) => { if (event.key === "Enter") searchUrl(); });

  // Varázsló: lépésváltás az alsó sávból, a lépéssorból és az összefoglaló sorokból.
  $("wizard-back").addEventListener("click", () => goStep(Math.max(1, state.step - 1)));
  $("wizard-next").addEventListener("click", () => {
    if (state.step === 1 && !$("cv-text").value.trim()) { $("form-error").textContent = "Előbb adj meg egy önéletrajzot."; return; }
    goStep(state.step + 1);
  });
  document.querySelectorAll("[data-goto]").forEach((node) => node.addEventListener("click", (event) => {
    event.preventDefault();
    const step = Number(node.dataset.goto);
    if (step <= state.maxStep) goStep(step);
  }));

  $("apply").addEventListener("click", async () => {
    $("form-error").textContent = "";
    if (!$("cv-text").value.trim()) { $("form-error").textContent = "Előbb adj meg egy önéletrajzot."; return; }
    if (!$("posting-text").value.trim()) { $("form-error").textContent = "Válassz hirdetést, vagy másold be a szövegét."; return; }
    if (!begin()) return;
    state.runKind = "apply";
    resetRunView({ keepRecommendations: true });
    // Ha a hirdetés az állásfelderítésből jött, az első ügynök munkája látszódjon tovább.
    if (state.selectedJob && state.scout) setAgent("scout", "done", state.scout.detail, state.scout.time);
    state.maxStep = 3;  // új futás: a régi kész anyag nem nyitható
    goStep(3);
    try {
      const run = await api("/api/apply", {
        cv_text: $("cv-text").value,
        projects: $("projects").value,
        cover_letter: $("own-letter").value,
        posting_text: $("posting-text").value,
        title_hint: state.selectedJob ? state.selectedJob.title : "",
        company_hint: state.selectedJob ? state.selectedJob.company : "",
        plant_fabrication: $("plant").checked,
      });
      listen(run.run_id, buttons);
    } catch (error) {
      abort(error);
    }
  });

  $("tabs").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-tab]");
    if (!button) return;
    $("tabs").querySelectorAll("button").forEach((node) => node.classList.toggle("active", node === button));
    document.querySelectorAll(".tab-panel").forEach((panel) => { panel.hidden = panel.dataset.panel !== button.dataset.tab; });
  });

  $("diff-toggle").addEventListener("change", (event) => {
    $("compare").classList.toggle("show-diff", event.target.checked);
  });

  const wordError = (error) => { $("run-error").textContent = `A Word-fájl nem készült el: ${error.message}`; };
  $("download-cv-docx").addEventListener("click", () => state.result && downloadDocx(
    "oneletrajz_igazitott.docx", state.result.cv_markdown, "Önéletrajz").catch(wordError));
  $("download-letter-docx").addEventListener("click", () => state.result && downloadDocx(
    "motivacios_level.docx", state.result.cover_letter_markdown, "Motivációs levél").catch(wordError));
  $("download-cv").addEventListener("click", () => state.result && download("oneletrajz_igazitott.md", state.result.cv_markdown));
  $("download-letter").addEventListener("click", () => state.result && download("motivacios_level.md", state.result.cover_letter_markdown));
  $("print-cv").addEventListener("click", () => state.result && printDocument(
    state.result.cv_markdown, documentTitle("Önéletrajz", state.result.cv_markdown)));
  $("print-letter").addEventListener("click", () => state.result && printDocument(
    state.result.cover_letter_markdown, documentTitle("Motivációs levél", state.result.cv_markdown)));
}

init().catch((error) => { $("run-error").textContent = `Nem sikerült betölteni a felületet: ${error.message}`; });
