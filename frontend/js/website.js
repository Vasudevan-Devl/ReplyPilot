export async function websitePage({ body, biz, api, esc, field, toast, page }) {
  const path = "channels/website";
  const call = (suffix = "", data, method) =>
    api(path + suffix + "?business_id=" + biz.id, data, method);

  if (page === "webchat") {
    body.innerHTML = `<section class="panel"><div class="spread mb-3"><div><h3>Website conversations</h3><p class="m-0">Select a thread to reply. Sending a reply pauses AI for that visitor.</p></div><button class="outline btn-sm" id="refresh">Refresh</button></div><div class="webchat-grid"><div id="threads">Loading…</div><div id="chat"><div class="empty-state">Select a conversation on the left to inspect messages and reply.</div></div></div></section>`;
    const list = body.querySelector("#threads"),
      chat = body.querySelector("#chat");
    let current = "";
    async function open(id) {
      current = id;
      list.querySelectorAll(".webchat-item").forEach((el) => el.classList.toggle("active", el.dataset.id === id));
      const url = "/conversations/" + id;
      const data = await call(url);
      if (current !== id) return;
      chat.innerHTML = `<h4 class="mb-2">Conversation</h4><div class="thread">${data.messages.map((m) => `<div class="rowline"><small><strong>${esc(m.sender)}</strong> · ${new Date(m.at).toLocaleString()}${m.helpful === null ? "" : m.helpful ? " · Helpful" : " · Unhelpful"}</small><div class="mt-1">${esc(m.text)}</div></div>`).join("") || "<p>Visitor requested help.</p>"}</div><form><label>Reply<textarea name="text" required maxlength="1200" placeholder="Write your reply…"></textarea></label><button class="action">Send reply</button></form>`;
      const history = chat.querySelector(".thread");
      history.scrollTop = history.scrollHeight;
      chat.querySelector("form").onsubmit = async (e) => {
        e.preventDefault();
        const btn = e.target.querySelector("button");
        btn.disabled = true;
        try {
          await call(url + "/reply", { text: e.target.elements.text.value });
          toast("Reply sent.");
          await refresh();
        } finally {
          btn.disabled = false;
        }
      };
    }
    async function refresh() {
      const items = await call("/conversations");
      list.innerHTML =
        items
          .map(
            (t) =>
              `<button class="webchat-item ${t.id === current ? "active" : ""}" data-id="${t.id}"><span><strong>${esc(t.contact || "Visitor " + t.id.slice(0, 6))}</strong><div><small>${esc(t.origin)} · ${new Date(t.updated).toLocaleString()}</small></div></span><span class="pill ${t.handoff ? "warn" : ""}">${t.handoff ? "Human" : "AI"}</span></button>`,
          )
          .join("") || '<div class="empty-state m-2">No website conversations yet.</div>';
      list
        .querySelectorAll("button")
        .forEach((b) => (b.onclick = () => open(b.dataset.id)));
      if (current) await open(current);
    }
    body.querySelector("#refresh").onclick = refresh;
    return refresh();
  }

  // Loading skeleton while fetching configuration + approved avatar registry
  body.innerHTML = `<div class="widget-studio">
    <div class="widget-main-col">
      <section class="panel"><div class="skel-box mb-3" style="width:42%;height:24px"></div><div class="robot-grid">${[1, 2, 3, 4].map(() => '<div class="robot-card"><div class="skel-box" style="height:140px"></div><div class="skel-box" style="width:60%"></div><div class="skel-box" style="width:90%"></div></div>').join("")}</div></section>
    </div>
    <div class="panel widget-preview-col"><div class="skel-box mb-3" style="width:55%;height:22px"></div><div class="skel-box" style="height:420px"></div></div>
  </div>`;

  let robot3dMod = null;
  async function load3DLib() {
    if (!robot3dMod) robot3dMod = await import("/vendor/rp-robot3d.js");
    return robot3dMod;
  }

  let cardCtrl = null;
  let cardPreviewSlug = "";
  let pvLauncherCtrl = null;
  let pvHdrCtrl = null;
  let pvLoadedKey = "";

  function disposeControllers() {
    try { cardCtrl?.dispose(); } catch {}
    cardCtrl = null;
    cardPreviewSlug = "";
    try { pvLauncherCtrl?.dispose(); } catch {}
    pvLauncherCtrl = null;
    try { pvHdrCtrl?.dispose(); } catch {}
    pvHdrCtrl = null;
    pvLoadedKey = "";
  }

  window.addEventListener(
    "hashchange",
    () => {
      if (location.hash !== "#website") disposeControllers();
    },
    { once: true },
  );

  function draw(data) {
    disposeControllers();
    const c = data.options;
    const avatars = Array.isArray(data.avatars) ? data.avatars : [];
    const demo = "http://localhost:8126";
    const local = location.origin === "http://127.0.0.1:8000";
    const snippet = `<script src="${data.script}" data-bot-id="${data.bot_id}" async></script>`;

    let state = {
      avatar_id: c.avatar_id || avatars[0]?.id || "nova",
      avatar_size: c.avatar_size || "medium",
      avatar_idle_animation: c.avatar_idle_animation !== false,
      avatar_background: c.avatar_background || "gradient",
      position: c.position || "right",
      appearance: c.appearance || "light",
      color: c.color || "#6c63ff",
      title: c.title || "",
      welcome: c.welcome || "",
      show_welcome_bubble: c.show_welcome_bubble !== false,
      welcome_bubble_text: c.welcome_bubble_text || "",
      preview_mode: "desktop",
      preview_open: true,
    };

    const findAvatar = (id) => avatars.find((a) => a.id === id) || avatars[0] || {
      id: "nova",
      name: "Nova",
      personality: "Friendly AI companion.",
      badge: "Default",
      accent: "#06b6d4",
      preview_bg: "linear-gradient(135deg,#eef2ff,#cffafe)",
      model_url: "/assets/robots/nova.glb",
      poster_url: "/assets/robots/nova.png",
    };

    const galleryHtml = avatars.length
      ? `<div class="robot-grid" id="robot-gallery">
          ${avatars
            .map((av) => {
              const isSel = av.id === state.avatar_id;
              return `<article class="robot-card ${isSel ? "selected" : ""}" data-card="${esc(av.id)}">
                <div class="robot-stage" style="background:${esc(av.preview_bg)}">
                  <span class="robot-badge">${esc(av.badge)}</span>
                  <span class="robot-selected-chip" ${isSel ? "" : "hidden"}>Selected</span>
                  <div class="robot-stage-mount" data-stage="${esc(av.id)}">
                    <img src="${esc(av.poster_url)}" alt="${esc(av.name)} 3D robot preview" loading="lazy">
                  </div>
                </div>
                <div class="robot-meta">
                  <h4>${esc(av.name)}</h4>
                  <p>${esc(av.personality)}</p>
                </div>
                <div class="robot-actions">
                  <button type="button" class="${isSel ? "action" : "outline"} btn-sm" data-pick="${esc(av.id)}" aria-pressed="${isSel}">${isSel ? "Selected" : "Select"}</button>
                  <button type="button" class="outline btn-sm" data-preview3d="${esc(av.id)}">Preview 3D</button>
                </div>
              </article>`;
            })
            .join("")}
        </div>`
      : `<div class="empty-state mt-3">No 3D robot avatars available. Check asset registry configuration.</div>`;

    body.innerHTML = `<div class="widget-studio">
      <div class="widget-main-col">
        <section class="panel">
          <div class="spread">
            <div>
              <h3 class="m-0">3D AI Robot Avatar Gallery</h3>
              <p class="m-0 mt-1 small">Choose a 3D companion for your launcher, chat header, and AI replies. Models lazy-load on demand.</p>
            </div>
            <span class="pill ok" id="selected-pill">${esc(findAvatar(state.avatar_id).name)}</span>
          </div>
          ${galleryHtml}
          <p class="small muted mt-3 mb-0">Starter GLB files are optimized procedural glTF 2.0 placeholder models; drop custom studio <code>.glb</code> models into <code>frontend/assets/robots/</code> anytime.</p>
        </section>

        <section class="panel">
          <div class="spread mb-3">
            <div>
              <h3 class="m-0">Widget &amp; Robot Customization</h3>
              <p class="m-0 mt-1 small">Adjust appearance, greeting bubble, allowed origins, and AI behavior.</p>
            </div>
            <a href="#webchat">Website conversations →</a>
          </div>
          <form id="widget-form">
            <input type="hidden" name="avatar_id" value="${esc(state.avatar_id)}">

            <div class="fields">
              <div>
                <label>Robot size</label>
                <div class="seg-pills" role="radiogroup" aria-label="Robot size">
                  ${["small", "medium", "large"]
                    .map(
                      (sz) =>
                        `<label><input type="radio" name="avatar_size" value="${sz}" ${state.avatar_size === sz ? "checked" : ""}><span>${sz[0].toUpperCase() + sz.slice(1)}</span></label>`,
                    )
                    .join("")}
                </div>
              </div>
              <div>
                <label>Launcher position</label>
                <div class="seg-pills" role="radiogroup" aria-label="Launcher position">
                  ${["right", "left"]
                    .map(
                      (pos) =>
                        `<label><input type="radio" name="position" value="${pos}" ${state.position === pos ? "checked" : ""}><span>${pos[0].toUpperCase() + pos.slice(1)}</span></label>`,
                    )
                    .join("")}
                </div>
              </div>
              <div>
                <label>Robot backdrop</label>
                <div class="seg-pills" role="radiogroup" aria-label="Robot backdrop">
                  ${[
                    ["gradient", "Gradient"],
                    ["solid", "Solid"],
                    ["transparent", "Transparent"],
                  ]
                    .map(
                      ([bg, lbl]) =>
                        `<label><input type="radio" name="avatar_background" value="${bg}" ${state.avatar_background === bg ? "checked" : ""}><span>${lbl}</span></label>`,
                    )
                    .join("")}
                </div>
              </div>
            </div>

            <div class="lineup mt-3">
              <label class="check m-0"><input type="checkbox" name="avatar_idle_animation" ${state.avatar_idle_animation ? "checked" : ""}>Idle 3D animation (respects reduced motion)</label>
              <label class="check m-0"><input type="checkbox" name="show_welcome_bubble" ${state.show_welcome_bubble ? "checked" : ""}>Show proactive greeting bubble</label>
            </div>

            <div class="fields mt-3">
              ${field("welcome_bubble_text", "Greeting bubble text", "text", state.welcome_bubble_text, false)}
              ${field("title", "Header title (defaults to assistant name)", "text", state.title, false)}
              ${field("placeholder", "Message placeholder", "text", c.placeholder)}
              <label>Theme appearance<select name="appearance"><option value="light">Light glass</option><option value="dark">Dark futuristic</option><option value="auto">Auto (visitor system)</option></select></label>
              ${field("color", "Accent color", "color", state.color)}
              ${field("logo", "Custom logo URL (optional, Growth/Business)", "url", c.logo, false)}
              ${field("welcome", "Opening chat message (optional)", "text", state.welcome, false)}
            </div>

            <label class="check"><input type="checkbox" name="enabled" ${c.enabled ? "checked" : ""}>Show the chat launcher on verified websites</label>
            <label class="check"><input type="checkbox" name="prechat" ${c.prechat !== false ? "checked" : ""}>Ask for visitor name &amp; phone before starting chat (saves to Leads)</label>
            <label>Allowed website origins · one per line<textarea rows="3" name="origins" placeholder="https://shop.example.com">${esc(c.origins.join("\n"))}</textarea></label>
            ${local ? '<label class="check"><input name="demo" type="checkbox" ' + (c.origins.includes(demo) ? "checked" : "") + "> Include the local test store at localhost:8126</label>" : ""}
            <label>Suggested starter questions · optional, one per line (up to 4)<textarea rows="2" name="suggested_questions" placeholder="Leave blank to auto-derive from your knowledge base or FAQs">${esc((c.suggested_questions || []).join("\n"))}</textarea></label>
            <button class="action" type="submit">Save widget</button>
          </form>
        </section>

        <section class="panel">
          <h3 class="mb-2">Installation &amp; Origin Verification</h3>
          ${
            !data.bot_id
              ? "<p class=\"m-0\">Save your widget configuration to generate its installation script.</p>"
              : `<p>Paste this snippet before the closing <code>&lt;/body&gt;</code> tag of your website.</p>
          <label>Embed code<textarea readonly rows="3">${esc(snippet)}</textarea></label>
          <div class="lineup mb-3">
            <button type="button" class="outline" id="copy">Copy code</button>
            ${local && c.enabled && data.verified.includes(demo) ? `<a class="action" href="${demo}/?bot=${data.bot_id}" target="_blank" rel="noopener noreferrer">Open test store ↗</a>` : ""}
          </div>
          ${c.origins
            .map(
              (o, i) => `<div class="rowline"><strong>${esc(o)}</strong>
          <p class="mb-1">${data.verified.includes(o) ? "Allowed" + (data.seen[o] ? " · Last request " + new Date(data.seen[o]).toLocaleString() : " · Awaiting first load") : `Create a DNS TXT record at _replypilot.${esc(new URL(o).hostname)} with value <code>${esc(data.bot_id)}</code>`}</p>
          ${data.verified.includes(o) ? "" : `<button type="button" data-index="${i}" class="outline btn-sm">Verify DNS</button>`}</div>`,
            )
            .join("")}
          <button type="button" class="outline mt-3" id="check">Refresh installation status</button>`
          }
        </section>
      </div>

      <div class="panel widget-preview-col" role="region" aria-label="Live widget preview">
        <div class="wp-toolbar">
          <div>
            <h3 class="m-0">Live Widget Preview</h3>
            <span class="small muted" id="pv-3d-status">Lazy-loading 3D preview…</span>
          </div>
          <div class="lineup">
            <button type="button" class="wp-mode-btn active" id="pv-desktop">Desktop</button>
            <button type="button" class="wp-mode-btn" id="pv-mobile">Mobile</button>
            <button type="button" class="wp-mode-btn active" id="pv-toggle-chat">Close chat</button>
          </div>
        </div>
        <div class="wp-frame" id="pv-frame">
          <div class="wp-site-mock">
            <strong id="pv-site-title">${esc(biz.name)}</strong>
            <span>Interactive 3D preview</span>
          </div>
          <div class="wp-chat-box" id="pv-chat-box">
            <div class="wp-chat-hdr" id="pv-chat-hdr">
              <div class="wp-hdr-av" id="pv-hdr-mount"></div>
              <div style="min-width:0;flex:1">
                <strong id="pv-hdr-title" style="display:block;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"></strong>
                <small style="opacity:.9;font-size:11px">● Online · AI Assistant</small>
              </div>
            </div>
            <div class="wp-chat-msgs">
              <div class="wp-msg-row">
                <span class="wp-mini-av"><img id="pv-ai-msg-img" alt=""></span>
                <div class="wp-bubble" id="pv-ai-msg-text"></div>
              </div>
              <div class="wp-msg-row visitor">
                <div class="wp-bubble visitor" id="pv-visitor-msg">Can you tell me about your pricing?</div>
              </div>
            </div>
          </div>
          <div class="wp-launcher-row">
            <div class="wp-teaser" id="pv-teaser"></div>
            <button type="button" class="wp-launcher-btn size-medium bg-gradient" id="pv-launcher-btn" aria-label="Toggle preview chat">
              <span id="pv-launcher-mount" style="width:78%;height:78%;display:grid;place-items:center;pointer-events:none"></span>
              <span class="wp-launcher-dot" aria-hidden="true"></span>
            </button>
          </div>
        </div>
      </div>
    </div>`;

    const form = body.querySelector("#widget-form");
    form.elements.appearance.value = state.appearance;

    const launcherSizes = { small: 42, medium: 54, large: 64 };

    async function syncPreview(forceReloadModel = false) {
      const av = findAvatar(state.avatar_id);
      const frame = body.querySelector("#pv-frame");
      const chatBox = body.querySelector("#pv-chat-box");
      const hdr = body.querySelector("#pv-chat-hdr");
      const hdrMount = body.querySelector("#pv-hdr-mount");
      const launcherBtn = body.querySelector("#pv-launcher-btn");
      const launcherMount = body.querySelector("#pv-launcher-mount");
      const teaser = body.querySelector("#pv-teaser");
      const statusEl = body.querySelector("#pv-3d-status");
      const msgImg = body.querySelector("#pv-ai-msg-img");
      const visitorMsg = body.querySelector("#pv-visitor-msg");

      const dark =
        state.appearance === "dark" ||
        (state.appearance === "auto" &&
          window.matchMedia?.("(prefers-color-scheme: dark)").matches);
      frame.classList.toggle("dark", dark);
      frame.classList.toggle("mobile", state.preview_mode === "mobile");
      frame.classList.toggle("pos-left", state.position === "left");

      frame.style.setProperty("--wp-accent", state.color);
      hdr.style.background = `linear-gradient(135deg, ${state.color} 0%, #4f46e5 65%, #0891b2 135%)`;
      visitorMsg.style.background = state.color;

      const hdrTitle = state.title.trim() || `${av.name} AI`;
      body.querySelector("#pv-hdr-title").textContent = hdrTitle;
      body.querySelector("#pv-ai-msg-text").textContent =
        state.welcome.trim() || `Hi! I'm ${av.name}. Ask me anything about ${biz.name}.`;

      teaser.hidden = !state.show_welcome_bubble || state.preview_open;
      teaser.textContent =
        state.welcome_bubble_text.trim() || `Hi there! I'm ${av.name}, here to help.`;

      chatBox.hidden = !state.preview_open;
      body.querySelector("#pv-toggle-chat").textContent = state.preview_open
        ? "Close chat"
        : "Open chat";
      body.querySelector("#pv-toggle-chat").classList.toggle("active", state.preview_open);
      body.querySelector("#pv-desktop").classList.toggle("active", state.preview_mode === "desktop");
      body.querySelector("#pv-mobile").classList.toggle("active", state.preview_mode === "mobile");

      launcherBtn.className = `wp-launcher-btn size-${state.avatar_size} bg-${state.avatar_background}`;
      hdrMount.className = `wp-hdr-av bg-${state.avatar_background}`;
      if (!msgImg.getAttribute("src")) {
        msgImg.src = av.poster_url;
        msgImg.alt = av.name;
      }

      const modelKey = `${av.id}|${av.model_url}`;
      if (forceReloadModel || pvLoadedKey !== modelKey) {
        pvLoadedKey = modelKey;
        msgImg.src = av.poster_url;
        statusEl.textContent = `Loading ${av.name} 3D model…`;
        try { pvLauncherCtrl?.dispose(); } catch {}
        try { pvHdrCtrl?.dispose(); } catch {}
        pvLauncherCtrl = null;
        pvHdrCtrl = null;

        try {
          const lib = await load3DLib();
          if (pvLoadedKey !== modelKey || !frame.isConnected) return;
          const [lCtrl, hCtrl] = await Promise.all([
            lib.mountRobot3D(launcherMount, {
              modelUrl: av.model_url,
              posterUrl: av.poster_url,
              alt: av.name,
              size: launcherSizes[state.avatar_size] || 54,
              accent: av.accent,
              idleAnimation: state.avatar_idle_animation,
              interactive: true,
              paused: state.preview_open,
              onSnapshot: (snap) => {
                if (snap && msgImg.isConnected) msgImg.src = snap;
              },
              onError: () => {
                if (statusEl.isConnected) {
                  statusEl.textContent = `${av.name} poster fallback active`;
                }
              },
            }),
            lib.mountRobot3D(hdrMount, {
              modelUrl: av.model_url,
              posterUrl: av.poster_url,
              alt: av.name,
              size: 40,
              accent: av.accent,
              idleAnimation: state.avatar_idle_animation,
              interactive: true,
              paused: !state.preview_open,
              onError: () => {
                if (statusEl.isConnected) {
                  statusEl.textContent = `${av.name} poster fallback active`;
                }
              },
            }),
          ]);
          if (pvLoadedKey !== modelKey || !frame.isConnected) {
            lCtrl.dispose();
            hCtrl.dispose();
            return;
          }
          pvLauncherCtrl = lCtrl;
          pvHdrCtrl = hCtrl;
          statusEl.textContent = `3D active · ${av.name} (drag to rotate)`;
        } catch {
          if (statusEl.isConnected) {
            statusEl.textContent = `${av.name} poster fallback active`;
          }
        }
      } else {
        pvLauncherCtrl?.setSize(launcherSizes[state.avatar_size] || 54);
        pvLauncherCtrl?.setIdle(state.avatar_idle_animation);
        pvLauncherCtrl?.setPaused(state.preview_open);
        pvHdrCtrl?.setIdle(state.avatar_idle_animation);
        pvHdrCtrl?.setPaused(!state.preview_open);
      }
    }

    function updateGalleryCards(selectedId) {
      body.querySelectorAll("[data-card]").forEach((card) => {
        const id = card.dataset.card;
        const on = id === selectedId;
        card.classList.toggle("selected", on);
        card.querySelector(".robot-selected-chip").hidden = !on;
        const pickBtn = card.querySelector("[data-pick]");
        pickBtn.className = `${on ? "action" : "outline"} btn-sm`;
        pickBtn.textContent = on ? "Selected" : "Select";
        pickBtn.setAttribute("aria-pressed", String(on));
      });
      body.querySelector("#selected-pill").textContent = findAvatar(selectedId).name;
    }

    body.querySelectorAll("[data-pick]").forEach((btn) => {
      btn.onclick = () => {
        const id = btn.dataset.pick;
        state.avatar_id = id;
        form.elements.avatar_id.value = id;
        updateGalleryCards(id);
        syncPreview(true);
      };
    });

    body.querySelectorAll("[data-preview3d]").forEach((btn) => {
      btn.onclick = async () => {
        const id = btn.dataset.preview3d;
        const av = findAvatar(id);
        const mountEl = body.querySelector(`[data-stage="${id}"]`);
        if (cardPreviewSlug === id && cardCtrl) {
          cardCtrl.dispose();
          cardCtrl = null;
          cardPreviewSlug = "";
          mountEl.innerHTML = `<img src="${esc(av.poster_url)}" alt="${esc(av.name)} 3D robot preview" loading="lazy">`;
          btn.textContent = "Preview 3D";
          return;
        }
        if (cardCtrl && cardPreviewSlug) {
          const prevAv = findAvatar(cardPreviewSlug);
          const prevMount = body.querySelector(`[data-stage="${cardPreviewSlug}"]`);
          const prevBtn = body.querySelector(`[data-preview3d="${cardPreviewSlug}"]`);
          cardCtrl.dispose();
          cardCtrl = null;
          if (prevMount) prevMount.innerHTML = `<img src="${esc(prevAv.poster_url)}" alt="${esc(prevAv.name)} 3D robot preview" loading="lazy">`;
          if (prevBtn) prevBtn.textContent = "Preview 3D";
        }
        cardPreviewSlug = id;
        btn.disabled = true;
        btn.textContent = "Loading…";
        try {
          const lib = await load3DLib();
          if (cardPreviewSlug !== id || !mountEl.isConnected) return;
          cardCtrl = await lib.mountRobot3D(mountEl, {
            modelUrl: av.model_url,
            posterUrl: av.poster_url,
            alt: av.name,
            size: 132,
            accent: av.accent,
            idleAnimation: true,
            interactive: true,
            onError: () => toast(`Loaded poster fallback for ${av.name}.`),
          });
          btn.textContent = "Stop 3D";
        } finally {
          btn.disabled = false;
        }
      };
    });

    const pullFormState = () => {
      state.avatar_id = form.elements.avatar_id.value || state.avatar_id;
      state.avatar_size = form.elements.avatar_size.value || "medium";
      state.position = form.elements.position.value || "right";
      state.avatar_background = form.elements.avatar_background.value || "gradient";
      state.avatar_idle_animation = !!form.elements.avatar_idle_animation.checked;
      state.show_welcome_bubble = !!form.elements.show_welcome_bubble.checked;
      state.welcome_bubble_text = form.elements.welcome_bubble_text.value;
      state.title = form.elements.title.value;
      state.appearance = form.elements.appearance.value;
      state.color = form.elements.color.value;
      state.welcome = form.elements.welcome.value;
      syncPreview(false);
    };
    form.addEventListener("input", pullFormState);
    form.addEventListener("change", pullFormState);

    body.querySelector("#pv-desktop").onclick = () => {
      state.preview_mode = "desktop";
      syncPreview(false);
    };
    body.querySelector("#pv-mobile").onclick = () => {
      state.preview_mode = "mobile";
      syncPreview(false);
    };
    const togglePreviewChat = () => {
      state.preview_open = !state.preview_open;
      syncPreview(false);
    };
    body.querySelector("#pv-toggle-chat").onclick = togglePreviewChat;
    body.querySelector("#pv-launcher-btn").onclick = togglePreviewChat;

    form.onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const values = Object.fromEntries(fd);
      values.enabled = !!form.elements.enabled.checked;
      values.prechat = !!form.elements.prechat.checked;
      values.avatar_idle_animation = !!form.elements.avatar_idle_animation.checked;
      values.show_welcome_bubble = !!form.elements.show_welcome_bubble.checked;
      values.suggested_questions = (values.suggested_questions || "")
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 4);
      values.origins = values.origins
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (local) {
        values.origins = values.origins.filter(
          (o) => o.replace(/\/$/, "") !== demo,
        );
        if (
          values.demo ||
          (!c.origins.includes(demo) &&
            form.elements.origins.value
              .split(/\r?\n/)
              .some((o) => o.trim().replace(/\/$/, "") === demo))
        )
          values.origins.push(demo);
        delete values.demo;
      }
      values.logo = values.logo || null;
      draw(await call("", values, "PUT"));
      toast("Widget saved.");
    };

    syncPreview(true);

    if (!data.bot_id) return;
    body.querySelector("#copy").onclick = async () => {
      try {
        await navigator.clipboard.writeText(snippet);
        toast("Installation code copied.");
      } catch {
        body.querySelector("textarea[readonly]").select();
        toast("Select Copy to copy the code.");
      }
    };
    body.querySelector("#check").onclick = async () => draw(await call());
    body.querySelectorAll("[data-index]").forEach(
      (btn) =>
        (btn.onclick = async () =>
          draw(
            await call("/verify", {
              origin: c.origins[Number(btn.dataset.index)],
            }),
          )),
    );
  }

  try {
    draw(await call());
  } catch (err) {
    body.innerHTML = `<section class="panel"><div class="empty-state"><h3>Unable to load Website Widget settings</h3><p>${esc(err.message)}</p><button class="action" id="retry-widget">Try again</button></div></section>`;
    body.querySelector("#retry-widget").onclick = async () => draw(await call());
  }
}
