const messagesEl = document.getElementById('messages');
const form = document.getElementById('chat-form');
const input = document.getElementById('message-input');
const modeSelect = document.getElementById('mode-select');
const modelSelect = document.getElementById('model-select');
const modeDescription = document.getElementById('mode-description');
const clearButton = document.getElementById('clear-chat');
const kbEditor = document.getElementById('kb-editor');
const kbStatus = document.getElementById('kb-status');
const saveKbButton = document.getElementById('save-kb');
const reloadKbButton = document.getElementById('reload-kb');
const uploadDocsForm = document.getElementById('upload-docs-form');
const uploadCsvForm = document.getElementById('upload-csv-form');
const reloadDatasetButton = document.getElementById('reload-dataset');
const datasetMeta = document.getElementById('dataset-meta');
const datasetPreview = document.getElementById('dataset-preview');
const wsProtocol = window.location.protocol === 'https:' ? 'wss' : 'ws';
const ws = new WebSocket(`${wsProtocol}://${window.location.host}/init`);

const historyByMode = {
  chat: [],
  rag: [],
  agentia: [],
};
let currentAssistant = null;
let config = null;

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

function getCurrentMode() {
  return modeSelect.value || 'rag';
}

function getCurrentModel() {
  return modelSelect.value || '';
}

function addMessage(role, html, mode = getCurrentMode(), model = getCurrentModel()) {
  const div = document.createElement('article');
  div.className = `message ${role}`;
  const meta = document.createElement('div');
  meta.className = 'message-meta';
  meta.innerHTML = role === 'assistant'
    ? `<span class="badge">${mode.toUpperCase()}</span><span class="muted small-text">${escapeHtml(model)}</span>`
    : `<span class="badge user-badge">TÚ</span>`;
  div.appendChild(meta);
  const content = document.createElement('div');
  content.className = 'message-content';
  content.innerHTML = html;
  div.appendChild(content);
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return div;
}

function renderHistory() {
  messagesEl.innerHTML = '';
  const mode = getCurrentMode();
  (historyByMode[mode] || []).forEach((msg) => {
    addMessage(
      msg.role === 'assistant' ? 'assistant' : 'user',
      escapeHtml(msg.content).replace(/\n/g, '<br>'),
      mode,
      msg.model || getCurrentModel()
    );
  });
}

function updateModeDescription() {
  if (!config) return;
  const selected = getCurrentMode();
  const item = config.available_modes.find((m) => m.id === selected);
  modeDescription.textContent = item ? item.description : '';
}

async function loadConfig() {
  const response = await fetch('/config');
  config = await response.json();

  modeSelect.innerHTML = '';
  config.available_modes.forEach((mode) => {
    const option = document.createElement('option');
    option.value = mode.id;
    option.textContent = mode.label;
    modeSelect.appendChild(option);
  });

  modelSelect.innerHTML = '';
  (config.models || []).forEach((model) => {
    const option = document.createElement('option');
    option.value = model.id;
    option.textContent = model.label;
    modelSelect.appendChild(option);
  });

  const savedMode = localStorage.getItem('app_mode');
  const savedModel = localStorage.getItem('app_model');
  modeSelect.value = savedMode || config.default_mode || 'rag';
  modelSelect.value = savedModel || config.default_model || (config.models?.[0]?.id ?? '');
  updateModeDescription();
  renderHistory();
}

async function loadKnowledgeBase() {
  const response = await fetch('/knowledge-base');
  const data = await response.json();
  kbEditor.value = data.text || '';
  kbStatus.textContent = `Documentos actuales: ${data.count}`;
}

