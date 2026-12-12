/* ---------------- promises (board Promises) ---------------- */
// FM stores the promise, when it was made and when it's due, but not whether it was kept.
const PROMISE_LATE = 0.75;  // three quarters of the time gone: amber
const DAY = 86400000;
// Squad statuses that come with regular football in FM.
const EXPECT_REGULAR = ["star_player", "important_player", "regular_starter", "first_choice_goalkeeper"];

const dayOf = (iso) => (iso ? Date.parse(`${iso}T00:00:00Z`) : null);

function promiseState(p, gameDate) {
  const now = dayOf(gameDate), made = dayOf(p.made_on), due = dayOf(p.deadline);
  const active = now == null || due == null ? true : now <= due;
  const used = now != null && made != null && due != null && due > made
    ? Math.min(1, Math.max(0, (now - made) / (due - made))) : null;
  const daysLeft = now != null && due != null ? Math.round((due - now) / DAY) : null;
  return { active, used, daysLeft };
}

function promiseText(p) {
  if (p.kind === "playing_time") return "Playing time";
  if (p.kind === "position_and_role") return p.role ? `Position and role: ${p.role}` : "Position and role";
  return "A promise (FM doesn’t name this kind in the save)";
}

const lowerFirst = (s) => s.charAt(0).toLowerCase() + s.slice(1);  // "FM" stays in capitals
const statusWord = (s) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function statusMinutes(squad) {
  const played = squad.filter((p) => p.game_time);
  if (!played.length) return [];
  const leader = played.reduce((a, b) => (b.game_time.minutes > a.game_time.minutes ? b : a));
  const most = leader.game_time.minutes;
  if (!most) return [];
  return played
    .filter((p) => EXPECT_REGULAR.includes(p.squad_status) && p.uid !== leader.uid && p.game_time.minutes < 0.4 * most)
    .map((p) => ({ uid: p.uid, name: p.name, age: p.age, status: statusWord(p.squad_status),
      minutes: p.game_time.minutes, share: p.game_time.minutes / most, leader: leader.name }))
    .sort((a, b) => a.share - b.share);
}

function renderPromises(r) {
  const el = $("promises-body"), all = r.promises || [];
  if (r.extras_pending && !all.length) { el.innerHTML = `<p class="plain">Reading your promises…</p>`; return; }
  const withState = all.map((p) => ({ p, s: promiseState(p, r.game_date) }));
  const active = withState.filter((x) => x.s.active).sort((a, b) => (a.s.daysLeft ?? 1e9) - (b.s.daysLeft ?? 1e9));
  const done = withState.filter((x) => !x.s.active);
  const who = (p) => esc(p.name || "A player who has left");
  const bar = (s) => (s.used == null ? "" : `<span class="pbar${s.used >= PROMISE_LATE ? " late" : ""}" aria-hidden="true"><i style="width:${Math.round(s.used * 100)}%"></i></span>`);
  const left = (s) => (s.daysLeft == null ? "" : s.daysLeft === 0 ? "Due today" : `${s.daysLeft} day${s.daysLeft === 1 ? "" : "s"} left`);
  const parts = [];
  if (!all.length) parts.push(`<p class="plain">No promises in this save.</p>`);
  if (active.length) {
    parts.push(`<section class="card"><h3 class="card-title">Active</h3><div class="sheet-wrap"><table class="sheet promises"><caption class="sr">Promises still running, soonest due first</caption>
      <thead><tr><th scope="col">Player</th><th scope="col">Promise</th><th scope="col">Time used</th><th scope="col">Due</th></tr></thead><tbody>
      ${active.map(({ p, s }) => `<tr><th scope="row"><b>${who(p)}</b>${p.made_on ? `<span class="sub">made ${esc(shortDate(p.made_on))}</span>` : ""}</th>
        <td>${esc(promiseText(p))}</td><td><span class="ptime">${bar(s)}<span class="${s.used != null && s.used >= PROMISE_LATE ? "warn" : ""}">${left(s)}</span></span></td>
        <td><span class="nl">Due </span>${p.deadline ? esc(dateText(p.deadline)) : "not in the save"}</td></tr>`).join("")}
      </tbody></table></div></section>`);
  }
  const cards = [];
  if (done.length) {
    cards.push(`<section class="card"><h3 class="card-title">Finished</h3>${done.map(({ p }) => `<p class="prow-done"><b>${who(p)}</b>, ${esc(lowerFirst(promiseText(p)))}, ended ${esc(dateText(p.deadline))}.</p>`).join("")}
      <p class="fineprint">The save doesn’t say whether these were kept.</p></section>`);
  }
  const status = statusMinutes(r.squad || []);
  if (status.length) {
    cards.push(`<section class="card"><h3 class="card-title">Squad status and minutes</h3><p class="fineprint">Players whose agreed status comes with regular football, playing under 40% of the most-used player’s minutes.</p>
      ${status.map((x) => `<p class="srow"><b>${esc(x.name)}</b> ${x.age}, ${esc(x.status)}<br><span class="warn">${num(x.minutes)} minutes</span>, ${Math.round(x.share * 100)}% of ${esc(x.leader)}’s.</p>`).join("")}</section>`);
  }
  if (cards.length) parts.push(`<div class="pcards">${cards.join("")}</div>`);
  el.innerHTML = parts.join("");
}
