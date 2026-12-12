/* ---------------- edit the plan by dragging, or with Move (board GroupEditor) ---------------- */
// Every drag has a Move menu, so the editor works with a keyboard or a touch screen too.
let editing = false, draft = [], drafted = null, scoreSeq = 0, dragUid = null, editKey = null;

// Which save an edit belongs to: a reload of the same save keeps the edit going.
const planKey = (r) => `${r.source}|${r.club}`;

// A copy of the groups with one player moved: into a group (index), a new group ("new"), out of
// the groups ("pool"), or swapped with another player ({ swap: uid }). A player who isn't in a
// group yet comes from the pool; a swap sends the other player there. Empty groups disappear.
function movePlayer(groups, uid, target) {
  const out = groups.map((g) => [...g]);
  const from = out.findIndex((g) => g.includes(uid));
  if (target && typeof target === "object" && "swap" in target) {
    const to = out.findIndex((g) => g.includes(target.swap));
    if (to < 0 || to === from) return out;
    if (from >= 0) out[from][out[from].indexOf(uid)] = target.swap;
    out[to][out[to].indexOf(target.swap)] = uid;
    return out;
  }
  if (target === from) return out;
  if (from >= 0) out[from].splice(out[from].indexOf(uid), 1);
  if (target === "new") out.push([uid]);
  else if (target === "pool") { /* he's out of the groups now */ }
  else if (out[target]) out[target].push(uid);
  else if (from >= 0) out[from].push(uid);
  return out.filter((g) => g.length);
}

// Where a player can go: a group with room, a swap with someone in a full group, a new group,
// and for a player in a group, out of the groups.
function moveMenu(groups, uid, nameOf = (u) => (lookup.get(u) || {}).name || `Player ${u}`) {
  const from = groups.findIndex((g) => g.includes(uid)), items = [];
  groups.forEach((g, i) => {
    if (i === from) return;
    if (g.length < 3) items.push({ label: `Move to the group with ${nameOf(g[0])}`, target: i });
    else for (const u of g) items.push({ label: `Swap with ${nameOf(u)}`, target: { swap: u } });
  });
  items.push({ label: "Start a new group", target: "new" });
  if (from >= 0) items.push({ label: "Take out of the groups", target: "pool" });
  return items;
}

// Youngsters and mentors in the first team who aren't in any group: youngsters first.
function poolOf(r, groups) {
  const placed = new Set(groups.flat());
  const free = (role) => (r.squad || []).filter((p) => p.role === role && !placed.has(p.uid)).map((p) => p.uid);
  return [...free("mentee"), ...free("mentor")];
}

// The draft as cards straight away, from what's known; the scores follow from the server.
function showDraft() {
  const known = new Map((report.squad || []).map((p) => [p.uid, p]));
  for (const g of drafted || []) for (const m of g.members) known.set(m.uid, m);
  drafted = draft.map((uids) => ({ members: uids.map((u) => known.get(u)).filter(Boolean), problems: [], strength: "", pending: true }));
}

const groupsOf = (r) => r.groups.map((g) => g.members.map((m) => m.uid));

function startEditing() {
  editing = true;
  editKey = planKey(report);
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
  showDraft();  // the move at once; the scores follow from the server
  renderEditor();
  rescore();
}

// The same save came back (the extras finished, or FM saved): keep the edit, minus anyone who
// has left the first team, and score it against the new squad.
function keepEditing(r) {
  const team = new Set((r.squad || []).map((p) => p.uid));
  const names = new Map((drafted || []).flatMap((g) => g.members.map((m) => [m.uid, m.name])));
  const gone = draft.flat().filter((u) => !team.has(u));
  draft = draft.map((g) => g.filter((u) => team.has(u))).filter((g) => g.length);
  if (gone.length) {
    toast(`${nameList(gone.map((u) => names.get(u) || "A player"))} left the first team, so ${gone.length === 1 ? "he's" : "they're"} out of your groups.`);
  }
  showDraft();
  renderEditor();
  rescore();
}

function editorRow(m, gi) {
  const lift = m.role === "mentor" || m.lift == null ? ""
    : `<span class="${boost(m.lift).cls}">${esc(m.boost || boost(m.lift).word)}</span> <span class="sub">${signed(m.lift)}</span>`;
  const effect = m.role === "mentor" ? "Mentor" : lift;
  const risks = (m.risks || []).map((x) => `<span class="sub warn">${esc(capital(x))} may slip</span>`).join("");
  return `<div class="erow" draggable="true" data-uid="${m.uid}" data-group="${gi}">
    <span class="grip" aria-hidden="true">⠿</span>
    <span class="ename"><b>${esc(m.name)}</b><span class="sub">${m.role === "mentor" ? "Mentor" : "Mentee"}, ${m.age}</span></span>
    <span class="eeffect">${effect}${risks}</span>
    <span class="pop-anchor"><button class="btn small" type="button" data-move="${m.uid}" aria-haspopup="menu" aria-expanded="false">Move<span class="sr"> ${esc(m.name)}</span></button></span></div>`;
}

