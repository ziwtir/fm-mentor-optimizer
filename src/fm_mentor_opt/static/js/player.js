/* ---------------- full player page (board Player) ---------------- */
// Opens from the panel's "Full page", Home's alerts and Loan watch; Back returns to that screen.
const TRAITS = [["professionalism", "Professionalism"], ["determination", "Determination"],
  ["ambition", "Ambition"], ["temperament", "Temperament"], ["pressure", "Pressure"],
  ["sportsmanship", "Sportsmanship"], ["controversy", "Controversy"], ["loyalty", "Loyalty"],
  ["adaptability", "Adaptability"]];
const PAGE_TAB_WORD = { mentoring: "Mentoring", game: "Game time", development: "Development", promises: "Promises", loan: "Loan" };
let pageUid = null, pageFrom = "home", pageOpener = null, pageTab = null;

// His value against his mentor's, rows where the mentor is better first (lower Controversy is better).
function traitRows(own, mentor) {
  return TRAITS.filter(([k]) => own[k] != null && mentor[k] != null).map(([k, label]) => {
    const gap = k === "controversy" ? own[k] - mentor[k] : mentor[k] - own[k];
    return { trait: k, label, own: own[k], mentor: mentor[k], better: gap > 0, gap };
  }).sort((a, b) => Number(b.better) - Number(a.better) || b.gap - a.gap);
}

function pageTabs(kind) {
  if (kind === "loan") return ["loan", "promises"];
  if (kind === "youth") return ["mentoring", "game", "promises"];
  return ["mentoring", "game", "development", "promises"];
}

function pagePlayer(uid) {
  const p = lookup.get(uid);
  if (p) return { kind: p.youth ? "youth" : "squad", p };
  const loan = (report.loans || []).find((x) => x.uid === uid);
  return loan ? { kind: "loan", p: loan } : null;
}

function openPage(uid, tab) {
  const found = pagePlayer(uid);
  if (!found) return;
  if (pageUid == null) {
    pageFrom = document.body.dataset.view && document.body.dataset.view !== "player" ? document.body.dataset.view : "home";
    pageOpener = !$("panel").hidden && panelReturn ? panelReturn : document.activeElement;
  }
  if (!$("panel").hidden) { panelReturn = null; closePanel(); }
  const tabs = pageTabs(found.kind);
  pageTab = tabs.includes(tab) ? tab : tabs[0];
  setView("player");
  pageUid = uid;  // setView clears it for every other screen
  renderPage();
  $("page-name").focus?.();
}

function pageBack() {
  const back = pageFrom || "home", opener = pageOpener;
  pageUid = null;
  setView(back);
  if (opener && opener.isConnected && opener.focus) opener.focus();
  else $(`tab-${back}`).focus?.();
}

function renderPage() {
  const found = pagePlayer(pageUid);
  if (!found) { pageBack(); return; }
  const { kind, p } = found, d = (report.details || {})[String(p.uid)] || {};
  const place = kind === "loan" ? null : panelPlace(report, p);
  $("page-kicker").textContent = kind === "loan" ? "Out on loan" : place.kicker;
  $("page-name").textContent = p.name;
  const unit = p.unit ? (UNIT[p.unit] || "").toLowerCase() : "";
  $("page-meta").textContent = kind === "loan"
    ? `${p.age ?? "–"}, at ${p.club || "his loan club"} until ${p.end ? dateText(p.end) : "the end of the loan"}.`
    : [p.age, unit, kind === "youth" ? "youth team" : "first team"].filter(Boolean).join(", ") + ".";
  const tabs = pageTabs(kind);
  $("page-tabs").innerHTML = tabs.map((t) => `<button class="ptab" role="tab" type="button" id="ptab-${t}" aria-selected="${t === pageTab}" aria-controls="page-body" tabindex="${t === pageTab ? 0 : -1}">${PAGE_TAB_WORD[t]}</button>`).join("");
  $("page-tiles").innerHTML = pageTiles(kind, p, d);
  $("page-body").innerHTML = pageBody(pageTab, kind, p, d, place);
}

function pageTiles(kind, p, d) {
  const promises = (report.promises || []).filter((x) => x.uid === p.uid);
  const next = promises.map((x) => x.deadline).filter(Boolean).sort()[0];
  const tile = (n, label) => `<div class="tile"><b>${n}</b><span>${label}</span></div>`;
  const out = [];
  if (kind === "loan") {
    out.push(tile(num(p.minutes), "minutes at his loan club"), tile(`${p.starts} <span class="of">(${p.sub_apps})</span>`, "starts (as sub)"));
    out.push(tile(p.rating == null ? "–" : Number(p.rating).toFixed(2), "average rating"));
    if (p.potential != null) out.push(tile(p.potential, "potential"));
  } else {
    const gt = p.game_time, most = report.leader_minutes || 0;
    out.push(tile(gt ? num(gt.minutes) : "–", gt && most ? `minutes, ${Math.round((gt.minutes / most) * 100)}% of the most-used` : "minutes"));
    out.push(tile(gt ? `${gt.starts} <span class="of">(${gt.sub_apps})</span>` : "–", "starts (as sub)"));
    out.push(tile(gt && gt.rating != null ? Number(gt.rating).toFixed(2) : "–", "average rating"));
    if (d.current_ability != null) out.push(tile(`${d.current_ability}${d.potential_ability != null ? ` <span class="of">/ ${d.potential_ability}</span>` : ""}`, "ability / potential"));
  }
  if (promises.length) out.push(tile(promises.length, `promise${promises.length === 1 ? "" : "s"}${next ? `, due ${esc(shortDate(next))}` : ""}`));
  return out.join("");
}

const startsText = (n) => `${n} start${n === 1 ? "" : "s"}`;

