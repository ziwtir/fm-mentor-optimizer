/* ---------------- squad map ---------------- */
let mapGroup = null;  // the group picked with the chips; null shows them all

// A line from every mentee to every mentor of his group, in plan order.
function mapLinks(groups) {
  const links = [];
  groups.forEach((g, i) => {
    const mentors = g.members.filter((m) => m.role === "mentor");
    for (const m of g.members) if (m.role !== "mentor") for (const t of mentors) links.push({ from: m.uid, to: t.uid, group: i });
  });
  return links;
}

const COUNT_WORD = ["", "", "Both", "All three", "All four", "All five"];
// "gets a big boost", "is held back", "sees little change", for one player or several.
function boostVerb(lift, several) {
  const p = boostPhrase(lift);
  if (p === "held back") return several ? "are held back" : "is held back";
  if (p === "little change") return several ? "see little change" : "sees little change";
  return `${several ? "get" : "gets"} ${p}`;
}

// The side card's sentence for one group: who mentors whom, and what each youngster gets.
function groupSentence(g) {
  const mentors = g.members.filter((m) => m.role === "mentor"), mentees = g.members.filter((m) => m.role !== "mentor");
  if (!mentees.length) return `${nameList(mentors.map((m) => m.name))} ${mentors.length === 1 ? "has" : "have"} nobody to mentor in this group.`;
  const who = `${nameList(mentors.map((m) => m.name))} ${mentors.length === 1 ? "mentors" : "mentor"} ${nameList(mentees.map((m) => m.name))}.`;
  const words = new Set(mentees.map((m) => boost(m.lift).word));
  let what;
  if (words.size === 1) {
    const n = mentees.length;
    what = n === 1 ? `He ${boostVerb(mentees[0].lift, false)}.` : `${COUNT_WORD[n] || "All of them"} ${boostVerb(mentees[0].lift, true)}.`;
  } else {
    what = `${nameList(mentees.map((m) => `${m.name} ${boostVerb(m.lift, false)}`))}.`;
  }
  return `${who} ${what}`;
}

function renderMapChips(r) {
  const chip = (i, label) => `<button class="chip" type="button" data-group="${i}" aria-pressed="${mapGroup === i}">${esc(label)}</button>`;
  const short = (g) => g.name || (g.members.find((m) => m.role === "mentor") || g.members[0]).name;
  $("map-chips").innerHTML = chip(null, "All groups") + r.groups.map((g, i) => chip(i, short(g))).join("");
}

function renderMapSide(r) {
  const g = mapGroup == null ? null : r.groups[mapGroup];
  $("map-side-title").textContent = g ? groupTitle(g) : "Reading the map";
  $("map-side-text").textContent = g ? groupSentence(g)
    : "The top right is where good mentors live: a strong personality and enough say to pass it on. The bottom right is the danger zone: big say, bad habits.";
}

