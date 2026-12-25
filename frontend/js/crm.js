export async function crmPage({ body, biz, api, esc, field, toast, page, icon }) {
  const call = (path, data, method, params = {}) =>
    api(
      path + "?" + new URLSearchParams({ ...params, business_id: biz.id }),
      data,
      method,
    );
  const canManage = ["owner", "admin"].includes(biz.role);

  if (page === "unanswered") {
    let status = "open";
    async function load() {
      const [unans, faqs] = await Promise.all([
        call("unanswered", undefined, "GET", { status }),
        call("faqs"),
      ]);
      body.innerHTML = `<section class="panel">
        <div class="spread">
          <div>
            <h3>Unanswered questions</h3>
            <p class="m-0">Questions where AI lacked verified knowledge. Add an FAQ to queue automatic indexing.</p>
          </div>
          <select id="uq-status" aria-label="Filter status" style="width:auto;min-width:150px">
            <option value="open" ${status === "open" ? "selected" : ""}>Open</option>
            <option value="resolved" ${status === "resolved" ? "selected" : ""}>Resolved</option>
            <option value="dismissed" ${status === "dismissed" ? "selected" : ""}>Dismissed</option>
          </select>
        </div>
        <div id="uq-list" class="uq-list mt-4">${
          unans.items.length
            ? unans.items
                .map(
                  (u) => `<article class="uq-card" data-id="${u.id}">
                    <div class="uq-header">
                      <div class="uq-question">${esc(u.question)}</div>
                      <div class="uq-meta">
                        <span class="pill neutral">${esc(u.channel)}</span>
                        <span class="pill ${u.status === "resolved" ? "ok" : u.status === "dismissed" ? "neutral" : "warn"}">${esc(u.status)}</span>
                        <span>${new Date(u.at).toLocaleString()}</span>
                      </div>
                    </div>
                    ${u.conversation_id ? `<div class="mt-2"><a class="outline btn-sm" href="#inbox/${u.conversation_id}">View conversation →</a></div>` : ""}
                    ${
                      u.status === "resolved"
                        ? `<div class="mt-3 p-2 bg-white border rounded"><small><strong>Verified FAQ answer:</strong> ${esc(u.resolved_answer)}</small></div>`
                        : u.status === "open" && canManage
                          ? `<form class="uq-resolve mt-3">
                              <label>FAQ Answer<textarea name="answer" rows="3" required maxlength="3000" placeholder="Write the verified answer to add to your knowledge base…"></textarea></label>
                              <div class="uq-actions">
                                <button class="action btn-sm">Add FAQ & queue indexing</button>
                                <button type="button" class="outline btn-sm uq-dismiss">Dismiss</button>
                              </div>
                            </form>`
                          : ""
                    }
                  </article>`,
                )
                .join("")
            : '<div class="empty-state">No questions in this view.</div>'
        }</div>
      </section>
      <section class="panel mt-4">
        <h3>Business FAQs</h3>
        <p>Verified question-and-answer pairs indexed directly into your knowledge base.</p>
        ${
          canManage
            ? `<form id="faq-form" class="mb-4">
                ${field("question", "Question", "text", "")}
                <label>Answer<textarea name="answer" rows="2" required maxlength="3000"></textarea></label>
                <button class="action">Add FAQ & index</button>
              </form>`
            : ""
        }
        <div>${
          faqs.length
            ? faqs
                .map(
                  (f) => `<div class="rowline spread">
                    <div style="flex:1 1 260px;min-width:0"><strong>${esc(f.question)}</strong><div><small>${esc(f.answer)}</small></div></div>
                    ${canManage ? `<button class="danger btn-sm faq-del" data-id="${f.id}">Delete</button>` : ""}
                  </div>`,
                )
                .join("")
            : '<div class="empty-state">No FAQs added yet.</div>'
        }</div>
      </section>`;

      body.querySelector("#uq-status").onchange = (e) => {
        status = e.target.value;
        load();
      };
      body.querySelectorAll(".uq-resolve").forEach((form) => {
        const id = form.closest("[data-id]").dataset.id;
        form.onsubmit = async (e) => {
          e.preventDefault();
          const btn = form.querySelector("button");
          btn.disabled = true;
          try {
            await call(`unanswered/${id}/resolve`, {
              answer: form.elements.answer.value,
            });
            toast("FAQ added and queued for knowledge indexing.");
            await load();
          } finally {
            btn.disabled = false;
          }
        };
      });
      body.querySelectorAll(".uq-dismiss").forEach((btn) => {
        const id = btn.closest("[data-id]").dataset.id;
        btn.onclick = async () => {
          await call(`unanswered/${id}/dismiss`, {});
          toast("Question dismissed.");
          await load();
        };
      });
      const faqForm = body.querySelector("#faq-form");
      if (faqForm) {
        faqForm.onsubmit = async (e) => {
          e.preventDefault();
          const btn = faqForm.querySelector("button");
          btn.disabled = true;
          try {
            await call("faqs", Object.fromEntries(new FormData(faqForm)));
            toast("FAQ created and queued for indexing.");
            await load();
          } finally {
            btn.disabled = false;
          }
        };
      }
      body.querySelectorAll(".faq-del").forEach((btn) => {
        btn.onclick = async () => {
          await call("faqs/" + btn.dataset.id, undefined, "DELETE");
          toast("FAQ deleted.");
          await load();
        };
      });
    }
    return load();
  }

  const members = await api("businesses/" + biz.id + "/members");
  const memberOpts = members
    .map((m) => `<option value="${m.id}">${esc(m.name)}</option>`)
    .join("");
  const statuses = ["new", "contacted", "qualified", "converted", "lost"];
  let q = "",
    status = "",
    channel = "",
    offset = 0,
    timer;

  body.innerHTML = `<section class="panel">
    <div class="spread">
      <div><h3>Leads & CRM</h3><p>Manage customer enquiries captured by AI or added by your team.</p></div>
      <div class="lineup">
        <a class="outline" href="/api/v1/leads/export?business_id=${encodeURIComponent(biz.id)}" download="replypilot-leads.csv">${icon("download")} Export CSV</a>
      </div>
    </div>
    <div class="fields mt-3">
      <label>Search<input type="search" id="lead-q" placeholder="Name, email, phone, product…"></label>
      <label>Status<select id="lead-status"><option value="">All statuses</option>${statuses.map((s) => `<option value="${s}">${s}</option>`).join("")}</select></label>
      <label>Channel<select id="lead-channel"><option value="">All channels</option><option value="website">Website</option><option value="whatsapp">WhatsApp</option><option value="instagram">Instagram</option><option value="manual">Manual</option></select></label>
    </div>
    <details class="mt-3" id="new-lead-box">
      <summary class="action" style="display:inline-block;cursor:pointer">+ Add lead manually</summary>
      <form id="lead-create" class="mt-3">
        <div class="fields">
          ${field("name", "Name", "text", "", false)}
          ${field("email", "Email", "email", "", false)}
          ${field("phone", "Phone", "tel", "", false)}
          ${field("interested_product", "Interested product", "text", "", false)}
          ${field("interested_service", "Interested service", "text", "", false)}
          ${field("budget", "Budget", "text", "", false)}
          <label>Assign to<select name="assigned_to"><option value="">Unassigned</option>${memberOpts}</select></label>
        </div>
        <label>Enquiry details<textarea name="enquiry_details" rows="2" maxlength="2000"></textarea></label>
        <button class="action mt-2">Save lead</button>
      </form>
    </details>
  </section>
  <section class="panel mt-4">
    <div id="lead-list">Loading…</div>
    <div class="spread mt-3"><button class="outline" id="lead-prev">Previous</button><button class="outline" id="lead-next">Next</button></div>
  </section>`;

  async function refresh() {
    const data = await call("leads", undefined, "GET", {
      q,
      status,
      channel,
      offset,
    });
    const list = body.querySelector("#lead-list");
    list.innerHTML =
      data.items
        .map(
          (l) => `<article class="rowline" data-id="${l.id}">
            <div class="spread">
              <div>
                <strong>${esc(l.name || l.email || l.phone || "Lead " + l.id.slice(0, 6))}</strong>
                <span class="pill ms-2">${esc(l.channel)}</span>
                <span class="pill ms-1">${esc(l.source)}</span>
                <div><small>${esc([l.email, l.phone, l.budget ? "Budget: " + l.budget : ""].filter(Boolean).join(" · ") || "No contact details")}</small></div>
                ${l.interested_product || l.interested_service ? `<div><small>Interest: ${esc([l.interested_product, l.interested_service].filter(Boolean).join(" / "))}</small></div>` : ""}
                ${l.enquiry_details ? `<p class="mt-1 mb-1"><small>${esc(l.enquiry_details)}</small></p>` : ""}
                ${l.conversation_id ? `<a href="#inbox/${l.conversation_id}"><small>Open conversation →</small></a>` : ""}
              </div>
              <div class="lead-controls">
                <select class="l-status" aria-label="Lead status">${statuses.map((s) => `<option value="${s}" ${l.status === s ? "selected" : ""}>${s}</option>`).join("")}</select>
                <select class="l-assign" aria-label="Assign agent"><option value="">Unassigned</option>${members.map((m) => `<option value="${m.id}" ${l.assigned_to === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select>
              </div>
            </div>
            <details class="mt-2 l-act-box">
              <summary><small>Follow-up notes & activity</small></summary>
              <div class="l-acts mt-2"><small>Loading…</small></div>
              <form class="l-note mt-2 lineup">
                <input name="text" required maxlength="1500" placeholder="Add follow-up note…">
                <button class="outline">Add note</button>
              </form>
            </details>
          </article>`,
        )
        .join("") || "<p>No leads match the current filters.</p>";

    body.querySelector("#lead-prev").disabled = !offset;
    body.querySelector("#lead-next").disabled = !data.more;

    list.querySelectorAll("[data-id]").forEach((card) => {
      const id = card.dataset.id;
      card.querySelector(".l-status").onchange = async (e) => {
        await call(`leads/${id}`, { status: e.target.value }, "PUT");
        toast("Lead status updated.");
      };
      card.querySelector(".l-assign").onchange = async (e) => {
        await call(
          `leads/${id}`,
          { assigned_to: e.target.value || null },
          "PUT",
        );
        toast("Lead assignment updated.");
      };
      const actBox = card.querySelector(".l-act-box");
      const loadActs = async () => {
        const rows = await call(`leads/${id}/activities`);
        card.querySelector(".l-acts").innerHTML =
          rows
            .map(
              (a) =>
                `<div><small><strong>${esc(a.actor)}</strong> (${esc(a.kind)}) · ${new Date(a.at).toLocaleString()}: ${esc(a.detail)}</small></div>`,
            )
            .join("") || "<small>No activity yet.</small>";
      };
      actBox.ontoggle = () => {
        if (actBox.open) loadActs();
      };
      card.querySelector(".l-note").onsubmit = async (e) => {
        e.preventDefault();
        const f = e.target;
        await call(`leads/${id}/notes`, { text: f.elements.text.value });
        f.reset();
        toast("Follow-up note added.");
        await loadActs();
      };
    });
  }

  body.querySelector("#lead-create").onsubmit = async (e) => {
    e.preventDefault();
    const vals = Object.fromEntries(new FormData(e.target));
    if (!vals.assigned_to) vals.assigned_to = null;
    await call("leads", vals);
    e.target.reset();
    body.querySelector("#new-lead-box").open = false;
    toast("Lead saved.");
    offset = 0;
    await refresh();
  };
  body.querySelector("#lead-q").oninput = (e) => {
    q = e.target.value;
    offset = 0;
    clearTimeout(timer);
    timer = setTimeout(refresh, 220);
  };
  body.querySelector("#lead-status").onchange = (e) => {
    status = e.target.value;
    offset = 0;
    refresh();
  };
  body.querySelector("#lead-channel").onchange = (e) => {
    channel = e.target.value;
    offset = 0;
    refresh();
  };
  body.querySelector("#lead-prev").onclick = () => {
    offset = Math.max(0, offset - 50);
    refresh();
  };
  body.querySelector("#lead-next").onclick = () => {
    offset += 50;
    refresh();
  };
  await refresh();
}
