export function knowledgePage({ body, biz, api, esc, field, toast }) {
  const request = (path, data, method) =>
    api(
      "knowledge/" + path + "?business_id=" + encodeURIComponent(biz.id),
      data,
      method,
    );
  const date = (value) => new Date(value + "Z").toLocaleString();
  body.innerHTML = `<div class="overview-split" style="margin-top:0;align-items:start">
 <section class="panel">
 <h3>Add a source</h3><p>Use information you have permission to share with your assistant.</p>
 <form><label>Source type<select id="kind"><option value="upload">Document</option><option value="manual">Text or FAQ</option><option value="website">Public website</option></select></label>
 <div id="entry"></div><button class="action">Add source</button> <span role="alert" class="danger"></span></form></section>
 <section class="panel"><div class="spread"><h3>Sources</h3><button class="outline btn-sm" id="reload">Refresh</button></div>
 <div id="sync" role="status" class="small muted mt-1">Loading sources…</div><div id="sources" class="mt-2"></div></section></div>`;
  const kind = body.querySelector("#kind"),
    form = body.querySelector("form"),
    list = body.querySelector("#sources"),
    sync = body.querySelector("#sync"),
    error = form.querySelector("[role=alert]");
  kind.onchange = () => {
    error.textContent = "";
    body.querySelector("#entry").innerHTML = {
      upload:
        '<label class="dropzone"><i class="bi bi-cloud-arrow-up"></i>Drop a PDF, DOCX, TXT or CSV here or choose a file · 5 MB max<input type="file" name="file" required accept=".pdf,.docx,.csv,.txt"></label>',
      manual:
        field("title", "Title") +
        '<label>Knowledge<textarea rows="6" name="content" required></textarea></label>',
      website:
        field("url", "Public HTTPS URL", "url") +
        "<p>Up to three pages on the same host. Redirects and query strings are excluded.</p>",
    }[kind.value];
    const drop = form.querySelector(".dropzone");
    if (drop) {
      drop.ondragover = (e) => e.preventDefault();
      drop.ondrop = (e) => {
        e.preventDefault();
        if (e.dataTransfer.files.length === 1)
          drop.querySelector("input").files = e.dataTransfer.files;
        else error.textContent = "Choose one file at a time.";
      };
    }
  };
  kind.onchange();
  let timer,
    version = 0,
    last = "",
    busy = false;
  function draw(items) {
    const failed = items.filter((s) => s.status === "Failed").length;
    list.innerHTML = items.length
      ? `<p>${items.length} total · ${items.filter((s) => s.chunks > 0).length} extracted · ${items.filter((s) => s.status === "Indexed").length} indexed · ${failed} failed</p>`
      : "<p>No sources yet. Add a document, website or FAQ above.</p>";
    if (items.some((s) => s.needs_setup))
      list.insertAdjacentHTML(
        "beforeend",
        '<p class="setup">Text extracted. Embeddings need a Gemini key, embedding model and Qdrant URL. These sources are unavailable for AI search.</p>',
      );
    for (const s of items) {
      const row = document.createElement("article");
      row.dataset.id = s.id;
      row.className = "rowline";
      const bad = s.status === "Failed",
        path = "sources/" + s.id;
      row.innerHTML = `<div class="spread"><h3>${esc(s.title)}</h3><span class="pill ${bad ? "danger" : ""}">${esc(s.status)}</span></div>
 <p>${esc(s.kind)} · ${s.chunks} chunk${s.chunks === 1 ? "" : "s"} · Updated ${date(s.updated)}</p>
 ${s.failure ? `<p class="danger">${esc(s.failure)} Attempt ${s.attempts} of 3. ${s.retry_at ? "Retry scheduled for " + date(s.retry_at) : ""}</p>` : ""}
 <div class="lineup"><button class="outline">Preview</button><button class="outline">${bad ? "Retry" : "Reprocess"}</button><button class="danger">Delete</button></div>
 <dialog><div class="spread"><h3>${esc(s.title)}</h3><button class="outline">Close</button></div><p>${esc(s.kind)} · Added ${date(s.created)}</p><strong>Extracted text · first 1,400 characters</strong><pre></pre></dialog>`;
      const [preview, retry, remove, close] = row.querySelectorAll("button"),
        dialog = row.querySelector("dialog");
      close.onclick = () => dialog.close();
      preview.onclick = async () => {
        dialog.showModal();
        const text = dialog.querySelector("pre");
        text.textContent = "Loading preview…";
        try {
          text.textContent =
            (await request(path)).preview || "No text extracted yet.";
        } catch (err) {
          text.textContent = err.message;
        }
      };
      async function mutate(deleting) {
        if (
          busy ||
          (deleting &&
            !confirm("Delete this source and all its chunks and vectors?"))
        )
          return;
        busy = true;
        version++;
        const btn = deleting ? remove : retry,
          old = btn.textContent;
        btn.disabled = true;
        btn.textContent = "Working…";
        try {
          if (deleting) await request(path, undefined, "DELETE");
          else await request(path + (bad ? "/retry" : "/reprocess"), {});
          toast(deleting ? "Source deleted." : "Processing queued.");
        } catch (err) {
          toast(err.message);
        } finally {
          busy = false;
          btn.disabled = false;
          btn.textContent = old;
          refresh();
        }
      }
      retry.onclick = () => mutate(false);
      remove.onclick = () => mutate(true);
      list.append(row);
    }
  }
  async function refresh() {
    if (!body.isConnected) return;
    clearTimeout(timer);
    const current = ++version;
    let delay = 1500;
    try {
      if (busy || body.querySelector("dialog[open]")) return;
      const items = await request("sources");
      if (
        current !== version ||
        !body.isConnected ||
        body.querySelector("dialog[open]")
      )
        return;
      const data = JSON.stringify(items);
      if (last !== data) {
        draw(items);
        last = data;
      }
      sync.textContent = "";
      if (
        !items.some(
          (s) =>
            ["Queued", "Extracted"].includes(s.status) ||
            (s.status === "Embedding pending" && !s.needs_setup),
        )
      )
        delay = 12000;
    } catch (err) {
      sync.textContent = err.message + " Retrying…";
      delay = 8000;
    } finally {
      if (current === version && body.isConnected)
        timer = setTimeout(refresh, delay);
    }
  }
  form.onsubmit = async (e) => {
    e.preventDefault();
    const button = form.querySelector("button");
    error.textContent = "";
    button.disabled = true;
    kind.disabled = true;
    button.textContent = "Adding…";
    try {
      const data = new FormData(form);
      if (data.get("file")?.size > 5242880) throw Error("File exceeds 5 MB.");
      await request(
        kind.value,
        kind.value === "upload" ? data : Object.fromEntries(data),
      );
      kind.onchange();
      toast("Source queued. Processing updates automatically.");
      await refresh();
    } catch (err) {
      error.textContent = err.message;
    } finally {
      button.disabled = false;
      kind.disabled = false;
      button.textContent = "Add source";
    }
  };
  body.querySelector("#reload").onclick = refresh;
  return refresh();
}
