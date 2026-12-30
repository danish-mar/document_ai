(() => {
  const state = {
    mode: 'general',
    docId: null,
    documents: [],
    messages: [],
    activeCitations: [],
    highlightedCitation: null,
    models: [],
    settings: {
      model_id: 'cohere/aya-expanse-32b',
      top_k: 8,
      temperature: 0.2,
      has_api_key: false,
      api_key_masked: '',
    },
    selectedModelId: 'cohere/aya-expanse-32b',
    sending: false,
  };

  const el = {
    btnModeGeneral: document.getElementById('btn-mode-general'),
    btnModeAllDocs: document.getElementById('btn-mode-all-docs'),
    dropzone: document.getElementById('dropzone'),
    fileInput: document.getElementById('file-input'),
    uploadStatus: document.getElementById('upload-status'),
    documentList: document.getElementById('document-list'),
    docCountBadge: document.getElementById('doc-count-badge'),
    keyStatusDot: document.getElementById('key-status-dot'),
    sidebarModelLabel: document.getElementById('sidebar-model-label'),
    headerModelName: document.getElementById('header-model-name'),
    btnHeaderModel: document.getElementById('btn-header-model'),
    activeScopeTitle: document.getElementById('active-scope-title'),
    activeModeBadge: document.getElementById('active-mode-badge'),
    activeScopeSubtitle: document.getElementById('active-scope-subtitle'),
    chatMessages: document.getElementById('chat-messages'),
    chatForm: document.getElementById('chat-form'),
    chatInput: document.getElementById('chat-input'),
    btnSend: document.getElementById('btn-send'),
    btnClearChat: document.getElementById('btn-clear-chat'),
    btnToggleInspector: document.getElementById('btn-toggle-inspector'),
    btnCloseInspector: document.getElementById('btn-close-inspector'),
    citationInspector: document.getElementById('citation-inspector'),
    citationList: document.getElementById('citation-list'),
    citationCountBadge: document.getElementById('citation-count-badge'),
    settingsModal: document.getElementById('settings-modal'),
    btnOpenSettings: document.getElementById('btn-open-settings'),
    btnCloseSettings: document.getElementById('btn-close-settings'),
    btnCancelSettings: document.getElementById('btn-cancel-settings'),
    btnSaveSettings: document.getElementById('btn-save-settings'),
    settingsSaveStatus: document.getElementById('settings-save-status'),
    inputApiKey: document.getElementById('input-api-key'),
    apiKeyBadge: document.getElementById('api-key-badge'),
    btnCheckUsage: document.getElementById('btn-check-usage'),
    usageOutput: document.getElementById('usage-output'),
    btnRefreshModels: document.getElementById('btn-refresh-models'),
    modelSearch: document.getElementById('model-search'),
    modelTierFilter: document.getElementById('model-tier-filter'),
    modelList: document.getElementById('model-list'),
    inputTopK: document.getElementById('input-top-k'),
    labelTopK: document.getElementById('label-top-k'),
    inputTemperature: document.getElementById('input-temperature'),
    labelTemperature: document.getElementById('label-temperature'),
  };

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatAssistantContent(text, messageIndex) {
    let sanitizedHtml = '';
    if (window.marked && window.DOMPurify) {
      const rawHtml = window.marked.parse(String(text), { gfm: true, breaks: true });
      sanitizedHtml = window.DOMPurify.sanitize(rawHtml);
    } else {
      sanitizedHtml = escapeHtml(text).replace(/\n/g, '<br />');
    }

    const container = document.createElement('div');
    container.innerHTML = sanitizedHtml;

    const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
    const textNodes = [];
    let node;
    while ((node = walker.nextNode())) {
      const parentTag = node.parentElement ? node.parentElement.tagName : '';
      if (parentTag !== 'CODE' && parentTag !== 'PRE' && /\[\d+\]/.test(node.nodeValue)) {
        textNodes.push(node);
      }
    }

    for (const tNode of textNodes) {
      const span = document.createElement('span');
      span.innerHTML = escapeHtml(tNode.nodeValue).replace(/\[(\d+)\]/g, (_, num) => {
        return `<button type="button" data-msg-idx="${messageIndex}" data-citation="${num}" class="citation-pill wal-pill mx-0.5 inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-semibold transition">[${num}]</button>`;
      });
      tNode.replaceWith(...span.childNodes);
    }

    return container.innerHTML;
  }

  async function api(url, options = {}) {
    const res = await fetch(url, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }

  async function init() {
    bindEvents();
    await Promise.all([loadSettings(), loadDocuments()]);
    await loadMessages();
  }

  function bindEvents() {
    el.btnModeGeneral.addEventListener('click', () => switchScope('general', null));
    el.btnModeAllDocs.addEventListener('click', () => switchScope('all_docs', null));

    el.fileInput.addEventListener('change', (e) => {
      if (e.target.files.length > 0) {
        uploadFile(e.target.files[0]);
        e.target.value = '';
      }
    });

    el.dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      el.dropzone.classList.add('bg-white/10');
    });
    el.dropzone.addEventListener('dragleave', () => {
      el.dropzone.classList.remove('bg-white/10');
    });
    el.dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      el.dropzone.classList.remove('bg-white/10');
      if (e.dataTransfer.files.length > 0) uploadFile(e.dataTransfer.files[0]);
    });

    el.chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      sendMessage();
    });

    el.chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    });

    el.btnClearChat.addEventListener('click', clearActiveChat);
    el.btnToggleInspector.addEventListener('click', () => openInspector(null));
    el.btnCloseInspector.addEventListener('click', closeInspector);

    el.btnOpenSettings.addEventListener('click', openSettings);
    el.btnHeaderModel.addEventListener('click', openSettings);
    el.btnCloseSettings.addEventListener('click', closeSettings);
    el.btnCancelSettings.addEventListener('click', closeSettings);
    el.btnSaveSettings.addEventListener('click', saveSettings);
    el.btnRefreshModels.addEventListener('click', () => loadModels(true));
    el.btnCheckUsage.addEventListener('click', checkUsage);
    el.modelSearch.addEventListener('input', renderModelList);
    el.modelTierFilter.addEventListener('change', renderModelList);
    el.inputTopK.addEventListener('input', () => {
      el.labelTopK.textContent = el.inputTopK.value;
    });
    el.inputTemperature.addEventListener('input', () => {
      el.labelTemperature.textContent = el.inputTemperature.value;
    });
  }

  function openInspector(citationNum) {
    if (citationNum !== null) state.highlightedCitation = citationNum;
    renderCitations();
    el.citationInspector.classList.remove('hidden');
    el.citationInspector.classList.add('flex');
  }

  function closeInspector() {
    el.citationInspector.classList.add('hidden');
    el.citationInspector.classList.remove('flex');
  }

  async function loadSettings() {
    try {
      const data = await api('/api/settings');
      state.settings = data.settings;
      state.selectedModelId = data.settings.model_id;
      updateSettingsUI();
    } catch (err) {
      console.error(err);
    }
  }

  function updateSettingsUI() {
    const s = state.settings;
    el.sidebarModelLabel.textContent = s.model_id;
    el.headerModelName.textContent = s.model_id.split('/').pop();
    el.keyStatusDot.className = s.has_api_key
      ? 'h-2 w-2 rounded-full bg-emerald-400'
      : 'h-2 w-2 rounded-full bg-amber-400';
    el.keyStatusDot.title = s.has_api_key
      ? `API Key configured (${s.api_key_masked})`
      : 'No xKiro API Key configured';
    el.apiKeyBadge.textContent = s.has_api_key
      ? `Configured (${s.api_key_masked})`
      : 'Not configured';
    el.inputTopK.value = s.top_k;
    el.labelTopK.textContent = s.top_k;
    el.inputTemperature.value = s.temperature;
    el.labelTemperature.textContent = s.temperature;
  }

  async function loadDocuments() {
    const data = await api('/api/documents');
    state.documents = data.documents || [];
    el.docCountBadge.textContent = String(state.documents.length);
    renderDocumentList();
  }

  function renderDocumentList() {
    if (state.documents.length === 0) {
      el.documentList.innerHTML =
        '<div class="wal-muted px-2 py-4 text-center text-xs">No documents yet.</div>';
      return;
    }

    el.documentList.innerHTML = state.documents
      .map((doc) => {
        const active = state.mode === 'document' && state.docId === doc.id;
        return `
          <div class="group flex items-center gap-2 rounded-lg px-2.5 py-2 text-xs transition ${
            active ? 'bg-white/10 font-medium' : 'hover:bg-white/5'
          }">
            <button type="button" data-doc-id="${doc.id}" class="doc-select-btn min-w-0 flex-1 text-left">
              <div class="truncate">${escapeHtml(doc.filename)}</div>
              <div class="wal-muted text-[10px]">${doc.page_count} pg · ${doc.chunk_count} chunks</div>
            </button>
            <button type="button" data-delete-id="${doc.id}" title="Delete" class="doc-delete-btn wal-muted hidden rounded p-1 hover:text-rose-300 group-hover:inline-flex">
              ✕
            </button>
          </div>
        `;
      })
      .join('');

    el.documentList.querySelectorAll('.doc-select-btn').forEach((btn) => {
      btn.addEventListener('click', () => switchScope('document', Number(btn.dataset.docId)));
    });
    el.documentList.querySelectorAll('.doc-delete-btn').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        deleteDoc(Number(btn.dataset.deleteId));
      });
    });
  }

  async function uploadFile(file) {
    el.uploadStatus.classList.remove('hidden');
    el.uploadStatus.textContent = `Indexing ${file.name}...`;
    const formData = new FormData();
    formData.append('file', file);

    try {
      const data = await api('/api/documents/upload', { method: 'POST', body: formData });
      el.uploadStatus.textContent = `Ready: ${data.document.filename}`;
      await loadDocuments();
      await switchScope('document', data.document.id);
    } catch (err) {
      el.uploadStatus.textContent = `Error: ${err.message}`;
    }
  }

  async function deleteDoc(docId) {
    await api(`/api/documents/${docId}`, { method: 'DELETE' });
    if (state.mode === 'document' && state.docId === docId) {
      state.mode = 'general';
      state.docId = null;
    }
    await loadDocuments();
    await loadMessages();
  }

  async function switchScope(mode, docId) {
    state.mode = mode;
    state.docId = docId;
    state.highlightedCitation = null;
    closeInspector();
    updateScopeHeader();
    renderDocumentList();
    await loadMessages();
  }

  function updateScopeHeader() {
    el.btnModeGeneral.classList.toggle('bg-white/10', state.mode === 'general');
    el.btnModeAllDocs.classList.toggle('bg-white/10', state.mode === 'all_docs');

    if (state.mode === 'general') {
      el.activeScopeTitle.textContent = 'General AI Chat';
      el.activeModeBadge.textContent = 'LLM Mode';
      el.activeScopeSubtitle.textContent = '';
      el.chatInput.placeholder = 'Ask anything...';
    } else if (state.mode === 'all_docs') {
      el.activeScopeTitle.textContent = 'All Documents';
      el.activeModeBadge.textContent = 'Cited';
      el.activeScopeSubtitle.textContent = 'Cross-document grounded answers';
      el.chatInput.placeholder = 'Ask across all uploaded documents...';
    } else {
      const doc = state.documents.find((d) => d.id === state.docId);
      el.activeScopeTitle.textContent = doc ? doc.filename : 'Document';
      el.activeModeBadge.textContent = 'Cited';
      el.activeScopeSubtitle.textContent = doc ? `${doc.page_count} pg · ${doc.chunk_count} chunks` : '';
      el.chatInput.placeholder = 'Ask about this document...';
    }
  }

  async function loadMessages() {
    updateScopeHeader();
    let url = '/api/chat/general/messages';
    if (state.mode === 'all_docs') url = '/api/documents/0/messages';
    else if (state.mode === 'document' && state.docId) url = `/api/documents/${state.docId}/messages`;

    const data = await api(url);
    state.messages = data.messages || [];
    renderMessages();

    const lastWithCitations = [...state.messages]
      .reverse()
      .find((m) => m.role === 'assistant' && m.citations && m.citations.length > 0);
    state.activeCitations = lastWithCitations ? lastWithCitations.citations : [];
    updateSourcesButton();
  }

  function updateSourcesButton() {
    el.citationCountBadge.textContent = String(state.activeCitations.length);
    el.btnToggleInspector.classList.toggle('hidden', state.activeCitations.length === 0);
  }

  function renderMessages() {
    if (state.messages.length === 0) {
      const hint =
        state.mode === 'general'
          ? 'Ask anything—responses stream live from your selected xKiro model.'
          : 'Ask a question about your document. Claims are cited with clickable [1] sources.';
      el.chatMessages.innerHTML = `
        <div class="wal-surface wal-border mx-auto mt-16 max-w-md rounded-2xl border p-6 text-center">
          <div class="text-xl">${state.mode === 'general' ? '💬' : '🔍'}</div>
          <p class="wal-muted mt-2 text-xs leading-relaxed">${hint}</p>
        </div>
      `;
      return;
    }

    el.chatMessages.innerHTML = state.messages
      .map((msg, idx) => {
        if (msg.role === 'user') {
          return `
            <div class="mx-auto flex max-w-3xl justify-end">
              <div class="wal-accent-bg max-w-[78%] rounded-2xl rounded-tr-sm px-4 py-2.5 text-sm font-medium">
                ${escapeHtml(msg.content).replace(/\n/g, '<br />')}
              </div>
            </div>
          `;
        }
        const citationCount = (msg.citations || []).filter((c) => c.cited).length;
        const streamingCursor = msg._streaming
          ? '<span class="ml-1 inline-block h-3.5 w-1.5 animate-pulse bg-[var(--wal-accent)] align-middle"></span>'
          : '';
        return `
          <div class="mx-auto flex max-w-3xl justify-start">
            <div class="wal-surface wal-border max-w-[88%] rounded-2xl rounded-tl-sm border px-4 py-3 text-sm leading-relaxed">
              <div class="msg-body md-body">${formatAssistantContent(msg.content, idx)}${streamingCursor}</div>
              ${
                !msg._streaming
                  ? `<div class="wal-border wal-muted mt-2 flex flex-wrap items-center gap-2 border-t pt-2 text-[11px]">
                      <span>${escapeHtml(msg.model_used || state.settings.model_id)}</span>
                      ${
                        msg.citations && msg.citations.length > 0
                          ? `<button type="button" data-inspect-msg="${idx}" class="inspect-msg-btn wal-pill rounded px-2 py-0.5 text-[10px]">${citationCount} cited · ${msg.citations.length} sources</button>`
                          : ''
                      }
                    </div>`
                  : ''
              }
            </div>
          </div>
        `;
      })
      .join('');

    bindMessageInteractions();
    el.chatMessages.scrollTop = el.chatMessages.scrollHeight;
  }

  function bindMessageInteractions() {
    el.chatMessages.querySelectorAll('.citation-pill').forEach((pill) => {
      pill.addEventListener('click', () => {
        const msg = state.messages[Number(pill.dataset.msgIdx)];
        if (msg && msg.citations) {
          state.activeCitations = msg.citations;
          updateSourcesButton();
          openInspector(Number(pill.dataset.citation));
        }
      });
    });

    el.chatMessages.querySelectorAll('.inspect-msg-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const msg = state.messages[Number(btn.dataset.inspectMsg)];
        if (msg && msg.citations) {
          state.activeCitations = msg.citations;
          updateSourcesButton();
          openInspector(null);
        }
      });
    });
  }

  function renderCitations() {
    el.citationCountBadge.textContent = String(state.activeCitations.length);
    if (state.activeCitations.length === 0) {
      el.citationList.innerHTML =
        '<div class="wal-muted p-4 text-center text-xs">No citations available.</div>';
      return;
    }

    el.citationList.innerHTML = state.activeCitations
      .map((c) => {
        const hi = state.highlightedCitation === c.citation;
        return `
          <div id="citation-card-${c.citation}" class="wal-border rounded-xl border p-3 text-xs transition ${
            hi ? 'bg-white/10 ring-1 ring-[var(--wal-accent)]' : 'bg-black/20'
          }">
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold">
                <span class="wal-pill mr-1 rounded px-1.5 py-0.5 text-[10px]">[${c.citation}]</span>
                ${escapeHtml(c.filename)}
              </span>
              ${
                c.cited
                  ? '<span class="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-300">Cited</span>'
                  : '<span class="wal-muted text-[10px]">Context</span>'
              }
            </div>
            <div class="wal-muted mt-1 text-[11px]">Page ${c.page_number} · ${escapeHtml(c.section_label || '')}</div>
            <p class="mt-2 whitespace-pre-wrap leading-relaxed opacity-90">${escapeHtml(c.excerpt)}</p>
          </div>
        `;
      })
      .join('');

    if (state.highlightedCitation !== null) {
      const target = document.getElementById(`citation-card-${state.highlightedCitation}`);
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  async function sendMessage() {
    const question = el.chatInput.value.trim();
    if (!question || state.sending) return;

    state.sending = true;
    el.btnSend.disabled = true;
    el.chatInput.value = '';

    state.messages.push({ role: 'user', content: question, citations: [] });
    const assistantDraft = {
      role: 'assistant',
      content: '',
      citations: [],
      model_used: state.settings.model_id,
      _streaming: true,
    };
    state.messages.push(assistantDraft);
    renderMessages();

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode: state.mode, doc_id: state.docId, question }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.error || `Request failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split('\n\n');
        buffer = frames.pop() || '';

        for (const frame of frames) {
          const lines = frame.split('\n');
          let eventType = 'message';
          let dataStr = '';
          for (const line of lines) {
            if (line.startsWith('event:')) eventType = line.slice(6).trim();
            else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
          }
          if (!dataStr) continue;
          const payload = JSON.parse(dataStr);

          if (eventType === 'meta') {
            assistantDraft.model_used = payload.model_used;
            if (payload.citations) {
              state.activeCitations = payload.citations;
              updateSourcesButton();
            }
          } else if (eventType === 'token') {
            assistantDraft.content += payload.delta;
            renderMessages();
          } else if (eventType === 'done') {
            state.messages.splice(state.messages.length - 2, 2, payload.user_message, payload.assistant_message);
            state.activeCitations = payload.assistant_message.citations || [];
            updateSourcesButton();
            renderMessages();
          } else if (eventType === 'error') {
            throw new Error(payload.error || 'Streaming error');
          }
        }
      }
    } catch (err) {
      assistantDraft._streaming = false;
      assistantDraft.content = `Error: ${err.message}`;
      renderMessages();
    } finally {
      state.sending = false;
      el.btnSend.disabled = false;
    }
  }

  async function clearActiveChat() {
    let url = '/api/chat/general/messages';
    if (state.mode === 'all_docs') url = '/api/documents/0/messages';
    else if (state.mode === 'document' && state.docId) url = `/api/documents/${state.docId}/messages`;

    await api(url, { method: 'DELETE' });
    state.messages = [];
    state.activeCitations = [];
    state.highlightedCitation = null;
    closeInspector();
    updateSourcesButton();
    renderMessages();
  }

  async function openSettings() {
    el.settingsSaveStatus.textContent = '';
    el.usageOutput.classList.add('hidden');
    el.settingsModal.classList.remove('hidden');
    el.settingsModal.classList.add('flex');
    if (state.models.length === 0) await loadModels(false);
    else renderModelList();
  }

  function closeSettings() {
    el.settingsModal.classList.add('hidden');
    el.settingsModal.classList.remove('flex');
  }

  async function loadModels(forceRefresh = false) {
    el.modelList.innerHTML = '<div class="wal-muted py-4 text-center text-xs">Loading models...</div>';
    try {
      const data = await api(`/api/models${forceRefresh ? '?refresh=1' : ''}`);
      state.models = data.models || [];
      renderModelList();
    } catch (err) {
      el.modelList.innerHTML = `<div class="py-4 text-center text-xs text-rose-300">${escapeHtml(err.message)}</div>`;
    }
  }

  function renderModelList() {
    const q = el.modelSearch.value.trim().toLowerCase();
    const tier = el.modelTierFilter.value;
    const filtered = state.models.filter((m) => {
      if (tier !== 'all' && m.access_tier !== tier) return false;
      if (!q) return true;
      return (
        m.id.toLowerCase().includes(q) ||
        m.display_name.toLowerCase().includes(q) ||
        m.owned_by.toLowerCase().includes(q)
      );
    });

    if (filtered.length === 0) {
      el.modelList.innerHTML = '<div class="wal-muted py-4 text-center text-xs">No matching models.</div>';
      return;
    }

    el.modelList.innerHTML = filtered
      .map((m) => {
        const selected = state.selectedModelId === m.id;
        const ctx = m.context_length ? `${Math.round(m.context_length / 1000)}K` : '';
        return `
          <button
            type="button"
            data-model-id="${escapeHtml(m.id)}"
            class="model-option-btn wal-border flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-xs transition ${
              selected ? 'bg-white/10 ring-1 ring-[var(--wal-accent)]' : 'hover:bg-white/5'
            }"
          >
            <div class="min-w-0 flex-1 pr-2">
              <div class="truncate font-medium">${escapeHtml(m.display_name)}</div>
              <div class="wal-muted truncate text-[11px]">${escapeHtml(m.id)}</div>
            </div>
            <div class="flex shrink-0 items-center gap-1.5 text-[10px]">
              ${ctx ? `<span class="wal-muted">${ctx}</span>` : ''}
              <span class="wal-pill rounded-full px-2 py-0.5">${escapeHtml(m.access_tier)}</span>
            </div>
          </button>
        `;
      })
      .join('');

    el.modelList.querySelectorAll('.model-option-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedModelId = btn.dataset.modelId;
        renderModelList();
      });
    });
  }

  async function saveSettings() {
    const payload = {
      model_id: state.selectedModelId,
      top_k: Number(el.inputTopK.value),
      temperature: Number(el.inputTemperature.value),
    };
    const keyVal = el.inputApiKey.value.trim();
    if (keyVal) payload.api_key = keyVal;

    try {
      const data = await api('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      state.settings = data.settings;
      el.inputApiKey.value = '';
      updateSettingsUI();
      el.settingsSaveStatus.textContent = 'Saved!';
    } catch (err) {
      el.settingsSaveStatus.textContent = `Error: ${err.message}`;
    }
  }

  async function checkUsage() {
    el.usageOutput.classList.remove('hidden');
    el.usageOutput.textContent = 'Checking usage...';
    try {
      const data = await api('/api/usage');
      el.usageOutput.textContent = JSON.stringify(data.usage, null, 2);
    } catch (err) {
      el.usageOutput.textContent = `Error: ${err.message}`;
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
