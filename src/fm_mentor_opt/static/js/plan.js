/* ---------------- mentoring ages ---------------- */
const agesPop = popover($("ages-btn"), $("ages-pop"), () => $("max_mentee_age").focus());
let timer;
for (const id of ["max_mentee_age", "min_mentor_age"]) {
  $(id).addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const el = $(id);
      if (!el.checkValidity() || el.value === "") return;
      $("busy").hidden = false;
      try {
        report = await api("/api/analyze", settingsBody());
        render(false);
        if (market.shown) searchMarket();
      } catch (e) {
        $("busy").textContent = e.message;
        setTimeout(() => { $("busy").hidden = true; $("busy").textContent = "Updating…"; }, 2500);
        return;
      }
      $("busy").hidden = true;
    }, 350);
  });
}

/* ---------------- views ---------------- */
const VIEWS = ["home", "plan", "map", "progress", "loans", "promises", "market", "squad"];
function setView(v) {
  document.body.dataset.view = v;
  const page = v === "player";  // the player page has no tab: the tab he came from stays chosen
  $("player-view").hidden = !page;
  if (!page) pageUid = null;
  for (const name of VIEWS) {
    const on = v === name;
    $(`${name}-view`).hidden = !on;
    if (page) continue;
    $(`tab-${name}`).setAttribute("aria-selected", on);
    $(`tab-${name}`).tabIndex = on ? 0 : -1;
  }
  if (v === "map" && report) renderMap(report);  // drawn at the width it now has
  const tab = $(`tab-${v}`);  // the narrow tab bar scrolls: keep the chosen tab in sight
  if (tab && tab.scrollIntoView) tab.scrollIntoView({ block: "nearest", inline: "nearest" });
}
for (const name of VIEWS) $(`tab-${name}`).onclick = () => setView(name);
$("tablist").addEventListener("keydown", (e) => {
  const keys = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
  if (!(e.key in keys) && e.key !== "Home" && e.key !== "End") return;
  e.preventDefault();
  const at = VIEWS.findIndex((n) => $(`tab-${n}`).getAttribute("aria-selected") === "true");
  const next = e.key === "Home" ? 0 : e.key === "End" ? VIEWS.length - 1 : (at + keys[e.key] + VIEWS.length) % VIEWS.length;
  setView(VIEWS[next]);
  $(`tab-${VIEWS[next]}`).focus();
});

/* ---------------- results ---------------- */
let lookup = new Map();  // uid -> player JSON (squad and youth), for the player panel

function render(animate) {
  const r = report, c = r.counts;
  lookup = new Map();
  for (const p of r.squad) lookup.set(p.uid, p);
  const pr = r.prospects || { promote: [], fine: [], skip: [] };
  for (const p of [...pr.promote, ...pr.fine, ...pr.skip]) if (!lookup.has(p.uid)) lookup.set(p.uid, { ...p, youth: true });

  $("club").textContent = r.club;
  renderSwitcherButton(r);
  $("change-club").hidden = !(r.club_picked || r.club_guessed);
  const flaggedText = c.flagged === 1 ? "1 shouldn’t be near them" : `${c.flagged} shouldn’t be near them`;
  $("summary").textContent = `${c.players} first-team players. ${c.mentees} are young enough to mentor, ${c.mentors} would make good mentors, and ${c.flagged ? flaggedText : "nobody needs keeping away"}.`;
  const lo = r.left_out || {}, skipped = [];
  if (lo.other_teams) skipped.push(`${lo.other_teams} youth and reserve players`);
  if (lo.loaned_out) skipped.push(`${lo.loaned_out} out on loan`);
  const date = r.game_date ? `, ${dateText(r.game_date)}` : "";
  $("source").textContent = (r.source ? `From ${r.source}${date}. ` : "") + (skipped.length ? `Left out ${skipped.join(" and ")}, because FM only lets the first team take part.` : "");
  for (const k of ["max_mentee_age", "min_mentor_age"]) $(k).value = r.settings[k];
  $("notes").hidden = !r.notes.length;
  $("notes").innerHTML = r.notes.map((n) => `<p>${esc(n)}</p>`).join("");
  $("reload").hidden = !r.reloadable;

  renderTiles(r);
  renderLoans(r);
  renderPromises(r);
  renderHome(r);
  renderPlan(r);
  renderKeepout(r);
  renderProspects(r);
  renderCurrent(r);
  renderMap(r);
  renderSquad(r);
  renderProgress(r);
  if (openUid != null) lookup.has(openUid) ? openPlayer(openUid, false) : closePanel();
  if (pageUid != null && document.body.dataset.view === "player") {  // keep an open page current
    const onTab = document.activeElement && document.activeElement.classList && document.activeElement.classList.contains("ptab");
    renderPage();
    if (onTab && pageUid != null) $(`ptab-${pageTab}`).focus();
  }
  watchExtras();
}

