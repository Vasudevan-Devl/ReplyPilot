const appRoot = document.getElementById("admin-app");
const notice = document.getElementById("notice");

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const icon = (n) => `<i aria-hidden="true" class="bi bi-${n}"></i>`;
const fmtDate = (iso) => (iso ? iso.slice(0, 16).replace("T", " ") : "—");
const inr = (v) => `₹${Number(v || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

let toastTimer;
function toast(msg) {
  notice.textContent = msg;
  notice.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (notice.hidden = true), 4000);
}

async function api(path, data, method = data ? "POST" : "GET") {
  const res = await fetch("/api/v1/" + path, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-ReplyPilot": "1",
    },
    body: data !== undefined ? JSON.stringify(data) : undefined,
  });
  if (res.status === 401 && !path.startsWith("admin/auth/login")) {
    try {
      const ref = await fetch("/api/v1/admin/auth/refresh", {
        method: "POST",
        headers: { "X-ReplyPilot": "1" },
      });
      if (ref.ok) {
        return api(path, data, method);
      }
    } catch {
      // fall through to login redirect
    }
    window.location.replace("/admin/login");
    throw new Error("Admin session expired.");
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.detail || "Request failed.");
  return json;
}

const NAV = [
  ["overview", "speedometer2", "Overview"],
  ["users", "people", "Users"],
  ["businesses", "buildings", "Businesses"],
  ["subscriptions", "layers", "Subscriptions"],
  ["payments", "credit-card", "Payments"],
  ["tickets", "life-preserver", "Support Tickets"],
  ["ai", "cpu", "AI & Usage"],
  ["integrations", "plug", "Integrations"],
  ["health", "heart-pulse", "System Health"],
  ["audit", "journal-check", "Audit Logs"],
  ["settings", "sliders", "Platform Settings"],
];

let currentAdmin = null;

function badge(status) {
  const s = String(status || "").toLowerCase();
  if (["active", "healthy", "captured", "paid", "connected", "resolved", "configured", "processed"].includes(s))
    return `<span class="rp-badge rp-badge-ok">${esc(status)}</span>`;
  if (["open", "in_progress", "created", "pending", "stale"].includes(s))
    return `<span class="rp-badge rp-badge-warn">${esc(status)}</span>`;
  if (["suspended", "failed", "refunded", "cancelled", "expired", "unconfigured", "error", "disconnected"].includes(s))
    return `<span class="rp-badge rp-badge-err">${esc(status)}</span>`;
  return `<span class="rp-badge">${esc(status)}</span>`;
}

function renderShell(section) {
  const title = NAV.find(([k]) => k === section)?.[2] || "Overview";
  let shell = appRoot.querySelector(".rp-shell");
  if (!shell) {
    appRoot.className = "";
    appRoot.innerHTML = `<div class="rp-shell">
      <aside class="rp-sidebar" id="rp-sidebar">
        <a class="rp-sidebar-brand" href="#overview">
          <span class="rp-brand-mark"><i class="bi bi-shield-lock-fill"></i></span>
          <div><div class="lh-1">ReplyPilot</div><small class="fw-normal" style="color:#94a3b8;font-size:11px">Platform Admin</small></div>
        </a>
        ${NAV.map(
          ([k, ico, label]) =>
            `<a class="rp-nav-item" data-sec="${k}" href="#${k}">${icon(ico)} <span>${label}</span></a>`,
        ).join("")}
        <button id="admin-logout" class="rp-nav-item mt-auto text-danger-emphasis">${icon("box-arrow-left")} <span>Sign Out</span></button>
      </aside>
      <div class="rp-main">
        <header class="rp-topbar">
          <div class="d-flex align-items-center gap-2">
            <button id="rp-menu-btn" class="btn btn-outline-secondary btn-sm rp-mobile-toggle">${icon("list")}</button>
            <h1 class="h5 m-0 fw-bold" id="rp-page-title">${esc(title)}</h1>
          </div>
          <div class="d-flex align-items-center gap-2 flex-wrap">
            <span class="rp-badge rp-badge-accent">${esc(currentAdmin.role)}</span>
            <span class="rp-badge ${currentAdmin.mfa_enabled ? "rp-badge-ok" : "rp-badge-warn"}">MFA: ${currentAdmin.mfa_enabled ? "On" : "Off"}</span>
            <a href="#settings" class="rp-badge text-decoration-none">${icon("person-circle")} ${esc(currentAdmin.email)}</a>
          </div>
        </header>
        <main class="rp-content" id="rp-body"></main>
      </div>
    </div>`;
    shell = appRoot.querySelector(".rp-shell");
    document.getElementById("rp-menu-btn").onclick = () =>
      document.getElementById("rp-sidebar").classList.toggle("open");
    document.getElementById("admin-logout").onclick = async () => {
      try {
        await api("admin/auth/logout", {});
      } finally {
        window.location.replace("/admin/login");
      }
    };
  }
  shell.querySelectorAll(".rp-nav-item[data-sec]").forEach((el) => {
    el.classList.toggle("active", el.dataset.sec === section);
  });
  const mfaBadge = shell.querySelector("header .rp-badge:nth-child(2)");
  if (mfaBadge) {
    mfaBadge.className = `rp-badge ${currentAdmin.mfa_enabled ? "rp-badge-ok" : "rp-badge-warn"}`;
    mfaBadge.textContent = `MFA: ${currentAdmin.mfa_enabled ? "On" : "Off"}`;
  }
  document.getElementById("rp-sidebar").classList.remove("open");
  document.getElementById("rp-page-title").textContent = title;
  return document.getElementById("rp-body");
}

async function viewOverview(body) {
  const o = await api("admin/overview");
  const dist = o.plan_distribution || {};
  body.innerHTML = `
    <div class="rp-kpi-grid mb-4">
      <div class="rp-kpi"><div class="rp-kpi-label">Registered users</div><div class="rp-kpi-val">${o.total_users}</div><div class="rp-kpi-sub">${o.active_users} active · ${o.suspended_users} suspended</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Businesses</div><div class="rp-kpi-val">${o.total_businesses}</div><div class="rp-kpi-sub">${o.suspended_businesses} suspended</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Subscriptions</div><div class="rp-kpi-val">${o.active_subscriptions}</div><div class="rp-kpi-sub">${o.paid_subscriptions} on paid plans</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Revenue (INR)</div><div class="rp-kpi-val">${inr(o.total_revenue_inr)}</div><div class="rp-kpi-sub">${inr(o.monthly_revenue_inr)} this month · ${inr(o.refunded_inr)} refunded</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Support tickets</div><div class="rp-kpi-val">${o.total_tickets}</div><div class="rp-kpi-sub">${o.open_tickets} open / pending</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">AI usage</div><div class="rp-kpi-val">${o.ai_calls}</div><div class="rp-kpi-sub">${o.ai_tokens} tokens · ${o.ai_errors} errors</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Channels</div><div class="rp-kpi-val">${o.connected_whatsapp_channels + o.connected_instagram_channels}</div><div class="rp-kpi-sub">WhatsApp: ${o.connected_whatsapp_channels} · IG: ${o.connected_instagram_channels}</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Platform health</div><div class="rp-kpi-val">${o.database.latency_ms} ms</div><div class="rp-kpi-sub">DB: ${esc(o.database.status)} · Workers: ${o.workers.length}</div></div>
    </div>
    <div class="row g-3">
      <div class="col-lg-6">
        <div class="rp-card h-100">
          <h2 class="h6 fw-bold mb-3">Plan distribution (Active)</h2>
          ${["free", "growth", "business", "agency"]
            .map(
              (code) =>
                `<div class="d-flex justify-content-between py-2 border-bottom"><span class="text-capitalize fw-semibold">${esc(code)}</span><span class="rp-badge rp-badge-accent">${dist[code] || 0}</span></div>`,
            )
            .join("")}
        </div>
      </div>
      <div class="col-lg-6">
        <div class="rp-card h-100">
          <h2 class="h6 fw-bold mb-3">Payments &amp; Worker Snapshot</h2>
          <div class="d-flex justify-content-between py-2 border-bottom"><span>Captured payments</span>${badge(o.payment_counts.succeeded)}</div>
          <div class="d-flex justify-content-between py-2 border-bottom"><span>Failed payments</span>${badge(o.payment_counts.failed)}</div>
          <div class="d-flex justify-content-between py-2 border-bottom"><span>Refunded payments</span>${badge(o.payment_counts.refunded)}</div>
          <div class="d-flex justify-content-between py-2"><span>Total customer conversations</span><strong>${o.total_conversations}</strong></div>
        </div>
      </div>
    </div>`;
}

async function viewUsers(body) {
  let search = "";
  let status = "all";
  let selectedId = null;

  const draw = async () => {
    const q = new URLSearchParams({ search, status }).toString();
    const rows = await api("admin/users?" + q);
    const detail = selectedId ? await api("admin/users/" + selectedId) : null;
    body.innerHTML = `
      <div class="rp-card mb-3">
        <form id="u-filter" class="row g-2 align-items-center">
          <div class="col-md-5"><input class="form-control" name="search" value="${esc(search)}" placeholder="Search by name or email..." /></div>
          <div class="col-md-3">
            <select class="form-select" name="status">
              <option value="all" ${status === "all" ? "selected" : ""}>All statuses</option>
              <option value="active" ${status === "active" ? "selected" : ""}>Active</option>
              <option value="suspended" ${status === "suspended" ? "selected" : ""}>Suspended</option>
              <option value="unverified" ${status === "unverified" ? "selected" : ""}>Unverified</option>
            </select>
          </div>
          <div class="col-auto"><button class="btn btn-primary" type="submit">Filter</button></div>
        </form>
      </div>
      <div class="row g-3">
        <div class="${detail ? "col-lg-7" : "col-12"}">
          <div class="rp-card table-responsive">
            <table class="table table-sm align-middle mb-0">
              <thead><tr><th>User</th><th>Status</th><th>Verified</th><th>Businesses</th><th>Registered</th><th>Actions</th></tr></thead>
              <tbody>
                ${
                  rows
                    .map(
                      (u) => `<tr>
                        <td><strong>${esc(u.name)}</strong><div class="small text-muted">${esc(u.email)}</div></td>
                        <td>${badge(u.active ? "active" : "suspended")}</td>
                        <td>${u.verified ? badge("verified") : badge("unverified")}</td>
                        <td>${u.businesses}</td>
                        <td class="small text-muted">${fmtDate(u.created_at)}</td>
                        <td class="text-nowrap">
                          <button class="btn btn-sm btn-outline-secondary u-view" data-id="${u.id}">Inspect</button>
                          <button class="btn btn-sm ${u.active ? "btn-outline-warning" : "btn-outline-success"} u-toggle" data-id="${u.id}" data-act="${u.active ? "suspend" : "activate"}">${u.active ? "Suspend" : "Activate"}</button>
                        </td>
                      </tr>`,
                    )
                    .join("") || '<tr><td colspan="6" class="text-muted">No users matched.</td></tr>'
                }
              </tbody>
            </table>
          </div>
        </div>
        ${
          detail
            ? `<div class="col-lg-5">
                <div class="rp-card">
                  <div class="d-flex justify-content-between align-items-start mb-2">
                    <div><h3 class="h6 fw-bold mb-0">${esc(detail.name)}</h3><small class="text-muted">${esc(detail.email)}</small></div>
                    <button id="u-close" class="btn btn-sm btn-outline-secondary">Close</button>
                  </div>
                  <div class="small text-muted mb-3">Registered ${fmtDate(detail.created_at)}</div>
                  <h4 class="small fw-bold text-uppercase text-muted">Associated Businesses</h4>
                  ${
                    detail.businesses
                      .map(
                        (b) =>
                          `<div class="d-flex justify-content-between py-1 border-bottom small"><span>${esc(b.name)} (${esc(b.role)})</span><span>${esc(b.plan_code)} · ${esc(b.subscription_status)}</span></div>`,
                      )
                      .join("") || '<p class="small text-muted">No business memberships.</p>'
                  }
                  <h4 class="small fw-bold text-uppercase text-muted mt-3">Recent User Activity</h4>
                  ${
                    detail.activity
                      .slice(0, 6)
                      .map((a) => `<div class="small py-1 border-bottom">${esc(a.action)} · <span class="text-muted">${fmtDate(a.created_at)}</span></div>`)
                      .join("") || '<p class="small text-muted">No recorded activity.</p>'
                  }
                  <h4 class="small fw-bold text-uppercase text-muted mt-3">Admin Actions</h4>
                  ${
                    detail.admin_history
                      .slice(0, 6)
                      .map((a) => `<div class="small py-1 border-bottom">${esc(a.action)} by ${esc(a.actor_email)} · <span class="text-muted">${fmtDate(a.created_at)}</span></div>`)
                      .join("") || '<p class="small text-muted">None.</p>'
                  }
                  <div class="mt-3 pt-2 border-top d-flex gap-2">
                    <button id="u-delete" class="btn btn-sm btn-outline-danger">Deactivate &amp; Anonymize User</button>
                  </div>
                </div>
              </div>`
            : ""
        }
      </div>`;

    document.getElementById("u-filter").onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      search = fd.get("search") || "";
      status = fd.get("status") || "all";
      draw();
    };
    body.querySelectorAll(".u-view").forEach((b) => {
      b.onclick = () => {
        selectedId = b.dataset.id;
        draw();
      };
    });
    body.querySelectorAll(".u-toggle").forEach((b) => {
      b.onclick = async () => {
        await api(`admin/users/${b.dataset.id}/${b.dataset.act}`, {});
        toast(`User ${b.dataset.act}d.`);
        draw();
      };
    });
    document.getElementById("u-close")?.addEventListener("click", () => {
      selectedId = null;
      draw();
    });
    document.getElementById("u-delete")?.addEventListener("click", async () => {
      if (!confirm(`Permanently deactivate and anonymize ${detail.email}?`)) return;
      await api(`admin/users/${detail.id}`, undefined, "DELETE");
      toast("User account deactivated & anonymized.");
      selectedId = null;
      draw();
    });
  };
  await draw();
}

async function viewBusinesses(body) {
  let search = "";
  let status = "all";
  let selectedId = null;

  const draw = async () => {
    const q = new URLSearchParams({ search, status }).toString();
    const rows = await api("admin/businesses?" + q);
    const detail = selectedId ? await api("admin/businesses/" + selectedId) : null;
    body.innerHTML = `
      <div class="rp-card mb-3">
        <form id="b-filter" class="row g-2 align-items-center">
          <div class="col-md-5"><input class="form-control" name="search" value="${esc(search)}" placeholder="Search businesses..." /></div>
          <div class="col-md-3">
            <select class="form-select" name="status">
              <option value="all" ${status === "all" ? "selected" : ""}>All businesses</option>
              <option value="active" ${status === "active" ? "selected" : ""}>Active</option>
              <option value="suspended" ${status === "suspended" ? "selected" : ""}>Suspended</option>
            </select>
          </div>
          <div class="col-auto"><button class="btn btn-primary" type="submit">Filter</button></div>
        </form>
      </div>
      <div class="row g-3">
        <div class="${detail ? "col-lg-7" : "col-12"}">
          <div class="rp-card table-responsive">
            <table class="table table-sm align-middle mb-0">
              <thead><tr><th>Business</th><th>Plan</th><th>AI Quota</th><th>Conv.</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                ${
                  rows
                    .map(
                      (b) => `<tr>
                        <td><strong>${esc(b.name)}</strong><div class="small text-muted">${esc(b.owner_email)} · ${b.members} members</div></td>
                        <td><span class="rp-badge rp-badge-accent text-capitalize">${esc(b.plan_code)}</span></td>
                        <td class="small">${b.ai_replies_used} / ${b.ai_replies_limit}</td>
                        <td>${b.conversations}</td>
                        <td>${badge(b.suspended_at ? "suspended" : "active")}</td>
                        <td class="text-nowrap">
                          <button class="btn btn-sm btn-outline-secondary b-view" data-id="${b.id}">Inspect</button>
                          <button class="btn btn-sm ${b.suspended_at ? "btn-outline-success" : "btn-outline-danger"} b-toggle" data-id="${b.id}" data-act="${b.suspended_at ? "reactivate" : "suspend"}">${b.suspended_at ? "Reactivate" : "Suspend"}</button>
                        </td>
                      </tr>`,
                    )
                    .join("") || '<tr><td colspan="6" class="text-muted">No businesses found.</td></tr>'
                }
              </tbody>
            </table>
          </div>
        </div>
        ${
          detail
            ? `<div class="col-lg-5">
                <div class="rp-card">
                  <div class="d-flex justify-content-between align-items-start mb-2">
                    <div><h3 class="h6 fw-bold mb-0">${esc(detail.name)}</h3><small class="text-muted">Created ${fmtDate(detail.created_at)}</small></div>
                    <button id="b-close" class="btn btn-sm btn-outline-secondary">Close</button>
                  </div>
                  <div class="small mb-3">Conversations: <strong>${detail.counts.conversations}</strong> · Contacts: <strong>${detail.counts.contacts}</strong> · Leads: <strong>${detail.counts.leads}</strong> · KB Sources: <strong>${detail.counts.knowledge_sources}</strong></div>
                  <h4 class="small fw-bold text-uppercase text-muted">Team Members</h4>
                  ${detail.members.map((m) => `<div class="d-flex justify-content-between py-1 border-bottom small"><span>${esc(m.name)} (${esc(m.email)})</span><span>${esc(m.role)}</span></div>`).join("")}
                  <h4 class="small fw-bold text-uppercase text-muted mt-3">Connected Channels</h4>
                  ${
                    detail.channels
                      .map((c) => `<div class="d-flex justify-content-between py-1 border-bottom small"><span>${esc(c.channel_type)} · ${esc(c.display_name || "—")}</span>${badge(c.status)}</div>`)
                      .join("") || '<p class="small text-muted">No external channels connected.</p>'
                  }
                  <h4 class="small fw-bold text-uppercase text-muted mt-3">Recent Activity</h4>
                  ${
                    detail.activity
                      .slice(0, 6)
                      .map((a) => `<div class="small py-1 border-bottom">${esc(a.action)} · <span class="text-muted">${fmtDate(a.created_at)}</span></div>`)
                      .join("") || '<p class="small text-muted">No activity yet.</p>'
                  }
                </div>
              </div>`
            : ""
        }
      </div>`;
    document.getElementById("b-filter").onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      search = fd.get("search") || "";
      status = fd.get("status") || "all";
      draw();
    };
    body.querySelectorAll(".b-view").forEach((b) => {
      b.onclick = () => {
        selectedId = b.dataset.id;
        draw();
      };
    });
    body.querySelectorAll(".b-toggle").forEach((b) => {
      b.onclick = async () => {
        await api(`admin/businesses/${b.dataset.id}/${b.dataset.act}`, {});
        toast(`Business ${b.dataset.act}d.`);
        draw();
      };
    });
    document.getElementById("b-close")?.addEventListener("click", () => {
      selectedId = null;
      draw();
    });
  };
  await draw();
}

async function viewSubscriptions(body) {
  let status = "all";
  let plan_code = "";
  let search = "";

  const draw = async () => {
    const [plans, subs] = await Promise.all([
      api("admin/plans"),
      api("admin/subscriptions?" + new URLSearchParams({ status, plan_code, search }).toString()),
    ]);
    body.innerHTML = `
      <div class="rp-card mb-4">
        <h2 class="h6 fw-bold mb-3">Subscription Plans &amp; Limits</h2>
        <div class="row g-3">
          ${plans
            .map(
              (p) => `<div class="col-md-6 col-xl-3">
                <form class="plan-form border rounded-3 p-3 h-100" data-id="${p.id}">
                  <div class="d-flex justify-content-between align-items-center mb-2">
                    <strong>${esc(p.name)}</strong>
                    <span class="rp-badge rp-badge-accent">${esc(p.code)}</span>
                  </div>
                  <div class="mb-2"><label class="form-label small mb-0">Price (paise)</label><input class="form-control form-control-sm" name="price_inr_paise" type="number" min="0" value="${p.price_inr_paise}" /></div>
                  <div class="mb-2"><label class="form-label small mb-0">Monthly AI Replies</label><input class="form-control form-control-sm" name="monthly_ai_replies" type="number" min="1" value="${p.monthly_ai_replies}" /></div>
                  <div class="mb-2"><label class="form-label small mb-0">Max Chatbots</label><input class="form-control form-control-sm" name="max_chatbots" type="number" min="1" value="${p.max_chatbots}" /></div>
                  <div class="form-check mb-2"><input class="form-check-input" type="checkbox" name="active" ${p.active ? "checked" : ""} /><label class="form-check-label small">Active</label></div>
                  <button class="btn btn-sm btn-primary w-100" type="submit">Save Plan</button>
                </form>
              </div>`,
            )
            .join("")}
        </div>
      </div>
      <div class="rp-card">
        <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
          <h2 class="h6 fw-bold m-0">All Customer Subscriptions (${subs.length})</h2>
          <form id="sub-filter" class="d-flex gap-2 flex-wrap">
            <input class="form-control form-control-sm" name="search" value="${esc(search)}" placeholder="Business name..." style="width:180px" />
            <select class="form-select form-select-sm" name="plan_code" style="width:130px">
              <option value="">All plans</option>
              ${["free", "growth", "business", "agency"].map((c) => `<option value="${c}" ${plan_code === c ? "selected" : ""}>${c}</option>`).join("")}
            </select>
            <select class="form-select form-select-sm" name="status" style="width:130px">
              ${["all", "active", "past_due", "cancelled", "expired"].map((s) => `<option value="${s}" ${status === s ? "selected" : ""}>${s}</option>`).join("")}
            </select>
            <button class="btn btn-sm btn-outline-primary" type="submit">Filter</button>
          </form>
        </div>
        <div class="table-responsive">
          <table class="table table-sm align-middle mb-0">
            <thead><tr><th>Business</th><th>Plan</th><th>Provider</th><th>Usage (Month)</th><th>Status</th><th>Period End</th></tr></thead>
            <tbody>
              ${
                subs
                  .map(
                    (s) => `<tr>
                      <td><strong>${esc(s.business_name)}</strong></td>
                      <td>${esc(s.plan_name)} (${inr(s.price_inr)})</td>
                      <td>${esc(s.provider)}</td>
                      <td>${s.ai_replies_used} / ${s.ai_replies_limit}</td>
                      <td>${badge(s.status)}</td>
                      <td class="small text-muted">${fmtDate(s.current_period_end)}</td>
                    </tr>`,
                  )
                  .join("") || '<tr><td colspan="6" class="text-muted">No matching subscriptions.</td></tr>'
              }
            </tbody>
          </table>
        </div>
      </div>`;
    body.querySelectorAll(".plan-form").forEach((form) => {
      form.onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(form);
        await api(
          `admin/plans/${form.dataset.id}`,
          {
            price_inr_paise: Number(fd.get("price_inr_paise")),
            monthly_ai_replies: Number(fd.get("monthly_ai_replies")),
            max_chatbots: Number(fd.get("max_chatbots")),
            active: form.querySelector('input[name="active"]').checked,
          },
          "PUT",
        );
        toast("Plan updated.");
        draw();
      };
    });
    document.getElementById("sub-filter").onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      search = fd.get("search") || "";
      plan_code = fd.get("plan_code") || "";
      status = fd.get("status") || "all";
      draw();
    };
  };
  await draw();
}

async function viewPayments(body) {
  let status = "all";
  let provider = "all";
  let search = "";
  let invoiceData = null;

  const draw = async () => {
    const data = await api(
      "admin/payments?" + new URLSearchParams({ status, provider, search }).toString(),
    );
    body.innerHTML = `
      <div class="rp-card mb-3 d-flex justify-content-between align-items-center flex-wrap gap-2">
        <div><strong>Active Gateway:</strong> ${badge(data.gateway_configured ? data.provider : "unconfigured")}</div>
        <form id="pay-filter" class="d-flex gap-2 flex-wrap">
          <input class="form-control form-control-sm" name="search" value="${esc(search)}" placeholder="Business, order or payment ID" style="width:210px" />
          <select class="form-select form-select-sm" name="provider" style="width:130px">
            <option value="all" ${provider === "all" ? "selected" : ""}>All providers</option>
            <option value="razorpay" ${provider === "razorpay" ? "selected" : ""}>Razorpay</option>
            <option value="cashfree" ${provider === "cashfree" ? "selected" : ""}>Cashfree</option>
          </select>
          <select class="form-select form-select-sm" name="status" style="width:130px">
            ${["all", "captured", "created", "failed", "refunded"].map((s) => `<option value="${s}" ${status === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
          <button class="btn btn-sm btn-primary" type="submit">Filter</button>
        </form>
      </div>
      ${
        invoiceData
          ? `<div class="rp-card mb-3 border-primary">
              <div class="d-flex justify-content-between align-items-center mb-2">
                <h3 class="h6 fw-bold mb-0">Invoice ${esc(invoiceData.invoice_number)}</h3>
                <button id="inv-close" class="btn btn-sm btn-outline-secondary">Close</button>
              </div>
              <div class="row small">
                <div class="col-md-4"><strong>Business:</strong> ${esc(invoiceData.business_name)}</div>
                <div class="col-md-4"><strong>Plan:</strong> ${esc(invoiceData.plan_name)} (${inr(invoiceData.amount_inr)})</div>
                <div class="col-md-4"><strong>Status:</strong> ${badge(invoiceData.status)}</div>
                <div class="col-md-6 mt-1"><strong>Order ID:</strong> <code>${esc(invoiceData.order_id)}</code></div>
                <div class="col-md-6 mt-1"><strong>Payment ID:</strong> <code>${esc(invoiceData.payment_id || "—")}</code></div>
                ${invoiceData.refund_id ? `<div class="col-12 mt-1 text-danger"><strong>Refund ID:</strong> ${esc(invoiceData.refund_id)} (${inr(invoiceData.refund_amount_inr)})</div>` : ""}
              </div>
            </div>`
          : ""
      }
      <div class="rp-card mb-4 table-responsive">
        <h2 class="h6 fw-bold mb-3">Payment Transactions (${data.transactions.length})</h2>
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>Business</th><th>Plan</th><th>Provider</th><th>Order / Payment</th><th>Amount</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${
              data.transactions
                .map(
                  (t) => `<tr>
                    <td><strong>${esc(t.business_name)}</strong><div class="small text-muted">${fmtDate(t.created_at)}</div></td>
                    <td>${esc(t.plan_name)}</td>
                    <td class="text-capitalize">${esc(t.provider)}</td>
                    <td class="small"><code>${esc(t.order_id)}</code>${t.payment_id ? `<div class="text-muted">${esc(t.payment_id)}</div>` : ""}</td>
                    <td>${inr(t.amount_inr)}</td>
                    <td>${badge(t.status)}${t.refund_id ? `<div class="small text-muted">${esc(t.refund_id)}</div>` : ""}</td>
                    <td class="text-nowrap">
                      <button class="btn btn-sm btn-outline-secondary p-inv" data-id="${t.id}">Invoice</button>
                      ${
                        ["captured", "paid"].includes(t.status)
                          ? `<button class="btn btn-sm btn-outline-danger p-refund" data-id="${t.id}">Refund</button>`
                          : ""
                      }
                    </td>
                  </tr>`,
                )
                .join("") || '<tr><td colspan="7" class="text-muted">No payment transactions yet.</td></tr>'
            }
          </tbody>
        </table>
      </div>
      <div class="rp-card table-responsive">
        <h2 class="h6 fw-bold mb-3">Payment Gateway Webhook Events (${data.webhooks.length})</h2>
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>Provider</th><th>Event ID</th><th>Status</th><th>Error</th><th>Timestamp</th></tr></thead>
          <tbody>
            ${
              data.webhooks
                .map(
                  (w) => `<tr><td>${esc(w.provider)}</td><td class="small"><code>${esc(w.event_id)}</code></td><td>${badge(w.status)}</td><td class="small text-danger">${esc(w.error_message || "")}</td><td class="small text-muted">${fmtDate(w.created_at)}</td></tr>`,
                )
                .join("") || '<tr><td colspan="5" class="text-muted">No payment webhook deliveries recorded.</td></tr>'
            }
          </tbody>
        </table>
      </div>`;
    document.getElementById("pay-filter").onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      search = fd.get("search") || "";
      provider = fd.get("provider") || "all";
      status = fd.get("status") || "all";
      draw();
    };
    body.querySelectorAll(".p-inv").forEach((b) => {
      b.onclick = async () => {
        invoiceData = await api(`admin/payments/${b.dataset.id}/invoice`);
        draw();
      };
    });
    document.getElementById("inv-close")?.addEventListener("click", () => {
      invoiceData = null;
      draw();
    });
    body.querySelectorAll(".p-refund").forEach((b) => {
      b.onclick = async () => {
        const reason = prompt("Refund reason (calls payment gateway API):", "Customer refund request");
        if (reason === null) return;
        try {
          await api(`admin/payments/${b.dataset.id}/refund`, { reason });
          toast("Verified refund completed with gateway.");
          draw();
        } catch (err) {
          toast("Refund failed: " + err.message);
        }
      };
    });
  };
  await draw();
}

