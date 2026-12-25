/* FindFace Lokal — Frontend Application Logic */

const state = {
  view: "gallery",
  people: [],
  folders: [],
  stats: {},
  models: {},
  scan: { running: false },
  gallery: {
    selectedPersonIds: new Set(),
    matchMode: "any",
    sourceFolderId: "",
    parentFolder: "",
    matchedOnly: false,
    search: "",
    page: 1,
    pageSize: 60,
    total: 0,
    totalPages: 1,
    photos: [],
    parentFolders: [],
  },
  sort: {
    selectedPersonIds: new Set(),
    lastDestDir: "",
  },
  modal: {
    editingPersonId: null,
    pendingFiles: [], // File objects waiting to upload
  },
  lightbox: {
    open: false,
    currentIndex: -1,
    photoDetail: null,
  },
  pollTimer: null,
};

// --- Utilities ---

function $(id) {
  return document.getElementById(id);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function toast(msg, type = "info") {
  const box = $("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s";
    setTimeout(() => el.remove(), 260);
  }, 3800);
}

async function api(url, options = {}) {
  const res = await fetch(url, options);
  const contentType = res.headers.get("content-type") || "";
  let data = null;
  if (contentType.includes("application/json")) {
    data = await res.json();
  } else {
    data = { detail: await res.text() };
  }
  if (!res.ok) {
    throw new Error(data?.detail || `Permintaan gagal (${res.status})`);
  }
  return data;
}

function avatarUrl(path) {
  if (!path) return "";
  return `/media/faces/${encodeURIComponent(path)}`;
}

function thumbUrl(path) {
  if (!path) return "";
  return `/media/thumbs/${encodeURIComponent(path)}`;
}

// --- Navigation ---

function switchView(viewName) {
  state.view = viewName;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewName}`);
  });

  if (viewName === "gallery") {
    loadGallery();
  } else if (viewName === "people") {
    loadPeople();
  } else if (viewName === "scan") {
    loadFolders();
  } else if (viewName === "sort") {
    renderSortChecklist();
    loadSortPreview();
    loadSortHistory();
  }
}

// --- System Status & Polling ---

async function refreshStatus() {
  try {
    const data = await api("/api/status");
    state.stats = data.stats || {};
    state.models = data.models || {};
    const wasRunning = state.scan.running;
    state.scan = data.scan || { running: false };

    updateStatsUI();
    updateModelStatusUI();
    updateScanUI();

    if (wasRunning && !state.scan.running) {
      // Scan just finished — refresh everything!
      await Promise.all([loadPeople(), loadFolders()]);
      if (state.view === "gallery") await loadGallery();
      if (state.view === "sort") await loadSortPreview();
      if (state.scan.phase === "done") {
        toast(state.scan.message || "Pemindaian selesai!", "success");
      } else if (state.scan.phase === "error") {
        toast(state.scan.message || "Pemindaian gagal.", "error");
      }
    }

    if (state.scan.running || !state.models.ready) {
      schedulePoll(1000);
    } else {
      schedulePoll(0);
    }
  } catch (err) {
    console.error("Status error:", err);
  }
}

function schedulePoll(ms) {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
  if (ms > 0) {
    state.pollTimer = setTimeout(refreshStatus, ms);
  }
}

function updateStatsUI() {
  const s = state.stats;
  $("navBadgePhotos").textContent = s.photos_count ?? 0;
  $("navBadgePeople").textContent = s.people_count ?? 0;
  $("navBadgeFolders").textContent = s.source_folders_count ?? 0;

  $("statPhotos").textContent = s.photos_count ?? 0;
  $("statMatchedPhotos").textContent = s.matched_photos_count ?? 0;
  $("statFaces").textContent = s.faces_count ?? 0;
  $("statPeople").textContent = s.people_count ?? 0;

  if (typeof s.similarity_threshold === "number") {
    const slider = $("thresholdSlider");
    if (document.activeElement !== slider) {
      slider.value = s.similarity_threshold.toFixed(2);
      $("thresholdValueLabel").textContent = `${Math.round(s.similarity_threshold * 100)}%`;
    }
  }
  if (s.last_export_dir && !$("inputExportDestDir").value) {
    $("inputExportDestDir").value = s.last_export_dir;
  }
}

function updateModelStatusUI() {
  const m = state.models;
  const dot = $("modelStatusDot");
  const desc = $("modelStatusDesc");
  dot.classList.remove("ready", "loading", "error");
  if (m.ready) {
    dot.classList.add("ready");
    desc.textContent = m.message || "Model AI Siap";
  } else if (m.error) {
    dot.classList.add("error");
    desc.textContent = m.error;
  } else {
    dot.classList.add("loading");
    desc.textContent = m.message || "Memuat model lokal...";
  }
}

function updateScanUI() {
  const sc = state.scan;
  const banner = $("globalScanBanner");
  const detail = $("scanDetailCard");

  if (sc.running) {
    banner.classList.remove("hidden");
    detail.classList.remove("hidden");

    const pct = sc.total_files > 0
      ? Math.min(100, Math.round((sc.processed_files / sc.total_files) * 100))
      : 5;

    $("scanBannerTitle").textContent = sc.phase === "loading_models"
      ? "Menyiapkan Model AI..."
      : sc.phase === "indexing"
      ? "Mengumpulkan file foto..."
      : "Memindai wajah...";
    $("scanBannerFile").textContent = sc.current_file || sc.message || "";
    $("scanBannerCounts").textContent = sc.total_files > 0
      ? `${sc.processed_files} / ${sc.total_files} (${pct}%)`
      : "...";
    $("scanBannerProgress").style.width = `${pct}%`;

    $("scanDetailPhase").textContent = $("scanBannerTitle").textContent;
    $("scanDetailMessage").textContent = sc.current_file
      ? `Sedang memproses: ${sc.current_file}`
      : sc.message;
    $("scanDetailProgress").style.width = `${pct}%`;
    $("mProcessed").textContent = sc.processed_files;
    $("mTotal").textContent = sc.total_files;
    $("mNew").textContent = sc.new_scanned_files;
    $("mSkipped").textContent = sc.skipped_files;
    $("mFaces").textContent = sc.faces_found;
    $("mMatched").textContent = sc.matched_faces;
    $("mElapsed").textContent = `${sc.elapsed_seconds || 0}s`;
  } else {
    banner.classList.add("hidden");
    if (sc.phase === "done" || sc.phase === "cancelled" || sc.phase === "error") {
      detail.classList.remove("hidden");
      $("scanDetailPhase").textContent = sc.phase === "done"
        ? "Pemindaian Selesai"
        : sc.phase === "cancelled"
        ? "Pemindaian Dihentikan"
        : "Gagal Memindai";
      $("scanDetailMessage").textContent = sc.message || "";
      $("scanDetailProgress").style.width = sc.phase === "done" ? "100%" : "0%";
      $("mProcessed").textContent = sc.processed_files;
      $("mTotal").textContent = sc.total_files;
      $("mNew").textContent = sc.new_scanned_files;
      $("mSkipped").textContent = sc.skipped_files;
      $("mFaces").textContent = sc.faces_found;
      $("mMatched").textContent = sc.matched_faces;
      $("mElapsed").textContent = `${sc.elapsed_seconds || 0}s`;
      $("btnDetailCancelScan").classList.add("hidden");
    } else {
      detail.classList.add("hidden");
    }
  }

  if (sc.running) {
    $("btnDetailCancelScan").classList.remove("hidden");
  }
}

// --- People Data & UI ---

async function loadPeople() {
  const data = await api("/api/people");
  state.people = data.people || [];
  renderGalleryPeopleStrip();
  renderPeopleGrid();
  renderSortChecklist();
}

function renderGalleryPeopleStrip() {
  const strip = $("galleryPeopleStrip");
  const wrapper = $("galleryPeopleStripWrapper");
  if (!state.people.length) {
    wrapper.classList.remove("hidden");
    strip.innerHTML = `<div class="empty-inline">Belum ada orang terdaftar. Klik <strong>Daftarkan Orang</strong> di kanan atas untuk menambahkan 1&ndash;5 foto bahan wajah.</div>`;
    $("matchModeToggle").classList.add("hidden");
    $("btnClearPeopleFilter").classList.add("hidden");
    $("btnSortFilteredPeople").classList.add("hidden");
    return;
  }

  const sel = state.gallery.selectedPersonIds;
  $("matchModeToggle").classList.toggle("hidden", sel.size < 2);
  $("btnClearPeopleFilter").classList.toggle("hidden", sel.size === 0);
  $("btnSortFilteredPeople").classList.toggle("hidden", sel.size === 0);

  strip.innerHTML = state.people
    .map((p) => {
      const isSelected = sel.has(p.id);
      return `
        <button class="person-bubble ${isSelected ? "selected" : ""}" data-person-id="${p.id}" title="${escapeHtml(p.name)}${p.role ? " — " + escapeHtml(p.role) : ""}">
          <img class="person-bubble-avatar" src="${avatarUrl(p.avatar_path)}" alt="${escapeHtml(p.name)}" />
          <span class="person-bubble-name">${escapeHtml(p.name)}</span>
          <span class="person-bubble-count">${p.photo_count} foto</span>
        </button>
      `;
    })
    .join("");

  strip.querySelectorAll(".person-bubble").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pid = Number(btn.dataset.personId);
      if (state.gallery.selectedPersonIds.has(pid)) {
        state.gallery.selectedPersonIds.delete(pid);
      } else {
        state.gallery.selectedPersonIds.add(pid);
      }
      state.gallery.page = 1;
      renderGalleryPeopleStrip();
      loadGallery();
    });
  });
}

function renderPeopleGrid() {
  const grid = $("peopleGrid");
  if (!state.people.length) {
    grid.innerHTML = `
      <div class="empty-state" style="grid-column: 1 / -1;">
        <h3>Belum Ada Orang Terdaftar</h3>
        <p>Mulai dengan mendaftarkan orang yang ingin Anda cari fotonya. Berikan 1 sampai 5 foto bahan wajah yang jelas agar AI lokal dapat mengenalinya secara akurat.</p>
        <div class="empty-actions">
          <button class="btn btn-primary" onclick="openPersonModal(null)">+ Daftarkan Orang Pertama</button>
        </div>
      </div>
    `;
    return;
  }

  grid.innerHTML = state.people
    .map((p) => {
      const refThumbs = (p.references || [])
        .map(
          (r) =>
            `<img class="person-ref-mini" src="${avatarUrl(r.face_crop_path)}" title="${escapeHtml(r.original_filename)} (deteksi ${Math.round((r.det_score || 0) * 100)}%)" />`
        )
        .join("");

      return `
        <div class="person-card">
          <div class="person-card-top">
            <img class="person-avatar-lg" src="${avatarUrl(p.avatar_path)}" alt="${escapeHtml(p.name)}" />
            <div class="person-card-info">
              <h3>${escapeHtml(p.name)}</h3>
              <div class="person-role">${p.role ? escapeHtml(p.role) : "Tanpa keterangan jabatan"}</div>
              <div class="person-stats-row">
                <span class="badge-pill">${p.photo_count} foto cocok</span>
                <span class="badge-pill neutral">${p.ref_count}/5 bahan</span>
              </div>
            </div>
          </div>

          <div class="person-ref-strip">${refThumbs}</div>

          <div class="person-card-actions">
            <button class="btn btn-sm btn-primary" data-act="view" data-id="${p.id}">Lihat Foto</button>
            <button class="btn btn-sm btn-secondary" data-act="sort" data-id="${p.id}">Sortir</button>
            <button class="btn btn-sm btn-secondary" data-act="edit" data-id="${p.id}">Kelola Bahan</button>
            <button class="btn btn-sm btn-danger-outline" data-act="delete" data-id="${p.id}">Hapus</button>
          </div>
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll("button[data-act]").forEach((btn) => {
    const pid = Number(btn.dataset.id);
    const act = btn.dataset.act;
    btn.addEventListener("click", async () => {
      if (act === "view") {
        state.gallery.selectedPersonIds = new Set([pid]);
        state.gallery.page = 1;
        renderGalleryPeopleStrip();
        switchView("gallery");
      } else if (act === "sort") {
        state.sort.selectedPersonIds = new Set([pid]);
        switchView("sort");
      } else if (act === "edit") {
        openPersonModal(pid);
      } else if (act === "delete") {
        const person = state.people.find((x) => x.id === pid);
        if (!confirm(`Hapus "${person?.name}" beserta semua foto bahannya? Foto dokumentasi asli tidak akan terhapus.`)) {
          return;
        }
        try {
          await api(`/api/people/${pid}`, { method: "DELETE" });
          state.gallery.selectedPersonIds.delete(pid);
          state.sort.selectedPersonIds.delete(pid);
          toast(`"${person?.name}" berhasil dihapus.`, "success");
          await Promise.all([loadPeople(), refreshStatus()]);
        } catch (err) {
          toast(err.message, "error");
        }
      }
    });
  });
}

