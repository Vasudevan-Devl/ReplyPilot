export async function assistantPage({
  body,
  biz,
  api,
  esc,
  field,
  toast,
  page,
}) {
  const request = (path, data, method) =>
    api(path + "?business_id=" + encodeURIComponent(biz.id), data, method);
  body.innerHTML =
    '<section class="panel" role="status">Loading assistant…</section>';
  const prefs = await request("ai/assistant");
  const select = (k, title, options, current) =>
    `<label>${title}<select name="${k}">${options
      .map(
        ([val, label]) =>
          `<option value="${esc(val)}" ${current === val ? "selected" : ""}>${esc(label)}</option>`,
      )
      .join("")}</select></label>`;

  if (page === "assistant") {
    const sources = await request("knowledge/sources");
    const input = (k, title) => field(k, title, "text", prefs[k], false);
    const area = (k, title) =>
      `<label>${title}<textarea rows="3" name="${k}">${esc(prefs[k])}</textarea></label>`;
    const check = (key, value, label, on) =>
      `<label class="check"><input type="checkbox" name="${key}" value="${esc(value)}" ${on ? "checked" : ""}>${esc(label)}</label>`;
    const tones = ["Professional", "Friendly", "Casual", "Formal"];
    body.innerHTML = `<form class="assistant"><section class="panel">
 <div class="spread mb-3"><h3>Identity, Persona &amp; Style</h3><a href="#playground">Open playground →</a></div>
 ${check("enabled", "yes", "Enable AI for customer support", prefs.enabled)}
 <p>The playground can test a disabled assistant. Customer channels are configured separately.</p>
 <div class="fields">
   ${field("name", "Assistant name", "text", prefs.name)}
   ${select(
     "identity_type",
     "Identity type",
     [
       ["auto", "Automatic (detect from business & knowledge)"],
       ["personal_portfolio", "Personal portfolio (I / me / my)"],
       ["ecommerce_store", "E-commerce store (We / our store)"],
       ["restaurant", "Restaurant (We / our menu)"],
       ["educational_institution", "Educational institution (We / our courses)"],
       ["software_company", "Software company (We / our platform)"],
       ["healthcare_institution", "Healthcare institution (We / our clinic)"],
       ["general_business", "General business (We / us / our)"],
     ],
     prefs.identity_type || "auto",
   )}
   ${field("entity_name", "Person or business name (optional)", "text", prefs.entity_name || "", false)}
   ${select(
     "speaking_perspective",
     "Speaking perspective",
     [
       ["auto", "Automatic (based on identity type)"],
       ["first_person", "First person (I / We)"],
       ["third_person", "Third person (AI speaking about entity)"],
     ],
     prefs.speaking_perspective || "auto",
   )}
   ${select(
     "tone",
     "Tone",
     tones.includes(prefs.tone)
       ? tones.map((t) => [t, t])
       : [[prefs.tone, prefs.tone], ...tones.map((t) => [t, t])],
     prefs.tone || "Professional",
   )}
   ${select(
     "default_language",
     "Default response language",
     [
       ["auto", "Automatic (match customer language)"],
       ["English", "English"],
       ["Tamil", "Tamil"],
     ],
     prefs.default_language || "auto",
   )}
   ${input("personality", "Personality")}
   <label>Maximum answer length in characters<input type="number" name="max_length" min="80" max="2000" value="${prefs.max_length}" required></label>
 </div>
 ${input("welcome", "Welcome message")}
 ${area("instructions", "Custom identity & style instructions · never include secrets")}
 <h3>Supported languages</h3><div class="lineup">${["English", "Tamil"].map((l) => check("languages", l, l, prefs.languages.includes(l))).join("")}</div>
 <div class="fields">${area("fallback", "English fallback")}${area("fallback_tamil", "Tamil fallback")}</div>
 <label>When to suggest human assistance<select name="handoff"><option value="unanswered">When the answer is unavailable</option><option value="always">Always</option><option value="never">Never</option></select></label>
 </section><section class="panel mt-4"><div class="spread"><h3>Allowed knowledge</h3><a href="#knowledge">Manage sources →</a></div>
 <p>Only indexed sources are searchable.</p>
 ${check("all", "yes", "Include all current and future sources", prefs.allowed_sources === null)}
 <fieldset>${sources.length ? sources.map((s) => check("allowed_sources", s.id, s.title + " · " + s.status, prefs.allowed_sources?.includes(s.id))).join("") : "No sources yet."}</fieldset>
 <button class="action mt-3">Save settings</button></section></form>`;
    const form = body.querySelector("form"),
      controls = form.elements;
    controls.namedItem("handoff").value = prefs.handoff;
    const all = controls.namedItem("all");
    all.onchange = () =>
      (form.querySelector("fieldset").disabled = all.checked);
    all.onchange();
    form.onsubmit = async (e) => {
      e.preventDefault();
      const data = new FormData(form),
        values = Object.fromEntries(data);
      values.allowed_sources = all.checked
        ? null
        : data.getAll("allowed_sources");
      values.enabled = data.has("enabled");
      values.languages = data.getAll("languages");
      delete values.all;
      if (!values.languages.length)
        return toast("Select at least one language.");
      const btn = form.querySelector("button");
      btn.disabled = true;
      try {
        await request("ai/assistant", values, "PUT");
        toast("Assistant settings saved.");
      } finally {
        btn.disabled = false;
      }
    };
    return;
  }

  const scenarios = [
    ["A · Personal portfolio", "Tell me about your education."],
    ["B · E-commerce", "What products do you sell?"],
    ["C · Restaurant", "What food do you serve?"],
    ["D · Unknown fact", "Do you offer a secret lifetime 99% discount coupon?"],
    ["E · Tamil", "உங்கள் கல்வி மற்றும் திறன்கள் பற்றி கூறுங்கள்."],
  ];

  body.innerHTML = `<div class="spread mb-3"><a href="#assistant">← Assistant settings</a><button id="resetChat" class="outline">New conversation</button></div>
 <div class="lab"><section class="panel"><div class="lineup"><span class="mark"><i class="bi bi-stars"></i></span><strong>${esc(prefs.name)}</strong><span class="pill">${prefs.enabled ? "Enabled" : "Test only"}</span></div>
 <div id="turns" aria-live="polite"></div>
 <div class="my-2">
   <small class="d-block mb-1">Persona test scenarios:</small>
   <div class="lineup" id="persona-presets">${scenarios.map(([label, q]) => `<button type="button" class="outline btn-sm" data-q="${esc(q)}">${esc(label)}</button>`).join("")}</div>
 </div>
 <form><label>Ask a question<textarea name="question" rows="3" maxlength="1200" required placeholder="Ask in English or Tamil"></textarea></label><button class="action">Ask assistant <i class="bi bi-send"></i></button></form></section>
 <div><article class="panel"><h3>Service &amp; Persona Status</h3><div id="health">Checking configuration…</div><a href="#knowledge">Manage knowledge →</a></article>
 <article class="panel mt-3" id="trace"><h3>Retrieval</h3><p>Relevance scores, source excerpts and usage will appear here after a question.</p></article></div></div>`;
  const health = body.querySelector("#health"),
    turns = body.querySelector("#turns"),
    trace = body.querySelector("#trace"),
    form = body.querySelector("form"),
    btn = form.querySelector("button"),
    reset = body.querySelector("#resetChat");
  body.querySelectorAll("#persona-presets button").forEach((presetBtn) => {
    presetBtn.onclick = () => {
      form.elements.question.value = presetBtn.dataset.q;
      form.elements.question.focus();
    };
  });
  let session = null;
  const start = () => {
    session = null;
    turns.innerHTML = `<p class="bubble">${esc(prefs.welcome)}</p>`;
    form.reset();
    trace.innerHTML =
      "<h3>Retrieval</h3><p>Ask a question to inspect sources and usage.</p>";
  };
  start();
  reset.onclick = start;
  async function status() {
    try {
      const state = await request("ai/status");
      const p = state.resolved_persona;
      const personaHtml = p
        ? `<br>Persona · <strong>${esc(p.identity_label)}</strong> (${esc(p.identity_source)})<br>Representing · ${esc(p.entity_name)}<br>Voice · ${esc(p.speaking_voice.replaceAll("_", " "))}`
        : "";
      health.innerHTML = `<p>Gemini · ${esc(state.gemini)}<br>Qdrant · ${esc(state.qdrant)}<br>${state.eligible_sources} searchable sources<br>Minimum score · ${state.threshold}${personaHtml}</p>`;
    } catch (err) {
      health.textContent = err.message;
    }
  }
  status();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const question = form.elements.question.value.trim();
    if (!question) return;
    const turn = document.createElement("section");
    turn.innerHTML = `<p class="bubble out">${esc(question)}</p><div role="status">Checking knowledge…</div>`;
    turns.append(turn);
    const output = turn.lastChild;
    reset.disabled = btn.disabled = true;
    trace.innerHTML = "<p>Processing…</p>";
    try {
      const r = await request("ai/test", { question, session_id: session });
      session = r.session_id;
      form.reset();
      const labels = {
        answered: "Grounded Gemini response",
        unanswered: "Fallback · insufficient evidence",
        blocked: "Fallback · unsafe input",
        no_indexed_sources: "Fallback · no searchable sources",
      };
      const personaTag = r.persona
        ? ` · ${r.persona.identity_label} (${r.persona.speaking_voice.replaceAll("_", " ")})`
        : "";
      output.innerHTML = `<p class="bubble">${esc(r.answer)}</p><small>${esc(labels[r.outcome])}${esc(personaTag)}${r.handoff ? " · Suggest human help" : ""}</small>
 ${r.references.map((ref) => `<details><summary>${esc(ref.title)}</summary><p>${esc(ref.quote)}</p></details>`).join("")}
 <div class="lineup my-2"><button class="outline">Helpful</button><button class="outline">Unhelpful</button></div>`;
      output.querySelectorAll("button").forEach(
        (b, i) =>
          (b.onclick = async () => {
            await request("ai/feedback", {
              usage_id: r.usage_id,
              helpful: i === 0,
            });
            b.parentElement.textContent = "Feedback recorded.";
          }),
      );
      trace.innerHTML = `<h3>Retrieval</h3>${r.retrieval.length ? r.retrieval.map((hit) => `<details class="rowline"><summary>${esc(hit.title)} · ${hit.score.toFixed(3)}</summary><p>${esc(hit.preview)}</p></details>`).join("") : "<p>No matching excerpts returned.</p>"}
 <h3 class="mt-4">Usage</h3>${r.usage.length ? r.usage.map((c) => `<p><strong>${esc(c.operation)}</strong><br>${esc(c.model)}<br>Input ${c.input_tokens ?? "—"} · Output ${c.output_tokens ?? "—"}<br>${c.estimated_usd == null ? "Cost unavailable" : "Estimated $" + c.estimated_usd}</p>`).join("") : "<p>No reported token usage.</p>"}`;
    } catch (err) {
      output.textContent = err.message;
      output.className = "danger";
      trace.innerHTML = "<p>Request failed.</p>";
    } finally {
      reset.disabled = btn.disabled = false;
      turns.scrollTop = turns.scrollHeight;
    }
  };
}
