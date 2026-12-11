/* ---------------- sign a mentor ---------------- */
const ROLE_IN_SQUAD = {
  regular: "His ability would make him a regular in your team",
  rotation: "His ability would put him in your rotation",
  backup: "His ability would make him a backup, which gives him less say",
};
let market = { shown: false, busy: false, edited: false };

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

function renderMarket(m) {
  market.shown = true;
  $("mk-transfer").value = money(m.budget.transfer);
  $("mk-wage").value = money(m.budget.wage);
  const n = m.signings.length;
  let status = `Checked ${m.searched.toLocaleString()} players. ${m.suitable.toLocaleString()} have the personality to mentor, and ${m.affordable.toLocaleString()} of them are within your budget and reach.`;
  if (n) status += ` ${n === 1 ? "This one" : `These ${n}`} would improve your groups most:`;
  else if (!m.affordable) status += " Try raising your budget, or leave a box empty for no limit.";
  else status += " None of them would improve your groups: your mentors already cover your young players well.";
  $("mk-status").hidden = false;
  $("mk-status").innerHTML = `<p class="plain">${esc(status)}</p>`;
  $("signings").innerHTML = m.signings.map((s) => {
    const where = s.free_agent ? "Free agent" : esc(s.club || "Unknown club");
    const pct = m.base_score > 0 ? Math.max(1, Math.round((s.gain / m.base_score) * 100)) : null;
    const fee = s.free_agent ? "<b>No fee</b>, free agent" : `Value <b>${money(s.fee)}</b>`;
    const wage = s.wage != null ? `, earns <b>${money(s.wage)}</b> a week` : "";
    const contract = !s.free_agent && s.contract_end ? `, contract to ${monthYear(s.contract_end)}` : "";
    const mentees = s.mentees.map((x) => `<b>${esc(x.name)}</b> (<span class="up">${boost(x.lift).word.toLowerCase()}</span>)`);
    const co = s.co_mentors.length ? `, alongside ${esc(nameList(s.co_mentors))}` : "";
    const does = mentees.length ? `Would mentor ${nameList(mentees)}${co}.` : `Would strengthen a group${co}.`;
    return `<div class="sg">
      <div class="who">${esc(s.name)}<span>${s.age}, ${esc(UNIT[s.unit])}, ${where}</span>${s.best_value ? `<span class="set-up">Best value</span>` : ""}</div>
      <div class="gain" title="Your recommended groups would be ${pct ?? "–"}% better with him, by the same measure used for the plan.">${pct == null ? signed(s.gain) : `+${pct}%`}<small>better groups</small></div>
      <div class="money">Personality <b>${fmt(s.quality)}</b>. ${fee}${wage}${contract}.</div>
      <div class="do">${does} <span class="role-tag">${esc(ROLE_IN_SQUAD[s.squad_role] || "")}.</span></div>
    </div>`;
  }).join("");
  $("mk-foot").hidden = !n;
}
