import { knowledgePage } from "./knowledge.js?v=20261225e";
import { assistantPage } from "./assistant.js?v=20261225e";
import { websitePage } from "./website.js?v=20261225g";
import { inbox } from "./inbox.js?v=20261225e";
import { channelsPage } from "./channels.js?v=20261225e";
import { crmPage } from "./crm.js?v=20261225e";
import { analyticsPage } from "./analytics.js?v=20261225e";
import { notificationsPage } from "./notifications.js?v=20261225e";
import { billingPage } from "./billing.js?v=20261226a";
import { settingsPage } from "./settings.js?v=20261225k";
import { publicRoutes, renderPublic } from "./public.js?v=20261225k";
import { kpiCard, emptyState, statusPill } from "./ui.js?v=20261225k";
const app = document.querySelector("#app"),
  notice = document.querySelector("#notice");
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const icon = (n) => '<i aria-hidden="true" class="bi bi-' + n + '"></i>';
const brandLink = (href = "#home") =>
  `<a class="brand" href="${href}"><span class="mark">` +
  icon("send-fill") +
  '</span><span class="brand-txt">ReplyPilot</span></a>';
const brand = brandLink("#home");
let timer,
  me,
  all,
  biz,
  bizQuota,
  revision = 0;
const roles = {
  owner: "Owner",
  admin: "Business admin",
  agent: "Support agent",
};
const canEdit = () => ["owner", "admin"].includes(biz?.role);
const selectedKey = () => "business:" + me.id;
const sessions = new BroadcastChannel("replypilot-session");
sessions.onmessage = () => {
  if (app.querySelector(".workspace")) location.reload();
};
function toast(s) {
  notice.innerText = s;
  notice.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (notice.hidden = true), 4500);
}
async function api(path, data, method = data ? "POST" : "GET", retry = true) {
  const upload = data instanceof FormData;
  const res = await fetch("/api/v1/" + path, {
    method,
    headers: {
      ...(upload ? {} : { "Content-Type": "application/json" }),
      "X-ReplyPilot": "1",
    },
    body: upload ? data : JSON.stringify(data),
  });
  if (
    res.status === 401 &&
    retry &&
    !["auth/login", "auth/register"].includes(path)
  ) {
    await api("auth/refresh", {}, "POST", false);
    return api(path, data, method, false);
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (path === "auth/refresh" && res.status === 401) {
      app.replaceChildren();
      location.hash = "login";
      throw Error("Your session expired. Sign in again.");
    }
    if (res.status === 500 || res.status >= 504)
      throw Error("Server error. Please try again.");
    throw Error(json.detail || "Request failed. Please try again.");
  }
  return json;
}
const go = (route) =>
  location.hash === "#" + route ? render() : (location.hash = route);
const field = (name, label, type = "text", value = "", required = true) =>
  `<label>${label}<input type="${type}" name="${name}" value="${esc(value)}" ${required ? "required" : ""} ${type === "password" ? 'maxlength="256"' : ""}></label>`;
