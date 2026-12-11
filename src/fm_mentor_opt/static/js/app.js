/* ---------------- staying alive, reloading ---------------- */
const ping = () => fetch("/api/ping", { method: "POST" }).catch(() => {});
setInterval(ping, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) ping(); });
addEventListener("pagehide", () => navigator.sendBeacon("/api/bye"));


let reloading = false;
async function reloadSave(automatic) {
  if (reloading || !report || !report.reloadable) return;
  reloading = true;
  const btn = $("reload");
  btn.disabled = true;
  $("reload-label").textContent = "Reading save…";
  $("switcher").ariaBusy = "true";  // the rail's button is hidden beside FM: the switcher says it too
  $("sw-date").textContent = "Reading save…";
  try {
    report = await api("/api/reload", settingsBody());
    render(false);
    if (market.shown) {
      market.shown = false;
      market.edited = true;  // keep the budget the user had
      $("signings").innerHTML = "";
      $("mk-foot").hidden = true;
      $("mk-status").innerHTML = `<p class="plain">Your save changed. Search again to see the market as it is now.</p>`;
    }
    const time = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    toast(automatic ? `FM saved your career, so the app updated at ${time}` : `Updated from your latest save at ${time}`);
  } catch (e) {
    // FM may still be writing: an automatic reload just tries again on the next check.
    if (!automatic) toast(e.message, true);
  } finally {
    reloading = false;
    btn.disabled = false;
    $("reload-label").textContent = "Reload save";
    $("switcher").ariaBusy = "false";
    renderSwitcherButton(report);
  }
}
$("reload").onclick = () => reloadSave(false);

setInterval(async () => {
  if ($("results").hidden || !report || !report.reloadable || reloading || document.hidden) return;
  try {
    const status = await api("/api/save-status");
    if (status.changed) reloadSave(true);
  } catch { /* the app is closing */ }
}, 5000);

/* ---------------- theme ---------------- */
$("theme").value = document.documentElement.dataset.theme || "graphite";
$("theme").onchange = async () => {
  const theme = $("theme").value;
  document.documentElement.dataset.theme = theme;  // on at once; saving can catch up
  try {
    await api("/api/theme", { theme });
  } catch {
    toast("Couldn't save the theme. It's on for now.", true);
  }
};

listSaves();