// How a lift reads in a sentence: "a big boost", "little change", "held back".
function boostPhrase(lift) {
  const w = boost(lift).word;
  return w === "Little change" || w === "Held back" || w === "–" ? w.toLowerCase() : `a ${w.toLowerCase()}`;
}

let highlightBarely = false;
function renderTiles(r) {
  const cur = r.coverage.current, rec = r.coverage.recommended, n = r.counts.mentees;
  const mentees = r.squad.filter((p) => p.role === "mentee");
  const barely = mentees.filter((p) => p.playing === "barely").length;
  let gameTime;
  if (!mentees.length) gameTime = `<span>Game time</span><b class="mutedtxt tile-word">No mentees to check</b>`;
  else if (r.extras_pending) gameTime = `<span>Game time</span><b class="mutedtxt tile-word">Reading game time…</b>`;
  else if (!mentees.some((p) => p.game_time)) gameTime = `<span>Game time</span><b class="mutedtxt tile-word">Not in this save</b>`;
  else if (!r.season_started) gameTime = `<span>Game time</span><b class="mutedtxt tile-word">Too early in the season</b>`;
  else {
    gameTime = `<span>Mentees barely playing</span><b class="${barely ? "warn" : "good"}">${barely} of ${mentees.length}</b>`
      + (barely ? `<button class="linkbtn" id="hl-barely" type="button" aria-pressed="${highlightBarely}">${highlightBarely ? "Stop highlighting" : "Highlight them"}</button>` : `<span class="sub">Everyone is getting games</span>`);
  }
  const placedSub = r.held_out ? `${r.held_out} left out to protect their Professionalism or Determination`
    : !n ? "No youngsters to mentor" : rec.mentored >= n ? "Every youngster has a mentor" : `${n - rec.mentored} without a group`;
  const change = rec.avg_lift == null ? `<b class="mutedtxt tile-word">No groups yet</b>`
    : `<b>${cur && cur.avg_lift != null ? `${signed(cur.avg_lift)} <span class="arrow">→</span> ` : ""}<span class="good">${signed(rec.avg_lift)}</span></b>`
      + `<span class="sub">${cur && cur.avg_lift != null ? `From ${boostPhrase(cur.avg_lift)} to ${boostPhrase(rec.avg_lift)}` : `${boostPhrase(rec.avg_lift).replace(/^./, (c) => c.toUpperCase())} on average`}</span>`;
  const out = r.flagged.length;
  $("tiles").innerHTML = `
    <div class="tile"><span>Youngsters in a group</span><b>${cur ? `${cur.mentored} <span class="arrow">→</span> ` : ""}<span class="good">${rec.mentored}</span><span class="arrow of"> of ${n}</span></b><span class="sub">${esc(placedSub)}</span></div>
    <div class="tile"><span>Average personality change</span>${change}</div>
    <div class="tile"><span>Keep out of mentoring</span><b class="${out ? "bad" : "good"}">${out ? `${out} player${out === 1 ? "" : "s"}` : "Nobody"}</b>${out ? `<button class="linkbtn" id="show-keepout" type="button">Show the list</button>` : `<span class="sub">No bad influences with a big say</span>`}</div>
    <div class="tile">${gameTime}</div>`;
  document.body.classList.toggle("hl-barely", highlightBarely && barely > 0);
}
$("tiles").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.id === "show-keepout") {
    setView("plan");
    $("keepout-title").focus();
    $("keepout-title").scrollIntoView({ block: "start", behavior: "smooth" });
  } else if (b.id === "hl-barely") {
    highlightBarely = !highlightBarely;
    setView("plan");
    renderTiles(report);
    $("hl-barely").focus();
  }
});

/* ---------------- the plan: steps you tick ---------------- */
// A step's key: what it is, then its players' uids in ascending order. Kept with the save's plan.
const tickKey = (kind, uids) => `${kind}:${[...uids].sort((a, b) => a - b).join(",")}`;