const button = (title) => `<button class="action">${title}</button>`;
const titles = {
  login: "Sign in",
  register: "Create account",
  "forgot-password": "Send reset link",
  "reset-password": "Reset password",
  "verify-email": "Verify email",
};
function account(page, token) {
  const signup = page === "register",
    login = page === "login";
  app.innerHTML = `<div class="center">${brand}<section class="panel"><h2>${signup ? "Get started" : login ? "Welcome back" : titles[page]}</h2><p>${signup ? "Create your ReplyPilot workspace." : login ? "Sign in to your workspace." : "Use your registered email account."}</p>
<form>${signup ? field("name", "Full name") : ""}${signup || login || page === "forgot-password" ? field("email", "Email", "email") : ""}
${signup || login || page === "reset-password" ? field("password", login ? "Password" : "Password (10+ characters)", "password") : ""}
<button class="action w-100">${titles[page]}</button></form>
${login ? '<a class="d-block mt-3" href="#forgot-password">Forgot password?</a>' : ""}</section>
${login ? 'New to ReplyPilot? <a href="#register">Create account</a>' : '<a href="#login">Back to sign in</a>'}</div>`;
  submit(async (data) => {
    const user = await api("auth/" + page, token ? { ...data, token } : data);
    if (signup) {
      sessions.postMessage("changed");
      if (user.email_configured && !user.verified) {
        try {
          await api("auth/send-otp", {});
          toast("6-digit verification code sent to " + user.email);
        } catch (err) {
          toast(err.message);
        }
        go("verify-otp");
        return;
      }
      go(sessionStorage.invitation ? "join" : "overview");
    } else if (login) {
      sessions.postMessage("changed");
      go(sessionStorage.invitation ? "join" : "overview");
    } else {
      toast(
        page === "forgot-password"
          ? "If registered, check your inbox."
          : "Account updated.",
      );
      go("login");
    }
  });
}
function submit(fn) {
  app.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector("button");
    btn.disabled = true;
    try {
      await fn(Object.fromEntries(new FormData(e.target)));
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
    }
  };
}
const pages = {
  overview: ["grid", "Overview", "Core", "Workspace summary and quick shortcuts"],
  inbox: ["inbox", "Unified inbox", "Core", "Website, WhatsApp and Instagram chats"],
  contacts: ["person-lines-fill", "Contacts", "Core", "Directory of people who chatted"],
  leads: ["funnel", "Leads & CRM", "Core", "Captured enquiries and sales pipeline"],
  unanswered: ["question-circle", "Unanswered", "Core", "Gaps in your knowledge base"],
  analytics: ["bar-chart", "Analytics", "Core", "Conversation, AI and lead performance"],
  notifications: ["bell", "Notifications", "Core", "Workspace alerts and preferences"],
  assistant: ["stars", "AI assistant", "AI & Channels", "Persona, tone, languages and sources"],
  playground: ["chat-square-text", "AI playground", "AI & Channels", "Test grounded answers before launch"],
  website: ["globe2", "Website widget", "AI & Channels", "Launcher design and embed snippet"],
  webchat: ["chat-left-dots", "Website chats", "AI & Channels", "Live website visitor threads"],
  channels: ["diagram-3", "Channels", "AI & Channels", "WhatsApp Business and Instagram setup"],
  knowledge: ["journal-text", "Knowledge base", "AI & Channels", "Documents, FAQs and website URLs"],
  businesses: ["buildings", "Businesses", "Workspace", "Switch or create client workspaces"],
  team: ["people", "Team", "Workspace", "Invite agents and manage access"],
  billing: ["credit-card", "Billing", "Workspace", "Subscription plan, quota and invoices"],
  support: ["life-preserver", "Support", "Workspace", "Contact ReplyPilot platform support"],
  settings: ["sliders", "Business settings", "Workspace", "Profile, hours and AI persona"],
  account: ["person-circle", "My account", "Workspace", "Profile, security and email status"],
};
function shell(page) {
  const existing = app.querySelector(".workspace");
  const switcher = existing?.querySelector("#switch");
  const canCreate = Boolean(bizQuota?.can_create);
  const sameOptions =
    switcher &&
    switcher.options.length === all.length + (canCreate ? 1 : 0) &&
    all.every((b, i) => switcher.options[i]?.value === b.id);
  const meta = pages[page] || ["plus-square", "New business", "Workspace", "Create a new business workspace"];
  const expectedTitle = meta[1];
  const expectedSub = meta[3];
  const setDrawer = (open) => {
    const aside = app.querySelector("aside");
    const backdrop = app.querySelector("#nav-backdrop");
    if (aside) aside.classList.toggle("open", open);
    if (backdrop) backdrop.classList.toggle("open", open);
  };
  if (
    existing &&
    sameOptions &&
    switcher.value === (biz?.id || "") &&
    existing.dataset.role === (biz?.role || "")
  ) {
    existing.querySelectorAll("aside a[href]").forEach((a) => {
      a.classList.toggle("active", a.getAttribute("href") === "#" + page);
    });
    setDrawer(false);
    const crumb = existing.querySelector(".topbar-crumb");
    if (crumb) crumb.textContent = `${biz?.name || "ReplyPilot"} / ${meta[2]}`;
    existing.querySelector(".topbar-titles h2").textContent = expectedTitle;
    existing.querySelector(".topbar-sub").textContent = expectedSub;
    const bizBadge = existing.querySelector("#topbar-biz");
    if (bizBadge) bizBadge.textContent = biz?.name || "No workspace";
    existing.querySelector('a[href="#account"].pill').textContent = me.name;
    const content = existing.querySelector(".content");
    content.classList.remove("mailroom");
    content.scrollTop = 0;
    window.scrollTo(0, 0);
    return existing.querySelector("#body");
  }
  const visibleItems = Object.entries(pages)
    .filter(([key]) => !["settings", "knowledge", "channels"].includes(key) || canEdit())
    .filter(
      ([key]) =>
        !["assistant", "playground", "website", "billing"].includes(key) ||
        biz?.role === "owner",
    );
  const groups = ["Core", "AI & Channels", "Workspace"];
  const navHtml = groups
    .map((group) => {
      const items = visibleItems.filter(([, v]) => v[2] === group);
      if (!items.length) return "";
      return `<div class="nav-group">${group}</div>` +
        items
          .map(
            ([key, [i, label]]) =>
              `<a class="${key === page ? "active" : ""}" href="#${key}" title="${esc(label)}">${icon(i)} <span>${label}</span></a>`,
          )
          .join("");
    })
    .join("");
  const collapsed = localStorage.getItem("rp_sidebar_collapsed") === "1";
  const initials = (me.name || "U")
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() || "")
    .join("");
  app.innerHTML = `<div class="workspace${collapsed ? " collapsed" : ""}" data-role="${esc(biz?.role || "")}">
    <div id="nav-backdrop" class="nav-backdrop" aria-hidden="true"></div>
    <aside aria-label="Workspace navigation">
      <div class="aside-head">
        ${brandLink("#overview")}
        <button type="button" class="collapse-btn" id="sidebar-collapse" aria-label="Toggle sidebar" title="Collapse or expand sidebar">${icon("layout-sidebar")}</button>
      </div>
      <select aria-label="Switch business" id="switch">${all.map((b) => `<option value="${b.id}" ${b.id === biz?.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}${bizQuota?.can_create ? '<option value="">+ New business</option>' : ""}</select>
      ${navHtml}
      <div class="aside-foot">
        <a class="aside-user" href="#account" title="${esc(me.name)}">
          <span class="aside-avatar">${esc(initials)}</span>
          <span class="aside-user-meta"><strong>${esc(me.name)}</strong><small>${esc(me.email)}</small></span>
        </a>
        <button id="logout" title="Sign out">${icon("box-arrow-left")} <span>Sign out</span></button>
      </div>
    </aside>
    <div class="content">
      <header class="topbar">
        <div class="topbar-left">
          <button class="mobile outline btn-sm" aria-label="Menu">${icon("list")}</button>
          <div class="topbar-titles">
            <div class="topbar-crumb">${esc(biz?.name || "ReplyPilot")} / ${esc(meta[2])}</div>
            <h2>${esc(expectedTitle)}</h2>
            <p class="topbar-sub">${esc(expectedSub)}</p>
          </div>
        </div>
        <div class="topbar-right">
          <div class="topbar-search">
            ${icon("search")}
            <input id="global-jump" type="search" placeholder="Jump to page… (/)" aria-label="Jump to page" autocomplete="off">
            <div id="global-jump-list" class="topbar-jump-list" hidden></div>
          </div>
          <a class="icon-btn" href="#notifications" aria-label="Notifications" title="Notifications">${icon("bell")}</a>
          <a class="icon-btn" href="#support" aria-label="Help & support" title="Help & support">${icon("life-preserver")}</a>
          ${biz ? `<span class="pill neutral" id="topbar-biz">${esc(biz.name)}</span>` : ""}
          <a href="#account" class="pill">${esc(me.name)}</a>
        </div>
      </header>
      <div id="body"></div>
    </div>
  </div>`;
  app.querySelector("#sidebar-collapse").onclick = () => {
    const ws = app.querySelector(".workspace");
    const next = !ws.classList.contains("collapsed");
    ws.classList.toggle("collapsed", next);
    localStorage.setItem("rp_sidebar_collapsed", next ? "1" : "0");
  };
  const jumpInput = app.querySelector("#global-jump");
  const jumpList = app.querySelector("#global-jump-list");
  if (jumpInput && jumpList) {
    const renderJump = (q) => {
      const term = q.trim().toLowerCase();
      const hits = visibleItems
        .filter(([, [, lbl, grp]]) => !term || lbl.toLowerCase().includes(term) || grp.toLowerCase().includes(term))
        .slice(0, 7);
      if (!hits.length) {
        jumpList.hidden = true;
        return;
      }
      jumpList.innerHTML = hits
        .map(([k, [ico, lbl]]) => `<a href="#${k}">${icon(ico)} <span>${esc(lbl)}</span></a>`)
        .join("");
      jumpList.hidden = false;
    };
    jumpInput.onfocus = () => renderJump(jumpInput.value);
    jumpInput.oninput = () => renderJump(jumpInput.value);
    jumpInput.onblur = () => setTimeout(() => (jumpList.hidden = true), 160);
    jumpInput.onkeydown = (e) => {
      if (e.key === "Enter") {
        const first = jumpList.querySelector("a");
        if (first) {
          e.preventDefault();
          location.hash = first.getAttribute("href");
          jumpList.hidden = true;
          jumpInput.blur();
        }
      } else if (e.key === "Escape") {
        jumpList.hidden = true;
        jumpInput.blur();
      }
    };
  }
  app.querySelector(".mobile").onclick = () => {
    const isOpen = app.querySelector("aside").classList.contains("open");
    setDrawer(!isOpen);
  };
  app.querySelector("#nav-backdrop").onclick = () => setDrawer(false);
  app.querySelector("#logout").onclick = async () => {
    setDrawer(false);
    await api("auth/logout", {});
    sessions.postMessage("changed");
    go("login");
  };
  app.querySelector("#switch").onchange = (e) => {
    setDrawer(false);
    choose(e.target.value);
  };
  return app.querySelector("#body");
}
function choose(id) {
  if (id) localStorage.setItem(selectedKey(), id);
  go(id ? "overview" : "new");
}
function profile(body, b) {
  const id = b?.id;
  body.innerHTML = `<section class="panel"><form id="biz-form"><div class="fields">${Object.entries(
    {
      name: "Business name",
      industry: "Industry",
      website: "Website URL",
      logo: "Logo URL",
      contact: "Contact details",
      address: "Address",
      hours: "Operating hours",
      timezone: "Time zone",
      languages: "Support languages",
      description: "Description",
    },
  )
    .map(([k, label]) =>
      field(
        k,
        label,
        ["website", "logo"].includes(k) ? "url" : "text",
        b?.[k] ??
          ({ timezone: "Asia/Kolkata", languages: "English, Tamil" }[k] || ""),
        k === "name",
      ),
    )
    .join(
      "",
    )}</div>${button(id ? "Save changes" : "Create business")}</form></section>${id && b?.role === "owner" ? '<section class="panel mt-4" id="persona-section"><h3>AI Identity &amp; Persona</h3><p>Loading persona settings…</p></section>' : ""}${b?.role === "owner" ? '<button id="delete" class="mt-4 danger">Delete business</button>' : ""}`;
  submit(async (data) => {
    for (const k of ["website", "logo"]) if (!data[k]) data[k] = null;
    const result = await api(
      "businesses" + (id ? "/" + id : ""),
      data,
      id ? "PUT" : "POST",
    );
    toast("Business saved");
    choose(result.id);
  });
  if (id && b?.role === "owner") {
    const pBox = body.querySelector("#persona-section");
    api("ai/assistant?business_id=" + encodeURIComponent(id))
      .then((prefs) => {
        if (!pBox.isConnected) return;
        const opt = (val, label, cur) =>
          `<option value="${esc(val)}" ${cur === val ? "selected" : ""}>${esc(label)}</option>`;
        const tones = ["Professional", "Friendly", "Casual", "Formal"];
        pBox.innerHTML = `<div class="spread mb-2"><h3>AI Identity &amp; Persona</h3><a href="#playground">Test in playground →</a></div>
