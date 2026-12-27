/* FindFace Lokal — Media Quality Curation (Photo & Video) Module */

(() => {
  const curState = {
    initialized: false,
    subTab: "review", // "review" | "sort"
    status: "flagged", // "flagged" | "unusable" | "review" | "good" | "manual" | "all"
    mediaType: "all", // "all" | "photo" | "video"
    issue: "all",
    sourceFolderId: "",
    parentFolder: "",
    search: "",
    sortBy: "worst_score",
    page: 1,
    pageSize: 100,
    total: 0,
    totalBytes: 0,
    totalPages: 1,
    items: [],
    parentFolders: [],
    stats: {},
    settings: null,
    selectedIds: new Set(),
    selectedSizeMap: new Map(), // id -> file_size (best-effort estimate for items loaded)
    lastClickedIndex: -1,
    analyze: { running: false, phase: "idle" },
    sort: { running: false, phase: "idle", lastDestDir: "" },
    lightbox: {
      open: false,
      currentIndex: -1,
      itemDetail: null,
    },
    pendingDeleteIds: [],
  };

  const ISSUE_SHORT_LABELS = {
    blur: "Blur",
    dark: "Gelap",
    overexposed: "Silau",
    low_contrast: "Polos",
    low_res: "Res. Kecil",
    corrupt: "Rusak",
    duplicate: "Duplikat",
  };

  function formatBytes(bytes) {
    const b = Number(bytes || 0);
    if (b <= 0) return "0 B";
    if (b < 1024) return `${b} B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(1).replace(".", ",")} KB`;
    if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
    return `${(b / (1024 * 1024 * 1024)).toFixed(2).replace(".", ",")} GB`;
  }

  function formatVideoTime(sec) {
    const s = Math.max(0, Math.floor(Number(sec || 0)));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${h}:${pad(m)}:${pad(rem)}` : `${m}:${pad(rem)}`;
  }

  function statusMeta(effStatus, manualStatus) {
    if (effStatus === "unusable") {
      return {
        label: manualStatus === "reject" ? "Tidak Layak (Manual)" : "Tidak Layak",
        shortLabel: "Tidak Layak",
        cls: "status-unusable",
      };
    }
    if (effStatus === "review") {
      return {
        label: "Perlu Tinjau",
        shortLabel: "Tinjau",
        cls: "status-review",
      };
    }
    return {
      label: manualStatus === "keep" ? "Layak (Manual)" : "Layak",
      shortLabel: "Layak",
      cls: "status-good",
    };
  }

  // --- Telemetry & Banner Updates ---

  function updateCurationStatsUI(stats) {
    if (!stats) return;
    curState.stats = stats;
    const totalEl = $("curStatTotal");
    if (!totalEl) return;

    totalEl.textContent = formatNumber(stats.total_items || 0);
    $("curStatMediaSub").textContent = `${formatNumber(stats.photo_count || 0)} foto · ${formatNumber(stats.video_count || 0)} video`;

    $("curStatUnusable").textContent = formatNumber(stats.unusable_count || 0);
    $("curStatUnusableSize").textContent = `Potensi hemat ${formatBytes(stats.unusable_bytes || 0)}`;

    $("curStatReview").textContent = formatNumber(stats.review_count || 0);
    $("curStatReviewSize").textContent = `${formatNumber(stats.dup_group_count || 0)} grup duplikat · ${formatBytes(stats.review_bytes || 0)}`;

    $("curStatSaved").textContent = formatBytes(stats.saved_bytes || 0);

    if (stats.last_export_dir && !$("curSortDestDir").value) {
      $("curSortDestDir").value = stats.last_export_dir;
    }

    const flagged = Number(stats.unusable_count || 0) + Number(stats.review_count || 0);
    const navBadge = $("navBadgeCuration");
    if (navBadge) navBadge.textContent = formatNumber(flagged);
  }

  function updateGlobalCurationBanner() {
    const banner = $("globalCurationBanner");
    if (!banner) return;

    const an = curState.analyze || {};
    const cs = curState.sort || {};

    if (an.running) {
      banner.classList.remove("hidden");
      const pct = an.total_files > 0 ? Math.min(100, Math.round((an.processed_files / an.total_files) * 100)) : 8;
      $("curationBannerTitle").textContent = an.message || "Menganalisis kualitas foto & video...";
      $("curationBannerFile").textContent = an.current_file || "";
      $("curationBannerCounts").textContent =
        an.phase === "clustering"
          ? "Deteksi duplikat..."
          : `${formatNumber(an.processed_files || 0)} / ${formatNumber(an.total_files || 0)} (${pct}%)`;
      $("curationBannerProgress").style.width = `${an.phase === "clustering" ? 96 : pct}%`;
      $("btnCurAnalyze").disabled = true;
      $("btnCurReanalyze").disabled = true;
    } else if (cs.running) {
      banner.classList.remove("hidden");
      const pct = cs.total_files > 0 ? Math.min(100, Math.round((cs.processed_files / cs.total_files) * 100)) : 8;
      $("curationBannerTitle").textContent = cs.message || "Menyortir file hasil kurasi...";
      $("curationBannerFile").textContent = cs.current_file || "";
      $("curationBannerCounts").textContent = `${formatNumber(cs.processed_files || 0)} / ${formatNumber(cs.total_files || 0)} (${pct}%)`;
      $("curationBannerProgress").style.width = `${pct}%`;
    } else {
      banner.classList.add("hidden");
      if ($("btnCurAnalyze")) $("btnCurAnalyze").disabled = false;
      if ($("btnCurReanalyze")) $("btnCurReanalyze").disabled = false;
    }

    // Update sort progress card inside Sort sub-tab
    const sortCard = $("curSortProgressCard");
    if (sortCard) {
      if (cs.running) {
        sortCard.classList.remove("hidden");
        const pct = cs.total_files > 0 ? Math.min(100, Math.round((cs.processed_files / cs.total_files) * 100)) : 5;
        $("curSortProgressPhase").textContent = cs.message || "Menyortir file kurasi...";
        $("curSortProgressPct").textContent = `${pct}%`;
        $("curSortProgressFile").textContent = cs.current_file || "Menyiapkan...";
        $("curSortProgressBar").style.width = `${pct}%`;
        $("btnExecuteCurSort").disabled = true;
      } else {
        sortCard.classList.add("hidden");
        if ($("btnExecuteCurSort")) $("btnExecuteCurSort").disabled = false;
      }
    }
  }

  async function onStatusUpdate(data) {
    const prevAnRunning = Boolean(curState.analyze?.running);
    const prevSortRunning = Boolean(curState.sort?.running);

    if (data.curation_analyze) curState.analyze = data.curation_analyze;
    if (data.curation_sort) curState.sort = data.curation_sort;

    updateGlobalCurationBanner();

    if (prevAnRunning && !curState.analyze.running) {
      if (curState.analyze.phase === "done") {
        toast(curState.analyze.message || "Analisis kualitas selesai!", "success");
      } else if (curState.analyze.phase === "error") {
        toast(curState.analyze.message || "Analisis kualitas gagal.", "error");
      }
      if (state.view === "curation") {
        await reload();
      }
    }

    if (prevSortRunning && !curState.sort.running) {
      const resCard = $("curSortResultCard");
      if (curState.sort.phase === "done" || curState.sort.phase === "cancelled") {
        toast(curState.sort.message || "Sortir kurasi selesai!", curState.sort.phase === "done" ? "success" : "info");
        if (resCard) {
          resCard.classList.remove("hidden");
          $("curSortResultTitle").textContent =
            curState.sort.phase === "done" ? "Sortir Kurasi Berhasil" : "Sortir Kurasi Dihentikan";
          $("curSortResultText").textContent = curState.sort.message || "";
          curState.sort.lastDestDir = curState.sort.destination_dir || $("curSortDestDir").value.trim();
        }
        curState.selectedIds.clear();
        curState.selectedSizeMap.clear();
        updateSelectionBarUI();
        if (state.view === "curation") {
          await reload();
        }
      } else if (curState.sort.phase === "error") {
        toast(curState.sort.message || "Sortir kurasi gagal.", "error");
      }
    }
  }

  // --- Settings & Presets ---

  async function loadQualitySettings() {
    try {
      const data = await api("/api/curation/settings");
      curState.settings = data;
      applySettingsToControls(data);
    } catch (err) {
      console.error("Failed loading quality settings:", err);
    }
  }

  function applySettingsToControls(data) {
    if (!data) return;
    document.querySelectorAll("#curPresetToggle .seg-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.preset === data.preset);
    });
    const th = data.thresholds || {};
    const bindVal = (id, lblId, val, suffix = "") => {
      const el = $(id);
      if (el && val != null) {
        el.value = val;
        if ($(lblId)) $(lblId).textContent = `${val}${suffix}`;
      }
    };
    bindVal("thBlurUnusable", "lblThBlurUnusable", Math.round(th.blur_unusable ?? 45));
    bindVal("thDarkUnusable", "lblThDarkUnusable", Math.round(th.dark_unusable ?? 34));
    bindVal("thBrightUnusable", "lblThBrightUnusable", Math.round(th.bright_unusable ?? 228));
    bindVal("thContrastUnusable", "lblThContrastUnusable", Math.round(th.contrast_unusable ?? 16));
    bindVal("thDupHamming", "lblThDupHamming", Math.round(th.dup_hamming_review ?? 7));
    bindVal("thMinShortSide", "lblThMinShortSide", Math.round(th.min_short_side ?? 320), " px");
  }

  async function applyPreset(presetId) {
    try {
      const res = await api("/api/curation/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset: presetId, thresholds: null }),
      });
      curState.settings = res.settings;
      applySettingsToControls(res.settings);
      updateCurationStatsUI(res.stats);
      const label = presetId === "loose" ? "Longgar" : presetId === "strict" ? "Ketat" : "Seimbang";
      toast(`Sensitivitas diatur ke ${label}. ${formatNumber(res.recalc?.evaluated || 0)} media diklasifikasi ulang instan.`, "success");
      await loadCurationItems();
      if (curState.subTab === "sort") await loadCurationSortPreview();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function applyCustomThresholds() {
    const blurU = Number($("thBlurUnusable").value);
    const darkU = Number($("thDarkUnusable").value);
    const brightU = Number($("thBrightUnusable").value);
    const contU = Number($("thContrastUnusable").value);
    const dupR = Number($("thDupHamming").value);
    const minSide = Number($("thMinShortSide").value);

    const payload = {
      preset: curState.settings?.preset || "balanced",
      thresholds: {
        blur_unusable: blurU,
        blur_review: Math.round(blurU * 2.1),
        dark_unusable: darkU,
        dark_review: Math.min(95, darkU + 20),
        bright_unusable: brightU,
        bright_review: Math.max(170, brightU - 20),
        contrast_unusable: contU,
        contrast_review: contU + 10,
        dup_hamming_unusable: Math.max(1, Math.floor(dupR / 2)),
        dup_hamming_review: dupR,
        min_short_side: minSide,
      },
    };
    try {
      const res = await api("/api/curation/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      curState.settings = res.settings;
      updateCurationStatsUI(res.stats);
      toast(`Ambang kustom diterapkan instan pada ${formatNumber(res.recalc?.evaluated || 0)} media.`, "success");
      await loadCurationItems();
      if (curState.subTab === "sort") await loadCurationSortPreview();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // --- Start / Cancel Analysis ---

  async function startCurationAnalyze(forceRescan = false) {
    if (!state.folders.length) {
      switchView("scan");
      toast("Tambahkan minimal 1 folder sumber foto/video terlebih dahulu.", "info");
      return;
    }
    try {
      const res = await api("/api/curation/analyze/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ folder_id: null, force_rescan: forceRescan }),
      });
      curState.analyze = res.analyze;
      updateGlobalCurationBanner();
      toast(
        forceRescan
          ? "Memulai analisis ulang kualitas seluruh foto & video..."
          : "Memulai analisis kualitas foto & video (cache cerdas)...",
        "info"
      );
      refreshStatus();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function cancelCurationTask() {
    try {
      if (curState.analyze?.running) {
        await api("/api/curation/analyze/cancel", { method: "POST" });
        toast("Menghentikan analisis kualitas...", "info");
      } else if (curState.sort?.running) {
        await api("/api/curation/sort/cancel", { method: "POST" });
        toast("Menghentikan sortir kurasi...", "info");
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // --- Load & Render Curation Items ---

  function syncFolderOptions(folders) {
    const opts =
      `<option value="">Semua Folder Sumber</option>` +
      (folders || [])
        .map((f) => `<option value="${f.id}">${escapeHtml(f.name)}</option>`)
        .join("");

    const sel1 = $("curFilterSourceFolder");
    if (sel1) {
      const prev = sel1.value;
      sel1.innerHTML = opts;
      sel1.value = prev;
    }
    const sel2 = $("curSortSourceFolder");
    if (sel2) {
      const prev = sel2.value;
      sel2.innerHTML = opts;
      sel2.value = prev;
    }
  }

  async function loadCurationItems() {
    const params = new URLSearchParams();
    params.set("status", curState.status);
    params.set("media_type", curState.mediaType);
    params.set("issue", curState.issue);
    if (curState.sourceFolderId) params.set("source_folder_id", curState.sourceFolderId);
    if (curState.parentFolder) params.set("parent_folder", curState.parentFolder);
    if (curState.search.trim()) params.set("search", curState.search.trim());
    params.set("sort_by", curState.sortBy);
    params.set("page", String(curState.page));
    params.set("page_size", String(curState.pageSize));

    try {
      const data = await api(`/api/curation/items?${params.toString()}`);
      curState.items = data.items || [];
      curState.total = Number(data.total || 0);
      curState.totalBytes = Number(data.total_bytes || 0);
      curState.totalPages = Number(data.total_pages || 1);
      curState.parentFolders = data.parent_folders || [];

      for (const it of curState.items) {
        curState.selectedSizeMap.set(it.id, Number(it.file_size || 0));
      }

      if (data.stats) updateCurationStatsUI(data.stats);
      populateParentFolderDropdown();
      renderCurationGrid();
      updateCurationPaginationUI();
      updateSelectionBarUI();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function populateParentFolderDropdown() {
    const sel = $("curFilterParentFolder");
    if (!sel) return;
    const prev = curState.parentFolder;
    sel.innerHTML =
      `<option value="">Semua Subfolder</option>` +
      curState.parentFolders
        .map((pf) => `<option value="${escapeHtml(pf.name)}">${escapeHtml(pf.name)} (${formatNumber(pf.count)})</option>`)
        .join("");
    sel.value = prev;
  }

  function updateCurationPaginationUI() {
    $("curCountLabel").textContent = `${formatNumber(curState.total)} file · ${formatBytes(curState.totalBytes)}`;
    const pg = $("curPagination");
    if (curState.totalPages > 1) {
      pg.classList.remove("hidden");
      $("curPageJumpInput").value = curState.page;
      $("curPageJumpInput").max = curState.totalPages;
      $("curPageIndicator").textContent = `/ ${formatNumber(curState.totalPages)}`;
      $("btnCurPrevPage").disabled = curState.page <= 1;
      $("btnCurNextPage").disabled = curState.page >= curState.totalPages;
    } else {
      pg.classList.add("hidden");
    }
  }

  function updateSelectionBarUI() {
    const count = curState.selectedIds.size;
    let estBytes = 0;
    for (const id of curState.selectedIds) {
      estBytes += Number(curState.selectedSizeMap.get(id) || 0);
    }

    const sumEl = $("curSelectedSummary");
    if (sumEl) {
      sumEl.textContent =
        count > 0
          ? `${formatNumber(count)} file dipilih (${formatBytes(estBytes)})`
          : "0 file dipilih";
      sumEl.classList.toggle("has-selection", count > 0);
    }

    const hasSel = count > 0;
    $("btnCurClearSelection")?.classList.toggle("hidden", !hasSel);
    $("btnCurMarkKeep").disabled = !hasSel;
    $("btnCurMarkReject").disabled = !hasSel;
    $("btnCurMarkAuto").disabled = !hasSel;
    $("btnCurSendToSort").disabled = !hasSel;
    $("btnCurDeleteSelected").disabled = !hasSel;

    const optSel = $("curSortScopeSelectedOpt");
    if (optSel) {
      optSel.textContent = `Manual: Hanya File Dipilih (${formatNumber(count)} file)`;
    }
  }

  function renderCurationGrid() {
    const container = $("curationGridContainer");
    if (!container) return;

    if ((curState.stats.total_items || 0) === 0) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>Belum Ada Foto atau Video yang Dianalisis</h3>
          <p>Klik <strong>Analisis Foto &amp; Video</strong> di kanan atas untuk mendeteksi otomatis foto/video blur, terlalu gelap, silau, polos/kepencet, rusak, dan duplikat beruntun dari seluruh folder sumber Anda.</p>
          <button type="button" class="btn btn-primary" id="btnCurEmptyAnalyze">Mulai Analisis Sekarang</button>
        </div>
      `;
      $("btnCurEmptyAnalyze")?.addEventListener("click", () => startCurationAnalyze(false));
      return;
    }

    if (!curState.items.length) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>Tidak Ada Media Sesuai Filter</h3>
          <p>Coba ubah filter status (misalnya pilih <strong>Semua</strong> atau <strong>Layak</strong>) atau ubah kategori masalah di toolbar atas.</p>
        </div>
      `;
      return;
    }

    const html = `<div class="photo-grid curation-grid">${curState.items
      .map((item, idx) => renderCurationCardHtml(item, idx))
      .join("")}</div>`;
    container.innerHTML = html;

    // Bind card events
    container.querySelectorAll(".curation-card").forEach((card) => {
      const id = Number(card.dataset.id);
      const idx = Number(card.dataset.index);

      card.querySelector(".cur-card-check-wrap")?.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleItemSelection(id, idx, e.shiftKey);
      });

      card.querySelector(".cur-quick-keep")?.addEventListener("click", (e) => {
        e.stopPropagation();
        markItems([id], "keep");
      });

      card.querySelector(".cur-quick-reject")?.addEventListener("click", (e) => {
        e.stopPropagation();
        markItems([id], "reject");
      });

      card.querySelector(".cur-quick-copy")?.addEventListener("click", (e) => {
        e.stopPropagation();
        const item = curState.items[idx];
        if (item && item.media_type !== "video") {
          window.copyImageToClipboard(
            `/api/curation/items/${item.id}/media`,
            item.filename,
            item.file_path,
            e.currentTarget
          );
        }
      });

      card.addEventListener("click", (e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey) {
          e.preventDefault();
          toggleItemSelection(id, idx, e.shiftKey);
          return;
        }
        openCurationLightbox(idx);
      });
    });
  }

  function renderCurationCardHtml(item, idx) {
    const isSel = curState.selectedIds.has(item.id);
    const st = statusMeta(item.effective_status, item.manual_status);
    const isVideo = item.media_type === "video";
    const hasThumb = Boolean(item.thumb_path);
    const thumbSrc = hasThumb ? thumbUrl(item.thumb_path) : "";

    const issuePills = (item.issues || [])
      .slice(0, 3)
      .map((k) => `<span class="cur-issue-pill issue-${escapeHtml(k)}">${escapeHtml(ISSUE_SHORT_LABELS[k] || k)}</span>`)
      .join("");

    const dupBestBadge =
      item.dup_group_id && item.is_dup_best
        ? `<span class="cur-issue-pill issue-best" title="Terbaik di grup duplikat ${escapeHtml(item.dup_group_id)}">Terbaik (${escapeHtml(item.dup_group_id)})</span>`
        : item.dup_group_id
        ? `<span class="cur-dup-tag">${escapeHtml(item.dup_group_id)}</span>`
        : "";

    const mediaEl = hasThumb
      ? `<img src="${thumbSrc}" alt="${escapeHtml(item.filename)}" loading="lazy" decoding="async" />`
      : `<div class="cur-corrupt-placeholder">
           <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
           <span>${item.is_corrupt ? "File Tidak Terbaca" : isVideo ? "Video" : "Tanpa Pratinjau"}</span>
         </div>`;

    return `
      <article class="photo-card curation-card ${isSel ? "selected" : ""} ${st.cls}" data-id="${item.id}" data-index="${idx}">
        ${mediaEl}

        <div class="cur-card-top">
          <label class="cur-card-check-wrap" title="Pilih file (Shift+Klik untuk rentang)">
            <input type="checkbox" class="cur-card-check" ${isSel ? "checked" : ""} tabindex="-1" />
            <span class="cur-check-box"></span>
          </label>
          <div class="cur-card-top-badges">
            ${
              isVideo
                ? `<span class="cur-video-pill">VIDEO${item.duration_sec > 0 ? " " + formatVideoTime(item.duration_sec) : ""}</span>`
                : ""
            }
            <span class="cur-status-badge ${st.cls}">${escapeHtml(st.shortLabel)}${item.manual_status ? " · M" : ""}</span>
          </div>
        </div>

        <div class="cur-card-quick-actions">
          <button type="button" class="cur-qbtn cur-quick-keep ${item.manual_status === "keep" ? "active" : ""}" title="Tandai Layak (Pertahankan)">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>
          </button>
          <button type="button" class="cur-qbtn cur-quick-reject ${item.manual_status === "reject" ? "active" : ""}" title="Tandai Tidak Layak">
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>
          </button>
          ${
            !isVideo && !item.is_corrupt
              ? `<button type="button" class="cur-qbtn cur-quick-copy" title="Salin gambar ke clipboard">
                   <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
                 </button>`
              : ""
          }
        </div>

        <div class="photo-card-overlay cur-card-overlay">
          <div class="cur-card-issues">${dupBestBadge}${issuePills}</div>
          <div class="cur-card-meta-row">
            <span class="photo-filename" title="${escapeHtml(item.parent_folder_name + " / " + item.filename)}">${escapeHtml(item.filename)}</span>
            <span class="cur-card-score-size">${formatBytes(item.file_size)} &middot; ${Math.round(item.quality_score)}/100</span>
          </div>
        </div>
      </article>
    `;
  }

  function toggleItemSelection(id, idx, shiftKey) {
    if (shiftKey && curState.lastClickedIndex >= 0 && curState.lastClickedIndex < curState.items.length) {
      const start = Math.min(curState.lastClickedIndex, idx);
      const end = Math.max(curState.lastClickedIndex, idx);
      const shouldSelect = !curState.selectedIds.has(id);
      for (let i = start; i <= end; i++) {
        const it = curState.items[i];
        if (!it) continue;
        if (shouldSelect) {
          curState.selectedIds.add(it.id);
          curState.selectedSizeMap.set(it.id, Number(it.file_size || 0));
        } else {
          curState.selectedIds.delete(it.id);
        }
      }
    } else {
      if (curState.selectedIds.has(id)) {
        curState.selectedIds.delete(id);
      } else {
        curState.selectedIds.add(id);
      }
    }
    curState.lastClickedIndex = idx;
    syncCardsSelectedVisual();
    updateSelectionBarUI();
  }

  function syncCardsSelectedVisual() {
    document.querySelectorAll(".curation-card").forEach((card) => {
      const cid = Number(card.dataset.id);
      const sel = curState.selectedIds.has(cid);
      card.classList.toggle("selected", sel);
      const chk = card.querySelector(".cur-card-check");
      if (chk) chk.checked = sel;
    });
  }

  async function quickSelectByMode(mode) {
    const params = new URLSearchParams();
    params.set("mode", mode);
    params.set("media_type", curState.mediaType);
    if (curState.sourceFolderId) params.set("source_folder_id", curState.sourceFolderId);
    if (curState.parentFolder) params.set("parent_folder", curState.parentFolder);
    if (curState.search.trim()) params.set("search", curState.search.trim());

    try {
      const data = await api(`/api/curation/items/select-ids?${params.toString()}`);
      curState.selectedIds.clear();
      (data.ids || []).forEach((id) => curState.selectedIds.add(id));
      (data.samples || []).forEach((s) => curState.selectedSizeMap.set(s.id, Number(s.file_size || 0)));
      // Store aggregate size fallback if selection spans beyond loaded page
      if (data.ids?.length && data.total_bytes) {
        const avg = data.total_bytes / data.ids.length;
        for (const id of data.ids) {
          if (!curState.selectedSizeMap.has(id)) curState.selectedSizeMap.set(id, avg);
        }
      }
      syncCardsSelectedVisual();
      updateSelectionBarUI();
      if (data.count === 0) {
        toast("Tidak ada file yang cocok untuk dipilih.", "info");
      } else {
        toast(`${formatNumber(data.count)} file dipilih (${formatBytes(data.total_bytes)}).`, "info");
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // --- Manual Override Actions ---

  async function markItems(ids, manualStatus) {
    if (!ids.length) return;
    try {
      const res = await api("/api/curation/items/mark", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_ids: ids, manual_status: manualStatus }),
      });
      updateCurationStatsUI(res.stats);
      const lbl =
        manualStatus === "keep"
          ? "Layak (Manual)"
          : manualStatus === "reject"
          ? "Tidak Layak (Manual)"
          : "Otomatis AI";
      toast(`${formatNumber(res.updated)} file ditandai sebagai ${lbl}.`, "success");
      await loadCurationItems();
      if (curState.lightbox.open && curState.lightbox.itemDetail && ids.includes(curState.lightbox.itemDetail.id)) {
        await loadCurationLightboxItem(curState.lightbox.itemDetail.id);
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // --- Safe Manual Delete to Recycle Bin Modal ---

  async function openDeleteConfirmModal(ids) {
    if (!ids.length) return;
    curState.pendingDeleteIds = [...ids];
    try {
      const summary = await api("/api/curation/items/summary", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_ids: ids, confirm: false }),
      });
      if (!summary.count) {
        toast("Tidak ada file valid untuk dihapus.", "info");
        return;
      }
      $("curDelCount").textContent = `${formatNumber(summary.count)} file (${formatNumber(summary.photo_count)} foto · ${formatNumber(summary.video_count)} video)`;
      $("curDelBytes").textContent = formatBytes(summary.total_bytes);

      const listEl = $("curDelFileList");
      const rowsHtml = (summary.samples || [])
        .map(
          (s) =>
            `<li><span class="cur-del-fname">${escapeHtml(s.parent_folder_name)} \\ ${escapeHtml(s.filename)}</span><span class="mono-num muted">${formatBytes(s.file_size)}</span></li>`
        )
        .join("");
      const moreHtml =
        summary.count > (summary.samples || []).length
          ? `<li class="muted">... dan ${formatNumber(summary.count - summary.samples.length)} file lainnya</li>`
          : "";
      listEl.innerHTML = rowsHtml + moreHtml;

      $("curationDeleteModal").classList.remove("hidden");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function closeDeleteConfirmModal() {
    $("curationDeleteModal").classList.add("hidden");
    curState.pendingDeleteIds = [];
  }

  async function executeManualDeleteToRecycleBin() {
    const ids = curState.pendingDeleteIds;
    if (!ids.length) return;
    const btn = $("btnCurDeleteConfirm");
    btn.disabled = true;
    btn.textContent = "Memindahkan ke Recycle Bin...";

    try {
      const res = await api("/api/curation/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_ids: ids, confirm: true }),
      });
      closeDeleteConfirmModal();
      ids.forEach((id) => {
        curState.selectedIds.delete(id);
        curState.selectedSizeMap.delete(id);
      });
      if (curState.lightbox.open && curState.lightbox.itemDetail && ids.includes(curState.lightbox.itemDetail.id)) {
        closeCurationLightbox();
      }
      updateCurationStatsUI(res.stats);
      toast(
        `${formatNumber(res.deleted_count)} file dipindahkan ke Recycle Bin Windows. Ruang dihemat: ${formatBytes(res.freed_bytes)}.`,
        "success"
      );
      if (res.errors?.length) {
        toast(`Sebagian file gagal dipindahkan (${res.errors.length}): ${res.errors[0]}`, "error");
      }
      await Promise.all([loadCurationItems(), loadCurationHistory(), refreshStatus()]);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Pindahkan ke Recycle Bin";
    }
  }

  // --- Curation Detail Lightbox (Photo & Video) ---

  async function openCurationLightbox(index) {
    if (index < 0 || index >= curState.items.length) return;
    curState.lightbox.open = true;
    curState.lightbox.currentIndex = index;
    $("curationLightboxModal").classList.remove("hidden");
    await loadCurationLightboxItem(curState.items[index].id);
  }

  function closeCurationLightbox() {
    curState.lightbox.open = false;
    curState.lightbox.itemDetail = null;
    $("curationLightboxModal").classList.add("hidden");
    const vid = $("curLbVideo");
    if (vid) {
      vid.pause();
      vid.removeAttribute("src");
      vid.load();
      vid.classList.add("hidden");
    }
    $("curLbImage").src = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
    $("curLbImage").classList.remove("hidden");
  }

  async function loadCurationLightboxItem(itemId) {
    const idxInList = curState.items.findIndex((x) => x.id === itemId);
    if (idxInList >= 0) {
      curState.lightbox.currentIndex = idxInList;
      $("curLbCounter").textContent = `${formatNumber(idxInList + 1)} / ${formatNumber(curState.items.length)}`;
    }

    try {
      const data = await api(`/api/curation/items/${itemId}`);
      const it = data.item;
      curState.lightbox.itemDetail = it;

      $("curLbFilename").textContent = it.filename;
      const st = statusMeta(it.effective_status, it.manual_status);
      const pill = $("curLbStatusPill");
      pill.textContent = st.label;
      pill.className = `cur-lb-status-pill ${st.cls}`;

      $("curLbSelectCheck").checked = curState.selectedIds.has(it.id);

      // Media stage: Photo vs Video
      const img = $("curLbImage");
      const vid = $("curLbVideo");
      const copyBtn = $("btnCurLbCopyImage");
      const mediaSrc = `/api/curation/items/${it.id}/media`;
      if (it.media_type === "video") {
        copyBtn?.classList.add("hidden");
        img.classList.add("hidden");
        vid.classList.remove("hidden");
        vid.src = mediaSrc;
        vid.poster = it.thumb_path ? thumbUrl(it.thumb_path) : "";
        vid.load();
      } else {
        copyBtn?.classList.toggle("hidden", Boolean(it.is_corrupt));
        vid.pause();
        vid.removeAttribute("src");
        vid.classList.add("hidden");
        img.classList.remove("hidden");
        img.src = mediaSrc;
      }

      // Highlight manual buttons
      $("btnCurLbKeep").classList.toggle("btn-primary", it.manual_status === "keep");
      $("btnCurLbKeep").classList.toggle("btn-secondary", it.manual_status !== "keep");
      $("btnCurLbReject").classList.toggle("btn-danger-solid", it.manual_status === "reject");
      $("btnCurLbReject").classList.toggle("btn-secondary", it.manual_status !== "reject");

      // Quality telemetry
      $("curLbScore").textContent = String(Math.round(it.quality_score || 0));
      $("curLbIssues").innerHTML = (it.issue_labels || []).length
        ? it.issues
            .map((k, i) => `<span class="cur-issue-pill issue-${escapeHtml(k)}">${escapeHtml(it.issue_labels[i] || k)}</span>`)
            .join("")
        : `<span class="cur-issue-pill issue-best">Tidak ada masalah terdeteksi</span>`;

      $("curLbBlur").textContent = `${Number(it.blur_score || 0).toFixed(1)} (semakin tinggi semakin tajam)`;
      $("curLbBright").textContent = `${Number(it.brightness || 0).toFixed(1)} / 255`;
      $("curLbExposureRatio").textContent = `Gelap ${Math.round((it.dark_ratio || 0) * 100)}% · Silau ${Math.round((it.bright_ratio || 0) * 100)}%`;
      $("curLbContrast").textContent = `${Number(it.contrast_score || 0).toFixed(1)} (tepi ${((it.edge_density || 0) * 100).toFixed(1)}%)`;

      $("curLbTypeSize").textContent = `${it.media_type === "video" ? "Video" : "Foto"} · ${formatBytes(it.file_size)}`;
      $("curLbResDur").textContent =
        it.media_type === "video"
          ? `${it.width || "?"} × ${it.height || "?"} px · ${formatVideoTime(it.duration_sec)}`
          : `${it.width || "?"} × ${it.height || "?"} px`;
      $("curLbParentFolder").textContent = it.parent_folder_name || "-";
      $("curLbFilePath").textContent = it.file_path || "-";

      // Duplicate siblings comparison
      const dupSec = $("curLbDupSection");
      const sibs = it.dup_siblings || [];
      if (sibs.length >= 2) {
        dupSec.classList.remove("hidden");
        $("curLbDupCount").textContent = String(sibs.length);
        $("curLbDupList").innerHTML = sibs
          .map((s) => {
            const active = s.id === it.id ? "active" : "";
            const bestTag = s.is_dup_best ? `<span class="cur-issue-pill issue-best">Terbaik</span>` : `<span class="cur-issue-pill issue-duplicate">Salinan</span>`;
            return `
              <button type="button" class="cur-dup-sib-row ${active}" data-sib-id="${s.id}">
                <img src="${s.thumb_path ? thumbUrl(s.thumb_path) : ""}" alt="" />
                <div class="cur-dup-sib-info">
                  <div class="cur-dup-sib-name">${escapeHtml(s.filename)}</div>
                  <div class="cur-dup-sib-meta">${bestTag} <span>Skor ${Math.round(s.quality_score)} · ${formatBytes(s.file_size)}</span></div>
                </div>
              </button>
            `;
          })
          .join("");

        $("curLbDupList")
          .querySelectorAll(".cur-dup-sib-row")
          .forEach((btn) => {
            btn.addEventListener("click", () => {
              loadCurationLightboxItem(Number(btn.dataset.sibId));
            });
          });
      } else {
        dupSec.classList.add("hidden");
      }
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // --- Curation Folder Sorter Sub-Tab ---

  function switchSubTab(tab) {
    curState.subTab = tab;
    document.querySelectorAll("#curSubTabToggle .seg-btn").forEach((b) => {
      const act = b.dataset.subtab === tab;
      b.classList.toggle("active", act);
      b.setAttribute("aria-selected", act ? "true" : "false");
    });
    $("curPanelReview").classList.toggle("hidden", tab !== "review");
    $("curPanelSort").classList.toggle("hidden", tab !== "sort");
    if (tab === "sort") {
      loadCurationSortPreview();
      loadCurationHistory();
    }
  }

  function updateSortFormulaLabel() {
    const structure = $("curSortStructure")?.value || "by_category";
    const preserve = $("curSortPreserveSubfolders")?.checked;
    const subPart = preserve ? " \\ [Subfolder Kegiatan]" : "";
    let middle = "[Tidak_Layak \\ Blur | Gelap | Duplikat]";
    if (structure === "by_status") middle = "[Layak | Perlu_Tinjau | Tidak_Layak]";
    else if (structure === "quarantine") middle = "[_Karantina_Kurasi]";
    $("curSortFormulaPath").textContent = `[Folder Tujuan] \\ ${middle}${subPart} \\ file`;
  }

  async function loadCurationSortPreview() {
    updateSortFormulaLabel();
    const scope = $("curSortScope").value;
    const structure = $("curSortStructure").value;
    const mediaType = $("curSortMediaType").value;
    const sfVal = $("curSortSourceFolder").value;
    const preserve = $("curSortPreserveSubfolders").checked;

    const payload = {
      scope,
      structure,
      item_ids: scope === "selected" ? Array.from(curState.selectedIds) : null,
      source_folder_id: sfVal ? Number(sfVal) : null,
      media_type: mediaType,
      preserve_subfolders: preserve,
    };

    try {
      const data = await api("/api/curation/sort/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      $("curSortPreviewSummary").textContent = `${formatNumber(data.total_files)} file · ${formatBytes(data.total_bytes)}`;
      const tree = $("curSortPreviewTree");
      if (!data.total_files) {
        tree.innerHTML = `<div class="empty-inline">${
          scope === "selected"
            ? "Belum ada file yang dipilih secara manual di tab Kurasi Media."
            : "Tidak ada file yang sesuai filter sortir saat ini."
        }</div>`;
        return;
      }

      tree.innerHTML = (data.breakdown || [])
        .map(
          (b) => `
          <div class="tree-person">
            <div class="tree-person-head">
              <strong>${escapeHtml(b.bucket)}</strong>
              <span class="muted mono-num">${formatNumber(b.file_count)} file · ${formatBytes(b.total_bytes)}</span>
            </div>
            ${
              b.subfolders?.length
                ? `<div class="tree-subfolders">
                    ${b.subfolders
                      .map(
                        (sf) =>
                          `<div class="tree-sub-row"><span>${escapeHtml(sf.name)}</span><span class="mono-num muted">${formatNumber(sf.count)} · ${formatBytes(sf.bytes)}</span></div>`
                      )
                      .join("")}
                   </div>`
                : ""
            }
          </div>
        `
        )
        .join("");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function executeCurationSortNow() {
    const destDir = $("curSortDestDir").value.trim();
    if (!destDir) {
      toast("Pilih atau isi Folder Tujuan terlebih dahulu.", "error");
      return;
    }
    const scope = $("curSortScope").value;
    if (scope === "selected" && curState.selectedIds.size === 0) {
      toast("Pilih minimal 1 file di tab Kurasi Media terlebih dahulu.", "error");
      return;
    }
    const mode = $("curSortMode").value;
    if (mode === "move") {
      const ok = confirm(
        `Mode PINDAH (Move) akan memindahkan file asli dari folder sumber ke:\n${destDir}\n\nLanjutkan?`
      );
      if (!ok) return;
    }

    const sfVal = $("curSortSourceFolder").value;
    try {
      const res = await api("/api/curation/sort/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          destination_dir: destDir,
          scope,
          structure: $("curSortStructure").value,
          mode,
          item_ids: scope === "selected" ? Array.from(curState.selectedIds) : null,
          source_folder_id: sfVal ? Number(sfVal) : null,
          media_type: $("curSortMediaType").value,
          preserve_subfolders: $("curSortPreserveSubfolders").checked,
        }),
      });
      curState.sort = res.sort;
      $("curSortResultCard").classList.add("hidden");
      updateGlobalCurationBanner();
      toast("Memulai proses sortir kurasi di latar belakang...", "info");
      refreshStatus();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function loadCurationHistory() {
    try {
      const data = await api("/api/curation/history");
      const list = $("curHistoryList");
      if (!list) return;
      const rows = data.history || [];
      if (!rows.length) {
        list.innerHTML = `<div class="empty-inline">Belum ada riwayat kurasi atau penghapusan.</div>`;
        return;
      }
      list.innerHTML = rows
        .map(
          (h) => `
          <div class="history-item">
            <div class="history-top">
              <strong>${escapeHtml(h.summary)}</strong>
              <span class="mono-num muted">${formatNumber(h.total_files)} file · ${formatBytes(h.total_bytes)}</span>
            </div>
            <div class="history-sub muted">
              <span class="mono-inline">${escapeHtml(h.destination_dir || "-")}</span>
              <span>${escapeHtml(h.created_at || "")}</span>
            </div>
          </div>
        `
        )
        .join("");
    } catch (err) {
      console.error("Failed loading curation history:", err);
    }
  }

  // --- Event Binding & Public API ---

  function bindCurationEvents() {
    $("btnCurAnalyze")?.addEventListener("click", () => startCurationAnalyze(false));
    $("btnCurReanalyze")?.addEventListener("click", () => {
      if (confirm("Analisis ulang akan membaca ulang seluruh foto & video tanpa cache. Lanjutkan?")) {
        startCurationAnalyze(true);
      }
    });
    $("btnBannerCancelCuration")?.addEventListener("click", cancelCurationTask);
    $("btnCancelCurSort")?.addEventListener("click", cancelCurationTask);

    // Sub-tabs
    document.querySelectorAll("#curSubTabToggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchSubTab(btn.dataset.subtab));
    });

    // Sensitivity presets
    document.querySelectorAll("#curPresetToggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => applyPreset(btn.dataset.preset));
    });

    $("btnToggleCurThresholds")?.addEventListener("click", () => {
      $("curThresholdsPanel").classList.toggle("hidden");
    });

    // Live slider label updates
    const sliderPairs = [
      ["thBlurUnusable", "lblThBlurUnusable", ""],
      ["thDarkUnusable", "lblThDarkUnusable", ""],
      ["thBrightUnusable", "lblThBrightUnusable", ""],
      ["thContrastUnusable", "lblThContrastUnusable", ""],
      ["thDupHamming", "lblThDupHamming", ""],
      ["thMinShortSide", "lblThMinShortSide", " px"],
    ];
    sliderPairs.forEach(([id, lblId, suffix]) => {
      $(id)?.addEventListener("input", (e) => {
        if ($(lblId)) $(lblId).textContent = `${e.target.value}${suffix}`;
      });
    });

    $("btnCurApplyThresholds")?.addEventListener("click", applyCustomThresholds);
    $("btnCurResetPreset")?.addEventListener("click", () => {
      applyPreset(curState.settings?.preset || "balanced");
    });

    // Status filter segmented control
    document.querySelectorAll("#curStatusFilterToggle .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#curStatusFilterToggle .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        curState.status = btn.dataset.status;
        curState.page = 1;
        loadCurationItems();
      });
    });

    $("curFilterMediaType")?.addEventListener("change", (e) => {
      curState.mediaType = e.target.value;
      curState.page = 1;
      loadCurationItems();
    });
    $("curFilterIssue")?.addEventListener("change", (e) => {
      curState.issue = e.target.value;
      curState.page = 1;
      loadCurationItems();
    });
    $("curFilterSourceFolder")?.addEventListener("change", (e) => {
      curState.sourceFolderId = e.target.value;
      curState.parentFolder = "";
      curState.page = 1;
      loadCurationItems();
    });
    $("curFilterParentFolder")?.addEventListener("change", (e) => {
      curState.parentFolder = e.target.value;
      curState.page = 1;
      loadCurationItems();
    });
    $("curSortBy")?.addEventListener("change", (e) => {
      curState.sortBy = e.target.value;
      curState.page = 1;
      loadCurationItems();
    });

    // Pagination
    $("btnCurPrevPage")?.addEventListener("click", () => {
      if (curState.page > 1) {
        curState.page--;
        loadCurationItems();
      }
    });
    $("btnCurNextPage")?.addEventListener("click", () => {
      if (curState.page < curState.totalPages) {
        curState.page++;
        loadCurationItems();
      }
    });
    $("curPageJumpInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        const val = Math.max(1, Math.min(curState.totalPages, Number(e.target.value) || 1));
        curState.page = val;
        loadCurationItems();
      }
    });

    // Quick selection shortcuts
    $("btnCurSelectUnusable")?.addEventListener("click", () => quickSelectByMode("unusable"));
    $("btnCurSelectDuplicates")?.addEventListener("click", () => quickSelectByMode("duplicates_redundant"));
    $("btnCurSelectPage")?.addEventListener("click", () => {
      curState.items.forEach((it) => {
        curState.selectedIds.add(it.id);
        curState.selectedSizeMap.set(it.id, Number(it.file_size || 0));
      });
      syncCardsSelectedVisual();
      updateSelectionBarUI();
    });
    $("btnCurClearSelection")?.addEventListener("click", () => {
      curState.selectedIds.clear();
      syncCardsSelectedVisual();
      updateSelectionBarUI();
    });

    // Manual batch actions
    $("btnCurMarkKeep")?.addEventListener("click", () => markItems(Array.from(curState.selectedIds), "keep"));
    $("btnCurMarkReject")?.addEventListener("click", () => markItems(Array.from(curState.selectedIds), "reject"));
    $("btnCurMarkAuto")?.addEventListener("click", () => markItems(Array.from(curState.selectedIds), null));
    $("btnCurSendToSort")?.addEventListener("click", () => {
      $("curSortScope").value = "selected";
      switchSubTab("sort");
    });
    $("btnCurDeleteSelected")?.addEventListener("click", () => {
      openDeleteConfirmModal(Array.from(curState.selectedIds));
    });

    // Delete confirm modal
    $("btnCurDeleteClose")?.addEventListener("click", closeDeleteConfirmModal);
    $("btnCurDeleteCancel")?.addEventListener("click", closeDeleteConfirmModal);
    $("btnCurDeleteConfirm")?.addEventListener("click", executeManualDeleteToRecycleBin);

    // Lightbox controls
    $("btnCurLbClose")?.addEventListener("click", closeCurationLightbox);
    $("btnCurLbPrev")?.addEventListener("click", () => {
      if (curState.lightbox.currentIndex > 0) openCurationLightbox(curState.lightbox.currentIndex - 1);
    });
    $("btnCurLbNext")?.addEventListener("click", () => {
      if (curState.lightbox.currentIndex < curState.items.length - 1) {
        openCurationLightbox(curState.lightbox.currentIndex + 1);
      }
    });
    $("curLbSelectCheck")?.addEventListener("change", (e) => {
      const it = curState.lightbox.itemDetail;
      if (!it) return;
      if (e.target.checked) {
        curState.selectedIds.add(it.id);
        curState.selectedSizeMap.set(it.id, Number(it.file_size || 0));
      } else {
        curState.selectedIds.delete(it.id);
      }
      syncCardsSelectedVisual();
      updateSelectionBarUI();
    });
    $("btnCurLbCopyImage")?.addEventListener("click", () => {
      const it = curState.lightbox.itemDetail;
      if (!it || it.media_type === "video") return;
      window.copyImageToClipboard(
        `/api/curation/items/${it.id}/media`,
        it.filename,
        it.file_path,
        $("btnCurLbCopyImage")
      );
    });
    $("btnCurLbOpenExplorer")?.addEventListener("click", async () => {
      const it = curState.lightbox.itemDetail;
      if (!it) return;
      try {
        await api("/api/system/open-path", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: it.file_path, select_file: true }),
        });
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("btnCurLbKeep")?.addEventListener("click", () => {
      if (curState.lightbox.itemDetail) markItems([curState.lightbox.itemDetail.id], "keep");
    });
    $("btnCurLbReject")?.addEventListener("click", () => {
      if (curState.lightbox.itemDetail) markItems([curState.lightbox.itemDetail.id], "reject");
    });
    $("btnCurLbResetAuto")?.addEventListener("click", () => {
      if (curState.lightbox.itemDetail) markItems([curState.lightbox.itemDetail.id], null);
    });
    $("btnCurLbDelete")?.addEventListener("click", () => {
      if (curState.lightbox.itemDetail) openDeleteConfirmModal([curState.lightbox.itemDetail.id]);
    });

    // Curation Sort sub-tab controls
    ["curSortScope", "curSortStructure", "curSortMediaType", "curSortSourceFolder", "curSortPreserveSubfolders"].forEach((id) => {
      $(id)?.addEventListener("change", loadCurationSortPreview);
    });
    $("btnBrowseCurSortDir")?.addEventListener("click", () =>
      pickFolderIntoInput($("curSortDestDir"), "Pilih Folder Tujuan Sortir / Karantina Kurasi")
    );
    $("btnExecuteCurSort")?.addEventListener("click", executeCurationSortNow);
    $("btnOpenCurSortFolder")?.addEventListener("click", async () => {
      const dir = curState.sort.lastDestDir || $("curSortDestDir").value.trim();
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
  }

  function onKeyDown(e) {
    // Handle Delete confirm modal Escape
    if (!$("curationDeleteModal")?.classList.contains("hidden")) {
      if (e.key === "Escape") {
        closeDeleteConfirmModal();
        return true;
      }
      return false;
    }

    // Handle Curation Lightbox shortcuts
    if (!curState.lightbox.open) return false;
    const tag = (document.activeElement?.tagName || "").toUpperCase();
    const isEditing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    if (e.key === "Escape") {
      closeCurationLightbox();
      return true;
    }
    if (isEditing) return false;

    const it = curState.lightbox.itemDetail;
    if (e.key === "ArrowLeft" && curState.lightbox.currentIndex > 0) {
      e.preventDefault();
      openCurationLightbox(curState.lightbox.currentIndex - 1);
      return true;
    }
    if (e.key === "ArrowRight" && curState.lightbox.currentIndex < curState.items.length - 1) {
      e.preventDefault();
      openCurationLightbox(curState.lightbox.currentIndex + 1);
      return true;
    }
    if (!it) return true;

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c") {
      const selText = window.getSelection ? String(window.getSelection()) : "";
      if (!selText && it.media_type !== "video" && !it.is_corrupt) {
        e.preventDefault();
        window.copyImageToClipboard(
          `/api/curation/items/${it.id}/media`,
          it.filename,
          it.file_path,
          $("btnCurLbCopyImage")
        );
        return true;
      }
    }

    if (e.key === "k" || e.key === "K" || e.key === "1") {
      e.preventDefault();
      markItems([it.id], "keep");
      return true;
    }
    if (e.key === "x" || e.key === "X" || e.key === "2") {
      e.preventDefault();
      markItems([it.id], "reject");
      return true;
    }
    if (e.key === " ") {
      e.preventDefault();
      if (curState.selectedIds.has(it.id)) curState.selectedIds.delete(it.id);
      else curState.selectedIds.add(it.id);
      $("curLbSelectCheck").checked = curState.selectedIds.has(it.id);
      syncCardsSelectedVisual();
      updateSelectionBarUI();
      return true;
    }
    if (e.key === "Delete") {
      e.preventDefault();
      openDeleteConfirmModal([it.id]);
      return true;
    }
    return false;
  }

  async function reload() {
    await Promise.all([loadQualitySettings(), loadCurationItems()]);
    if (curState.subTab === "sort") {
      await Promise.all([loadCurationSortPreview(), loadCurationHistory()]);
    }
  }

  window.CurationApp = {
    init() {
      if (curState.initialized) return;
      curState.initialized = true;
      bindCurationEvents();
    },
    async onEnterView() {
      syncFolderOptions(state.folders);
      await reload();
    },
    reload,
    syncFolderOptions,
    onStatusUpdate,
    onKeyDown,
    setSearch(q) {
      curState.search = q || "";
      curState.page = 1;
      loadCurationItems();
    },
  };
})();
