/* ---------------- home: since your last save (board Main) ---------------- */
// The server orders the alerts (design doc: promise, lost group, loans, mentor, the rest).
const HOME_SHOWN = 5;
const LEVEL_WORD = { act: "Act now", soon: "Soon", info: "Good to know" };
const HOME_ACTION = { promises: "Open promises", loans: "Open loan watch", plan: "Open the plan" };
let homeAll = false, homeFor = null;

// While promises, loans and game time are still being read, say so: Home is the first screen.
const STILL_READING = "Still reading promises, loans and game time…";
function homeSentence(n, pending) {
  if (!n) return pending ? STILL_READING : "Nothing needs doing right now.";
  const s = n === 1 ? "One thing to look at."
    : n <= HOME_SHOWN ? `${n} things to look at, most urgent first.` : `${n} things to look at. The most urgent are first.`;
  return pending ? `${s} ${STILL_READING}` : s;
}

function homeButton(a) {
  if (a.action === "player") {
    const found = a.uids.length ? pagePlayer(a.uids[0]) : null, p = found && found.p;
    return p ? `<button class="btn" type="button" data-action="player" data-uid="${p.uid}">Open ${esc(p.name)}</button>` : "";
  }
  const label = HOME_ACTION[a.action];
  return label ? `<button class="btn" type="button" data-action="${a.action}">${label}</button>` : "";
}

function renderHome(r) {
  const h = r.home || { alerts: [], count: 0, first_visit: true, changed: [], all_set: 0, glance: {} };
  if (homeFor !== r.source) { homeAll = false; homeFor = r.source; }
  $("home-kicker").textContent = [r.club, r.game_date ? dateText(r.game_date) : ""].filter(Boolean).join(", ");
  $("home-sub").textContent = homeSentence(h.alerts.length, Boolean(r.extras_pending));
  $("home-count").hidden = !h.count;
  $("home-count").textContent = h.count ? String(h.count) : "";
  const shown = homeAll ? h.alerts : h.alerts.slice(0, HOME_SHOWN);
  const alerts = shown.map((a) => `<article class="alert ${a.level}"><p class="kicker level">${LEVEL_WORD[a.level] || ""}</p>
      <h3 class="card-title">${esc(a.title)}</h3><p>${esc(a.body)}</p>${homeButton(a)}</article>`).join("");
  const more = h.alerts.length > shown.length
    ? `<button class="linkbtn more" id="home-more" type="button">Show ${h.alerts.length - shown.length} more</button>` : "";
  const set = h.all_set ? `<p class="allset">${icon("check")} All ${h.all_set} groups in FM match the plan.</p>` : "";
  const g = h.glance || {};
  const stat = (n, label) => `<div><b class="num">${n == null ? "–" : num(n)}</b><span>${label}</span></div>`;
  const glance = `<section class="card glance"><h3 class="card-title">Squad at a glance</h3><div class="gstats">
      ${stat(g.first_team, "first team")}${stat(g.on_loan, "out on loan")}${stat(g.other_teams, "in the club’s other teams")}</div>
      ${g.most_minutes ? `<p class="fineprint">Most minutes: ${esc(g.most_minutes.name)}, ${num(g.most_minutes.minutes)}.</p>` : ""}</section>`;
  const changed = h.first_visit
    ? `<p class="fineprint">Fills in from your next save: personality changes and who joined or left the first team.</p>`
    : h.changed.length ? `<ul>${h.changed.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`
      : `<p class="fineprint">No changes worth showing since your last save.</p>`;
  $("home-body").innerHTML = `<div class="home-grid"><div class="home-alerts">${alerts}${more}${set}</div>
    <aside class="home-side">${glance}<section class="card changed"><h3 class="card-title">Changed since last load</h3>${changed}</section></aside></div>`;
}

$("home-body").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.id === "home-more") {
    homeAll = true;
    renderHome(report);
    const next = document.querySelectorAll("#home-body .alert")[HOME_SHOWN];  // the first new one
    if (next) { next.tabIndex = -1; next.focus(); }
    return;
  }
  const action = b.dataset.action;
  if (action === "player") openPage(Number(b.dataset.uid));
  else if (action) { setView(action); $(`tab-${action}`).focus(); }
});
