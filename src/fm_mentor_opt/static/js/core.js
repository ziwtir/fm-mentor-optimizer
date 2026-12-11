const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const UNIT = { GK: "Goalkeeper", DEF: "Defender", MID: "Midfielder", ATT: "Attacker" };
const fmt = (n, d = 1) => (n == null ? "–" : Number(n).toFixed(d));
const signed = (n) => (n == null ? "–" : (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n).toFixed(1));
const num = (n) => (n == null ? "–" : Number(n).toLocaleString("en-GB"));
const nameList = (xs) => xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
let report = null;

/* ---------------- shared wording and colours ---------------- */
function boost(lift) {
  if (lift == null) return { word: "–", cls: "flat" };
  if (lift >= 5) return { word: "Big boost", cls: "up" };
  if (lift >= 3) return { word: "Good boost", cls: "up" };
  if (lift >= 1) return { word: "Small boost", cls: "up" };
  if (lift > -1) return { word: "Little change", cls: "flat" };
  return { word: "Held back", cls: "down" };
}
const qClass = (q) => (q == null ? "q-mid" : q >= 15 ? "q-hi" : q >= 12 ? "q-mid" : q >= 10 ? "q-lo" : "q-bad");
const attrClass = (v) => (v >= 15 ? "good" : v >= 11 ? "flat" : v >= 8 ? "warn" : "bad");
const MORALE = ["extremely_poor", "very_poor", "poor", "quite_poor", "fairly_poor", "slightly_poor", "fair", "fairly_okay", "okay",
  "fairly_good", "quite_good", "good", "really_good", "very_good", "extremely_good", "excellent", "superb", "exceptional", "perfect"];
function morale(label) {
  if (!label) return { word: "–", cls: "mutedtxt" };
  const i = MORALE.indexOf(label), word = label.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
  return { word, cls: i < 0 ? "flat" : i <= 2 ? "bad" : i <= 5 ? "warn" : i >= 11 ? "good" : "flat" };
}
const PLAYING = { regular: ["Regular", "good"], some: ["Some games", "flat"], barely: ["Barely playing", "warn"] };
const apps = (gt) => (gt ? `${gt.starts} (${gt.sub_apps})` : "–");
const rating = (gt) => (gt && gt.rating != null ? Number(gt.rating).toFixed(2) : "–");
const ROLE = { mentor: "Mentor", mentee: "Mentee", flagged: "Keep out", other: "Squad player" };

function plainFlag(f) {
  return f
    .replace(/weak personality \(([\d.]+)\/20\)/, "Weak personality overall ($1 of 20)")
    .replace(/low determination \((\d+)\)/, "Determination $1")
    .replace(/low professionalism \((\d+)\)/, "Professionalism $1")
    .replace(/high controversy \((\d+)\)/, "Controversy $1, stirs up the dressing room")
    .replace(/hidden personality not readable.*/, "Hidden personality couldn’t be read");
}
// A personality around 10 is normal for a teenager. Only real warning signs get a yellow card.
function seriousFlags(m) {
  return (m.flags || []).filter((f) => /low (determination|professionalism)|high controversy/.test(f)
    || (f.startsWith("weak personality") && m.quality < 9));
}
function ratingWord(level) {
  return level >= 16 ? "Excellent role models" : level >= 14.5 ? "Strong role models" : level >= 13 ? "Good role models" : "Decent role models";
}

/* ---------------- talking to the app ---------------- */
function show(view) {
  for (const id of ["picker", "loading", "club-pick", "results"]) $(id).hidden = id !== view;
  const results = view === "results";
  $("rail").hidden = !results;
  document.querySelector(".app").classList.toggle("with-rail", results);
  $("topbar").hidden = results;
  $("change").hidden = !results;
  $("reload").hidden = !results || !(report && report.reloadable);
  if (!results) closePanel();
  window.scrollTo(0, 0);
}

function when(iso) {
  const d = new Date(iso), now = new Date();
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const days = Math.round((new Date(now.toDateString()) - new Date(d.toDateString())) / 864e5);
  if (days === 0) return `Today ${time}`;
  if (days === 1) return `Yesterday ${time}`;
  return d.toLocaleDateString([], { day: "numeric", month: "short", year: d.getFullYear() === now.getFullYear() ? undefined : "numeric" });
}

async function api(path, body, headers) {
  const res = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: headers || { "Content-Type": "application/json" },
    body: body instanceof File ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({ error: "The app stopped responding. Is its window still open?" }));
  if (!res.ok || data.error) {
    const err = new Error(data.error || "Something went wrong.");
    err.data = data;
    throw err;
  }
  return data;
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { ok = false; }
    area.remove();
    return ok;
  }
}

// An error, plus a button to copy the details for a bug report when the app sent them.
function showError(el, e) {
  el.innerHTML = esc(e.message);
  const details = e.data && e.data.report;
  if (details) {
    const b = document.createElement("button");
    b.className = "linkbtn";
    b.textContent = "Copy details for a bug report";
    b.onclick = async () => toast(await copyText(details)
      ? "Copied. Paste it into your post on sortitoutsi or GitHub."
      : "Couldn't copy. Select the message and copy it instead.", false);
    el.append(" ", b);
  }
  el.hidden = false;
}

const settingsBody = () => ({ max_mentee_age: +$("max_mentee_age").value, min_mentor_age: +$("min_mentor_age").value });

// A small popover under a button. The button, Escape or a click outside closes it; closing with
// the keyboard gives focus back to the button. It flips to the left edge when it would run off.
function popover(button, pop, onOpen) {
  const close = (refocus = true) => {
    if (pop.hidden) return;
    pop.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (refocus) button.focus();
  };
  const open = () => {
    const box = button.getBoundingClientRect();
    pop.classList.toggle("flip", box.right - 320 < 8);
    pop.hidden = false;
    button.setAttribute("aria-expanded", "true");
    if (onOpen) onOpen();
  };
  button.addEventListener("click", () => (pop.hidden ? open() : close()));
  button.parentElement.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !pop.hidden) { e.stopPropagation(); close(); }
  });
  document.addEventListener("click", (e) => {
    if (!pop.hidden && !pop.contains(e.target) && !button.contains(e.target)) close(false);
  });
  return { open, close };
}

let toastTimer;
function toast(message, isError) {
  const el = $("toast");
  el.textContent = message;
  el.className = isError ? "error" : "";
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 4000);
}

const dateText = (iso) => iso ? new Date(iso + "T12:00:00").toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "an earlier check-in";
const shortDate = (iso) => iso ? new Date(iso + "T12:00:00").toLocaleDateString([], { day: "numeric", month: "short" }) : "";