// --- Person Modal (Create / Edit 1-5 Reference Photos) ---

function openPersonModal(personId = null) {
  state.modal.editingPersonId = personId;
  clearPendingFiles();
  $("pmPersonId").value = personId ?? "";
  $("pmErrorBox").classList.add("hidden");
  $("pmFileInput").value = "";

  if (personId) {
    const person = state.people.find((p) => p.id === personId);
    if (!person) return;
    $("personModalTitle").textContent = `Kelola Orang: ${person.name}`;
    $("pmName").value = person.name;
    $("pmRole").value = person.role || "";
    $("pmExistingRefsSection").classList.remove("hidden");
    renderExistingRefsInModal(person);
    const remain = Math.max(0, 5 - (person.references?.length || 0));
    $("pmUploadSection").classList.toggle("hidden", remain <= 0);
    $("pmUploadLabel").textContent = `Tambah Foto Bahan (sisa kuota ${remain} dari 5)`;
    $("btnSavePerson").textContent = "Simpan Perubahan";
  } else {
    $("personModalTitle").textContent = "Daftarkan Orang Baru";
    $("pmName").value = "";
    $("pmRole").value = "";
    $("pmExistingRefsSection").classList.add("hidden");
    $("pmUploadSection").classList.remove("hidden");
    $("pmUploadLabel").textContent = "Upload Foto Bahan Wajah (1 – 5 foto)";
    $("btnSavePerson").textContent = "Simpan Orang";
  }

  renderPendingFilesGrid();
  $("personModal").classList.remove("hidden");
  $("pmName").focus();
}

function clearPendingFiles() {
  for (const entry of state.modal.pendingFiles) {
    if (entry?.previewUrl) URL.revokeObjectURL(entry.previewUrl);
  }
  state.modal.pendingFiles = [];
}

function renderExistingRefsInModal(person) {
  const refs = person.references || [];
  $("pmExistingCount").textContent = refs.length;
  const grid = $("pmExistingRefsGrid");
  grid.innerHTML = refs
    .map(
      (r) => `
      <div class="ref-thumb-item clickable">
        <img src="${avatarUrl(r.face_crop_path)}?t=${Date.now()}" title="Klik untuk crop ulang: ${escapeHtml(r.original_filename)}" data-crop-existing-ref="${r.id}" data-ref-image="${escapeHtml(r.image_path)}" data-ref-name="${escapeHtml(r.original_filename)}" />
        ${
          refs.length > 1
            ? `<button type="button" class="ref-thumb-remove" data-ref-id="${r.id}" title="Hapus foto bahan ini">&times;</button>`
            : ""
        }
        <button type="button" class="ref-thumb-crop-btn" data-crop-existing-ref="${r.id}" data-ref-image="${escapeHtml(r.image_path)}" data-ref-name="${escapeHtml(r.original_filename)}" title="Potong ulang area wajah">&#9986; Crop</button>
      </div>
    `
    )
    .join("");

  grid.querySelectorAll("[data-crop-existing-ref]").forEach((el) => {
    el.addEventListener("click", () => {
      const refId = Number(el.dataset.cropExistingRef);
      const refImg = el.dataset.refImage;
      const refName = el.dataset.refName || "foto_bahan.jpg";
      openCropperForExistingRef(person.id, refId, `/media/references/${encodeURIComponent(refImg)}`, refName);
    });
  });

  grid.querySelectorAll(".ref-thumb-remove").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const refId = Number(btn.dataset.refId);
      try {
        const res = await api(`/api/people/${person.id}/references/${refId}`, { method: "DELETE" });
        toast("Foto bahan dihapus & wajah dicocokkan ulang.", "success");
        await Promise.all([loadPeople(), refreshStatus()]);
        openPersonModal(res.person.id);
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
}

function addPendingFiles(fileList) {
  const existingCount = state.modal.editingPersonId
    ? (state.people.find((p) => p.id === state.modal.editingPersonId)?.references?.length || 0)
    : 0;
  const maxNew = Math.max(0, 5 - existingCount);

  let addedCount = 0;
  for (const f of Array.from(fileList)) {
    if (!f.type.startsWith("image/")) continue;
    if (state.modal.pendingFiles.length >= maxNew) {
      toast(`Maksimal 5 foto bahan per orang.`, "error");
      break;
    }
    state.modal.pendingFiles.push({
      originalFile: f,
      file: f,
      previewUrl: URL.createObjectURL(f),
      cropped: false,
    });
    addedCount++;
  }
  renderPendingFilesGrid();
  if (addedCount > 0) {
    $("pmCropHint").classList.remove("hidden");
  }
}

function renderPendingFilesGrid() {
  const grid = $("pmPendingFilesGrid");
  const hint = $("pmCropHint");
  if (!state.modal.pendingFiles.length) {
    grid.innerHTML = "";
    hint.classList.add("hidden");
    return;
  }
  hint.classList.remove("hidden");
  grid.innerHTML = "";
  state.modal.pendingFiles.forEach((entry, idx) => {
    const item = document.createElement("div");
    item.className = "ref-thumb-item clickable";

    const img = document.createElement("img");
    img.src = entry.previewUrl;
    img.title = `Klik untuk crop: ${entry.file.name}`;
    img.onclick = () => openCropperForPending(idx);

    const rm = document.createElement("button");
    rm.type = "button";
    rm.className = "ref-thumb-remove";
    rm.innerHTML = "&times;";
    rm.title = "Hapus foto ini";
    rm.onclick = (e) => {
      e.stopPropagation();
      if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl);
      state.modal.pendingFiles.splice(idx, 1);
      renderPendingFilesGrid();
    };

    const cropBtn = document.createElement("button");
    cropBtn.type = "button";
    cropBtn.className = "ref-thumb-crop-btn";
    cropBtn.innerHTML = entry.cropped ? "&#9986; Ubah Crop" : "&#9986; Crop";
    cropBtn.title = "Potong area wajah pada foto ini";
    cropBtn.onclick = (e) => {
      e.stopPropagation();
      openCropperForPending(idx);
    };

    item.appendChild(img);
    if (entry.cropped) {
      const badge = document.createElement("span");
      badge.className = "ref-thumb-badge";
      badge.textContent = "Crop ✓";
      item.appendChild(badge);
    }
    item.appendChild(rm);
    item.appendChild(cropBtn);
    grid.appendChild(item);
  });
}

