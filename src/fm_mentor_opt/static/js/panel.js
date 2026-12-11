/* ---------------- player panel ---------------- */
let openUid = null, panelReturn = null;
const FACTOR = { age: "Age", squad_status: "Squad status", reputation: "Reputation in the squad", leadership: "Leadership", time_at_club: "Time at the club" };
const STATUS = (s) => (s ? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "Unknown");
const PASSED_ON = ["professionalism", "determination", "ambition", "pressure", "temperament", "sportsmanship"];

// Everyone in the plan, card by card, for previous and next.
function planOrder(groups) {
  return groups.flatMap((g) => g.members.map((m) => m.uid));
}

// Where a player sits in the plan: what the panel says above his name, who he teaches or
// learns from, and his place in the walk through the plan (index is null outside it).
function panelPlace(r, p) {
  const order = planOrder(r.groups), at = order.indexOf(p.uid);
  const g = r.groups.find((x) => x.members.some((m) => m.uid === p.uid));
  const sub = (m) => `${m.age}, ${(UNIT[m.unit] || "").toLowerCase()}`;
  let kicker, links = [], linkTitle = "";
  if (p.youth) kicker = "Youth team";
  else if (g) {
    const mentor = g.members.find((m) => m.uid === p.uid).role === "mentor";
    kicker = `${mentor ? "Mentor" : "Mentee"} in ${groupTitle(g)}`;
    if (mentor) {
      linkTitle = "Passes his habits on to";
      links = g.members.filter((m) => m.role !== "mentor").map((m) => ({ uid: m.uid, name: m.name, sub: sub(m), word: m.boost || boost(m.lift).word, lift: m.lift }));
    } else {
      linkTitle = "Learns from";
      links = g.members.filter((m) => m.role === "mentor").map((m) => ({ uid: m.uid, name: m.name, sub: sub(m), word: "Mentor", lift: null }));
    }
  } else kicker = p.role === "flagged" ? "Keep out of mentoring" : "Not in a group";
  return { kicker, index: at < 0 || p.youth ? null : at + 1, total: order.length, links, linkTitle };
}

