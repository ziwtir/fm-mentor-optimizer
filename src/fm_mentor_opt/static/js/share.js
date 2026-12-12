/* ---------------- share card for forum posts (board ShareCard) ---------------- */
// Club, date, who mentors who and the total. Never personality numbers: players may not want
// those posted, and the save holds no photos.
function shareLines(r) {
  const groups = r.groups.filter((g) => !(g.problems && g.problems.length)).map((g) => ({
    name: g.name || "New group",  // the mentor's name is right below it on the card
    mentors: g.members.filter((m) => m.role === "mentor").map((m) => m.name),
    mentees: g.members.filter((m) => m.role !== "mentor").map((m) => m.name),
    strength: g.strength || "",
  }));
  const kids = groups.reduce((n, g) => n + g.mentees.length, 0);
  const month = r.game_date ? new Date(`${r.game_date}T12:00:00`).toLocaleDateString([], { month: "long", year: "numeric" }) : "";
  return {
    title: [r.club, month].filter(Boolean).join(", "),
    heading: "Who mentors who",
    groups,
    total: `${kids} youngster${kids === 1 ? "" : "s"} with a role model, in ${groups.length} group${groups.length === 1 ? "" : "s"}`,
  };
}

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function fitText(ctx, text, width) {
  if (ctx.measureText(text).width <= width) return text;
  let cut = text;
  while (cut.length > 1 && ctx.measureText(`${cut}…`).width > width) cut = cut.slice(0, -1);
  return `${cut.trimEnd()}…`;
}

function drawShareCard(L) {
  const W = 1200, pad = 56, gap = 16, cols = 3, boxH = 136;
  const boxW = (W - pad * 2 - gap * (cols - 1)) / cols, rows = Math.ceil((L.groups.length + 1) / cols);
  const H = Math.max(675, 200 + rows * (boxH + gap) + 80);
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const x = canvas.getContext("2d"), body = getComputedStyle(document.body).fontFamily, display = cssVar("--display") || body;
  x.fillStyle = cssVar("--bg");
  x.fillRect(0, 0, W, H);
  x.fillStyle = cssVar("--soft");
  x.font = `600 22px ${body}`;
  x.fillText(fitText(x, L.title, W - pad * 2), pad, 78);
  x.fillStyle = cssVar("--text");
  x.font = `700 58px ${display}`;
  x.fillText(L.heading, pad, 146);
  const box = (i) => [pad + (i % cols) * (boxW + gap), 190 + Math.floor(i / cols) * (boxH + gap)];
  L.groups.forEach((g, i) => {
    const [bx, by] = box(i), w = boxW - 36;
    x.fillStyle = cssVar("--panel");
    x.beginPath(); x.roundRect(bx, by, boxW, boxH, 12); x.fill();
    x.fillStyle = cssVar("--muted");
    x.font = `600 17px ${body}`;
    x.fillText(fitText(x, g.name, w), bx + 18, by + 34);
    x.fillStyle = cssVar("--text");
    x.font = `700 24px ${display}`;
    x.fillText(fitText(x, g.mentors.join(", ") || "No mentor", w), bx + 18, by + 70);
    x.fillStyle = cssVar("--accent-text");
    x.font = `600 19px ${body}`;
    x.fillText(fitText(x, g.mentees.join(", "), w), bx + 18, by + 102);
    x.fillStyle = cssVar("--muted");
    x.font = `400 15px ${body}`;
    x.fillText(fitText(x, g.strength, w), bx + 18, by + 124);
  });
  const [tx, ty] = box(L.groups.length);
  x.strokeStyle = cssVar("--line");
  x.lineWidth = 2;
  x.beginPath(); x.roundRect(tx + 1, ty + 1, boxW - 2, boxH - 2, 12); x.stroke();
  x.fillStyle = cssVar("--text");
  x.font = `700 30px ${display}`;
  const [count, ...rest] = L.total.split(" with ");
  x.fillText(fitText(x, count, boxW - 36), tx + 18, ty + 62);
  x.fillStyle = cssVar("--soft");
  x.font = `400 18px ${body}`;
  x.fillText(fitText(x, `with ${rest.join(" with ")}`, boxW - 36), tx + 18, ty + 94);
  x.fillStyle = cssVar("--muted");
  x.font = `400 18px ${body}`;
  x.fillText("Made with Mentoring Optimizer for FM27", pad, H - 36);
  return canvas;
}

let shareBlob = null;

async function openShare() {
  if (document.fonts && document.fonts.ready) await document.fonts.ready;  // the theme's fonts on the card
  const L = shareLines(report), canvas = drawShareCard(L);
  shareBlob = await new Promise((done) => canvas.toBlob(done, "image/png"));
  $("share-img").src = canvas.toDataURL("image/png");
  $("share-img").alt = `${L.heading} at ${L.title}: ${L.groups.map((g) => `${g.mentors.join(" and ")} with ${g.mentees.join(" and ")}`).join("; ")}. ${L.total}.`;
  $("share-dialog").showModal();
  $("share-copy").focus();
}

$("share-card").onclick = () => openShare().catch(() => toast("Couldn't draw the card. Try again.", true));
$("share-close").onclick = () => $("share-dialog").close();
$("share-dialog").addEventListener("close", () => $("share-card").focus());
$("share-copy").onclick = async () => {
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": shareBlob })]);
    toast("Copied. Paste it into your post.");
  } catch {
    toast("Couldn't copy the image here. Use Save image instead.", true);
  }
};
$("share-save").onclick = async () => {
  try {
    const res = await fetch("/api/share-card", { method: "POST", headers: { "Content-Type": "image/png" }, body: shareBlob });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Couldn't save the card.");
    toast(`Saved to ${data.folder}${data.folder.includes("\\") ? "\\" : "/"}${data.name}`);
  } catch (e) {
    toast(e.message || "Couldn't save the card. Try again.", true);
  }
};