// --- Interactive Face Cropper (Pure HTML5 Canvas, 100% Offline) ---

const cropper = {
  open: false,
  mode: "pending", // "pending" | "existing"
  pendingIndex: -1,
  existingPersonId: null,
  existingRefId: null,
  filename: "foto.jpg",
  sourceUrlToRevoke: null,
  rawImage: null,
  rotation: 0, // 0, 90, 180, 270
  workCanvas: null, // rotated full-res image offscreen canvas
  aspect: "1:1", // "1:1" | "free"
  scale: 1, // displayCanvas / workCanvas ratio
  // Crop box in displayCanvas coordinates
  box: { x: 0, y: 0, w: 100, h: 100 },
  drag: null, // { type, startX, startY, origBox }
};

function openCropperForPending(index) {
  const entry = state.modal.pendingFiles[index];
  if (!entry) return;
  cleanupCropperSourceUrl();
  cropper.mode = "pending";
  cropper.pendingIndex = index;
  cropper.existingPersonId = null;
  cropper.existingRefId = null;
  cropper.filename = entry.originalFile.name || "foto.jpg";
  cropper.rotation = 0;

  const url = URL.createObjectURL(entry.originalFile);
  cropper.sourceUrlToRevoke = url;

  const total = state.modal.pendingFiles.length;
  $("cropModalSubtitle").textContent = `${cropper.filename} (Foto ${index + 1} dari ${total})`;
  $("cropQueueInfo").textContent = total > 1 ? `Foto bahan ${index + 1} / ${total}` : "";
  $("btnCropApplyNext").classList.toggle("hidden", index >= total - 1);
  $("btnCropRestoreOriginal").classList.toggle("hidden", !entry.cropped);
  $("btnCropApply").textContent = "Terapkan Crop";

  loadCropperImage(url);
}

function openCropperForExistingRef(personId, refId, imageUrl, filename) {
  cleanupCropperSourceUrl();
  cropper.mode = "existing";
  cropper.pendingIndex = -1;
  cropper.existingPersonId = personId;
  cropper.existingRefId = refId;
  cropper.filename = filename;
  cropper.rotation = 0;

  $("cropModalSubtitle").textContent = `Crop ulang bahan tersimpan: ${filename}`;
  $("cropQueueInfo").textContent = "Perubahan akan langsung memperbarui data wajah.";
  $("btnCropApplyNext").classList.add("hidden");
  $("btnCropRestoreOriginal").classList.add("hidden");
  $("btnCropApply").textContent = "Simpan Crop";

  loadCropperImage(`${imageUrl}?t=${Date.now()}`);
}

function cleanupCropperSourceUrl() {
  if (cropper.sourceUrlToRevoke) {
    URL.revokeObjectURL(cropper.sourceUrlToRevoke);
    cropper.sourceUrlToRevoke = null;
  }
}

function closeCropper() {
  cropper.open = false;
  cropper.drag = null;
  cleanupCropperSourceUrl();
  $("cropModal").classList.add("hidden");
}

function loadCropperImage(srcUrl) {
  const img = new Image();
  img.onload = () => {
    cropper.rawImage = img;
    cropper.open = true;
    $("cropModal").classList.remove("hidden");
    rebuildCropperWorkCanvas(true);
  };
  img.onerror = () => {
    toast("Gagal memuat gambar untuk cropping.", "error");
    closeCropper();
  };
  img.src = srcUrl;
}

function rebuildCropperWorkCanvas(resetBox = true) {
  const img = cropper.rawImage;
  if (!img) return;
  const nw = img.naturalWidth || img.width;
  const nh = img.naturalHeight || img.height;
  const rot = ((cropper.rotation % 360) + 360) % 360;
  const swap = rot === 90 || rot === 270;
  const wc = document.createElement("canvas");
  wc.width = swap ? nh : nw;
  wc.height = swap ? nw : nh;
  const wctx = wc.getContext("2d");
  wctx.save();
  wctx.translate(wc.width / 2, wc.height / 2);
  wctx.rotate((rot * Math.PI) / 180);
  wctx.drawImage(img, -nw / 2, -nh / 2);
  wctx.restore();
  cropper.workCanvas = wc;

  layoutCropperCanvas(resetBox);
}

function layoutCropperCanvas(resetBox = true) {
  const wc = cropper.workCanvas;
  const stage = $("cropStage");
  const canvas = $("cropCanvas");
  if (!wc || !stage || !canvas) return;

  const maxW = Math.max(260, stage.clientWidth - 32);
  const maxH = Math.max(240, stage.clientHeight - 32);
  const scale = Math.min(maxW / wc.width, maxH / wc.height, 1);
  const dispW = Math.max(120, Math.round(wc.width * scale));
  const dispH = Math.max(120, Math.round(wc.height * scale));

  canvas.width = dispW;
  canvas.height = dispH;
  cropper.scale = dispW / wc.width;

  if (resetBox) {
    resetCropBox();
  } else {
    clampCropBox();
    drawCropper();
  }
}

function resetCropBox() {
  const canvas = $("cropCanvas");
  const cw = canvas.width;
  const ch = canvas.height;
  if (cropper.aspect === "1:1") {
    const side = Math.round(Math.min(cw, ch) * 0.72);
    cropper.box = {
      x: Math.round((cw - side) / 2),
      y: Math.round((ch - side) / 2),
      w: side,
      h: side,
    };
  } else {
    const bw = Math.round(cw * 0.75);
    const bh = Math.round(ch * 0.75);
    cropper.box = {
      x: Math.round((cw - bw) / 2),
      y: Math.round((ch - bh) / 2),
      w: bw,
      h: bh,
    };
  }
  drawCropper();
}

function clampCropBox() {
  const canvas = $("cropCanvas");
  const cw = canvas.width;
  const ch = canvas.height;
  const minSize = Math.min(44, cw, ch);
  let { x, y, w, h } = cropper.box;

  w = Math.max(minSize, Math.min(w, cw));
  h = Math.max(minSize, Math.min(h, ch));
  if (cropper.aspect === "1:1") {
    const side = Math.min(w, h, cw, ch);
    w = side;
    h = side;
  }
  x = Math.max(0, Math.min(x, cw - w));
  y = Math.max(0, Math.min(y, ch - h));
  cropper.box = { x, y, w, h };
}

