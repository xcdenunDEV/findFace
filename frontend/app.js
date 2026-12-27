/* FindFace Lokal — Frontend Application Logic */

const state = {
  view: "gallery",
  people: [],
  folders: [],
  stats: {},
  models: {},
  server: { online: true },
  restarting: false,
  modelSettings: {
    profiles: [],
    autoScanOnStartup: true,
  },
  scan: { running: false },
  gallery: {
    selectedPersonIds: new Set(),
    matchMode: "any",
    sourceFolderId: "",
    parentFolder: "",
    matchFilter: "all", // "all" | "matched" | "unmatched"
    search: "",
    page: 1,
    pageSize: 100, // 50 | 100 | 200 | "all"
    total: 0,
    totalPages: 1,
    photos: [],
    parentFolders: [],
    renderJobId: 0,
  },
  sort: {
    selectedPersonIds: new Set(),
    initialized: false,
    lastDestDir: "",
    status: { running: false, phase: "idle" },
    pollTimer: null,
  },
  modal: {
    editingPersonId: null,
    pendingFiles: [],
  },
  lightbox: {
    open: false,
    currentIndex: -1,
    photoDetail: null,
  },
  pollTimer: null,
};

// Reusable crisp SVG icons (consistent 1.8 stroke weight)
const ICONS = {
  folder: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>`,
  folderOpen: `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/></svg>`,
  crop: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/></svg>`,
  copy: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`,
  check: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
  close: `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>`,
};

// --- Copy Image to Clipboard (Browser PNG Clipboard API + Localhost Windows Fallback) ---

function _loadImageElementForCopy(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.decoding = "async";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Gagal memuat gambar untuk disalin."));
    img.src = url;
  });
}

function _imageToPngBlob(img) {
  return new Promise((resolve, reject) => {
    const w = img.naturalWidth || img.width;
    const h = img.naturalHeight || img.height;
    if (!w || !h) {
      reject(new Error("Dimensi gambar tidak valid."));
      return;
    }
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0, w, h);
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("Gagal mengonversi gambar ke format clipboard PNG."));
    }, "image/png");
  });
}

async function copyImageToClipboard(imageUrl, filename = "gambar", fallbackPath = "", triggerBtn = null) {
  const prevHtml = triggerBtn ? triggerBtn.innerHTML : null;
  if (triggerBtn) triggerBtn.disabled = true;

  const showSuccess = () => {
    toast(`Gambar "${filename}" disalin ke clipboard (siap Ctrl+V).`, "success");
    if (triggerBtn) {
      triggerBtn.classList.add("copied");
      const labelSpan = triggerBtn.querySelector("span");
      if (labelSpan) {
        triggerBtn.innerHTML = `${ICONS.check}<span>Tersalin!</span>`;
      } else {
        triggerBtn.innerHTML = ICONS.check;
      }
      setTimeout(() => {
        triggerBtn.classList.remove("copied");
        if (prevHtml !== null) triggerBtn.innerHTML = prevHtml;
      }, 1500);
    }
  };

  try {
    // 1. Primary path: Browser Clipboard API (works on localhost/HTTPS & remote browsers)
    if (navigator.clipboard && typeof navigator.clipboard.write === "function" && typeof ClipboardItem !== "undefined") {
      try {
        const img = await _loadImageElementForCopy(imageUrl);
        const pngBlob = await _imageToPngBlob(img);
        await navigator.clipboard.write([new ClipboardItem({ "image/png": pngBlob })]);
        showSuccess();
        return true;
      } catch (browserErr) {
        // Fall through to localhost native fallback if available
        if (!fallbackPath) throw browserErr;
      }
    }

    // 2. Fallback path: Localhost Windows native clipboard
    if (fallbackPath) {
      await api("/api/system/copy-image", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: fallbackPath }),
      });
      showSuccess();
      return true;
    }

    throw new Error("Browser memblokir salin gambar di konteks ini. Klik kanan pada foto lalu pilih Copy image.");
  } catch (err) {
    toast(err.message || "Gagal menyalin gambar ke clipboard.", "error");
    return false;
  } finally {
    if (triggerBtn) triggerBtn.disabled = false;
  }
}

window.copyImageToClipboard = copyImageToClipboard;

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

function formatNumber(n) {
  return Number(n || 0).toLocaleString("id-ID");
}

function formatDuration(seconds, showDecimalUnderMinute = false) {
  const raw = Math.max(0, Number(seconds || 0));
  if (raw < 60) {
    if (showDecimalUnderMinute && raw < 10 && raw > 0) {
      return `${raw.toFixed(1).replace(".", ",")} dtk`;
    }
    return `${Math.round(raw)} dtk`;
  }
  const totalSec = Math.floor(raw);
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  if (hours > 0) {
    return `${hours} jam ${mins} mnt ${secs} dtk`;
  }
  return secs > 0 ? `${mins} mnt ${secs} dtk` : `${mins} mnt`;
}

function toast(msg, type = "info") {
  const box = $("toastContainer");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.22s";
    setTimeout(() => el.remove(), 240);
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

// --- Mobile Drawer ---

function setSidebarOpen(open) {
  const sb = $("appSidebar");
  const scrim = $("sidebarScrim");
  if (!sb || !scrim) return;
  sb.classList.toggle("open", open);
  scrim.classList.toggle("hidden", !open);
}

// --- Navigation ---

function switchView(viewName) {
  state.view = viewName;
  setSidebarOpen(false);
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
  } else if (viewName === "curation") {
    window.CurationApp?.onEnterView();
  } else if (viewName === "settings") {
    loadModelSettings();
  }
}

// --- System Status & Polling ---

async function refreshStatus() {
  try {
    const data = await api("/api/status");
    const wasSwitching = Boolean(state.models.switching);
    state.stats = data.stats || {};
    state.models = data.models || {};
    if (data.server) {
      state.server = data.server;
    } else {
      state.server = { ...state.server, online: true };
    }
    const wasRunning = state.scan.running;
    state.scan = data.scan || { running: false };

    updateStatsUI();
    updateModelStatusUI();
    updateScanUI();
    updateServerStatusUI();

    if (wasSwitching && !state.models.switching) {
      if (state.models.error) {
        toast(`Gagal mengganti model: ${state.models.error}`, "error");
      } else {
        toast(`Model AI aktif: ${state.models.profile_name || state.models.backend}`, "success");
      }
      await Promise.all([loadPeople(), loadModelSettings()]);
      if (state.view === "gallery") await loadGallery();
    } else if (state.view === "settings") {
      updateSettingsLiveUI();
    }

    if (data.sort) {
      applySortStatus(data.sort, false);
      if (data.sort.running && !state.sort.pollTimer) {
        scheduleSortPoll(450);
      }
    }

    const curRunning = Boolean(
      data.curation_analyze?.running || data.curation_sort?.running
    );
    window.CurationApp?.onStatusUpdate(data);

    if (wasRunning && !state.scan.running) {
      await Promise.all([loadPeople(), loadFolders()]);
      if (state.view === "gallery") await loadGallery();
      if (state.view === "sort") await loadSortPreview();
      if (state.view === "settings") await loadModelSettings();
      if (state.scan.phase === "done") {
        toast(state.scan.message || "Pemindaian selesai!", "success");
      } else if (state.scan.phase === "error") {
        toast(state.scan.message || "Pemindaian gagal.", "error");
      }
    }

    if (state.scan.running || !state.models.ready || state.models.switching || curRunning) {
      schedulePoll(900);
    } else {
      schedulePoll(0);
    }
  } catch (err) {
    console.error("Status error:", err);
    state.server = { ...state.server, online: false };
    updateServerStatusUI();
    const dot = $("modelStatusDot");
    const desc = $("modelStatusDesc");
    if (dot && desc) {
      dot.classList.remove("ready", "loading", "error");
      dot.classList.add(state.restarting ? "loading" : "error");
      desc.textContent = state.restarting ? "Menghubungkan ulang..." : "Server Offline";
    }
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
  $("navBadgePhotos").textContent = formatNumber(s.photos_count ?? 0);
  $("navBadgePeople").textContent = formatNumber(s.people_count ?? 0);
  $("navBadgeFolders").textContent = formatNumber(s.source_folders_count ?? 0);
  const curBadge = $("navBadgeCuration");
  if (curBadge) curBadge.textContent = formatNumber(s.curation_flagged_count ?? 0);

  $("statPhotos").textContent = formatNumber(s.photos_count ?? 0);
  $("statMatchedPhotos").textContent = formatNumber(s.matched_photos_count ?? 0);
  $("statFaces").textContent = formatNumber(s.faces_count ?? 0);
  $("statPeople").textContent = formatNumber(s.people_count ?? 0);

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
      ? `${formatNumber(sc.processed_files)} / ${formatNumber(sc.total_files)} (${pct}%)`
      : "...";
    $("scanBannerProgress").style.width = `${pct}%`;

    $("scanDetailPhase").textContent = $("scanBannerTitle").textContent;
    $("scanDetailMessage").textContent = sc.current_file
      ? `Sedang memproses: ${sc.current_file}`
      : sc.message;
    $("scanDetailProgress").style.width = `${pct}%`;
    $("mProcessed").textContent = formatNumber(sc.processed_files);
    $("mTotal").textContent = formatNumber(sc.total_files);
    $("mNew").textContent = formatNumber(sc.new_scanned_files);
    $("mSkipped").textContent = formatNumber(sc.skipped_files);
    $("mFaces").textContent = formatNumber(sc.faces_found);
    $("mMatched").textContent = formatNumber(sc.matched_faces);
    $("mElapsed").textContent = formatDuration(sc.elapsed_seconds, true);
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
      $("mProcessed").textContent = formatNumber(sc.processed_files);
      $("mTotal").textContent = formatNumber(sc.total_files);
      $("mNew").textContent = formatNumber(sc.new_scanned_files);
      $("mSkipped").textContent = formatNumber(sc.skipped_files);
      $("mFaces").textContent = formatNumber(sc.faces_found);
      $("mMatched").textContent = formatNumber(sc.matched_faces);
      $("mElapsed").textContent = formatDuration(sc.elapsed_seconds, true);
      $("btnDetailCancelScan").classList.add("hidden");
    } else {
      detail.classList.add("hidden");
    }
  }

  const staleWarn = $("scanStaleWarning");
  if (staleWarn) {
    if (sc.stale_warning) {
      staleWarn.textContent = sc.stale_warning;
      staleWarn.classList.remove("hidden");
    } else {
      staleWarn.classList.add("hidden");
    }
  }

  const failBox = $("scanFailedBox");
  const failList = $("scanFailedList");
  if (failBox && failList) {
    const fails = sc.failed_file_list || [];
    if (fails.length > 0) {
      $("scanFailedCount").textContent = formatNumber(sc.failed_files || fails.length);
      failList.innerHTML = fails
        .map((item) => `<li>${escapeHtml(item.file)} &mdash; ${escapeHtml(item.reason)}</li>`)
        .join("");
      failBox.classList.remove("hidden");
    } else {
      failBox.classList.add("hidden");
      failList.innerHTML = "";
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
  if (state.stats.people_count == null) {
    $("statPeople").textContent = formatNumber(state.people.length);
    $("navBadgePeople").textContent = formatNumber(state.people.length);
  }
  renderGalleryPeopleStrip();
  renderPeopleGrid();
  renderSortChecklist();
}

function renderGalleryPeopleStrip() {
  const strip = $("galleryPeopleStrip");
  const wrapper = $("galleryPeopleStripWrapper");
  const note = $("peopleSelectedNote");
  if (!state.people.length) {
    wrapper.classList.remove("hidden");
    strip.innerHTML = `<div class="empty-inline">Belum ada orang terdaftar. Klik <strong>Daftarkan Orang</strong> di kanan atas untuk menambahkan 1&ndash;5 foto bahan wajah.</div>`;
    $("matchModeToggle").classList.add("hidden");
    $("btnClearPeopleFilter").classList.add("hidden");
    $("btnSortFilteredPeople").classList.add("hidden");
    if (note) note.classList.add("hidden");
    return;
  }

  const sel = state.gallery.selectedPersonIds;
  $("matchModeToggle").classList.toggle("hidden", sel.size < 2);
  $("btnClearPeopleFilter").classList.toggle("hidden", sel.size === 0);
  $("btnSortFilteredPeople").classList.toggle("hidden", sel.size === 0);
  if (note) {
    note.classList.toggle("hidden", sel.size === 0);
    note.textContent = `${sel.size} dipilih`;
  }

  strip.innerHTML = state.people
    .map((p) => {
      const isSelected = sel.has(p.id);
      return `
        <button type="button" class="person-bubble ${isSelected ? "selected" : ""}" data-person-id="${p.id}" aria-pressed="${isSelected}" title="${escapeHtml(p.name)} (${formatNumber(p.photo_count)} foto)">
          <img class="person-bubble-avatar" src="${avatarUrl(p.avatar_path)}" alt="${escapeHtml(p.name)}" decoding="async" />
          <span class="person-bubble-meta">
            <span class="person-bubble-name">${escapeHtml(p.name)}</span>
            <span class="person-bubble-count">${formatNumber(p.photo_count)} foto</span>
          </span>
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
          <button type="button" class="btn btn-primary" onclick="openPersonModal(null)">Daftarkan Orang Pertama</button>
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
            `<img class="person-ref-mini" src="${avatarUrl(r.face_crop_path)}" alt="Bahan ${escapeHtml(p.name)}" title="${escapeHtml(r.original_filename)} (deteksi ${Math.round((r.det_score || 0) * 100)}%)" loading="lazy" />`
        )
        .join("");

      return `
        <div class="person-card">
          <div class="person-card-top">
            <img class="person-avatar-lg" src="${avatarUrl(p.avatar_path)}" alt="${escapeHtml(p.name)}" loading="lazy" />
            <div class="person-card-info">
              <h3>${escapeHtml(p.name)}</h3>
              <div class="person-stats-row">
                <span class="badge-pill">${formatNumber(p.photo_count)} foto cocok</span>
                <span class="badge-pill neutral">${p.ref_count}/5 bahan</span>
              </div>
            </div>
          </div>

          <div class="person-ref-strip">${refThumbs}</div>

          <div class="person-card-actions">
            <button type="button" class="btn btn-sm btn-primary" data-act="view" data-id="${p.id}">Lihat Foto</button>
            <button type="button" class="btn btn-sm btn-secondary" data-act="sort" data-id="${p.id}">Sortir</button>
            <button type="button" class="btn btn-sm btn-secondary" data-act="edit" data-id="${p.id}">Kelola Bahan</button>
            <button type="button" class="btn btn-sm btn-danger-outline" data-act="delete" data-id="${p.id}">Hapus</button>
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
    $("pmExistingRefsSection").classList.remove("hidden");
    renderExistingRefsInModal(person);
    const remain = Math.max(0, 5 - (person.references?.length || 0));
    $("pmUploadSection").classList.toggle("hidden", remain <= 0);
    $("pmUploadLabel").textContent = `Tambah Foto Bahan (sisa kuota ${remain} dari 5)`;
    $("btnSavePerson").textContent = "Simpan Perubahan";
  } else {
    $("personModalTitle").textContent = "Daftarkan Orang Baru";
    $("pmName").value = "";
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
        <img src="${avatarUrl(r.face_crop_path)}?t=${Date.now()}" alt="Foto bahan" title="Klik untuk crop ulang: ${escapeHtml(r.original_filename)}" data-crop-existing-ref="${r.id}" data-ref-image="${escapeHtml(r.image_path)}" data-ref-name="${escapeHtml(r.original_filename)}" />
        ${
          refs.length > 1
            ? `<button type="button" class="ref-thumb-remove" data-ref-id="${r.id}" title="Hapus foto bahan ini" aria-label="Hapus foto bahan">${ICONS.close}</button>`
            : ""
        }
        <button type="button" class="ref-thumb-crop-btn" data-crop-existing-ref="${r.id}" data-ref-image="${escapeHtml(r.image_path)}" data-ref-name="${escapeHtml(r.original_filename)}" title="Potong ulang area wajah">${ICONS.crop}<span>Crop</span></button>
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
      toast("Maksimal 5 foto bahan per orang.", "error");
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
    img.alt = entry.file.name;
    img.title = `Klik untuk crop: ${entry.file.name}`;
    img.onclick = () => openCropperForPending(idx);

    const rm = document.createElement("button");
    rm.type = "button";
    rm.className = "ref-thumb-remove";
    rm.innerHTML = ICONS.close;
    rm.title = "Hapus foto ini";
    rm.setAttribute("aria-label", "Hapus foto ini");
    rm.onclick = (e) => {
      e.stopPropagation();
      if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl);
      state.modal.pendingFiles.splice(idx, 1);
      renderPendingFilesGrid();
    };

    const cropBtn = document.createElement("button");
    cropBtn.type = "button";
    cropBtn.className = "ref-thumb-crop-btn";
    cropBtn.innerHTML = `${ICONS.crop}<span>${entry.cropped ? "Ubah Crop" : "Crop"}</span>`;
    cropBtn.title = "Potong area wajah pada foto ini";
    cropBtn.onclick = (e) => {
      e.stopPropagation();
      openCropperForPending(idx);
    };

    item.appendChild(img);
    if (entry.cropped) {
      const badge = document.createElement("span");
      badge.className = "ref-thumb-badge";
      badge.textContent = "Terpotong";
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
  mode: "pending",
  pendingIndex: -1,
  existingPersonId: null,
  existingRefId: null,
  filename: "foto.jpg",
  sourceUrlToRevoke: null,
  rawImage: null,
  rotation: 0,
  workCanvas: null,
  aspect: "1:1",
  scale: 1,
  box: { x: 0, y: 0, w: 100, h: 100 },
  drag: null,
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

  ctx.clearRect(0, 0, cw, ch);
  ctx.drawImage(wc, 0, 0, cw, ch);

  ctx.save();
  ctx.fillStyle = "rgba(10, 12, 16, 0.62)";
  ctx.beginPath();
  ctx.rect(0, 0, cw, ch);
  ctx.rect(x, y, w, h);
  ctx.fill("evenodd");
  ctx.restore();

  ctx.save();
  ctx.strokeStyle = "rgba(255, 255, 255, 0.3)";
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

  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = "rgba(96, 165, 250, 0.55)";
  ctx.beginPath();
  ctx.ellipse(x + w / 2, y + h * 0.48, w * 0.33, h * 0.40, 0, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();

  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 2;
  ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);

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
  ctx.fillStyle = "#1d4ed8";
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
  pctx.fillStyle = "#0e1115";
  pctx.fillRect(0, 0, prev.width, prev.height);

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
        body: JSON.stringify({ name, role: "" }),
      });

      if (state.modal.pendingFiles.length > 0) {
        const fd = new FormData();
        for (const entry of state.modal.pendingFiles) {
          fd.append("files", entry.file);
        }
        const res = await api(`/api/people/${editId}/references`, { method: "POST", body: fd });
        toast(`Data disimpan & ${res.added.length} foto bahan ditambahkan.`, "success");
      } else {
        toast("Perubahan nama disimpan.", "success");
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
  if (state.stats.source_folders_count == null) {
    $("navBadgeFolders").textContent = formatNumber(state.folders.length);
  }
  renderSourceFoldersList();
  populateSourceFolderSelects();
}

function populateSourceFolderSelects() {
  const opts = `<option value="">Semua Folder Sumber</option>` +
    state.folders
      .map((f) => `<option value="${f.id}">${escapeHtml(f.name)} (${formatNumber(f.photo_count)} foto)</option>`)
      .join("");

  const gSel = $("filterSourceFolder");
  const prevG = gSel.value;
  gSel.innerHTML = opts;
  gSel.value = prevG;

  const sSel = $("sortSourceFolderFilter");
  const prevS = sSel.value;
  sSel.innerHTML = opts;
  sSel.value = prevS;

  window.CurationApp?.syncFolderOptions(state.folders);
}

function renderSourceFoldersList() {
  const container = $("sourceFoldersList");
  if (!state.folders.length) {
    container.innerHTML = `
      <div class="empty-state">
        <h3>Belum Ada Folder Dokumentasi</h3>
        <p>Klik <strong>Pilih Folder...</strong> di atas untuk menambahkan folder yang berisi koleksi foto Anda.</p>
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
            <span class="folder-group-icon">${ICONS.folder}</span>
            <span>${escapeHtml(f.name)}</span>
            ${!f.exists ? `<span class="badge-pill danger">Folder Tidak Ditemukan</span>` : ""}
          </div>
          <div class="folder-item-path">${escapeHtml(f.path)}</div>
          <div class="folder-item-stats">
            <span><strong>${formatNumber(f.photo_count)}</strong> foto terindeks</span>
            <span><strong>${formatNumber(f.face_count)}</strong> wajah terdeteksi</span>
            <span><strong>${formatNumber(f.matched_photo_count)}</strong> foto cocok</span>
            <span>Terakhir dipindai: ${f.last_scanned_at ? escapeHtml(f.last_scanned_at) : "Belum pernah"}</span>
          </div>
        </div>
        <div class="folder-item-actions">
          <button type="button" class="btn btn-sm btn-primary" data-fact="scan" data-id="${f.id}">Pindai</button>
          <button type="button" class="btn btn-sm btn-secondary" data-fact="rescan" data-id="${f.id}" title="Pindai ulang semua foto dari awal">Pindai Ulang</button>
          <button type="button" class="btn btn-sm btn-secondary" data-fact="open" data-path="${escapeHtml(f.path)}">Buka</button>
          <button type="button" class="btn btn-sm btn-danger-outline" data-fact="delete" data-id="${f.id}">Hapus</button>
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

