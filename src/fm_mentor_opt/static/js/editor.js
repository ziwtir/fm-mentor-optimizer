/* ---------------- edit the plan by dragging, or with Move (board GroupEditor) ---------------- */
// Every drag has a Move menu, so the editor works with a keyboard or a touch screen too.
let editing = false, draft = [], drafted = null, scoreSeq = 0, dragUid = null;

// A copy of the groups with one player moved: into a group (index), a new group ("new"), or
// swapped with another player ({ swap: uid }). Empty groups disappear.
function movePlayer(groups, uid, target) {
  const out = groups.map((g) => [...g]);
  const from = out.findIndex((g) => g.includes(uid));
  if (from < 0) return out;
  if (target && typeof target === "object" && "swap" in target) {
    const to = out.findIndex((g) => g.includes(target.swap));
    if (to < 0 || to === from) return out;
    out[from][out[from].indexOf(uid)] = target.swap;
    out[to][out[to].indexOf(target.swap)] = uid;
    return out;
  }
  if (target === from) return out;
  out[from].splice(out[from].indexOf(uid), 1);
  if (target === "new") out.push([uid]);
  else if (out[target]) out[target].push(uid);
  else out[from].push(uid);
  return out.filter((g) => g.length);
}

// Where a player can go: a group with room, a swap with someone in a full group, a new group.
function moveMenu(groups, uid, nameOf = (u) => (lookup.get(u) || {}).name || `Player ${u}`) {
  const from = groups.findIndex((g) => g.includes(uid)), items = [];
  groups.forEach((g, i) => {
    if (i === from) return;
    if (g.length < 3) items.push({ label: `Move to the group with ${nameOf(g[0])}`, target: i });
    else for (const u of g) items.push({ label: `Swap with ${nameOf(u)}`, target: { swap: u } });
  });
  items.push({ label: "Start a new group", target: "new" });
  return items;
}

const groupsOf = (r) => r.groups.map((g) => g.members.map((m) => m.uid));

function startEditing() {
  editing = true;
  draft = groupsOf(report);
  drafted = report.groups;
  renderEditor();
  $("edit-save").focus();
}

function stopEditing() {
  editing = false;
  drafted = null;
  renderPlan(report);
  $("edit-plan").focus();
}

async function rescore() {
  const seq = ++scoreSeq;
  $("edit-status").textContent = "Updating…";
  try {
    const res = await api("/api/score", { ...settingsBody(), groups: draft });
    if (seq !== scoreSeq || !editing) return;
    drafted = res.groups;
    draft = res.groups.map((g) => g.members.map((m) => m.uid));  // the server's order from now on
    $("edit-status").textContent = "";
  } catch (e) {
    if (seq !== scoreSeq) return;
    $("edit-status").textContent = e.message;
  }
  renderEditor();
}

function applyMove(uid, target) {
  draft = movePlayer(draft, uid, target);
  // Show the move at once; the scores follow from the server.
  const byUid = new Map(drafted.flatMap((g) => g.members.map((m) => [m.uid, m])));
  drafted = draft.map((uids) => ({ members: uids.map((u) => byUid.get(u)).filter(Boolean), problems: [], strength: "", pending: true }));
  renderEditor();
  rescore();
}

function editorRow(m, gi) {
  const effect = m.role === "mentor" ? "Mentor"
    : m.lift == null ? "" : `<span class="${boost(m.lift).cls}">${esc(m.boost || boost(m.lift).word)}</span> <span class="sub">${signed(m.lift)}</span>`;
  return `<div class="erow" draggable="true" data-uid="${m.uid}" data-group="${gi}">
    <span class="grip" aria-hidden="true">⠿</span>
    <span class="ename"><b>${esc(m.name)}</b><span class="sub">${m.role === "mentor" ? "Mentor" : "Mentee"}, ${m.age}</span></span>
    <span class="eeffect">${effect}</span>
    <span class="pop-anchor"><button class="btn small" type="button" data-move="${m.uid}" aria-haspopup="menu" aria-expanded="false">Move<span class="sr"> ${esc(m.name)}</span></button></span></div>`;
}

function renderEditor() {
  if (!editing) return;
  $("clear-card").hidden = true;
  $("colhead").hidden = true;
  $("edit-plan").hidden = true;
  $("edit-bar").hidden = false;
  const cards = drafted.map((g, gi) => `<article class="card gcard ecard${g.problems && g.problems.length ? " blocked" : ""}" data-group="${gi}" aria-labelledby="eg-${gi}">
    <header class="ghead"><h3 class="card-title" id="eg-${gi}">${g.members.length ? esc(groupTitle(g)) : "Empty group"}</h3><span class="strength">${esc(g.strength || "")}</span></header>
    ${(g.problems || []).map((p) => `<p class="callout bad">${esc(p)}</p>`).join("")}
    ${g.members.map((m) => editorRow(m, gi)).join("")}</article>`).join("");
  $("group-cards").innerHTML = `${cards}<div class="card newzone" data-group="new"><b>Drop here to start a new group</b><span class="sub">Or use Move on a player.</span></div>`;
}