function renderMap(r) {
  if (mapGroup != null && !r.groups[mapGroup]) mapGroup = null;  // the plan changed under it
  renderMapChips(r);
  renderMapSide(r);
  // Drawn at the card's own width, so the labels are their real size on screen.
  const W = Math.max(320, Math.round(Number($("map").clientWidth) || 760));
  const H = Math.round(Math.max(300, Math.min(480, W * 0.63)));
  const L = 52, R = W - 20, T = 18, B = H - 50;
  const qs = r.squad.map((p) => p.quality);
  const lowQ = Math.max(1, Math.min(4, Math.floor(Math.min(...qs, 20)) - 1)), highQ = 20;
  const x = (inf) => L + Math.min(1, Math.max(0, inf)) * (R - L);
  const y = (q) => T + ((highQ - Math.min(highQ, Math.max(lowQ, q))) / (highQ - lowQ)) * (B - T);
  const t = r.thresholds || { min_mentor_quality: 13, min_mentor_influence: 0.35, toxic_quality: 11, toxic_influence: 0.45 };
  const zone = (x1, y1, x2, y2, cls) => `<rect class="${cls}" x="${x1}" y="${y1}" width="${Math.max(0, x2 - x1)}" height="${Math.max(0, y2 - y1)}"/>`;
  const ticks = [lowQ, 8, 12, 16, 20].filter((v, i, a) => v >= lowQ && a.indexOf(v) === i)
    .map((v) => `<text class="map-label" x="${L - 10}" y="${y(v) + 4}" text-anchor="end">${v}</text><line class="map-grid" x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke-dasharray="2 4"/>`).join("");
  const at = new Map(r.squad.map((p) => [p.uid, p]));
  const picked = new Set(mapGroup == null ? [] : r.groups[mapGroup].members.map((m) => m.uid));
  const lines = mapLinks(r.groups).filter((k) => at.has(k.from) && at.has(k.to)).map((k) => {
    const a = at.get(k.from), b = at.get(k.to), cls = mapGroup == null ? "mlink" : k.group === mapGroup ? "mlink on" : "mlink off";
    return `<line class="${cls}" x1="${x(a.influence)}" y1="${y(a.quality)}" x2="${x(b.influence)}" y2="${y(b.quality)}"/>`;
  });
  // The picked group's lines go last, over the others.
  lines.sort((p, q) => p.includes("mlink on") - q.includes("mlink on"));
  const dotClass = { mentor: "dot-mentor", flagged: "dot-flagged", mentee: "dot-mentee", other: "dot-other" };
  const order = { other: 0, mentee: 1, mentor: 2, flagged: 3 };
  // Mentors, players to keep out and the picked group get a name. A label tries beside its dot
  // (near side, then far side) before stepping up or down, so it covers neither another label
  // nor a dot.
  const placed = [], labelAt = new Map();
  const marks = r.squad.map((p) => ({ uid: p.uid, left: x(p.influence) - 8, right: x(p.influence) + 8, y: y(p.quality) + 4 }));
  const clash = (uid, left, w, ly) => left < L + 2 || left + w > W - 4 || ly < T + 10 || ly > B - 2
    || placed.some((b) => left < b.right && left + w > b.left && Math.abs(ly - b.y) < 15)
    || marks.some((d) => d.uid !== uid && left < d.right && left + w > d.left && Math.abs(ly - d.y) < 11);
  const named = (q) => picked.has(q.uid) || (mapGroup == null && (q.role === "mentor" || q.role === "flagged")) || q.role === "flagged";
  const byPriority = [...r.squad].filter(named).sort((a, b) => (picked.has(b.uid) - picked.has(a.uid)) || (y(a.quality) - y(b.quality)));
  for (const p of byPriority) {
    const cx = x(p.influence), w = p.name.length * 7.5 + 8, base = y(p.quality) + 4;
    const near = cx > R - 90 ? "left" : "right", sides = [near, near === "left" ? "right" : "left"];
    const leftOf = (side) => (side === "left" ? cx - 11 - w : cx + 11);
    let spot = null;
    for (const dy of [0, -15, 15, -30, 30, 45, -45]) {
      const side = sides.find((sd) => !clash(p.uid, leftOf(sd), w, base + dy));
      if (side) { spot = { side, ly: base + dy }; break; }
    }
    spot = spot || { side: near, ly: base };
    placed.push({ left: leftOf(spot.side), right: leftOf(spot.side) + w, y: spot.ly });
    labelAt.set(p.uid, spot);
  }
  const dots = [...r.squad].sort((a, b) => (order[a.role] - order[b.role]) || (picked.has(a.uid) - picked.has(b.uid))).map((p) => {
    const cls = dotClass[p.role] || dotClass.other, cx = x(p.influence), cy = y(p.quality);
    const rad = p.role === "other" ? 5 : 7;
    const spot = labelAt.get(p.uid);
    const nameCls = `map-name${p.role === "flagged" ? " bad-name" : ""}${picked.has(p.uid) ? " picked" : ""}`;
    const label = spot
      ? `<text x="${cx + (spot.side === "left" ? -11 : 11)}" y="${spot.ly}" text-anchor="${spot.side === "left" ? "end" : "start"}" class="${nameCls}" pointer-events="none">${esc(p.name)}</text>` : "";
    const desc = `${p.name}, ${ROLE[p.role]}, personality ${fmt(p.quality)}, say ${Math.round(p.influence * 100)}`;
    return `<g class="mapdot${picked.size && !picked.has(p.uid) ? " faded" : ""}" tabindex="0" role="button" data-uid="${p.uid}" aria-label="${esc(desc)}"><title>${esc(desc)}</title>
      <circle class="hit" cx="${cx}" cy="${cy}" r="12" fill="transparent"/>
      <circle class="mark ${cls}" cx="${cx}" cy="${cy}" r="${rad}" stroke-width="${p.role === "mentee" ? 3 : 1}"/></g>${label}`;
  }).join("");
  const bigSay = W < 480 ? "Big say" : "Big say in the dressing room";
  $("map").innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="group" aria-label="Squad map: personality against say in the dressing room">
    ${zone(x(t.min_mentor_influence), T, R, y(t.min_mentor_quality), "zone-good")}
    ${zone(x(t.toxic_influence), y(t.toxic_quality), R, B, "zone-bad")}
    <text class="map-good map-zone" x="${x(t.min_mentor_influence) + 10}" y="${T + 18}">Good mentors</text>
    <text class="map-bad map-zone" x="${x(t.toxic_influence) + 10}" y="${B - 10}">Big say, bad habits</text>
    <text class="map-label map-zone" x="${L + 10}" y="${B - 10}">Learners</text>
    ${ticks}
    <line class="map-axis" x1="${L}" x2="${R}" y1="${B}" y2="${B}"/><line class="map-axis" x1="${L}" x2="${L}" y1="${T}" y2="${B}"/>
    <text class="map-label" x="${L}" y="${B + 24}">Little say</text>
    <text class="map-label" x="${R}" y="${B + 24}" text-anchor="end">${bigSay}</text>
    <text class="map-label" x="14" y="${(T + B) / 2}" transform="rotate(-90 14 ${(T + B) / 2})" text-anchor="middle">Personality</text>
    ${lines.join("")}
    ${dots}</svg>`;
}

// Picking a group: the chips keep their place (and focus), the map and side card redraw.
$("map-chips").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-group]");
  if (!b || !report) return;
  mapGroup = b.dataset.group === "null" ? null : Number(b.dataset.group);
  $("map-chips").querySelectorAll("button").forEach((c) => c.setAttribute("aria-pressed", String(c === b)));
  renderMapSide(report);
  const keep = document.activeElement;
  renderMap(report);
  const again = $("map-chips").querySelector(`button[data-group="${b.dataset.group}"]`);
  if (keep === b && again) again.focus();
});

let mapResize;
addEventListener("resize", () => {
  clearTimeout(mapResize);
  mapResize = setTimeout(() => { if (report && !$("map-view").hidden) renderMap(report); }, 150);
});

/* ---------------- a player's personality over the saves (player page) ---------------- */
function devChart(pts) {
  const W = 320, H = 120, P = 16, qs = pts.map((x) => x[1]);
  const lo = Math.max(1, Math.floor(Math.min(...qs)) - 1), hi = Math.min(20, Math.ceil(Math.max(...qs)) + 1);
  const x = (i) => P + (i * (W - 2 * P)) / (pts.length - 1), y = (q) => H - P - ((q - lo) / (hi - lo || 1)) * (H - 2 * P);
  const line = pts.map(([, q], i) => `${x(i).toFixed(1)},${y(q).toFixed(1)}`).join(" ");
  return `<svg class="dev" viewBox="0 0 ${W} ${H}" role="img" aria-label="Personality from ${fmt(qs[0])} to ${fmt(qs[qs.length - 1])}">
    <polyline class="dev-line" points="${line}" fill="none"/>${pts.map(([, q], i) => `<circle class="dev-dot" cx="${x(i).toFixed(1)}" cy="${y(q).toFixed(1)}" r="3.5"/>`).join("")}</svg>`;
}

