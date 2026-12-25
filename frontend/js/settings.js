const DAYS = [
  ["mon", "Monday"],
  ["tue", "Tuesday"],
  ["wed", "Wednesday"],
  ["thu", "Thursday"],
  ["fri", "Friday"],
  ["sat", "Saturday"],
  ["sun", "Sunday"],
];

const TIMEZONES = [
  "Asia/Kolkata",
  "UTC",
  "America/New_York",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Dubai",
  "Asia/Singapore",
  "Australia/Sydney",
];

const INDUSTRIES = [
  "",
  "Personal Portfolio",
  "E-commerce Store",
  "Restaurant & Hospitality",
  "Educational Institution",
  "Software & SaaS",
  "Healthcare & Clinic",
  "Retail & Services",
  "Agency & Consulting",
];

const COUNTRIES = ["India", "United States", "United Kingdom", "United Arab Emirates", "Singapore", "Canada", "Australia", "Germany", "Other"];
const CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "AUD", "CAD"];

const NOTIF_ITEMS = [
  ["new_conversation", "New customer conversations", "Alert when a customer starts a new website, WhatsApp, or Instagram thread."],
  ["unanswered_question", "Unanswered AI questions", "Alert when AI cannot verify an answer from your Knowledge Base."],
  ["handoff_requested", "Human support requests", "Alert when a visitor requests a human agent or escalation."],
  ["new_lead", "New leads", "Alert when contact/lead details are captured from chat or manually."],
  ["agent_reply", "Agent replies", "Alert when team members send replies inside shared conversations."],
  ["system_alerts", "System alerts", "Channel disconnections, failed deliveries, knowledge indexing, and quota alerts."],
];

const TABS = [
  ["general", "building", "General"],
  ["ai", "stars", "AI Personality"],
  ["hours", "clock", "Business Hours"],
  ["branding", "palette", "Branding & Appearance"],
  ["notifications", "bell", "Notifications"],
  ["privacy", "shield-check", "Privacy & Preferences"],
];

