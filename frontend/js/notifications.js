export async function notificationsPage({ body, biz, api, esc, toast }) {
  const call = (suffix = "", data, method) =>
    api(
      "notifications" + suffix + (suffix === "/preferences" ? "" : "?business_id=" + biz.id),
      data,
      method,
    );

  const labels = {
    new_conversation: "New conversation started",
    new_lead: "New lead captured",
    unanswered_question: "AI unable to answer question",
    handoff_requested: "Human takeover requested",
    failed_message: "Channel message delivery failed",
    channel_disconnected: "Channel disconnected",
    knowledge_completed: "Knowledge processing completed",
    subscription_expiry: "Subscription expiry alerts",
    usage_limit: "Usage limit alerts",
    email_alerts: "Email notifications (when SMTP configured)",
  };

  async function load() {
    const [feed, prefs] = await Promise.all([call(""), call("/preferences")]);
    body.innerHTML = `<section class="panel">
      <div class="spread">
        <div>
          <h3>Workspace notifications</h3>
          <p class="m-0">${feed.unread} unread notification${feed.unread === 1 ? "" : "s"} for ${esc(biz.name)}.</p>
        </div>
        <button class="outline btn-sm" id="mark-all" ${feed.unread ? "" : "disabled"}>Mark all read</button>
      </div>
      <div class="notif-list mt-4">${
        feed.items.length
          ? feed.items
              .map(
                (n) => `<article class="notif-item ${n.read ? "read" : "unread"}" data-id="${n.id}">
                  <div class="notif-main">
                    <div class="notif-title-row">
                      <strong>${esc(n.title)}</strong>
                      ${n.read ? '<span class="pill neutral">Read</span>' : '<span class="pill">Unread</span>'}
                    </div>
                    <p class="notif-body">${esc(n.body)}</p>
                    <time class="notif-time">${new Date(n.at).toLocaleString()}</time>
                  </div>
                  <div class="notif-actions">
                    ${n.link ? `<a class="outline btn-sm" href="${esc(n.link)}">Open →</a>` : ""}
                    ${n.read ? "" : '<button class="outline btn-sm mark-one">Mark read</button>'}
                  </div>
                </article>`,
              )
              .join("")
          : '<div class="empty-state">No notifications yet.</div>'
      }</div>
    </section>
    <section class="panel mt-4">
      <h3>Notification preferences</h3>
      <p>Choose which workspace events trigger alerts.</p>
      <form id="pref-form" class="mt-2">
        <div class="fields">${Object.entries(labels)
          .map(
            ([k, label]) =>
              `<label class="check"><input type="checkbox" name="${k}" ${prefs[k] ? "checked" : ""}><span>${esc(label)}</span></label>`,
          )
          .join("")}</div>
        <button class="action mt-3">Save preferences</button>
      </form>
    </section>`;

    body.querySelector("#mark-all").onclick = async () => {
      await call("/read", { notification_id: null });
      toast("All notifications marked as read.");
      await load();
    };
    body.querySelectorAll(".mark-one").forEach((btn) => {
      const id = btn.closest("[data-id]").dataset.id;
      btn.onclick = async () => {
        await call("/read", { notification_id: id });
        await load();
      };
    });
    const form = body.querySelector("#pref-form");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const payload = {};
      for (const k of Object.keys(labels)) payload[k] = !!form.elements[k].checked;
      await call("/preferences", payload, "PUT");
      toast("Notification preferences saved.");
      await load();
    };
  }
  await load();
}