function drawCropper() {
  const canvas = $("cropCanvas");
  const wc = cropper.workCanvas;
  if (!canvas || !wc) return;
  const ctx = canvas.getContext("2d");
  const cw = canvas.width;
  const ch = canvas.height;
  const { x, y, w, h } = cropper.box;

  // 1. Draw full image
  ctx.clearRect(0, 0, cw, ch);
  ctx.drawImage(wc, 0, 0, cw, ch);

  // 2. Dim outside crop box
  ctx.save();
  ctx.fillStyle = "rgba(2, 6, 23, 0.58)";
  ctx.beginPath();
  ctx.rect(0, 0, cw, ch);
  ctx.rect(x, y, w, h);
  ctx.fill("evenodd");
  ctx.restore();

  // 3. Rule-of-thirds + subtle face oval guide inside box
  ctx.save();
  ctx.strokeStyle = "rgba(255, 255, 255, 0.32)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(x + w / 3, y);
  ctx.lineTo(x + w / 3, y + h);
  ctx.moveTo(x + (2 * w) / 3, y);
  ctx.lineTo(x + (2 * w) / 3, y + h);
  ctx.moveTo(x, y + h / 3);
  ctx.lineTo(x + w, y + h / 3);
  ctx.moveTo(x, y + (2 * h) / 3);
  ctx.lineTo(x + w, y + (2 * h) / 3);
  ctx.stroke();

  // Subtle dashed oval to help center a face
  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = "rgba(56, 189, 248, 0.45)";
  ctx.beginPath();
  ctx.ellipse(x + w / 2, y + h * 0.48, w * 0.33, h * 0.40, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();

  // 4. Crisp border
  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 2;
  ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);

  // 5. Corner & edge handles
  const hs = 10;
  const handles = [
    [x, y],
    [x + w, y],
    [x, y + h],
    [x + w, y + h],
    [x + w / 2, y],
    [x + w / 2, y + h],
    [x, y + h / 2],
    [x + w, y + h / 2],
  ];
  ctx.fillStyle = "#1a73e8";
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 2;
  for (const [hx, hy] of handles) {
    ctx.beginPath();
    ctx.rect(hx - hs / 2, hy - hs / 2, hs, hs);
    ctx.fill();
    ctx.stroke();
  }
  ctx.restore();

  updateCropPreview();
}

function updateCropPreview() {
  const prev = $("cropPreviewCanvas");
  const wc = cropper.workCanvas;
  if (!prev || !wc) return;
  const pctx = prev.getContext("2d");
  const { sx, sy, sw, sh } = getCropSourceRect();

  pctx.clearRect(0, 0, prev.width, prev.height);
  pctx.fillStyle = "#0f172a";
  pctx.fillRect(0, 0, prev.width, prev.height);

  // Fit cropped area cleanly into 160x160 preview box
  const fit = Math.min(prev.width / sw, prev.height / sh);
  const dw = sw * fit;
  const dh = sh * fit;
  const dx = (prev.width - dw) / 2;
  const dy = (prev.height - dh) / 2;
  pctx.drawImage(wc, sx, sy, sw, sh, dx, dy, dw, dh);

  $("cropDimText").textContent = `${Math.round(sw)} × ${Math.round(sh)} px`;
}

function getCropSourceRect() {
  const wc = cropper.workCanvas;
  const inv = 1 / (cropper.scale || 1);
  const sx = Math.max(0, Math.round(cropper.box.x * inv));
  const sy = Math.max(0, Math.round(cropper.box.y * inv));
  const sw = Math.max(16, Math.min(wc.width - sx, Math.round(cropper.box.w * inv)));
  const sh = Math.max(16, Math.min(wc.height - sy, Math.round(cropper.box.h * inv)));
  return { sx, sy, sw, sh };
}

function hitTestCropHandle(px, py) {
  const { x, y, w, h } = cropper.box;
  const tol = 14;
  const nearL = Math.abs(px - x) <= tol;
  const nearR = Math.abs(px - (x + w)) <= tol;
  const nearT = Math.abs(py - y) <= tol;
  const nearB = Math.abs(py - (y + h)) <= tol;

  if (nearL && nearT) return "nw";
  if (nearR && nearT) return "ne";
  if (nearL && nearB) return "sw";
  if (nearR && nearB) return "se";
  if (nearT && px >= x - tol && px <= x + w + tol) return "n";
  if (nearB && px >= x - tol && px <= x + w + tol) return "s";
  if (nearL && py >= y - tol && py <= y + h + tol) return "w";
  if (nearR && py >= y - tol && py <= y + h + tol) return "e";
  if (px >= x && px <= x + w && py >= y && py <= y + h) return "move";
  return "new";
}

function cursorForHandle(handle) {
  switch (handle) {
    case "nw":
    case "se":
      return "nwse-resize";
    case "ne":
    case "sw":
      return "nesw-resize";
    case "n":
    case "s":
      return "ns-resize";
    case "e":
    case "w":
      return "ew-resize";
    case "move":
      return "move";
    default:
      return "crosshair";
  }
}

function getCanvasPoint(e) {
  const canvas = $("cropCanvas");
  const rect = canvas.getBoundingClientRect();
  return {
    x: ((e.clientX - rect.left) / rect.width) * canvas.width,
    y: ((e.clientY - rect.top) / rect.height) * canvas.height,
  };
}

function onCropPointerDown(e) {
  if (!cropper.open) return;
  const pt = getCanvasPoint(e);
  const type = hitTestCropHandle(pt.x, pt.y);
  cropper.drag = {
    type,
    startX: pt.x,
    startY: pt.y,
    origBox: { ...cropper.box },
  };
  e.target.setPointerCapture(e.pointerId);
}

function onCropPointerMove(e) {
  if (!cropper.open) return;
  const canvas = $("cropCanvas");
  const cw = canvas.width;
  const ch = canvas.height;
  const pt = getCanvasPoint(e);

  if (!cropper.drag) {
    canvas.style.cursor = cursorForHandle(hitTestCropHandle(pt.x, pt.y));
    return;
  }

  const minSize = Math.min(44, cw, ch);
  const { type, startX, startY, origBox } = cropper.drag;
  const dx = pt.x - startX;
  const dy = pt.y - startY;

  if (type === "move") {
    cropper.box.x = Math.max(0, Math.min(cw - origBox.w, origBox.x + dx));
    cropper.box.y = Math.max(0, Math.min(ch - origBox.h, origBox.y + dy));
    drawCropper();
    return;
  }

  if (type === "new") {
    const cx = Math.max(0, Math.min(cw, pt.x));
    const cy = Math.max(0, Math.min(ch, pt.y));
    let nx = Math.min(startX, cx);
    let ny = Math.min(startY, cy);
    let nw = Math.max(minSize, Math.abs(cx - startX));
    let nh = Math.max(minSize, Math.abs(cy - startY));
    if (cropper.aspect === "1:1") {
      const side = Math.min(Math.max(nw, nh), cw, ch);
      nw = side;
      nh = side;
      nx = cx < startX ? startX - side : startX;
      ny = cy < startY ? startY - side : startY;
      nx = Math.max(0, Math.min(cw - side, nx));
      ny = Math.max(0, Math.min(ch - side, ny));
    } else {
      nw = Math.min(nw, cw - nx);
      nh = Math.min(nh, ch - ny);
    }
    cropper.box = { x: nx, y: ny, w: nw, h: nh };
    drawCropper();
    return;
  }

  // Resizing from corners or edges
  let left = origBox.x;
  let top = origBox.y;
  let right = origBox.x + origBox.w;
  let bottom = origBox.y + origBox.h;

  if (type.includes("w")) left = Math.max(0, Math.min(right - minSize, origBox.x + dx));
  if (type.includes("e")) right = Math.min(cw, Math.max(left + minSize, origBox.x + origBox.w + dx));
  if (type.includes("n")) top = Math.max(0, Math.min(bottom - minSize, origBox.y + dy));
  if (type.includes("s")) bottom = Math.min(ch, Math.max(top + minSize, origBox.y + origBox.h + dy));

  let nw = right - left;
  let nh = bottom - top;

  if (cropper.aspect === "1:1") {
    let side;
    if (type === "n" || type === "s") side = nh;
    else if (type === "e" || type === "w") side = nw;
    else side = Math.max(nw, nh);

    // Clamp square side to available bounds from anchor
    if (type.includes("w")) side = Math.min(side, right);
    else side = Math.min(side, cw - left);
    if (type.includes("n")) side = Math.min(side, bottom);
    else side = Math.min(side, ch - top);
    side = Math.max(minSize, side);

    if (type.includes("w")) left = right - side;
    if (type.includes("n")) top = bottom - side;
    if (type === "n" || type === "s") {
      left = Math.max(0, Math.min(cw - side, origBox.x + (origBox.w - side) / 2));
    }
    if (type === "e" || type === "w") {
      top = Math.max(0, Math.min(ch - side, origBox.y + (origBox.h - side) / 2));
    }
    nw = side;
    nh = side;
  }

  cropper.box = { x: left, y: top, w: nw, h: nh };
  drawCropper();
}

function onCropPointerUp(e) {
  if (cropper.drag) {
    cropper.drag = null;
    try {
      e.target.releasePointerCapture(e.pointerId);
    } catch (_) {}
  }
}

