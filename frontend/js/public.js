export const publicRoutes = new Set([
  "",
  "home",
  "features",
  "how",
  "pricing",
  "about",
  "contact",
  "faq",
  "privacy",
  "terms",
]);

export async function renderPublic({ app, page, brand, icon, esc, field, api, toast }) {
  const header = `<header>${brand}<nav>
    <a href="#features">Features</a>
    <a href="#how">How it works</a>
    <a href="#pricing">Pricing</a>
    <a href="#about">About</a>
    <a href="#faq">FAQ</a>
    <a href="#contact">Contact</a>
  </nav><div class="lineup"><a class="login" href="#login">Sign in</a><a href="#register" class="action">Get started ${icon("arrow-right")}</a></div></header>`;

  const footer = `<footer class="container py-4 mt-5 border-top"><div class="spread">
    <small>© ${new Date().getFullYear()} ReplyPilot · Your Business. Your Knowledge. Your AI.</small>
    <div class="lineup">
      <a href="#pricing"><small>Pricing</small></a>
      <a href="#about"><small>About</small></a>
      <a href="#contact"><small>Contact</small></a>
      <a href="#faq"><small>FAQ</small></a>
      <a href="#privacy"><small>Privacy Policy</small></a>
      <a href="#terms"><small>Terms</small></a>
    </div>
  </div></footer>`;

  if (page === "pricing") {
    app.innerHTML = `${header}<main><section class="my-4"><h1>Transparent monthly pricing</h1><p>Start free and upgrade as your support volume grows. Prices are configured on the platform.</p><div id="pub-plans" class="grid3 mt-4">Loading plans…</div></section></main>${footer}`;
    const plans = await api("billing/plans");
    app.querySelector("#pub-plans").innerHTML = plans
      .map(
        (p) => `<article class="panel">
          <div class="spread"><strong>${esc(p.name)}</strong><span class="pill">₹${esc(p.price_inr)}/mo</span></div>
          <p class="mt-2">${esc(p.description)}</p>
          <ul class="ps-3"><small>
            <li>${p.monthly_ai_replies.toLocaleString()} AI replies/month</li>
            <li>Up to ${p.max_businesses} business(es)</li>
            <li>Up to ${p.max_chatbots} chatbot(s)</li>
            <li>${p.features.whatsapp ? "WhatsApp Cloud API" : "Website widget"}</li>
            <li>${p.features.instagram ? "Instagram Professional DMs" : "Unified team inbox"}</li>
          </small></ul>
          <a class="action w-100 mt-2" href="#register">Get started with ${esc(p.name)}</a>
        </article>`,
      )
      .join("");
    return;
  }

  if (page === "features") {
    const items = [
      ["globe2", "Website Chatbot Widget", "Lightweight Shadow DOM script with verified domain allowlists and instant AI + human handoff."],
      ["whatsapp", "WhatsApp Business Cloud API", "Official Meta integration with encrypted credentials, delivery receipts, and 24-hour window enforcement."],
      ["instagram", "Instagram Professional DMs", "Respond to Business and Creator DMs automatically while keeping human takeover one click away."],
      ["journal-text", "Grounded Knowledge Base", "Upload PDF, DOCX, TXT, CSV, FAQs, or crawl HTTPS websites into Qdrant vector search with Gemini embeddings."],
      ["inbox", "Real-Time Unified Inbox", "Three-column WebSocket team inbox with assignments, private notes, read tracking, and live typing."],
      ["funnel", "Built-In CRM & Analytics", "Capture voluntary leads, resolve unanswered questions into FAQs, and monitor live DB-backed charts."],
    ];
    app.innerHTML = `${header}<main><section class="my-4"><h1>Omnichannel AI customer support built for reliability</h1><div class="grid3 mt-4">${items
      .map(
        ([i, t, d]) =>
          `<article class="panel"><span class="tile">${icon(i)}</span><h3>${t}</h3><p>${d}</p></article>`,
      )
      .join("")}</div></section></main>${footer}`;
    return;
  }

  if (page === "how") {
    const steps = [
      ["1. Create your workspace", "Register your account, create one or more isolated business workspaces, and invite your support team."],
      ["2. Train with your knowledge", "Upload documents, add FAQs, or crawl your public HTTPS website. ReplyPilot chunks, embeds, and verifies every citation."],
      ["3. Connect your channels", "Embed the Website Widget snippet, connect your official WhatsApp Business Cloud API, or link an Instagram Professional account."],
      ["4. Automate & take over anytime", "Gemini answers in English or Tamil using only your verified knowledge. Agents can take over any chat in real time."],
    ];
    app.innerHTML = `${header}<main><section class="my-4"><h1>How ReplyPilot works</h1><div class="grid3 mt-4">${steps
      .map(([t, d]) => `<article class="panel"><h3>${t}</h3><p>${d}</p></article>`)
      .join("")}</div><div class="mt-4"><a class="action" href="#register">Create free account ${icon("arrow-right")}</a></div></section></main>${footer}`;
    return;
  }

  if (page === "about") {
    app.innerHTML = `${header}<main><section class="panel my-4"><h1>About ReplyPilot</h1><p>ReplyPilot is a multi-tenant AI-powered omnichannel customer support SaaS platform designed for growing businesses worldwide, with initial focus on Indian businesses supporting English and Tamil customers.</p><p>Our architecture enforces strict tenant isolation across MariaDB/MySQL and Qdrant, verifies AI answers against retrieved source quotes, and keeps human support teams in full control.</p></section></main>${footer}`;
    return;
  }

  if (page === "contact") {
    app.innerHTML = `${header}<main><section class="panel my-4" style="max-width:640px"><h1>Contact us</h1><p>Questions about onboarding, Meta WhatsApp/Instagram setup, or Agency plans? Send us a message.</p><form id="pub-contact" class="mt-3">${field("name", "Full name")}${field("email", "Work email", "email")}${field("company", "Business name (optional)", "text", "", false)}<label>Message<textarea name="message" rows="4" required maxlength="3000"></textarea></label><button class="action mt-3">Send enquiry</button></form></section></main>${footer}`;
    const form = app.querySelector("#pub-contact");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const btn = form.querySelector("button");
      btn.disabled = true;
      try {
        const res = await api("public/contact", Object.fromEntries(new FormData(form)));
        toast(res.detail || "Enquiry received.");
        form.reset();
      } finally {
        btn.disabled = false;
      }
    };
    return;
  }

  if (page === "faq") {
    const faqs = [
      ["How does ReplyPilot prevent AI hallucinations?", "Every answer is generated exclusively from retrieved chunks of your business knowledge base and checked by a citation verifier before delivery. When information is missing, the assistant falls back politely and logs an Unanswered Question for your team."],
      ["Can human agents take over from AI?", "Yes. Any team member can click Take over or send a manual reply in the Unified Inbox, which immediately pauses automatic AI replies for that conversation."],
      ["Does ReplyPilot support personal WhatsApp or personal Instagram accounts?", "No. ReplyPilot integrates exclusively with the official Meta WhatsApp Cloud API and Instagram Messaging API for eligible Professional (Business or Creator) accounts."],
      ["How is business data isolated?", "Every database record and Qdrant vector payload is scoped by business_id, and every API request verifies authenticated membership and role permissions on the server."],
    ];
    app.innerHTML = `${header}<main><section class="my-4" style="max-width:820px"><h1>Frequently asked questions</h1><p>Everything you need to know about grounding, multi-tenant isolation, and official channel integrations.</p><div class="mt-4">${faqs
      .map(
        ([q, a], idx) =>
          `<details class="rp-faq-item" ${idx === 0 ? "open" : ""}><summary>${q}</summary><p>${a}</p></details>`,
      )
      .join("")}</div></section></main>${footer}`;
    return;
  }

  if (page === "privacy") {
    app.innerHTML = `${header}<main><section class="panel my-4"><h1>Privacy Policy</h1><p>ReplyPilot processes business knowledge sources, customer support conversations, and voluntary contact/lead details solely to deliver customer support on behalf of the authorized business workspace.</p><p>Channel credentials are encrypted at rest, visitor tokens are stored as cryptographic digests, and account holders may edit, deactivate, or delete their account at any time from Account settings.</p></section></main>${footer}`;
    return;
  }

  if (page === "terms") {
    app.innerHTML = `${header}<main><section class="panel my-4"><h1>Terms and Conditions</h1><p>Businesses using ReplyPilot are responsible for the accuracy of uploaded knowledge sources and compliance with Meta WhatsApp Business, Instagram Messaging, and applicable data protection policies.</p><p>Subscription usage limits apply per monthly billing cycle; automated AI replies pause when monthly quotas are exhausted or subscriptions expire.</p></section></main>${footer}`;
    return;
  }

  app.innerHTML = `${header}
<main><section class="hero"><div><span class="pill">${icon("stars")} &nbsp; AI customer support</span>
<h1>Your business.<br>Your knowledge.<br><em>Your AI.</em></h1>
<p>Give customers answers grounded in your business knowledge across Website, WhatsApp, and Instagram. Keep your team close when a conversation needs a human touch.</p>
<div class="lineup"><a href="#register" class="action">Get started ${icon("arrow-right")}</a><a href="#pricing" class="outline">View pricing</a></div></div>
<div class="art" aria-label="Channel illustration"><div class="chat"><div class="lineup"><span class="mark">${icon("send-fill")}</span>ReplyPilot</div>
<div class="bubble">${icon("file-earmark-text")} &nbsp; Business knowledge</div><div class="bubble out">${icon("stars")} &nbsp; AI assistant</div><div class="bubble">${icon("people")} &nbsp; Your support team</div></div>
<span class="orb wa">${icon("whatsapp")}</span><span class="orb ig">${icon("instagram")}</span><span class="orb web">${icon("globe2")}</span></div></section>
<section class="grid3">${[
    ["buildings", "Business workspaces", "Switch between businesses with separate profiles, knowledge bases, and memberships."],
    ["shield-check", "Controlled access", "Role-based access control keeps billing and channel credentials in authorized hands."],
    ["translate", "English & Tamil RAG", "Answers in the customer's language grounded strictly in your verified business documents."],
  ]
    .map(
      ([i, t, d]) =>
        `<article class="panel"><span class="tile">${icon(i)}</span><h3>${t}</h3><p>${d}</p></article>`,
    )
    .join("")}</section></main>${footer}`;
}
