/* ---------------- progress ---------------- */
function changeWord(c) {
  if (c >= 1.5) return { word: "Improved a lot", cls: "up" };
  if (c >= 0.5) return { word: "Improved", cls: "up" };
  if (c > -0.5) return { word: "About the same", cls: "flat" };
  if (c > -1.5) return { word: "Slipped", cls: "down" };
  return { word: "Slipped a lot", cls: "down" };
}

function changeRow(y) {
  const w = changeWord(y.change);
  const traits = y.changes.map((c) => `<span class="${c.better ? "up" : "down"}">${esc(c.trait)} ${c.before}→${c.after}</span>`).join("");
  const name = lookup.has(y.uid) ? `<button class="pl" data-uid="${y.uid}">${esc(y.name)}</button>` : esc(y.name);
  return `<div class="change">
    <div>${name}<small>${y.age}, ${esc(UNIT[y.unit])}${y.months ? `. In this group ${y.months[0]} of ${y.months[1]} months` : ""}</small></div>
    <div class="traits">${traits || `<span class="none">No changes</span>`}</div>
    <div class="num ${w.cls}" title="Personality ${fmt(y.before)} then, ${fmt(y.after)} now (${signed(y.change)})">${w.word}</div>
  </div>`;
}

function renderProgress(r) {
  const pr = r.progress || {}, res = pr.result;
  $("tab-progress-note").textContent = res && res.from ? `since ${shortDate(res.from)}` : "";
  if (!res) {
    $("prog-sub").textContent = "";
    $("prog-body").innerHTML = r.source === "Sample squad" ? "" : `
      <div class="first-checkin">
        <p>This is the first check-in for ${esc(r.club)}${pr.today ? `, on ${esc(dateText(pr.today))}` : ""}. The app has noted every first-team player's personality.</p>
        <p>Set up your mentoring groups, play a few months, save, then open the save here again. You'll see who improved and whether mentoring made the difference.</p>
      </div>`;
    return;
  }
  const span = res.days != null ? `${Math.round(res.days / 30.4)} months of game time` : "";
  $("prog-sub").textContent = `Personality changes since ${dateText(res.from)}${span ? `, ${span}` : ""}. Based on who was in which group at each check-in${res.checkins_used > 2 ? ` (${res.checkins_used} check-ins)` : ""}.`;
  const gap = (res.mentored.average ?? 0) - (res.others.average ?? 0);
  const tone = res.days != null && res.days < 60 ? "" : gap >= 0.5 ? "good" : gap <= -0.5 ? "bad" : "";
  const select = pr.checkins.length > 1
    ? `<p class="baseline plain">Compare with the check-in from <select id="baseline" aria-label="Check-in to compare with">${pr.checkins.map((c) =>
        `<option value="${esc(c.id)}" ${c.id === pr.baseline ? "selected" : ""}>${esc(dateText(c.date))}</option>`).join("")}</select></p>` : "";
  const scale = Math.max(1.5, Math.abs(res.mentored.average ?? 0), Math.abs(res.others.average ?? 0));
  const bar = (v) => {
    if (v == null) return `<div class="axis"></div>`;
    const w = (Math.abs(v) / scale) * 50;
    return `<div class="axis"><i class="${v < 0 ? "neg" : ""}" style="${v < 0 ? `right:50%` : `left:50%`};width:${w}%"></i></div>`;
  };
  const avgRow = (label, s) => `<div class="drow"><span>${label} (${s.count})</span>${bar(s.average)}
    <span class="${s.average == null ? "" : changeWord(s.average).cls}" title="${signed(s.average)} personality points on average">${s.average == null ? "–" : changeWord(s.average).word}</span></div>`;
  const flagged = new Set(r.flagged.map((p) => p.uid));
  const groups = res.groups.map((g) => {
    const by = g.seniors.map((s) => `${flagged.has(s.uid) ? `<i class="card-icon red" aria-label="Keep out"></i>` : ""}${esc(s.name)}`).join(", ");
    return `<article class="card pgroup">
      <header><h3>${esc(g.label)}</h3><div class="mentored-by">${by ? `Mentored by ${by}` : "No senior player"}</div></header>
      ${g.youngsters.length ? g.youngsters.map(changeRow).join("") : `<p class="plain" style="padding:12px 0">No youngsters in this group.</p>`}
    </article>`;
  }).join("");
  const others = res.not_in_group.length ? `<article class="card pgroup">
      <header><h3>Not in a group</h3><div class="mentored-by">For comparison</div></header>
      ${res.not_in_group.map(changeRow).join("")}</article>` : "";
  $("prog-body").innerHTML = `
    ${select}
    <p class="prog-verdict ${tone}">${esc(res.verdict)}</p>
    <div class="diverge">
      <span class="lab">Average change in personality</span>
      ${avgRow("In a mentoring group", res.mentored)}
      ${avgRow("Not in a group", res.others)}
    </div>
    <div class="pgroups">${groups}${others}</div>
    <p class="fineprint">Personality is the same 1–20 score used in the plan. It also changes with age, coaches and the dressing room, which is why youngsters outside groups are shown for comparison.${res.new_players ? ` ${res.new_players} player(s) joined since then and aren't included.` : ""}</p>`;
  const sel = $("baseline");
  if (sel) sel.onchange = async () => {
    report = await api("/api/analyze", { baseline: sel.value, ...settingsBody() });
    render(false);
  };
}
