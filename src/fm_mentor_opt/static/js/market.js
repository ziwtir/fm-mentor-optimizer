/* ---------------- sign a mentor ---------------- */
const ROLE_IN_SQUAD = {
  regular: "Would be a regular.",
  rotation: "Would be in your rotation.",
  backup: "Would be a backup, so he’d have less say.",
};
let market = { shown: false, busy: false, edited: false }, marketSort = "gain";

// "12m", "12.5M", "35k", "12,000,000" -> whole number. Empty -> null (no limit).
function parseMoney(text) {
  const t = String(text).trim().toLowerCase().replace(/[,\s£€$]/g, "");
  if (!t) return null;
  const m = t.match(/^(\d+(?:\.\d+)?)([km]?)$/);
  if (!m) return NaN;
  return Math.round(parseFloat(m[1]) * (m[2] === "m" ? 1e6 : m[2] === "k" ? 1e3 : 1));
}
function money(n) {
  if (n == null) return "";
  if (n >= 1e6) return `${+(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}m`;
  if (n >= 1e3) return `${Math.round(n / 1e3)}k`;
  return String(n);
}
const monthYear = (iso) => new Date(iso + "T12:00:00").toLocaleDateString([], { month: "short", year: "numeric" });

function resetMarket() {
  market = { shown: false, busy: false, edited: false };
  lastMarket = null;
  $("mk-sort").hidden = true;
  $("mk-transfer").value = "";
  $("mk-wage").value = "";
  $("mk-status").hidden = true;
  $("signings").innerHTML = "";
  $("mk-foot").hidden = true;
}
for (const id of ["mk-transfer", "mk-wage"]) $(id).addEventListener("input", () => { market.edited = true; });

async function searchMarket() {
  if (market.busy || !report) return;
  const body = settingsBody();
  if (market.edited || market.shown) {
    const transfer = parseMoney($("mk-transfer").value), wage = parseMoney($("mk-wage").value);
    if (Number.isNaN(transfer) || Number.isNaN(wage)) {
      $("mk-status").hidden = false;
      $("mk-status").innerHTML = `<p class="error">Type budgets as numbers, like 12m or 35k, or leave the box empty for no limit.</p>`;
      return;
    }
    body.budget = { transfer, wage };
  }
  market.busy = true;
  $("mk-go").disabled = true;
  $("mk-go").textContent = "Searching…";
  if (!market.shown) {
    $("mk-status").hidden = false;
    $("mk-status").innerHTML = `<p class="plain">Reading every player in your save. This takes about as long as opening it.</p><div class="meter" style="margin-left:0"></div>`;
  }
  try {
    renderMarket(await api("/api/market", body));
  } catch (e) {
    $("mk-status").hidden = false;
    $("mk-status").innerHTML = `<p class="error"></p>`;
    showError($("mk-status").firstElementChild, e);
  } finally {
    market.busy = false;
    $("mk-go").disabled = false;
    $("mk-go").textContent = "Search the market";
  }
}
$("market-form").onsubmit = (e) => { e.preventDefault(); searchMarket(); };

const SORTS = [["gain", "Most improvement"], ["value", "Best value"], ["cheap", "Cheapest"]];

// The results in the order picked: as the app ranked them (most improvement), most improvement
// per million of fee (free agents first), or cheapest fee then wage (free agents first).
function sortSignings(list, how) {
  const rows = [...list];
  const fee = (x) => (x.free_agent ? 0 : x.fee);
  if (how === "value") {
    const worth = (x) => (fee(x) === 0 ? Infinity : fee(x) == null ? -Infinity : x.gain / (fee(x) / 1e6));
    rows.sort((a, b) => (worth(b) - worth(a)) || (b.gain - a.gain));
  } else if (how === "cheap") {
    const key = (x) => [fee(x) ?? Infinity, x.wage ?? Infinity];
    rows.sort((a, b) => { const [fa, wa] = key(a), [fb, wb] = key(b); return (fa - fb) || (wa - wb); });
  }
  return rows;
}

// How much of a budget an amount uses, 0 to 1; null when there's no limit or no amount.
function budgetShare(amount, limit) {
  if (amount == null || limit == null) return null;
  if (limit <= 0) return amount > 0 ? 1 : 0;
  return Math.max(0, Math.min(1, amount / limit));
}