function planSteps(r) {
  const ticked = new Set(r.ticked || []);
  const uidsOf = (g) => g.members.map((m) => m.uid);
  const planned = new Set(r.groups.map((g) => tickKey("g", uidsOf(g))));
  const flagged = new Set(r.flagged.map((p) => p.uid));
  const out = new Map();
  for (const g of r.current_groups) for (const x of g.members) if (flagged.has(x.uid)) out.set(x.uid, x.name);
  const clear = [];
  if (out.size) {
    const key = tickKey("out", [...out.keys()]);
    clear.push({ key, title: `Take ${nameList([...out.values()])} out of mentoring`,
      detail: out.size === 1 ? "He drags youngsters’ personalities down." : "They drag youngsters’ personalities down.",
      done: ticked.has(key), locked: false });
  }
  for (const g of r.current_groups) {
    if (!g.members.length || planned.has(tickKey("g", uidsOf(g)))) continue;
    const key = tickKey("break", uidsOf(g));
    clear.push({ key, title: `Break up ${g.label} in FM`, detail: `${nameList(g.members.map((x) => x.name))}.`, done: ticked.has(key), locked: false });
  }
  const groups = r.groups.map((g) => {
    const key = tickKey("g", uidsOf(g));
    const blocked = Boolean(g.problems && g.problems.length);  // FM won't take it as it is
    return { key, group: g, blocked, done: !blocked && (Boolean(g.already) || ticked.has(key)), locked: Boolean(g.already) || blocked };
  });
  return { clear, groups };
}

function doneCount(steps) {
  const all = [...steps.clear, ...steps.groups.filter((s) => !s.blocked)];
  return { done: all.filter((s) => s.done).length, total: all.length };
}

function planIntro(r) {
  const s = planSteps(r), n = s.clear.length + s.groups.filter((g) => !g.blocked).length;
  const count = `${n} step${n === 1 ? "" : "s"}.`;
  if (r.groups_read === false) return `${count} Your current groups couldn't be read from this save, so tick each step yourself once it's done in FM.`;
  return `${count} Groups you've set up tick themselves when you save in FM and reload here. Tick any step yourself as you go.`;
}

function gamesText(m, r) {
  const gt = m.game_time;
  if (gt) {
    const games = gt.starts + gt.sub_apps;
    return games ? `${games} game${games === 1 ? "" : "s"}, ${num(gt.minutes)} min` : "No games yet";
  }
  return r.extras_pending ? "Reading game time…" : "–";
}

const qWidth = (q) => Math.max(0, Math.min(100, Math.round(((q ?? 0) / 20) * 100)));
const capital = (s) => s.replace(/^./, (c) => c.toUpperCase());

function planRow(m, partial, r) {
  const mentor = m.role === "mentor";
  const sub = [`${mentor ? "Mentor" : "Mentee"}, ${(UNIT[m.unit] || "").toLowerCase()}, ${m.age}`];
  if (partial && !m.stays) sub.push("moves in");
  const promise = m.promised_game_time ? `<span class="promise" title="You promised him game time by ${esc(dateText(m.promised_game_time))}">Promised games</span>` : "";
  const barely = m.playing === "barely";
  const b = mentor ? null : boost(m.lift);
  const effect = mentor ? `<span class="mutedtxt">Mentor</span>`
    : `<span class="${b.cls}">${esc(m.boost || b.word)}</span><span class="sub">${signed(m.lift)} personality</span>`;
  const risks = (m.risks || []).map((x) => `<span class="sub warn">${esc(capital(x))} may slip</span>`).join("");
  return `<button class="prow${barely ? " barely" : ""}" type="button" data-uid="${m.uid}">`
    + `<span class="pname"><b>${esc(m.name)}</b>${promise}<span class="sub">${esc(sub.join(" · "))}</span></span>`
    + `<span class="pq"><span class="num">${fmt(m.quality)}</span><span class="qbar" aria-hidden="true"><i style="width:${qWidth(m.quality)}%"></i></span></span>`
    + `<span class="pgames${barely ? " warn" : ""}">${esc(gamesText(m, r))}${barely ? `<span class="sub warn">Barely playing</span>` : ""}</span>`
    + `<span class="peffect">${effect}${risks}</span>`
    + `<span class="chev">${icon("chevron-right")}</span></button>`;
}

function groupTitle(g) {
  const lead = g.members.find((m) => m.role === "mentor") || g.members[0];
  return g.name || `New group with ${lead ? lead.name : "no mentor"}`;
}

function tickBox(step, label) {
  return `<label class="tick${step.locked ? " locked" : ""}"><input type="checkbox" data-key="${esc(step.key)}"${step.done ? " checked" : ""}${step.locked ? " disabled" : ""}>${label}</label>`;
}