<p>Optional — automatic mode infers identity and perspective from your business profile and knowledge base.</p>
<form id="persona-form"><div class="fields">
  ${field("name", "AI assistant name", "text", prefs.name || "Assistant", true)}
  <label>Identity type<select name="identity_type">${[
    ["auto", "Automatic (infer from business & KB)"],
    ["personal_portfolio", "Personal portfolio (I / me / my)"],
    ["ecommerce_store", "E-commerce store (We / our store)"],
    ["restaurant", "Restaurant (We / our menu)"],
    ["educational_institution", "Educational institution (We / our courses)"],
    ["software_company", "Software company (We / our platform)"],
    ["healthcare_institution", "Healthcare institution (We / our clinic)"],
    ["general_business", "General business (We / us / our)"],
  ]
    .map(([v, l]) => opt(v, l, prefs.identity_type || "auto"))
    .join("")}</select></label>
  ${field("entity_name", "Person or business name (optional)", "text", prefs.entity_name || "", false)}
  <label>Speaking perspective<select name="speaking_perspective">${[
    ["auto", "Automatic (based on identity)"],
    ["first_person", "First person (I / We)"],
    ["third_person", "Third person"],
  ]
    .map(([v, l]) => opt(v, l, prefs.speaking_perspective || "auto"))
    .join("")}</select></label>
  <label>Tone<select name="tone">${(tones.includes(prefs.tone) ? tones : [prefs.tone, ...tones])
    .map((t) => opt(t, t, prefs.tone || "Professional"))
    .join("")}</select></label>
  <label>Default response language<select name="default_language">${[
    ["auto", "Automatic (match customer language)"],
    ["English", "English"],
    ["Tamil", "Tamil"],
  ]
    .map(([v, l]) => opt(v, l, prefs.default_language || "auto"))
    .join("")}</select></label>
