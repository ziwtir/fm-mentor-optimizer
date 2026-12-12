/* ---------------- picker ---------------- */
async function listSaves() {
  try {
    renderSaves(await api("/api/saves"));
  } catch (e) {
    $("saves").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

// What a save looked like when it was last opened here.
function lastLine(last) {
  if (!last) return { text: "Not opened here yet", done: false };
  const n = last.groups;
  if (!n) return { text: "Last time: no groups to set up", done: false };
  if (last.done >= n) return { text: n === 1 ? "Last time: 1 group, set up in FM" : `Last time: ${n} groups, all set up in FM`, done: true };
  return { text: `Last time: ${n} group${n === 1 ? "" : "s"}, ${last.done} set up in FM`, done: false };
}

const savedWhen = (iso) => when(iso).replace(/^(Today|Yesterday)/, (w) => w.toLowerCase());

let shownSaves = [];
function renderSaves({ saves, folders, version }) {
  $("version").textContent = `Version ${version}.`;
  $("rail-version").textContent = `Version ${version}`;
  $("folders").hidden = !folders.length;
  $("folders").innerHTML = folders.length ? "Also looking in " + folders.map((f) =>
    `<span>${esc(f)} <button class="linkbtn" data-remove="${esc(f)}">Remove</button></span>`).join(", ") : "";
  $("folders").querySelectorAll("[data-remove]").forEach((b) => b.addEventListener("click", async () =>
    renderSaves(await api("/api/folders/remove", { path: b.dataset.remove }))));
  shownSaves = saves.slice(0, 12);
  if (!saves.length) {
    $("saves").innerHTML = `<div class="empty">No FM saves found. If you keep your saves somewhere else, add that folder below.</div>`;
    return;
  }
  $("saves").innerHTML = shownSaves.map((s, i) => {
    const line = lastLine(s.last);
    const club = s.last && (s.last.club || s.last.game_date)
      ? [s.last.club, s.last.game_date ? dateText(s.last.game_date) : ""].filter(Boolean).join(", ") : "";
    return `<div class="save${s.is_backup ? " backup" : ""}" data-i="${i}">
      <div class="save-main"><span class="name">${esc(s.name)}</span>${club ? `<span class="club">${esc(club)}</span>` : ""}
        <span class="last${line.done ? " done" : ""}">${line.done ? icon("check") : ""}${esc(line.text)}</span></div>
      <div class="save-meta"><span>${esc(s.game)}, ${fmt(s.size_mb, 0)} MB</span><span>Saved ${esc(savedWhen(s.modified))}</span></div>
      <button class="btn${i === 0 ? " go" : ""}" type="button" data-i="${i}" aria-label="Analyse ${esc(s.name)}">Analyse</button>
    </div>`;
  }).join("");
}
// The whole row opens the save; its Analyse button is the same thing for the keyboard.
$("saves").addEventListener("click", (e) => {
  const row = e.target.closest(".save[data-i]");
  if (row && shownSaves[row.dataset.i]) openSave(shownSaves[row.dataset.i]);
});

$("add-folder-btn").onclick = () => { $("add-folder").hidden = false; $("folder-path").focus(); };
$("add-folder").onsubmit = async (e) => {
  e.preventDefault();
  $("pick-error").hidden = true;
  try {
    renderSaves(await api("/api/folders", { path: $("folder-path").value }));
    $("folder-path").value = "";
    $("add-folder").hidden = true;
    toast("Folder added. Its saves are now in the list.");
  } catch (err) {
    showError($("pick-error"), err);
  }
};

/* ---------------- opening a save, in stages ---------------- */
const LOAD_STEPS = [
  { key: "copy", now: "Copying your save", done: "Copied your save" },
  { key: "club", now: "Finding your club", done: "Found your club" },
  { key: "players", now: "Reading players and their personalities", done: "Read the players" },
  { key: "groups", now: "Working out the best groups", done: "Worked out the groups" },
];

// What the loading screen shows for a progress report from the app (GET /api/progress).
function loadingView(p) {
  p = p || { stage: "copy" };
  const at = p.stage === "waiting" ? -1 : Math.max(0, LOAD_STEPS.findIndex((s) => s.key === p.stage));
  const steps = LOAD_STEPS.map((s, i) => {
    const state = i < at ? "done" : i === at ? "now" : "todo";
    let detail = "";
    if (s.key === "copy") detail = p.size_mb != null ? `${fmt(p.size_mb, 0)} MB. Your save file is never changed.` : "Your save file is never changed.";
    else if (s.key === "club") detail = p.club || "The club you manage in this save";
    else if (s.key === "players") detail = state === "done" && p.players != null ? `${p.players} players at the club` : "First team and youth teams";
    else detail = "Takes a second once the players are read";
    return { key: s.key, state, title: state === "done" ? s.done : s.now, detail };
  });
  if (p.stage === "waiting") Object.assign(steps[0], { state: "now", title: "Waiting for the last save to finish reading", detail: "The app reads one save at a time." });
  let left = "", fill = 0;
  if (p.stage === "players" && p.estimate) {
    const spent = p.stage_elapsed || 0, remaining = p.estimate - spent;
    fill = Math.min(95, Math.round((spent / p.estimate) * 100));
    if (remaining > 0) {
      const n = remaining > 10 ? Math.ceil(remaining / 5) * 5 : Math.ceil(remaining);
      left = `About ${n} second${n === 1 ? "" : "s"} left`;
    } else left = "Taking a little longer than usual";
  }
  return { steps, left, fill };
}

function loadIntro(p) {
  if (!p || !p.estimate) return "Long careers take up to a minute to read.";
  const total = Math.max(5, Math.round((p.estimate * 1.25) / 5) * 5);
  return `This save takes about ${total} seconds to read.`;
}

const STAGE_WORD = { done: "Done", now: "In progress", todo: "Next" };
function renderLoading(p) {
  const v = loadingView(p);
  $("load-steps").innerHTML = v.steps.map((s) => `<li class="lstep ${s.state}"><span class="mark" aria-hidden="true">${s.state === "done" ? icon("check") : ""}</span>`
    + `<span class="what"><b><span class="sr">${STAGE_WORD[s.state]}: </span>${esc(s.title)}</b><span class="sub">${esc(s.detail)}</span>`
    + (s.key === "players" && s.state === "now" && v.left ? `<span class="stage-meter"><span class="bar" aria-hidden="true"><i style="width:${v.fill}%"></i></span><span>${esc(v.left)}</span></span>` : "")
    + `</span></li>`).join("");
  const now = v.steps.find((s) => s.state === "now");
  if (now && $("load-status").textContent !== now.title) $("load-status").textContent = now.title;
  if (p && p.stage) $("loading-text").textContent = loadIntro(p);
}

let loadSeq = 0, loadToken = null, progressTimer = null, cancelling = Promise.resolve();
async function pollProgress(seq) {
  if (seq !== loadSeq) return;
  try {
    const p = await api("/api/progress");
    if (seq !== loadSeq) return;
    if (p.stage) renderLoading(p.load === loadToken ? p : { stage: "waiting" });
  } catch { /* the next poll tries again */ }
  if (seq === loadSeq) progressTimer = setTimeout(() => pollProgress(seq), 500);
}

// Open a save and show its plan. `request(token)` starts the read; the token lets Cancel stop it.
// A read that was cancelled, or overtaken by another save, never replaces what's on screen.
async function load(title, request) {
  await cancelling;  // a Cancel just sent reaches the app first
  const seq = ++loadSeq, token = `load-${Date.now().toString(36)}-${seq}`;
  loadToken = token;
  $("pick-error").hidden = true;
  $("loading-title").textContent = title;
  $("loading-text").textContent = loadIntro(null);
  $("load-status").textContent = "";
  renderLoading(null);
  show("loading");
  clearTimeout(progressTimer);
  progressTimer = setTimeout(() => pollProgress(seq), 300);
  try {
    const r = await request(token);
    if (seq !== loadSeq || r.cancelled) return;
    report = r;
    resetMarket();
    closePanel();
    setView("home");
    render(true);
    show("results");
  } catch (e) {
    if (seq !== loadSeq) return;
    if (e.data && e.data.need_club) return askClub(e.data.path);
    show("picker");
    showError($("pick-error"), e);
  } finally {
    if (seq === loadSeq) {
      clearTimeout(progressTimer);
      loadToken = null;
    }
  }
}

function cancelLoad() {
  const token = loadToken;
  loadSeq++;
  loadToken = null;
  clearTimeout(progressTimer);
  if (token) cancelling = api("/api/cancel", { load: token }).catch(() => {});
  show("picker");
  listSaves();
}
$("load-cancel").onclick = cancelLoad;

/* ---------------- which club? ---------------- */
let clubSave = null, clubsRead = false, clubTimer, clubSeq = 0;
function askClub(path) {
  clubSave = path;
  clubsRead = false;
  $("club-save").textContent = path.split(/[\\/]/).pop().replace(/\.fm$/i, "");
  $("club-query").value = "";
  $("club-results").innerHTML = "";
  $("club-error").hidden = true;
  show("club-pick");
  $("club-query").focus();
}
async function searchClubs() {
  const q = $("club-query").value.trim(), seq = ++clubSeq;
  $("club-error").hidden = true;
  if (q.length < 2) { $("club-results").innerHTML = ""; return; }
  if (!clubsRead) $("club-results").innerHTML = `<div class="empty">Reading the clubs in your save. The first search takes a few seconds…</div>`;
  try {
    const res = await api("/api/clubs", { path: clubSave, query: q });
    clubsRead = true;
    if (seq !== clubSeq) return;
    $("club-results").innerHTML = res.clubs.length ? res.clubs.map((c, i) => `
      <button class="save" data-i="${i}" style="grid-template-columns:minmax(0,1fr) auto auto">
        <span class="name">${esc(c.name)}</span>
        <span class="meta">${c.players == null ? "" : `${c.players} players`}</span>
        <span class="open">This is my club</span>
      </button>`).join("") : `<div class="empty">No club matching “${esc(q)}” in this save. Try part of the name.</div>`;
    $("club-results").querySelectorAll(".save").forEach((b) => b.addEventListener("click", () => {
      const c = res.clubs[b.dataset.i];
      load(`Opening ${c.name}`, (token) => api("/api/open", { path: clubSave, club: { uid: c.uid, name: c.name }, load: token }));
    }));
  } catch (e) {
    if (seq !== clubSeq) return;
    $("club-results").innerHTML = "";
    showError($("club-error"), e);
  }
}
$("club-query").addEventListener("input", () => { clearTimeout(clubTimer); clubTimer = setTimeout(searchClubs, 300); });
$("club-form").onsubmit = (e) => { e.preventDefault(); clearTimeout(clubTimer); searchClubs(); };
$("club-back").onclick = () => { show("picker"); listSaves(); };
$("change-club").onclick = async () => {
  if (!report || !report.path) return;
  await api("/api/forget-club", { path: report.path }).catch(() => {});
  askClub(report.path);
};

const openSave = (s) => load(`Opening ${s.name}`, (token) => api("/api/open", { path: s.path, load: token }));
const openFile = (f) => {
  if (!f.name.toLowerCase().endsWith(".fm")) {
    showError($("pick-error"), new Error("That isn't an FM save. Save files end in .fm."));
    return;
  }
  load(`Opening ${f.name.replace(/\.fm$/i, "")}`,
    (token) => api("/api/upload", f, { "X-Filename": encodeURIComponent(f.name).replace(/%20/g, " "), "X-Load": token, "Content-Type": "application/octet-stream" }));
};

$("demo").onclick = () => load("Opening the sample squad", (token) => api("/api/demo", { load: token }));

/* ---------------- the save switcher in the rail ---------------- */
// Up to five recent saves (the open one first), then "Reload this save" and "See all saves".
function switcherItems(saves, currentPath, reloadable) {
  const same = (a, b) => a && b && a.toLowerCase() === b.toLowerCase();
  const current = saves.find((s) => same(s.path, currentPath));
  const recent = [...(current ? [current] : []), ...saves.filter((s) => s !== current)].slice(0, 5);
  const items = recent.map((s) => ({ kind: "save", label: s.name, sub: lastLine(s.last).text, path: s.path, current: s === current }));
  if (reloadable) items.push({ kind: "reload", label: "Reload this save", current: false });
  items.push({ kind: "all", label: "See all saves", current: false });
  return items;
}

function renderSwitcher() {
  // The list redraws when the fresh save list arrives: focus the same entry again afterwards,
  // or focus drops to the page and Escape stops closing the switcher.
  const list = $("switcher-list");
  const focused = list.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  const items = switcherItems(shownSaves, report && report.path, Boolean(report && report.reloadable));
  $("switcher-list").innerHTML = items.map((x, i) => x.kind === "save" && x.current
    ? `<div class="sw-item current"><b>${esc(x.label)}</b><span class="sub">Open now</span></div>`
    : `<button class="sw-item${x.kind === "save" ? "" : " action"}" type="button" data-i="${i}" data-key="${esc(x.kind === "save" ? `save:${x.path}` : x.kind)}">${x.kind === "reload" ? icon("refresh") : ""}<span><b>${esc(x.label)}</b>${x.sub ? `<span class="sub">${esc(x.sub)}</span>` : ""}</span></button>`).join("");
  $("switcher-list").dataset.items = JSON.stringify(items);
  if (focused) {
    const again = [...list.querySelectorAll("button")].find((b) => b.dataset.key === focused);
    (again || list.querySelector("button") || $("switcher")).focus();
  }
}

function renderSwitcherButton(r) {
  $("sw-club").textContent = r.club;
  $("sw-date").textContent = r.game_date ? dateText(r.game_date) : r.source || "";
}

const switcherPop = popover($("switcher"), $("switcher-pop"), async () => {
  renderSwitcher();
  const first = $("switcher-list").querySelector("button");
  if (first) first.focus();
  try {
    const fresh = await api("/api/saves");
    shownSaves = fresh.saves.slice(0, 12);
    if (!$("switcher-pop").hidden) renderSwitcher();
  } catch { /* the list shown is the one from before */ }
});
$("switcher-list").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-i]");
  if (!b) return;
  const item = JSON.parse($("switcher-list").dataset.items)[b.dataset.i];
  switcherPop.close(false);
  if (item.kind === "reload") reloadSave(false);
  else if (item.kind === "all") { show("picker"); listSaves(); }
  else openSave(shownSaves.find((s) => s.path === item.path));
});

// Only a drag carrying a file (a save from Explorer) shows the drop overlay: dragging a player
// in the plan editor must reach the groups underneath.
const carriesFile = (e) => Boolean(e.dataTransfer) && [...e.dataTransfer.types].includes("Files");
let dragDepth = 0;
addEventListener("dragenter", (e) => { if (!carriesFile(e)) return; e.preventDefault(); if (++dragDepth === 1) $("drop").hidden = false; });
addEventListener("dragleave", (e) => { if (!carriesFile(e)) return; if (--dragDepth === 0) $("drop").hidden = true; });
addEventListener("dragover", (e) => { if (carriesFile(e)) e.preventDefault(); });
addEventListener("drop", (e) => {
  if (!carriesFile(e)) return;
  e.preventDefault(); dragDepth = 0; $("drop").hidden = true;
  const f = e.dataTransfer.files[0];
  if (f) openFile(f);
});