// Open a player's panel. focus: "close" when it opens from the page, "name" when moving
// from one player to another inside it, false to leave focus where it is.
function openPlayer(uid, focus = "close") {
  const p = lookup.get(uid);
  if (!p) return;
  if (focus && openUid == null) panelReturn = document.activeElement;
  openUid = uid;
  const d = (report.details || {})[String(uid)] || {};
  const place = panelPlace(report, p);
  $("panel-kicker").textContent = place.kicker;
  $("panel-kicker").className = `kicker${p.role === "flagged" && !p.youth ? " bad" : ""}`;
  $("panel-name").textContent = p.name;
  $("panel-nav").hidden = place.index == null;
  $("panel-count").textContent = place.index == null ? "" : `${place.index} of ${place.total} in the plan`;
  const years = d.years_at_club != null ? `, ${d.years_at_club < 1 ? "under a year" : `${fmt(d.years_at_club, 0)} year${Math.round(d.years_at_club) === 1 ? "" : "s"}`} at the club` : "";
  $("panel-meta").textContent = `${p.age}, ${(UNIT[p.unit] || "").toLowerCase()}${d.squad_status ? `, ${STATUS(d.squad_status).toLowerCase()}` : ""}${years}`;

  const parts = [];
  if (place.links.length) {
    parts.push(`<h3>${esc(place.linkTitle)}</h3><div class="plinks">${place.links.map((x) => `<button class="plink" type="button" data-uid="${x.uid}">`
      + `<span class="pname"><b>${esc(x.name)}</b><span class="sub">${esc(x.sub)}</span></span>`
      + `<span class="peffect">${x.lift == null ? `<span class="mutedtxt">${esc(x.word)}</span>` : `<span class="${boost(x.lift).cls}">${esc(x.word)}</span><span class="sub">${signed(x.lift)} personality</span>`}</span>`
      + `<span class="chev">${icon("chevron-right")}</span></button>`).join("")}</div>`);
  }
  const grp = report.groups.find((x) => x.members.some((m) => m.uid === uid));
  const lift = grp && p.role !== "mentor" ? grp.members.find((m) => m.uid === uid) : null;
  parts.push(`<div class="bignums">
    <div><b>${fmt(p.quality)}</b><span>Personality, of 20</span></div>
    ${p.youth ? "" : `<div><b>${Math.round(p.influence * 100)}</b><span>Say in the dressing room, of 100</span></div>`}
    ${lift ? `<div><b class="good">${fmt(grp.signal)}</b><span>Group level: ${esc(boost(lift.lift).word.toLowerCase())}</span></div>` : ""}
  </div>`);

  const flags = (p.flags || []).map(plainFlag);
  if (p.role === "flagged") parts.push(`<div class="callout bad"><b>Keep him out of every group.</b> ${esc(flags.join(". "))}. With this much say, youngsters copy his habits.</div>`);
  else if (flags.length && p.role === "mentee") parts.push(`<div class="callout warn">${esc(flags.join(". "))}.</div>`);
  const slips = (report.trait_warnings || []).filter((w) => w.uid === uid);
  if (slips.length) parts.push(`<div class="callout warn">${slips.map((w) => esc(w.text)).join(" ")}</div>`);
  const out = (report.unplaced || []).find((x) => x.uid === uid && x.reason);
  if (out) parts.push(`<div class="callout warn">Left out. ${esc(out.reason)}</div>`);

  if (d.personality) {
    const row = (k) => {
      const v = d.personality[k];
      if (v == null) return "";
      const label = k.replace(/^./, (c) => c.toUpperCase());
      const counts = PASSED_ON.includes(k) || k === "controversy";
      const bad = k === "controversy" && v >= 15;
      return `<div class="${counts ? "" : "unused"}"><span>${label}</span><b class="${bad ? "bad" : ""}">${v}</b></div>`;
    };
    parts.push(`<h3>Personality</h3><div class="attrs">${[...PASSED_ON, "controversy", "loyalty", "adaptability"].map(row).join("")}</div>
      <p class="fineprint" style="margin:6px 0 0">The first six are what a mentor passes on. Controversy counts against a player above 10. Loyalty and adaptability aren’t part of mentoring.</p>`);
  }

  const gt = p.game_time;
  if (gt) {
    const youthOnly = p.youth || (gt.minutes === 0 && gt.other_minutes > 0);
    parts.push(`<h3>This season</h3><div class="season">
      <div><b>${gt.starts}</b><span>Starts</span></div><div><b>${gt.sub_apps}</b><span>From the bench</span></div>
      <div><b>${num(gt.minutes)}</b><span>Minutes</span></div><div><b>${rating(gt)}</b><span>Rating</span></div></div>
      ${gt.other_minutes ? `<p class="plain" style="margin-top:8px">Plus ${num(gt.other_minutes)} minutes for the club’s other teams.</p>` : ""}`);
    if (p.playing === "barely" && !youthOnly) {
      const share = report.leader_minutes ? Math.round((gt.minutes / report.leader_minutes) * 100) : null;
      parts.push(`<div class="callout warn"><b>Barely playing.</b> ${gt.starts} start${gt.starts === 1 ? "" : "s"} and ${gt.sub_apps} from the bench, ${num(gt.minutes)} minutes${share != null ? `, ${share}% of your busiest player’s` : ""}. Youngsters develop through match time too, so a group alone won’t do it.</div>`);
    }
  } else if (report.extras_pending) {
    parts.push(`<h3>This season</h3><p class="plain">Reading game time…</p>`);
  }
  const mor = morale(p.morale);
  const extra = [];
  if (p.morale) extra.push(`Morale ${esc(mor.word.toLowerCase())}`);
  if (p.promised_game_time) extra.push(`You promised him game time by <b>${esc(dateText(p.promised_game_time))}</b>`);
  if (d.potential_ability != null) extra.push(`Ability ${d.current_ability} now, potential ${d.potential_ability}`);
  if (extra.length) parts.push(`<p class="plain" style="margin-top:12px">${extra.join(". ")}.</p>`);
  if (d.influence) {
    const factorText = { age: `${p.age}`, squad_status: STATUS(d.squad_status), reputation: `Above ${Math.round(d.influence.reputation.value * 100)}% of the squad`, leadership: `${d.leadership}`, time_at_club: d.years_at_club == null ? "Unknown" : `${fmt(d.years_at_club, 1)} years` };
    parts.push(`<h3>Why he has ${p.influence >= 0.6 ? "a big" : p.influence >= 0.35 ? "some" : "little"} say</h3>` + Object.entries(d.influence).map(([k, f]) => `
      <div class="factor"><span>${FACTOR[k] || k} <span class="mutedtxt">· counts ${Math.round(f.weight * 100)}%</span></span><b>${esc(factorText[k] ?? "")}</b>
      <div class="barline"><i style="width:${Math.round(f.value * 100)}%"></i></div></div>`).join(""));
  }
  if (p.action) parts.push(`<div class="callout info" style="margin-top:12px">${esc(p.action)}.</div>`);

  $("panel-body").innerHTML = parts.join("");
  document.querySelectorAll(".open[data-uid]").forEach((el) => el.classList.remove("open"));
  document.querySelectorAll(`tr[data-uid="${uid}"], .prow[data-uid="${uid}"]`).forEach((el) => el.classList.add("open"));
  $("panel").hidden = false;
  if (focus === "close") $("panel-close").focus();
  else if (focus === "name") $("panel-name").focus();
}

function stepPlayer(by) {
  const order = planOrder(report.groups), at = order.indexOf(openUid);
  if (at < 0) return;
  openPlayer(order[(at + by + order.length) % order.length], false);
  const now = lookup.get(openUid);  // focus stays on the arrow: say who's shown now
  $("panel-live").textContent = now ? `${now.name}, ${$("panel-count").textContent}` : "";
}
$("panel-prev").onclick = () => stepPlayer(-1);
$("panel-next").onclick = () => stepPlayer(1);

function closePanel() {
  if (openUid == null && $("panel").hidden) return;
  openUid = null;
  $("panel").hidden = true;
  document.querySelectorAll(".open[data-uid]").forEach((el) => el.classList.remove("open"));
  if (panelReturn && document.contains(panelReturn)) panelReturn.focus();
  panelReturn = null;
}
$("panel-close").onclick = closePanel;
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("panel").hidden) closePanel(); });
// One listener for every player name, row and map dot, wherever they are drawn.
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-uid]");
  if (!el || !["pl", "prow", "srow", "mapdot", "plink"].some((c) => el.classList.contains(c))) return;
  openPlayer(Number(el.dataset.uid), $("panel").contains(el) ? "name" : "close");
});
document.addEventListener("keydown", (e) => {
  const el = e.target.closest && e.target.closest(".mapdot");
  if (el && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openPlayer(Number(el.dataset.uid)); }
});
