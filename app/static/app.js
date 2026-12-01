// Plain vanilla JS for the AI Document Q&A UI.
// Security rule: ALWAYS render server-provided strings with textContent, never innerHTML.

const HEALTH_REFRESH_MS = 30000;
const ASK_TIMEOUT_MS = 180000;

const healthBadge = document.getElementById("health-badge");
const healthDetails = document.getElementById("health-details");
const refreshHealthBtn = document.getElementById("refresh-health-btn");

const uploadForm = document.getElementById("upload-form");
const pdfFileInput = document.getElementById("pdf-file-input");
const uploadBtn = document.getElementById("upload-btn");
const uploadStatus = document.getElementById("upload-status");

const refreshDocsBtn = document.getElementById("refresh-docs-btn");
const docsStatus = document.getElementById("docs-status");
const documentsList = document.getElementById("documents-list");
const docSelect = document.getElementById("doc-select");

const askForm = document.getElementById("ask-form");
const questionInput = document.getElementById("question-input");
const askBtn = document.getElementById("ask-btn");
const askTimer = document.getElementById("ask-timer");
const askError = document.getElementById("ask-error");
const answerBox = document.getElementById("answer-box");
const answerText = document.getElementById("answer-text");
const sourcesList = document.getElementById("sources-list");
const timingsText = document.getElementById("timings-text");

function setStatus(el, message, isError) {
  el.textContent = message;
  el.className = isError ? "status-msg status-error" : "status-msg status-ok";
}

function addHealthCard(title, statusText) {
  const card = document.createElement("div");
  card.className = "health-item";

  const strong = document.createElement("strong");
  strong.textContent = title;

  const span = document.createElement("span");
  span.textContent = statusText;

  card.appendChild(strong);
  card.appendChild(span);
  healthDetails.appendChild(card);
}

async function fetchHealth() {
  try {
    const resp = await fetch("/health");
    const data = await resp.json();
    const checks = data.checks || {};

    healthDetails.replaceChildren();

    const pgStatus = checks.postgres ? checks.postgres.status : "unknown";
    const qdStatus = checks.qdrant ? checks.qdrant.status : "unknown";
    const emb = checks.models ? checks.models.embedding_model : null;
    const llm = checks.models ? checks.models.llm_model : null;

    addHealthCard("PostgreSQL", pgStatus);
    addHealthCard("Qdrant", qdStatus);
    addHealthCard("Embeddings", emb ? `${emb.status} (${emb.name})` : "unknown");

    let llmText = llm ? `${llm.status} (${llm.name})` : "unknown";
    if (llm && llm.warmed_up === true) {
      llmText += " [warmed up]";
    } else if (llm && llm.warmed_up === false) {
      llmText += " [warm-up failed]";
    } else if (llm && llm.warmed_up === null) {
      llmText += " [warm-up skipped]";
    }
    addHealthCard("LLM", llmText);

    if (resp.ok && data.status === "ok") {
      healthBadge.textContent = "Healthy";
      healthBadge.className = "badge badge-ok";
    } else {
      healthBadge.textContent = "Degraded (503)";
      healthBadge.className = "badge badge-error";
    }
  } catch (err) {
    healthBadge.textContent = "Unreachable";
    healthBadge.className = "badge badge-error";
    healthDetails.replaceChildren();
    addHealthCard("API", "Failed to reach /health");
  }
}

async function fetchDocuments() {
  try {
    const resp = await fetch("/documents");
    if (!resp.ok) {
      setStatus(docsStatus, `Failed to load documents (HTTP ${resp.status}).`, true);
      return;
    }
    const docs = await resp.json();

    documentsList.replaceChildren();
    const prevSelected = docSelect.value;
    docSelect.replaceChildren();

    const allOpt = document.createElement("option");
    allOpt.value = "";
    allOpt.textContent = "All documents";
    docSelect.appendChild(allOpt);

    if (docs.length === 0) {
      docsStatus.textContent = "No documents uploaded yet.";
      docsStatus.className = "status-msg";
      return;
    }

    docsStatus.textContent = "";
    for (const doc of docs) {
      const li = document.createElement("li");
      li.className = "doc-item";

      const info = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = doc.filename;

      const meta = document.createElement("div");
      meta.className = "doc-meta";
      meta.textContent = `ID ${doc.id} | ${doc.page_count} page(s) | ${doc.chunk_count} chunk(s)`;

      info.appendChild(title);
      info.appendChild(meta);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-danger";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", () => handleDelete(doc.id, doc.filename));

      li.appendChild(info);
      li.appendChild(delBtn);
      documentsList.appendChild(li);

      const opt = document.createElement("option");
      opt.value = String(doc.id);
      opt.textContent = `${doc.filename} (ID ${doc.id})`;
      docSelect.appendChild(opt);
    }

    if (prevSelected) {
      docSelect.value = prevSelected;
    }
  } catch (err) {
    setStatus(docsStatus, "Could not load documents from server.", true);
  }
}

