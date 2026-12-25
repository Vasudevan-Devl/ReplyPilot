export async function billingPage({ body, biz, api, esc, toast }) {
  const call = (suffix, data, method) =>
    api(
      "billing/" +
        suffix +
        (suffix === "plans" ? "" : "?business_id=" + biz.id),
      data,
      method,
    );

  const fmtDate = (iso) =>
    iso
      ? new Date(iso).toLocaleDateString("en-IN", {
          day: "numeric",
          month: "short",
          year: "numeric",
        })
      : "—";

  const statusLabel = (sub) => {
    if (sub.cancel_at_period_end || sub.status === "cancel_at_period_end") {
      return ["Scheduled to downgrade", "warn"];
    }
    return (
      {
        active: ["Active", "ok"],
        pending_payment: ["Pending payment", "warn"],
        past_due: ["Past due", "danger"],
        grace: ["Grace period", "warn"],
        expired: ["Expired", "danger"],
      }[sub.status] || [sub.status, "neutral"]
    );
  };

  async function load() {
    const [plans, subData] = await Promise.all([
      call("plans"),
      call("subscription"),
    ]);
    const sub = subData.subscription,
      usage = subData.usage,
      isPaid = sub.plan.price_inr_paise > 0,
      isScheduled = !!(sub.cancel_at_period_end || sub.status === "cancel_at_period_end"),
      freePlan = plans.find((p) => p.code === "free") || { monthly_ai_replies: 50, max_chatbots: 1, max_businesses: 1, features: {} },
      periodEnd = fmtDate(sub.current_period_end),
      [stText, stTone] = statusLabel(sub),
      pct = Math.min(100, Math.round((usage.ai_replies / Math.max(1, usage.limit)) * 100));

    const lostFeatures = [];
    if (isPaid) {
      if (sub.plan.monthly_ai_replies > freePlan.monthly_ai_replies) {
        lostFeatures.push(
          `Monthly AI replies reduced from ${sub.plan.monthly_ai_replies.toLocaleString()} to ${freePlan.monthly_ai_replies.toLocaleString()}`,
        );
      }
      if (sub.plan.max_chatbots > freePlan.max_chatbots) {
        lostFeatures.push(`Chatbots reduced from ${sub.plan.max_chatbots} to ${freePlan.max_chatbots}`);
      }
      if (sub.plan.features?.whatsapp && !freePlan.features?.whatsapp) {
        lostFeatures.push("WhatsApp Business Cloud API integration");
      }
      if (sub.plan.features?.instagram && !freePlan.features?.instagram) {
        lostFeatures.push("Instagram Professional DM integration");
      }
      if (sub.plan.features?.team && !freePlan.features?.team) {
        lostFeatures.push("Team agent access & collaboration");
      }
      if (sub.plan.features?.advanced_analytics && !freePlan.features?.advanced_analytics) {
        lostFeatures.push("Advanced analytics & reporting");
      }
      if (sub.plan.features?.custom_branding && !freePlan.features?.custom_branding) {
        lostFeatures.push("Custom widget branding");
      }
    }

    body.innerHTML = `<section class="panel">
      <div class="spread">
        <div>
          <h3 class="mb-1">Subscription &amp; billing</h3>
          <p class="mb-1">Current plan: <strong>${esc(sub.plan.name)}</strong> · Status: <span class="pill ${stTone}">${esc(stText)}</span></p>
          <small>
            ${isPaid ? `Paid through / Next billing date: <strong>${esc(periodEnd)}</strong>` : `Current period: ${fmtDate(sub.current_period_start)} – ${esc(periodEnd)}`}
            ${sub.grace_until ? ` · Grace until ${esc(fmtDate(sub.grace_until))}` : ""}
          </small>
        </div>
        ${
          isPaid
            ? isScheduled
              ? `<button class="action btn-sm" id="keep-plan-btn">Keep my current plan</button>`
              : `<div class="lineup">
                  <button class="outline btn-sm" id="manage-sub-btn">Manage subscription</button>
                </div>`
            : ""
        }
      </div>
      ${
        isPaid && isScheduled
          ? `<div class="setup mt-3 spread" id="downgrade-banner">
              <span><strong>Downgrade scheduled:</strong> Your ${esc(sub.plan.name)} plan remains active until <strong>${esc(periodEnd)}</strong>. Your Free plan will start afterward.</span>
              <button class="outline btn-sm" id="cancel-downgrade-btn">Cancel scheduled downgrade</button>
            </div>`
          : ""
      }
      ${
        isPaid && !isScheduled
          ? `<div class="rowline mt-3 spread" id="manage-sub-panel" hidden>
              <small>Your ${esc(sub.plan.name)} plan is active through ${esc(periodEnd)}. Scheduling a downgrade keeps all paid features until ${esc(periodEnd)}.</small>
              <button class="danger btn-sm" id="downgrade-free-btn">Downgrade to Free</button>
            </div>`
          : ""
      }
      <div class="mt-3">
        <div class="spread"><small>Monthly AI replies (${esc(usage.period_month)})</small><small><strong>${usage.ai_replies}</strong> / ${usage.limit}</small></div>
        <div class="progress mt-1" style="height:10px;background:var(--surface-2);border-radius:999px"><div style="width:${pct}%;background:var(--purple);border-radius:999px"></div></div>
      </div>
      ${
        !subData.gateway_configured
          ? '<p class="mt-3 mb-0"><small>Paid checkout requires Razorpay or Cashfree credentials in <code>backend/.env</code> (<code>RAZORPAY_KEY_ID</code> / <code>RAZORPAY_KEY_SECRET</code> or <code>CASHFREE_APP_ID</code> / <code>CASHFREE_SECRET_KEY</code>). Free plan works without gateway keys.</small></p>'
          : `<p class="mt-3 mb-0"><small>Active payment gateway: <strong>${esc(subData.gateway_provider)}</strong></small></p>`
      }
      ${subData.gateway_provider === "cashfree" ? '<label class="mt-3">Cashfree billing phone<input id="billing-phone" type="tel" inputmode="numeric" maxlength="10" pattern="[0-9]{10}" placeholder="10-digit mobile number" required></label>' : ""}
    </section>

    <div class="grid3 mt-4">${plans
      .map((p) => {
        const renew = p.code === sub.plan.code && ["past_due", "grace", "expired"].includes(sub.status);
        const current = p.code === sub.plan.code && !renew;
        const isFreeBtn = p.price_inr_paise === 0;
        const paidProtected = isPaid && isFreeBtn && !["expired"].includes(sub.status);
        const btnText = current
          ? "Current plan"
          : renew
            ? "Renew plan"
            : paidProtected
              ? isScheduled
                ? "Downgrade scheduled"
                : "Downgrade to Free"
              : isFreeBtn
                ? "Switch to Free"
                : "Choose " + esc(p.name);
        const disabled = current || (paidProtected && isScheduled);
        return `<article class="panel ${current ? "border-primary" : ""}">
          <div class="spread"><strong>${esc(p.name)}</strong><span class="pill">₹${esc(p.price_inr)}/mo</span></div>
          <p class="mt-2 small">${esc(p.description)}</p>
          <ul class="ps-3 small">
            <li>${p.monthly_ai_replies.toLocaleString()} AI replies/month</li>
            <li>Up to ${p.max_chatbots} chatbot(s)</li>
            <li>${p.features.whatsapp ? "WhatsApp included" : "Website only"}</li>
            <li>${p.features.instagram ? "Instagram included" : "No Instagram"}</li>
          </ul>
          <button class="${current || paidProtected ? "outline" : "action"} w-100 mt-2 ${paidProtected ? "open-downgrade-modal" : "choose-plan"}" data-code="${esc(p.code)}" ${disabled ? "disabled" : ""}>${btnText}</button>
        </article>`;
      })
      .join("")}</div>

    <section class="panel mt-4">
      <div class="spread mb-3">
        <div>
          <h4 class="m-0">Payment history &amp; invoices</h4>
          <p class="m-0 small">Verified billing transactions for ${esc(biz.name)}</p>
        </div>
        <span class="pill neutral">${subData.transactions.length} transactions</span>
      </div>
      <div id="tx-list">${
        subData.transactions.length
          ? `<div class="rp-table-wrap"><table class="rp-table"><thead><tr><th>Amount</th><th>Provider</th><th>Order ID</th><th>Status</th><th>Date</th><th></th></tr></thead><tbody>${subData.transactions
              .map(
                (t) => `<tr>
                  <td><strong>₹${esc(t.amount_inr)}</strong></td>
                  <td>${esc(t.provider)}</td>
                  <td><code>${esc(t.order_id)}</code></td>
                  <td><span class="pill ${t.status === "paid" ? "ok" : t.status === "failed" ? "danger" : "neutral"}">${esc(t.status)}</span></td>
                  <td>${new Date(t.created_at).toLocaleDateString()}</td>
                  <td>${t.status === "paid" ? `<button class="outline btn-sm view-inv" data-id="${t.id}">Invoice</button>` : ""}</td>
                </tr>`,
              )
              .join("")}</tbody></table></div>`
          : '<div class="empty-state">No payment transactions yet.</div>'
      }</div>
      <div id="invoice-box" class="mt-3" hidden></div>
    </section>

    <dialog id="downgrade-modal" aria-labelledby="dg-title">
      <h3 id="dg-title" class="mb-2">Schedule downgrade to Free?</h3>
      <p>Your <strong>${esc(sub.plan.name)}</strong> subscription is paid through <strong>${esc(periodEnd)}</strong>. You will keep all paid features until then.</p>
      <div class="rowline">
        <div><strong>Current plan:</strong> ${esc(sub.plan.name)}</div>
        <div><strong>Paid-through date:</strong> ${esc(periodEnd)}</div>
        <div><strong>Free plan active from:</strong> ${esc(periodEnd)}</div>
      </div>
      ${
        lostFeatures.length
          ? `<div class="mt-3"><strong>Features &amp; limits changing after ${esc(periodEnd)}:</strong><ul class="ps-3 mt-1 small">${lostFeatures.map((f) => `<li>${esc(f)}</li>`).join("")}</ul></div>`
          : ""
      }
      <div class="lineup justify-content-end mt-4">
        <button type="button" class="outline" id="keep-my-plan">Keep my plan</button>
        <button type="button" class="danger" id="confirm-downgrade">Confirm downgrade</button>
      </div>
    </dialog>`;

    const manageBtn = body.querySelector("#manage-sub-btn");
    const managePanel = body.querySelector("#manage-sub-panel");
    if (manageBtn && managePanel) {
      manageBtn.onclick = () => (managePanel.hidden = !managePanel.hidden);
    }

    const modal = body.querySelector("#downgrade-modal");
    const openModal = () => modal?.showModal();
    body.querySelector("#downgrade-free-btn")?.addEventListener("click", openModal);
    body.querySelectorAll(".open-downgrade-modal").forEach((el) => {
      el.onclick = openModal;
    });
    body.querySelector("#keep-my-plan")?.addEventListener("click", () => modal.close());

    body.querySelector("#confirm-downgrade")?.addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      try {
        await call("downgrade", { confirm: true });
        modal.close();
        toast(`Downgrade scheduled. Your ${sub.plan.name} plan stays active until ${periodEnd}.`);
        await load();
      } catch (err) {
        toast(err.message);
        btn.disabled = false;
      }
    });

    const cancelDowngrade = async () => {
      await call("cancel-downgrade", {});
      toast("Scheduled downgrade cancelled. Your paid plan remains active.");
      await load();
    };
    body.querySelector("#keep-plan-btn")?.addEventListener("click", cancelDowngrade);
    body.querySelector("#cancel-downgrade-btn")?.addEventListener("click", cancelDowngrade);

    body.querySelectorAll(".choose-plan").forEach((btn) => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const phone = body.querySelector("#billing-phone");
          const request = { plan_code: btn.dataset.code };
          if (phone && plans.find((p) => p.code === request.plan_code)?.price_inr_paise > 0) {
            if (!phone.reportValidity()) return;
            request.customer_phone = phone.value;
          }
          const res = await call("checkout", request);
          if (res.activated) {
            toast("Switched to Free plan.");
            await load();
            return;
          }
          if (res.provider === "razorpay" && res.key_id) {
            if (!window.Razorpay) {
              await new Promise((resolve, reject) => {
                const s = document.createElement("script");
                s.src = "https://checkout.razorpay.com/v1/checkout.js";
                s.onload = resolve;
                s.onerror = () => reject(new Error("Unable to load Razorpay Checkout."));
                document.head.appendChild(s);
              });
            }
            const rzp = new window.Razorpay({
              key: res.key_id,
              amount: res.amount_paise,
              currency: res.currency,
              name: "ReplyPilot",
              order_id: res.order_id,
              modal: {
                ondismiss: async () => {
                  toast("Payment cancelled.");
                  await load();
                },
              },
              handler: async (resp) => {
                try {
                  await call("verify", {
                    order_id: resp.razorpay_order_id,
                    payment_id: resp.razorpay_payment_id,
                    signature: resp.razorpay_signature,
                  });
                  toast("Payment verified and subscription activated.");
                } catch (error) {
                  toast(error.message || "Payment confirmation pending. Check billing before retrying.");
                }
                await load();
              },
            });
            rzp.on("payment.failed", async (resp) => {
              toast(resp?.error?.description || "Payment failed. Please try again.");
              await load();
            });
            rzp.open();
          } else if (res.provider === "cashfree" && res.payment_session_id) {
            if (!window.Cashfree) {
              await new Promise((resolve, reject) => {
                const script = document.createElement("script");
                script.src = "https://sdk.cashfree.com/js/v3/cashfree.js";
                script.onload = resolve;
                script.onerror = () => reject(new Error("Unable to load Cashfree Checkout."));
                document.head.appendChild(script);
              });
            }
            const checkout = window.Cashfree({ mode: res.mode });
            const result = await checkout.checkout({
              paymentSessionId: res.payment_session_id,
              redirectTarget: "_modal",
            });
            toast(
              result?.error
                ? "Checkout incomplete. Check payment history."
                : "Check payment history for confirmation from Cashfree.",
            );
            await load();
          }
        } catch (error) {
          toast(error.message || "Checkout unavailable. Please try again later.");
        } finally {
          btn.disabled = false;
        }
      };
    });

    body.querySelectorAll(".view-inv").forEach((btn) => {
      btn.onclick = async () => {
        const inv = await call("invoices/" + btn.dataset.id);
        const box = body.querySelector("#invoice-box");
        box.hidden = false;
        box.innerHTML = `<div class="panel">
          <div class="spread"><strong>Invoice ${esc(inv.invoice_number)}</strong><button class="outline btn-sm" onclick="window.print()">Print</button></div>
          <p class="mt-2 mb-0">Business: ${esc(inv.business_name)}<br>Plan: ${esc(inv.plan_name)}<br>Amount: ₹${esc(inv.amount_inr)} (${esc(inv.currency)})<br>Provider: ${esc(inv.provider)} · Payment ID: ${esc(inv.payment_id || "-")}<br>Issued: ${new Date(inv.issued_at).toLocaleString()}</p>
        </div>`;
      };
    });
  }

  await load();
}
