export async function inbox({
  body,
  biz,
  api,
  esc,
  field,
  toast,
  page,
  me,
  icon,
}) {
  const $ = (s) => body.querySelector(s);
  const call = (path, data, method, filters = {}) =>
    api(
      path + "?" + new URLSearchParams({ ...filters, business_id: biz.id }),
      data,
      method,
    );
  const name = (c) =>
    c.name ||
    c.email ||
    c.phone ||
    c.provided ||
    "Visitor " + c.conversation_id.slice(0, 6);
  const when = (s) =>
    new Date(s).toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  const avatar = (c) =>
    `<span class="portrait">${esc(name(c).slice(0, 1).toUpperCase())}</span>`;
  const chIcon = (ch) =>
    icon(ch === "whatsapp" ? "whatsapp" : ch === "instagram" ? "instagram" : "globe2");
  let offset = 0,
    timer;
  if (page === "contacts") {
    body.innerHTML = `<section class="panel"><label>Find a contact<input type="search" placeholder="Name, email or phone"></label><div id="directory">Loading…</div><div class="spread"><button id="prev" class="outline">Previous</button><button id="next" class="outline">Next</button></div></section>`;
    const directoryBox = $("#directory");
    let version = 0;
    async function directory() {
      if (!directoryBox.isConnected) return;
      const n = ++version;
      const people = await call("contacts", undefined, "GET", {
        q: $("input").value,
        offset,
      });
      if (n !== version || !directoryBox.isConnected) return;
      $("#directory").innerHTML =
        people
          .map(
            (c) =>
              `<a href="#inbox/${c.conversation_id}" class="spread rowline"><span class="lineup">${avatar(c)}<span><strong>${esc(name(c))}</strong><br><small>${esc([c.email, c.phone].filter(Boolean).join(" · ") || "Website visitor")}</small></span></span><small>Last activity · ${when(c.last)} ${icon("arrow-right")}</small></a>`,
          )
          .join("") || "<p>No contacts found.</p>";
      $("#prev").disabled = !offset;
      $("#next").disabled = people.length < 40;
    }
    $("input").oninput = () => {
      offset = 0;
      clearTimeout(timer);
      timer = setTimeout(directory, 250);
    };
    $("#prev").onclick = () => {
      offset = Math.max(0, offset - 40);
      directory();
    };
    $("#next").onclick = () => {
      offset += 40;
      directory();
    };
    return directory();
  }
  const route = location.hash;
  const members = await api("businesses/" + biz.id + "/members");
  if (!body.isConnected || route !== location.hash) return;
  const options = members
    .map(
      (m) =>
        `<option value="${m.id}">${esc(m.name)}${m.id === me.id ? " (you)" : ""} · ${esc(m.role)}</option>`,
    )
    .join("");
  const status = { ai: "AI active", human: "Human support", closed: "Closed" };
  body.closest(".content").classList.add("mailroom");
  body.innerHTML = `<div class="mailbox" data-pane="list">
 <div class="folders"><div class="filters">
 <div class="spread"><strong>Conversations</strong><small id="live">Connecting…</small></div>
 <input id="search" type="search" maxlength="120" aria-label="Search conversations" placeholder="Search messages or contacts">
 <div class="lineup"><select id="status" aria-label="Status"><option value="">All chats</option><option value="open">Open</option><option value="unread">Unread</option><option value="human">Human support</option><option value="ai">AI active</option><option value="assigned">Assigned</option><option value="priority">Priority</option><option value="closed">Closed</option></select>
 <button class="outline" id="filter" aria-label="More filters">${icon("sliders")}</button></div>
 <div id="extra" hidden><select id="agent" aria-label="Agent"><option value="">All agents</option><option value="none">Unassigned</option>${options}</select><select id="channel" aria-label="Channel"><option value="">All channels</option><option value="website">Website</option><option value="whatsapp">WhatsApp</option><option value="instagram">Instagram</option></select><label>Activity day (UTC)<input type="date" id="day"></label></div></div>
 <div id="chats">Loading…</div><div class="spread pager"><button id="prev">← Previous</button><button id="next">Next →</button></div></div>
 <section id="conversation"><div class="empty-mail">${icon("chat-square-dots")}<h3>Choose a conversation</h3><p>See the message history and reply here.</p></div></section>
 <section id="profile"><div class="empty-mail">${icon("person-lines-fill")}<h3>Contact details</h3><p>Open a chat to view the contact and assignment.</p></div></section></div>`;
  const box = $(".mailbox");
  let disposed = false;
  const active = () => !disposed && box.isConnected;
  const requested = location.hash.split("/")[1];
  let selected = /^[0-9a-f-]{36}$/.test(requested) ? requested : "",
    socket,
    retry,
    sync,
    typing,
    latest = 0,
    lastTyping = 0,
    opened = "",
    transcript = "",
    details = "",
    showing = [],
    requestId = "",
    historyStart = 0;
  let drafts = new Map(),
    first = true;
  const pane = (v) => (box.dataset.pane = v);
  const path = (id, suffix = "") => "conversations/" + id + suffix;
  const key = () => ({
    q: $("#search").value,
    status: $("#status").value,
    agent: $("#agent").value,
    channel: $("#channel").value,
    offset,
    ...($("#day").value ? { day: $("#day").value } : {}),
  });
  function list(data) {
    $("#prev").disabled = !offset;
    $("#next").disabled = !data.more;
    $(".pager").hidden = !offset && !data.more;
    $("#chats").innerHTML =
      data.items
        .map(
          (t) =>
            `<button data-thread="${t.id}" class="mail-item ${t.id === selected ? "chosen" : ""}">${avatar(t.contact)}<span><b>${esc(name(t.contact))}</b><span>${esc(t.preview)}</span><small>${chIcon(t.channel)} ${esc(t.channel)} · ${status[t.status]} ${t.priority ? "★" : ""}</small></span><span><small>${when(t.updated)}</small>${t.unread ? `<em>${t.unread}</em>` : ""}</span></button>`,
        )
        .join("") || '<p class="p-3">No matching conversations.</p>';
    $("#chats")
      .querySelectorAll("button")
      .forEach(
        (b) =>
          (b.onclick = () => {
            selected = b.dataset.thread;
            pane("chat");
            refresh();
          }),
      );
  }
  function build(t) {
    const id = t.id;
    opened = id;
    transcript = details = "";
    historyStart = 0;
    $("#conversation").innerHTML =
      `<div class="chat-top"><button class="back" aria-label="Back to conversations">${icon("arrow-left")}</button><div class="identity"></div><button id="profileButton" aria-label="Contact details">${icon("person-lines-fill")}</button></div><div class="spread controls"></div>
 <div class="messages" role="log"></div><small id="typing" role="status"></small>
 <form id="composer"><textarea aria-label="Reply" placeholder="Write a reply…" rows="2" maxlength="1200" required></textarea><div class="spread"><small>Reply as ${esc(me.name)} · pauses AI</small><button class="action">Send ${icon("send")}</button></div></form>
 <form id="tpl-composer" hidden><div class="lineup"><input name="template_name" placeholder="Approved WhatsApp template name" maxlength="120" required><input name="language_code" value="en_US" placeholder="en_US" maxlength="20" required><button class="action">Send template</button></div></form>`;
    $("#profile").innerHTML =
      `<div class="spread"><h3>Contact</h3><button id="hideProfile" aria-label="Back to chat">${icon("x-lg")}</button></div>
 <div id="summary"></div>
 <button class="outline w-100 mb-3" id="save-lead">Save as lead</button>
 <label>Assigned to<select id="assign" ${biz.role === "agent" ? "disabled" : ""}><option value="">Unassigned</option>${options}</select></label>
 <details id="edit"><summary>Edit contact</summary><form>${field("name", "Name", "text", "", false)}${field("email", "Email", "email", "", false)}${field("phone", "Phone", "tel", "", false)}<label>Contact notes<textarea name="notes" maxlength="2000"></textarea></label><button class="outline">Save contact</button></form></details>
 <form id="labels"><label class="check"><input type="checkbox" name="priority">Priority</label><label>Tags<input name="tags" maxlength="240" placeholder="e.g. delivery, returns"></label><button class="outline">Save tags</button></form>
 <h3>Internal notes</h3><form id="note"><label><textarea placeholder="Visible to the team only" name="text" required maxlength="1200"></textarea></label><button class="outline">Add note</button></form><div id="notes"></div>`;
    $(".back").onclick = () => pane("list");
    $("#profileButton").onclick = () => pane("profile");
    $("#hideProfile").onclick = () => pane("chat");
    const compose = $("#composer"),
      input = compose.querySelector("textarea");
    input.value = drafts.get(id) || "";
    input.oninput = () => {
      drafts.set(id, input.value);
      requestId = "";
      if (socket?.readyState === 1 && Date.now() - lastTyping > 1100) {
        socket.send(JSON.stringify({ event: "typing", thread: id }));
        lastTyping = Date.now();
      }
    };
    input.onkeydown = (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        if (!compose.querySelector("button").disabled) compose.requestSubmit();
      }
    };
    compose.onsubmit = async (e) => {
      e.preventDefault();
      if (!input.value.trim()) return;
      const button = compose.querySelector("button");
      input.readOnly = true;
      button.disabled = true;
      try {
        requestId ||= crypto.randomUUID();
        await call(path(id, "/messages"), {
          text: input.value,
          request_id: requestId,
        });
        input.value = "";
        drafts.delete(id);
        requestId = "";
        await refresh();
      } finally {
        button.disabled = false;
        input.readOnly = false;
        input.focus();
      }
    };
    const tpl = $("#tpl-composer");
    tpl.onsubmit = async (e) => {
      e.preventDefault();
      const btn = tpl.querySelector("button");
      btn.disabled = true;
      try {
        await call(path(id, "/template"), {
          template_name: tpl.elements.template_name.value.trim(),
          language_code: tpl.elements.language_code.value.trim() || "en_US",
          request_id: crypto.randomUUID(),
        });
        tpl.elements.template_name.value = "";
        toast("Template message sent.");
        await refresh();
      } finally {
        btn.disabled = false;
      }
    };
    $("#assign").onchange = async (e) => {
      try {
        await call(path(id, "/assign"), { user_id: e.target.value || null });
        toast("Assignment saved.");
      } finally {
        refresh();
      }
    };
    $("#save-lead").onclick = async () => {
      const form = $("#edit form");
      await call("leads", {
        name: form.elements.name.value,
        email: form.elements.email.value,
        phone: form.elements.phone.value,
        enquiry_details: form.elements.notes.value || "Captured from inbox conversation",
        conversation_id: id,
        channel: $(".identity small").textContent.includes("whatsapp")
          ? "whatsapp"
          : $(".identity small").textContent.includes("instagram")
            ? "instagram"
            : "website",
      });
      toast("Saved to Leads & CRM.");
    };
    for (const [selector, suffix] of [
      ["#edit form", "contact"],
      ["#labels", "labels"],
      ["#note", "notes"],
    ]) {
      const form = $(selector);
      form.oninput = () => (form.dataset.dirty = "yes");
      form.onsubmit = async (e) => {
        e.preventDefault();
        const values = Object.fromEntries(new FormData(form));
        if (suffix === "labels") values.priority = !!values.priority;
        const btn = form.querySelector("button");
        btn.disabled = true;
        try {
          await call(
            path(id, "/" + suffix),
            values,
            suffix === "notes" ? "POST" : "PUT",
          );
          form.dataset.dirty = "";
          if (suffix === "notes") form.reset();
          if (suffix === "contact") $("#edit").open = false;
          toast("Saved.");
          await refresh();
        } finally {
          btn.disabled = false;
        }
      };
    }
  }
  function update(t) {
    const c = t.contact;
    if (opened !== t.id) build(t);
    const raw = JSON.stringify(t);
    if (raw === details) return;
    details = raw;
    $(".identity").innerHTML =
      `${avatar(c)}<span><b>${esc(name(c))}</b><small>${chIcon(t.channel)} ${esc(t.channel)} · ${status[t.status]}</small></span>`;
    const action = (key, label, disabled = false) =>
      `<button class="outline" data-action="${key}" ${disabled ? 'disabled title="Enable the assistant first"' : ""}>${label}</button>`;
    $(".controls").innerHTML =
      t.status === "closed"
        ? action("reopen", "Reopen")
        : (t.status === "ai"
            ? action("takeover", "Take over")
            : action("resume-ai", "Resume AI", !t.enabled)) +
          action("close", "Close");
    $(".controls")
      .querySelectorAll("button")
      .forEach(
        (b) =>
          (b.onclick = async () => {
            b.disabled = true;
            try {
              await call(path(t.id, "/" + b.dataset.action), {});
              await refresh();
            } finally {
              b.disabled = false;
            }
          }),
      );
    $("#composer").hidden = t.status === "closed" || t.expired;
    $("#tpl-composer").hidden = !(t.channel === "whatsapp" && t.expired && t.status !== "closed");
    $("#typing").textContent = t.expired
      ? t.channel === "whatsapp"
        ? "24-hour WhatsApp customer service window expired"
        : t.channel === "instagram"
          ? "24-hour Instagram messaging window expired"
          : "Visitor session expired"
      : t.pending
        ? "AI is preparing a reply…"
        : "";
    $("#assign").value = t.assigned || "";
    $("#summary").innerHTML =
      `<strong>${esc(name(c))}</strong><p>${esc([c.email, c.phone, c.provided].filter((x, i, a) => x && a.indexOf(x) === i).join(" · ") || "No contact information shared")}</p><small>${esc(t.origin)}<br>First seen ${when(c.first)}</small>`;
    const profile = $("#edit form"),
      labels = $("#labels");
    if (!profile.dataset.dirty)
      for (const k of ["name", "email", "phone", "notes"])
        profile.elements[k].value = c[k];
    if (!labels.dataset.dirty) {
      labels.elements.priority.checked = t.priority;
      labels.elements.tags.value = t.tags;
    }
    $("#notes").innerHTML = t.notes
      .map(
        (n) =>
          `<div><small>${esc(n.author)} · ${when(n.at)}</small><div>${esc(n.text)}</div></div>`,
      )
      .join("");
  }
  function renderMessages(rows, id, older = false) {
    const area = $(".messages"),
      data = JSON.stringify(rows);
    if (!older && transcript === data) return;
    if (!older) transcript = data;
    const prior = area.scrollHeight;
    if (!older) showing = rows;
    else showing = [...rows, ...showing];
    historyStart = showing[0]?.position;
    area.innerHTML =
      (historyStart > 1
        ? '<button class="outline" id="earlier">Earlier messages</button>'
        : "") +
      showing
        .map(
          (m) =>
            `<div class="mail-msg ${m.sender}"><small>${esc(m.author || { visitor: "Visitor", assistant: "AI assistant", agent: "Support team" }[m.sender])} · ${when(m.at)}${m.helpful === null ? "" : m.helpful ? " · Helpful" : " · Unhelpful"}${m.delivery_status && m.sender !== "visitor" ? " · " + esc(m.delivery_status) : ""}${m.status_error ? " (" + esc(m.status_error) + ")" : ""}</small><div>${esc(m.text)}</div></div>`,
        )
        .join("");
    if ($("#earlier"))
      $("#earlier").onclick = async () => {
        const rows = await call(path(id, "/messages"), undefined, "GET", {
          before: historyStart,
        });
        if (active() && id === selected) renderMessages(rows, id, true);
      };
    area.scrollTop = older ? area.scrollHeight - prior : area.scrollHeight;
  }
  async function refresh() {
    if (!active()) return;
    const n = ++latest;
    try {
      const data = await call("conversations", undefined, "GET", key());
      if (n !== latest || !active()) return;
      if (first && !selected && innerWidth > 760)
        selected = data.items[0]?.id || "";
      if (first && requested && selected) pane("chat");
      first = false;
      list(data);
      if (!selected) return;
      const id = selected;
      const t = await call(path(id));
      if (n !== latest || !active()) return;
      const messages = await call(path(id, "/messages"));
      if (n !== latest || !active()) return;
      update(t);
      renderMessages(messages, id);
      const row = data.items.find((i) => i.id === id);
      if (
        row?.unread &&
        document.visibilityState === "visible" &&
        (innerWidth > 760 || box.dataset.pane === "chat")
      ) {
        await call(path(id, "/read"), { position: t.sequence });
        if (n === latest && active()) {
          row.unread = 0;
          list(data);
        }
      }
    } catch (err) {
      if (n === latest && active()) {
        toast(err.message);
        if (!opened) $("#chats").textContent = "Unable to open conversations.";
      }
    }
  }
  $("#filter").onclick = () => ($("#extra").hidden = !$("#extra").hidden);
  for (const id of ["search", "status", "agent", "channel", "day"])
    $("#" + id).oninput = () => {
      offset = 0;
      clearTimeout(timer);
      timer = setTimeout(refresh, 180);
    };
  $("#prev").onclick = () => {
    offset = Math.max(0, offset - 40);
    refresh();
  };
  $("#next").onclick = () => {
    offset += 40;
    refresh();
  };
  function connect() {
    if (!active()) return;
    const ws = (socket = new WebSocket(
      location.origin.replace(/^http/, "ws") + "/api/v1/events",
    ));
    ws.onopen = () => ws.send(JSON.stringify({ business_id: biz.id }));
    ws.onmessage = (e) => {
      if (!active()) return;
      const msg = JSON.parse(e.data);
      if (msg.event === "ready") $("#live").textContent = "● Live";
      if (msg.event === "typing" && msg.thread === opened && $("#typing")) {
        clearTimeout(typing);
        $("#typing").textContent = "Visitor is typing…";
        typing = setTimeout(() => {
          if ($("#typing")?.textContent === "Visitor is typing…")
            $("#typing").textContent = "";
        }, 2500);
      }
      if (["ready", "changed"].includes(msg.event)) {
        clearTimeout(sync);
        sync = setTimeout(refresh, 100);
      }
    };
    ws.onclose = () => {
      if (active() && socket === ws) {
        $("#live").textContent = "Reconnecting…";
        refresh();
        retry = setTimeout(connect, 3000);
      }
    };
  }
  const cleanup = () => {
    disposed = true;
    latest++;
    clearTimeout(typing);
    if (socket) socket.onclose = socket.onmessage = socket.onopen = null;
    clearInterval(poll);
    clearTimeout(retry);
    clearTimeout(sync);
    clearTimeout(timer);
    socket?.close();
    window.removeEventListener("hashchange", cleanup);
    window.removeEventListener("focus", refresh);
  };
  const poll = setInterval(() => {
    if (!active()) cleanup();
    else if (!document.hidden) refresh();
  }, 15000);
  window.addEventListener("hashchange", cleanup);
  window.addEventListener("focus", refresh);
  connect();
  await refresh();
}