function renderDatasetPreview(rows) {
  datasetPreview.innerHTML = '';
  if (!rows || rows.length === 0) {
    datasetPreview.innerHTML = '<tr><td class="muted">No hay datos para mostrar.</td></tr>';
    return;
  }
  const columns = Object.keys(rows[0]);
  const thead = document.createElement('thead');
  thead.innerHTML = `<tr>${columns.map((c) => `<th>${escapeHtml(c)}</th>`).join('')}</tr>`;
  datasetPreview.appendChild(thead);
  const tbody = document.createElement('tbody');
  rows.forEach((row) => {
    const tr = document.createElement('tr');
    tr.innerHTML = columns.map((c) => `<td>${escapeHtml(String(row[c] ?? ''))}</td>`).join('');
    tbody.appendChild(tr);
  });
  datasetPreview.appendChild(tbody);
}

async function loadDatasetInfo() {
  const response = await fetch('/dataset-info');
  const data = await response.json();
  datasetMeta.textContent = `${data.filename} · Columnas: ${(data.columns || []).join(', ') || 'sin detectar'}`;
  renderDatasetPreview(data.preview || []);
}

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  const mode = data.mode || getCurrentMode();
  if (data.action === 'init_system_response') {
    currentAssistant = addMessage('assistant', '', mode, getCurrentModel());
  } else if (data.action === 'append_system_response' && currentAssistant) {
    const contentEl = currentAssistant.querySelector('.message-content');
    contentEl.innerHTML += escapeHtml(data.content).replace(/\n/g, '<br>');
    messagesEl.scrollTop = messagesEl.scrollHeight;
  } else if (data.action === 'finish_system_response' && currentAssistant) {
    const contentText = currentAssistant.querySelector('.message-content').innerText;
    historyByMode[mode].push({ role: 'assistant', content: contentText, model: getCurrentModel() });
    currentAssistant = null;
  }
};

modeSelect.addEventListener('change', () => {
  localStorage.setItem('app_mode', getCurrentMode());
  updateModeDescription();
  renderHistory();
});

modelSelect.addEventListener('change', () => {
  localStorage.setItem('app_model', getCurrentModel());
  renderHistory();
});

clearButton.addEventListener('click', () => {
  historyByMode[getCurrentMode()] = [];
  renderHistory();
});

saveKbButton.addEventListener('click', async () => {
  kbStatus.textContent = 'Guardando...';
  const response = await fetch('/knowledge-base', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: kbEditor.value }),
  });
  const data = await response.json();
  kbStatus.textContent = data.ok ? `Guardado. Documentos: ${data.count}` : 'No se pudo guardar.';
});

reloadKbButton.addEventListener('click', loadKnowledgeBase);
reloadDatasetButton.addEventListener('click', loadDatasetInfo);

uploadDocsForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const formData = new FormData(uploadDocsForm);
  kbStatus.textContent = 'Subiendo documentos...';
  const response = await fetch('/upload/documents', { method: 'POST', body: formData });
  const data = await response.json();
  kbStatus.textContent = data.ok ? `Añadidos ${data.added}. Total: ${data.count}` : (data.detail || 'Error al subir documentos.');
  await loadKnowledgeBase();
  uploadDocsForm.reset();
});

uploadCsvForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const formData = new FormData(uploadCsvForm);
  datasetMeta.textContent = 'Subiendo CSV...';
  const response = await fetch('/upload/csv', { method: 'POST', body: formData });
  const data = await response.json();
  datasetMeta.textContent = data.ok ? `${data.filename} cargado correctamente.` : (data.detail || 'Error al subir el CSV.');
  await loadDatasetInfo();
  uploadCsvForm.reset();
});

form.addEventListener('submit', (e) => {
  e.preventDefault();
  const text = input.value.trim();
  const mode = getCurrentMode();
  const model = getCurrentModel();
  if (!text || ws.readyState !== WebSocket.OPEN) return;
  historyByMode[mode].push({ role: 'user', content: text, model });
  addMessage('user', escapeHtml(text), mode, model);
  ws.send(JSON.stringify({ mode, model, messages: historyByMode[mode].map(({ role, content }) => ({ role, content })) }));
  input.value = '';
});

loadConfig();
loadKnowledgeBase();
loadDatasetInfo();