</div>
<label class="mt-2">Custom persona instructions<textarea name="instructions" rows="2" maxlength="1200">${esc(prefs.instructions || "")}</textarea></label>
<button class="action mt-2">Save AI persona</button></form>`;
        pBox.querySelector("#persona-form").onsubmit = async (e) => {
          e.preventDefault();
          const fd = Object.fromEntries(new FormData(e.target));
          await api(
            "ai/assistant?business_id=" + encodeURIComponent(id),
            { ...prefs, ...fd },
            "PUT",
          );
          toast("AI identity & persona saved.");
        };
      })
      .catch(() => {
        if (pBox.isConnected) pBox.remove();
      });
  }
  if (b?.role === "owner")
    body.querySelector("#delete").onclick = async () => {
      if (confirm("Delete this business for all members?")) {
        await api("businesses/" + id, undefined, "DELETE");
        go("businesses");
      }
    };
}
async function dashboard(page, version, subroute = "") {
  const existingAside = app.querySelector(".workspace aside");
  if (!existingAside) {
    app.innerHTML =
      '<div class="center placeholder-glow" role="status">Loading workspace…<div class="placeholder col-12"></div></div>';
  } else {
    const curBody = app.querySelector("#body");
    if (curBody) {
      curBody.innerHTML =
        '<div class="placeholder-glow" role="status">Loading…<div class="placeholder col-12"></div></div>';
    }
    const content = app.querySelector(".content");
    if (content) content.classList.remove("mailroom");
  }
  const [user, businesses, q] = await Promise.all([
    api("auth/me"),
    api("businesses"),
    api("businesses/quota").catch(() => null),
  ]);
  if (version !== revision) return;
  me = user;
  all = businesses;
  bizQuota = q || {
    owned_businesses: all.length,
    business_limit: 1,
    can_create: all.length === 0,
    plan_name: "Free",
  };
  biz = all.find((b) => b.id === localStorage.getItem(selectedKey())) || all[0];
  if (["knowledge", "settings", "channels"].includes(page) && !canEdit()) {
    go("overview");
    return;
  }
  if (
    ["assistant", "playground", "website", "billing"].includes(page) &&
    biz?.role !== "owner"
  ) {
    go("overview");
    return;
  }
  const body = shell(page);
  if (biz && ["inbox", "contacts"].includes(page))
    return inbox({ body, biz, api, esc, field, toast, page, me, icon });
  if (biz && page === "channels")
    return channelsPage({ body, biz, api, esc, field, toast, icon });
  if (biz && ["leads", "unanswered"].includes(page))
    return crmPage({ body, biz, api, esc, field, toast, page, icon });
  if (biz && page === "analytics")
    return analyticsPage({ body, biz, api, esc });
  if (biz && page === "notifications")
    return notificationsPage({ body, biz, api, esc, toast });
  if (biz && page === "billing")
    return billingPage({ body, biz, api, esc, toast });
  if (biz && page === "support") {
    const loadTickets = async () => {
      const tickets = await api("support/tickets?business_id=" + biz.id);
      body.innerHTML = `<section class="panel"><h3>Submit a support ticket</h3><p>Need help with billing, channels, or platform setup? Reach our platform team.</p>
        <form id="tkt-form"><div class="fields">${field("subject", "Subject")}<label>Priority<select name="priority"><option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option><option value="low">Low</option></select></label></div><label>Message<textarea name="message" rows="3" required maxlength="3000"></textarea></label><button class="action mt-1">Submit ticket</button></form></section>
        <section class="panel mt-4"><div class="spread mb-2"><h3>Your tickets</h3><span class="pill neutral">${tickets.length} total</span></div>${tickets.map((t) => `<article class="uq-card mt-3">
          <div class="uq-header"><strong>${esc(t.subject)}</strong><div class="lineup"><span class="pill neutral">${esc(t.priority)}</span><span class="pill ${t.status === "resolved" ? "ok" : "warn"}">${esc(t.status)}</span></div></div>
          <div class="mt-2">${(t.messages && t.messages.length ? t.messages : [{ sender_type: "customer", sender_name: "You", body: t.message, created_at: t.created_at }]).map((m) => `<div class="rowline"><strong>${esc(m.sender_type === "admin" ? "ReplyPilot Support" : m.sender_name || "You")}</strong> <small>· ${esc(m.created_at?.slice(0, 16).replace("T", " "))}</small><div class="mt-1">${esc(m.body)}</div></div>`).join("")}</div>
          <form class="tkt-reply lineup mt-3" data-id="${t.id}"><input name="message" style="flex:1 1 220px" placeholder="Write a follow-up reply..." required maxlength="3000" /><button class="outline btn-sm" type="submit">Send reply</button></form>
        </article>`).join("") || '<div class="empty-state mt-3">No support tickets submitted yet.</div>'}</section>`;
      body.querySelector("#tkt-form").onsubmit = async (e) => {
        e.preventDefault();
        await api("support/tickets", { ...Object.fromEntries(new FormData(e.target)), business_id: biz.id });
        toast("Support ticket submitted.");
        loadTickets();
      };
      body.querySelectorAll(".tkt-reply").forEach((form) => {
        form.onsubmit = async (e) => {
          e.preventDefault();
          const msg = form.querySelector('input[name="message"]').value;
          await api(`support/tickets/${form.dataset.id}/reply`, { message: msg });
          toast("Reply sent.");
          loadTickets();
        };
      });
    };
    return loadTickets();
  }
  if (biz && ["website", "webchat"].includes(page))
    return websitePage({ body, biz, api, esc, field, toast, page });
  if (["assistant", "playground"].includes(page))
    return assistantPage({ body, biz, api, esc, field, toast, page });
  if (page === "knowledge")
    return knowledgePage({ body, biz, api, esc, field, toast });
  if (page === "account") {
    body.innerHTML = `<section class="panel">
      <h3>${esc(me.name)}</h3>
      <p>${esc(me.email)}</p>
      <p>${me.verified ? "Email verified" : me.email_configured ? '<button class="outline" id="verify-email">Verify email with 6-digit OTP</button>' : "Email verification unavailable until SMTP is configured."}</p>
      <form id="acct-edit" class="mt-3">${field("name", "Full name", "text", me.name)}<button class="action mt-2">Update profile</button></form>
      <div class="lineup mt-4">
        <button class="outline" id="acct-deactivate">Deactivate account</button>
        <button class="danger" id="acct-delete">Delete account</button>
      </div>
    </section>`;
    const vbtn = body.querySelector("#verify-email");
    if (vbtn)
      vbtn.onclick = async () => {
        await api("auth/send-otp", {});
        toast("6-digit verification code sent to " + me.email);
        go("verify-otp");
      };
    body.querySelector("#acct-edit").onsubmit = async (e) => {
      e.preventDefault();
      await api("auth/me", { name: e.target.elements.name.value }, "PUT");
      toast("Profile updated.");
      render();
    };
    body.querySelector("#acct-deactivate").onclick = async () => {
      if (!confirm("Deactivate your account and sign out?")) return;
      await api("auth/deactivate", {});
      go("login");
    };
    body.querySelector("#acct-delete").onclick = async () => {
      if (!confirm("Permanently delete your account?")) return;
      await api("auth/me", undefined, "DELETE");
      go("login");
    };
    return;
  }
  if (page === "businesses") {
    const canCreate = Boolean(bizQuota?.can_create);
    const limitNote = bizQuota
      ? `Using ${bizQuota.owned_businesses} of ${bizQuota.business_limit} business(es) on ${esc(bizQuota.plan_name)} plan.`
      : "Select a business workspace or create a new one.";
    const actionHtml = canCreate
      ? '<a class="action" href="#new">+ New business</a>'
      : '<a class="outline btn-sm" href="#billing">Upgrade plan to add business →</a>';
    body.innerHTML = `<section class="panel"><div class="spread mb-3"><div><h3>Your workspaces</h3><p class="m-0">${limitNote}</p></div>${actionHtml}</div>${all.map((b) => `<div class="spread rowline"><div><strong>${esc(b.name)}</strong><div><small>${esc(roles[b.role] || b.role)}</small></div></div><button class="outline btn-sm" data-id="${b.id}">Open workspace →</button></div>`).join("") || '<div class="empty-state">No workspaces yet.</div>'}</section>`;
    body
      .querySelectorAll("button")
      .forEach((el) => (el.onclick = () => choose(el.dataset.id)));
    return;
  }
  if (page === "settings" && biz)
    return settingsPage({
      body,
      biz,
      me,
      api,
      esc,
      toast,
      icon,
      choose,
      refreshWorkspace: (updated) => {
        biz = updated;
        all = all.map((b) => (b.id === updated.id ? updated : b));
        const optEl = app.querySelector(`#switch option[value="${updated.id}"]`);
        if (optEl) optEl.textContent = updated.name;
        const badge = app.querySelector("#topbar-biz");
        if (badge) badge.textContent = updated.name;
      },
    });
  if (page === "new") {
    if (!bizQuota?.can_create) {
      body.innerHTML = `<section class="panel banner"><h2>Upgrade your subscription plan</h2><p>You are currently using <strong>${esc(bizQuota?.owned_businesses ?? all.length)}</strong> of <strong>${esc(bizQuota?.business_limit ?? 1)}</strong> allowed business(es) on the <strong>${esc(bizQuota?.plan_name || "Free")}</strong> plan. Upgrade to Growth (3 businesses), Business (6 businesses), or Agency (10 businesses) to add more workspaces.</p><a class="action" href="#billing">View plans &amp; upgrade →</a></section>`;
      return;
    }
    return profile(body, null);
  }
  if (!biz) {
    body.innerHTML =
      '<section class="panel banner"><h2>Welcome to ReplyPilot</h2><p>Set up your first workspace to get started.</p><a class="outline" href="#new">Create business →</a></section>';
    return;
  }
  const members = await api("businesses/" + biz.id + "/members");
  const team = `<article class="panel"><div class="spread mb-2"><h3 class="m-0">Team members</h3><span class="pill neutral">${members.length}</span></div>${members.map((m) => `<div class="spread rowline"><div><strong>${esc(m.name)}</strong><br><small>${esc(m.email)}</small></div>${statusPill(roles[m.role] || m.role)}</div>`).join("")}</article>`;
  if (page === "team") {
    body.innerHTML = team;
    if(biz.role==="owner"){
      body.insertAdjacentHTML("beforeend",`<form class="panel mt-4"><h3>Invite a support agent</h3><p>Share the one-time link privately. It expires after 24 hours and works only for the specified account.</p>${field("email","Agent email","email")}${button("Create invitation link")}<div id="link"></div></form>`)
      submit(async data=>{
        const r=await api("team/invite?business_id="+biz.id,data)
        body.querySelector("#link").innerHTML=field("invite","Invitation link","text",location.origin+"/#join/"+r.token,false)
        const input=body.querySelector("[name=invite]");input.readOnly=true;input.select()
      })
      body.querySelectorAll(".rowline").forEach((row,i)=>{
        if(members[i].role!=="agent")return
        const remove=document.createElement("button");remove.className="danger btn-sm";remove.textContent="Remove"
        remove.onclick=async()=>{if(confirm("Remove this agent from the business?")){await api("team/agents/"+members[i].id+"?business_id="+biz.id,undefined,"DELETE");render()}}
        row.append(remove)
      })
    }
    return;
  }

  const ov = await api(`analytics/overview?business_id=${encodeURIComponent(biz.id)}&range=30d`).catch(() => null);
  const ch = await api(`analytics/channels?business_id=${encodeURIComponent(biz.id)}&range=30d`).catch(() => null);
  const recentConvos = await api(`conversations?business_id=${encodeURIComponent(biz.id)}`).catch(() => []);

  const channelEntries = ch?.channels
    ? Object.entries(ch.channels)
    : [["website", ov?.total_conversations || 0], ["whatsapp", 0], ["instagram", 0]];
  const totalCh = Math.max(1, channelEntries.reduce((s, [, v]) => s + Number(v || 0), 0));
  const convList = Array.isArray(recentConvos) ? recentConvos.slice(0, 5) : (recentConvos?.items || []).slice(0, 5);

  body.innerHTML = `<div class="panel banner">
    <div class="spread">
      <div>
        <span class="pill mb-2" style="background:rgba(255,255,255,0.12);color:#e0e7ff;border-color:rgba(255,255,255,0.2)">${esc(biz.name)} · ${esc(roles[biz.role] || biz.role)}</span>
        <h2 class="mb-1">Welcome, ${esc(me.name.split(" ")[0])}</h2>
        <p class="m-0">Monitor live conversations, AI resolution performance, and lead capture across your workspace.</p>
      </div>
      <div class="lineup">
        <a class="action" href="#inbox">${icon("inbox")} Open inbox</a>
        ${biz.role === "owner" ? `<a class="outline" href="#playground">${icon("stars")} Test AI</a>` : ""}
        ${canEdit() ? `<a class="outline" href="#settings">${icon("sliders")} Business settings →</a>` : ""}
      </div>
    </div>
  </div>
  <div class="kpi-grid">${[
    kpiCard({ label: "Total conversations (30d)", value: ov ? ov.total_conversations : convList.length, hint: ov ? `${ov.active_conversations} active` : "Workspace threads", icon: "chat-dots", href: "#inbox" }),
    kpiCard({ label: "AI responses", value: ov ? ov.ai_responses : 0, hint: "Automated grounded replies", icon: "stars", tone: "cyan", href: "#analytics" }),
    kpiCard({ label: "Human responses", value: ov ? ov.human_responses : 0, hint: "Team agent replies", icon: "person-check", tone: "ok", href: "#inbox" }),
    kpiCard({ label: "Avg response time", value: ov && ov.avg_response_seconds !== null ? `${ov.avg_response_seconds}s` : "—", hint: "First & follow-up replies", icon: "lightning-charge", href: "#analytics" }),
    kpiCard({ label: "Leads generated", value: ov ? ov.total_leads : 0, hint: ov ? `${ov.converted_leads} converted` : "Captured enquiries", icon: "funnel", tone: "ok", href: "#leads" }),
    kpiCard({ label: "Open unanswered", value: ov ? ov.open_unanswered : 0, hint: "Knowledge base gaps", icon: "question-circle", tone: "warn", href: "#unanswered" }),
  ].join("")}</div>
  <div class="overview-split">
    <section class="panel">
      <div class="spread mb-3">
        <div><h3 class="m-0">Channel performance</h3><p class="m-0 small">Conversation share over the last 30 days</p></div>
        <a class="outline btn-sm" href="#analytics">Full analytics →</a>
      </div>
      ${channelEntries.map(([name, count]) => {
        const pct = Math.round((Number(count || 0) / totalCh) * 100);
        return `<div class="mb-3">
          <div class="spread mb-1"><strong style="text-transform:capitalize">${esc(name)}</strong><small><strong>${esc(count)}</strong> (${pct}%)</small></div>
          <div class="progress" style="height:8px;background:var(--surface-2);border-radius:999px"><div style="width:${pct}%;background:var(--purple);border-radius:999px"></div></div>
        </div>`;
      }).join("")}
      <div class="spread pt-2 border-top mt-3">
        <small>${all.length} workspace${all.length === 1 ? "" : "s"} · ${esc(biz.languages || "English, Tamil")}</small>
        ${canEdit() ? '<a href="#channels"><small>Manage channels →</small></a>' : ""}
      </div>
    </section>
    <div style="display:grid;gap:18px;align-content:start">
      <section class="panel">
        <div class="spread mb-2"><h3 class="m-0">Recent conversations</h3><a class="outline btn-sm" href="#inbox">View all</a></div>
        ${convList.length
          ? convList.map((c) => `<a class="rowline spread text-dark" href="#inbox/${esc(c.id)}">
              <div style="min-width:0"><strong style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.contact || "Visitor")}</strong><small>${esc(c.channel)} · ${c.updated ? new Date(c.updated).toLocaleString() : ""}</small></div>
              ${statusPill(c.handoff ? "Human" : c.closed ? "Closed" : "Active")}
            </a>`).join("")
          : emptyState({ icon: "chat-square", title: "No conversations yet", body: "Visitor messages from Website, WhatsApp, or Instagram will appear here." })}
      </section>
      ${team}
    </div>
  </div>`;
}
async function render() {
  const version = ++revision;
  const [page, token] = location.hash.slice(1).split("/");
  try {
    if(page==="verify-otp"){
      const user=await api("auth/me")
      if(user.verified){go(sessionStorage.invitation?"join":"overview");return}
      app.innerHTML=`<div class="center">${brand}<section class="panel"><h2>Verify your email</h2><p>Enter the 6-digit verification code sent to <strong>${esc(user.email)}</strong>.</p>
<form id="otp-form"><label>6-digit OTP<input type="text" name="otp" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="123456" required></label>
<button class="action w-100">Verify &amp; continue</button></form>
<div class="spread mt-3"><button type="button" class="outline" id="resend-otp">Resend OTP</button><button type="button" class="outline" id="otp-logout">Use another account</button></div></section></div>`
      submit(async(data)=>{
        await api("auth/verify-otp",{otp:data.otp.trim()})
        toast("Email verified.")
        sessions.postMessage("changed")
        go(sessionStorage.invitation?"join":"overview")
      })
      app.querySelector("#resend-otp").onclick=async()=>{
        const btn=app.querySelector("#resend-otp");btn.disabled=true
        try{await api("auth/send-otp",{});toast("New OTP sent to "+user.email)}catch(err){toast(err.message)}finally{btn.disabled=false}
      }
      app.querySelector("#otp-logout").onclick=async()=>{await api("auth/logout",{});go("login")}
    }
    else if(page==="join"){
      if(token)sessionStorage.invitation=token
      if(!sessionStorage.invitation)return go("login")
      const user=await api("auth/me")
      app.innerHTML=`<div class="center">${brand}<section class="panel"><h2>Join the support team</h2><p>Accept this invitation as ${esc(user.email)}.</p><button class="action">Accept invitation</button> <button class="outline">Cancel</button></section></div>`
      app.querySelector(".action").onclick=async()=>{const result=await api("team/accept",{token:sessionStorage.invitation});delete sessionStorage.invitation;localStorage.setItem("business:"+result.user_id,result.business_id);go("inbox")}
      app.querySelector(".outline").onclick=()=>{delete sessionStorage.invitation;go("overview")}
    }
    else if (Object.hasOwn(titles, page)) account(page, token);
    else if (Object.hasOwn(pages, page) || page === "new")
      await dashboard(page, version, token);
    else await renderPublic({ app, page: publicRoutes.has(page) ? page : "home", brand, icon, esc, field, api, toast });
  } catch (e) {
    if (version !== revision) return;
    app.innerHTML =
      '<div class="center"><h2>Workspace unavailable</h2><p></p><button class="action">Try again</button> <a href="#login">Sign in</a></div>';
    app.querySelector("p").textContent = e.message;
    app.querySelector("button").onclick = render;
  }
}
window.onunhandledrejection = (e) => toast(e.reason.message);
window.onhashchange = render;
render();
