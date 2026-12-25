(() => {
  "use strict";
  const script = document.currentScript,
    bot = script?.dataset.botId;
  if (!bot || !script.src) return;
  const root = new URL(script.src).origin;
  const key = "replypilot:" + root + ":" + bot;
  const dismissKey = "replypilot:dismissed:" + bot;
  const host = document.createElement("div");
  host.setAttribute("data-replypilot", bot);
  const shadow = host.attachShadow({ mode: "open" });
  let token = "",
    busy = false,
    pending = null,
    poll,
    opened = false;
  try {
    token = localStorage.getItem(key) || "";
  } catch {}
  function remember(value) {
    if (token !== value) disconnect();
    token = value;
    try {
      if (token) localStorage.setItem(key, token);
      else localStorage.removeItem(key);
    } catch {}
  }
  async function request(path, body = {}) {
    let response;
    try {
      response = await fetch(
        root + "/api/v1/chat/" + path + "?bot_id=" + encodeURIComponent(bot),
        {
          method: "POST",
          credentials: "omit",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
    } catch {
      throw Error("Cannot reach support. Please try again.");
    }
    if (response.status === 401) {
      remember("");
      throw Error("Session expired. Start a new chat.");
    }
    const data = await response.json();
    if (!response.ok)
      throw Error(
        typeof data.detail === "string"
          ? data.detail
          : "Unable to complete this request.",
      );
    return data;
  }
  let disconnect = () => {};

  function robotSvg(size, uid) {
    return `<svg width="${size}" height="${size}" viewBox="0 0 64 64" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="rp-shell-${uid}" x1="10" y1="8" x2="54" y2="56" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#ffffff"/>
          <stop offset="55%" stop-color="#eef2ff"/>
          <stop offset="100%" stop-color="#c7d2fe"/>
        </linearGradient>
        <linearGradient id="rp-visor-${uid}" x1="16" y1="22" x2="48" y2="44" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#0f172a"/>
          <stop offset="100%" stop-color="#1e1b4b"/>
        </linearGradient>
        <linearGradient id="rp-glow-${uid}" x1="16" y1="24" x2="48" y2="42" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stop-color="#22d3ee"/>
          <stop offset="100%" stop-color="#a855f7"/>
        </linearGradient>
      </defs>
      <rect x="30" y="5" width="4" height="9" rx="2" fill="#818cf8"/>
      <circle cx="32" cy="5.5" r="3.5" fill="#22d3ee"/>
      <rect x="6" y="25" width="6" height="14" rx="3" fill="#8b5cf6"/>
      <rect x="52" y="25" width="6" height="14" rx="3" fill="#06b6d4"/>
      <rect x="11" y="13" width="42" height="36" rx="17" fill="url(#rp-shell-${uid})" stroke="#ffffff" stroke-width="1.5"/>
      <rect x="16" y="20" width="32" height="22" rx="10" fill="url(#rp-visor-${uid})" stroke="url(#rp-glow-${uid})" stroke-width="1.4"/>
      <g class="rp-eyes">
        <ellipse cx="25" cy="30" rx="3.2" ry="4" fill="#22d3ee"/>
        <ellipse cx="39" cy="30" rx="3.2" ry="4" fill="#22d3ee"/>
        <circle cx="26" cy="28.6" r="1.1" fill="#ffffff"/>
        <circle cx="40" cy="28.6" r="1.1" fill="#ffffff"/>
      </g>
      <path d="M27.5 36.2C29.5 38 34.5 38 36.5 36.2" stroke="#67e8f9" stroke-width="2" stroke-linecap="round"/>
      <path d="M21 51C21 48.8 25.8 48 32 48C38.2 48 43 48.8 43 51C43 54.8 38.2 58 32 58C25.8 58 21 54.8 21 51Z" fill="url(#rp-shell-${uid})" stroke="#c7d2fe" stroke-width="1.2"/>
    </svg>`;
  }

  function agentSvg() {
    return `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 13a8 8 0 0 1 16 0"/><rect x="2" y="13" width="4" height="6" rx="2"/><rect x="18" y="13" width="4" height="6" rx="2"/><path d="M20 19a3 3 0 0 1-3 3h-3"/></svg>`;
  }

  function renderRichText(container, text) {
    const appendInline = (parent, line) => {
      const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|https?:\/\/[^\s<]+)/g;
      let last = 0,
        m;
      while ((m = re.exec(line)) !== null) {
        if (m.index > last)
          parent.append(document.createTextNode(line.slice(last, m.index)));
        const tok = m[0];
        if (tok.startsWith("**") && tok.endsWith("**")) {
          const el = document.createElement("strong");
          el.textContent = tok.slice(2, -2);
          parent.append(el);
        } else if (tok.startsWith("*") && tok.endsWith("*")) {
          const el = document.createElement("em");
          el.textContent = tok.slice(1, -1);
          parent.append(el);
        } else if (tok.startsWith("`") && tok.endsWith("`")) {
          const el = document.createElement("code");
          el.textContent = tok.slice(1, -1);
          parent.append(el);
        } else {
          const el = document.createElement("a");
          el.href = tok;
          el.target = "_blank";
          el.rel = "noopener noreferrer";
          el.textContent = tok;
          parent.append(el);
        }
        last = re.lastIndex;
      }
      if (last < line.length)
        parent.append(document.createTextNode(line.slice(last)));
    };
    const lines = String(text ?? "").split(/\r?\n/);
    let listEl = null;
    for (const raw of lines) {
      const bullet = raw.match(/^\s*[-*•]\s+(.+)$/);
      if (bullet) {
        if (!listEl) {
          listEl = document.createElement("ul");
          container.append(listEl);
        }
        const li = document.createElement("li");
        appendInline(li, bullet[1]);
        listEl.append(li);
      } else {
        listEl = null;
        if (!raw.trim()) {
          if (container.childNodes.length)
            container.append(document.createElement("br"));
          continue;
        }
        const p = document.createElement("p");
        appendInline(p, raw);
        container.append(p);
      }
    }
    if (!container.childNodes.length)
      container.textContent = String(text ?? "");
  }

  function mount(c) {
    const uid = bot.replace(/[^a-zA-Z0-9]/g, "").slice(0, 8) || "rp";
    shadow.innerHTML = `<style>
 :host{all:initial;--rp-accent:#6c63ff;--rp-ink:#ffffff;--rp-cyan:#06b6d4;--rp-bg:rgba(255,255,255,0.92);--rp-bg-solid:#ffffff;--rp-surface:#f4f6fc;--rp-border:rgba(108,99,255,0.16);--rp-text:#0f172a;--rp-muted:#64748b;--rp-bubble:#ffffff;--rp-bubble-border:rgba(15,23,42,0.08);--rp-shadow:0 24px 64px rgba(15,23,42,0.22);--rp-vh:100dvh;position:fixed;z-index:2147483000;bottom:calc(16px + env(safe-area-inset-bottom));font:14px/1.55 "Inter",system-ui,-apple-system,sans-serif;color:var(--rp-text);color-scheme:light}
 :host([data-theme="dark"]){--rp-bg:rgba(15,23,42,0.94);--rp-bg-solid:#0f172a;--rp-surface:#111827;--rp-border:rgba(148,163,184,0.2);--rp-text:#f8fafc;--rp-muted:#94a3b8;--rp-bubble:#1e293b;--rp-bubble-border:rgba(148,163,184,0.18);--rp-shadow:0 24px 64px rgba(0,0,0,0.55);color-scheme:dark}
 *{box-sizing:border-box;font:inherit}
 [hidden]{display:none!important}
 button{cursor:pointer;background:none;color:inherit;border:0;padding:6px 10px;border-radius:10px;font-weight:600;transition:transform .15s ease,background .15s ease,opacity .15s ease}
 button:active:not(:disabled){transform:scale(.96)}
 button:disabled{opacity:.5;cursor:wait}
 button:focus-visible,textarea:focus-visible,input:focus-visible{outline:2px solid var(--rp-cyan);outline-offset:2px}
 .launcher-wrap{position:relative;display:flex;flex-direction:column;align-items:flex-end;gap:10px}
 :host([data-pos="left"]) .launcher-wrap{align-items:flex-start}
 #teaser{max-width:276px;padding:10px 30px 10px 12px;border-radius:16px 16px 4px 16px;background:var(--rp-bg-solid);color:var(--rp-text);border:1px solid var(--rp-border);box-shadow:0 12px 34px rgba(15,23,42,0.16);font-size:13px;line-height:1.45;position:relative;cursor:pointer;display:flex;align-items:center;gap:9px;animation:rp-pop .38s cubic-bezier(.22,1,.36,1)}
 #teaser-av{width:30px;height:30px;border-radius:9px;background:rgba(108,99,255,0.1);flex-shrink:0;overflow:hidden;display:grid;place-items:center}
 #teaser-av img{width:100%;height:100%;object-fit:contain;display:block}
 :host([data-pos="left"]) #teaser{border-radius:16px 16px 16px 4px}
 #teaser-x{position:absolute;top:4px;right:4px;width:22px;height:22px;padding:0;border-radius:50%;display:grid;place-items:center;font-size:15px;color:var(--rp-muted)}
 #teaser-x:hover{background:rgba(100,116,139,0.15)}
 #open{position:relative;width:64px;height:64px;padding:0;border-radius:50%;background:radial-gradient(circle at 30% 25%,var(--rp-cyan),var(--rp-accent) 68%,#4c1d95);box-shadow:0 10px 30px rgba(108,99,255,0.42),0 0 0 4px rgba(108,99,255,0.14);display:grid;place-items:center}
 :host([data-avatar-size="small"]) #open{width:54px;height:54px}
 :host([data-avatar-size="large"]) #open{width:76px;height:76px}
 :host([data-avatar-bg="solid"]) #open{background:var(--rp-accent);box-shadow:0 10px 26px rgba(15,23,42,0.25)}
 :host([data-avatar-bg="transparent"]) #open{background:transparent;box-shadow:none;filter:drop-shadow(0 8px 18px rgba(15,23,42,0.26))}
 :host([data-avatar-bg="transparent"]) #open::before{display:none}
 .rp-mascot{width:78%;height:78%;display:grid;place-items:center;animation:rp-float 3.8s ease-in-out infinite;pointer-events:none;overflow:hidden;border-radius:50%}
 :host([data-idle="false"]) .rp-mascot,:host([data-idle="false"]) #open::before{animation:none}
 .rp-mascot img,.rp-mascot canvas{width:100%;height:100%;object-fit:contain;display:block}
 #open::before{content:"";position:absolute;inset:-6px;border-radius:50%;background:radial-gradient(circle,rgba(34,211,238,0.28),rgba(108,99,255,0) 70%);z-index:-1;animation:rp-pulse 2.8s ease-in-out infinite}
 #open:hover{transform:translateY(-2px) scale(1.04)}
 #open-dot{position:absolute;right:4px;bottom:4px;width:13px;height:13px;border-radius:50%;background:#22c55e;border:2.5px solid #ffffff;box-shadow:0 0 10px rgba(34,197,94,0.85)}
 .rp-eyes{transform-origin:32px 30px;animation:rp-blink 4.6s infinite}
 section{width:min(392px,calc(100vw - 24px));height:min(620px,calc(var(--rp-vh) - 36px));border:1px solid var(--rp-border);border-radius:24px;box-shadow:var(--rp-shadow);overflow:hidden;background:var(--rp-bg);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);display:flex;flex-direction:column;animation:rp-open .26s cubic-bezier(.22,1,.36,1)}
 header{padding:14px 14px 14px 16px;background:linear-gradient(135deg,var(--rp-accent) 0%,#4f46e5 58%,#0891b2 135%);color:var(--rp-ink);display:flex;align-items:center;gap:11px;flex-shrink:0}
 .avatar{width:42px;height:42px;border-radius:14px;background:rgba(255,255,255,0.16);border:1px solid rgba(255,255,255,0.28);display:grid;place-items:center;flex-shrink:0;overflow:hidden}
 :host([data-avatar-bg="solid"]) .avatar{background:rgba(15,23,42,0.5)}
 :host([data-avatar-bg="transparent"]) .avatar{background:transparent;border-color:transparent}
 .avatar img,.avatar canvas{width:100%;height:100%;object-fit:contain;display:block}
 .hdr-info{flex:1;min-width:0}
 header strong{display:block;font-size:15.5px;font-weight:750;letter-spacing:-0.01em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
 .hdr-sub{display:flex;align-items:center;gap:6px;font-size:11.5px;opacity:.92;margin-top:1px}
 .hdr-dot{width:7px;height:7px;border-radius:50%;background:#4ade80;box-shadow:0 0 8px #4ade80;flex-shrink:0}
 .hdr-btns{display:flex;align-items:center;gap:2px}
 .hdr-btns button{width:30px;height:30px;padding:0;border-radius:9px;display:grid;place-items:center;color:var(--rp-ink)}
 .hdr-btns button:hover{background:rgba(255,255,255,0.18)}
 #close{font-size:20px;line-height:1}
 #log{flex:1;overflow-y:auto;overscroll-behavior:contain;padding:16px 14px;background:var(--rp-surface);display:flex;flex-direction:column;gap:4px}
 .msg-row{display:flex;align-items:flex-end;gap:8px;margin-top:8px}
 .msg-row.fresh{animation:rp-msg .2s ease-out}
 .msg-row.visitor{justify-content:flex-end}
 .mini-bot{width:28px;height:28px;border-radius:10px;background:linear-gradient(135deg,rgba(108,99,255,0.16),rgba(6,182,212,0.18));border:1px solid var(--rp-border);display:grid;place-items:center;flex-shrink:0;color:var(--rp-accent);overflow:hidden}
 .mini-bot img{width:100%;height:100%;object-fit:contain;display:block}
 .mini-bot.agent{background:rgba(22,163,74,0.14);color:#16a34a;border-color:rgba(22,163,74,0.3)}
 .msg{width:fit-content;max-width:82%;overflow-wrap:anywhere;padding:10px 14px;background:var(--rp-bubble);color:var(--rp-text);border:1px solid var(--rp-bubble-border);border-radius:16px 16px 16px 4px;box-shadow:0 2px 8px rgba(15,23,42,0.05);font-size:13.8px;line-height:1.5}
 .msg p{margin:0 0 6px}.msg p:last-child{margin-bottom:0}
 .msg ul{margin:4px 0;padding-left:18px}.msg li{margin:2px 0}
 .msg code{padding:1px 5px;border-radius:5px;background:rgba(108,99,255,0.12);font-family:ui-monospace,monospace;font-size:12.5px}
 .msg a{color:var(--rp-cyan);text-decoration:underline}
 .msg.visitor{margin-left:auto;background:linear-gradient(135deg,var(--rp-accent),#5b52f0);color:var(--rp-ink);border-color:transparent;border-radius:16px 16px 4px 16px;white-space:pre-wrap}
 .msg.visitor a{color:inherit}
 .msg.agent{border-color:rgba(22,163,74,0.32)}
 .meta{padding:2px 0 4px 36px;display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:11px;color:var(--rp-muted)}
 .meta.end{padding-left:0;justify-content:flex-end}
 .meta button{padding:2px 8px;font-size:11px;border-radius:999px;border:1px solid var(--rp-border);color:var(--rp-muted)}
 .meta button:hover{border-color:var(--rp-accent);color:var(--rp-text)}
 .meta [aria-pressed=true]{background:var(--rp-accent);border-color:var(--rp-accent);color:var(--rp-ink)}
 .typing-dots{display:inline-flex;align-items:center;gap:5px;padding:12px 15px;background:var(--rp-bubble);border:1px solid var(--rp-bubble-border);border-radius:16px 16px 16px 4px}
 .typing-dots span{width:7px;height:7px;border-radius:50%;background:linear-gradient(135deg,var(--rp-accent),var(--rp-cyan));animation:rp-dot 1.2s infinite ease-in-out}
 .typing-dots span:nth-child(2){animation-delay:.18s}
 .typing-dots span:nth-child(3){animation-delay:.36s}
 #suggestions{display:flex;flex-wrap:wrap;gap:7px;padding:10px 0 4px 36px}
 .chip{padding:7px 12px;border-radius:999px;font-size:12.5px;font-weight:600;background:var(--rp-bubble);color:var(--rp-accent);border:1px solid var(--rp-border);text-align:left;line-height:1.3}
 .chip:hover{background:rgba(108,99,255,0.1);border-color:var(--rp-accent)}
 #status{padding:6px 14px;color:var(--rp-accent);font-size:12.5px;font-weight:600;background:var(--rp-surface);border-top:1px solid var(--rp-border)}
 #status:empty{display:none}
 .actions{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 12px;font-size:12px;color:var(--rp-muted);background:var(--rp-bg-solid);border-top:1px solid var(--rp-border)}
 .actions button{padding:5px 9px;font-size:12px;border-radius:8px}
 .actions button:hover{background:rgba(108,99,255,0.1);color:var(--rp-accent)}
 #assist{background:var(--rp-surface);padding:10px 14px;font-size:12.5px;border-top:1px solid var(--rp-border)}
 #assist input,#prechat input{width:100%;min-width:0;background:var(--rp-bg-solid);color:var(--rp-text);border:1px solid var(--rp-border);border-radius:10px;padding:9px 11px;margin:6px 0;font-size:14px}
 #assist button,#prechat button{width:100%;padding:9px 12px;background:linear-gradient(135deg,var(--rp-accent),#4f46e5);color:var(--rp-ink);border-radius:10px}
 #prechat{background:var(--rp-surface);padding:14px;border-top:1px solid var(--rp-border)}
 #prechat p{margin:0 0 8px;font-size:13px;font-weight:600}
 form{display:flex;align-items:flex-end;gap:8px;margin:8px 12px 6px;padding:6px 6px 6px 12px;border:1px solid var(--rp-border);border-radius:18px;background:var(--rp-bg-solid);box-shadow:0 2px 10px rgba(15,23,42,0.04)}
 form:focus-within{border-color:var(--rp-accent);box-shadow:0 0 0 3px rgba(108,99,255,0.14)}
 textarea{width:100%;min-width:0;border:0;outline:none;padding:6px 0;color:var(--rp-text);background:transparent;font-size:14px;line-height:1.4;resize:none;max-height:110px;overflow-y:auto}
 textarea::placeholder{color:var(--rp-muted)}
 form button[aria-label="Send message"]{width:36px;height:36px;padding:0;border-radius:12px;background:linear-gradient(135deg,var(--rp-accent),var(--rp-cyan));color:var(--rp-ink);display:grid;place-items:center;flex-shrink:0}
 form button[aria-label="Send message"]:hover:not(:disabled){filter:brightness(1.06)}
 footer{display:flex;align-items:center;justify-content:center;gap:5px;font-size:11px;color:var(--rp-muted);padding:2px 10px 9px}
 @keyframes rp-float{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}
 @keyframes rp-pulse{0%,100%{transform:scale(.95);opacity:.65}50%{transform:scale(1.1);opacity:1}}
 @keyframes rp-blink{0%,45%,49%,94%,98%,100%{transform:scaleY(1)}47%,96%{transform:scaleY(.1)}}
 @keyframes rp-open{from{opacity:0;transform:translateY(14px) scale(.96)}to{opacity:1;transform:none}}
 @keyframes rp-pop{from{opacity:0;transform:translateY(8px) scale(.95)}to{opacity:1;transform:none}}
 @keyframes rp-msg{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
 @keyframes rp-dot{0%,80%,100%{transform:scale(.72);opacity:.45}40%{transform:scale(1.08);opacity:1}}
 @media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
 @media (max-width:520px){
   :host{bottom:calc(8px + env(safe-area-inset-bottom))}
   section{width:calc(100vw - 16px);height:calc(var(--rp-vh) - 18px - env(safe-area-inset-bottom));border-radius:20px}
   #open{width:58px;height:58px}
   :host([data-avatar-size="small"]) #open{width:50px;height:50px}
   :host([data-avatar-size="large"]) #open{width:66px;height:66px}
   textarea{font-size:16px}
   #prechat input,#assist input{font-size:16px}
 }
 </style>
 <div class="launcher-wrap">
   <div id="teaser" hidden role="button" tabindex="0"><span id="teaser-av" hidden></span><span id="teaser-text"></span><button id="teaser-x" type="button" aria-label="Dismiss welcome message">×</button></div>
   <button id="open" aria-label="Open AI assistant chat" aria-expanded="false"><span class="rp-mascot">${robotSvg(42, uid)}</span><span id="open-dot" aria-hidden="true"></span></button>
 </div>
 <section hidden aria-label="AI Assistant Chat" role="dialog">
   <header>
     <span class="avatar">${robotSvg(32, uid + "h")}</span>
     <div class="hdr-info">
       <strong></strong>
       <div class="hdr-sub"><span class="hdr-dot" aria-hidden="true"></span><span id="hdr-status">Online · AI Assistant</span></div>
     </div>
     <div class="hdr-btns">
       <button id="min" type="button" aria-label="Minimize chat"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><line x1="5" y1="15" x2="19" y2="15"/></svg></button>
       <button id="close" type="button" aria-label="Close chat">×</button>
     </div>
   </header>
   <div id="log" role="log" aria-live="polite"></div>
   <div id="status" role="status"></div>
   <div id="prechat" hidden><p>Enter your name and phone number to start chatting.</p><input id="lead-name" maxlength="120" aria-label="Your name" placeholder="Your name" autocomplete="name"><input id="lead-phone" type="tel" maxlength="40" aria-label="Phone number" placeholder="Phone number" autocomplete="tel"><button id="start-chat" type="button">Start chat</button></div>
   <div class="actions"><button id="human" type="button">Talk to a person</button><button id="new" type="button">New chat</button></div>
   <div id="assist" hidden>Request help from the team. Share contact details only if you want a follow-up.<input maxlength="254" aria-label="Email or phone (optional)" placeholder="Email or phone (optional)"><button id="request" type="button">Request support</button></div>
   <form><textarea aria-label="Message" required rows="1" maxlength="1200"></textarea><button type="submit" aria-label="Send message"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="19" x2="12" y2="5"/><polyline points="5 12 12 5 19 12"/></svg></button></form>
   <footer>Powered by ReplyPilot</footer>
 </section>`;

    const $ = (s) => shadow.querySelector(s);
    const applyTheme = () => {
      const mode = c.appearance || "light";
      const dark =
        mode === "dark" ||
        (mode === "auto" &&
          window.matchMedia?.("(prefers-color-scheme: dark)").matches);
      if (dark) host.setAttribute("data-theme", "dark");
      else host.removeAttribute("data-theme");
    };
    applyTheme();
    if (c.appearance === "auto" && window.matchMedia) {
      window
        .matchMedia("(prefers-color-scheme: dark)")
        .addEventListener?.("change", applyTheme);
    }

    host.style.setProperty("--rp-accent", c.color || "#6c63ff");
    const rgb = (c.color || "#6c63ff")
      .slice(1)
      .match(/../g)
      .map((v) => parseInt(v, 16));
    host.style.setProperty(
      "--rp-ink",
      rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114 > 170
        ? "#0f172a"
        : "#ffffff",
    );
    const side = c.position === "left" ? "left" : "right";
    host.setAttribute("data-pos", side);
    host.style[side] = window.innerWidth <= 520 ? "8px" : "18px";

    $("strong").textContent = c.title;
    const resolveUrl = (u) => (u && u.startsWith("/") ? root + u : u);
    const robot = c.robot_avatar || null;
    const rSize = robot?.size || "medium";
    const rBg = robot?.background || "gradient";
    const rIdle = robot ? robot.idle_animation !== false : true;
    const rModelUrl = resolveUrl(robot?.model_url);
    const rPosterUrl = resolveUrl(robot?.poster_url);
    const fallbackHdrUrl = resolveUrl(c.avatar || c.logo);
    let currentRobotImgUrl = rPosterUrl || fallbackHdrUrl || "";

    host.setAttribute("data-avatar-size", rSize);
    host.setAttribute("data-avatar-bg", rBg);
    host.setAttribute("data-idle", String(rIdle));
    if (robot?.id) host.setAttribute("data-robot-id", robot.id);

    const makeBotAvatarEl = (svgSize, svgUid) => {
      const url = currentRobotImgUrl;
      if (url) {
        const img = document.createElement("img");
        img.src = url;
        img.alt = robot?.name || c.title || "AI Assistant";
        img.decoding = "async";
        img.referrerPolicy = "no-referrer";
        img.onerror = () => {
          img.replaceWith(
            document.createRange().createContextualFragment(robotSvg(svgSize, svgUid)),
          );
        };
        return img;
      }
      return document.createRange().createContextualFragment(robotSvg(svgSize, svgUid));
    };

    if (currentRobotImgUrl) {
      $(".rp-mascot").replaceChildren(makeBotAvatarEl(42, uid));
      $(".avatar").replaceChildren(makeBotAvatarEl(32, uid + "h"));
      const tAv = $("#teaser-av");
      tAv.hidden = false;
      tAv.replaceChildren(makeBotAvatarEl(24, uid + "p"));
    }

    let launcher3DCtrl = null;
    let hdr3DCtrl = null;
    let lib3DPromise = null;
    const get3DLib = () => {
      if (!lib3DPromise) lib3DPromise = import(root + "/vendor/rp-robot3d.js");
      return lib3DPromise;
    };
    const pxBySize = { small: 42, medium: 52, large: 62 };

    async function ensureLauncher3D() {
      if (!rModelUrl || launcher3DCtrl || opened) return;
      try {
        const { mountRobot3D } = await get3DLib();
        if (opened || !host.isConnected || launcher3DCtrl) return;
        launcher3DCtrl = await mountRobot3D($(".rp-mascot"), {
          modelUrl: rModelUrl,
          posterUrl: rPosterUrl,
          alt: robot?.name || c.title,
          size: pxBySize[rSize] || 52,
          accent: robot?.accent || c.color || "#06b6d4",
          idleAnimation: rIdle,
          paused: opened,
          onSnapshot: (snap) => {
            if (!snap) return;
            currentRobotImgUrl = snap;
            shadow.querySelectorAll("#teaser-av img, .mini-bot.ai-av img").forEach((im) => {
              im.src = snap;
            });
          },
        });
      } catch {}
    }

    async function ensureHeader3D() {
      if (!rModelUrl || hdr3DCtrl || !opened) return;
      try {
        const { mountRobot3D } = await get3DLib();
        if (!opened || !host.isConnected || hdr3DCtrl) return;
        hdr3DCtrl = await mountRobot3D($(".avatar"), {
          modelUrl: rModelUrl,
          posterUrl: rPosterUrl,
          alt: robot?.name || c.title,
          size: 42,
          accent: robot?.accent || c.color || "#06b6d4",
          idleAnimation: rIdle,
          paused: !opened,
        });
      } catch {}
    }

    ensureLauncher3D();

    const input = $("form textarea"),
      status = $("#status"),
      log = $("#log"),
      teaser = $("#teaser");
    input.placeholder = c.placeholder || "Ask me anything...";

    const syncViewport = () => {
      const h = window.visualViewport?.height || window.innerHeight;
      host.style.setProperty("--rp-vh", `${Math.max(320, Math.round(h))}px`);
      host.style[side] = window.innerWidth <= 520 ? "8px" : "18px";
    };
    window.visualViewport?.addEventListener("resize", syncViewport);
    window.addEventListener("resize", syncViewport);
    syncViewport();

    let teaserDismissed = false;
    try {
      teaserDismissed = sessionStorage.getItem(dismissKey) === "1";
    } catch {}
    if (c.show_welcome_bubble !== false && !teaserDismissed) {
      const txt =
        (c.welcome_bubble_text || "").trim() ||
        `Hi there! Need any help? I'm ${c.title}, ready to help.`;
      $("#teaser-text").textContent = txt;
      setTimeout(() => {
        if (!opened && !teaserDismissed) teaser.hidden = false;
      }, 850);
    }

    const hideTeaser = (persist) => {
      teaser.hidden = true;
      if (persist) {
        teaserDismissed = true;
        try {
          sessionStorage.setItem(dismissKey, "1");
        } catch {}
      }
    };
    $("#teaser-x").onclick = (e) => {
      e.stopPropagation();
      hideTeaser(true);
    };
    teaser.onclick = () => toggle(true);
    teaser.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle(true);
      }
    };

    let state = "",
      handed = false,
      typingRow = null,
      renderedIds = new Set();

    function showTyping(on, label = "") {
      if (typingRow) {
        typingRow.remove();
        typingRow = null;
      }
      if (!on) return;
      const row = document.createElement("div");
      row.id = "typing-row";
      row.className = "msg-row assistant";
      const icon = document.createElement("span");
      icon.className = "mini-bot ai-av";
      icon.replaceChildren(makeBotAvatarEl(20, uid + "t"));
      const dots = document.createElement("div");
      dots.className = "typing-dots";
      dots.setAttribute("aria-label", label || "AI is typing");
      dots.innerHTML = "<span></span><span></span><span></span>";
      row.append(icon, dots);
      typingRow = row;
      log.append(row);
      log.scrollTop = log.scrollHeight;
    }

    function appendMessageRow(text, sender, isFresh = false) {
      const row = document.createElement("div");
      row.className = "msg-row " + sender + (isFresh ? " fresh" : "");
      if (sender !== "visitor") {
        const av = document.createElement("span");
        av.className = "mini-bot" + (sender === "agent" ? " agent" : " ai-av");
        if (sender === "agent") av.innerHTML = agentSvg();
        else av.replaceChildren(makeBotAvatarEl(20, uid + "m"));
        row.append(av);
      }
      const bubble = document.createElement("div");
      bubble.className = "msg " + sender;
      if (sender === "visitor") bubble.textContent = text;
      else renderRichText(bubble, text);
      row.append(bubble);
      log.append(row);
      return bubble;
    }

    function renderSuggestions() {
      const qs = c.suggested_questions || [];
      if (!qs.length) return;
      const wrap = document.createElement("div");
      wrap.id = "suggestions";
      for (const q of qs) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "chip";
        btn.textContent = q;
        btn.onclick = () => sendQuestion(q);
        wrap.append(btn);
      }
      log.append(wrap);
    }

    function display(data) {
      const needPrechat =
        !!c.prechat && !data.lead_captured && data.messages.length === 0;
      $("#prechat").hidden = !needPrechat;
      $("form").hidden = needPrechat;
      $(".actions").hidden = needPrechat;
      const next =
        JSON.stringify(data.messages) +
        data.handoff +
        data.closed +
        !!data.lead_captured;
      if (next === state) return;
      state = next;
      handed = data.handoff;
      $("#hdr-status").textContent = handed
        ? "Online · Support team"
        : c.ai
          ? "Online · AI Assistant"
          : "Online · Support";
      status.textContent = data.closed
        ? "Conversation closed. Send a message to reopen."
        : handed
          ? "Support notified — messages go straight to the support team."
          : "";
      showTyping(false);
      log.replaceChildren();
      if (c.welcome) appendMessageRow(c.welcome, "assistant", false);
      const nextIds = new Set();
      const hadHistory = renderedIds.size > 0;
      for (const m of data.messages) {
        nextIds.add(m.id);
        appendMessageRow(m.text, m.sender, hadHistory && !renderedIds.has(m.id));
        const meta = document.createElement("div");
        meta.className = "meta" + (m.sender === "visitor" ? " end" : "");
        const stamp = document.createElement("span");
        stamp.textContent =
          (m.sender === "agent" ? "Support team · " : "") +
          new Date(m.at).toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          });
        meta.append(stamp);
        if (m.sender === "assistant") {
          for (const helpful of [true, false]) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.textContent = helpful ? "Helpful" : "Unhelpful";
            btn.setAttribute("aria-pressed", String(m.helpful === helpful));
            btn.onclick = () => run("feedback", { message_id: m.id, helpful });
            meta.append(btn);
          }
        }
        log.append(meta);
      }
      renderedIds = nextIds;
      if (!needPrechat && data.messages.length === 0) renderSuggestions();
      $("#human").textContent = handed
        ? "Team requested · contact details"
        : "Talk to a person";
      log.scrollTop = log.scrollHeight;
    }

    async function run(path, body = {}) {
      if (busy) return;
      busy = true;
      clearTimeout(poll);
      shadow
        .querySelectorAll("button:not(#close):not(#min):not(#open):not(#teaser-x)")
        .forEach((b) => (b.disabled = true));
      if (path === "message") {
        status.textContent = handed || !c.ai ? "Sending…" : "Assistant is typing…";
        if (!handed && c.ai) showTyping(true);
      } else {
        status.textContent = "Loading…";
      }
      try {
        if (!token) {
          const data = await request("session");
          remember(data.token);
          display(data);
          if (path === "history") {
            status.textContent = "";
            return;
          }
        }
        const data = await request(path, { token, ...body });
        showTyping(false);
        display(data);
        if (path === "message") {
          input.value = "";
          input.style.height = "auto";
          pending = null;
        }
        if (path === "handoff") $("#assist").hidden = true;
        if (path === "lead") {
          $("#lead-name").value = "";
          $("#lead-phone").value = "";
          input.focus();
        }
        status.textContent = data.closed
          ? "Conversation closed. Send a message to reopen."
          : handed
            ? "Support notified — messages go straight to the support team."
            : "";
      } catch (err) {
        showTyping(false);
        status.textContent = err.message;
      } finally {
        busy = false;
        connect();
        shadow.querySelectorAll("button").forEach((b) => (b.disabled = false));
        schedule();
      }
    }

    let socket,
      reconnect,
      typingTimer,
      lastTyping = 0,
      syncTimer;
    disconnect = () => {
      clearTimeout(reconnect);
      clearTimeout(syncTimer);
      clearTimeout(typingTimer);
      const previous = socket;
      socket = null;
      previous?.close();
    };
    function connect() {
      if (!opened || !token || socket) return;
      const ws = (socket = new WebSocket(
        root.replace(/^http/, "ws") + "/api/v1/events",
      ));
      ws.onopen = () => {
        if (ws === socket) ws.send(JSON.stringify({ bot_id: bot, token }));
      };
      ws.onmessage = (e) => {
        if (ws !== socket || busy) return;
        const msg = JSON.parse(e.data);
        if (msg.event === "typing") {
          clearTimeout(typingTimer);
          status.textContent = "Support is typing…";
          showTyping(true, "Support is typing");
          typingTimer = setTimeout(() => {
            if (status.textContent === "Support is typing…")
              status.textContent = handed
                ? "Support notified — messages go straight to the support team."
                : "";
            showTyping(false);
          }, 2200);
        } else if (msg.event === "changed" || msg.event === "ready") {
          clearTimeout(syncTimer);
          syncTimer = setTimeout(() => schedule(1), 80);
        }
      };
      ws.onclose = () => {
        if (socket === ws) {
          socket = null;
          reconnect = setTimeout(connect, 3000);
        }
      };
    }

    input.addEventListener("input", () => {
      input.style.height = "auto";
      input.style.height = Math.min(input.scrollHeight, 110) + "px";
      if (socket?.readyState === 1 && Date.now() - lastTyping > 1100) {
        socket.send(JSON.stringify({ event: "typing" }));
        lastTyping = Date.now();
      }
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        $("form").requestSubmit();
      }
    });

    function schedule(delay) {
      clearTimeout(poll);
      if (!opened || !token) return;
      const current = token;
      poll = setTimeout(
        async () => {
          try {
            if (!busy && !document.hidden) {
              const data = await request("history", { token: current });
              if (!busy && token === current) display(data);
            }
          } catch (err) {
            status.textContent = err.message;
          } finally {
            schedule();
          }
        },
        delay ?? (socket?.readyState === 1 ? 20000 : handed ? 4000 : 10000),
      );
    }

    function toggle(show) {
      opened = show;
      if (show) hideTeaser(false);
      $(".launcher-wrap").hidden = show;
      $("#open").setAttribute("aria-expanded", String(show));
      $("section").hidden = !show;
      launcher3DCtrl?.setPaused(show);
      if (show) {
        syncViewport();
        if (hdr3DCtrl) hdr3DCtrl.setPaused(false);
        else ensureHeader3D();
        input.focus();
        run("history");
      } else {
        hdr3DCtrl?.setPaused(true);
        if (!launcher3DCtrl) ensureLauncher3D();
        disconnect();
        clearTimeout(poll);
        $("#open").focus();
      }
    }

    $("#open").onclick = () => toggle(true);
    $("#min").onclick = () => toggle(false);
    $("#close").onclick = () => toggle(false);
    shadow.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && opened) toggle(false);
    });
    $("#human").onclick = () => ($("#assist").hidden = !$("#assist").hidden);
    $("#request").onclick = () =>
      run("handoff", { contact: $("#assist input").value });

    async function submitPrechat() {
      const name = $("#lead-name").value.trim(),
        phone = $("#lead-phone").value.trim();
      if (!name) {
        status.textContent = "Please enter your name.";
        $("#lead-name").focus();
        return;
      }
      if (!/^[\d+\-\s()]{6,40}$/.test(phone)) {
        status.textContent = "Please enter a valid phone number.";
        $("#lead-phone").focus();
        return;
      }
      await run("lead", { name, phone });
    }
    $("#start-chat").onclick = submitPrechat;
    $("#lead-phone").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitPrechat();
      }
    };

    $("#new").onclick = () => {
      remember("");
      state = "";
      renderedIds = new Set();
      pending = null;
      showTyping(false);
      log.replaceChildren();
      input.value = "";
      input.style.height = "auto";
      $("#assist input").value = "";
      $("#assist").hidden = true;
      $("#lead-name").value = "";
      $("#lead-phone").value = "";
      run("history");
    };

    async function sendQuestion(rawText) {
      const text = rawText.trim();
      if (!text || busy) return;
      if (!pending || pending.text !== text)
        pending = { text, request_id: crypto.randomUUID() };
      input.readOnly = true;
      $("#suggestions")?.remove();
      const sending = appendMessageRow(text, "visitor", true);
      sending.style.opacity = "0.75";
      log.scrollTop = log.scrollHeight;
      input.value = "";
      input.style.height = "auto";
      await run("message", pending);
      sending.remove();
      if (pending) input.value = text;
      input.readOnly = false;
      input.focus();
    }

    $("form").onsubmit = async (e) => {
      e.preventDefault();
      await sendQuestion(input.value);
    };

    document.body.append(host);
  }

  function boot() {
    request("config")
      .then(mount)
      .catch(() =>
        console.warn(
          "ReplyPilot widget unavailable. Check the allowed website origin and service status.",
        ),
      );
  }
  if (document.body) boot();
  else document.addEventListener("DOMContentLoaded", boot, { once: true });
})();