function closeMoveMenu(refocus) {
  const open = document.querySelector(".move-menu");
  if (!open) return;
  const btn = open.parentElement.querySelector("[data-move]");
  btn.setAttribute("aria-expanded", "false");
  open.remove();
  if (refocus) btn.focus();
}

function openMoveMenu(btn) {
  closeMoveMenu(false);
  const uid = Number(btn.dataset.move), items = moveMenu(draft, uid);
  const menu = document.createElement("div");
  menu.className = "popover move-menu";
  menu.setAttribute("role", "menu");
  menu.innerHTML = items.map((x, i) => `<button class="sw-item action" role="menuitem" type="button" data-i="${i}">${esc(x.label)}</button>`).join("");
  menu.addEventListener("click", (e) => {
    const b = e.target.closest("[data-i]");
    if (!b) return;
    closeMoveMenu(false);
    applyMove(uid, items[Number(b.dataset.i)].target);
    const again = document.querySelector(`[data-move="${uid}"]`);
    if (again) again.focus();
  });
  btn.parentElement.appendChild(menu);
  btn.setAttribute("aria-expanded", "true");
  menu.querySelector("button").focus();
}

$("group-cards").addEventListener("click", (e) => {
  if (!editing) return;
  const btn = e.target.closest("[data-move]");
  if (btn) openMoveMenu(btn);
});
$("group-cards").addEventListener("keydown", (e) => {
  if (!editing || !document.querySelector(".move-menu")) return;
  const items = [...document.querySelectorAll(".move-menu button")], at = items.indexOf(document.activeElement);
  if (e.key === "Escape") { e.stopPropagation(); closeMoveMenu(true); }
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    items[(at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length].focus();
  }
});
document.addEventListener("click", (e) => {
  if (editing && !e.target.closest(".move-menu") && !e.target.closest("[data-move]")) closeMoveMenu(false);
});
$("group-cards").addEventListener("dragstart", (e) => {
  const row = editing && e.target.closest(".erow");
  if (!row) return;
  dragUid = Number(row.dataset.uid);
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", String(dragUid));
  row.classList.add("dragging");
});
$("group-cards").addEventListener("dragend", () => { dragUid = null; document.querySelectorAll(".dragging, .over").forEach((el) => el.classList.remove("dragging", "over")); });
// A drop target has to accept dragenter as well as dragover, or the browser may refuse the drop.
function acceptDrag(e) {
  if (!editing || dragUid == null) return;
  const zone = e.target.closest("[data-group]");
  if (!zone) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
  document.querySelectorAll(".over").forEach((el) => el.classList.remove("over"));
  zone.closest(".ecard, .newzone")?.classList.add("over");
}
$("group-cards").addEventListener("dragenter", acceptDrag);
$("group-cards").addEventListener("dragover", acceptDrag);
$("group-cards").addEventListener("drop", (e) => {
  if (!editing || dragUid == null) return;
  e.preventDefault();
  const row = e.target.closest(".erow"), zone = e.target.closest(".ecard, .newzone");
  if (!zone) return;
  const to = zone.dataset.group === "new" ? "new" : Number(zone.dataset.group);
  const full = to !== "new" && draft[to] && draft[to].length >= 3;
  const target = row && full && Number(row.dataset.uid) !== dragUid ? { swap: Number(row.dataset.uid) } : to;
  const uid = dragUid;
  dragUid = null;
  applyMove(uid, target);
});

$("edit-plan").onclick = startEditing;
$("edit-cancel").onclick = stopEditing;
$("edit-save").onclick = async () => {
  try {
    report = await api("/api/plan", { ...settingsBody(), groups: draft });
    editing = false;
    render(false);
    toast("Your plan is saved. The app keeps it for this save.");
    $("edit-plan").focus();
  } catch (e) {
    toast(e.message, true);
  }
};
$("back-suggested").onclick = async () => {
  try {
    report = await api("/api/plan", { ...settingsBody(), groups: null });
    editing = false;
    render(false);
    toast("Back to the suggested plan.");
    $("edit-plan").focus();
  } catch (e) {
    toast(e.message, true);
  }
};
