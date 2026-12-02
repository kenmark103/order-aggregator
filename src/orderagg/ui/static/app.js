const $ = (id) => document.getElementById(id);

function showView(name, el) {
  document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
  document.querySelectorAll('.nav-item').forEach((n) => n.classList.remove('active'));
  $(`view-${name}`).classList.add('active');
  (el || document.querySelector(`.nav-item[data-view="${name}"]`))?.classList.add('active');
  if (name === 'dashboard') refreshDashboard();
  if (name === 'settings') loadSettings();
}

async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json' } : {},
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.message || data.error || `Request failed (${response.status})`);
  return data;
}

function setText(id, text) { const el = $(id); if (el) el.textContent = text; }
function message(id, text, ok = true) { const el = $(id); if (el) { el.textContent = text; el.className = ok ? 'muted ok-text' : 'error-text'; } }

async function refreshStatus() {
  try {
    const s = await api('/status');
    setText('serviceLabel', s.is_syncing ? 'Syncing' : s.configured ? 'Ready' : 'Setup needed');
    $('serviceDot').className = `dot ${s.is_syncing || s.configured ? 'green' : 'red'}`;
    setText('authStatus', s.authenticated ? 'Google connected' : 'Not connected');
    setText('settingsAuth', s.authenticated ? 'Google connected' : 'Not connected');
    $('setupBanner').classList.toggle('hidden', s.configured);
    $('quotaBanner').classList.toggle('hidden', !s.quota_reached);
    if (s.configured && !s.authenticated) showView('wizard');
    return s;
  } catch (e) { console.warn(e); return null; }
}

async function refreshDashboard() {
  const s = await refreshStatus();
  if (!s) return;
  const last = s.last_sync || {};
  setText('dashLastSync', last.completed_at || 'never');
  setText('dashRows', last.rows_added ?? '-');
  setText('dashReview', s.needs_review);
  setText('dashEmails', last.emails_scanned ?? '-');
  $('syncBtn').disabled = !!s.is_syncing;
  const review = await api('/review');
  $('reviewBody').innerHTML = review.items.length
    ? review.items.map((i) => `<tr><td>${escapeHtml(i.filename)}</td><td>${escapeHtml(i.error || 'Needs review')}</td><td>${escapeHtml(i.updated_at)}</td><td><button class="btn btn-sm" onclick='resetReview(${JSON.stringify(i.message_id)}, ${JSON.stringify(i.filename)})'>Retry</button></td></tr>`).join('')
    : '<tr><td colspan="4" class="muted">Nothing needs review.</td></tr>';
}

async function startAuth() {
  try {
    const r = await api('/auth/start', { method: 'POST' });
    message('authStatus', `Connected as ${r.email}`);
    await refreshStatus();
  } catch (e) { message('authStatus', e.message, false); }
}

async function validateSheet() {
  try {
    const r = await api('/sheets/validate', { method: 'POST', body: JSON.stringify({ spreadsheet_id: $('wizardSheet').value, sheet_name: $('wizardSheetName').value }) });
    message('sheetStatus', r.message, r.ok);
  } catch (e) { message('sheetStatus', e.message, false); }
}

async function validateLlm() {
  try {
    const r = await api('/llm/validate', { method: 'POST', body: JSON.stringify({ llm_provider: $('wizardProvider').value, llm_model: selectedModel('wizard'), api_key: $('wizardKey').value }) });
    message('llmStatus', r.message, r.ok);
  } catch (e) { message('llmStatus', e.message, false); }
}

async function finishWizard() {
  try {
    await api('/settings', { method: 'POST', body: JSON.stringify({
      spreadsheet_id: $('wizardSheet').value,
      sheet_name: $('wizardSheetName').value,
      llm_provider: $('wizardProvider').value,
      llm_model: selectedModel('wizard'),
      api_key: $('wizardKey').value,
    }) });
    showView('dashboard');
    await refreshDashboard();
  } catch (e) { message('llmStatus', e.message, false); }
}

async function loadSettings() {
  try {
    const s = await api('/settings');
    $('setSheet').value = s.spreadsheet_id || '';
    $('setSheetName').value = s.sheet_name || 'Orders';
    $('setCurrency').value = s.currency || '';
    $('setProvider').value = s.llm_provider || '';
    setModelOptions('set', s.llm_model);
    $('setInterval').value = s.sync_interval_minutes || 10;
    $('setQuery').value = s.gmail_label_or_query || '';
    setText('settingsAuth', s.has_api_key ? 'API key stored in OS keyring.' : 'No API key stored.');
  } catch (e) { message('settingsMsg', e.message, false); }
}

async function saveSettings() {
  try {
    const payload = {
      spreadsheet_id: $('setSheet').value,
      sheet_name: $('setSheetName').value,
      currency: $('setCurrency').value,
      llm_provider: $('setProvider').value,
      llm_model: selectedModel('set'),
      api_key: $('setKey').value,
      sync_interval_minutes: Number($('setInterval').value),
      gmail_label_or_query: $('setQuery').value,
    };
    await api('/settings', { method: 'POST', body: JSON.stringify(payload) });
    message('settingsMsg', 'Settings saved.');
    $('setKey').value = '';
    await refreshStatus();
  } catch (e) { message('settingsMsg', e.message, false); }
}

async function testSheetFromSettings() {
  try {
    const r = await api('/sheets/validate', { method: 'POST', body: JSON.stringify({ spreadsheet_id: $('setSheet').value, sheet_name: $('setSheetName').value }) });
    message('settingsMsg', r.message, r.ok);
  } catch (e) { message('settingsMsg', e.message, false); }
}

async function triggerSync() {
  try {
    const r = await api('/sync', { method: 'POST' });
    message('setupBanner', r.message);
    $('syncBtn').disabled = true;
    setTimeout(refreshDashboard, 1500);
  } catch (e) { alert(e.message); }
}

async function resetReview(messageId, filename) {
  await api('/review/reset', { method: 'POST', body: JSON.stringify({ message_id: messageId, filename }) });
  await refreshDashboard();
}

function selectedModel(prefix) {
  const custom = $(`${prefix}ModelCustom`);
  const select = $(`${prefix}Model`);
  return select.value === '__custom' ? custom.value.trim() : select.value;
}
function setModelOptions(prefix, current) {
  const select = $(`${prefix}Model`);
  const custom = $(`${prefix}ModelCustom`);
  select.innerHTML = '<option value="">Choose model...</option><option value="__custom">Type model...</option>';
  if (current) {
    const option = document.createElement('option');
    option.value = current; option.textContent = current;
    select.insertBefore(option, select.options[1]);
    select.value = current;
  }
  onModelChange(prefix);
}
function onModelChange(prefix) {
  $(`${prefix}ModelCustom`).classList.toggle('hidden', $(`${prefix}Model`).value !== '__custom');
}
function onProviderChange(prefix) {
  setModelOptions(prefix, '');
}

function escapeHtml(value) {
  return String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#039;');
}

document.addEventListener('DOMContentLoaded', () => {
  setModelOptions('wizard', '');
  setModelOptions('set', '');
  refreshStatus();
  setInterval(refreshDashboard, 15000);
});
