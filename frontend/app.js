/**
 * Generator Modele de Examen — Frontend Logic
 *
 * State machine:
 *   upload → configure → loading → downloads
 *
 * API calls:
 *   POST /api/upload-model  (multipart)
 *   POST /api/generate      (JSON)
 */

"use strict";

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
const state = {
  structureId: null,
  structureData: null,
};

// ---------------------------------------------------------------------------
// DOM refs
// ---------------------------------------------------------------------------
const $ = id => document.getElementById(id);

const sections = {
  upload:     $("step-upload"),
  configure:  $("step-configure"),
  loading:    $("step-loading"),
  downloads:  $("step-downloads"),
};

// ---------------------------------------------------------------------------
// Section visibility
// ---------------------------------------------------------------------------
function showOnly(name) {
  Object.entries(sections).forEach(([key, el]) => {
    el.classList.toggle("hidden", key !== name);
  });
}

// ---------------------------------------------------------------------------
// Dropzone setup
// ---------------------------------------------------------------------------
const dropzone  = $("dropzone");
const fileInput = $("file-input");

$("choose-file-btn").addEventListener("click", () => fileInput.click());

dropzone.addEventListener("click", e => {
  if (e.target.id !== "choose-file-btn") fileInput.click();
});

dropzone.addEventListener("keydown", e => {
  if (e.key === "Enter" || e.key === " ") fileInput.click();
});

dropzone.addEventListener("dragover", e => {
  e.preventDefault();
  dropzone.classList.add("drag-over");
});

dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));

dropzone.addEventListener("drop", e => {
  e.preventDefault();
  dropzone.classList.remove("drag-over");
  const file = e.dataTransfer?.files?.[0];
  if (file) handleFileSelected(file);
});

fileInput.addEventListener("change", () => {
  if (fileInput.files?.[0]) handleFileSelected(fileInput.files[0]);
});

// ---------------------------------------------------------------------------
// Question-type radio → show/hide options-count row
// ---------------------------------------------------------------------------
const MCQ_TYPES = new Set(["multiple_choice", "multiple_select"]);

document.querySelectorAll('input[name="question-type"]').forEach(radio => {
  radio.addEventListener("change", () => {
    $("options-count-row").classList.toggle("hidden", !MCQ_TYPES.has(radio.value));
  });
});

