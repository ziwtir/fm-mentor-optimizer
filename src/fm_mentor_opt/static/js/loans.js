/* ---------------- loan watch (board Loans) ---------------- */
// Minutes this season at the loan club: under 450 is barely playing, up to 1,500 is some.
const LOAN_BARELY = 450, LOAN_SOME = 1500, LOAN_SHOWN = 12;
let loansAll = false, loansFor = null;  // "Show N more" pressed, for this save

function loanLevel(minutes) {
  return minutes < LOAN_BARELY ? "barely" : minutes <= LOAN_SOME ? "some" : "regular";
}

function loanBuckets(loans) {
  const out = { total: loans.length, barely: 0, some: 0, regular: 0 };
  for (const x of loans) out[loanLevel(x.minutes)] += 1;
  return out;
}

function loanRows(loans) {
  return [...loans].sort((a, b) => a.minutes - b.minutes || a.name.localeCompare(b.name));
}

function renderLoans(r) {
  const el = $("loans-body"), loans = r.loans || [];
  if (loansFor !== r.source) { loansAll = false; loansFor = r.source; }
  if (r.extras_pending && !loans.length) { el.innerHTML = `<p class="plain">Reading who’s out on loan…</p>`; return; }
  if (!loans.length) { el.innerHTML = `<p class="plain">Nobody is out on loan.</p>`; return; }
  // Before the season starts nobody has played, so "barely playing" would say nothing.
  const early = r.season_started === false;
  const b = loanBuckets(loans), rows = loanRows(loans);
  const longest = Math.max(LOAN_SOME * 1.3, ...rows.map((x) => x.minutes));
  const shown = loansAll ? rows : rows.slice(0, LOAN_SHOWN);
  const tile = (n, label, cls = "") => `<div class="tile"><b class="${cls}">${n}</b><span>${label}</span></div>`;
  const row = (x) => {
    const lv = early ? "early" : loanLevel(x.minutes), width = Math.max(2, Math.round((x.minutes / longest) * 100));
    return `<tr class="lrow ${lv}"><th scope="row" class="lname" tabindex="-1"><button class="pl" type="button" data-page="${x.uid}">${esc(x.name)}</button></th><td>${x.age ?? "–"}</td>
      <td>${esc(x.club || "–")}</td><td class="r">${x.starts} (${x.sub_apps})</td>
      <td><span class="mins"><span class="mbar" aria-hidden="true"><i style="width:${width}%"></i></span><span class="num${lv === "barely" ? " warn" : ""}">${num(x.minutes)}</span>${lv === "barely" ? '<span class="sr"> (barely playing)</span>' : ""}</span></td>
      <td class="r">${x.rating == null ? "–" : Number(x.rating).toFixed(2)}</td><td class="r">${x.potential ?? "–"}</td></tr>`;
  };
  const tiles = early ? `${tile(b.total, "out on loan")}</div><p class="plain">Too early in the season to say who’s playing enough.</p>`
    : `${tile(b.total, "out on loan")}${tile(b.barely, "barely playing, under 450 min", b.barely ? "warn" : "")}${tile(b.some, "playing some, up to 1,500")}${tile(b.regular, "playing regularly", b.regular ? "good" : "")}</div>`;
  el.innerHTML = `<div class="tiles ltiles">${tiles}
    <div class="sheet-wrap"><table class="sheet loans"><caption class="sr">Your players out on loan, least minutes first</caption>
      <thead><tr><th scope="col">Player</th><th scope="col">Age</th><th scope="col">Loan club</th><th scope="col" class="r">Games</th><th scope="col">Minutes</th><th scope="col" class="r">Rating</th><th scope="col" class="r">Potential</th></tr></thead>
      <tbody>${shown.map(row).join("")}</tbody></table></div>
    ${rows.length > shown.length ? `<button class="linkbtn more" id="loans-more" type="button">Show ${rows.length - shown.length} more</button>` : ""}
    <p class="fineprint">Minutes are this season’s, at the loan club. Whether you can recall a player depends on that loan’s terms in FM. Games shows starts, with substitute appearances in brackets.</p>`;
}

document.addEventListener("click", (e) => {
  if (!e.target.closest("#loans-more")) return;
  loansAll = true;
  renderLoans(report);
  const first = document.querySelectorAll("#loans-body .lrow")[LOAN_SHOWN];
  if (first) first.querySelector("th").focus();
});