function renderEditor() {
  if (!editing) return;
  // Redrawing replaces the Move buttons: put focus back on the one the user was on.
  const menu = document.querySelector(".move-menu"), cards = $("group-cards");
  const active = menu ? menu.parentElement.querySelector("[data-move]") : document.activeElement;
  const refocus = active && cards.contains(active) && active.dataset ? active.dataset.move : null;
  $("clear-card").hidden = true;
  $("colhead").hidden = true;
  $("edit-plan").hidden = true;
  $("edit-bar").hidden = false;
  const cardsHtml = drafted.map((g, gi) => `<article class="card gcard ecard${g.problems && g.problems.length ? " blocked" : ""}" data-group="${gi}" aria-labelledby="eg-${gi}">
    <header class="ghead"><h3 class="card-title" id="eg-${gi}">${g.members.length ? esc(groupTitle(g)) : "Empty group"}</h3><span class="strength">${esc(g.strength || "")}</span></header>
    ${(g.problems || []).map((p) => `<p class="callout bad">${esc(p)}</p>`).join("")}
    ${g.members.map((m) => editorRow(m, gi)).join("")}</article>`).join("");
  const squad = new Map((report.squad || []).map((p) => [p.uid, p]));
  const pool = poolOf(report, draft).map((u) => squad.get(u));
  const poolCard = `<section class="card epool" data-group="pool" aria-labelledby="eg-pool">
    <header class="ghead"><h3 class="card-title" id="eg-pool">Not in a group</h3></header>
    ${pool.length ? `<p class="sub">Youngsters and mentors in your first team who aren’t in a group. Drag one into a group, or use Move.</p>${pool.map((m) => editorRow(m, "pool")).join("")}`
      : `<p class="sub">Every youngster and mentor in your first team is in a group.</p>`}</section>`;
  cards.innerHTML = `${cardsHtml}<div class="card newzone" data-group="new"><b>Drop here to start a new group</b><span class="sub">Or use Move on a player.</span></div>${poolCard}`;
  if (refocus) {
    const again = document.querySelector(`[data-move="${refocus}"]`);
    if (again) again.focus();
  }
}

function closeMoveMenu(refocus) {
  const open = document.querySelector(".move-menu");
  // Removing the focused menu fires focusout, which closes it again: only the first one counts.
  if (!open || open.dataset.closing) return;
  open.dataset.closing = "1";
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
  // A menu is one Tab stop: the arrow keys move between items, Tab leaves (and closes it).
  menu.innerHTML = items.map((x, i) => `<button class="sw-item action" role="menuitem" type="button" tabindex="-1" data-i="${i}">${esc(x.label)}</button>`).join("");
  menu.addEventListener("click", (e) => {
    const b = e.target.closest("[data-i]");
    if (!b) return;
    closeMoveMenu(false);
    applyMove(uid, items[Number(b.dataset.i)].target);
    const again = document.querySelector(`[data-move="${uid}"]`);
    if (again) again.focus();
  });
  // Like the other popovers: it closes once focus leaves it (Tab past the last item, say).
  menu.addEventListener("focusout", (e) => { if (!menu.contains(e.relatedTarget)) closeMoveMenu(false); });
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
  } else if (e.key === "Home" || e.key === "End") {
    e.preventDefault();
    items[e.key === "Home" ? 0 : items.length - 1].focus();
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
  zone.closest(".ecard, .newzone, .epool")?.classList.add("over");
}
$("group-cards").addEventListener("dragenter", acceptDrag);
$("group-cards").addEventListener("dragover", acceptDrag);
$("group-cards").addEventListener("drop", (e) => {
  if (!editing || dragUid == null) return;
  e.preventDefault();
  const row = e.target.closest(".erow"), zone = e.target.closest(".ecard, .newzone, .epool");
  if (!zone) return;
  const to = zone.dataset.group === "new" || zone.dataset.group === "pool" ? zone.dataset.group : Number(zone.dataset.group);
  const full = typeof to === "number" && draft[to] && draft[to].length >= 3;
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