function pageBody(tab, kind, p, d, place) {
  if (tab === "loan") {
    return `<section class="card"><h3 class="card-title">On loan at ${esc(p.club || "another club")}</h3>
      <p>${p.start ? `Since ${esc(dateText(p.start))}` : "Start date not in the save"}, until ${p.end ? esc(dateText(p.end)) : "the end of the loan"}.</p>
      <p>${num(p.minutes)} minutes this season: ${startsText(p.starts)} and ${p.sub_apps} as a substitute.${p.minutes < LOAN_BARELY && !(report && report.season_started === false) ? ' <span class="warn">Barely playing.</span>' : ""}</p>
      <p class="fineprint">Whether you can recall him depends on the loan’s terms in FM.</p></section>`;
  }
  if (tab === "promises") {
    const mine = (report.promises || []).filter((x) => x.uid === p.uid);
    if (!mine.length) return `<p class="plain">No promises to ${esc(p.name)} in this save.</p>`;
    return `<section class="card">${mine.map((x) => {
      const s = promiseState(x, report.game_date);
      const left = s.daysLeft === 0 ? ", due today" : `, ${s.daysLeft} day${s.daysLeft === 1 ? "" : "s"} left`;
      return `<p><b>${esc(promiseText(x))}</b><br>${x.deadline ? `Due ${esc(dateText(x.deadline))}` : "Due date not in the save"}${s.daysLeft != null && s.active ? left : s.active ? "" : ", finished"}.</p>`;
    }).join("")}<p class="fineprint">The save doesn’t say whether a promise was kept.</p></section>`;
  }
  if (tab === "game") {
    const gt = p.game_time;
    if (!gt) return `<p class="plain">This save has no game time for him.</p>`;
    return `<section class="card"><p>${num(gt.minutes)} minutes for the first team this season: ${startsText(gt.starts)} and ${gt.sub_apps} as a substitute${gt.rating != null ? `, average rating ${Number(gt.rating).toFixed(2)}` : ""}.</p>
      ${gt.other_minutes ? `<p>${num(gt.other_minutes)} minutes for the club’s other teams.</p>` : ""}
      ${p.playing ? `<p>${esc(PLAYING[p.playing][0])}.</p>` : ""}</section>`;
  }
  if (tab === "development") {
    const pts = (report.history_points || {})[String(p.uid)] || [];
    if (pts.length < 2) return `<section class="card"><h3 class="card-title">Personality over your saves</h3><p class="fineprint">Fills in as you open more saves of this career: each one adds a point.</p></section>`;
    return `<section class="card"><h3 class="card-title">Personality over your saves</h3>${devChart(pts)}
      <p class="fineprint">${pts.map(([day, q]) => `${esc(shortDate(day))}: ${fmt(q)}`).join(" · ")}</p></section>`;
  }
  // mentoring
  const warn = (report.trait_warnings || []).filter((w) => w.uid === p.uid).map((w) => `<p class="callout warn">${esc(w.text)}</p>`).join("");
  const g = report.groups.find((x) => x.members.some((m) => m.uid === p.uid));
  if (kind === "youth") return `<section class="card"><p>FM only mentors first-team players. Call him up to the first team to put him in a group.</p></section>`;
  if (!g) {
    const why = (report.unplaced || []).find((x) => x.uid === p.uid);
    return `${warn}<section class="card"><p>${esc(place.kicker)}.${why && why.reason ? ` ${esc(why.reason)}` : ""}</p></section>`;
  }
  const me = g.members.find((m) => m.uid === p.uid);
  if (me.role === "mentor") {
    return `${warn}<section class="card"><h3 class="card-title">Passes his habits on to</h3>${place.links.map((l) => `<p><b>${esc(l.name)}</b> ${esc(l.sub)}: ${esc(l.word)}${l.lift != null ? ` (${signed(l.lift)} personality)` : ""}</p>`).join("")}</section>`;
  }
  const mentor = g.members.find((m) => m.role === "mentor");
  const theirs = mentor ? ((report.details || {})[String(mentor.uid)] || {}).personality : null;
  const own = d.personality;
  if (!mentor || !theirs || !own) return `${warn}<section class="card"><p>${esc(place.kicker)}.</p></section>`;
  const rows = traitRows(own, theirs);
  return `${warn}<section class="card"><h3 class="card-title">What ${esc(mentor.name)} can pass on</h3>
    <p class="fineprint">Bar: ${esc(p.name)}’s value out of 20. Line: ${esc(mentor.name)}’s. Rows where ${esc(mentor.name)} is better come first.</p>
    <div class="traits">${rows.map((r) => `<div class="trow${r.better ? " better" : ""}"><span class="tname">${r.label}</span>
      <span class="tbar" aria-hidden="true"><i style="width:${r.own * 5}%"></i><b style="left:${r.mentor * 5}%"></b></span>
      <span class="tval">${r.own} → ${r.mentor}${r.better ? "" : `<span class="sr">, his own is as good or better</span>`}</span></div>`).join("")}</div></section>`;
}


$("page-back").onclick = pageBack;
$("panel-page").onclick = () => openPage(openUid);
$("page-tabs").addEventListener("click", (e) => {
  const b = e.target.closest(".ptab");
  if (!b) return;
  pageTab = b.id.slice(5);
  renderPage();
  $(b.id).focus();
});
$("page-tabs").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
  const tabs = [...$("page-tabs").querySelectorAll(".ptab")].map((b) => b.id.slice(5));
  const at = tabs.indexOf(pageTab), next = tabs[(at + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
  pageTab = next;
  renderPage();
  $(`ptab-${next}`).focus();
});
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-page]");
  if (b) openPage(Number(b.dataset.page));
});
