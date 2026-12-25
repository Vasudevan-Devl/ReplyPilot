let chartPromise;
function ensureChartJs() {
  if (window.Chart) return Promise.resolve(window.Chart);
  if (!chartPromise) {
    chartPromise = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "/vendor/chart.umd.js";
      s.onload = () => resolve(window.Chart);
      s.onerror = () => reject(new Error("Unable to load Chart.js"));
      document.head.appendChild(s);
    });
  }
  return chartPromise;
}

export async function analyticsPage({ body, biz, api, esc }) {
  let range = "30d",
    startDate = "",
    endDate = "",
    charts = [];
  const call = (suffix) => {
    const params = { business_id: biz.id, range };
    if (range === "custom" && startDate && endDate) {
      params.start_date = startDate;
      params.end_date = endDate;
    }
    return api("analytics/" + suffix + "?" + new URLSearchParams(params));
  };

  body.innerHTML = `<section class="panel">
    <div class="spread">
      <div><h3>Analytics</h3><p>Live metrics computed from stored conversations, messages, leads, and AI usage.</p></div>
      <div class="lineup">
        <select id="an-range" aria-label="Date range">
          <option value="today">Today</option>
          <option value="7d">Last 7 days</option>
          <option value="30d" selected>Last 30 days</option>
          <option value="custom">Custom range</option>
        </select>
        <input type="date" id="an-start" hidden aria-label="Start date">
        <input type="date" id="an-end" hidden aria-label="End date">
        <button class="outline" id="an-apply" hidden>Apply</button>
      </div>
    </div>
  </section>
  <div id="an-kpis" class="kpi-grid mt-4"></div>
  <div class="grid3 mt-4" style="grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr))">
    <section class="panel"><h4>Daily activity</h4><canvas id="ch-daily" height="190"></canvas></section>
    <section class="panel"><h4>Channel distribution</h4><canvas id="ch-channels" height="190"></canvas></section>
    <section class="panel"><h4>Lead pipeline</h4><canvas id="ch-leads" height="190"></canvas></section>
  </div>
  <section class="panel mt-4">
    <h4>Popular customer questions</h4>
    <div id="an-popular">Loading…</div>
  </section>`;

  const destroyCharts = () => {
    for (const c of charts) c.destroy();
    charts = [];
  };

  async function refresh() {
    body.querySelector("#range-error")?.remove();
    const [Chart, ov, ch, us, ld] = await Promise.all([
      ensureChartJs(),
      call("overview"),
      call("channels"),
      call("usage"),
      call("leads"),
    ]);
    if (!body.isConnected) return;
    const kpis = [
      ["Total conversations", ov.total_conversations, `${ov.active_conversations} active · ${ov.closed_conversations} closed`],
      ["Total messages", ov.total_messages, "Inbound & outbound"],
      ["AI / Human replies", `${ov.ai_responses} / ${ov.human_responses}`, "Grounded AI vs team"],
      ["Leads / Converted", `${ov.total_leads} / ${ov.converted_leads} (${ld.conversion_rate}%)`, "Pipeline conversion"],
      ["Unanswered (Open)", `${ov.unanswered_questions} (${ov.open_unanswered})`, "Needs FAQ review"],
      [
        "Avg response time",
        ov.avg_response_seconds !== null ? `${ov.avg_response_seconds}s` : "—",
        "Median reply speed",
      ],
      [
        "AI tokens / Est. cost",
        `${us.total_tokens.toLocaleString()}${us.estimated_usd !== null ? " · $" + us.estimated_usd : ""}`,
        `${us.ai_runs} AI runs logged`,
      ],
    ];
    body.querySelector("#an-kpis").innerHTML = kpis
      .map(
        ([label, value, hint]) =>
          `<article class="panel rp-kpi"><span class="rp-kpi-label">${esc(label)}</span><div class="rp-kpi-value">${esc(value)}</div><div class="rp-kpi-hint">${esc(hint)}</div></article>`,
      )
      .join("");

    destroyCharts();
    charts.push(
      new Chart(body.querySelector("#ch-daily"), {
        type: "line",
        data: {
          labels: ov.daily.map((d) => d.day.slice(5)),
          datasets: [
            {
              label: "Conversations",
              data: ov.daily.map((d) => d.conversations),
              borderColor: "#6C63FF",
              tension: 0.25,
            },
            {
              label: "AI replies",
              data: ov.daily.map((d) => d.ai_responses),
              borderColor: "#06B6D4",
              tension: 0.25,
            },
            {
              label: "Human replies",
              data: ov.daily.map((d) => d.human_responses),
              borderColor: "#16A34A",
              tension: 0.25,
            },
          ],
        },
        options: { responsive: true, plugins: { legend: { position: "bottom" } } },
      }),
      new Chart(body.querySelector("#ch-channels"), {
        type: "doughnut",
        data: {
          labels: ["Website", "WhatsApp", "Instagram"],
          datasets: [
            {
              data: [
                ch.channels.website,
                ch.channels.whatsapp,
                ch.channels.instagram,
              ],
              backgroundColor: ["#6C63FF", "#16A34A", "#06B6D4"],
            },
          ],
        },
        options: { responsive: true, plugins: { legend: { position: "bottom" } } },
      }),
      new Chart(body.querySelector("#ch-leads"), {
        type: "bar",
        data: {
          labels: ["New", "Contacted", "Qualified", "Converted", "Lost"],
          datasets: [
            {
              label: "Leads",
              data: [
                ld.statuses.new,
                ld.statuses.contacted,
                ld.statuses.qualified,
                ld.statuses.converted,
                ld.statuses.lost,
              ],
              backgroundColor: "#6C63FF",
            },
          ],
        },
        options: { responsive: true, plugins: { legend: { display: false } } },
      }),
    );

    body.querySelector("#an-popular").innerHTML = us.popular_questions.length
      ? us.popular_questions
          .map(
            (q) =>
              `<div class="rowline spread"><span>${esc(q.question)}</span><span class="pill">${q.count}</span></div>`,
          )
          .join("")
      : "<p>No visitor questions recorded in this period.</p>";
  }

  function refreshRange() {
    refresh().catch(error => {
      let notice = body.querySelector("#range-error");
      if (!notice) {
        notice = document.createElement("p");
        notice.id = "range-error";
        notice.setAttribute("role", "alert");
        body.querySelector("#an-kpis").before(notice);
      }
      notice.textContent = error.message;
    });
  }
  const rangeEl = body.querySelector("#an-range"),
    startEl = body.querySelector("#an-start"),
    endEl = body.querySelector("#an-end"),
    applyBtn = body.querySelector("#an-apply");
  rangeEl.onchange = () => {
    range = rangeEl.value;
    const custom = range === "custom";
    startEl.hidden = endEl.hidden = applyBtn.hidden = !custom;
    if (!custom) refreshRange();
  };
  applyBtn.onclick = () => {
    startDate = startEl.value;
    endDate = endEl.value;
    if (startDate && endDate) refreshRange();
  };
  await refresh();
}