function renderGallerySkeleton() {
  const container = $("galleryContainer");
  let cards = "";
  for (let i = 0; i < 12; i++) {
    cards += `<div class="skeleton-card" aria-hidden="true"></div>`;
  }
  container.innerHTML = `<div class="skeleton-grid">${cards}</div>`;
}

function updateGalleryCountLabel() {
  const g = state.gallery;
  const label = $("galleryCountLabel");
  if (!g.total) {
    label.textContent = "0 foto";
    return;
  }
  if (g.pageSize === "all") {
    label.textContent = `Semua ${formatNumber(g.total)}`;
    return;
  }
  const size = Number(g.pageSize) || 100;
  const start = (g.page - 1) * size + 1;
  const end = Math.min(g.total, start + g.photos.length - 1);
  label.textContent = `${formatNumber(start)}\u2013${formatNumber(end)} dari ${formatNumber(g.total)}`;
}

async function loadGallery() {
  const g = state.gallery;
  const params = new URLSearchParams();
  if (g.selectedPersonIds.size > 0) {
    params.set("person_ids", Array.from(g.selectedPersonIds).join(","));
    params.set("match_mode", g.matchMode);
  }
  if (g.sourceFolderId) params.set("source_folder_id", g.sourceFolderId);
  if (g.parentFolder) params.set("parent_folder", g.parentFolder);
  if (g.matchFilter && g.matchFilter !== "all") params.set("match_filter", g.matchFilter);
  if (g.search.trim()) params.set("search", g.search.trim());

  const isAll = g.pageSize === "all";
  params.set("page", isAll ? "1" : String(g.page));
  params.set("page_size", isAll ? "0" : String(g.pageSize));
  if (isAll) params.set("show_all", "true");

  // Show skeleton only if fetch takes longer than 140ms (avoids flicker on fast local SQLite)
  let skelTimer = setTimeout(() => {
    renderGallerySkeleton();
  }, 140);

  try {
    const data = await api(`/api/photos?${params.toString()}`);
    clearTimeout(skelTimer);

    g.photos = data.photos || [];
    g.total = data.total || 0;
    g.totalPages = data.total_pages || 1;
    g.parentFolders = data.parent_folders || [];

    const hasNoFilter =
      g.selectedPersonIds.size === 0 &&
      !g.sourceFolderId &&
      !g.parentFolder &&
      g.matchFilter === "all" &&
      !g.search.trim();
    if (hasNoFilter && state.stats.photos_count == null) {
      $("statPhotos").textContent = formatNumber(g.total);
      $("navBadgePhotos").textContent = formatNumber(g.total);
    }

    const pfSel = $("filterParentFolder");
    const prevPf = g.parentFolder;
    pfSel.innerHTML =
      `<option value="">Semua Subfolder (${formatNumber(g.parentFolders.length)})</option>` +
      g.parentFolders
        .map((pf) => `<option value="${escapeHtml(pf.name)}">${escapeHtml(pf.name)} (${formatNumber(pf.count)})</option>`)
        .join("");
    pfSel.value = prevPf;

    updateGalleryCountLabel();
    renderPagination();
    renderGalleryGrid();
  } catch (err) {
    clearTimeout(skelTimer);
    toast(err.message, "error");
  }
}

