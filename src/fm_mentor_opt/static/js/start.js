/* ---------------- picker ---------------- */
async function listSaves() {
  try {
    renderSaves(await api("/api/saves"));
  } catch (e) {
    $("saves").innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

function renderSaves({ saves, folders, version }) {
  $("version").textContent = `Version ${version}.`;
  $("rail-version").textContent = `Version ${version}`;
  $("folders").hidden = !folders.length;
  $("folders").innerHTML = folders.length ? "Also looking in " + folders.map((f) =>
    `<span>${esc(f)} <button class="linkbtn" data-remove="${esc(f)}">Remove</button></span>`).join(", ") : "";
  $("folders").querySelectorAll("[data-remove]").forEach((b) => b.addEventListener("click", async () =>
    renderSaves(await api("/api/folders/remove", { path: b.dataset.remove }))));
  if (!saves.length) {
    $("saves").innerHTML = `<div class="empty">No FM saves found. If you keep your saves somewhere else, add that folder below.</div>`;
    return;
  }
  $("saves").innerHTML = saves.slice(0, 12).map((s, i) => `
    <button class="save${s.is_backup ? " backup" : ""}" data-i="${i}">
      <span class="name">${esc(s.name)}</span>
      <span class="meta">${esc(s.game)}</span>
      <span class="meta size">${fmt(s.size_mb, 0)} MB</span>
      <span class="meta">${esc(when(s.modified))}</span>
      <span class="open">Analyse</span>
    </button>`).join("");
  $("saves").querySelectorAll(".save").forEach((b) =>
    b.addEventListener("click", () => openSave(saves[b.dataset.i])));
}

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

async function load(label, request) {
  $("pick-error").hidden = true;
  $("loading-text").textContent = label;
  show("loading");
  try {
    report = await request();
    resetMarket();
    closePanel();
    setView("plan");
    render(true);
    show("results");
  } catch (e) {
    if (e.data && e.data.need_club) return askClub(e.data.path);
    show("picker");
    showError($("pick-error"), e);
  }
}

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
      load(`Reading ${c.name}’s squad…`, () => api("/api/open", { path: clubSave, club: { uid: c.uid, name: c.name } }));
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

const openSave = (s) => load(`Reading “${s.name}”. Long careers take a few seconds.`, () => api("/api/open", { path: s.path }));
const openFile = (f) => {
  if (!f.name.toLowerCase().endsWith(".fm")) {
    showError($("pick-error"), new Error("That isn't an FM save. Save files end in .fm."));
    return;
  }
  load(`Reading “${f.name.replace(/\.fm$/i, "")}”. Long careers take a few seconds.`,
    () => api("/api/upload", f, { "X-Filename": encodeURIComponent(f.name).replace(/%20/g, " "), "Content-Type": "application/octet-stream" }));
};

$("demo").onclick = () => load("Loading the sample squad…", () => api("/api/demo", {}));
$("change").onclick = () => { show("picker"); listSaves(); };

let dragDepth = 0;
addEventListener("dragenter", (e) => { e.preventDefault(); if (++dragDepth === 1) $("drop").hidden = false; });
addEventListener("dragleave", () => { if (--dragDepth === 0) $("drop").hidden = true; });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => {
  e.preventDefault(); dragDepth = 0; $("drop").hidden = true;
  const f = e.dataTransfer.files[0];
  if (f) openFile(f);
});
