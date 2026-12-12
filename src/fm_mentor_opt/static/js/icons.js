/* ---------------- icons ----------------
   The app's one icon set: line icons on an 18px grid, 1.6px stroke, in the text colour.
   Nothing else in the page draws an icon. The logo is the one exception to the grid. */
const ICONS = {
  plan: '<circle cx="9" cy="5" r="3"/><circle cx="4" cy="14" r="2.5"/><circle cx="14" cy="14" r="2.5"/>',
  map: '<path d="M2.5 2.5v13h13"/><circle cx="7" cy="10" r="1.5" fill="currentColor" stroke="none"/><circle cx="11" cy="6" r="1.5" fill="currentColor" stroke="none"/><circle cx="14" cy="11" r="1.5" fill="currentColor" stroke="none"/>',
  progress: '<path d="M2.5 13.5l4.5-4.5 3 3 5.5-6.5"/>',
  sign: '<path d="M9 3v12M3 9h12"/>',
  squad: '<path d="M3 4.5h12M3 9h12M3 13.5h12"/>',
  close: '<path d="M4.5 4.5l9 9M13.5 4.5l-9 9"/>',
  check: '<path d="M3.5 9.5l3.5 3.5 7.5-8"/>',
  "chevron-left": '<path d="M11 4l-5 5 5 5"/>',
  "chevron-right": '<path d="M7 4l5 5-5 5"/>',
  "chevron-down": '<path d="M4 7l5 5 5-5"/>',
  sliders: '<path d="M2.5 5.5h7M13.5 5.5h2M2.5 12.5h2M8.5 12.5h7"/><circle cx="11.5" cy="5.5" r="2"/><circle cx="6.5" cy="12.5" r="2"/>',
  copy: '<rect x="6" y="6" width="9" height="9" rx="1.5"/><path d="M3 12V4.5A1.5 1.5 0 0 1 4.5 3H12"/>',
  search: '<circle cx="8" cy="8" r="5"/><path d="M12 12l3.5 3.5"/>',
  refresh: '<path d="M15 9a6 6 0 1 1-1.8-4.3"/><path d="M15 3v3.5h-3.5"/>',
  lock: '<rect x="4" y="8" width="10" height="7" rx="1.5"/><path d="M6.5 8V6a2.5 2.5 0 0 1 5 0v2"/>',
  alert: '<path d="M9 2.5l7 12.5H2z"/><path d="M9 7.5v3.5M9 13v.01"/>',
  share: '<path d="M9 11.5v-9M5.5 6L9 2.5 12.5 6"/><path d="M4 9.5V15h10V9.5"/>',
  home: '<path d="M3 8.5l6-5 6 5V15H3z"/><path d="M7.5 15v-4h3v4"/>',
  loans: '<path d="M8 4H4v10h10v-4"/><path d="M10.5 3H15v4.5M15 3L8.5 9.5"/>',
  promises: '<rect x="4" y="3.5" width="10" height="12" rx="1.5"/><path d="M7 3.5v-1h4v1M6.5 10l2 2 3.5-4"/>',
  logo: "",  // drawn by icon() below: its own 26px grid, filled and outlined circles
};

const LOGO = '<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" focusable="false"><circle cx="7" cy="8" r="4.5" fill="currentColor"/><circle cx="18" cy="16" r="3.5" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="9" cy="20" r="3.5" fill="none" stroke="currentColor" stroke-width="2"/><path class="logo-link" d="M10.5 11 15.5 13.5M8 12.5 8.8 16.5" fill="none" stroke-width="2.2" stroke-linecap="round"/></svg>';

// An icon as markup. With a label it's announced as an image; without one, screen readers skip it.
function icon(name, label) {
  if (name === "logo") return LOGO;
  const body = ICONS[name];
  if (!body) return "";
  const a11y = label ? `role="img" aria-label="${esc(label)}"` : 'aria-hidden="true"';
  return `<svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" focusable="false" ${a11y}>${body}</svg>`;
}

// Fill every <span data-icon="name"> in the page (or in `root`) with its icon.
function paintIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach((el) => { el.innerHTML = icon(el.dataset.icon, el.dataset.iconLabel); });
}
paintIcons();