function groupCard(step, i, r) {
  const g = step.group, title = groupTitle(g);
  const partial = r.current_groups.length > 0 && !g.already && g.members.some((m) => m.stays);
  const status = step.blocked ? `<span class="gstatus">FM won’t take this yet</span>`
    : g.already ? `<span class="gstatus">${icon("lock")}Set up in FM</span>`
    : partial ? `<span class="gstatus">Change this group</span>` : `<span class="gstatus">New group</span>`;
  return `<article class="card gcard" aria-labelledby="gt-${i}">
    <header class="ghead"><h3 class="card-title" id="gt-${i}">${esc(title)}</h3><span class="strength" title="Group personality level ${fmt(g.signal)} of 20">${esc(g.strength || ratingWord(g.signal))}</span>${status}${tickBox(step, `<span>Done in FM<span class="sr">: ${esc(title)}</span></span>`)}</header>
    ${(g.problems || []).map((p) => `<p class="callout bad">${esc(p)}</p>`).join("")}
    ${g.members.map((m) => planRow(m, partial, r)).join("")}
  </article>`;
}

function renderPlanProgress(r) {
  const n = doneCount(planSteps(r));
  $("done-count").textContent = `${n.done} of ${n.total}`;
  $("done-fill").style.width = `${n.total ? Math.round((n.done / n.total) * 100) : 0}%`;
  $("donebar").hidden = !n.total;
  $("allset").hidden = !(n.total && n.done === n.total);
}

const EDITED_NOTE = "This is your own plan. The app keeps it for this save until you go back to the suggested one.";

function renderPlan(r) {
  const s = planSteps(r), none = !r.groups.length;
  // The same save reloaded (the extras arrived, or FM saved) keeps an edit going; another
  // save, or no edit, ends it.
  const keep = editing && editKey === planKey(r);
  if (!keep) editing = false;
  $("edit-bar").hidden = !keep;
  $("edit-plan").hidden = none && !r.edited;
  $("back-suggested").hidden = !r.edited;
  $("edited-note").hidden = !r.edited;
  $("edited-note").textContent = EDITED_NOTE + (r.suggested_note ? ` ${r.suggested_note}` : "");
  $("plan-intro").textContent = none ? "" : planIntro(r);
  const mem = r.memory;
  $("plan-memory").hidden = !mem;
  if (mem) $("plan-memory").textContent = `Last visit${mem.game_date ? ` (${dateText(mem.game_date)})` : ""}: ${mem.set_up} of ${mem.total} group${mem.total === 1 ? "" : "s"} set up.`;
  const changes = mem ? mem.changes : [];
  $("plan-changes").hidden = !changes.length;
  $("plan-changes").innerHTML = changes.map((c) => `<li>${esc(c)}</li>`).join("");
  const slips = r.trait_warnings || [];
  $("slips").hidden = !slips.length;
  $("slip-list").innerHTML = slips.map((w) => `<li>${esc(w.text)}</li>`).join("");
  $("clear-card").hidden = !s.clear.length;
  $("clear-list").innerHTML = s.clear.map((x) => `<li>${tickBox(x, `<span><b>${esc(x.title)}</b><span class="sub">${esc(x.detail)}</span></span>`)}</li>`).join("");
  $("colhead").hidden = none;
  $("colhead-title").textContent = s.clear.length ? "Then set up these groups" : "Set up these groups";
  if (!keep) $("group-cards").innerHTML = s.groups.map((x, i) => groupCard(x, i, r)).join("");
  $("no-groups").hidden = !none;
  $("no-groups").textContent = none ? "No groups to suggest. You need at least one senior player with a good personality and two young players in the first team. Try raising the mentee age or lowering the mentor age under Mentoring ages." : "";
  $("plan-key").hidden = none;
  renderPlanProgress(r);
  if (keep) keepEditing(r);
}

// Ticking a step by hand: shown at once, then remembered with the save's plan.
$("plan-block").addEventListener("change", async (e) => {
  const box = e.target.closest && e.target.closest("input[data-key]");
  if (!box || !report) return;
  const key = box.dataset.key, done = box.checked, before = report.ticked || [];
  report.ticked = done ? [...new Set([...before, key])] : before.filter((k) => k !== key);
  renderPlanProgress(report);
  try {
    report.ticked = (await api("/api/tick", { key, done })).ticked;
  } catch {
    report.ticked = before;
    box.checked = !done;
    toast("Couldn't save that tick. Try again.", true);
  }
  renderPlanProgress(report);
});