function exportCroppedFile() {
  return new Promise((resolve, reject) => {
    const wc = cropper.workCanvas;
    if (!wc) return reject(new Error("Gambar belum siap."));
    const { sx, sy, sw, sh } = getCropSourceRect();

    // Cap output size to 1400px max side for sharp face recognition + fast upload
    const maxOut = 1400;
    const outScale = Math.min(1, maxOut / Math.max(sw, sh));
    const ow = Math.max(32, Math.round(sw * outScale));
    const oh = Math.max(32, Math.round(sh * outScale));

    const outCanvas = document.createElement("canvas");
    outCanvas.width = ow;
    outCanvas.height = oh;
    const octx = outCanvas.getContext("2d");
    octx.imageSmoothingEnabled = true;
    octx.imageSmoothingQuality = "high";
    octx.drawImage(wc, sx, sy, sw, sh, 0, 0, ow, oh);

    outCanvas.toBlob(
      (blob) => {
        if (!blob) return reject(new Error("Gagal membuat file hasil crop."));
        const baseName = (cropper.filename || "foto").replace(/\.[^.]+$/, "");
        const file = new File([blob], `${baseName}_crop.jpg`, { type: "image/jpeg" });
        resolve(file);
      },
      "image/jpeg",
      0.94
    );
  });
}

async function applyCrop(goNext = false) {
  const btnApply = $("btnCropApply");
  const btnNext = $("btnCropApplyNext");
  btnApply.disabled = true;
  btnNext.disabled = true;

  try {
    const croppedFile = await exportCroppedFile();

    if (cropper.mode === "pending") {
      const idx = cropper.pendingIndex;
      const entry = state.modal.pendingFiles[idx];
      if (entry) {
        if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl);
        entry.file = croppedFile;
        entry.previewUrl = URL.createObjectURL(croppedFile);
        entry.cropped = true;
      }
      renderPendingFilesGrid();
      toast(`Crop diterapkan pada foto ${idx + 1}.`, "success");

      if (goNext && idx + 1 < state.modal.pendingFiles.length) {
        openCropperForPending(idx + 1);
      } else {
        closeCropper();
      }
    } else if (cropper.mode === "existing") {
      const fd = new FormData();
      fd.append("file", croppedFile);
      const res = await api(
        `/api/people/${cropper.existingPersonId}/references/${cropper.existingRefId}`,
        { method: "PUT", body: fd }
      );
      closeCropper();
      toast("Crop foto bahan tersimpan & wajah dicocokkan ulang!", "success");
      await Promise.all([loadPeople(), refreshStatus()]);
      if (state.view === "gallery") await loadGallery();
      openPersonModal(res.person.id);
    }
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btnApply.disabled = false;
    btnNext.disabled = false;
  }
}

function restorePendingOriginal() {
  if (cropper.mode !== "pending") return;
  const entry = state.modal.pendingFiles[cropper.pendingIndex];
  if (!entry) return;
  if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl);
  entry.file = entry.originalFile;
  entry.previewUrl = URL.createObjectURL(entry.originalFile);
  entry.cropped = false;
  renderPendingFilesGrid();
  toast("Foto dikembalikan ke ukuran asli.", "info");
  closeCropper();
}

