(() => {
  const $ = (id) => document.getElementById(id);

  const uploadSection = $("upload-section");
  const progressSection = $("progress-section");
  const editorSection = $("editor-section");
  const dropzone = $("dropzone");
  const fileInput = $("file-input");
  const pickBtn = $("pick-file-btn");
  const uploadBtn = $("upload-btn");
  const fileName = $("file-name");
  const uploadError = $("upload-error");
  const progressMessage = $("progress-message");
  const stemsEl = $("stems");
  const mixBtn = $("mix-btn");
  const mixStatus = $("mix-status");
  const resultEl = $("result");

  let instruments = [];
  let sessionId = null;
  let pollTimer = null;
  let stemDefs = [];

  const SPECIAL_OPTIONS = [
    { id: "__keep__", name: "Keep Original Audio" },
    { id: "__mute__", name: "Mute" },
  ];

  async function fetchInstruments() {
    const res = await fetch("/api/instruments");
    const data = await res.json();
    instruments = data.instruments;
  }

  function setUploadError(msg) {
    uploadError.textContent = msg || "";
  }

  function resetUI() {
    uploadSection.hidden = false;
    progressSection.hidden = true;
    editorSection.hidden = true;
    resultEl.hidden = true;
  }

  function showProgress() {
    uploadSection.hidden = true;
    progressSection.hidden = false;
    editorSection.hidden = true;
  }

  pickBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    const f = fileInput.files[0];
    if (f) {
      fileName.textContent = f.name;
      uploadBtn.disabled = false;
      setUploadError("");
    }
  });

  ["dragenter", "dragover"].forEach((ev) =>
    dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("dragging"); })
  );
  ["dragleave", "drop"].forEach((ev) =>
    dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("dragging"); })
  );
  dropzone.addEventListener("drop", (e) => {
    const f = e.dataTransfer.files[0];
    if (f) {
      fileInput.files = e.dataTransfer.files;
      fileName.textContent = f.name;
      uploadBtn.disabled = false;
      setUploadError("");
    }
  });

  uploadBtn.addEventListener("click", async () => {
    const f = fileInput.files[0];
    if (!f) return;
    setUploadError("");
    uploadBtn.disabled = true;
    try {
      const form = new FormData();
      form.append("file", f);
      form.append("denoise", $("denoise-toggle").checked ? "true" : "false");
      const res = await fetch("/api/upload", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "upload failed");
      sessionId = data.session_id;
      showProgress();
      startPolling();
    } catch (err) {
      uploadBtn.disabled = false;
      setUploadError(String(err.message || err));
    }
  });

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(poll, 1500);
    poll();
  }

  async function poll() {
    if (!sessionId) return;
    const res = await fetch(`/api/session/${sessionId}`);
    const state = await res.json();
    if (state.status === "error") {
      clearInterval(pollTimer);
      uploadBtn.disabled = false;
      uploadSection.hidden = false;
      progressSection.hidden = true;
      setUploadError("Processing failed: " + state.message);
      return;
    }
    if (state.status === "ready") {
      clearInterval(pollTimer);
      progressSection.hidden = true;
      editorSection.hidden = false;
      stemDefs = state.stems;
      buildEditor(state);
      return;
    }
    progressMessage.textContent = state.message || "Working...";
  }

  function buildEditor(state) {
    const analysis = state.analysis;
    if (analysis) {
      const panel = document.createElement("div");
      panel.className = "analysis-panel";
      const title = document.createElement("h3");
      title.textContent = "AI Analysis of your song";
      panel.appendChild(title);
      const meta = document.createElement("p");
      meta.className = "analysis-meta";
      meta.innerHTML =
        `<b>${analysis.key}</b> (conf ${analysis.key_confidence}) &middot; ` +
        `<b>${analysis.bpm} BPM</b> &middot; chords: <b>${(analysis.chords || []).join(", ") || "n/a"}</b>`;
      panel.appendChild(meta);
      const grid = document.createElement("div");
      grid.className = "analysis-grid";
      state.stems.forEach((stem) => {
        const a = analysis.stems && analysis.stems[stem.key];
        const cell = document.createElement("div");
        cell.className = "analysis-cell";
        cell.innerHTML =
          `<span class="analysis-stem">${stem.label}</span>` +
          `<span class="analysis-detected">${a ? a.detected : "n/a"}</span>` +
          `<span class="analysis-notes">${a ? a.note_count + " notes" : ""}` +
          (a && a.pitch_range ? ` &middot; ${a.pitch_range[0]}–${a.pitch_range[1]}` : "") +
          `</span>`;
        grid.appendChild(cell);
      });
      panel.appendChild(grid);
      stemsEl.appendChild(panel);
    }

    state.stems.forEach((stem) => {
      const a = analysis && analysis.stems && analysis.stems[stem.key];
      const defaultInstr =
        (a && a.default_instrument) ||
        (stem.key === "vocals" ? "flute" :
         stem.key === "drums" ? "__keep__" :
         stem.key === "bass" ? "electric_bass" : "acoustic_grand_piano");

      const card = document.createElement("div");
      card.className = "stem";

      const left = document.createElement("div");
      const title = document.createElement("p");
      title.className = "stem-title";
      title.textContent = stem.label;
      left.appendChild(title);

      if (stem.audio_url) {
        const tag = document.createElement("span");
        tag.className = "stem-tag";
        tag.textContent = "original";
        left.appendChild(tag);
        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = stem.audio_url;
        left.appendChild(audio);
      } else {
        const tag = document.createElement("span");
        tag.className = "stem-tag";
        tag.textContent = stem.has_midi ? "transcribed" : "pending";
        left.appendChild(tag);
      }

      const right = document.createElement("div");
      right.className = "stem-controls";

      const select = document.createElement("select");
      SPECIAL_OPTIONS.forEach((o) => {
        const opt = document.createElement("option");
        opt.value = o.id;
        opt.textContent = o.name;
        select.appendChild(opt);
      });
      instruments.forEach((inst) => {
        const opt = document.createElement("option");
        opt.value = inst.id;
        opt.textContent = inst.name;
        select.appendChild(opt);
      });
      select.value = defaultInstr;
      right.appendChild(select);

      const previewBtn = document.createElement("button");
      previewBtn.className = "btn preview-btn";
      previewBtn.textContent = "Solo preview";
      const previewStatus = document.createElement("span");
      previewStatus.className = "preview-status";
      right.appendChild(previewBtn);
      right.appendChild(previewStatus);

      previewBtn.addEventListener("click", async () => {
        if (!stem.has_midi && select.value !== "__keep__") {
          previewStatus.textContent = "No transcription for this stem yet.";
          return;
        }
        previewStatus.textContent = "Rendering...";
        try {
          const res = await fetch(`/api/session/${sessionId}/preview`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ stem: stem.key, instrument: select.value }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || "render failed");
          if (data.url) {
            const audio = document.createElement("audio");
            audio.controls = true;
            audio.src = data.url;
            audio.play();
            previewStatus.textContent = "";
            previewStatus.innerHTML = "";
            previewStatus.appendChild(audio);
          } else {
            previewStatus.textContent = "Muted.";
          }
        } catch (err) {
          previewStatus.textContent = "Failed: " + (err.message || err);
        }
      });

      card.appendChild(left);
      card.appendChild(right);
      stemsEl.appendChild(card);
    });
  }

  mixBtn.addEventListener("click", async () => {
    mixBtn.disabled = true;
    mixStatus.textContent = "Rendering stems and mixing... this takes ~10-30s per stem.";
    try {
      const assigns = {};
      document.querySelectorAll(".stem").forEach((card) => {
        const label = card.querySelector(".stem-title").textContent;
        const key = stemDefs.find((s) => s.label === label)?.key;
        const sel = card.querySelector("select");
        if (key && sel) assigns[key] = sel.value;
      });
      const res = await fetch(`/api/session/${sessionId}/mix`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ assignments: assigns, master: $("master-toggle").checked }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "mix failed");
      mixStatus.textContent = "Done!";
      resultEl.hidden = false;
      $("result-audio").src = data.url;
      $("result-audio").play();
      $("result-download").href = data.url;
    } catch (err) {
      mixStatus.textContent = "Failed: " + (err.message || err);
    } finally {
      mixBtn.disabled = false;
    }
  });

  fetchInstruments();
  resetUI();
})();
