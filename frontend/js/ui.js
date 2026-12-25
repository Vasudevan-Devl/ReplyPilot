/**
 * Shared ReplyPilot UI component helpers.
 * Pure Vanilla JS returning sanitized HTML fragments.
 */

export const escHtml = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");

export const iconEl = (name) => `<i aria-hidden="true" class="bi bi-${escHtml(name)}"></i>`;

export function statusPill(status) {
  const s = String(status || "").toLowerCase();
  let cls = "neutral";
  if (["active", "connected", "indexed", "resolved", "converted", "paid", "captured", "healthy", "read", "ok"].includes(s)) {
    cls = "ok";
  } else if (["open", "queued", "processing", "crawling", "pending", "in_progress", "human", "contacted", "qualified", "warn"].includes(s)) {
    cls = "warn";
  } else if (["failed", "error", "disconnected", "unconfigured", "suspended", "lost", "expired", "danger"].includes(s)) {
    cls = "danger";
  }
  return `<span class="pill ${cls}">${escHtml(status)}</span>`;
}

export function kpiCard({ label, value, hint = "", icon = "activity", href = "", tone = "" }) {
  const inner = `<div class="spread">
      <span class="rp-kpi-label">${escHtml(label)}</span>
      <span class="rp-kpi-icon ${tone ? "tone-" + escHtml(tone) : ""}">${iconEl(icon)}</span>
    </div>
    <div class="rp-kpi-value">${escHtml(value)}</div>
    ${hint ? `<div class="rp-kpi-hint">${escHtml(hint)}</div>` : ""}`;
  return href
    ? `<a class="panel kpi-card rp-kpi text-dark" href="${escHtml(href)}">${inner}</a>`
    : `<article class="panel rp-kpi">${inner}</article>`;
}

export function emptyState({ icon = "inbox", title, body = "", actionHtml = "" }) {
  return `<div class="empty-state rp-empty">
    <div class="rp-empty-icon">${iconEl(icon)}</div>
    <h4>${escHtml(title)}</h4>
    ${body ? `<p>${escHtml(body)}</p>` : ""}
    ${actionHtml ? `<div class="mt-2">${actionHtml}</div>` : ""}
  </div>`;
}

export function skeletonCards(count = 4) {
  return `<div class="kpi-grid">${Array.from({ length: count })
    .map(
      () => `<div class="panel"><div class="skel-box mb-3" style="width:55%;height:14px"></div><div class="skel-box" style="width:40%;height:28px"></div></div>`,
    )
    .join("")}</div>`;
}