async function handleSavePerson() {
  const btn = $("btnSavePerson");
  const errBox = $("pmErrorBox");
  errBox.classList.add("hidden");

  const name = $("pmName").value.trim();
  const role = $("pmRole").value.trim();
  const editId = state.modal.editingPersonId;

  if (!name) {
    errBox.textContent = "Nama lengkap wajib diisi.";
    errBox.classList.remove("hidden");
    return;
  }

  if (!editId && state.modal.pendingFiles.length < 1) {
    errBox.textContent = "Pilih minimal 1 foto bahan wajah (maksimal 5 foto).";
    errBox.classList.remove("hidden");
    return;
  }

  btn.disabled = true;
  const origText = btn.textContent;
  btn.textContent = "Memproses wajah...";

  try {
    if (!editId) {
      const fd = new FormData();
      fd.append("name", name);
      fd.append("role", role);
      for (const entry of state.modal.pendingFiles) {
        fd.append("files", entry.file);
      }
      const res = await api("/api/people", { method: "POST", body: fd });
      let msg = `${res.person.name} berhasil didaftarkan (${res.added.length} foto bahan).`;
      if (res.failed?.length) {
        msg += ` ${res.failed.length} foto dilewati karena wajah tidak terdeteksi.`;
      }
      toast(msg, "success");
    } else {
      await api(`/api/people/${editId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, role }),
      });

      if (state.modal.pendingFiles.length > 0) {
        const fd = new FormData();
        for (const entry of state.modal.pendingFiles) {
          fd.append("files", entry.file);
        }
        const res = await api(`/api/people/${editId}/references`, { method: "POST", body: fd });
        toast(`Data disimpan & ${res.added.length} foto bahan ditambahkan.`, "success");
      } else {
        toast("Perubahan nama/jabatan disimpan.", "success");
      }
    }

    clearPendingFiles();
    $("personModal").classList.add("hidden");
    await Promise.all([loadPeople(), refreshStatus()]);
    if (state.view === "gallery") await loadGallery();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
}

// --- Folders & Scanning ---

async function loadFolders() {
  const data = await api("/api/folders");
  state.folders = data.folders || [];
  renderSourceFoldersList();
  populateSourceFolderSelects();
}

function populateSourceFolderSelects() {
  const opts = `<option value="">Semua Folder Sumber</option>` +
    state.folders
      .map((f) => `<option value="${f.id}">${escapeHtml(f.name)} (${f.photo_count} foto)</option>`)
      .join("");

  const gSel = $("filterSourceFolder");
  const prevG = gSel.value;
  gSel.innerHTML = opts;
  gSel.value = prevG;

  const sSel = $("sortSourceFolderFilter");
  const prevS = sSel.value;
  sSel.innerHTML = opts;
  sSel.value = prevS;
}

function renderSourceFoldersList() {
  const container = $("sourceFoldersList");
  if (!state.folders.length) {
    container.innerHTML = `
      <div class="empty-state">
        <h3>Belum Ada Folder Dokumentasi</h3>
        <p>Klik <strong>Pilih Folder...</strong> di atas untuk menambahkan folder yang berisi foto-foto kegiatan instansi Anda.</p>
      </div>
    `;
    return;
  }

  container.innerHTML = state.folders
    .map(
      (f) => `
      <div class="folder-item">
        <div class="folder-item-left">
          <div class="folder-item-title">
            <span>&#128193; ${escapeHtml(f.name)}</span>
            ${!f.exists ? `<span class="badge-pill" style="background:#fce8e6;color:#c5221f;">Folder Tidak Ditemukan</span>` : ""}
          </div>
          <div class="folder-item-path">${escapeHtml(f.path)}</div>
          <div class="folder-item-stats">
            <span><strong>${f.photo_count}</strong> foto terindeks</span>
            <span><strong>${f.face_count}</strong> wajah terdeteksi</span>
            <span><strong>${f.matched_photo_count}</strong> foto cocok</span>
            <span>Terakhir dipindai: ${f.last_scanned_at ? escapeHtml(f.last_scanned_at) : "Belum pernah"}</span>
          </div>
        </div>
        <div class="folder-item-actions">
          <button class="btn btn-sm btn-primary" data-fact="scan" data-id="${f.id}">Pindai</button>
          <button class="btn btn-sm btn-secondary" data-fact="rescan" data-id="${f.id}" title="Pindai ulang semua foto dari awal">Pindai Ulang</button>
          <button class="btn btn-sm btn-secondary" data-fact="open" data-path="${escapeHtml(f.path)}">Buka</button>
          <button class="btn btn-sm btn-danger-outline" data-fact="delete" data-id="${f.id}">Hapus</button>
        </div>
      </div>
    `
    )
    .join("");

  container.querySelectorAll("button[data-fact]").forEach((btn) => {
    const act = btn.dataset.fact;
    btn.addEventListener("click", async () => {
      if (act === "scan" || act === "rescan") {
        await startScan(Number(btn.dataset.id), act === "rescan");
      } else if (act === "open") {
        try {
          await api("/api/system/open-path", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: btn.dataset.path, select_file: false }),
          });
        } catch (err) {
          toast(err.message, "error");
        }
      } else if (act === "delete") {
        if (!confirm("Hapus folder ini dari daftar indeks aplikasi? File foto asli di komputer TIDAK akan terhapus.")) {
          return;
        }
        try {
          await api(`/api/folders/${btn.dataset.id}`, { method: "DELETE" });
          toast("Folder dihapus dari daftar indeks.", "success");
          await Promise.all([loadFolders(), loadPeople(), refreshStatus()]);
        } catch (err) {
          toast(err.message, "error");
        }
      }
    });
  });
}

async function pickFolderIntoInput(inputEl, title) {
  try {
    toast("Membuka dialog pemilihan folder Windows...", "info");
    const res = await api(`/api/system/pick-folder?title=${encodeURIComponent(title)}`, {
      method: "POST",
    });
    if (res.path) {
      inputEl.value = res.path;
      inputEl.dispatchEvent(new Event("change"));
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

async function addSourceFolder() {
  const input = $("inputNewFolderPath");
  const path = input.value.trim();
  if (!path) {
    toast("Masukkan atau pilih path folder terlebih dahulu.", "error");
    return;
  }
  try {
    const res = await api("/api/folders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    input.value = "";
    await Promise.all([loadFolders(), refreshStatus()]);
    if (res.already_exists) {
      toast("Folder tersebut sudah ada di daftar.", "info");
    } else {
      toast(`Folder "${res.folder.name}" ditambahkan! Memulai pemindaian...`, "success");
      await startScan(res.folder.id, false);
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

async function startScan(folderId = null, forceRescan = false) {
  try {
    await api("/api/scan/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ folder_id: folderId, force_rescan: forceRescan }),
    });
    await refreshStatus();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function cancelScan() {
  try {
    await api("/api/scan/cancel", { method: "POST" });
    await refreshStatus();
  } catch (err) {
    toast(err.message, "error");
  }
}

// --- Gallery ---

async function loadGallery() {
  const g = state.gallery;
  const params = new URLSearchParams();
  if (g.selectedPersonIds.size > 0) {
    params.set("person_ids", Array.from(g.selectedPersonIds).join(","));
    params.set("match_mode", g.matchMode);
  }
  if (g.sourceFolderId) params.set("source_folder_id", g.sourceFolderId);
  if (g.parentFolder) params.set("parent_folder", g.parentFolder);
  if (g.matchedOnly) params.set("matched_only", "true");
  if (g.search.trim()) params.set("search", g.search.trim());
  params.set("page", String(g.page));
  params.set("page_size", String(g.pageSize));

  try {
    const data = await api(`/api/photos?${params.toString()}`);
    g.photos = data.photos || [];
    g.total = data.total || 0;
    g.totalPages = data.total_pages || 1;
    g.parentFolders = data.parent_folders || [];

    // Update parent folder dropdown
    const pfSel = $("filterParentFolder");
    const prevPf = g.parentFolder;
    pfSel.innerHTML =
      `<option value="">Semua Subfolder Kegiatan (${g.parentFolders.length})</option>` +
      g.parentFolders
        .map((pf) => `<option value="${escapeHtml(pf.name)}">${escapeHtml(pf.name)} (${pf.count})</option>`)
        .join("");
    pfSel.value = prevPf;

    $("galleryCountLabel").textContent = `${g.total} foto ditemukan`;
    renderGalleryGrid();
    renderPagination();
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderGalleryGrid() {
  const container = $("galleryContainer");
  const photos = state.gallery.photos;

  if (!photos.length) {
    if ((state.stats.photos_count || 0) === 0) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>Selamat Datang di FindFace Lokal!</h3>
          <p>Langkah cepat: (1) Daftarkan 1&ndash;5 foto bahan untuk orang yang dicari, lalu (2) Tambahkan folder dokumentasi foto dan klik Pindai.</p>
          <div class="empty-actions">
            <button class="btn btn-primary" onclick="openPersonModal(null)">1. Daftarkan Orang</button>
            <button class="btn btn-secondary" onclick="switchView('scan')">2. Tambah Folder Foto</button>
          </div>
        </div>
      `;
    } else {
      container.innerHTML = `
        <div class="empty-state">
          <h3>Tidak Ada Foto yang Sesuai Filter</h3>
          <p>Coba longgarkan filter, ganti orang yang dipilih, atau turunkan slider Akurasi Kemiripan di panel kiri jika wajah belum tertangkap.</p>
        </div>
      `;
    }
    return;
  }

  // Group photos by parent_folder_name (nama folder sumber kegiatan)
  const groups = new Map();
  photos.forEach((photo, idx) => {
    const key = photo.parent_folder_name || "Lainnya";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({ photo, idx });
  });

  let html = "";
  for (const [folderName, entries] of groups.entries()) {
    html += `
      <div class="folder-group">
        <div class="folder-group-header">
          <span class="folder-group-title">&#128194; ${escapeHtml(folderName)}</span>
          <span class="folder-group-count">${entries.length} foto</span>
        </div>
        <div class="photo-grid">
          ${entries
            .map(({ photo, idx }) => {
              const badges = (photo.matched_people || [])
                .slice(0, 3)
                .map((mp) => `<span class="face-pill">${escapeHtml(mp.person_name)}</span>`)
                .join("");
              const extra = (photo.matched_people || []).length > 3
                ? `<span class="face-pill">+${photo.matched_people.length - 3}</span>`
                : "";
              const imgSrc = photo.thumb_path
                ? thumbUrl(photo.thumb_path)
                : `/api/photos/${photo.id}/image`;
              return `
                <div class="photo-card" data-photo-index="${idx}">
                  <img src="${imgSrc}" loading="lazy" alt="${escapeHtml(photo.filename)}" />
                  <div class="photo-card-overlay">
                    <div class="photo-people-badges">${badges}${extra}</div>
                    <div class="photo-card-name" title="${escapeHtml(photo.filename)}">${escapeHtml(photo.filename)}</div>
                  </div>
                </div>
              `;
            })
            .join("")}
        </div>
      </div>
    `;
  }

  container.innerHTML = html;
  container.querySelectorAll(".photo-card").forEach((card) => {
    card.addEventListener("click", () => {
      openLightbox(Number(card.dataset.photoIndex));
    });
  });
}

function renderPagination() {
  const g = state.gallery;
  const bar = $("galleryPagination");
  if (g.totalPages <= 1) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  $("pageIndicator").textContent = `Halaman ${g.page} / ${g.totalPages}`;
  $("btnPrevPage").disabled = g.page <= 1;
  $("btnNextPage").disabled = g.page >= g.totalPages;
}

// --- Lightbox & Face Box Review ---

async function openLightbox(index) {
  if (index < 0 || index >= state.gallery.photos.length) return;
  state.lightbox.open = true;
  state.lightbox.currentIndex = index;
  $("lightboxModal").classList.remove("hidden");
  await loadLightboxPhoto(state.gallery.photos[index].id);
}

function closeLightbox() {
  state.lightbox.open = false;
  $("lightboxModal").classList.add("hidden");
  $("lbImage").src = "";
  $("lbBoxesLayer").innerHTML = "";
}

async function loadLightboxPhoto(photoId) {
  try {
    const data = await api(`/api/photos/${photoId}`);
    const p = data.photo;
    state.lightbox.photoDetail = p;

    $("lbFilename").textContent = p.filename;
    $("lbParentFolder").textContent = p.parent_folder_name;
    $("lbResolution").textContent = `${p.width || "?"} × ${p.height || "?"} px`;
    $("lbFilePath").textContent = p.file_path;
    $("lbFaceCount").textContent = p.faces.length;

    const img = $("lbImage");
    img.src = `/api/photos/${p.id}/image`;
    renderLightboxBoxes();
    renderLightboxFacesList();
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderLightboxBoxes() {
  const layer = $("lbBoxesLayer");
  const show = $("lbShowBoxes").checked;
  const p = state.lightbox.photoDetail;
  if (!show || !p || !p.faces) {
    layer.innerHTML = "";
    return;
  }

  layer.innerHTML = p.faces
    .map((f, i) => {
      const matched = f.matched_person_id != null;
      const pct = Math.round((f.similarity || 0) * 100);
      const label = matched
        ? `${escapeHtml(f.person_name)} · ${pct}%`
        : `Wajah #${i + 1}`;
      return `
        <div class="face-box ${matched ? "matched" : ""}"
             style="left:${(f.bbox_x * 100).toFixed(2)}%;top:${(f.bbox_y * 100).toFixed(2)}%;width:${(f.bbox_w * 100).toFixed(2)}%;height:${(f.bbox_h * 100).toFixed(2)}%;">
          <div class="face-box-label">${label}</div>
        </div>
      `;
    })
    .join("");
}

function renderLightboxFacesList() {
  const list = $("lbFacesList");
  const p = state.lightbox.photoDetail;
  if (!p || !p.faces.length) {
    list.innerHTML = `<div class="empty-inline">Tidak ada wajah terdeteksi pada foto ini.</div>`;
    return;
  }

  const personOptions =
    `<option value="">-- Tandai sebagai orang... --</option>` +
    state.people.map((pe) => `<option value="${pe.id}">${escapeHtml(pe.name)}</option>`).join("");

  list.innerHTML = p.faces
    .map((f, idx) => {
      const matched = f.matched_person_id != null;
      const simPct = Math.round((f.similarity || 0) * 100);
      return `
        <div class="lb-face-card ${matched ? "matched" : ""}">
          <div class="lb-face-head">
            <span class="lb-face-name">${matched ? escapeHtml(f.person_name) : `Wajah #${idx + 1} (Belum dikenal)`}</span>
            ${matched ? `<span class="lb-face-sim">${f.manual_person_id ? "Manual" : `${simPct}% cocok`}</span>` : ""}
          </div>
          <div class="lb-face-actions">
            ${
              matched
                ? `<button class="btn btn-xs btn-danger-outline" data-face-reject="${f.id}">Bukan Orang Ini</button>`
                : `
                  <select class="select-input" data-face-select="${f.id}">${personOptions}</select>
                  <button class="btn btn-xs btn-primary" data-face-assign="${f.id}">Tandai</button>
                `
            }
          </div>
        </div>
      `;
    })
    .join("");

  list.querySelectorAll("button[data-face-reject]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/faces/${btn.dataset.faceReject}/reject`, { method: "POST" });
        state.lightbox.photoDetail = res.photo;
        renderLightboxBoxes();
        renderLightboxFacesList();
        toast("Kecocokan ditolak. Foto ini tidak akan ikut tersortir ke orang tersebut.", "success");
        await Promise.all([loadPeople(), loadGallery(), refreshStatus()]);
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });

  list.querySelectorAll("button[data-face-assign]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fid = btn.dataset.faceAssign;
      const sel = list.querySelector(`select[data-face-select="${fid}"]`);
      const pid = sel?.value ? Number(sel.value) : null;
      if (!pid) {
        toast("Pilih nama orang terlebih dahulu.", "error");
        return;
      }
      try {
        const res = await api(`/api/faces/${fid}/assign`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ person_id: pid }),
        });
        state.lightbox.photoDetail = res.photo;
        renderLightboxBoxes();
        renderLightboxFacesList();
        toast("Wajah berhasil ditandai secara manual.", "success");
        await Promise.all([loadPeople(), loadGallery(), refreshStatus()]);
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
}

// --- Sorting / Export View ---

function renderSortChecklist() {
  const box = $("sortPeopleChecklist");
  if (!state.people.length) {
    box.innerHTML = `<div class="empty-inline">Belum ada orang terdaftar.</div>`;
    return;
  }

  // Default select all people who have matched photos if none selected yet
  if (state.sort.selectedPersonIds.size === 0) {
    state.people.forEach((p) => {
      if (p.photo_count > 0) state.sort.selectedPersonIds.add(p.id);
    });
  }

  box.innerHTML = state.people
    .map((p) => {
      const checked = state.sort.selectedPersonIds.has(p.id);
      return `
        <label class="check-person-item ${checked ? "checked" : ""}">
          <input type="checkbox" value="${p.id}" ${checked ? "checked" : ""} />
          <img class="check-person-avatar" src="${avatarUrl(p.avatar_path)}" alt="" />
          <div class="check-person-meta">
            <div class="check-person-name">${escapeHtml(p.name)}</div>
            <div class="check-person-cnt">${p.photo_count} foto ditemukan</div>
          </div>
        </label>
      `;
    })
    .join("");

  box.querySelectorAll("input[type=checkbox]").forEach((cb) => {
    cb.addEventListener("change", () => {
      const pid = Number(cb.value);
      if (cb.checked) state.sort.selectedPersonIds.add(pid);
      else state.sort.selectedPersonIds.delete(pid);
      cb.closest(".check-person-item").classList.toggle("checked", cb.checked);
      loadSortPreview();
    });
  });
}

async function loadSortPreview() {
  const pids = Array.from(state.sort.selectedPersonIds);
  const tree = $("sortPreviewTree");
  const summary = $("sortPreviewSummary");

  if (!pids.length) {
    summary.textContent = "0 foto";
    tree.innerHTML = `<div class="empty-inline">Pilih minimal 1 orang untuk melihat pratinjau folder hasil sorting.</div>`;
    return;
  }

  const sfVal = $("sortSourceFolderFilter").value;
  const useRel = $("sortUseRelativeSubpath").checked;

  try {
    const data = await api("/api/sort/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        person_ids: pids,
        source_folder_id: sfVal ? Number(sfVal) : null,
        use_relative_subpath: useRel,
      }),
    });

    summary.textContent = `${data.total_files} foto · ${data.total_folders} subfolder`;

    if (!data.breakdown || !data.breakdown.length) {
      tree.innerHTML = `<div class="empty-inline">Belum ada foto yang cocok untuk orang yang dipilih.</div>`;
      return;
    }

    tree.innerHTML = data.breakdown
      .map(
        (b) => `
        <div class="tree-person">
          <div class="tree-person-head">
            <span>&#128193; ${escapeHtml(b.folder_name)}</span>
            <span class="badge-pill">${b.photo_count} foto</span>
          </div>
          <div class="tree-subfolders">
            ${b.subfolders
              .map(
                (sf) => `
                <div class="tree-subfolder">
                  <span>&#128194; ${escapeHtml(sf.name)}</span>
                  <strong>${sf.count} foto</strong>
                </div>
              `
              )
              .join("")}
          </div>
        </div>
      `
      )
      .join("");
  } catch (err) {
    tree.innerHTML = `<div class="alert-error">${escapeHtml(err.message)}</div>`;
  }
}