export async function settingsPage({
  body,
  biz,
  me,
  api,
  esc,
  toast,
  icon,
  choose,
  refreshWorkspace,
}) {
  const isOwner = biz.role === "owner";
  const canEdit = ["owner", "admin"].includes(biz.role);
  let activeTab = "general";
  let dirty = false;

  const skel = `<div class="settings-shell">
    <div class="settings-nav">${TABS.map(() => '<div class="skel-box my-1" style="height:36px"></div>').join("")}</div>
    <div class="panel"><div class="skel-box mb-3" style="width:45%;height:24px"></div><div class="skel-box mb-2"></div><div class="skel-box mb-2" style="width:80%"></div><div class="skel-box" style="height:120px"></div></div>
  </div>`;
  body.innerHTML = skel;

  let currentBiz = await api("businesses/" + encodeURIComponent(biz.id));
  let currentAi = isOwner
    ? await api("ai/assistant?business_id=" + encodeURIComponent(biz.id)).catch(() => null)
    : null;
  let currentWidget = isOwner
    ? await api("channels/website?business_id=" + encodeURIComponent(biz.id)).catch(() => null)
    : null;
  let currentNotifs = await api("notifications/preferences").catch(() => null);

  const opt = (val, label, cur) =>
    `<option value="${esc(val)}" ${cur === val ? "selected" : ""}>${esc(label)}</option>`;

  function buildPayloadFromBiz(overrides = {}) {
    return {
      name: currentBiz.name,
      industry: currentBiz.industry || "",
      website: currentBiz.website || null,
      logo: currentBiz.logo || null,
      avatar: currentBiz.avatar || null,
      description: currentBiz.description || "",
      address: currentBiz.address || "",
      contact: currentBiz.contact || "",
      contact_email: currentBiz.contact_email || "",
      contact_phone: currentBiz.contact_phone || "",
      country: currentBiz.country || "India",
      currency: currentBiz.currency || "INR",
      hours: currentBiz.hours || "",
      timezone: currentBiz.timezone || "Asia/Kolkata",
      languages: currentBiz.languages || "English, Tamil",
      primary_color: currentBiz.primary_color || "#6c63ff",
      secondary_color: currentBiz.secondary_color || "#06b6d4",
      weekly_hours: currentBiz.weekly_hours || undefined,
      holidays: currentBiz.holidays || [],
      privacy_settings: currentBiz.privacy_settings || undefined,
      ...overrides,
    };
  }

  async function uploadAsset(kind, file) {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(
      `/api/v1/businesses/${encodeURIComponent(biz.id)}/media/${kind}`,
      {
        method: "POST",
        headers: { "X-ReplyPilot": "1" },
        body: fd,
      },
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Upload failed.");
    return data.url;
  }

  async function removeAsset(kind) {
    await api(`businesses/${encodeURIComponent(biz.id)}/media/${kind}`, undefined, "DELETE");
  }

  function renderDangerZone() {
    if (!isOwner) return "";
    return `<section class="danger-zone">
      <div>
        <h4 class="m-0 text-danger">Delete business workspace</h4>
        <p class="m-0 small">Soft-deletes <strong>${esc(currentBiz.name)}</strong> for all team members and disables connected channels.</p>
      </div>
      <button type="button" id="delete" class="danger">Delete business</button>
    </section>
    <dialog id="del-dialog">
      <h3 class="mb-2">Confirm business deletion</h3>
      <p>This will archive <strong>${esc(currentBiz.name)}</strong> and block workspace access for all members. Type <strong>${esc(currentBiz.name)}</strong> to confirm.</p>
      <label>Business name confirmation<input id="del-confirm-input" autocomplete="off" placeholder="${esc(currentBiz.name)}"></label>
      <div class="lineup justify-content-end mt-3">
        <button type="button" class="outline" id="del-cancel">Cancel</button>
        <button type="button" class="danger" id="del-confirm-btn" disabled>Permanently delete</button>
      </div>
    </dialog>`;
  }

  function setDirty(on) {
    dirty = on;
    const badge = body.querySelector("#dirty-badge");
    if (badge) {
      badge.className = `pill ${on ? "warn" : "ok"}`;
      badge.textContent = on ? "Unsaved changes" : "Saved";
    }
  }

  function bindDirty(form) {
    if (!form) return;
    form.addEventListener("input", () => setDirty(true));
    form.addEventListener("change", () => setDirty(true));
  }

  function draw() {
    const tabMeta = TABS.find(([k]) => k === activeTab) || TABS[0];
    body.innerHTML = `<div class="settings-shell">
      <nav class="settings-nav" role="tablist" aria-label="Business settings sections">
        ${TABS.map(
          ([k, ico, label]) =>
            `<button type="button" role="tab" class="settings-tab" data-tab="${k}" aria-selected="${k === activeTab}">${icon(ico)} <span>${esc(label)}</span></button>`,
        ).join("")}
      </nav>
      <div class="settings-main">
        <section class="panel" id="settings-card">
          <div class="settings-bar">
            <div>
              <h3 class="m-0">${esc(tabMeta[2])}</h3>
              <p class="m-0 small" id="sec-desc"></p>
            </div>
            <span id="dirty-badge" class="pill ${dirty ? "warn" : "ok"}">${dirty ? "Unsaved changes" : "Saved"}</span>
          </div>
          <div id="sec-content"></div>
        </section>
        ${renderDangerZone()}
      </div>
    </div>`;

    const tabButtons = body.querySelectorAll(".settings-tab");
    tabButtons.forEach((btn, idx) => {
      btn.onclick = () => {
        if (btn.dataset.tab === activeTab) return;
        if (dirty && !confirm("You have unsaved changes on this tab. Discard them and switch sections?"))
          return;
        dirty = false;
        activeTab = btn.dataset.tab;
        draw();
      };
      btn.onkeydown = (e) => {
        if (["ArrowRight", "ArrowDown"].includes(e.key)) {
          e.preventDefault();
          tabButtons[(idx + 1) % tabButtons.length].focus();
        } else if (["ArrowLeft", "ArrowUp"].includes(e.key)) {
          e.preventDefault();
          tabButtons[(idx - 1 + tabButtons.length) % tabButtons.length].focus();
        }
      };
    });

    // Danger zone wiring (available for owners on every tab so #delete is always accessible)
    const delBtn = body.querySelector("#delete");
    const delDialog = body.querySelector("#del-dialog");
    if (delBtn && delDialog) {
      const delInput = delDialog.querySelector("#del-confirm-input");
      const delOk = delDialog.querySelector("#del-confirm-btn");
      delBtn.onclick = () => {
        delInput.value = "";
        delOk.disabled = true;
        delDialog.showModal();
        delInput.focus();
      };
      delInput.oninput = () => {
        delOk.disabled = delInput.value.trim() !== currentBiz.name;
      };
      delDialog.querySelector("#del-cancel").onclick = () => delDialog.close();
      delOk.onclick = async () => {
        delOk.disabled = true;
        await api("businesses/" + encodeURIComponent(biz.id), undefined, "DELETE");
        delDialog.close();
        toast("Business deleted.");
        location.hash = "businesses";
      };
    }

    const box = body.querySelector("#sec-content");
    const desc = body.querySelector("#sec-desc");
    if (activeTab === "general") renderGeneral(box, desc);
    else if (activeTab === "ai") renderAi(box, desc);
    else if (activeTab === "hours") renderHours(box, desc);
    else if (activeTab === "branding") renderBranding(box, desc);
    else if (activeTab === "notifications") renderNotifications(box, desc);
    else renderPrivacy(box, desc);
  }

  function renderGeneral(box, desc) {
    desc.textContent = "Company identity, public website, contact details, currency, and timezone.";
    const tzList = TIMEZONES.includes(currentBiz.timezone)
      ? TIMEZONES
      : [currentBiz.timezone, ...TIMEZONES];
    const indKnown = INDUSTRIES.includes(currentBiz.industry);
    box.innerHTML = `<div class="media-box">
      <div class="media-thumb" id="logo-preview">${currentBiz.logo ? `<img src="${esc(currentBiz.logo)}" alt="Business logo">` : icon("building")}</div>
      <div style="flex:1 1 220px;min-width:0">
        <strong>Business logo</strong>
        <p class="m-0 small">PNG, JPEG, or WebP up to 1 MB. Shown across workspace branding and widget headers.</p>
        <div class="lineup mt-2">
          <label class="outline btn-sm m-0" style="cursor:pointer">${icon("upload")} Upload logo<input type="file" id="logo-file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" hidden></label>
          ${currentBiz.logo ? '<button type="button" class="danger btn-sm" id="logo-rm">Remove</button>' : ""}
        </div>
      </div>
    </div>
    <form id="gen-form" novalidate>
      <div class="fields">
        <label>Business name *<input name="name" required maxlength="120" value="${esc(currentBiz.name)}"></label>
        <label>Industry<select name="industry_select">${INDUSTRIES.map((i) => opt(i, i || "Select industry…", indKnown ? currentBiz.industry : "_custom")).join("")}${opt("_custom", "Other (specify below)", indKnown ? "" : "_custom")}</select></label>
        <label id="ind-custom-wrap" ${indKnown ? "hidden" : ""}>Custom industry<input name="industry_custom" maxlength="120" value="${esc(indKnown ? "" : currentBiz.industry)}"></label>
        <label>Website URL<input name="website" type="url" maxlength="300" placeholder="https://example.com" value="${esc(currentBiz.website || "")}"></label>
        <label>Contact email<input name="contact_email" type="email" maxlength="254" placeholder="support@example.com" value="${esc(currentBiz.contact_email || "")}"></label>
        <label>Contact phone<input name="contact_phone" type="tel" maxlength="40" placeholder="+91 98765 43210" value="${esc(currentBiz.contact_phone || "")}"></label>
        <label>Country<select name="country">${(COUNTRIES.includes(currentBiz.country) ? COUNTRIES : [currentBiz.country, ...COUNTRIES]).map((c) => opt(c, c, currentBiz.country || "India")).join("")}</select></label>
        <label>Currency<select name="currency">${CURRENCIES.map((c) => opt(c, c, currentBiz.currency || "INR")).join("")}</select></label>
        <label>Timezone<select name="timezone">${tzList.map((z) => opt(z, z, currentBiz.timezone || "Asia/Kolkata")).join("")}</select></label>
        <label>Business address<input name="address" maxlength="400" value="${esc(currentBiz.address || "")}"></label>
      </div>
      <label class="mt-2">Business description<textarea name="description" rows="3" maxlength="900" placeholder="Briefly describe what your business or portfolio represents…">${esc(currentBiz.description || "")}</textarea></label>
      <div id="gen-err" class="danger small mt-1" role="alert"></div>
      <div class="settings-footer">
        <span class="small muted">Used automatically as fallback context for your AI assistant.</span>
        <button class="action" type="submit">Save changes</button>
      </div>
    </form>`;

    const form = box.querySelector("#gen-form");
    const errEl = box.querySelector("#gen-err");
    bindDirty(form);

    const indSelect = form.elements.industry_select;
    const indWrap = box.querySelector("#ind-custom-wrap");
    indSelect.onchange = () => {
      indWrap.hidden = indSelect.value !== "_custom";
    };

    box.querySelector("#logo-file").onchange = async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      try {
        const url = await uploadAsset("logo", f);
        currentBiz.logo = url;
        toast("Logo uploaded.");
        draw();
      } catch (err) {
        toast(err.message);
      }
    };
    box.querySelector("#logo-rm")?.addEventListener("click", async () => {
      await removeAsset("logo");
      currentBiz.logo = null;
      toast("Logo removed.");
      draw();
    });

    form.onsubmit = async (e) => {
      e.preventDefault();
      errEl.textContent = "";
      const name = form.elements.name.value.trim();
      const email = form.elements.contact_email.value.trim();
      const website = form.elements.website.value.trim();
      if (!name) {
        const msg = "Business name is required.";
        errEl.textContent = msg;
        toast(msg);
        return;
      }
      if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        const msg = "Enter a valid contact email address.";
        errEl.textContent = msg;
        toast(msg);
        return;
      }
      if (website && !/^https?:\/\//i.test(website)) {
        const msg = "Website URL must start with https:// or http://.";
        errEl.textContent = msg;
        toast(msg);
        return;
      }
      const btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      btn.textContent = "Saving…";
      try {
        const industry =
          indSelect.value === "_custom"
            ? form.elements.industry_custom.value.trim()
            : indSelect.value;
        const payload = buildPayloadFromBiz({
          name,
          industry,
          website: website || null,
          contact_email: email,
          contact_phone: form.elements.contact_phone.value.trim(),
          country: form.elements.country.value,
          currency: form.elements.currency.value,
          timezone: form.elements.timezone.value,
          address: form.elements.address.value.trim(),
          description: form.elements.description.value.trim(),
        });
        currentBiz = await api("businesses/" + encodeURIComponent(biz.id), payload, "PUT");
        setDirty(false);
        toast("General settings saved.");
        refreshWorkspace?.(currentBiz);
      } catch (err) {
        errEl.textContent = err.message;
        toast(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save changes";
      }
    };
  }

  function sampleReply({ personality, speaking_perspective, identity_type, assistantName, entityName }) {
    const p = (personality || "Professional").toLowerCase();
    const prefix = p.includes("casual")
      ? "Hey! "
      : p.includes("friendly")
        ? "Hi there! Happy to help — "
        : "";
    if (
      speaking_perspective === "first_person_singular" ||
      (speaking_perspective === "auto" && identity_type === "personal_portfolio")
    ) {
      return {
        q: "Tell me about your background.",
        a: `${prefix}I completed my degree in Computer Science and build web applications using documented skills from my portfolio. (Zero facts invented.)`,
      };
    }
    if (speaking_perspective === "third_person") {
      return {
        q: "What services do you offer?",
        a: `${prefix}I'm ${assistantName}, an AI assistant for ${entityName}. Based on our documented catalog, ${entityName} provides the exact services listed in the knowledge base.`,
      };
    }
    if (identity_type === "restaurant") {
      return {
        q: "What food do you serve?",
        a: `${prefix}We serve the vegetarian and non-vegetarian dishes listed on our menu, prepared fresh daily.`,
      };
    }
    return {
      q: "What products do you offer?",
      a: `${prefix}At ${entityName}, we offer the verified products and return policies published in our store knowledge base.`,
    };
  }

  function renderAi(box, desc) {
    desc.textContent = "Configure your assistant's voice, identity, languages, and grounded fallback behavior.";
    if (!isOwner || !currentAi) {
      box.innerHTML = '<div class="empty-state">Only the business owner can edit AI Personality and Knowledge Assistant settings.</div>';
      return;
    }
    const personalities = ["Professional", "Friendly", "Casual", "Professional-friendly"];
    const pVal = personalities.includes(currentAi.tone) ? currentAi.tone : "Professional";
    const styles = [
      ["auto", "Automatic (match business identity)"],
      ["first_person_singular", "First-person singular (I / me / my — personal portfolio)"],
      ["first_person_plural", "First-person plural (We / us / our — store or brand)"],
      ["company_representative", "Company representative (Official support team)"],
      ["third_person", "Third-person neutral"],
    ];
    const idTypes = [
      ["auto", "Automatic (infer from profile & KB)"],
      ["personal_portfolio", "Personal portfolio"],
      ["ecommerce_store", "E-commerce store"],
      ["restaurant", "Restaurant"],
      ["educational_institution", "Educational institution"],
      ["software_company", "Software company"],
      ["healthcare_institution", "Healthcare institution"],
      ["general_business", "General business"],
    ];

    box.innerHTML = `<div class="media-box">
      <div class="media-thumb round" id="av-preview">${currentAi.avatar ? `<img src="${esc(currentAi.avatar)}" alt="Assistant avatar">` : icon("robot")}</div>
      <div style="flex:1 1 220px;min-width:0">
        <strong>Assistant avatar</strong>
        <p class="m-0 small">Optional avatar displayed inside the chatbot header and beside AI replies (defaults to the ReplyPilot AI robot mascot).</p>
        <div class="lineup mt-2">
          <label class="outline btn-sm m-0" style="cursor:pointer">${icon("upload")} Upload avatar<input type="file" id="av-file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" hidden></label>
          ${currentAi.avatar ? '<button type="button" class="danger btn-sm" id="av-rm">Use default robot</button>' : ""}
        </div>
      </div>
    </div>
    <div class="preview-split">
      <form id="ai-form">
        <div class="fields">
          <label>Assistant display name *<input name="name" required maxlength="80" value="${esc(currentAi.name || "Assistant")}"></label>
          <label>Personality<select name="tone">${personalities.map((t) => opt(t, t, pVal)).join("")}</select></label>
          <label>Speaking style<select name="speaking_perspective">${styles.map(([v, l]) => opt(v, l, currentAi.speaking_perspective || "auto")).join("")}</select></label>
          <label>Identity type<select name="identity_type">${idTypes.map(([v, l]) => opt(v, l, currentAi.identity_type || "auto")).join("")}</select></label>
          <label>Represented person or business name<input name="entity_name" maxlength="120" placeholder="${esc(currentBiz.name)}" value="${esc(currentAi.entity_name || "")}"></label>
          <label>Default response language<select name="default_language">${[["auto", "Automatic (match customer language)"], ["English", "English"], ["Tamil", "Tamil"]].map(([v, l]) => opt(v, l, currentAi.default_language || "auto")).join("")}</select></label>
        </div>
        <label class="mt-2">Default greeting<input name="welcome" maxlength="400" value="${esc(currentAi.welcome || "How can I help?")}"></label>
        <label>Custom system instructions<textarea name="instructions" rows="3" maxlength="1200" placeholder="Additional tone or policy guidance (never include secrets)">${esc(currentAi.instructions || "")}</textarea></label>
        <div class="fields">
          <label>Fallback response (English)<textarea name="fallback" rows="2" maxlength="500">${esc(currentAi.fallback || "")}</textarea></label>
          <label>Fallback response (Tamil)<textarea name="fallback_tamil" rows="2" maxlength="500">${esc(currentAi.fallback_tamil || "")}</textarea></label>
        </div>
        <div class="mt-2">
          <strong class="d-block small mb-1">Supported languages</strong>
          <div class="lineup">
            ${["English", "Tamil"].map((l) => `<label class="check m-0"><input type="checkbox" name="languages" value="${l}" ${(currentAi.languages || ["English", "Tamil"]).includes(l) ? "checked" : ""}><span>${l}</span></label>`).join("")}
          </div>
        </div>
        <div id="ai-err" class="danger small mt-2" role="alert"></div>
        <div class="settings-footer">
          <a class="outline btn-sm" href="#playground">${icon("chat-square-text")} Open live AI playground</a>
          <button class="action" type="submit">Save AI personality</button>
        </div>
      </form>
      <aside class="preview-card" aria-label="Live personality preview">
        <div class="spread mb-2"><strong>Live voice preview</strong><span class="pill">Grounded RAG</span></div>
        <p class="small">Updates live as you change personality or speaking style. Facts always come strictly from your indexed Knowledge Base.</p>
        <div class="preview-chat-win mt-2">
          <div class="preview-chat-hdr" style="background:linear-gradient(135deg, ${esc(currentBiz.primary_color || "#6c63ff")}, #4f46e5)">
            <strong id="pv-ai-name" style="color:#fff;font-size:14px">${esc(currentAi.name || "Assistant")}</strong>
          </div>
          <div class="preview-chat-body">
            <div class="preview-bubble" id="pv-greet">${esc(currentAi.welcome || "How can I help?")}</div>
            <div class="preview-bubble user" id="pv-q" style="background:${esc(currentBiz.primary_color || "#6c63ff")}"></div>
            <div class="preview-bubble" id="pv-a"></div>
          </div>
        </div>
      </aside>
    </div>`;

    const form = box.querySelector("#ai-form");
    const errEl = box.querySelector("#ai-err");
    bindDirty(form);

    const refreshPreview = () => {
      const s = sampleReply({
        personality: form.elements.tone.value,
        speaking_perspective: form.elements.speaking_perspective.value,
        identity_type: form.elements.identity_type.value,
        assistantName: form.elements.name.value.trim() || "Assistant",
        entityName: form.elements.entity_name.value.trim() || currentBiz.name,
      });
      box.querySelector("#pv-ai-name").textContent = form.elements.name.value.trim() || "Assistant";
      box.querySelector("#pv-greet").textContent = form.elements.welcome.value.trim() || "How can I help?";
      box.querySelector("#pv-q").textContent = s.q;
      box.querySelector("#pv-a").textContent = s.a;
    };
    refreshPreview();
    form.addEventListener("input", refreshPreview);
    form.addEventListener("change", refreshPreview);

    box.querySelector("#av-file").onchange = async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      try {
        const url = await uploadAsset("avatar", f);
        currentAi = await api("ai/assistant?business_id=" + encodeURIComponent(biz.id), { ...currentAi, avatar: url }, "PUT");
        currentBiz.avatar = url;
        toast("Assistant avatar updated.");
        draw();
      } catch (err) {
        toast(err.message);
      }
    };
    box.querySelector("#av-rm")?.addEventListener("click", async () => {
      await removeAsset("avatar");
      currentAi = await api("ai/assistant?business_id=" + encodeURIComponent(biz.id), { ...currentAi, avatar: "" }, "PUT");
      currentBiz.avatar = null;
      toast("Reverted to default AI robot avatar.");
      draw();
    });

    form.onsubmit = async (e) => {
      e.preventDefault();
      errEl.textContent = "";
      const fd = new FormData(form);
      const langs = fd.getAll("languages");
      if (!langs.length) {
        errEl.textContent = "Select at least one supported language.";
        return;
      }
      const btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      btn.textContent = "Saving…";
      try {
        const payload = {
          ...currentAi,
          name: form.elements.name.value.trim(),
          tone: form.elements.tone.value,
          personality: form.elements.tone.value,
          speaking_perspective: form.elements.speaking_perspective.value,
          identity_type: form.elements.identity_type.value,
          entity_name: form.elements.entity_name.value.trim(),
          default_language: form.elements.default_language.value,
          welcome: form.elements.welcome.value.trim() || "How can I help?",
          instructions: form.elements.instructions.value.trim(),
          fallback: form.elements.fallback.value.trim() || currentAi.fallback,
          fallback_tamil: form.elements.fallback_tamil.value.trim() || currentAi.fallback_tamil,
          languages: langs,
        };
        currentAi = await api("ai/assistant?business_id=" + encodeURIComponent(biz.id), payload, "PUT");
        setDirty(false);
        toast("AI Personality saved.");
      } catch (err) {
        errEl.textContent = err.message;
        toast(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save AI personality";
      }
    };
  }

  function renderHours(box, desc) {
    desc.textContent = "Weekly operating schedule, split shifts, timezone, and public holidays.";
    const wh = structuredClone(currentBiz.weekly_hours || {});
    for (const [k] of DAYS) {
      if (!wh[k]) wh[k] = { enabled: false, periods: [] };
      if (wh[k].enabled && (!wh[k].periods || !wh[k].periods.length)) {
        wh[k].periods = [{ open: "09:00", close: "18:00" }];
      }
    }
    let holidays = structuredClone(currentBiz.holidays || []);
    let tz = currentBiz.timezone || "Asia/Kolkata";
    const tzList = TIMEZONES.includes(tz) ? TIMEZONES : [tz, ...TIMEZONES];

    const paint = () => {
      box.innerHTML = `<form id="hrs-form">
        <div class="spread mb-3">
          <label class="m-0" style="min-width:220px">Timezone
            <select id="hrs-tz">${tzList.map((z) => opt(z, z, tz)).join("")}</select>
          </label>
          <button type="button" class="outline btn-sm" id="copy-mon">${icon("files")} Copy Monday to Tue–Fri</button>
        </div>
        <div class="sched-grid">
          ${DAYS.map(([k, label]) => {
            const d = wh[k];
            return `<div class="sched-row" data-day="${k}">
              <label class="switch">
                <input type="checkbox" class="day-toggle" ${d.enabled ? "checked" : ""}>
                <span>${label}</span>
              </label>
              <div>
                ${
                  d.enabled
                    ? `<div class="sched-periods">
                        ${d.periods
                          .map(
                            (p, idx) => `<div class="sched-period" data-idx="${idx}">
                              <input type="time" class="p-open" value="${esc(p.open)}" aria-label="${label} open time" required>
                              <span class="small muted">to</span>
                              <input type="time" class="p-close" value="${esc(p.close)}" aria-label="${label} close time" required>
                              ${d.periods.length > 1 ? `<button type="button" class="danger btn-sm p-del" aria-label="Remove period">Remove</button>` : ""}
                            </div>`,
                          )
                          .join("")}
                        ${d.periods.length < 3 ? `<button type="button" class="outline btn-sm p-add" style="width:fit-content">+ Add period</button>` : ""}
                      </div>`
                    : '<span class="pill neutral">Closed</span>'
                }
              </div>
            </div>`;
          }).join("")}
        </div>

        <div class="mt-4 pt-3 border-top">
          <h4>Holidays &amp; special closures</h4>
          <p class="small">Mark dates when your business is closed outside regular weekly hours.</p>
          <div class="lineup mb-2">
            <input type="date" id="hol-date" style="width:170px">
            <input type="text" id="hol-label" placeholder="Holiday name (e.g. Diwali, New Year)" maxlength="80" style="flex:1 1 200px">
            <button type="button" class="outline btn-sm" id="hol-add">+ Add holiday</button>
          </div>
          <div class="lineup" id="hol-list">
            ${
              holidays.length
                ? holidays
                    .map(
                      (h, idx) =>
                        `<span class="pill neutral">${esc(h.date)} · ${esc(h.label)} <button type="button" class="hol-rm" data-idx="${idx}" aria-label="Remove holiday" style="padding:0 4px;font-weight:700">×</button></span>`,
                    )
                    .join("")
                : '<span class="small muted">No holidays added.</span>'
            }
          </div>
        </div>
        <div id="hrs-err" class="danger small mt-2" role="alert"></div>
        <div class="settings-footer">
          <span class="small muted">Supports up to 3 shifts per weekday.</span>
          <button class="action" type="submit">Save business hours</button>
        </div>
      </form>`;

      const form = box.querySelector("#hrs-form");
      box.querySelector("#hrs-tz").onchange = (e) => {
        tz = e.target.value;
        setDirty(true);
      };
      box.querySelector("#copy-mon").onclick = () => {
        const src = structuredClone(wh.mon);
        for (const k of ["tue", "wed", "thu", "fri"]) wh[k] = structuredClone(src);
        setDirty(true);
        paint();
      };
      box.querySelectorAll(".sched-row").forEach((row) => {
        const k = row.dataset.day;
        row.querySelector(".day-toggle").onchange = (e) => {
          wh[k].enabled = e.target.checked;
          if (wh[k].enabled && !wh[k].periods.length)
            wh[k].periods = [{ open: "09:00", close: "18:00" }];
          setDirty(true);
          paint();
        };
        row.querySelectorAll(".sched-period").forEach((pRow) => {
          const idx = Number(pRow.dataset.idx);
          pRow.querySelector(".p-open").onchange = (e) => {
            wh[k].periods[idx].open = e.target.value;
            setDirty(true);
          };
          pRow.querySelector(".p-close").onchange = (e) => {
            wh[k].periods[idx].close = e.target.value;
            setDirty(true);
          };
          pRow.querySelector(".p-del")?.addEventListener("click", () => {
            wh[k].periods.splice(idx, 1);
            setDirty(true);
            paint();
          });
        });
        row.querySelector(".p-add")?.addEventListener("click", () => {
          const prevClose = wh[k].periods[wh[k].periods.length - 1]?.close || "18:00";
          if (prevClose >= "23:00") {
            toast("Existing shift already ends near midnight. Adjust closing time first.");
            return;
          }
          const nextOpen = prevClose <= "18:00" ? "19:00" : prevClose;
          const nextClose = nextOpen < "22:00" ? "22:00" : "23:30";
          wh[k].periods.push({ open: nextOpen, close: nextClose });
          setDirty(true);
          paint();
        });
      });

      box.querySelector("#hol-add").onclick = () => {
        const dt = box.querySelector("#hol-date").value;
        const lb = box.querySelector("#hol-label").value.trim();
        if (!dt || !lb) {
          toast("Enter both holiday date and label.");
          return;
        }
        holidays.push({ date: dt, label: lb });
        setDirty(true);
        paint();
      };
      box.querySelectorAll(".hol-rm").forEach((btn) => {
        btn.onclick = () => {
          holidays.splice(Number(btn.dataset.idx), 1);
          setDirty(true);
          paint();
        };
      });

      form.onsubmit = async (e) => {
        e.preventDefault();
        const errEl = box.querySelector("#hrs-err");
        errEl.textContent = "";
        for (const [k, label] of DAYS) {
          if (!wh[k].enabled) continue;
          if (!wh[k].periods.length) {
            errEl.textContent = `${label} is enabled without any time period.`;
            return;
          }
          for (const p of wh[k].periods) {
            if (!p.open || !p.close || p.close <= p.open) {
              errEl.textContent = `${label}: closing time must be after opening time.`;
              return;
            }
          }
        }
        const btn = form.querySelector('button[type="submit"]');
        btn.disabled = true;
        btn.textContent = "Saving…";
        try {
          currentBiz = await api(
            "businesses/" + encodeURIComponent(biz.id),
            buildPayloadFromBiz({
              timezone: tz,
              weekly_hours: wh,
              holidays,
              hours: "",
            }),
            "PUT",
          );
          setDirty(false);
          toast("Business hours saved.");
          refreshWorkspace?.(currentBiz);
        } catch (err) {
          errEl.textContent = err.message;
          toast(err.message);
        } finally {
          btn.disabled = false;
          btn.textContent = "Save business hours";
        }
      };
    };
    paint();
  }

  function renderBranding(box, desc) {
    desc.textContent = "Customize brand colors, assistant avatar, launcher text, and preview your chatbot widget.";
    const wOpts = currentWidget?.options || {
      color: currentBiz.primary_color || "#6c63ff",
      welcome: currentAi?.welcome || "How can I help?",
      launcher_text: "",
      welcome_bubble_text: "",
      appearance: "light",
      avatar: currentAi?.avatar || "",
      show_welcome_bubble: true,
    };

    box.innerHTML = `<div class="preview-split">
      <form id="brand-form">
        <div class="fields">
          <label>Primary brand color<input type="color" name="primary_color" value="${esc(currentBiz.primary_color || "#6c63ff")}"></label>
          <label>Secondary accent color<input type="color" name="secondary_color" value="${esc(currentBiz.secondary_color || "#06b6d4")}"></label>
          ${
            isOwner
              ? `<label>Chatbot accent color<input type="color" name="widget_color" value="${esc(wOpts.color || currentBiz.primary_color || "#6c63ff")}"></label>
                 <label>Widget appearance<select name="appearance">${[["light", "Light glass"], ["dark", "Dark futuristic"], ["auto", "Auto (visitor OS)"]].map(([v, l]) => opt(v, l, wOpts.appearance || "light")).join("")}</select></label>`
              : ""
          }
        </div>
        ${
          isOwner
            ? `<label class="mt-2">Widget welcome message<input name="welcome" maxlength="400" placeholder="How can I help?" value="${esc(wOpts.welcome || "")}"></label>
               <label>Chat launcher bubble text<input name="launcher_text" maxlength="160" placeholder="Hi there! Need any help? Ask us anything." value="${esc(wOpts.launcher_text || wOpts.welcome_bubble_text || "")}"></label>`
            : '<p class="small muted mt-2">Only the business owner can modify website chatbot widget options.</p>'
        }
        <div class="lineup mt-2">
          <label class="outline btn-sm m-0" style="cursor:pointer">${icon("upload")} Upload brand logo<input type="file" id="br-logo-file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" hidden></label>
          ${isOwner ? `<label class="outline btn-sm m-0" style="cursor:pointer">${icon("robot")} Upload assistant avatar<input type="file" id="br-av-file" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" hidden></label>` : ""}
        </div>
        <div id="brand-err" class="danger small mt-2" role="alert"></div>
        <div class="settings-footer">
          ${isOwner ? '<a class="outline btn-sm" href="#website">Widget installation &amp; domains →</a>' : "<span></span>"}
          <button class="action" type="submit">Save branding</button>
        </div>
      </form>
      <aside class="preview-card" aria-label="Live widget branding preview">
        <div class="spread mb-2"><strong>Chatbot preview</strong><span class="pill" id="pv-mode">${esc(wOpts.appearance || "light")}</span></div>
        <div class="preview-chat-win ${(wOpts.appearance || "light") === "dark" ? "dark" : ""}" id="pv-win">
          <div class="preview-chat-hdr" id="pv-hdr" style="background:linear-gradient(135deg, ${esc(wOpts.color || "#6c63ff")}, ${esc(currentBiz.secondary_color || "#06b6d4")})">
            <div class="media-thumb round" style="width:34px;height:34px;font-size:16px;background:rgba(255,255,255,0.2);color:#fff;border-color:rgba(255,255,255,0.35)" id="pv-avatar">
              ${wOpts.avatar || currentBiz.avatar || currentBiz.logo ? `<img src="${esc(wOpts.avatar || currentBiz.avatar || currentBiz.logo)}" alt="Avatar">` : icon("robot")}
            </div>
            <div>
              <strong style="font-size:14px;display:block;color:#fff">${esc(wOpts.title || currentAi?.name || currentBiz.name)}</strong>
              <small style="color:rgba(255,255,255,0.9);font-size:11px">● Online · AI Assistant</small>
            </div>
          </div>
          <div class="preview-chat-body">
            <div class="preview-bubble" id="pv-welcome">${esc(wOpts.welcome || currentAi?.welcome || "How can I help?")}</div>
            <div class="preview-bubble user" id="pv-user" style="background:${esc(wOpts.color || "#6c63ff")}">What services do you offer?</div>
          </div>
        </div>
        <div class="mt-3 p-2 bg-white border rounded-3 d-flex align-items-center justify-content-between gap-2">
          <span class="small" id="pv-launcher">${esc(wOpts.launcher_text || wOpts.welcome_bubble_text || "Hi there! Need any help?")}</span>
          <span class="mark" id="pv-fab" style="width:34px;height:34px;border-radius:50%;background:${esc(wOpts.color || "#6c63ff")}">${icon("robot")}</span>
        </div>
      </aside>
    </div>`;

    const form = box.querySelector("#brand-form");
    const errEl = box.querySelector("#brand-err");
    bindDirty(form);

    const syncPreview = () => {
      const col = form.elements.widget_color?.value || form.elements.primary_color.value;
      const sec = form.elements.secondary_color.value;
      const mode = form.elements.appearance?.value || "light";
      const win = box.querySelector("#pv-win");
      win.classList.toggle("dark", mode === "dark");
      box.querySelector("#pv-mode").textContent = mode;
      box.querySelector("#pv-hdr").style.background = `linear-gradient(135deg, ${col}, ${sec})`;
      box.querySelector("#pv-user").style.background = col;
      box.querySelector("#pv-fab").style.background = col;
      if (form.elements.welcome) {
        box.querySelector("#pv-welcome").textContent = form.elements.welcome.value.trim() || "How can I help?";
      }
      if (form.elements.launcher_text) {
        box.querySelector("#pv-launcher").textContent =
          form.elements.launcher_text.value.trim() || `Hi there! Need any help? Ask ${currentBiz.name}.`;
      }
    };
    form.addEventListener("input", syncPreview);
    form.addEventListener("change", syncPreview);

    box.querySelector("#br-logo-file").onchange = async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      try {
        currentBiz.logo = await uploadAsset("logo", f);
        toast("Brand logo updated.");
        draw();
      } catch (err) {
        toast(err.message);
      }
    };
    box.querySelector("#br-av-file")?.addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      try {
        const url = await uploadAsset("avatar", f);
        currentBiz.avatar = url;
        if (currentWidget?.options) currentWidget.options.avatar = url;
        toast("Assistant avatar uploaded.");
        draw();
      } catch (err) {
        toast(err.message);
      }
    });

    form.onsubmit = async (e) => {
      e.preventDefault();
      errEl.textContent = "";
      const btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      btn.textContent = "Saving…";
      try {
        currentBiz = await api(
          "businesses/" + encodeURIComponent(biz.id),
          buildPayloadFromBiz({
            primary_color: form.elements.primary_color.value,
            secondary_color: form.elements.secondary_color.value,
          }),
          "PUT",
        );
        if (isOwner && currentWidget) {
          const wPayload = {
            ...currentWidget.options,
            color: form.elements.widget_color.value,
            appearance: form.elements.appearance.value,
            welcome: form.elements.welcome.value.trim(),
            launcher_text: form.elements.launcher_text.value.trim(),
            welcome_bubble_text: form.elements.launcher_text.value.trim(),
            avatar: currentWidget.options.avatar || currentBiz.avatar || null,
          };
          if (!wPayload.enabled && currentBiz.logo) wPayload.logo = currentBiz.logo;
          currentWidget = await api(
            "channels/website?business_id=" + encodeURIComponent(biz.id),
            wPayload,
            "PUT",
          );
        }
        setDirty(false);
        toast("Branding & appearance saved.");
        refreshWorkspace?.(currentBiz);
      } catch (err) {
        errEl.textContent = err.message;
        toast(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save branding";
      }
    };
  }

  function renderNotifications(box, desc) {
    desc.textContent = "Control in-app and email alerts for your account across this workspace.";
    const ch = currentNotifs?.channels || {};
    box.innerHTML = `<form id="notif-form">
      <div class="notif-matrix-row notif-matrix-head">
        <div>Notification category</div>
        <div class="text-center">In-app</div>
        <div class="text-center">Email</div>
      </div>
      ${NOTIF_ITEMS.map(([k, title, sub]) => {
        const row = ch[k] || {
          in_app: currentNotifs ? currentNotifs[k] !== false : true,
          email: Boolean(currentNotifs?.email_alerts),
        };
        return `<div class="notif-matrix-row" data-cat="${k}">
          <div>
            <strong>${esc(title)}</strong>
            <div class="small muted">${esc(sub)}</div>
          </div>
          <label class="switch justify-content-md-center">
            <input type="checkbox" class="n-inapp" ${row.in_app ? "checked" : ""}>
            <span class="d-md-none">In-app</span>
          </label>
          <label class="switch justify-content-md-center">
            <input type="checkbox" class="n-email" ${row.email ? "checked" : ""}>
            <span class="d-md-none">Email</span>
          </label>
        </div>`;
      }).join("")}
      <p class="small muted mt-3">${me?.email_configured ? "SMTP email delivery is configured on this server." : "SMTP is not configured on the server; email preferences are saved for when SMTP is enabled."}</p>
      <div class="settings-footer">
        <a class="outline btn-sm" href="#notifications">View notification feed →</a>
        <button class="action" type="submit">Save notification preferences</button>
      </div>
    </form>`;

    const form = box.querySelector("#notif-form");
    bindDirty(form);
    form.onsubmit = async (e) => {
      e.preventDefault();
      const btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      btn.textContent = "Saving…";
      try {
        const channels = {};
        box.querySelectorAll(".notif-matrix-row[data-cat]").forEach((r) => {
          channels[r.dataset.cat] = {
            in_app: r.querySelector(".n-inapp").checked,
            email: r.querySelector(".n-email").checked,
          };
        });
        const payload = {
          new_conversation: channels.new_conversation.in_app,
          unanswered_question: channels.unanswered_question.in_app,
          handoff_requested: channels.handoff_requested.in_app,
          new_lead: channels.new_lead.in_app,
          agent_reply: channels.agent_reply.in_app,
          system_alerts: channels.system_alerts.in_app,
          failed_message: channels.system_alerts.in_app,
          channel_disconnected: channels.system_alerts.in_app,
          knowledge_completed: channels.system_alerts.in_app,
          subscription_expiry: channels.system_alerts.in_app,
          usage_limit: channels.system_alerts.in_app,
          email_alerts: Object.values(channels).some((c) => c.email),
          channels,
        };
        currentNotifs = await api("notifications/preferences", payload, "PUT");
        setDirty(false);
        toast("Notification preferences saved.");
      } catch (err) {
        toast(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save notification preferences";
      }
    };
  }

  function renderPrivacy(box, desc) {
    desc.textContent = "Data retention policy, AI transparency & logging preferences, and account settings.";
    const pv = currentBiz.privacy_settings || {
      retention_days: 365,
      ai_logging_enabled: true,
      anonymize_exports: false,
      show_ai_disclosure: true,
    };
    box.innerHTML = `<form id="priv-form">
      <div class="fields">
        <label>Conversation data retention
          <select name="retention_days">
            ${[
              [30, "30 days"],
              [90, "90 days"],
              [180, "180 days"],
              [365, "1 year (365 days)"],
              [0, "Keep indefinitely"],
            ]
              .map(([v, l]) => `<option value="${v}" ${Number(pv.retention_days) === v ? "selected" : ""}>${l}</option>`)
              .join("")}
          </select>
        </label>
        <label>Workspace support languages<input name="languages" maxlength="120" value="${esc(currentBiz.languages || "English, Tamil")}"></label>
      </div>
      <div class="d-flex flex-column gap-3 mt-2">
        <label class="switch"><input type="checkbox" name="ai_logging_enabled" ${pv.ai_logging_enabled !== false ? "checked" : ""}><span>Enable AI usage &amp; quality telemetry logs</span></label>
        <label class="switch"><input type="checkbox" name="show_ai_disclosure" ${pv.show_ai_disclosure !== false ? "checked" : ""}><span>Display transparent "AI Assistant" label to visitors</span></label>
        <label class="switch"><input type="checkbox" name="anonymize_exports" ${pv.anonymize_exports ? "checked" : ""}><span>Mask visitor contact identifiers on analytics summaries</span></label>
      </div>
      <div class="setup mt-4">
        <strong>Customer data &amp; security isolation</strong>
        <p class="m-0 mt-1 small">All business knowledge vectors, channel credentials (encrypted with Fernet), conversations, and leads are strictly isolated by tenant ID. Secret API keys and Meta tokens are never exposed to the browser.</p>
      </div>
      <div class="mt-3 p-3 border rounded-3 d-flex align-items-center justify-content-between flex-wrap gap-2">
        <div>
          <strong class="d-block small">Your account (${esc(me?.email || "")})</strong>
          <small class="muted">Email status: ${me?.verified ? "Verified" : "Unverified"}</small>
        </div>
        <a class="outline btn-sm" href="#account">Manage my account →</a>
      </div>
      <div class="settings-footer">
        <span class="small muted">Changes apply immediately to this workspace.</span>
        <button class="action" type="submit">Save privacy &amp; preferences</button>
      </div>
    </form>`;

    const form = box.querySelector("#priv-form");
    bindDirty(form);
    form.onsubmit = async (e) => {
      e.preventDefault();
      const btn = form.querySelector('button[type="submit"]');
      btn.disabled = true;
      btn.textContent = "Saving…";
      try {
        currentBiz = await api(
          "businesses/" + encodeURIComponent(biz.id),
          buildPayloadFromBiz({
            languages: form.elements.languages.value.trim() || "English, Tamil",
            privacy_settings: {
              retention_days: Number(form.elements.retention_days.value),
              ai_logging_enabled: form.elements.ai_logging_enabled.checked,
              show_ai_disclosure: form.elements.show_ai_disclosure.checked,
              anonymize_exports: form.elements.anonymize_exports.checked,
            },
          }),
          "PUT",
        );
        setDirty(false);
        toast("Privacy & preferences saved.");
        refreshWorkspace?.(currentBiz);
      } catch (err) {
        toast(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Save privacy & preferences";
      }
    };
  }

  draw();
}