function renderKeepout(r) {
  $("keepout-block").hidden = !r.flagged.length;
  $("keepout").innerHTML = r.flagged.map((p) => `
    <div class="list-row"><span><i class="card-icon red" aria-hidden="true"></i><button class="pl" data-uid="${p.uid}">${esc(p.name)}</button> <span class="mutedtxt">${p.age}, ${esc(UNIT[p.unit])}</span>
      <span class="why">${esc(p.flags.map(plainFlag).join(". "))}.</span></span>
      <span class="pq"><span class="num">${fmt(p.quality)}</span><span class="qbar" aria-hidden="true"><i style="width:${qWidth(p.quality)}%"></i></span></span></div>`).join("");
}

function renderProspects(r) {
  const pr = r.prospects || { promote: [], fine: [], skip: [], read: 0 };
  $("prospects-block").hidden = !pr.read;
  if (!pr.read) return;
  $("prospects").innerHTML = pr.promote.length ? pr.promote.map((p) => {
    const youth = p.game_time && p.game_time.other_minutes ? ` · ${num(p.game_time.other_minutes)} youth minutes` : "";
    return `<div class="list-row"><span><button class="pl" data-uid="${p.uid}">${esc(p.name)}</button> <span class="mutedtxt">${p.age}, ${esc(UNIT[p.unit])}${youth}</span>
      <span class="act">${esc(p.action)}.</span></span>
      <span class="up" title="${signed(p.lift)} personality points (${fmt(p.quality)} now)" style="white-space:nowrap">${boost(p.lift).word}</span></div>`;
  }).join("") : `<p class="plain">None of your youth players need promoting for mentoring right now.</p>`;
  const rest = [];
  if (pr.fine.length) rest.push(`<b>Fine where they are:</b> ${pr.fine.map((p) => esc(p.name)).join(", ")}. Their personality is already strong.`);
  if (pr.skip.length) rest.push(`<b>Not worth moving up:</b> ${pr.skip.map((p) => `<span title="${esc(p.reason)}">${esc(p.name)}</span>`).join(", ")}.`);
  $("prospects-rest").innerHTML = rest.join(" ");
  $("prospects-rest").hidden = !rest.length;
}

function renderCurrent(r) {
  $("current-block").hidden = !r.current_groups.length;
  $("current").innerHTML = r.current_groups.map((g) => {
    const bad = g.members.filter((m) => m.role === "flagged");
    const names = g.members.map((m) => `${m.role === "flagged" ? `<i class="card-icon red" aria-label="Keep out"></i>` : ""}${esc(m.name)}`).join(", ");
    const slips = g.slips || [];
    const verdict = bad.length
      ? `Contains ${bad.length === 1 ? "a player" : `${bad.length} players`} to keep out.`
      : g.members.length < 3 ? "Too small to count in game."
      : slips.length ? esc(slips.join(" ")) : "No red flags.";
    return `<div class="cg"><b>${esc(g.label)}</b>: ${names || "nobody readable"}<div class="verdict">${verdict}</div></div>`;
  }).join("");
  $("unplaced-block").hidden = !r.unplaced.length;
  $("unplaced").textContent = r.unplaced.map((p) => `${p.name} (${p.age}).${p.reason ? ` ${p.reason}` : ""}`).join(" ");
}

/* ---------------- copy plan ---------------- */
$("copy-plan").onclick = async () => {
  if (!report || !report.plan_text) return;
  toast(await copyText(report.plan_text) ? "Plan copied. Paste it into your notes or a post." : "Couldn't copy the plan.", false);
};

/* ---------------- game time arrives after the plan ---------------- */
let extrasTimer = null, extrasSeq = 0;
function watchExtras() {
  clearTimeout(extrasTimer);
  const seq = ++extrasSeq;
  if (!report || !report.extras_pending) return;
  let failures = 0;
  const tick = async () => {
    if (seq !== extrasSeq) return;
    try {
      const status = await api("/api/extras");
      if (seq !== extrasSeq) return;
      if (status.pending) { extrasTimer = setTimeout(tick, 1500); return; }
      const fresh = await api("/api/analyze", settingsBody());
      if (seq !== extrasSeq) return;
      report = fresh;
      render(false);
    } catch {
      if (++failures < 5 && seq === extrasSeq) extrasTimer = setTimeout(tick, 3000);
    }
  };
  extrasTimer = setTimeout(tick, 1200);
}