function signingSentence(s) {
  const co = s.co_mentors.length ? `, alongside ${nameList(s.co_mentors)}` : "";
  const ms = s.mentees;
  if (!ms.length) return `Would strengthen a group${co}.`;
  const words = new Set(ms.map((x) => boost(x.lift).word));
  if (ms.length > 1 && words.size === 1) return `Would mentor ${nameList(ms.map((x) => x.name))}, ${ms.length === 2 ? "both" : "all"} ${boostPhrase(ms[0].lift)}${co}.`;
  return `Would mentor ${nameList(ms.map((x) => `${x.name} (${boost(x.lift).word.toLowerCase()})`))}${co}.`;
}

function budgetBlock(label, amount, limit, note) {
  const share = budgetShare(amount, limit);
  const shown = note || (limit == null ? `<b>${money(amount)}</b>, no limit` : `<b>${money(amount)}</b> of ${money(limit)}`);
  return `<div class="bud"><span class="bud-label">${label}</span><span class="bud-amount">${shown}</span>`
    + (share == null || note ? "" : `<span class="bud-bar" aria-hidden="true"><i style="width:${Math.round(share * 100)}%"></i></span>`)
    + `</div>`;
}

let lastMarket = null;
function renderMarket(m) {
  lastMarket = m;
  market.shown = true;
  $("mk-transfer").value = money(m.budget.transfer);
  $("mk-wage").value = money(m.budget.wage);
  const n = m.signings.length;
  let status = `Checked ${m.searched.toLocaleString()} players. ${m.suitable.toLocaleString()} have the personality to mentor, and ${m.affordable.toLocaleString()} of them are within your budget and reach.`;
  if (!n && !m.affordable) status += " Try raising your budget, or leave a box empty for no limit.";
  else if (!n) status += " None of them would improve your groups: your mentors already cover your young players well.";
  $("mk-status").hidden = false;
  $("mk-status").innerHTML = `<p class="plain">${esc(status)}</p>`;
  $("mk-sort").hidden = n < 2;
  $("mk-sort").innerHTML = SORTS.map(([k, label]) => `<button class="seg" type="button" data-sort="${k}" aria-pressed="${marketSort === k}">${label}</button>`).join("");
  $("signings").innerHTML = sortSignings(m.signings, marketSort).map((s) => {
    const where = s.free_agent ? "free agent" : esc(s.club || "unknown club");
    const pct = m.base_score > 0 ? Math.max(1, Math.round((s.gain / m.base_score) * 100)) : null;
    const contract = !s.free_agent && s.contract_end ? ` Contract to ${monthYear(s.contract_end)}.` : "";
    const facts = `${s.age}, ${esc((UNIT[s.unit] || "").toLowerCase())}, ${where}. Personality ${fmt(s.quality)}.${contract}`;
    const fee = s.free_agent ? budgetBlock("Fee", 0, m.budget.transfer, "<b>No fee</b>, free agent") : budgetBlock("Fee", s.fee, m.budget.transfer);
    const wage = s.wage == null ? budgetBlock("Wage a week", null, null, "Not in the save") : budgetBlock("Wage a week", s.wage, m.budget.wage);
    return `<article class="sg">
      <div class="sg-main"><h3 class="who">${esc(s.name)}${s.best_value ? ` <span class="tag">Best value</span>` : ""}</h3>
        <p class="facts">${facts}</p>
        <p class="do">${esc(signingSentence(s))} ${esc(ROLE_IN_SQUAD[s.squad_role] || "")}</p></div>
      <div class="sg-money">${fee}${wage}</div>
      <div class="gain" title="Your recommended groups would be ${pct ?? "–"}% better with him, by the same measure used for the plan.">${pct == null ? signed(s.gain) : `+${pct}%`}<small>better groups</small></div>
    </article>`;
  }).join("");
  $("mk-foot").hidden = !n;
}
$("mk-sort").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-sort]");
  if (!b || !lastMarket) return;
  marketSort = b.dataset.sort;
  renderMarket(lastMarket);
  $("mk-sort").querySelector(`button[data-sort="${marketSort}"]`).focus();
});