async function executeSortNow() {
  const destDir = $("inputExportDestDir").value.trim();
  const pids = Array.from(state.sort.selectedPersonIds);
  const sfVal = $("sortSourceFolderFilter").value;
  const mode = $("sortFileMode").value;
  const useRel = $("sortUseRelativeSubpath").checked;

  if (!pids.length) {
    toast("Pilih minimal 1 orang terlebih dahulu.", "error");
    return;
  }
  if (!destDir) {
    toast("Tentukan folder tujuan hasil sorting terlebih dahulu.", "error");
    return;
  }
  if (mode === "move") {
    if (!confirm("Mode PINDAH akan memindahkan file asli dari folder sumber ke folder hasil sorting. Lanjutkan?")) {
      return;
    }
  }

  const btn = $("btnExecuteSort");
  btn.disabled = true;
  const origLabel = btn.textContent;
  btn.textContent = "Sedang menyortir foto...";

  try {
    const res = await api("/api/sort/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        destination_dir: destDir,
        person_ids: pids,
        source_folder_id: sfVal ? Number(sfVal) : null,
        mode,
        use_relative_subpath: useRel,
      }),
    });

    state.sort.lastDestDir = res.destination_dir;
    const rc = $("sortResultCard");
    rc.classList.remove("hidden");
    const actionWord = mode === "move" ? "dipindahkan" : "disalin";
    $("sortResultText").textContent =
      `${res.copied_count} foto baru berhasil ${actionWord} ke ${res.total_folders} folder` +
      (res.skipped_existing ? ` (${res.skipped_existing} sudah ada sebelumnya)` : "") +
      (res.missing_source ? ` · ${res.missing_source} file sumber tidak ditemukan` : "") +
      `. Lokasi: ${res.destination_dir}`;

    toast(`Sorting selesai! ${res.copied_count} foto berhasil ${actionWord}.`, "success");
    await loadSortHistory();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = origLabel;
  }
}

async function loadSortHistory() {
  try {
    const data = await api("/api/sort/history");
    const box = $("sortHistoryList");
    const hist = data.history || [];
    if (!hist.length) {
      box.innerHTML = `<div class="empty-inline">Belum ada riwayat sorting.</div>`;
      return;
    }
    box.innerHTML = hist
      .map(
        (h) => `
        <div class="history-item">
          <div>
            <div><strong>${escapeHtml(h.people_summary)}</strong></div>
            <div class="muted">${h.total_files} foto · ${h.total_folders} folder · ${h.mode.toUpperCase()} · ${escapeHtml(h.created_at)}</div>
            <div class="muted" style="font-family:Consolas,monospace;font-size:11px;">${escapeHtml(h.destination_dir)}</div>
          </div>
          <button class="btn btn-xs btn-secondary" data-open-hist="${escapeHtml(h.destination_dir)}">Buka</button>
        </div>
      `
      )
      .join("");

    box.querySelectorAll("button[data-open-hist]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api("/api/system/open-path", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: btn.dataset.openHist, select_file: false }),
          });
        } catch (err) {
          toast(err.message, "error");
        }
      });
    });
  } catch (err) {
    console.error(err);
  }
}

// --- Event Listeners & Init ---