function buildPhotoCardHtml(photo, idx) {
  const badges = (photo.matched_people || [])
    .slice(0, 3)
    .map(
      (mp) =>
        `<span class="face-pill ${mp.is_manual ? "manual" : ""}" title="${mp.is_manual ? "Terverifikasi manual" : "Kecocokan AI"}">${escapeHtml(mp.person_name)}</span>`
    )
    .join("");
  const extra = (photo.matched_people || []).length > 3
    ? `<span class="face-pill extra">+${photo.matched_people.length - 3}</span>`
    : "";
  const imgSrc = photo.thumb_path
    ? thumbUrl(photo.thumb_path)
    : `/api/photos/${photo.id}/image`;
  return `
    <div class="photo-card" tabindex="0" role="button" data-photo-index="${idx}" aria-label="Buka foto ${escapeHtml(photo.filename)}">
      <img src="${imgSrc}" loading="lazy" decoding="async" alt="${escapeHtml(photo.filename)}" />
      <button type="button" class="photo-card-copy-btn" data-copy-photo-index="${idx}" title="Salin gambar ke clipboard" aria-label="Salin gambar ${escapeHtml(photo.filename)}">${ICONS.copy}</button>
      <div class="photo-card-overlay">
        <div class="photo-people-badges">${badges}${extra}</div>
        <div class="photo-card-name" title="${escapeHtml(photo.filename)}">${escapeHtml(photo.filename)}</div>
      </div>
    </div>
  `;
}

function createFolderGroupElement(folderName, entries) {
  const groupEl = document.createElement("div");
  groupEl.className = "folder-group";
  groupEl.innerHTML = `
    <div class="folder-group-header">
      <div class="folder-group-title-wrap">
        <span class="folder-group-icon">${ICONS.folderOpen}</span>
        <span class="folder-group-title">${escapeHtml(folderName)}</span>
      </div>
      <span class="folder-group-count">${formatNumber(entries.length)} foto</span>
    </div>
    <div class="photo-grid">${entries.map(({ photo, idx }) => buildPhotoCardHtml(photo, idx)).join("")}</div>
  `;
  return groupEl;
}