// ---------------------------------------------------------------------------
// Upload flow
// ---------------------------------------------------------------------------
async function handleFileSelected(file) {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    showError("upload-error", "Sunt acceptate doar fișiere PDF.");
    return;
  }

  hideError("upload-error");
  showFileBadge(file.name);
  setLoadingMsg("Se încarcă și se analizează structura examenului…");
  showOnly("loading");

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/upload-model", { method: "POST", body: formData });
    const data = await res.json();

    if (!res.ok) {
      showOnly("upload");
      showError("upload-error", data.detail || "Încărcarea a eșuat.");
      return;
    }

    state.structureId   = data.structure_id;
    state.structureData = data;
    renderStructureSummary(data);
    showOnly("configure");

  } catch (err) {
    showOnly("upload");
    showError("upload-error", `Eroare de rețea: ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// Generate flow
// ---------------------------------------------------------------------------
$("generate-btn").addEventListener("click", () => generateModels());

async function generateModels() {
  // Number of models
  const n = parseInt($("num-models").value, 10);
  if (!n || n < 1 || n > 20) {
    showError("generate-error", "Introduceți un număr de modele între 1 și 20.");
    return;
  }

  // num_questions — optional override
  const numQRaw = $("num-questions").value.trim();
  let numQuestions = null;
  if (numQRaw !== "") {
    numQuestions = parseInt(numQRaw, 10);
    if (!numQuestions || numQuestions < 1 || numQuestions > 100) {
      showError("generate-error", "Numărul de exerciții trebuie să fie între 1 și 100.");
      return;
    }
  }

  // question_type — optional override
  const qtRadio = document.querySelector('input[name="question-type"]:checked');
  const questionType = (qtRadio && qtRadio.value !== "auto") ? qtRadio.value : null;

  // options_count — only relevant for MCQ types
  let optionsCount = null;
  if (questionType && MCQ_TYPES.has(questionType)) {
    const ocRaw = $("options-count").value.trim();
    if (ocRaw !== "") {
      optionsCount = parseInt(ocRaw, 10);
      if (!optionsCount || optionsCount < 2 || optionsCount > 8) {
        showError("generate-error", "Numărul de variante trebuie să fie între 2 și 8.");
        return;
      }
    }
  }

  // coding_language — optional override
  const langVal = $("coding-lang").value;
  const codingLanguage = (langVal && langVal !== "auto") ? langVal : null;

  // difficulty — optional override
  const diffRadio = document.querySelector('input[name="difficulty"]:checked');
  const difficulty = (diffRadio && diffRadio.value !== "auto") ? diffRadio.value : null;

  hideError("generate-error");
  setLoadingMsg(`Se generează ${n} model${n > 1 ? "e" : ""}…`);
  showOnly("loading");

  // Collect per-category question counts from the editable inputs
  const catInputs = document.querySelectorAll(".cat-count-input");
  let categoryOverrides = null;
  if (catInputs.length > 0) {
    categoryOverrides = {};
    catInputs.forEach(input => {
      const val = parseInt(input.value, 10);
      categoryOverrides[input.dataset.category] = isNaN(val) ? 0 : Math.max(0, val);
    });
  }

  const body = {
    structure_id:     state.structureId,
    number_of_models: n,
  };
  if (numQuestions      !== null) body.num_questions      = numQuestions;
  if (questionType      !== null) body.question_type      = questionType;
  if (optionsCount      !== null) body.options_count      = optionsCount;
  if (codingLanguage    !== null) body.coding_language    = codingLanguage;
  if (difficulty        !== null) body.difficulty         = difficulty;
  if (categoryOverrides !== null) body.category_overrides = categoryOverrides;

  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();

    if (!res.ok) {
      showOnly("configure");
      showError("generate-error", data.detail || "Generarea a eșuat.");
      return;
    }

    renderDownloads(data);
    showOnly("downloads");

  } catch (err) {
    showOnly("configure");
    showError("generate-error", `Eroare de rețea: ${err.message}`);
  }
}

// ---------------------------------------------------------------------------
// Start over
// ---------------------------------------------------------------------------
$("start-over-btn").addEventListener("click", () => {
  state.structureId   = null;
  state.structureData = null;
  fileInput.value     = "";
  $("upload-filename").classList.add("hidden");
  hideError("upload-error");
  hideError("generate-error");
  // Reset form fields
  $("num-questions").value = "";
  $("options-count").value = "4";
  $("coding-lang").value   = "auto";
  document.querySelector('input[name="question-type"][value="auto"]').checked = true;
  document.querySelector('input[name="difficulty"][value="auto"]').checked = true;
  $("options-count-row").classList.add("hidden");
  showOnly("upload");
});

// ---------------------------------------------------------------------------
// Render helpers
// ---------------------------------------------------------------------------
function renderStructureSummary(data) {
  const grid = $("structure-summary");
  const cats = data.category_distribution || {};

  const catRows = Object.entries(cats)
    .map(([cat, n]) => `
      <div class="cat-override-row">
        <span class="cat-name">${cat}</span>
        <input
          type="number"
          class="cat-count-input"
          data-category="${cat}"
          value="${n}"
          min="0"
          max="30"
          aria-label="Număr întrebări pentru ${cat}"
        />
      </div>`)
    .join("");

  grid.innerHTML = `
    <div class="stat-card">
      <div class="stat-value">${data.total_questions}</div>
      <div class="stat-label">Total întrebări</div>
    </div>
    <div class="stat-card">
      <div class="stat-value">${capitalize(data.layout.replace("_", " "))}</div>
      <div class="stat-label">Format detectat</div>
    </div>
    <div class="stat-card">
      <div class="stat-value">${Object.keys(cats).length}</div>
      <div class="stat-label">Categorii găsite</div>
    </div>
    <div class="category-list">
      <div class="stat-label">Exerciții pe categorie <span class="control-hint">(editabil)</span></div>
      <div class="category-overrides">
        ${catRows || "<em>Nicio categorie detectată</em>"}
      </div>
    </div>
  `;
}

function renderDownloads(data) {
  const list = $("download-list");
  list.innerHTML = "";

  // ZIP row (only if multiple models)
  if (data.zip_download_url) {
    const zipRow = document.createElement("div");
    zipRow.className = "zip-row";
    zipRow.innerHTML = `
      <a class="btn btn-secondary" href="${data.zip_download_url}" download>
        ↓ Descarcă toate ca ZIP
      </a>
    `;
    list.appendChild(zipRow);
  }

  // Individual PDFs
  data.models.forEach(m => {
    const item = document.createElement("div");
    item.className = "dl-item";
    item.innerHTML = `
      <div>
        <div class="dl-item-label">Modelul ${m.model_number}</div>
        <div class="dl-item-sub">${m.model_id}</div>
      </div>
      <a class="btn-dl" href="${m.download_url}" download>↓ PDF</a>
    `;
    list.appendChild(item);
  });
}

// ---------------------------------------------------------------------------
// UI utilities
// ---------------------------------------------------------------------------
function showFileBadge(name) {
  const el = $("upload-filename");
  el.textContent = `✓ ${name}`;
  el.classList.remove("hidden");
}

function setLoadingMsg(msg) {
  $("loading-msg").textContent = msg;
}

function showError(id, msg) {
  const el = $(id);
  el.textContent = msg;
  el.classList.remove("hidden");
}

function hideError(id) {
  $(id).classList.add("hidden");
}

function capitalize(str) {
  return str.charAt(0).toUpperCase() + str.slice(1);
}
