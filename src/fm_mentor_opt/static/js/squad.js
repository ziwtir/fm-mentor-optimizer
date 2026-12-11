/* ---------------- whole squad ---------------- */
const SQUAD_FILTERS = [["all", "All"], ["mentor", "Mentors"], ["mentee", "Mentees"], ["flagged", "Keep out"], ["other", "Everyone else"]];
const COLS = [
  ["name", "Player", false, (p) => p.name], ["role", "Role", false, (p) => ROLE[p.role]],
  ["quality", "Personality", true, (p) => p.quality],
  ["determination", "Det", true, (p) => p.determination], ["professionalism", "Prof", true, (p) => p.professionalism],
  ["ambition", "Amb", true, (p) => p.ambition], ["controversy", "Contr", true, (p) => p.controversy],
  ["influence", "Say", true, (p) => p.influence], ["games", "Games", true, (p) => (p.game_time ? p.game_time.starts + p.game_time.sub_apps : null)],
  ["minutes", "Minutes", true, (p) => (p.game_time ? p.game_time.minutes : null)], ["rating", "Rating", true, (p) => (p.game_time ? p.game_time.rating : null)],
  ["morale", "Morale", false, (p) => (p.morale ? MORALE.indexOf(p.morale) : null)],
];
const COL_TITLE = { determination: "Determination", professionalism: "Professionalism", ambition: "Ambition", controversy: "Controversy", influence: "Say in the dressing room, 0–100" };
let sort = { key: "influence", dir: -1 }, squadFilter = "all", squadQuery = "";

const fold = (s) => String(s ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();

function filterCounts(squad) {
  const counts = { all: squad.length, mentor: 0, mentee: 0, flagged: 0, other: 0 };
  for (const p of squad) counts[p.role in counts ? p.role : "other"] += 1;
  return counts;
}

// The rows on show: one filter, a search on any part of the name, then the sort. Players with
// no value in the sorted column go last whichever way it's sorted.
function squadRows(squad, filter, query, by) {
  const q = fold(query), get = Object.fromEntries(COLS.map(([k, , , f]) => [k, f]))[by.key];
  return squad
    .filter((p) => filter === "all" || p.role === filter)
    .filter((p) => !q || fold(p.name).includes(q))
    .sort((a, b) => {
      const x = get(a), y = get(b);
      if (x == null) return y == null ? 0 : 1;
      if (y == null) return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * by.dir;
    });
}

function renderSquad(r) {
  const counts = filterCounts(r.squad);
  $("squad-title").textContent = `Whole squad (${r.squad.length})`;
  $("squad-chips").innerHTML = SQUAD_FILTERS.map(([k, label]) =>
    `<button class="chip" type="button" data-filter="${k}" aria-pressed="${squadFilter === k}">${label} <span class="count">${counts[k]}</span></button>`).join("");
  const rows = squadRows(r.squad, squadFilter, squadQuery, sort);
  const shown = SQUAD_FILTERS.find(([k]) => k === squadFilter)[1];
  $("squad-wrap").hidden = !rows.length;
  $("squad-empty").hidden = Boolean(rows.length);
  $("squad-empty").innerHTML = rows.length ? "" : squadQuery.trim()
    ? `No player called “${esc(squadQuery.trim())}”${squadFilter === "all" ? "" : ` in ${esc(shown)}`}. <button class="linkbtn" id="squad-clear" type="button">Clear the search</button>`
    : "Nobody in this list.";
  const head = COLS.map(([k, label, isNum]) => {
    const title = COL_TITLE[k] ? ` title="${COL_TITLE[k]}"` : "";
    const arrow = sort.key === k ? (sort.dir > 0 ? " ▲" : " ▼") : "";
    return `<th scope="col" class="${isNum ? "r" : ""}" ${sort.key === k ? `aria-sort="${sort.dir > 0 ? "ascending" : "descending"}"` : ""}><button type="button" data-k="${k}"${title}>${label}${arrow}</button></th>`;
  }).join("") + `<th scope="col"><span class="sr">Open</span></th>`;
  const body = rows.map((p) => {
    const gt = p.game_time, barely = p.playing === "barely";
    const games = gt ? gt.starts + gt.sub_apps : null;
    return `<tr class="srow" data-uid="${p.uid}">
      <td><button class="pl" type="button" data-uid="${p.uid}">${esc(p.name)}</button> <span class="mutedtxt">${p.age}, ${esc((UNIT[p.unit] || "").toLowerCase())}</span></td>
      <td class="${p.role === "flagged" ? "bad" : ""}">${ROLE[p.role]}</td>
      <td><span class="pq"><span class="num">${fmt(p.quality)}</span><span class="qbar" aria-hidden="true"><i style="width:${qWidth(p.quality)}%"></i></span></span></td>
      <td class="r">${p.determination ?? "–"}</td><td class="r">${p.professionalism ?? "–"}</td>
      <td class="r">${p.ambition ?? "–"}</td><td class="r ${p.controversy >= 15 ? "bad" : ""}">${p.controversy ?? "–"}</td>
      <td class="r">${Math.round(p.influence * 100)}</td><td class="r">${games ?? "–"}</td>
      <td class="r ${barely ? "warn" : ""}">${gt ? num(gt.minutes) : "–"}${barely ? `<span class="sr"> (barely playing)</span>` : ""}</td>
      <td class="r">${rating(gt)}</td><td>${esc(morale(p.morale).word)}</td>
      <td class="chev">${icon("chevron-right")}</td></tr>`;
  }).join("");
  $("squad").innerHTML = `<caption class="sr">Whole first-team squad</caption><thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
}

$("squad").addEventListener("click", (e) => {
  const b = e.target.closest("th button");
  if (!b) return;
  const k = b.dataset.k;
  sort = { key: k, dir: sort.key === k ? -sort.dir : (["name", "role"].includes(k) ? 1 : -1) };
  renderSquad(report);
  $("squad").querySelector(`th button[data-k="${k}"]`).focus();
});
$("squad-chips").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-filter]");
  if (!b || !report) return;
  squadFilter = b.dataset.filter;
  renderSquad(report);
  $("squad-chips").querySelector(`button[data-filter="${squadFilter}"]`).focus();
});
$("squad-find").addEventListener("input", () => {
  squadQuery = $("squad-find").value;
  if (report) renderSquad(report);
});
$("squad-empty").addEventListener("click", (e) => {
  if (!e.target.closest("#squad-clear")) return;
  squadQuery = "";
  $("squad-find").value = "";
  renderSquad(report);
  $("squad-find").focus();
});
