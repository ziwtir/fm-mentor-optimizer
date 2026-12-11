/* ---------------- squad map ---------------- */
function renderMap(r) {
  const W = 760, H = 480, L = 52, R = 740, T = 18, B = 430;
  const qs = r.squad.map((p) => p.quality);
  const lowQ = Math.max(1, Math.min(4, Math.floor(Math.min(...qs, 20)) - 1)), highQ = 20;
  const x = (inf) => L + Math.min(1, Math.max(0, inf)) * (R - L);
  const y = (q) => T + ((highQ - Math.min(highQ, Math.max(lowQ, q))) / (highQ - lowQ)) * (B - T);
  const t = r.thresholds || { min_mentor_quality: 13, min_mentor_influence: 0.35, toxic_quality: 11, toxic_influence: 0.45 };
  const zone = (x1, y1, x2, y2, cls) => `<rect class="${cls}" x="${x1}" y="${y1}" width="${Math.max(0, x2 - x1)}" height="${Math.max(0, y2 - y1)}"/>`;
  const ticks = [lowQ, 8, 12, 16, 20].filter((v, i, a) => v >= lowQ && a.indexOf(v) === i)
    .map((v) => `<text class="map-label" x="${L - 10}" y="${y(v) + 4}" text-anchor="end" font-size="12">${v}</text><line class="map-grid" x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}" stroke-dasharray="2 4"/>`).join("");
  const dotClass = { mentor: "dot-mentor", flagged: "dot-flagged", mentee: "dot-mentee", other: "dot-other" };
  const order = { other: 0, mentee: 1, mentor: 2, flagged: 3 };
  // Mentors and players to keep out get a name. A label tries beside its dot (near side, then
  // far side) before stepping up or down, so it covers neither another label nor a dot.
  const placed = [], labelAt = new Map();
  const marks = r.squad.map((p) => ({ uid: p.uid, left: x(p.influence) - 8, right: x(p.influence) + 8, y: y(p.quality) + 4 }));
  const clash = (uid, left, w, ly) => left < L + 2 || left + w > W - 4 || ly < T + 10 || ly > B - 2
    || placed.some((b) => left < b.right && left + w > b.left && Math.abs(ly - b.y) < 14)
    || marks.some((d) => d.uid !== uid && left < d.right && left + w > d.left && Math.abs(ly - d.y) < 11);
  for (const p of [...r.squad].filter((q) => q.role === "mentor" || q.role === "flagged").sort((a, b) => y(a.quality) - y(b.quality))) {
    const cx = x(p.influence), w = p.name.length * 7 + 8, base = y(p.quality) + 4;
    const near = cx > R - 90 ? "left" : "right", sides = [near, near === "left" ? "right" : "left"];
    const leftOf = (side) => (side === "left" ? cx - 11 - w : cx + 11);
    let spot = null;
    for (const dy of [0, -14, 14, -28, 28, 42, -42]) {
      const side = sides.find((sd) => !clash(p.uid, leftOf(sd), w, base + dy));
      if (side) { spot = { side, ly: base + dy }; break; }
    }
    spot = spot || { side: near, ly: base };
    placed.push({ left: leftOf(spot.side), right: leftOf(spot.side) + w, y: spot.ly });
    labelAt.set(p.uid, spot);
  }
  const dots = [...r.squad].sort((a, b) => order[a.role] - order[b.role]).map((p) => {
    const cls = dotClass[p.role] || dotClass.other, cx = x(p.influence), cy = y(p.quality);
    const rad = p.role === "other" ? 5 : 7;
    const spot = labelAt.get(p.uid);
    const label = spot
      ? `<text x="${cx + (spot.side === "left" ? -11 : 11)}" y="${spot.ly}" text-anchor="${spot.side === "left" ? "end" : "start"}" class="${p.role === "flagged" ? "map-bad" : "map-name"}" font-size="12" font-weight="600" pointer-events="none">${esc(p.name)}</text>` : "";
    const desc = `${p.name}, ${ROLE[p.role]}, personality ${fmt(p.quality)}, say ${Math.round(p.influence * 100)}`;
    return `<g class="mapdot" tabindex="0" role="button" data-uid="${p.uid}" aria-label="${esc(desc)}"><title>${esc(desc)}</title>
      <circle class="hit" cx="${cx}" cy="${cy}" r="12" fill="transparent"/>
      <circle class="mark ${cls}" cx="${cx}" cy="${cy}" r="${rad}" stroke-width="${p.role === "mentee" ? 3 : 1}"/></g>${label}`;
  }).join("");
  $("map").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Squad map: personality against say in the dressing room">
    ${zone(x(t.min_mentor_influence), T, R, y(t.min_mentor_quality), "zone-good")}
    ${zone(x(t.toxic_influence), y(t.toxic_quality), R, B, "zone-bad")}
    <text class="map-good" x="${x(t.min_mentor_influence) + 10}" y="${T + 18}" font-size="12" font-weight="700">Good mentors</text>
    <text class="map-bad" x="${x(t.toxic_influence) + 10}" y="${B - 10}" font-size="12" font-weight="700">Big say, bad habits</text>
    <text class="map-label" x="${L + 10}" y="${B - 10}" font-size="12" font-weight="700">Learners</text>
    ${ticks}
    <line class="map-axis" x1="${L}" x2="${R}" y1="${B}" y2="${B}"/><line class="map-axis" x1="${L}" x2="${L}" y1="${T}" y2="${B}"/>
    <text class="map-label" x="${L}" y="${B + 24}" font-size="12">Little say</text>
    <text class="map-label" x="${R}" y="${B + 24}" font-size="12" text-anchor="end">Big say in the dressing room</text>
    <text class="map-label" x="14" y="${(T + B) / 2}" font-size="12" transform="rotate(-90 14 ${(T + B) / 2})" text-anchor="middle">Personality</text>
    ${dots}</svg>`;
}
