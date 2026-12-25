export async function channelsPage({ body, biz, api, esc, field, toast, icon }) {
  const canManage = ["owner", "admin"].includes(biz.role);
  const call = (suffix = "", data, method, params = {}) =>
    api(
      "channels" +
        suffix +
        "?" +
        new URLSearchParams({ ...params, business_id: biz.id }),
      data,
      method,
    );
  const badge = (s) =>
    ({
      connected: "Connected",
      configured: "Configured",
      error: "Attention required",
      disconnected: "Disconnected",
      unconfigured: "Unconfigured",
    })[s] || s;

  function draw(data) {
    const wa = data.whatsapp,
      ig = data.instagram,
      web = data.website;
    body.innerHTML = `<div class="grid3">
      <article class="panel">
        <div class="spread"><strong>${icon("globe2")} Website widget</strong><span class="pill">${esc(badge(web.status))}</span></div>
        <p class="mt-2">${esc(web.display_identifier || "No verified website domains yet.")}</p>
        ${biz.role === "owner" ? '<a class="outline" href="#website">Configure widget →</a>' : ""}
      </article>
      <article class="panel">
        <div class="spread"><strong>${icon("whatsapp")} WhatsApp Business</strong><span class="pill">${esc(badge(wa.status))}</span></div>
        <p class="mt-2">${esc(wa.display_identifier ? `${wa.display_identifier}${wa.verified_name ? " · " + wa.verified_name : ""}` : "Not connected. Supply official Meta Cloud API credentials below.")}</p>
      </article>
      <article class="panel">
        <div class="spread"><strong>${icon("instagram")} Instagram Professional</strong><span class="pill">${esc(badge(ig.status))}</span></div>
        <p class="mt-2">${esc(ig.display_identifier || "Not connected. Requires an Instagram Professional (Business/Creator) account.")}</p>
      </article>
    </div>
    ${
      !canManage
        ? '<section class="panel mt-4"><p>Only business owners and admins can manage channel credentials.</p></section>'
        : `<section class="panel mt-4" id="wa-panel">
        <div class="spread">
          <div>
            <h3>WhatsApp Business Cloud API</h3>
            <p>Connect an official Meta WhatsApp Business Account (WABA) and Phone Number ID. Tokens are verified with Meta Graph API and encrypted at rest.</p>
          </div>
          <span class="pill">${esc(badge(wa.status))}</span>
        </div>
        ${
          wa.server_configured
            ? `<div class="mb-3"><button class="outline" id="wa-oauth">${icon("box-arrow-up-right")} Launch Meta Embedded Signup / OAuth</button></div>`
            : `<p class="mb-3"><small>Server Meta OAuth is unconfigured (set <code>META_APP_ID</code> and <code>META_APP_SECRET</code> in backend environment to enable OAuth and webhook signature verification, or supply your App Secret below).</small></p>`
        }
        <div class="rowline mb-3">
          <strong>Meta Webhook Callback URL</strong>
          <div class="lineup mt-1">
            <input type="text" readonly value="${esc(wa.webhook_url || "")}" id="wa-webhook-url">
            <button class="outline" type="button" id="copy-wa-webhook">Copy</button>
          </div>
          <small>Subscribe to the <code>messages</code> webhook field in Meta App Dashboard. Verify token configured: ${wa.verify_token_configured ? "Yes" : "No (set WHATSAPP_VERIFY_TOKEN or enter one below)"}.</small>
        </div>
        ${
          wa.status === "connected"
            ? `<div class="rowline mb-3">
                <div class="spread">
                  <div>
                    <strong>${esc(wa.display_identifier)}</strong>
                    <div><small>WABA ID: ${esc(wa.waba_id)} · Phone Number ID: ${esc(wa.phone_number_id)}${wa.quality_rating ? " · Quality: " + esc(wa.quality_rating) : ""}</small></div>
                    ${wa.last_event_at ? `<div><small>Last event: ${new Date(wa.last_event_at).toLocaleString()}</small></div>` : ""}
                    ${wa.last_error ? `<div class="text-danger"><small>Last error: ${esc(wa.last_error)}</small></div>` : ""}
                  </div>
                  <div class="lineup">
                    <button class="outline" id="wa-toggle">${wa.enabled ? "Pause AI replies" : "Enable AI replies"}</button>
                    <button class="danger" id="wa-disconnect">Disconnect</button>
                  </div>
                </div>
              </div>`
            : wa.last_error
              ? `<p class="text-danger"><small>Last connection error: ${esc(wa.last_error)}</small></p>`
              : ""
        }
        <form id="wa-form">
          <div class="fields">
            ${field("waba_id", "WhatsApp Business Account ID (WABA ID)", "text", wa.waba_id || "")}
            ${field("phone_number_id", "Phone Number ID", "text", wa.phone_number_id || "")}
            ${field("access_token", "Meta Cloud API Access Token", "password", "", true)}
            ${field("verify_token", "Webhook Verify Token (optional if set in .env)", "text", "", false)}
            ${field("app_secret", "Meta App Secret (optional if META_APP_SECRET is set)", "password", "", false)}
          </div>
          <label class="check"><input type="checkbox" name="enabled" ${wa.status !== "connected" || wa.enabled ? "checked" : ""}>Enable automatic AI replies on WhatsApp</label>
          <button class="action mt-2">${wa.status === "connected" ? "Update & verify WhatsApp connection" : "Verify & connect WhatsApp"}</button>
        </form>
        ${
          wa.recent_events?.length
            ? `<div class="mt-4"><h4>Recent WhatsApp events</h4>${wa.recent_events
                .map(
                  (ev) =>
                    `<div class="rowline spread"><span><strong>${esc(ev.event_type)}</strong> · <small>${esc(ev.detail)}</small></span><small>${esc(ev.status)} · ${new Date(ev.at).toLocaleString()}</small></div>`,
                )
                .join("")}</div>`
            : ""
        }
      </section>
      <section class="panel mt-4" id="ig-panel">
        <div class="spread">
          <div>
            <h3>Instagram Messaging API (Professional Accounts)</h3>
            <p>Supports Instagram Business and Creator accounts connected to a Facebook Page with messaging permissions enabled. Personal Instagram accounts are not supported by Meta.</p>
          </div>
          <span class="pill">${esc(badge(ig.status))}</span>
        </div>
        ${
          ig.server_configured
            ? `<div class="mb-3"><button class="outline" id="ig-oauth">${icon("box-arrow-up-right")} Connect with Meta Instagram OAuth</button></div>`
            : `<p class="mb-3"><small>Server Meta OAuth is unconfigured (set <code>META_APP_ID</code> and <code>META_APP_SECRET</code> in backend environment, or supply your App Secret below).</small></p>`
        }
        <div class="rowline mb-3">
          <strong>Instagram Webhook Callback URL</strong>
          <div class="lineup mt-1">
            <input type="text" readonly value="${esc(ig.webhook_url || "")}" id="ig-webhook-url">
            <button class="outline" type="button" id="copy-ig-webhook">Copy</button>
          </div>
          <small>Subscribe to the <code>messages</code> field under Instagram in Meta App Dashboard. Verify token configured: ${ig.verify_token_configured ? "Yes" : "No (set INSTAGRAM_VERIFY_TOKEN or enter one below)"}.</small>
        </div>
        ${
          ig.status === "connected"
            ? `<div class="rowline mb-3">
                <div class="spread">
                  <div>
                    <strong>${esc(ig.display_identifier)}</strong>
                    <div><small>IG Account ID: ${esc(ig.account_id)}${ig.page_id ? " · Page ID: " + esc(ig.page_id) : ""}</small></div>
                    ${ig.last_event_at ? `<div><small>Last event: ${new Date(ig.last_event_at).toLocaleString()}</small></div>` : ""}
                    ${ig.last_error ? `<div class="text-danger"><small>Last error: ${esc(ig.last_error)}</small></div>` : ""}
                  </div>
                  <div class="lineup">
                    <button class="outline" id="ig-toggle">${ig.enabled ? "Pause AI replies" : "Enable AI replies"}</button>
                    <button class="danger" id="ig-disconnect">Disconnect</button>
                  </div>
                </div>
              </div>`
            : ig.last_error
              ? `<p class="text-danger"><small>Last connection error: ${esc(ig.last_error)}</small></p>`
              : ""
        }
        <form id="ig-form">
          <div class="fields">
            ${field("ig_account_id", "Instagram Professional Account ID", "text", ig.account_id || "")}
            ${field("page_id", "Linked Facebook Page ID (optional)", "text", ig.page_id || "", false)}
            ${field("access_token", "Meta Graph API Access Token", "password", "", true)}
            ${field("verify_token", "Webhook Verify Token (optional if set in .env)", "text", "", false)}
            ${field("app_secret", "Meta App Secret (optional if META_APP_SECRET is set)", "password", "", false)}
          </div>
          <label class="check"><input type="checkbox" name="enabled" ${ig.status !== "connected" || ig.enabled ? "checked" : ""}>Enable automatic AI replies on Instagram DMs</label>
          <button class="action mt-2">${ig.status === "connected" ? "Update & verify Instagram connection" : "Verify & connect Instagram"}</button>
        </form>
        ${
          ig.recent_events?.length
            ? `<div class="mt-4"><h4>Recent Instagram events</h4>${ig.recent_events
                .map(
                  (ev) =>
                    `<div class="rowline spread"><span><strong>${esc(ev.event_type)}</strong> · <small>${esc(ev.detail)}</small></span><small>${esc(ev.status)} · ${new Date(ev.at).toLocaleString()}</small></div>`,
                )
                .join("")}</div>`
            : ""
        }
      </section>`
    }`;

    if (!canManage) return;

    body.querySelector("#copy-wa-webhook").onclick = async () => {
      try {
        await navigator.clipboard.writeText(wa.webhook_url);
        toast("Webhook URL copied.");
      } catch {
        body.querySelector("#wa-webhook-url").select();
      }
    };

    const oauthBtn = body.querySelector("#wa-oauth");
    if (oauthBtn) {
      oauthBtn.onclick = async () => {
        const res = await call("/whatsapp/oauth-url", undefined, "GET", {
          redirect_uri: location.origin + "/#channels",
        });
        location.href = res.url;
      };
    }

    const toggleBtn = body.querySelector("#wa-toggle");
    if (toggleBtn) {
      toggleBtn.onclick = async () => {
        await call("/whatsapp/toggle", { enabled: !wa.enabled });
        toast(wa.enabled ? "WhatsApp AI replies paused." : "WhatsApp AI replies enabled.");
        draw(await call());
      };
    }

    const discBtn = body.querySelector("#wa-disconnect");
    if (discBtn) {
      discBtn.onclick = async () => {
        if (!confirm("Disconnect WhatsApp Business from this workspace?")) return;
        await call("/whatsapp/disconnect", {});
        toast("WhatsApp Business disconnected.");
        draw(await call());
      };
    }

    const form = body.querySelector("#wa-form");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button");
      btn.disabled = true;
      try {
        const values = Object.fromEntries(new FormData(form));
        values.enabled = !!values.enabled;
        await call("/whatsapp/connect", values);
        toast("WhatsApp Business verified and connected.");
        draw(await call());
      } finally {
        btn.disabled = false;
      }
    };

    body.querySelector("#copy-ig-webhook").onclick = async () => {
      try {
        await navigator.clipboard.writeText(ig.webhook_url);
        toast("Instagram webhook URL copied.");
      } catch {
        body.querySelector("#ig-webhook-url").select();
      }
    };

    const igOauthBtn = body.querySelector("#ig-oauth");
    if (igOauthBtn) {
      igOauthBtn.onclick = async () => {
        const res = await call("/instagram/oauth-url", undefined, "GET", {
          redirect_uri: location.origin + "/#channels",
        });
        location.href = res.url;
      };
    }

    const igToggleBtn = body.querySelector("#ig-toggle");
    if (igToggleBtn) {
      igToggleBtn.onclick = async () => {
        await call("/instagram/toggle", { enabled: !ig.enabled });
        toast(ig.enabled ? "Instagram AI replies paused." : "Instagram AI replies enabled.");
        draw(await call());
      };
    }

    const igDiscBtn = body.querySelector("#ig-disconnect");
    if (igDiscBtn) {
      igDiscBtn.onclick = async () => {
        if (!confirm("Disconnect Instagram Professional from this workspace?")) return;
        await call("/instagram/disconnect", {});
        toast("Instagram disconnected.");
        draw(await call());
      };
    }

    const igForm = body.querySelector("#ig-form");
    igForm.onsubmit = async (e) => {
      e.preventDefault();
      const btn = igForm.querySelector("button");
      btn.disabled = true;
      try {
        const values = Object.fromEntries(new FormData(igForm));
        values.enabled = !!values.enabled;
        await call("/instagram/connect", values);
        toast("Instagram Professional verified and connected.");
        draw(await call());
      } finally {
        btn.disabled = false;
      }
    };
  }

  draw(await call());
}
