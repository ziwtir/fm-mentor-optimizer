/* ---------------- whole squad ---------------- */
const COLS = [
  ["name", "Player", false, (p) => p.name], ["age", "Age", true, (p) => p.age], ["unit", "Position", false, (p) => UNIT[p.unit]],
  ["role", "Role", false, (p) => ROLE[p.role]], ["quality", "Personality", true, (p) => p.quality],
  ["determination", "Det", true, (p) => p.determination], ["professionalism", "Prof", true, (p) => p.professionalism],
  ["ambition", "Amb", true, (p) => p.ambition], ["controversy", "Contr", true, (p) => p.controversy],
  ["influence", "Say", true, (p) => p.influence], ["apps", "Apps", true, (p) => (p.game_time ? p.game_time.starts + p.game_time.sub_apps : null)],
  ["minutes", "Mins", true, (p) => (p.game_time ? p.game_time.minutes : null)], ["rating", "Av rat", true, (p) => (p.game_time ? p.game_time.rating : null)],
  ["morale", "Morale", false, (p) => (p.morale ? MORALE.indexOf(p.morale) : null)],
];
let sort = { key: "influence", dir: -1 };

function renderSquad(r) {
  $("squad-title").textContent = `Whole squad (${r.squad.length})`;
  const get = Object.fromEntries(COLS.map(([k, , , f]) => [k, f]));
  const rows = [...r.squad].sort((a, b) => {
    const x = get[sort.key](a), y = get[sort.key](b);
    if (x == null) return 1;
    if (y == null) return -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * sort.dir;
  });
  const head = COLS.map(([k, label, isNum]) =>
    `<th scope="col" class="${isNum ? "r" : ""}" ${sort.key === k ? `aria-sort="${sort.dir > 0 ? "ascending" : "descending"}"` : ""}><button data-k="${k}">${label}${sort.key === k ? (sort.dir > 0 ? " ▲" : " ▼") : ""}</button></th>`).join("");
  const body = rows.map((p) => {
    const mor = morale(p.morale), gt = p.game_time;
    return `<tr>
      <td><span class="dot ${esc(p.role)}" aria-hidden="true"></span><button class="pl" data-uid="${p.uid}">${esc(p.name)}</button></td>
      <td class="r">${p.age}</td><td>${esc(UNIT[p.unit])}</td><td class="${p.role === "flagged" ? "bad" : ""}">${ROLE[p.role]}</td>
      <td><span class="q ${qClass(p.quality)}">${fmt(p.quality)}</span></td>
      <td class="r ${attrClass(p.determination)}">${p.determination}</td><td class="r ${p.professionalism == null ? "" : attrClass(p.professionalism)}">${p.professionalism ?? "–"}</td>
      <td class="r">${p.ambition ?? "–"}</td><td class="r ${p.controversy >= 15 ? "bad" : ""}">${p.controversy ?? "–"}</td>
      <td class="r">${Math.round(p.influence * 100)}</td><td class="r">${apps(gt)}</td>
      <td class="r ${p.playing === "barely" ? "warn" : ""}">${gt ? num(gt.minutes) : "–"}</td><td class="r">${rating(gt)}</td>
      <td class="${mor.cls}">${esc(mor.word)}</td></tr>`;
  }).join("");
  $("squad").innerHTML = `<caption class="sr">Whole first-team squad</caption><thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
  $("squad").querySelectorAll("th button").forEach((b) => b.addEventListener("click", () => {
    const k = b.dataset.k;
    sort = { key: k, dir: sort.key === k ? -sort.dir : (["name", "unit", "role"].includes(k) ? 1 : -1) };
    renderSquad(report);
    $("squad").querySelector(`th button[data-k="${k}"]`).focus();
  }));
}