function renderGalleryGrid() {
  const container = $("galleryContainer");
  const photos = state.gallery.photos;
  const jobId = ++state.gallery.renderJobId;
  container.classList.toggle("large-mode", state.gallery.pageSize === "all" && photos.length > 250);

  if (!photos.length) {
    if ((state.stats.photos_count || 0) === 0) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>Selamat Datang di FindFace Lokal</h3>
          <p>Langkah cepat: (1) Daftarkan 1&ndash;5 foto bahan untuk orang yang dicari, lalu (2) Tambahkan folder dokumentasi foto dan klik Pindai.</p>
          <div class="empty-actions">
            <button type="button" class="btn btn-primary" onclick="openPersonModal(null)">1. Daftarkan Orang</button>
            <button type="button" class="btn btn-secondary" onclick="switchView('scan')">2. Tambah Folder Foto</button>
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

  // Group photos by parent_folder_name
  const groups = [];
  const groupMap = new Map();
  photos.forEach((photo, idx) => {
    const key = photo.parent_folder_name || "Lainnya";
    if (!groupMap.has(key)) {
      const bucket = { folderName: key, entries: [] };
      groupMap.set(key, bucket);
      groups.push(bucket);
    }
    groupMap.get(key).entries.push({ photo, idx });
  });

  container.innerHTML = "";

  // Progressive chunked rendering so "Tampilkan semua" (thousands of photos) stays silky smooth
  const INITIAL_CARD_BUDGET = 160;
  const FRAME_CARD_BUDGET = 220;
  let groupCursor = 0;

  function appendChunk(cardBudget) {
    if (state.gallery.renderJobId !== jobId) return;
    const frag = document.createDocumentFragment();
    let renderedCards = 0;

    while (groupCursor < groups.length && (renderedCards === 0 || renderedCards < cardBudget)) {
      const gItem = groups[groupCursor++];
      frag.appendChild(createFolderGroupElement(gItem.folderName, gItem.entries));
      renderedCards += gItem.entries.length;
    }

    container.appendChild(frag);
    if (groupCursor < groups.length) {
      requestAnimationFrame(() => appendChunk(FRAME_CARD_BUDGET));
    }
  }

  appendChunk(INITIAL_CARD_BUDGET);
}

function renderPagination() {
  const g = state.gallery;
  const bar = $("galleryPagination");
  const isAll = g.pageSize === "all";
  if (isAll || g.totalPages <= 1) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  const jumpInput = $("pageJumpInput");
  if (jumpInput) {
    jumpInput.max = String(g.totalPages);
    jumpInput.value = String(g.page);
  }
  $("pageIndicator").textContent = `/ ${formatNumber(g.totalPages)}`;
  $("btnPrevPage").disabled = g.page <= 1;
  $("btnNextPage").disabled = g.page >= g.totalPages;
}

// --- Lightbox & Face Box Review ---

async function openLightbox(index) {
  if (index < 0 || index >= state.gallery.photos.length) return;
  state.lightbox.open = true;
  state.lightbox.currentIndex = index;
  $("lbPhotoCounter").textContent = `${formatNumber(index + 1)} / ${formatNumber(state.gallery.photos.length)}`;
  $("lightboxModal").classList.remove("hidden");
  await loadLightboxPhoto(state.gallery.photos[index].id);
}

function closeLightbox() {
  state.lightbox.open = false;
  $("lightboxModal").classList.add("hidden");
  $("lbImage").src = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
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

function highlightLightboxFace(faceId, active) {
  const idStr = String(faceId);
  const box = $("lbBoxesLayer").querySelector(`.face-box[data-face-id="${idStr}"]`);
  const card = $("lbFacesList").querySelector(`.lb-face-card[data-face-id="${idStr}"]`);
  if (box) box.classList.toggle("active", active);
  if (card) card.classList.toggle("active", active);
}

function focusLightboxFaceCard(faceId) {
  const idStr = String(faceId);
  $("lbBoxesLayer").querySelectorAll(".face-box.selected").forEach((el) => el.classList.remove("selected"));
  $("lbFacesList").querySelectorAll(".lb-face-card.selected").forEach((el) => el.classList.remove("selected"));

  const box = $("lbBoxesLayer").querySelector(`.face-box[data-face-id="${idStr}"]`);
  const card = $("lbFacesList").querySelector(`.lb-face-card[data-face-id="${idStr}"]`);
  if (box) box.classList.add("selected");
  if (card) {
    card.classList.add("selected");
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    const regInput = card.querySelector(`input[data-face-reg-input="${idStr}"]`);
    if (regInput) {
      regInput.focus();
      regInput.select();
    }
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
             data-face-id="${f.id}"
             title="${matched ? escapeHtml(f.person_name) : `Klik untuk mendaftarkan Wajah #${i + 1}`}"
             style="left:${(f.bbox_x * 100).toFixed(2)}%;top:${(f.bbox_y * 100).toFixed(2)}%;width:${(f.bbox_w * 100).toFixed(2)}%;height:${(f.bbox_h * 100).toFixed(2)}%;">
          <div class="face-box-label">${label}</div>
        </div>
      `;
    })
    .join("");

  layer.querySelectorAll(".face-box").forEach((boxEl) => {
    const fid = boxEl.dataset.faceId;
    boxEl.addEventListener("mouseenter", () => highlightLightboxFace(fid, true));
    boxEl.addEventListener("mouseleave", () => highlightLightboxFace(fid, false));
    boxEl.addEventListener("click", (e) => {
      e.stopPropagation();
      focusLightboxFaceCard(fid);
    });
  });
}

function renderLightboxFacesList() {
  const list = $("lbFacesList");
  const p = state.lightbox.photoDetail;
  if (!p || !p.faces.length) {
    list.innerHTML = `<div class="empty-inline">Tidak ada wajah terdeteksi pada foto ini.</div>`;
    return;
  }

  const personOptions =
    `<option value="">-- Pilih orang terdaftar --</option>` +
    state.people.map((pe) => `<option value="${pe.id}">${escapeHtml(pe.name)}</option>`).join("");

  list.innerHTML = p.faces
    .map((f, idx) => {
      const matched = f.matched_person_id != null;
      const simPct = Math.round((f.similarity || 0) * 100);
      const refCount = Number(f.person_ref_count ?? 0);
      const canAddRef = matched && refCount < 5;
      return `
        <div class="lb-face-card ${matched ? "matched" : ""}" data-face-id="${f.id}">
          <div class="lb-face-top">
            <img class="lb-face-thumb" src="/api/faces/${f.id}/crop" alt="Wajah #${idx + 1}" loading="lazy" />
            <div class="lb-face-info">
              <div class="lb-face-head">
                <span class="lb-face-name">${matched ? escapeHtml(f.person_name) : `Wajah #${idx + 1}`}</span>
                ${
                  matched
                    ? `<span class="lb-face-sim">${f.manual_person_id ? "Manual" : `${simPct}% cocok`}</span>`
                    : `<span class="lb-face-status-unknown">Belum dikenal</span>`
                }
              </div>
              ${
                matched
                  ? `
                    <div class="lb-face-actions">
                      ${
                        canAddRef
                          ? `<button type="button" class="btn btn-xs btn-secondary" data-face-addref="${f.id}" title="Tambahkan wajah ini sebagai foto bahan (${refCount}/5)">+ Jadikan Bahan</button>`
                          : ""
                      }
                      <button type="button" class="btn btn-xs btn-danger-outline" data-face-reject="${f.id}">Bukan Orang Ini</button>
                    </div>
                  `
                  : ""
              }
            </div>
          </div>
          ${
            !matched
              ? `
                <div class="lb-face-register-box">
                  <div class="lb-face-sublabel">Daftarkan langsung sebagai orang baru</div>
                  <div class="lb-face-actions">
                    <input type="text" class="text-input lb-register-input" data-face-reg-input="${f.id}" placeholder="Ketik nama orang..." />
                    <button type="button" class="btn btn-xs btn-primary" data-face-register="${f.id}">Daftarkan</button>
                  </div>
                </div>
                ${
                  state.people.length
                    ? `
                      <div class="lb-face-assign-box">
                        <div class="lb-face-sublabel">Atau tandai ke orang terdaftar</div>
                        <div class="lb-face-actions">
                          <select class="select-input" data-face-select="${f.id}">${personOptions}</select>
                          <button type="button" class="btn btn-xs btn-secondary" data-face-assign="${f.id}">Tandai</button>
                        </div>
                        <label class="lb-mini-check">
                          <input type="checkbox" data-face-asref="${f.id}" checked />
                          <span>Simpan juga sebagai foto bahan wajah</span>
                        </label>
                      </div>
                    `
                    : ""
                }
              `
              : ""
          }
        </div>
      `;
    })
    .join("");

  list.querySelectorAll(".lb-face-card").forEach((cardEl) => {
    const fid = cardEl.dataset.faceId;
    cardEl.addEventListener("mouseenter", () => highlightLightboxFace(fid, true));
    cardEl.addEventListener("mouseleave", () => highlightLightboxFace(fid, false));
  });

  list.querySelectorAll("button[data-face-register]").forEach((btn) => {
    const fid = btn.dataset.faceRegister;
    const input = list.querySelector(`input[data-face-reg-input="${fid}"]`);

    const submitRegister = async () => {
      const name = (input?.value || "").trim();
      if (!name) {
        toast("Ketik nama orang terlebih dahulu.", "error");
        input?.focus();
        return;
      }
      btn.disabled = true;
      const origText = btn.textContent;
      btn.textContent = "Menyimpan...";
      try {
        const res = await api(`/api/faces/${fid}/register`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name }),
        });
        state.lightbox.photoDetail = res.photo;
        await Promise.all([loadPeople(), loadGallery(), refreshStatus()]);
        renderLightboxBoxes();
        renderLightboxFacesList();
        const photoCnt = res.person?.photo_count ?? 1;
        toast(
          `"${res.person.name}" berhasil didaftarkan langsung! (${formatNumber(photoCnt)} foto cocok ditemukan)`,
          "success"
        );
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
        btn.textContent = origText;
      }
    };

    btn.addEventListener("click", submitRegister);
    input?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitRegister();
      }
    });
  });

  list.querySelectorAll("button[data-face-addref]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fid = btn.dataset.faceAddref;
      btn.disabled = true;
      try {
        const res = await api(`/api/faces/${fid}/add-reference`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({}),
        });
        state.lightbox.photoDetail = res.photo;
        await Promise.all([loadPeople(), loadGallery(), refreshStatus()]);
        renderLightboxBoxes();
        renderLightboxFacesList();
        toast(
          `Wajah ditambahkan ke foto bahan "${res.person.name}" (${res.person.ref_count}/5).`,
          "success"
        );
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
      }
    });
  });

  list.querySelectorAll("button[data-face-reject]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/faces/${btn.dataset.faceReject}/reject`, { method: "POST" });
        state.lightbox.photoDetail = res.photo;
        await Promise.all([loadPeople(), loadGallery(), refreshStatus()]);
        renderLightboxBoxes();
        renderLightboxFacesList();
        toast("Kecocokan ditolak. Foto ini tidak akan ikut tersortir ke orang tersebut.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });

  list.querySelectorAll("button[data-face-assign]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fid = btn.dataset.faceAssign;
      const sel = list.querySelector(`select[data-face-select="${fid}"]`);
      const asRefCb = list.querySelector(`input[data-face-asref="${fid}"]`);
      const pid = sel?.value ? Number(sel.value) : null;
      const addAsRef = Boolean(asRefCb?.checked);
      if (!pid) {
        toast("Pilih nama orang terlebih dahulu.", "error");
        return;
      }
      btn.disabled = true;
      try {
        const res = await api(`/api/faces/${fid}/assign`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ person_id: pid, add_as_reference: addAsRef }),
        });
        state.lightbox.photoDetail = res.photo;
        await Promise.all([loadPeople(), loadGallery(), refreshStatus()]);
        renderLightboxBoxes();
        renderLightboxFacesList();
        toast(
          res.reference_added
            ? "Wajah ditandai & disimpan sebagai foto bahan tambahan!"
            : "Wajah berhasil ditandai secara manual.",
          "success"
        );
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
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

  if (!state.sort.initialized) {
    state.sort.initialized = true;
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
          <img class="check-person-avatar" src="${avatarUrl(p.avatar_path)}" alt="" loading="lazy" />
          <div class="check-person-meta">
            <div class="check-person-name">${escapeHtml(p.name)}</div>
            <div class="check-person-cnt">${formatNumber(p.photo_count)} foto ditemukan</div>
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

    summary.textContent = `${formatNumber(data.total_files)} foto · ${formatNumber(data.total_folders)} subfolder`;

    if (!data.breakdown || !data.breakdown.length) {
      tree.innerHTML = `<div class="empty-inline">Belum ada foto yang cocok untuk orang yang dipilih.</div>`;
      return;
    }

    tree.innerHTML = data.breakdown
      .map(
        (b) => `
        <div class="tree-person">
          <div class="tree-person-head">
            <span class="folder-group-icon">${ICONS.folder}</span>
            <span>${escapeHtml(b.folder_name)}</span>
            <span class="badge-pill">${formatNumber(b.photo_count)} foto</span>
          </div>
          <div class="tree-subfolders">
            ${b.subfolders
              .map(
                (sf) => `
                <div class="tree-subfolder">
                  <span class="tree-subfolder-name">${ICONS.folderOpen}<span>${escapeHtml(sf.name)}</span></span>
                  <strong>${formatNumber(sf.count)} foto</strong>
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

function scheduleSortPoll(ms) {
  if (state.sort.pollTimer) {
    clearTimeout(state.sort.pollTimer);
    state.sort.pollTimer = null;
  }
  if (ms > 0) {
    state.sort.pollTimer = setTimeout(pollSortStatus, ms);
  }
}

async function pollSortStatus() {
  state.sort.pollTimer = null;
  try {
    const data = await api("/api/sort/status");
    applySortStatus(data.sort || { running: false, phase: "idle" }, true);
  } catch (err) {
    console.error("Sort status error:", err);
    if (state.sort.status?.running) {
      scheduleSortPoll(1000);
    }
  }
}

function applySortStatus(st, allowFinishNotice = true) {
  const prevRunning = Boolean(state.sort.status?.running);
  state.sort.status = st || { running: false, phase: "idle" };

  const banner = $("globalSortBanner");
  const card = $("sortProgressCard");
  const btnExec = $("btnExecuteSort");
  const bar = $("sortProgressBar");
  const bannerBar = $("sortBannerProgress");
  const resCard = $("sortResultCard");

  const isMove = st.mode === "move";
  const actionGerund = isMove ? "Memindahkan" : "Menyalin";
  const pct = st.total_files > 0
    ? Math.min(100, Math.round((st.processed_files / st.total_files) * 100))
    : 0;

  if (st.running) {
    banner.classList.remove("hidden");
    card.classList.remove("hidden");
    resCard.classList.add("hidden");
    btnExec.disabled = true;
    btnExec.textContent = st.total_files > 0
      ? `Sedang menyortir (${pct}%)...`
      : "Menyiapkan sortir...";

    const isPreparing = st.phase === "preparing" || st.total_files === 0;
    const titleText = isPreparing
      ? "Menyiapkan daftar foto..."
      : `${actionGerund} foto ke folder...`;

    $("sortBannerTitle").textContent = titleText;
    $("sortBannerFile").textContent = st.current_file || st.message || "";
    $("sortBannerCounts").textContent = st.total_files > 0
      ? `${formatNumber(st.processed_files)} / ${formatNumber(st.total_files)} (${pct}%)`
      : "...";
    bannerBar.classList.toggle("indeterminate", isPreparing);
    bannerBar.style.width = isPreparing ? "35%" : `${pct}%`;

    $("sortProgressSpinner").classList.remove("hidden");
    $("btnCancelSort").classList.remove("hidden");
    $("sortProgressPhase").textContent = titleText;
    $("sortProgressPct").textContent = isPreparing ? "..." : `${pct}%`;
    $("sortProgressFile").textContent = st.current_file
      ? `File aktif: ${st.current_file}`
      : (st.message || "Menyiapkan daftar foto...");
    bar.classList.toggle("indeterminate", isPreparing);
    bar.style.width = isPreparing ? "35%" : `${pct}%`;

    $("smProcessed").textContent = formatNumber(st.processed_files);
    $("smTotal").textContent = formatNumber(st.total_files);
    $("smCopiedLabel").textContent = isMove ? "Berhasil Dipindah" : "Berhasil Disalin";
    $("smCopied").textContent = formatNumber(st.copied_count);
    $("smSkipped").textContent = formatNumber(st.skipped_existing);

    const elapsedStr = formatDuration(st.elapsed_seconds, true);
    let etaSuffix = "";
    if (st.processed_files >= 3 && st.total_files > st.processed_files && (st.elapsed_seconds || 0) > 0.5) {
      const rate = st.processed_files / st.elapsed_seconds;
      const remainingSec = (st.total_files - st.processed_files) / rate;
      etaSuffix = ` · Sisa ~${formatDuration(remainingSec)}`;
    }
    $("smElapsed").textContent = `${elapsedStr}${etaSuffix}`;

    scheduleSortPoll(450);
    return;
  }

  // Not running
  scheduleSortPoll(0);
  banner.classList.add("hidden");
  bannerBar.classList.remove("indeterminate");
  bar.classList.remove("indeterminate");
  btnExec.disabled = false;
  btnExec.textContent = "Mulai Sortir & Buat Folder Sekarang";

  if (prevRunning && allowFinishNotice) {
    card.classList.add("hidden");
    if (st.destination_dir) {
      state.sort.lastDestDir = st.destination_dir;
    }

    if (st.phase === "done") {
      resCard.classList.remove("hidden", "cancelled");
      $("sortResultTitle").textContent = "Sorting Berhasil";
      const durText = st.elapsed_seconds ? ` (Waktu: ${formatDuration(st.elapsed_seconds, true)})` : "";
      $("sortResultText").textContent = `${st.message || "Sorting selesai."}${durText}`;
      $("btnOpenExportFolder").classList.toggle("hidden", !st.destination_dir);
      const doneWord = isMove ? "dipindahkan" : "disalin";
      toast(`Sorting selesai dalam ${formatDuration(st.elapsed_seconds, true)}! ${formatNumber(st.copied_count)} foto baru berhasil ${doneWord}.`, "success");
      loadSortHistory();
    } else if (st.phase === "cancelled") {
      resCard.classList.remove("hidden");
      resCard.classList.add("cancelled");
      $("sortResultTitle").textContent = "Sorting Dihentikan";
      const durText = st.elapsed_seconds ? ` (Berjalan: ${formatDuration(st.elapsed_seconds, true)})` : "";
      $("sortResultText").textContent = `${st.message || "Proses sortir dihentikan."}${durText}`;
      $("btnOpenExportFolder").classList.toggle("hidden", !st.destination_dir);
      toast("Proses sortir dihentikan.", "info");
      loadSortHistory();
    } else if (st.phase === "error") {
      toast(st.message || st.error || "Gagal melakukan sorting.", "error");
    }
  } else if (st.phase === "idle") {
    card.classList.add("hidden");
  }
}

async function cancelSortNow() {
  try {
    const res = await api("/api/sort/cancel", { method: "POST" });
    if (res.sort) applySortStatus(res.sort, true);
    toast("Menghentikan proses sortir...", "info");
  } catch (err) {
    toast(err.message, "error");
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

  // Immediate optimistic UI feedback before fetch even returns
  const btn = $("btnExecuteSort");
  btn.disabled = true;
  btn.textContent = "Menyiapkan sortir...";
  $("sortResultCard").classList.add("hidden");
  const card = $("sortProgressCard");
  card.classList.remove("hidden");
  $("sortProgressPhase").textContent = "Menyiapkan daftar foto...";
  $("sortProgressPct").textContent = "...";
  $("sortProgressFile").textContent = "Menghubungkan ke folder tujuan...";
  $("sortProgressBar").classList.add("indeterminate");
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });

  try {
    const res = await api("/api/sort/start", {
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
    state.sort.lastDestDir = destDir;
    applySortStatus(res.sort, true);
  } catch (err) {
    card.classList.add("hidden");
    $("sortProgressBar").classList.remove("indeterminate");
    btn.disabled = false;
    btn.textContent = "Mulai Sortir & Buat Folder Sekarang";
    toast(err.message, "error");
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
            <div class="muted">${formatNumber(h.total_files)} foto &middot; ${formatNumber(h.total_folders)} folder &middot; ${escapeHtml(h.mode.toUpperCase())} &middot; ${escapeHtml(h.created_at)}</div>
            <div class="history-path">${escapeHtml(h.destination_dir)}</div>
          </div>
          <button type="button" class="btn btn-xs btn-secondary" data-open-hist="${escapeHtml(h.destination_dir)}">Buka</button>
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

function formatUptime(sec) {
  const s = Math.max(0, Math.floor(Number(sec || 0)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}j ${m}m ${r}d`;
  if (m > 0) return `${m}m ${r}d`;
  return `${r}d`;
}

function updateServerStatusUI() {
  const sv = state.server || {};
  const dot = $("serverStatusDot");
  const pill = $("serverStatusPill");
  const sub = $("serverStatusSub");
  if (!dot || !pill || !sub) return;

  dot.classList.remove("ready", "loading", "error");
  pill.classList.remove("success", "warning", "danger");

  if (state.restarting) {
    dot.classList.add("loading");
    pill.classList.add("warning");
    pill.textContent = "Restarting...";
    sub.textContent = "Server sedang dimulai ulang, menunggu kembali online...";
  } else if (sv.online) {
    dot.classList.add("ready");
    pill.classList.add("success");
    pill.textContent = "Online";
    sub.textContent = sv.started_at
      ? `Aktif sejak ${sv.started_at} · Python ${sv.python_version || ""}`
      : "Terhubung ke server lokal";
  } else {
    dot.classList.add("error");
    pill.classList.add("danger");
    pill.textContent = "Offline";
    sub.textContent = "Server lokal tidak merespons. Jalankan start.bat untuk menyalakan kembali.";
  }

  $("srvUrl").textContent = sv.url ? sv.url.replace(/^https?:\/\//, "") : "127.0.0.1:8000";
  $("srvPid").textContent = sv.pid ? `#${sv.pid}` : "-";
  $("srvUptime").textContent = sv.online ? formatUptime(sv.uptime_seconds) : "-";
  $("srvDbSize").textContent = sv.db_size_mb != null ? `${sv.db_size_mb} MB` : "-";
  $("srvModelsSize").textContent = sv.models_size_mb != null ? `${sv.models_size_mb} MB` : "-";

  updateLanGuideUI(sv);
}

function updateLanGuideUI(sv) {
  const pill = $("lanStatusPill");
  const chk = $("chkAllowLanAccess");
  const notice = $("lanRestartNotice");
  const urlEl = $("lanPrimaryUrl");
  const extraEl = $("lanExtraIps");
  const fwEl = $("lanFirewallCmd");
  if (!pill || !urlEl) return;

  const allowSetting = Boolean(sv.allow_lan_access);
  const lanActive = Boolean(sv.lan_active);
  const needsRestart = Boolean(sv.lan_needs_restart);

  if (chk && document.activeElement !== chk) {
    chk.checked = allowSetting;
  }

  pill.classList.remove("success", "warning", "neutral");
  if (needsRestart) {
    pill.classList.add("warning");
    pill.textContent = "Perlu Restart Server";
  } else if (lanActive) {
    pill.classList.add("success");
    pill.textContent = "Aktif di Wi-Fi / LAN";
  } else {
    pill.classList.add("neutral");
    pill.textContent = "Hanya Laptop Ini";
  }

  if (notice) notice.classList.toggle("hidden", !needsRestart);

  const urls = Array.isArray(sv.lan_urls) ? sv.lan_urls : [];
  if (urls.length > 0) {
    urlEl.textContent = urls[0];
    $("btnCopyLanUrl").disabled = false;
    if (extraEl) {
      if (urls.length > 1) {
        extraEl.textContent = `Alamat IP lain terdeteksi: ${urls.slice(1).join(" · ")}`;
        extraEl.classList.remove("hidden");
      } else {
        extraEl.classList.add("hidden");
      }
    }
  } else {
    urlEl.textContent = "Belum terdeteksi IP Wi-Fi/LAN (cek koneksi jaringan)";
    $("btnCopyLanUrl").disabled = true;
    extraEl?.classList.add("hidden");
  }

  if (fwEl && sv.firewall_command) {
    fwEl.textContent = sv.firewall_command;
  }
}

async function copyTextToClipboard(text, successMsg) {
  if (!text) return;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    toast(successMsg || "Berhasil disalin ke clipboard.", "success");
  } catch (err) {
    toast("Gagal menyalin teks. Silakan blok lalu tekan Ctrl+C.", "error");
  }
}

async function refreshServerStatusOnly() {
  try {
    const data = await api("/api/system/server");
    state.server = data.server || { online: true };
    updateServerStatusUI();
    return true;
  } catch (_) {
    state.server = { ...state.server, online: false };
    updateServerStatusUI();
    return false;
  }
}

async function restartServerNow() {
  if (!confirm("Restart server lokal FindFace sekarang? Koneksi akan terputus sebentar (~3–5 detik) lalu tersambung otomatis.")) {
    return;
  }
  const btn = $("btnServerRestart");
  const prevPid = state.server?.pid;
  btn.disabled = true;
  state.restarting = true;
  updateServerStatusUI();

  try {
    await api("/api/system/restart", { method: "POST" });
    toast("Server sedang di-restart. Menunggu kembali online...", "info");
  } catch (err) {
    state.restarting = false;
    btn.disabled = false;
    updateServerStatusUI();
    toast(err.message, "error");
    return;
  }

  // Wait briefly then poll until the restarted server responds (up to 30 seconds)
  let attempts = 0;
  const maxAttempts = 30;
  const checkBackOnline = async () => {
    attempts++;
    try {
      const data = await api("/api/system/server");
      const newSv = data.server;
      if (newSv && newSv.online && (!prevPid || newSv.pid !== prevPid || attempts >= 4)) {
        state.restarting = false;
        state.server = newSv;
        btn.disabled = false;
        updateServerStatusUI();
        toast("Server berhasil di-restart dan kembali online!", "success");
        await Promise.all([refreshStatus(), loadModelSettings(), loadPeople(), loadFolders()]);
        return;
      }
    } catch (_) {
      // Expected while server is restarting
    }
    if (attempts < maxAttempts) {
      setTimeout(checkBackOnline, 1000);
    } else {
      state.restarting = false;
      state.server = { ...state.server, online: false };
      btn.disabled = false;
      updateServerStatusUI();
      toast("Server belum merespons setelah restart. Jalankan start.bat jika jendela terminal tertutup.", "error");
    }
  };

  setTimeout(checkBackOnline, 1600);
}

async function shutdownServerNow() {
  if (!confirm("Matikan server lokal FindFace? Untuk menyalakan kembali nanti, jalankan file start.bat.")) {
    return;
  }
  try {
    await api("/api/system/shutdown", { method: "POST" });
    state.server = { ...state.server, online: false };
    updateServerStatusUI();
    const dot = $("modelStatusDot");
    const desc = $("modelStatusDesc");
    if (dot && desc) {
      dot.classList.remove("ready", "loading", "error");
      dot.classList.add("error");
      desc.textContent = "Server Dimatikan";
    }
    toast("Server lokal telah dimatikan.", "info");
  } catch (err) {
    toast(err.message, "error");
  }
}

// --- Settings & Multi-Model Management ---

async function loadModelSettings() {
  try {
    const [data] = await Promise.all([
      api("/api/settings/models"),
      refreshServerStatusOnly(),
    ]);
    state.modelSettings.profiles = data.profiles || [];
    state.modelSettings.autoScanOnStartup = Boolean(data.auto_scan_on_startup);
    if (data.status) {
      state.models = data.status;
      updateModelStatusUI();
    }
    const chkStartup = $("chkAutoScanStartup");
    if (chkStartup) chkStartup.checked = state.modelSettings.autoScanOnStartup;
    renderModelProfilesGrid();
    updateSettingsLiveUI();
  } catch (err) {
    console.error("Load model settings error:", err);
  }
}

function updateSettingsLiveUI() {
  const m = state.models || {};
  const swCard = $("modelSwitchCard");
  if (swCard) {
    swCard.classList.toggle("hidden", !m.switching);
    if (m.switching) {
      const pct = Number(m.download_progress || 0);
      $("modelSwitchPct").textContent = pct > 0 ? `${pct}%` : "...";
      $("modelSwitchMsg").textContent = m.message || "Memuat model AI...";
      const bar = $("modelSwitchBar");
      bar.classList.toggle("indeterminate", pct === 0);
      bar.style.width = pct > 0 ? `${pct}%` : "35%";
    }
  }

  const rescanBanner = $("modelRescanBanner");
  if (rescanBanner) {
    const showRescan = Boolean(m.needs_rescan && !m.switching && !state.scan.running);
    rescanBanner.classList.toggle("hidden", !showRescan);
    if (showRescan) {
      const activeName = m.profile_name || m.profile_id || "-";
      const idxProf = state.modelSettings.profiles.find((p) => p.id === m.indexed_profile_id);
      const indexedName = idxProf ? idxProf.name : (m.indexed_profile_id || "-");
      $("modelRescanText").textContent =
        `Engine aktif (${activeName}) berbeda dengan engine yang memindai galeri saat ini (${indexedName}). ` +
        `Jalankan Pindai Ulang sekali agar seluruh foto memakai vektor wajah dari ${activeName}.`;
    }
  }

  const sysActive = $("sysActiveModel");
  const sysIndexed = $("sysIndexedModel");
  const sysThreads = $("sysCpuThreads");
  if (sysActive) sysActive.textContent = m.profile_name || m.backend || "-";
  if (sysIndexed) {
    const idxProf = state.modelSettings.profiles.find((p) => p.id === m.indexed_profile_id);
    sysIndexed.textContent = idxProf ? idxProf.name : (m.indexed_profile_id || "-");
  }
  if (sysThreads) sysThreads.textContent = m.cpu_threads ? `${m.cpu_threads} thread` : "-";
}

function renderModelProfilesGrid() {
  const grid = $("modelProfilesGrid");
  if (!grid) return;
  const profiles = state.modelSettings.profiles || [];
  const isBusy = Boolean(state.models.switching || state.scan.running);

  grid.innerHTML = profiles
    .map((p) => {
      const isActive = p.active;
      const isRec = p.id === "buffalo_l";
      return `
        <div class="model-card ${isActive ? "active" : ""}">
          <div class="model-card-head">
            <div class="model-card-title">${escapeHtml(p.name)}</div>
            <div class="model-card-badges">
              ${isActive ? `<span class="badge-pill success">Aktif</span>` : ""}
              ${p.indexed && !isActive ? `<span class="badge-pill neutral">Indeks Saat Ini</span>` : ""}
              <span class="badge-pill ${isRec ? "" : "neutral"}">${escapeHtml(p.badge)}</span>
            </div>
          </div>
          <p class="model-card-desc">${escapeHtml(p.description)}</p>
          <div class="model-specs">
            <div class="model-spec-row">
              <span class="model-spec-lbl">Detektor</span>
              <span class="model-spec-val">${escapeHtml(p.detector_label)}</span>
            </div>
            <div class="model-spec-row">
              <span class="model-spec-lbl">Pengenal (${p.embedding_dim}D)</span>
              <span class="model-spec-val">${escapeHtml(p.recognizer_label)}</span>
            </div>
            <div class="model-spec-row">
              <span class="model-spec-lbl">Kecepatan CPU</span>
              <span class="model-spec-val">${escapeHtml(p.speed_label)}</span>
            </div>
            <div class="model-spec-row">
              <span class="model-spec-lbl">Akurasi</span>
              <span class="model-spec-val">${escapeHtml(p.accuracy_label)}</span>
            </div>
          </div>
          <div class="model-card-foot">
            <span class="model-local-status ${p.downloaded ? "ready" : ""}">
              ${p.downloaded ? "Siap Offline (Terunduh)" : `Unduh sekali (~${p.download_size_mb} MB)`}
            </span>
            <button type="button"
                    class="btn btn-sm ${isActive ? "btn-secondary" : isRec ? "btn-primary" : "btn-secondary"}"
                    data-switch-model="${escapeHtml(p.id)}"
                    ${isActive || isBusy ? "disabled" : ""}>
              ${isActive ? "Sedang Aktif" : state.models.switching ? "Memproses..." : "Aktifkan Model"}
            </button>
          </div>
        </div>
      `;
    })
    .join("");

  grid.querySelectorAll("button[data-switch-model]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const pid = btn.dataset.switchModel;
      const prof = profiles.find((x) => x.id === pid);
      const autoRescan = Boolean($("chkAutoRescanOnSwitch")?.checked);
      if (!prof) return;
      if (!prof.downloaded) {
        if (!confirm(`Unduh dan aktifkan "${prof.name}" (~${prof.download_size_mb} MB, hanya diunduh sekali lalu 100% offline)?`)) {
          return;
        }
      }
      try {
        const res = await api("/api/settings/model", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ profile_id: pid, auto_rescan: autoRescan }),
        });
        state.models = res.status || { switching: true, ready: false };
        updateModelStatusUI();
        renderModelProfilesGrid();
        updateSettingsLiveUI();
        schedulePoll(600);
        toast(`Memuat engine ${prof.name}...`, "info");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });
}

// --- Event Listeners & Init ---

function bindEvents() {
  // Mobile drawer
  $("btnOpenSidebar")?.addEventListener("click", () => setSidebarOpen(true));
  $("btnCloseSidebar")?.addEventListener("click", () => setSidebarOpen(false));
  $("sidebarScrim")?.addEventListener("click", () => setSidebarOpen(false));

  // Sidebar navigation
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
  $("modelStatusBox")?.addEventListener("click", () => switchView("settings"));

  // Settings view events
  $("chkAutoScanStartup")?.addEventListener("change", async (e) => {
    const enabled = Boolean(e.target.checked);
    try {
      await api("/api/settings/preferences", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_scan_on_startup: enabled }),
      });
      state.modelSettings.autoScanOnStartup = enabled;
      toast(
        enabled
          ? "Pindai otomatis saat server menyala diaktifkan."
          : "Pindai otomatis saat server menyala dinonaktifkan.",
        "success"
      );
    } catch (err) {
      toast(err.message, "error");
      e.target.checked = !enabled;
    }
  });

  $("btnSettingsRescanNow")?.addEventListener("click", async () => {
    if (!state.folders.length) {
      switchView("scan");
      toast("Belum ada folder sumber yang terdaftar.", "info");
      return;
    }
    if (!confirm("Pindai ulang semua folder dengan engine AI baru? Foto asli tidak akan diubah, hanya indeks wajah di database yang diperbarui.")) {
      return;
    }
    switchView("scan");
    await startScan(null, true);
  });

  // Server control actions
  $("btnServerRefresh")?.addEventListener("click", async () => {
    const ok = await refreshServerStatusOnly();
    toast(ok ? "Server lokal online & sehat." : "Server lokal tidak merespons.", ok ? "success" : "error");
  });
  $("btnServerRestart")?.addEventListener("click", restartServerNow);
  $("btnServerShutdown")?.addEventListener("click", shutdownServerNow);
  $("btnDbOptimize")?.addEventListener("click", async () => {
    const btn = $("btnDbOptimize");
    btn.disabled = true;
    const orig = btn.textContent;
    btn.textContent = "Mengoptimasi...";
    try {
      const res = await api("/api/system/optimize", { method: "POST" });
      if (res.server) {
        state.server = res.server;
        updateServerStatusUI();
      }
      const r = res.result || {};
      const removed = (r.removed_thumbs || 0) + (r.removed_faces || 0) + (r.removed_previews || 0);
      toast(
        `Optimasi selesai! ${formatNumber(removed)} file cache yatim dihapus (${r.freed_cache_mb || 0} MB), DB kini ${r.db_after_mb} MB.`,
        "success"
      );
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = orig;
    }
  });

  $("btnDbBackup")?.addEventListener("click", () => {
    toast("Menyiapkan unduhan backup (.zip)...", "info");
    window.location.href = "/api/system/backup";
  });

  document.querySelectorAll("button[data-open-appdir]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api(`/api/system/open-app-dir?target=${encodeURIComponent(btn.dataset.openAppdir)}`, {
          method: "POST",
        });
      } catch (err) {
        toast(err.message, "error");
      }
    });
  });

  // LAN / Wi-Fi Sharing toggle & copy buttons
  $("chkAllowLanAccess")?.addEventListener("change", async (e) => {
    const enabled = Boolean(e.target.checked);
    try {
      const res = await api("/api/settings/preferences", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ allow_lan_access: enabled }),
      });
      if (res.server) {
        state.server = res.server;
        updateServerStatusUI();
      }
      toast(
        enabled
          ? "Mode akses Wi-Fi / LAN diaktifkan. Klik Restart Server agar berlaku."
          : "Mode akses dibatasi ke laptop ini saja. Klik Restart Server agar berlaku.",
        "info"
      );
    } catch (err) {
      e.target.checked = !enabled;
      toast(err.message, "error");
    }
  });

  $("btnLanRestartNow")?.addEventListener("click", restartServerNow);
  $("btnCopyLanUrl")?.addEventListener("click", () => {
    const urls = state.server?.lan_urls || [];
    if (urls.length) {
      copyTextToClipboard(urls[0], `Link ${urls[0]} disalin! Kirim ke teman Anda.`);
    }
  });
  $("btnCopyFirewallCmd")?.addEventListener("click", () => {
    const cmd = state.server?.firewall_command || $("lanFirewallCmd")?.textContent || "";
    if (cmd) {
      copyTextToClipboard(cmd, "Perintah PowerShell Windows Firewall disalin ke clipboard.");
    }
  });

  // Topbar actions
  $("btnTopRefresh").addEventListener("click", async () => {
    const btn = $("btnTopRefresh");
    btn.disabled = true;
    try {
      await Promise.all([refreshStatus(), loadPeople(), loadFolders()]);
      if (state.view === "gallery") await loadGallery();
      else if (state.view === "sort") {
        await Promise.all([loadSortPreview(), loadSortHistory()]);
      } else if (state.view === "curation") {
        await window.CurationApp?.reload();
      } else if (state.view === "settings") {
        await loadModelSettings();
      }
      toast("Data aplikasi berhasil diperbarui.", "success");
    } catch (err) {
      toast(err.message || "Gagal memuat ulang data.", "error");
    } finally {
      btn.disabled = false;
    }
  });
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
  const searchInput = $("globalSearchInput");
  searchInput.addEventListener("input", (e) => {
    const v = e.target.value;
    $("btnClearSearch").classList.toggle("hidden", !v);
    $("searchKbdHint")?.classList.toggle("hidden", Boolean(v));
    clearTimeout(searchTimer);
    if (state.view === "curation") {
      searchTimer = setTimeout(() => {
        window.CurationApp?.setSearch(v);
      }, 240);
      return;
    }
    state.gallery.search = v;
    state.gallery.page = 1;
    searchTimer = setTimeout(() => {
      if (state.view !== "gallery") switchView("gallery");
      else loadGallery();
    }, 240);
  });

  $("btnClearSearch").addEventListener("click", () => {
    searchInput.value = "";
    $("btnClearSearch").classList.add("hidden");
    $("searchKbdHint")?.classList.remove("hidden");
    if (state.view === "curation") {
      window.CurationApp?.setSearch("");
      return;
    }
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
        `Akurasi diatur ke ${Math.round(th * 100)}%. ${formatNumber(res.rematch.matched_faces)} wajah cocok ditemukan.`,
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

  $("filterMatchStatus").addEventListener("change", (e) => {
    state.gallery.matchFilter = e.target.value || "all";
    state.gallery.page = 1;
    loadGallery();
  });

  // People strip scroll arrows
  $("btnPeopleScrollLeft")?.addEventListener("click", () => {
    const strip = $("galleryPeopleStrip");
    if (strip) strip.scrollBy({ left: -340, behavior: "smooth" });
  });
  $("btnPeopleScrollRight")?.addEventListener("click", () => {
    const strip = $("galleryPeopleStrip");
    if (strip) strip.scrollBy({ left: 340, behavior: "smooth" });
  });

  // Page size selector (50 / 100 / 200 / Tampilkan semua)
  document.querySelectorAll("#pageSizeToggle .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const raw = btn.dataset.size;
      const nextSize = raw === "all" ? "all" : Number(raw);
      if (state.gallery.pageSize === nextSize) return;
      document.querySelectorAll("#pageSizeToggle .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.gallery.pageSize = nextSize;
      state.gallery.page = 1;
      loadGallery();
    });
  });

  // Top pagination buttons
  const scrollTopAfterPage = () => {
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
  };

  $("btnPrevPage").addEventListener("click", () => {
    if (state.gallery.page > 1) {
      state.gallery.page--;
      loadGallery();
      scrollTopAfterPage();
    }
  });

  $("btnNextPage").addEventListener("click", () => {
    if (state.gallery.page < state.gallery.totalPages) {
      state.gallery.page++;
      loadGallery();
      scrollTopAfterPage();
    }
  });

  // Direct page jump input
  const jumpInput = $("pageJumpInput");
  const commitPageJump = () => {
    if (!jumpInput) return;
    let target = parseInt(jumpInput.value, 10);
    if (Number.isNaN(target)) {
      jumpInput.value = String(state.gallery.page);
      return;
    }
    target = Math.max(1, Math.min(state.gallery.totalPages, target));
    jumpInput.value = String(target);
    if (target !== state.gallery.page) {
      state.gallery.page = target;
      loadGallery();
      scrollTopAfterPage();
    }
  };
  jumpInput?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      commitPageJump();
      jumpInput.blur();
    }
  });
  jumpInput?.addEventListener("blur", commitPageJump);

  // Event delegation on gallery container (works seamlessly with progressive chunked rendering)
  const galleryContainer = $("galleryContainer");
  galleryContainer.addEventListener("click", (e) => {
    const copyBtn = e.target.closest(".photo-card-copy-btn");
    if (copyBtn) {
      e.stopPropagation();
      const p = state.gallery.photos[Number(copyBtn.dataset.copyPhotoIndex)];
      if (p) {
        copyImageToClipboard(`/api/photos/${p.id}/image`, p.filename, p.file_path, copyBtn);
      }
      return;
    }
    const card = e.target.closest(".photo-card");
    if (card) {
      openLightbox(Number(card.dataset.photoIndex));
    }
  });
  galleryContainer.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      const card = e.target.closest(".photo-card");
      if (card) {
        e.preventDefault();
        openLightbox(Number(card.dataset.photoIndex));
      }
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
      toast(`Pencocokan ulang selesai! ${formatNumber(res.rematch.matched_faces)} wajah cocok.`, "success");
      await Promise.all([loadPeople(), loadFolders(), refreshStatus()]);
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Sort view
  $("btnSortSelectAll").addEventListener("click", () => {
    state.sort.initialized = true;
    state.people.forEach((p) => state.sort.selectedPersonIds.add(p.id));
    renderSortChecklist();
    loadSortPreview();
  });

  $("btnSortSelectNone").addEventListener("click", () => {
    state.sort.initialized = true;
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
  $("btnCancelSort").addEventListener("click", cancelSortNow);
  $("btnBannerCancelSort").addEventListener("click", cancelSortNow);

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
  dz.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fi.click();
    }
  });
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
  $("btnLbCopyImage")?.addEventListener("click", () => {
    const p = state.lightbox.photoDetail;
    if (!p) return;
    copyImageToClipboard(`/api/photos/${p.id}/image`, p.filename, p.file_path, $("btnLbCopyImage"));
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
    if (window.CurationApp?.onKeyDown(e)) return;

    const tag = (document.activeElement?.tagName || "").toUpperCase();
    const isEditing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    if (e.key === "/" && !isEditing && !state.lightbox.open && !cropper.open && $("personModal").classList.contains("hidden")) {
      e.preventDefault();
      searchInput.focus();
      return;
    }

    if (cropper.open) {
      if (e.key === "Escape") closeCropper();
      return;
    }
    if (!$("personModal").classList.contains("hidden")) {
      if (e.key === "Escape") {
        clearPendingFiles();
        $("personModal").classList.add("hidden");
      }
      return;
    }
    if (!state.lightbox.open) return;
    if (e.key === "Escape") {
      closeLightbox();
      return;
    }
    if (isEditing) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
      const selText = window.getSelection ? String(window.getSelection()) : "";
      if (!selText && state.lightbox.photoDetail) {
        e.preventDefault();
        const p = state.lightbox.photoDetail;
        copyImageToClipboard(`/api/photos/${p.id}/image`, p.filename, p.file_path, $("btnLbCopyImage"));
        return;
      }
    }
    if (e.key === "ArrowLeft" && state.lightbox.currentIndex > 0) {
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
  window.CurationApp?.init();
  await Promise.all([loadGallery(), loadPeople(), loadFolders(), refreshStatus()]);
}

window.openPersonModal = openPersonModal;
window.switchView = switchView;

document.addEventListener("DOMContentLoaded", initApp);
