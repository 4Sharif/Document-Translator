/*
  Document Translator — Frontend Logic
  Handles theme toggle, language swap, multi-file upload / management,
  and sequential translate-flow UI state wired to the FastAPI backend.
*/

(function () {
  'use strict';

  const API_URL = 'http://127.0.0.1:8000';
  const MAX_SIZE_MB = 25;
  const MAX_FILES = 5;
  const ALLOWED_EXT = ['.pptx'];

  const FILE_STATUS = {
    PENDING: 'pending',
    TRANSLATING: 'translating',
    SUCCESS: 'success',
    FAILED: 'failed',
  };

  const $ = (sel) => document.querySelector(sel);

  const dom = {
    html: document.documentElement,
    themeToggle: $('#theme-toggle'),
    sourceLang: $('#source-lang'),
    targetLang: $('#target-lang'),
    swapBtn: $('#swap-btn'),
    dropzone: $('#dropzone'),
    fileInput: $('#file-input'),
    fileList: $('#file-list'),
    translateBtn: $('#translate-btn'),
    statusText: $('#status-text'),
    errorBanner: $('#error-banner'),
    errorMessage: $('#error-message'),
    errorDismiss: $('#error-dismiss'),
    resultStatus: $('#result-status'),
    resultTime: $('#result-time'),
    resultLangsRow: $('#result-langs-row'),
    resultLangs: $('#result-langs'),
    batchResults: $('#batch-results'),
    downloadBtn: $('#download-btn'),
    previewBtn: $('#preview-btn'),
    uiLangToggle: $('#ui-lang-toggle'),
    previewModal: $('#preview-modal'),
    previewModalTitle: $('#preview-modal-title'),
    previewModalMessage: $('#preview-modal-message'),
    previewModalFrameWrap: $('#preview-modal-frame-wrap'),
    previewModalFrame: $('#preview-modal-frame'),
  };

  let uploadedFiles = [];
  let isTranslating = false;
  let previewLoadTimer = null;
  let previewLoadToken = 0;
  let progressTimer = null;
  let progressState = null;

  function t(key) {
    const dict = UI_STRINGS[currentUILang] || UI_STRINGS.en;
    return dict[key] || UI_STRINGS.en[key] || key;
  }

  /* ── Languages ── */

  async function loadLanguages() {
    const res = await fetch('shared/languages.json');
    const langs = await res.json();

    dom.sourceLang.innerHTML = '';
    const autoOpt = document.createElement('option');
    autoOpt.value = 'auto';
    autoOpt.textContent = t('lang.autodetect');
    dom.sourceLang.appendChild(autoOpt);

    langs.forEach((l) => {
      const opt = document.createElement('option');
      opt.value = l.code;
      opt.textContent = l.name;
      dom.sourceLang.appendChild(opt);
    });

    dom.targetLang.innerHTML = '';
    langs.forEach((l) => {
      const opt = document.createElement('option');
      opt.value = l.code;
      opt.textContent = l.name;
      dom.targetLang.appendChild(opt);
    });

    dom.sourceLang.value = 'auto';
    dom.targetLang.value = 'es';
  }

  /* ── Theme ── */

  function getStoredTheme() {
    return localStorage.getItem('dt-theme') || 'light';
  }

  function applyTheme(theme) {
    dom.html.setAttribute('data-theme', theme);
    localStorage.setItem('dt-theme', theme);
  }

  function toggleTheme() {
    const next = dom.html.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    applyTheme(next);
  }

  /* ── Language Swap ── */

  function swapLanguages() {
    if (dom.sourceLang.value === 'auto') return;
    const src = dom.sourceLang.value;
    const tgt = dom.targetLang.value;
    dom.sourceLang.value = tgt;
    dom.targetLang.value = src;
  }

  /* ── File Helpers ── */

  function getExtension(name) {
    const i = name.lastIndexOf('.');
    return i !== -1 ? name.slice(i).toLowerCase() : '';
  }

  function formatSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1048576).toFixed(1) + ' MB';
  }

  function formatSeconds(n) {
    return `${Number(n).toFixed(2)}s`;
  }

  function statusLabel(status) {
    if (status === FILE_STATUS.PENDING) return 'Pending';
    if (status === FILE_STATUS.TRANSLATING) return 'Translating';
    if (status === FILE_STATUS.SUCCESS) return 'Success';
    if (status === FILE_STATUS.FAILED) return 'Failed';
    return '--';
  }

  function validateFile(file) {
    const ext = getExtension(file.name);
    if (!ALLOWED_EXT.includes(ext)) {
      return `"${file.name}" is not a supported file type.`;
    }
    if (file.size > MAX_SIZE_MB * 1048576) {
      return `"${file.name}" exceeds the ${MAX_SIZE_MB} MB limit.`;
    }
    return null;
  }

  function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  function safeFileBase(fileName) {
    const base = fileName.replace(/\.[^.]+$/, '');
    return base.replace(/[^A-Za-z0-9._-]/g, '_');
  }

  function triggerDownload(blob, filename) {
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
  }

  /* ── File List Rendering ── */

  function renderFileList() {
    dom.fileList.innerHTML = '';

    if (uploadedFiles.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'file-card file-card--empty';
      empty.innerHTML = `
        <div class="file-card__info">
          <span class="file-card__name">${escapeHtml(t('upload.noFile'))}</span>
          <span class="file-card__meta">${escapeHtml(t('upload.noFileMeta'))}</span>
        </div>`;
      dom.fileList.appendChild(empty);
      return;
    }

    uploadedFiles.forEach((entry, idx) => {
      const card = document.createElement('div');
      card.className = 'file-card';

      const slideMeta = entry.slideCount != null
        ? `${entry.slideCount} slide${entry.slideCount !== 1 ? 's' : ''}`
        : 'Slides: --';

      const meta = `${formatSize(entry.file.size)} · ${slideMeta}`;
      const errLine = entry.error
        ? `<span class="file-card__error">${escapeHtml(entry.error)}</span>`
        : '';

      card.innerHTML = `
        <div class="file-card__info">
          <span class="file-card__name">${escapeHtml(entry.file.name)}</span>
          <span class="file-card__meta">${meta}</span>
          ${errLine}
        </div>
        <div class="file-card__actions">
          <span class="file-state-pill file-state-pill--${entry.status}">${statusLabel(entry.status)}</span>
          <button class="file-card__remove" type="button" data-index="${idx}" ${isTranslating ? 'disabled' : ''} aria-label="Remove ${escapeHtml(entry.file.name)}">Remove</button>
        </div>`;
      dom.fileList.appendChild(card);
    });
  }

  function renderBatchResults() {
    dom.batchResults.innerHTML = '';
    dom.batchResults.classList.remove('batch-results--scroll');

    if (uploadedFiles.length <= 1) return;
    const done = uploadedFiles.filter((f) => f.status === FILE_STATUS.SUCCESS || f.status === FILE_STATUS.FAILED);
    if (done.length === 0) return;

    const title = document.createElement('p');
    title.className = 'batch-results__title';
    title.textContent = 'Per-file results';
    dom.batchResults.appendChild(title);

    uploadedFiles.forEach((entry, idx) => {
      if (entry.status !== FILE_STATUS.SUCCESS && entry.status !== FILE_STATUS.FAILED) return;

      const row = document.createElement('div');
      row.className = 'batch-row';

      const timeText = entry.result?.time != null ? formatSeconds(entry.result.time) : '--';
      const langText = entry.result?.langDisplay || '--';
      const errorText = entry.status === FILE_STATUS.FAILED ? (entry.error || 'Translation failed') : '';
      const canPreview = entry.status === FILE_STATUS.SUCCESS
        && Boolean(entry.result?.previewAvailable && entry.result?.previewUrl);
      let headAction = '';
      let previewContent = '';
      if (entry.status === FILE_STATUS.SUCCESS) {
        const previewUnavailableText = escapeHtml(entry.result?.previewError || 'Preview unavailable');
        headAction = canPreview
          ? `<button class="btn btn--ghost btn--sm batch-row__preview-btn" type="button" data-preview-index="${idx}" title="Open translated preview">Preview</button>`
          : `<button class="btn btn--ghost btn--sm batch-row__preview-btn btn--preview-disabled" type="button" disabled title="${previewUnavailableText}">Preview</button>`;
        if (!canPreview) {
          previewContent = `<div class="batch-row__preview-unavailable">${previewUnavailableText}</div>`;
        }
      } else {
        headAction = `<span class="file-state-pill file-state-pill--failed">${statusLabel(entry.status)}</span>`;
      }

      row.innerHTML = `
        <div class="batch-row__head">
          <span class="batch-row__name">${escapeHtml(entry.file.name)}</span>
          <div class="batch-row__head-action">${headAction}</div>
        </div>
        <div class="batch-row__meta">Time: ${escapeHtml(timeText)} · Languages: ${escapeHtml(langText)}</div>
        ${errorText ? `<div class="batch-row__error">${escapeHtml(errorText)}</div>` : ''}
        ${previewContent}
      `;
      dom.batchResults.appendChild(row);
    });

    if (done.length > 3) {
      dom.batchResults.classList.add('batch-results--scroll');
    }
  }

  /* ── File Handling ── */

  async function fetchSlideCount(file) {
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(`${API_URL}/api/pptx-info`, { method: 'POST', body: fd });
      if (!res.ok) return null;
      const data = await res.json();
      return data.slides ?? null;
    } catch {
      return null;
    }
  }

  function buildFileEntry(file) {
    return {
      file,
      slideCount: null,
      status: FILE_STATUS.PENDING,
      error: '',
      result: null,
      outputBlob: null,
      outputName: '',
    };
  }

  async function handleFiles(files) {
    const incoming = Array.from(files || []);
    if (incoming.length === 0) return;

    const remainingSlots = MAX_FILES - uploadedFiles.length;
    if (remainingSlots <= 0) {
      alert(`You can only queue up to ${MAX_FILES} files.`);
      return;
    }

    const accepted = [];
    const errors = [];

    incoming.forEach((file) => {
      const err = validateFile(file);
      if (err) {
        errors.push(err);
        return;
      }
      accepted.push(file);
    });

    if (accepted.length === 0) {
      alert(errors.join('\n'));
      return;
    }

    if (accepted.length > remainingSlots) {
      accepted.length = remainingSlots;
      errors.push(`Only ${MAX_FILES} files are allowed. Extra files were ignored.`);
    }

    const newEntries = accepted.map(buildFileEntry);
    uploadedFiles = uploadedFiles.concat(newEntries);

    renderFileList();
    updateTranslateBtn();

    if (errors.length > 0) {
      alert(errors.join('\n'));
    }

    for (const entry of newEntries) {
      entry.slideCount = await fetchSlideCount(entry.file);
      renderFileList();
    }
  }

  function removeFile(idx) {
    const entry = uploadedFiles[idx];
    if (!entry) return;
    if (isTranslating) return;

    uploadedFiles.splice(idx, 1);
    renderFileList();
    renderBatchResults();
    refreshSummaryResults();
    updateTranslateBtn();
    hideError();
  }

  function resetRunState() {
    closePreviewModalIfOpen();
    uploadedFiles.forEach((entry) => {
      entry.status = FILE_STATUS.PENDING;
      entry.error = '';
      entry.result = null;
      entry.outputBlob = null;
      entry.outputName = '';
    });
    renderFileList();
    renderBatchResults();
    refreshSummaryResults();
  }

  /* ── Translate State ── */

  function updateTranslateBtn() {
    const isAuto = dom.sourceLang.value === 'auto';
    const ready = uploadedFiles.length > 0
      && !isTranslating
      && (isAuto || dom.sourceLang.value !== dom.targetLang.value);

    dom.translateBtn.disabled = !ready;

    if (isTranslating) {
      return;
    }

    if (ready) {
      setStatus('ready', t('status.ready'));
    } else if (uploadedFiles.length === 0) {
      setStatus('idle', t('status.waiting'));
    } else {
      setStatus('idle', t('status.selectDiff'));
    }
  }

  function setStatus(state, text) {
    dom.statusText.setAttribute('data-status', state);
    dom.statusText.textContent = text;
  }

  function wait(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function estimateFileDurationMs(entry) {
    const baseEstimate = progressState?.avgFileMs || 8500;
    const slideCount = Number.isFinite(entry?.slideCount) ? entry.slideCount : null;
    const slideBased = slideCount != null
      ? 4200 + (slideCount * 900)
      : 7600;
    const blended = Math.round((baseEstimate * 0.6) + (slideBased * 0.4));
    return Math.max(3500, Math.min(20000, blended));
  }

  function computeCurrentFileProgress() {
    if (!progressState) return 0;
    const elapsed = Date.now() - progressState.currentFileStartedAt;
    const expected = Math.max(3500, progressState.currentFileExpectedMs);

    // Eased rise: fast in the beginning, slower toward the cap.
    const eased = 1 - Math.exp(-elapsed / (expected * 0.58));
    return Math.min(0.94, eased);
  }

  function renderEstimatedProgress(forcePercent = null) {
    if (!progressState) return;

    let percent;
    if (typeof forcePercent === 'number') {
      percent = Math.round(forcePercent);
    } else {
      const filePortion = computeCurrentFileProgress();
      const raw = ((progressState.completedFiles + filePortion) / progressState.totalFiles) * 100;
      percent = Math.floor(Math.min(95, raw));
    }

    percent = Math.max(progressState.lastPercent, Math.max(0, Math.min(100, percent)));
    progressState.lastPercent = percent;
    setStatus('working', `Translating ${percent}%`);
  }

  function stopProgressTracking() {
    if (progressTimer) {
      clearInterval(progressTimer);
      progressTimer = null;
    }
    progressState = null;
  }

  function startProgressTracking(totalFiles) {
    stopProgressTracking();
    progressState = {
      totalFiles,
      completedFiles: 0,
      currentFileStartedAt: Date.now(),
      currentFileExpectedMs: 8000,
      avgFileMs: 8500,
      lastPercent: 0,
    };

    renderEstimatedProgress(0);
    progressTimer = setInterval(() => {
      renderEstimatedProgress();
    }, 140);
  }

  function beginProgressForFile(entry) {
    if (!progressState) return;
    progressState.currentFileStartedAt = Date.now();
    progressState.currentFileExpectedMs = estimateFileDurationMs(entry);
    renderEstimatedProgress();
  }

  function completeProgressForFile(elapsedMs) {
    if (!progressState) return;
    progressState.completedFiles = Math.min(progressState.totalFiles, progressState.completedFiles + 1);
    if (Number.isFinite(elapsedMs) && elapsedMs > 0) {
      progressState.avgFileMs = Math.round((progressState.avgFileMs * 0.72) + (elapsedMs * 0.28));
    }
    renderEstimatedProgress();
  }

  function resetResults() {
    closePreviewModalIfOpen();
    dom.resultStatus.textContent = '--';
    dom.resultTime.textContent = '--';
    dom.resultLangs.textContent = '--';
    dom.resultLangsRow.hidden = false;
    dom.batchResults.innerHTML = '';
    dom.downloadBtn.disabled = true;
    setPreviewButtonState(false, 'Preview unavailable');
    hideError();
  }

  function showError(msg) {
    dom.errorMessage.textContent = msg;
    dom.errorBanner.hidden = false;
  }

  function hideError() {
    dom.errorBanner.hidden = true;
    dom.errorMessage.textContent = '';
  }

  function refreshSummaryResults() {
    const total = uploadedFiles.length;
    const successes = uploadedFiles.filter((f) => f.status === FILE_STATUS.SUCCESS);
    const failures = uploadedFiles.filter((f) => f.status === FILE_STATUS.FAILED);

    if (total === 0) {
      resetResults();
      return;
    }

    const hasAnyResult = successes.length + failures.length > 0;
    if (!hasAnyResult) {
      dom.resultStatus.textContent = '--';
      dom.resultTime.textContent = '--';
      dom.resultLangs.textContent = '--';
      dom.resultLangsRow.hidden = false;
      dom.downloadBtn.disabled = true;
      setPreviewButtonState(false, 'Preview unavailable');
      return;
    }

    const totalTime = successes.reduce((sum, f) => sum + (f.result?.time || 0), 0);
    const firstLang = successes.find((f) => f.result?.langDisplay)?.result?.langDisplay || '--';
    const doneCount = successes.length + failures.length;
    const isMultiRun = doneCount > 1;

    dom.resultStatus.textContent = `${successes.length}/${total} succeeded`;
    dom.resultTime.textContent = successes.length > 0 ? formatSeconds(totalTime) : '--';
    dom.resultLangsRow.hidden = isMultiRun;
    dom.resultLangs.textContent = isMultiRun ? '--' : firstLang;

    dom.downloadBtn.disabled = successes.length === 0;
    const isSingleFileRun = uploadedFiles.length === 1;
    const singleSuccess = isSingleFileRun && successes.length === 1 && failures.length === 0;
    const previewCandidate = singleSuccess ? successes[0] : null;
    const canPreview = Boolean(previewCandidate?.result?.previewAvailable && previewCandidate?.result?.previewUrl);
    const previewReason = canPreview
      ? 'Open translated preview'
      : (isSingleFileRun
        ? (previewCandidate?.result?.previewError || 'Preview unavailable')
        : 'Use per-file Preview buttons for successful files.');
    setPreviewButtonState(canPreview, previewReason);
  }

  function setPreviewButtonState(enabled, titleText) {
    dom.previewBtn.disabled = !enabled;
    dom.previewBtn.classList.toggle('btn--preview-disabled', !enabled);
    dom.previewBtn.title = titleText || '';
  }

  async function translateOneFile(entry) {
    const formData = new FormData();
    formData.append('file', entry.file);
    formData.append('source_lang', dom.sourceLang.value);
    formData.append('target_lang', dom.targetLang.value);

    const sourceLabel = dom.sourceLang.options[dom.sourceLang.selectedIndex].text;
    const targetLabel = dom.targetLang.options[dom.targetLang.selectedIndex].text;

    const res = await fetch(`${API_URL}/api/translate`, {
      method: 'POST',
      body: formData,
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Unknown error' }));
      const msg = err.detail || `Server error ${res.status}`;
      throw new Error(msg);
    }

    const blob = await res.blob();

    const disposition = res.headers.get('content-disposition') || '';
    const match = disposition.match(/filename="?(.+?)"?$/);
    const filename = match ? match[1] : `${safeFileBase(entry.file.name)}_${dom.targetLang.value}.pptx`;

    const serverTime = res.headers.get('X-Translate-Time');
    const sourceName = res.headers.get('X-Source-Lang');
    const targetName = res.headers.get('X-Target-Lang');
    const previewAvailable = (res.headers.get('X-Preview-Available') || '').toLowerCase() === 'true';
    const previewPath = res.headers.get('X-Preview-Url') || '';
    const previewError = res.headers.get('X-Preview-Error') || '';
    const previewUrl = previewPath ? `${API_URL}${previewPath}` : '';

    return {
      blob,
      filename,
      time: serverTime ? Number(serverTime) : null,
      langDisplay: (sourceName && targetName)
        ? `${sourceName} → ${targetName}`
        : `${sourceLabel} → ${targetLabel}`,
      previewAvailable,
      previewUrl,
      previewError,
    };
  }

  async function handleTranslate() {
    if (dom.translateBtn.disabled || isTranslating) return;

    isTranslating = true;
    hideError();
    resetRunState();
    updateTranslateBtn();

    const total = uploadedFiles.length;
    startProgressTracking(total);

    try {
      for (let i = 0; i < uploadedFiles.length; i += 1) {
        const entry = uploadedFiles[i];
        entry.status = FILE_STATUS.TRANSLATING;
        renderFileList();
        beginProgressForFile(entry);

        const fileStartedAt = Date.now();

        try {
          const result = await translateOneFile(entry);
          entry.status = FILE_STATUS.SUCCESS;
          entry.result = {
            time: result.time,
            langDisplay: result.langDisplay,
            previewAvailable: result.previewAvailable,
            previewUrl: result.previewUrl,
            previewError: result.previewError,
          };
          entry.outputBlob = result.blob;
          entry.outputName = result.filename;
        } catch (err) {
          entry.status = FILE_STATUS.FAILED;
          entry.error = err.message || 'Translation failed';
        } finally {
          completeProgressForFile(Date.now() - fileStartedAt);
        }

        renderFileList();
        renderBatchResults();
        refreshSummaryResults();
      }

      const successes = uploadedFiles.filter((f) => f.status === FILE_STATUS.SUCCESS).length;
      if (successes === total && total > 0) {
        renderEstimatedProgress(100);
        stopProgressTracking();
        await wait(320);
        setStatus('success', 'Completed');
      } else if (successes > 0) {
        stopProgressTracking();
        setStatus('success', 'Completed with some failures');
        showError('Some files failed. Check per-file results below.');
      } else {
        stopProgressTracking();
        setStatus('error', 'Failed');
        showError('All files failed. Check per-file results below.');
      }
    } finally {
      stopProgressTracking();
      isTranslating = false;
      updateTranslateBtn();
      renderFileList();
    }
  }

  async function handleDownload() {
    const successes = uploadedFiles.filter((f) => f.status === FILE_STATUS.SUCCESS && f.outputBlob);
    if (successes.length === 0) return;

    if (successes.length === 1) {
      triggerDownload(successes[0].outputBlob, successes[0].outputName || 'translated.pptx');
      return;
    }

    if (window.JSZip) {
      const zip = new JSZip();
      successes.forEach((f) => {
        zip.file(f.outputName || `${safeFileBase(f.file.name)}_${dom.targetLang.value}.pptx`, f.outputBlob);
      });
      const zipBlob = await zip.generateAsync({ type: 'blob' });
      triggerDownload(zipBlob, `translated_batch_${new Date().toISOString().slice(0, 10)}.zip`);
      return;
    }

    // Low-risk fallback if JSZip is unavailable.
    for (const file of successes) {
      triggerDownload(file.outputBlob, file.outputName || 'translated.pptx');
    }
  }

  function clearPreviewLoadTimer() {
    if (!previewLoadTimer) return;
    clearTimeout(previewLoadTimer);
    previewLoadTimer = null;
  }

  function setPreviewModalMessage(message, isError = false) {
    if (!dom.previewModalMessage) return;

    if (!message) {
      dom.previewModalMessage.hidden = true;
      dom.previewModalMessage.textContent = '';
      dom.previewModalMessage.classList.remove('preview-modal__message--error');
      return;
    }

    dom.previewModalMessage.hidden = false;
    dom.previewModalMessage.textContent = message;
    dom.previewModalMessage.classList.toggle('preview-modal__message--error', isError);
  }

  function clearPreviewModalState() {
    previewLoadToken += 1;
    clearPreviewLoadTimer();
    setPreviewModalMessage('');

    if (dom.previewModalFrameWrap) {
      dom.previewModalFrameWrap.hidden = true;
    }

    if (dom.previewModalFrame) {
      dom.previewModalFrame.onload = null;
      dom.previewModalFrame.onerror = null;
      dom.previewModalFrame.removeAttribute('src');
    }

    if (dom.previewModalTitle) {
      dom.previewModalTitle.textContent = 'Preview';
    }
  }

  function closePreviewModalIfOpen() {
    if (!dom.previewModal || !dom.previewModal.classList.contains('is-open')) return;
    closeModal(dom.previewModal);
  }

  async function getPreviewErrorMessage(res) {
    const fallback = 'Preview is unavailable for this file.';
    const contentType = (res.headers.get('content-type') || '').toLowerCase();

    if (contentType.includes('application/json')) {
      const payload = await res.json().catch(() => null);
      if (payload && typeof payload.detail === 'string' && payload.detail.trim()) {
        return payload.detail.trim();
      }
      return fallback;
    }

    const text = await res.text().catch(() => '');
    return text.trim() || fallback;
  }

  async function verifyPreviewUrl(previewUrl) {
    const res = await fetch(previewUrl, {
      method: 'HEAD',
      cache: 'no-store',
    });

    if (res.status === 405) {
      return;
    }

    if (!res.ok) {
      throw new Error(await getPreviewErrorMessage(res));
    }

    const contentType = (res.headers.get('content-type') || '').toLowerCase();
    if (contentType && !contentType.includes('application/pdf')) {
      throw new Error('Preview file is unavailable.');
    }
  }

  async function openPreviewModalForEntry(entry) {
    const previewUrl = entry?.result?.previewUrl;
    if (!entry?.result?.previewAvailable || !previewUrl) {
      showError(entry?.result?.previewError || 'Preview is unavailable for this file.');
      return;
    }

    hideError();
    openModal('preview-modal');

    const displayName = entry.outputName || entry.file?.name || 'Translated file';
    if (dom.previewModalTitle) {
      dom.previewModalTitle.textContent = `Preview`;
    }

    setPreviewModalMessage('Loading preview...');
    if (dom.previewModalFrameWrap) {
      dom.previewModalFrameWrap.hidden = true;
    }

    const loadToken = ++previewLoadToken;
    clearPreviewLoadTimer();

    try {
      await verifyPreviewUrl(previewUrl);
    } catch (err) {
      if (loadToken !== previewLoadToken) return;
      const message = err?.message || 'Preview is unavailable for this file.';
      setPreviewModalMessage(message, true);
      return;
    }

    if (!dom.previewModalFrame) {
      setPreviewModalMessage('Your browser cannot display inline preview in this environment.', true);
      return;
    }

    dom.previewModalFrame.onload = () => {
      if (loadToken !== previewLoadToken) return;
      clearPreviewLoadTimer();
      setPreviewModalMessage('');
    };

    dom.previewModalFrame.onerror = () => {
      if (loadToken !== previewLoadToken) return;
      clearPreviewLoadTimer();
      setPreviewModalMessage(
        'Preview failed to load in this browser. Download still works for the translated .pptx file.',
        true,
      );
      if (dom.previewModalFrameWrap) {
        dom.previewModalFrameWrap.hidden = true;
      }
    };

    if (dom.previewModalFrameWrap) {
      dom.previewModalFrameWrap.hidden = false;
    }

    const inlineUrl = `${previewUrl}${previewUrl.includes('?') ? '&' : '?'}inline=1&ts=${Date.now()}`;
    dom.previewModalFrame.src = inlineUrl;

    previewLoadTimer = setTimeout(() => {
      if (loadToken !== previewLoadToken) return;
      setPreviewModalMessage(
        'If preview does not appear, your browser may block inline PDF display. You can still use Download.',
        true,
      );
    }, 9000);
  }

  /* ── Modals ── */

  function openModal(id) {
    const overlay = document.getElementById(id);
    if (!overlay) return;
    overlay.classList.add('is-open');
    overlay.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
  }

  function closeModal(overlay) {
    overlay.classList.remove('is-open');
    overlay.setAttribute('aria-hidden', 'true');
    document.body.style.overflow = '';
    if (overlay.id === 'preview-modal') {
      clearPreviewModalState();
    }
  }

  function initModals() {
    document.querySelectorAll('[data-modal]').forEach((trigger) => {
      trigger.addEventListener('click', (e) => {
        e.preventDefault();
        openModal(trigger.dataset.modal);
      });
    });

    document.querySelectorAll('.modal-overlay').forEach((overlay) => {
      overlay.addEventListener('click', (e) => {
        if (e.target === overlay) closeModal(overlay);
      });

      const closeBtn = overlay.querySelector('.modal__close');
      if (closeBtn) closeBtn.addEventListener('click', () => closeModal(overlay));
    });

    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      const open = document.querySelector('.modal-overlay.is-open');
      if (open) closeModal(open);
    });
  }

  /* ── Event Binding ── */

  function initUILangToggle() {
    UI_LANGUAGES.forEach((l) => {
      const opt = document.createElement('option');
      opt.value = l.code;
      opt.textContent = l.name;
      dom.uiLangToggle.appendChild(opt);
    });

    const stored = getStoredUILang();
    dom.uiLangToggle.value = UI_STRINGS[stored] ? stored : 'en';

    dom.uiLangToggle.addEventListener('change', () => {
      setUILanguage(dom.uiLangToggle.value);
      const autoOpt = dom.sourceLang.querySelector('option[value="auto"]');
      if (autoOpt) autoOpt.textContent = t('lang.autodetect');
      renderFileList();
      renderBatchResults();
      updateTranslateBtn();
    });

    setUILanguage(dom.uiLangToggle.value);
  }

  async function init() {
    applyTheme(getStoredTheme());
    initUILangToggle();
    await loadLanguages();

    dom.themeToggle.addEventListener('click', toggleTheme);
    dom.swapBtn.addEventListener('click', swapLanguages);
    initModals();

    dom.sourceLang.addEventListener('change', updateTranslateBtn);
    dom.targetLang.addEventListener('change', updateTranslateBtn);

    dom.dropzone.addEventListener('click', () => dom.fileInput.click());
    dom.dropzone.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        dom.fileInput.click();
      }
    });

    dom.fileInput.addEventListener('change', (e) => {
      handleFiles(e.target.files);
      e.target.value = '';
    });

    dom.dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dom.dropzone.classList.add('dropzone--active');
    });
    dom.dropzone.addEventListener('dragleave', () => {
      dom.dropzone.classList.remove('dropzone--active');
    });
    dom.dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dom.dropzone.classList.remove('dropzone--active');
      handleFiles(e.dataTransfer.files);
    });

    dom.fileList.addEventListener('click', (e) => {
      const btn = e.target.closest('.file-card__remove');
      if (!btn) return;
      const idx = parseInt(btn.dataset.index, 10);
      removeFile(idx);
    });

    dom.batchResults.addEventListener('click', (e) => {
      const btn = e.target.closest('.batch-row__preview-btn');
      if (!btn) return;
      const idx = Number.parseInt(btn.dataset.previewIndex, 10);
      const entry = uploadedFiles[idx];
      if (!entry) return;
      openPreviewModalForEntry(entry);
    });

    dom.errorDismiss.addEventListener('click', hideError);
    dom.translateBtn.addEventListener('click', handleTranslate);
    dom.downloadBtn.addEventListener('click', handleDownload);
    dom.previewBtn.addEventListener('click', (e) => {
      e.preventDefault();
      const successes = uploadedFiles.filter((f) => f.status === FILE_STATUS.SUCCESS);
      if (successes.length !== 1) {
        showError('Preview is available only when exactly one file succeeds.');
        return;
      }
      const single = successes[0];
      openPreviewModalForEntry(single);
    });

    updateTranslateBtn();
  }

  document.addEventListener('DOMContentLoaded', init);
})();