async function handleDelete(docId, filename) {
  if (!window.confirm(`Delete "${filename}" (ID ${docId})?`)) {
    return;
  }

  try {
    const resp = await fetch(`/documents/${docId}`, { method: "DELETE" });
    if (resp.ok) {
      setStatus(docsStatus, `Deleted "${filename}".`, false);
      await fetchDocuments();
    } else if (resp.status === 404) {
      setStatus(docsStatus, "Document was already deleted.", true);
      await fetchDocuments();
    } else if (resp.status === 503) {
      setStatus(docsStatus, "Could not delete: vector database is temporarily unavailable.", true);
    } else {
      setStatus(docsStatus, `Delete failed (HTTP ${resp.status}).`, true);
    }
  } catch (err) {
    setStatus(docsStatus, "Network error while deleting document.", true);
  }
}

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = pdfFileInput.files[0];
  if (!file) {
    setStatus(uploadStatus, "Please choose a PDF file first.", true);
    return;
  }

  uploadBtn.disabled = true;
  uploadStatus.textContent = "Uploading and indexing...";
  uploadStatus.className = "status-msg";

  const formData = new FormData();
  formData.append("file", file);

  try {
    const resp = await fetch("/upload", { method: "POST", body: formData });
    const data = await resp.json().catch(() => ({}));

    if (resp.status === 201) {
      setStatus(
        uploadStatus,
        `Uploaded "${data.filename}" (ID ${data.id}, ${data.chunk_count} chunk(s)).`,
        false
      );
      uploadForm.reset();
      await fetchDocuments();
    } else if (resp.status === 409) {
      const existingId = data.detail && data.detail.document_id ? data.detail.document_id : "?";
      setStatus(
        uploadStatus,
        `Duplicate file: this PDF is already uploaded (existing ID ${existingId}).`,
        true
      );
    } else if (resp.status === 413) {
      setStatus(uploadStatus, "File is too large. Please upload a smaller PDF.", true);
    } else if (resp.status === 422) {
      setStatus(
        uploadStatus,
        "Could not extract text from this PDF (it may be scanned or corrupted).",
        true
      );
    } else if (resp.status === 400) {
      setStatus(
        uploadStatus,
        data.detail || "Invalid file. Please upload a non-empty PDF.",
        true
      );
    } else if (resp.status === 503) {
      setStatus(
        uploadStatus,
        "Upload failed because the database or embedding service is temporarily unavailable.",
        true
      );
    } else {
      setStatus(uploadStatus, `Upload failed (HTTP ${resp.status}).`, true);
    }
  } catch (err) {
    setStatus(uploadStatus, "Network error while uploading PDF.", true);
  } finally {
    uploadBtn.disabled = false;
  }
});

askForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (!question) {
    askError.textContent = "Please enter a question.";
    return;
  }

  askError.textContent = "";
  answerBox.classList.add("hidden");
  askBtn.disabled = true;

  let elapsedSeconds = 0;
  askTimer.textContent = "Thinking... 0s";
  const timerInterval = window.setInterval(() => {
    elapsedSeconds += 1;
    askTimer.textContent = `Thinking... ${elapsedSeconds}s`;
  }, 1000);

  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), ASK_TIMEOUT_MS);

  const payload = { question };
  if (docSelect.value) {
    payload.document_id = Number(docSelect.value);
  }

  try {
    const resp = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    const data = await resp.json().catch(() => ({}));

    if (resp.ok) {
      answerText.textContent = data.answer || "";
      sourcesList.replaceChildren();

      const sources = Array.isArray(data.sources) ? data.sources : [];
      if (sources.length === 0) {
        const li = document.createElement("li");
        li.textContent = "No sources cited.";
        sourcesList.appendChild(li);
      } else {
        for (const src of sources) {
          const li = document.createElement("li");
          const page = src.page_number !== null && src.page_number !== undefined ? src.page_number : "?";
          li.textContent = `${src.filename} — Page ${page} (chunk ${src.chunk_index}, score ${Number(src.score).toFixed(3)})`;
          sourcesList.appendChild(li);
        }
      }

      const t = data.timings_ms || {};
      timingsText.textContent = `Retrieval: ${t.retrieval ?? 0} ms | Generation: ${t.generation ?? 0} ms | Total: ${t.total ?? 0} ms`;
      answerBox.classList.remove("hidden");
    } else if (resp.status === 503) {
      askError.textContent = "System is busy or temporarily unavailable, please try again.";
    } else if (resp.status === 422) {
      askError.textContent = "Invalid question (empty or exceeds maximum length).";
    } else if (resp.status === 404) {
      askError.textContent = "Selected document was not found.";
    } else {
      askError.textContent = `Request failed (HTTP ${resp.status}).`;
    }
  } catch (err) {
    if (err.name === "AbortError") {
      askError.textContent = "Request timed out after 180 seconds. Please try again.";
    } else {
      askError.textContent = "Network error while waiting for answer.";
    }
  } finally {
    window.clearInterval(timerInterval);
    window.clearTimeout(timeoutId);
    askTimer.textContent = "";
    askBtn.disabled = false;
  }
});

refreshHealthBtn.addEventListener("click", fetchHealth);
refreshDocsBtn.addEventListener("click", fetchDocuments);

fetchHealth();
fetchDocuments();
window.setInterval(fetchHealth, HEALTH_REFRESH_MS);