async function viewTickets(body) {
  let status = "all";
  let priority = "all";
  let search = "";
  let selectedId = null;

  const draw = async () => {
    const [tickets, admins] = await Promise.all([
      api("admin/tickets?" + new URLSearchParams({ status, priority, search }).toString()),
      api("admin/admins"),
    ]);
    const activeTicket = selectedId ? await api("admin/tickets/" + selectedId) : tickets[0] || null;
    if (activeTicket && !selectedId) selectedId = activeTicket.id;

    body.innerHTML = `
      <div class="rp-card mb-3">
        <form id="t-filter" class="row g-2 align-items-center">
          <div class="col-md-5"><input class="form-control" name="search" value="${esc(search)}" placeholder="Search subject, business or user..." /></div>
          <div class="col-md-3">
            <select class="form-select" name="status">
              ${["all", "open", "in_progress", "resolved", "closed"].map((s) => `<option value="${s}" ${status === s ? "selected" : ""}>Status: ${s}</option>`).join("")}
            </select>
          </div>
          <div class="col-md-2">
            <select class="form-select" name="priority">
              ${["all", "urgent", "high", "normal", "low"].map((p) => `<option value="${p}" ${priority === p ? "selected" : ""}>Priority: ${p}</option>`).join("")}
            </select>
          </div>
          <div class="col-auto"><button class="btn btn-primary" type="submit">Filter</button></div>
        </form>
      </div>
      <div class="row g-3">
        <div class="col-lg-5">
          <div class="rp-card">
            <h2 class="h6 fw-bold mb-3">Global Ticket Queue (${tickets.length})</h2>
            ${
              tickets
                .map(
                  (t) => `<button type="button" class="w-100 text-start border rounded-3 p-3 mb-2 bg-white ${activeTicket?.id === t.id ? "border-primary" : ""}" data-tid="${t.id}">
                    <div class="d-flex justify-content-between align-items-start gap-2">
                      <strong>${esc(t.subject)}</strong>
                      ${badge(t.status)}
                    </div>
                    <div class="small text-muted mt-1">${esc(t.business_name)} · ${esc(t.user_email)}</div>
                    <div class="small text-muted mt-1">Priority: ${esc(t.priority)} · Assignee: ${esc(t.assigned_admin_name || "Unassigned")}</div>
                  </button>`,
                )
                .join("") || '<p class="text-muted small mb-0">No tickets matched.</p>'
            }
          </div>
        </div>
        <div class="col-lg-7">
          ${
            activeTicket
              ? `<div class="rp-card">
                  <div class="d-flex justify-content-between align-items-start mb-2">
                    <div>
                      <h3 class="h6 fw-bold mb-1">${esc(activeTicket.subject)}</h3>
                      <div class="small text-muted">${esc(activeTicket.business_name)} (${esc(activeTicket.user_email)}) · Created ${fmtDate(activeTicket.created_at)}</div>
                      <div class="small text-muted">First response: ${fmtDate(activeTicket.first_response_at)} · Resolved: ${fmtDate(activeTicket.resolved_at)}</div>
                    </div>
                    ${badge(activeTicket.status)}
                  </div>
                  <hr />
                  <div class="mb-3" style="max-height:320px;overflow:auto">
                    ${(activeTicket.messages && activeTicket.messages.length
                      ? activeTicket.messages
                      : [{ sender_type: "customer", sender_name: activeTicket.user_email, body: activeTicket.message, is_internal: false, created_at: activeTicket.created_at }]
                    )
                      .map(
                        (m) => `<div class="p-2 mb-2 rounded-3 ${m.is_internal ? "bg-warning-subtle border border-warning" : m.sender_type === "admin" ? "bg-primary-subtle" : "bg-light"}">
                          <div class="d-flex justify-content-between small fw-semibold">
                            <span>${esc(m.sender_name || m.sender_type)} ${m.is_internal ? '<span class="badge text-bg-warning">Internal Note</span>' : ""}</span>
                            <span class="text-muted fw-normal">${fmtDate(m.created_at)}</span>
                          </div>
                          <div class="small mt-1">${esc(m.body)}</div>
                        </div>`,
                      )
                      .join("")}
                  </div>
                  <form id="t-manage" class="border-top pt-3">
                    <div class="row g-2 mb-2">
                      <div class="col-md-4">
                        <label class="form-label small mb-0">Status</label>
                        <select class="form-select form-select-sm" name="status">
                          ${["open", "in_progress", "resolved", "closed"].map((s) => `<option value="${s}" ${activeTicket.status === s ? "selected" : ""}>${s}</option>`).join("")}
                        </select>
                      </div>
                      <div class="col-md-4">
                        <label class="form-label small mb-0">Priority</label>
                        <select class="form-select form-select-sm" name="priority">
                          ${["low", "normal", "high", "urgent"].map((p) => `<option value="${p}" ${activeTicket.priority === p ? "selected" : ""}>${p}</option>`).join("")}
                        </select>
                      </div>
                      <div class="col-md-4">
                        <label class="form-label small mb-0">Assignee</label>
                        <select class="form-select form-select-sm" name="assigned_admin_id">
                          <option value="">Unassigned</option>
                          ${admins.map((a) => `<option value="${a.id}" ${activeTicket.assigned_admin_id === a.id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}
                        </select>
                      </div>
                    </div>
                    <textarea class="form-control mb-2" name="admin_reply" rows="3" placeholder="Write a customer reply or internal staff note..."></textarea>
                    <div class="d-flex justify-content-between align-items-center">
                      <label class="form-check-label small"><input class="form-check-input me-1" type="checkbox" name="is_internal" /> Internal admin note (hidden from customer)</label>
                      <button class="btn btn-primary btn-sm" type="submit">Update &amp; Send</button>
                    </div>
                  </form>
                </div>`
              : `<div class="rp-card text-muted">Select a ticket from the queue to inspect or respond.</div>`
          }
        </div>
      </div>`;

    document.getElementById("t-filter").onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      search = fd.get("search") || "";
      status = fd.get("status") || "all";
      priority = fd.get("priority") || "all";
      selectedId = null;
      draw();
    };
    body.querySelectorAll("[data-tid]").forEach((btn) => {
      btn.onclick = () => {
        selectedId = btn.dataset.tid;
        draw();
      };
    });
    document.getElementById("t-manage")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      await api(
        `admin/tickets/${activeTicket.id}`,
        {
          status: fd.get("status"),
          priority: fd.get("priority"),
          assigned_admin_id: fd.get("assigned_admin_id") || "",
          admin_reply: fd.get("admin_reply") || "",
          is_internal: e.target.querySelector('input[name="is_internal"]').checked,
        },
        "PATCH",
      );
      toast("Ticket updated.");
      draw();
    });
  };
  await draw();
}

async function viewAi(body) {
  const ai = await api("admin/ai");
  body.innerHTML = `
    <div class="rp-kpi-grid mb-4">
      <div class="rp-kpi"><div class="rp-kpi-label">Gemini API</div><div class="rp-kpi-val">${ai.models_configured.gemini_configured ? "Ready" : "Missing"}</div><div class="rp-kpi-sub">${esc(ai.models_configured.chat_model)}</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Total AI Calls</div><div class="rp-kpi-val">${ai.total_calls}</div><div class="rp-kpi-sub">Embed: ${esc(ai.models_configured.embed_model)}</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Total Tokens</div><div class="rp-kpi-val">${ai.total_tokens}</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Failed Calls</div><div class="rp-kpi-val">${ai.failed_calls}</div></div>
    </div>
    <div class="row g-3">
      <div class="col-lg-6">
        <div class="rp-card">
          <h2 class="h6 fw-bold mb-3">Top Businesses by AI Usage</h2>
          <table class="table table-sm mb-0"><thead><tr><th>Business</th><th>Calls</th><th>Tokens</th><th>Last Used</th></tr></thead>
            <tbody>${ai.top_businesses.map((b) => `<tr><td>${esc(b.business_name)}</td><td>${b.calls}</td><td>${b.tokens}</td><td class="small text-muted">${fmtDate(b.last_used)}</td></tr>`).join("") || '<tr><td colspan="4" class="text-muted">No AI usage recorded.</td></tr>'}</tbody>
          </table>
        </div>
      </div>
      <div class="col-lg-6">
        <div class="rp-card">
          <h2 class="h6 fw-bold mb-3">Usage by Model</h2>
          <table class="table table-sm mb-3"><thead><tr><th>Model</th><th>Calls</th><th>Tokens</th></tr></thead>
            <tbody>${ai.by_model.map((m) => `<tr><td><code>${esc(m.model)}</code></td><td>${m.calls}</td><td>${m.tokens}</td></tr>`).join("") || '<tr><td colspan="3" class="text-muted">No calls yet.</td></tr>'}</tbody>
          </table>
          <h2 class="h6 fw-bold mb-2">Recent AI Errors</h2>
          ${ai.recent_errors.map((e) => `<div class="small py-1 border-bottom text-danger">${esc(e.business_name)} · ${esc(e.outcome)} (${fmtDate(e.created_at)})</div>`).join("") || '<p class="small text-muted mb-0">No AI errors recorded.</p>'}
        </div>
      </div>
    </div>`;
}

async function viewIntegrations(body) {
  const data = await api("admin/integrations");
  const c = data.platform_config;
  body.innerHTML = `
    <div class="rp-card mb-4">
      <h2 class="h6 fw-bold mb-3">Platform Provider Configuration (Secrets Masked)</h2>
      <div class="row g-2 small">
        <div class="col-md-4"><div class="border rounded p-2 d-flex justify-content-between"><span>Gemini AI</span>${badge(c.gemini_configured ? "configured" : "unconfigured")}</div></div>
        <div class="col-md-4"><div class="border rounded p-2 d-flex justify-content-between"><span>Qdrant Vector DB</span>${badge(c.qdrant_configured ? "configured" : "unconfigured")}</div></div>
        <div class="col-md-4"><div class="border rounded p-2 d-flex justify-content-between"><span>Redis Queue</span>${badge(c.redis_configured ? "configured" : "unconfigured")}</div></div>
        <div class="col-md-4"><div class="border rounded p-2 d-flex justify-content-between"><span>SMTP (${esc(c.smtp_from_masked)})</span>${badge(c.smtp_configured ? "configured" : "unconfigured")}</div></div>
        <div class="col-md-4"><div class="border rounded p-2 d-flex justify-content-between"><span>Meta App (${esc(c.whatsapp_app_id_masked)})</span>${badge(c.whatsapp_meta_configured ? "configured" : "unconfigured")}</div></div>
        <div class="col-md-4"><div class="border rounded p-2 d-flex justify-content-between"><span>Razorpay (${esc(c.razorpay_key_masked)})</span>${badge(c.razorpay_configured ? "configured" : "unconfigured")}</div></div>
      </div>
    </div>
    <div class="row g-3 mb-4">
      <div class="col-lg-6"><div class="rp-card"><h3 class="h6 fw-bold mb-2">WhatsApp Business Channels (${data.whatsapp.length})</h3>${data.whatsapp.map((w) => `<div class="d-flex justify-content-between py-1 border-bottom small"><span>${esc(w.business_name)} · ${esc(w.display_name || "")}</span>${badge(w.status)}</div>`).join("") || '<p class="small text-muted mb-0">None connected.</p>'}</div></div>
      <div class="col-lg-6"><div class="rp-card"><h3 class="h6 fw-bold mb-2">Instagram Accounts (${data.instagram.length})</h3>${data.instagram.map((i) => `<div class="d-flex justify-content-between py-1 border-bottom small"><span>${esc(i.business_name)} · ${esc(i.display_name || "")}</span>${badge(i.status)}</div>`).join("") || '<p class="small text-muted mb-0">None connected.</p>'}</div></div>
    </div>
    <div class="rp-card table-responsive">
      <h3 class="h6 fw-bold mb-2">Recent Webhook Deliveries</h3>
      <table class="table table-sm mb-0"><thead><tr><th>Provider</th><th>Event ID</th><th>Status</th><th>Error</th><th>Time</th></tr></thead>
        <tbody>${data.recent_webhooks.map((w) => `<tr><td>${esc(w.provider)}</td><td class="small"><code>${esc(w.event_id)}</code></td><td>${badge(w.status)}</td><td class="small text-danger">${esc(w.error_message || "")}</td><td class="small text-muted">${fmtDate(w.created_at)}</td></tr>`).join("") || '<tr><td colspan="5" class="text-muted">No webhooks received.</td></tr>'}</tbody>
      </table>
    </div>`;
}

async function viewHealth(body) {
  const h = await api("admin/health");
  const bm = h.billing_monitoring || {};
  body.innerHTML = `
    ${(h.alerts || []).length ? `<div class="mb-3">${h.alerts.map((a) => `<div class="alert ${a.severity === "error" ? "alert-danger" : "alert-warning"} py-2 px-3 small mb-2 d-flex align-items-center gap-2"><i class="bi bi-exclamation-triangle-fill"></i><span>${esc(a.message)}</span></div>`).join("")}</div>` : ""}
    <div class="rp-kpi-grid mb-4">
      <div class="rp-kpi"><div class="rp-kpi-label">Database</div><div class="rp-kpi-val">${badge(h.database.status)}</div><div class="rp-kpi-sub">Latency: ${h.database.latency_ms} ms</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Knowledge Queue</div><div class="rp-kpi-val">${h.queues.knowledge_pending}</div><div class="rp-kpi-sub">${h.queues.knowledge_failed} failed jobs</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Payment Webhooks Failed</div><div class="rp-kpi-val">${bm.failed_payment_webhooks ?? h.queues.webhook_failed}</div><div class="rp-kpi-sub">${bm.past_due_subscriptions ?? 0} past-due/grace · ${bm.scheduled_downgrades ?? 0} scheduled downgrades</div></div>
      <div class="rp-kpi"><div class="rp-kpi-label">Payment Gateway</div><div class="rp-kpi-val">${badge(h.services.payments)}</div></div>
    </div>
    <div class="row g-3">
      <div class="col-lg-6">
        <div class="rp-card">
          <div class="d-flex justify-content-between align-items-center mb-3">
            <h2 class="h6 fw-bold m-0">Background Workers</h2>
            <button type="button" class="btn btn-outline-primary btn-sm" id="reconcile-btn">Run Subscription Reconciliation</button>
          </div>
          ${h.workers.map((w) => `<div class="d-flex justify-content-between py-2 border-bottom small"><span><strong>${esc(w.worker_name)}</strong> · Seen ${w.age_seconds}s ago</span>${badge(w.status)}</div>`).join("") || '<p class="small text-muted mb-0">No worker heartbeats recorded yet. Start worker.py to register heartbeat.</p>'}
          <h2 class="h6 fw-bold mt-4 mb-2">Service Readiness</h2>
          ${Object.entries(h.services).map(([k, v]) => `<div class="d-flex justify-content-between py-1 border-bottom small"><span class="text-uppercase">${esc(k)}</span>${badge(v)}</div>`).join("")}
        </div>
      </div>
      <div class="col-lg-6">
        <div class="rp-card">
          <h2 class="h6 fw-bold mb-3">Recent Platform Errors &amp; Failed Webhooks</h2>
          ${h.recent_errors.map((e) => `<div class="py-2 border-bottom small"><strong class="text-danger">${esc(e.source)}</strong>: ${esc(e.message)}<div class="text-muted">${fmtDate(e.created_at)}</div></div>`).join("") || '<p class="small text-muted mb-0">No recent errors recorded.</p>'}
        </div>
      </div>
    </div>`;
  body.querySelector("#reconcile-btn")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const res = await api("admin/billing/reconcile", {});
      toast(`Reconciled: ${res.downgraded} downgraded, ${res.reconciled_overdue} overdue checked.`);
      await viewHealth(body);
    } finally {
      btn.disabled = false;
    }
  });
}

async function viewAudit(body) {
  let scope = "admin";
  let action = "";
  let actor = "";
  const draw = async () => {
    const rows = await api("admin/audit-logs?" + new URLSearchParams({ scope, action, actor }).toString());
    body.innerHTML = `
      <div class="rp-card mb-3">
        <form id="aud-filter" class="row g-2 align-items-center">
          <div class="col-md-3">
            <select class="form-select" name="scope">
              <option value="admin" ${scope === "admin" ? "selected" : ""}>Admin Audit Logs</option>
              <option value="tenant" ${scope === "tenant" ? "selected" : ""}>Tenant Activity Logs</option>
            </select>
          </div>
          <div class="col-md-3"><input class="form-control" name="action" value="${esc(action)}" placeholder="Filter action..." /></div>
          <div class="col-md-3"><input class="form-control" name="actor" value="${esc(actor)}" placeholder="Filter actor email..." /></div>
          <div class="col-auto"><button class="btn btn-primary" type="submit">Filter</button></div>
        </form>
      </div>
      <div class="rp-card table-responsive">
        <table class="table table-sm align-middle mb-0">
          <thead><tr><th>Action</th><th>Actor</th><th>Target</th><th>Details</th><th>Timestamp</th></tr></thead>
          <tbody>${rows.map((r) => `<tr><td><code>${esc(r.action)}</code></td><td class="small">${esc(r.actor)}</td><td class="small">${esc(r.target_type)}: ${esc(r.target_id || "—")}</td><td class="small text-muted">${esc(JSON.stringify(r.details || {}))}</td><td class="small text-muted">${fmtDate(r.created_at)}</td></tr>`).join("") || '<tr><td colspan="5" class="text-muted">No audit logs found.</td></tr>'}</tbody>
        </table>
      </div>`;
    document.getElementById("aud-filter").onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      scope = fd.get("scope") || "admin";
      action = fd.get("action") || "";
      actor = fd.get("actor") || "";
      draw();
    };
  };
  await draw();
}

async function viewSettings(body) {
  let setupInfo = null;
  const draw = async () => {
    const [cfg, sessions, admins] = await Promise.all([
      api("admin/settings"),
      api("admin/auth/sessions"),
      api("admin/admins"),
    ]);
    const getVal = (k) => cfg.settings.find((s) => s.key === k)?.value || {};
    const maint = getVal("maintenance_mode");
    const reg = getVal("allow_public_registration");
    const supEmail = getVal("support_contact_email");
    const maxChars = getVal("default_ai_max_reply_chars");

    body.innerHTML = `
      <div class="row g-3">
        <div class="col-lg-6">
          <div class="rp-card mb-3">
            <h2 class="h6 fw-bold mb-3">Platform-Wide Configuration</h2>
            <form id="plat-cfg">
              <div class="form-check form-switch mb-2">
                <input class="form-check-input" type="checkbox" id="cfg-maint" ${maint.enabled ? "checked" : ""} />
                <label class="form-check-label" for="cfg-maint">Maintenance mode banner</label>
              </div>
              <div class="mb-2"><input class="form-control form-control-sm" name="banner_message" value="${esc(maint.banner_message || "")}" placeholder="Optional maintenance notice" /></div>
              <div class="form-check form-switch mb-2">
                <input class="form-check-input" type="checkbox" id="cfg-reg" ${reg.enabled !== false ? "checked" : ""} />
                <label class="form-check-label" for="cfg-reg">Allow public customer registration</label>
              </div>
              <div class="mb-2"><label class="form-label small mb-0">Support Contact Email</label><input class="form-control form-control-sm" name="support_email" value="${esc(supEmail.email || "")}" /></div>
              <div class="mb-3"><label class="form-label small mb-0">Default AI Max Reply Chars</label><input class="form-control form-control-sm" name="max_chars" type="number" min="200" max="4000" value="${Number(maxChars.max_chars || 1200)}" /></div>
              <button class="btn btn-primary btn-sm" type="submit">Save Platform Settings</button>
            </form>
          </div>

          <div class="rp-card">
            <h2 class="h6 fw-bold mb-3">Two-Factor Authentication (TOTP MFA)</h2>
            <p class="small text-muted">Status: ${currentAdmin.mfa_enabled ? badge("active") : badge("unconfigured")}</p>
            ${
              !currentAdmin.mfa_enabled
                ? setupInfo
                  ? `<form id="mfa-enable-form">
                      <div class="alert alert-info small">Add secret key <code>${esc(setupInfo.secret)}</code> to Google Authenticator / 1Password, then verify below.</div>
                      <div class="mb-2"><label class="form-label small mb-0">6-digit code</label><input class="form-control form-control-sm" name="code" pattern="\\d{6}" maxlength="6" required /></div>
                      <div class="mb-2"><label class="form-label small mb-0">Current admin password</label><input class="form-control form-control-sm" name="password" type="password" required /></div>
                      <button class="btn btn-success btn-sm" type="submit">Verify &amp; Enable MFA</button>
                    </form>`
                  : `<button id="mfa-start" class="btn btn-outline-primary btn-sm">Set up Authenticator MFA</button>`
                : `<form id="mfa-disable-form">
                    <div class="mb-2"><label class="form-label small mb-0">6-digit code to disable</label><input class="form-control form-control-sm" name="code" pattern="\\d{6}" maxlength="6" required /></div>
                    <div class="mb-2"><label class="form-label small mb-0">Current admin password</label><input class="form-control form-control-sm" name="password" type="password" required /></div>
                    <button class="btn btn-outline-danger btn-sm" type="submit">Disable MFA</button>
                  </form>`
            }
          </div>
        </div>

        <div class="col-lg-6">
          ${
            currentAdmin.role === "owner"
              ? `<div class="rp-card mb-3">
                  <h2 class="h6 fw-bold mb-3">Platform Administrators (Owner Access)</h2>
                  <div class="mb-3">${admins.map((a) => `<div class="d-flex justify-content-between py-1 border-bottom small"><span><strong>${esc(a.name)}</strong> (${esc(a.email)}) · ${esc(a.role)}</span><span>${badge(a.active ? "active" : "suspended")} ${a.id !== currentAdmin.id ? `<button class="btn btn-link btn-sm p-0 ms-2 adm-toggle" data-id="${a.id}" data-active="${!a.active}">${a.active ? "Disable" : "Enable"}</button>` : ""}</span></div>`).join("")}</div>
                  <form id="new-admin-form" class="row g-2">
                    <div class="col-md-6"><input class="form-control form-control-sm" name="name" placeholder="Admin name" required /></div>
                    <div class="col-md-6"><input class="form-control form-control-sm" name="email" type="email" placeholder="Admin email" required /></div>
                    <div class="col-md-7"><input class="form-control form-control-sm" name="password" type="password" minlength="12" placeholder="Password (min 12 chars)" required /></div>
                    <div class="col-md-5"><select class="form-select form-select-sm" name="role"><option value="admin">Admin</option><option value="support">Support</option><option value="owner">Owner</option></select></div>
                    <div class="col-12"><button class="btn btn-primary btn-sm" type="submit">Provision Platform Admin</button></div>
                  </form>
                </div>`
              : ""
          }
          <div class="rp-card">
            <h2 class="h6 fw-bold mb-3">Your Admin Sessions</h2>
            ${sessions.map((s) => `<div class="d-flex justify-content-between align-items-center py-2 border-bottom small"><div><div>${esc(s.ip_address || "—")} · ${s.revoked ? badge("revoked") : badge("active")}</div><div class="text-muted">Created ${fmtDate(s.created_at)}</div></div>${!s.revoked ? `<button class="btn btn-sm btn-outline-danger s-rev" data-id="${s.id}">Revoke</button>` : ""}</div>`).join("")}
          </div>
        </div>
      </div>`;

    document.getElementById("plat-cfg").onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      await api("admin/settings", { key: "maintenance_mode", value: { enabled: document.getElementById("cfg-maint").checked, banner_message: fd.get("banner_message") || "" } }, "PUT");
      await api("admin/settings", { key: "allow_public_registration", value: { enabled: document.getElementById("cfg-reg").checked } }, "PUT");
      await api("admin/settings", { key: "support_contact_email", value: { email: fd.get("support_email") || "" } }, "PUT");
      await api("admin/settings", { key: "default_ai_max_reply_chars", value: { max_chars: Number(fd.get("max_chars") || 1200) } }, "PUT");
      toast("Platform settings saved.");
      draw();
    };
    document.getElementById("mfa-start")?.addEventListener("click", async () => {
      setupInfo = await api("admin/auth/mfa/setup", {});
      draw();
    });
    document.getElementById("mfa-enable-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const res = await api("admin/auth/mfa/enable", {
        setup_token: setupInfo.setup_token,
        code: fd.get("code"),
        password: fd.get("password"),
      });
      currentAdmin = res.admin;
      setupInfo = null;
      toast("MFA enabled.");
      render();
    });
    document.getElementById("mfa-disable-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const res = await api("admin/auth/mfa/disable", {
        code: fd.get("code"),
        password: fd.get("password"),
      });
      currentAdmin = res.admin;
      toast("MFA disabled.");
      render();
    });
    document.getElementById("new-admin-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("admin/admins", Object.fromEntries(new FormData(e.target)));
      toast("Platform admin provisioned.");
      draw();
    });
    body.querySelectorAll(".adm-toggle").forEach((b) => {
      b.onclick = async () => {
        await api(`admin/admins/${b.dataset.id}`, { active: b.dataset.active === "true" }, "PATCH");
        toast("Admin status updated.");
        draw();
      };
    });
    body.querySelectorAll(".s-rev").forEach((b) => {
      b.onclick = async () => {
        await api(`admin/auth/sessions/${b.dataset.id}/revoke`, {});
        toast("Session revoked.");
        draw();
      };
    });
  };
  await draw();
}

const VIEWS = {
  overview: viewOverview,
  users: viewUsers,
  businesses: viewBusinesses,
  subscriptions: viewSubscriptions,
  payments: viewPayments,
  tickets: viewTickets,
  ai: viewAi,
  integrations: viewIntegrations,
  health: viewHealth,
  audit: viewAudit,
  settings: viewSettings,
};

async function render() {
  if (!currentAdmin) {
    try {
      const res = await api("admin/auth/me");
      currentAdmin = res.admin;
    } catch {
      return;
    }
  }
  const hash = (location.hash || "#overview").replace(/^#/, "");
  const section = VIEWS[hash] ? hash : "overview";
  const body = renderShell(section);
  try {
    await VIEWS[section](body);
  } catch (err) {
    body.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
  }
}

window.addEventListener("hashchange", render);
render();