function bindEvents() {
  // Sidebar navigation
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  // Topbar actions
  $("btnTopAddPerson").addEventListener("click", () => openPersonModal(null));
  $("btnPeopleAddNew").addEventListener("click", () => openPersonModal(null));
  $("btnTopQuickScan").addEventListener("click", () => {
    if (!state.folders.length) {
      switchView("scan");
      toast("Tambahkan folder sumber foto terlebih dahulu.", "info");
    } else {
      startScan(null, false);
    }
  });

  // Search
  let searchTimer = null;
  $("globalSearchInput").addEventListener("input", (e) => {
    const v = e.target.value;
    $("btnClearSearch").classList.toggle("hidden", !v);
    state.gallery.search = v;
    state.gallery.page = 1;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (state.view !== "gallery") switchView("gallery");
      else loadGallery();
    }, 260);
  });

  $("btnClearSearch").addEventListener("click", () => {
    $("globalSearchInput").value = "";
    $("btnClearSearch").classList.add("hidden");
    state.gallery.search = "";
    state.gallery.page = 1;
    loadGallery();
  });

  // Threshold slider
  $("thresholdSlider").addEventListener("input", (e) => {
    $("thresholdValueLabel").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
  });

  $("btnApplyThreshold").addEventListener("click", async () => {
    const th = Number($("thresholdSlider").value);
    const btn = $("btnApplyThreshold");
    btn.disabled = true;
    try {
      const res = await api("/api/settings/threshold", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ threshold: th }),
      });
      toast(
        `Akurasi diatur ke ${Math.round(th * 100)}%. ${res.rematch.matched_faces} wajah cocok ditemukan.`,
        "success"
      );
      await Promise.all([loadPeople(), loadFolders(), refreshStatus()]);
      if (state.view === "gallery") await loadGallery();
      if (state.view === "sort") await loadSortPreview();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });

  // Gallery filters
  document.querySelectorAll("#matchModeToggle .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#matchModeToggle .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.gallery.matchMode = btn.dataset.mode;
      state.gallery.page = 1;
      loadGallery();
    });
  });

  $("btnClearPeopleFilter").addEventListener("click", () => {
    state.gallery.selectedPersonIds.clear();
    state.gallery.page = 1;
    renderGalleryPeopleStrip();
    loadGallery();
  });

  $("btnSortFilteredPeople").addEventListener("click", () => {
    state.sort.selectedPersonIds = new Set(state.gallery.selectedPersonIds);
    switchView("sort");
  });

  $("filterSourceFolder").addEventListener("change", (e) => {
    state.gallery.sourceFolderId = e.target.value;
    state.gallery.parentFolder = "";
    state.gallery.page = 1;
    loadGallery();
  });

  $("filterParentFolder").addEventListener("change", (e) => {
    state.gallery.parentFolder = e.target.value;
    state.gallery.page = 1;
    loadGallery();
  });

  $("filterMatchedOnly").addEventListener("change", (e) => {
    state.gallery.matchedOnly = e.target.checked;
    state.gallery.page = 1;
    loadGallery();
  });

  $("btnPrevPage").addEventListener("click", () => {
    if (state.gallery.page > 1) {
      state.gallery.page--;
      loadGallery();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  });

  $("btnNextPage").addEventListener("click", () => {
    if (state.gallery.page < state.gallery.totalPages) {
      state.gallery.page++;
      loadGallery();
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  });

  // Folders & Scan view
  $("btnBrowseSourceFolder").addEventListener("click", () =>
    pickFolderIntoInput($("inputNewFolderPath"), "Pilih Folder Sumber Dokumentasi Foto")
  );
  $("btnAddSourceFolder").addEventListener("click", addSourceFolder);
  $("inputNewFolderPath").addEventListener("keydown", (e) => {
    if (e.key === "Enter") addSourceFolder();
  });

  $("btnScanAllFolders").addEventListener("click", () => startScan(null, false));
  $("btnBannerCancelScan").addEventListener("click", cancelScan);
  $("btnDetailCancelScan").addEventListener("click", cancelScan);

  $("btnScanRematch").addEventListener("click", async () => {
    try {
      const res = await api("/api/scan/rematch", { method: "POST" });
      toast(`Pencocokan ulang selesai! ${res.rematch.matched_faces} wajah cocok.`, "success");
      await Promise.all([loadPeople(), loadFolders(), refreshStatus()]);
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Sort view
  $("btnSortSelectAll").addEventListener("click", () => {
    state.people.forEach((p) => state.sort.selectedPersonIds.add(p.id));
    renderSortChecklist();
    loadSortPreview();
  });

  $("btnSortSelectNone").addEventListener("click", () => {
    state.sort.selectedPersonIds.clear();
    renderSortChecklist();
    loadSortPreview();
  });

  $("btnBrowseExportDir").addEventListener("click", () =>
    pickFolderIntoInput($("inputExportDestDir"), "Pilih Folder Tujuan Hasil Sorting")
  );
  $("sortSourceFolderFilter").addEventListener("change", loadSortPreview);
  $("sortUseRelativeSubpath").addEventListener("change", loadSortPreview);
  $("btnExecuteSort").addEventListener("click", executeSortNow);

  $("btnOpenExportFolder").addEventListener("click", async () => {
    const dir = state.sort.lastDestDir || $("inputExportDestDir").value.trim();
    if (!dir) return;
    try {
      await api("/api/system/open-path", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: dir, select_file: false }),
      });
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Person Modal
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.closeModal === "personModal") clearPendingFiles();
      $(btn.dataset.closeModal).classList.add("hidden");
    });
  });

  // Crop Modal events
  $("btnCropClose").addEventListener("click", closeCropper);
  $("btnCropCancel").addEventListener("click", closeCropper);
  $("btnCropApply").addEventListener("click", () => applyCrop(false));
  $("btnCropApplyNext").addEventListener("click", () => applyCrop(true));
  $("btnCropReset").addEventListener("click", resetCropBox);
  $("btnCropRestoreOriginal").addEventListener("click", restorePendingOriginal);
  $("btnCropRotate").addEventListener("click", () => {
    cropper.rotation = (cropper.rotation + 90) % 360;
    rebuildCropperWorkCanvas(true);
  });

  document.querySelectorAll("#cropAspectToggle .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#cropAspectToggle .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      cropper.aspect = btn.dataset.aspect;
      if (cropper.aspect === "1:1") {
        const side = Math.min(cropper.box.w, cropper.box.h);
        cropper.box.w = side;
        cropper.box.h = side;
        clampCropBox();
      }
      drawCropper();
    });
  });

  const cropCanvas = $("cropCanvas");
  cropCanvas.addEventListener("pointerdown", onCropPointerDown);
  cropCanvas.addEventListener("pointermove", onCropPointerMove);
  cropCanvas.addEventListener("pointerup", onCropPointerUp);
  cropCanvas.addEventListener("pointercancel", onCropPointerUp);

  window.addEventListener("resize", () => {
    if (cropper.open) layoutCropperCanvas(false);
  });

  const dz = $("pmDropzone");
  const fi = $("pmFileInput");
  dz.addEventListener("click", () => fi.click());
  fi.addEventListener("change", (e) => {
    addPendingFiles(e.target.files);
    fi.value = "";
  });
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    addPendingFiles(e.dataTransfer.files);
  });

  $("btnSavePerson").addEventListener("click", handleSavePerson);

  // Lightbox
  $("btnLbClose").addEventListener("click", closeLightbox);
  $("lbShowBoxes").addEventListener("change", renderLightboxBoxes);
  $("btnLbPrev").addEventListener("click", () => {
    if (state.lightbox.currentIndex > 0) openLightbox(state.lightbox.currentIndex - 1);
  });
  $("btnLbNext").addEventListener("click", () => {
    if (state.lightbox.currentIndex < state.gallery.photos.length - 1) {
      openLightbox(state.lightbox.currentIndex + 1);
    }
  });
  $("btnLbOpenExplorer").addEventListener("click", async () => {
    const p = state.lightbox.photoDetail;
    if (!p) return;
    try {
      await api("/api/system/open-path", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: p.file_path, select_file: true }),
      });
    } catch (err) {
      toast(err.message, "error");
    }
  });

  document.addEventListener("keydown", (e) => {
    if (cropper.open) {
      if (e.key === "Escape") closeCropper();
      return;
    }
    if (!state.lightbox.open) return;
    if (e.key === "Escape") closeLightbox();
    else if (e.key === "ArrowLeft" && state.lightbox.currentIndex > 0) {
      openLightbox(state.lightbox.currentIndex - 1);
    } else if (
      e.key === "ArrowRight" &&
      state.lightbox.currentIndex < state.gallery.photos.length - 1
    ) {
      openLightbox(state.lightbox.currentIndex + 1);
    }
  });
}

async function initApp() {
  bindEvents();
  await Promise.all([refreshStatus(), loadPeople(), loadFolders()]);
  await loadGallery();
}

window.openPersonModal = openPersonModal;
window.switchView = switchView;

document.addEventListener("DOMContentLoaded", initApp);
