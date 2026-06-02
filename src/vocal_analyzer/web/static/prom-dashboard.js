/* Patient-reported outcome measure dashboard. */

(function () {
  'use strict';

  const state = {
    activated: false,
    instrument: null,
  };

  const form = document.getElementById('prom-tvq-form');
  const grid = document.getElementById('prom-response-grid');
  const notes = document.getElementById('prom-notes');
  const saveBtn = document.getElementById('prom-save-btn');
  const summary = document.getElementById('prom-summary');
  const statusEl = document.getElementById('prom-status');
  const scoreRange = document.getElementById('prom-score-range');
  const latestScore = document.getElementById('prom-latest-score');
  const responseCount = document.getElementById('prom-response-count');
  const pairedCount = document.getElementById('prom-paired-count');
  const responsesBody = document.getElementById('prom-responses-body');
  const correlationsBody = document.getElementById('prom-correlations-body');
  const boundary = document.getElementById('prom-boundary');

  function setStatus(message, isError) {
    if (!statusEl) return;
    statusEl.textContent = message || '';
    statusEl.classList.toggle('prom-status-error', Boolean(isError));
  }

  async function readJsonResponse(resp) {
    try {
      return await resp.json();
    } catch (err) {
      if (window.console && window.console.warn) {
        window.console.warn('Failed to parse PROM JSON response:', err);
      }
      return null;
    }
  }

  function readApiError(payload, fallback) {
    if (!payload) return fallback;
    return payload.message || payload.error || payload.detail || fallback;
  }

  function formatDate(value) {
    if (!value) return '--';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  }

  function formatCorrelation(value) {
    if (value === null || value === undefined || Number.isNaN(value)) return '--';
    return Number(value).toFixed(2);
  }

  function appendCell(row, text, colSpan) {
    const cell = document.createElement('td');
    if (colSpan) cell.colSpan = colSpan;
    cell.textContent = text;
    row.appendChild(cell);
  }

  function renderInstrument(payload) {
    state.instrument = payload;
    if (summary) {
      summary.textContent = (
        payload.item_count + ' items · lower score means less voice-related impact'
      );
    }
    if (scoreRange) {
      scoreRange.textContent = payload.total_score_min + '-' + payload.total_score_max;
    }
    if (!grid || grid.children.length) return;
    const labels = payload.response_labels || {};
    for (let index = 1; index <= payload.item_count; index += 1) {
      const label = document.createElement('label');
      label.className = 'prom-item';
      const span = document.createElement('span');
      span.textContent = 'Item ' + index;
      const select = document.createElement('select');
      select.name = 'item_' + index;
      select.required = true;
      for (let value = payload.item_score_min; value <= payload.item_score_max; value += 1) {
        const option = document.createElement('option');
        option.value = String(value);
        option.textContent = value + ' · ' + (labels[String(value)] || '');
        select.appendChild(option);
      }
      label.appendChild(span);
      label.appendChild(select);
      grid.appendChild(label);
    }
  }

  async function loadInstrument() {
    if (!window.apiClient || !window.apiClient.getPromInstrument) return;
    const resp = await fetch(window.apiClient.getPromInstrument());
    const payload = await readJsonResponse(resp);
    if (!resp.ok || !payload) {
      throw new Error(readApiError(payload, 'PROM scoring metadata unavailable.'));
    }
    renderInstrument(payload);
  }

  function renderResponses(items) {
    if (!responsesBody) return;
    responsesBody.innerHTML = '';
    if (!items.length) {
      const row = document.createElement('tr');
      appendCell(row, 'No responses saved.', 4);
      responsesBody.appendChild(row);
      return;
    }
    for (const item of items.slice(0, 12)) {
      const row = document.createElement('tr');
      const score = item.score || {};
      appendCell(row, formatDate(item.created_at));
      appendCell(row, String(score.total || '--'));
      appendCell(row, String(score.mean || '--'));
      appendCell(row, item.notes || '');
      responsesBody.appendChild(row);
    }
  }

  function renderCorrelations(items) {
    if (!correlationsBody) return;
    correlationsBody.innerHTML = '';
    const visible = items.filter((item) => item.n >= 2 && item.pearson_r !== null);
    if (!visible.length) {
      const row = document.createElement('tr');
      appendCell(row, 'Not enough paired sessions.', 3);
      correlationsBody.appendChild(row);
      return;
    }
    for (const item of visible) {
      const row = document.createElement('tr');
      appendCell(row, item.metric);
      appendCell(row, String(item.n));
      appendCell(row, formatCorrelation(item.pearson_r));
      correlationsBody.appendChild(row);
    }
  }

  async function refreshTrends() {
    if (!window.apiClient || !window.apiClient.getPromTrends) return;
    const resp = await fetch(window.apiClient.getPromTrends());
    const payload = await readJsonResponse(resp);
    if (!resp.ok || !payload) {
      throw new Error(readApiError(payload, 'PROM trends unavailable.'));
    }
    const responses = Array.isArray(payload.responses) ? payload.responses : [];
    const correlations = Array.isArray(payload.correlations) ? payload.correlations : [];
    if (latestScore) {
      latestScore.textContent = responses[0] && responses[0].score
        ? String(responses[0].score.total)
        : '--';
    }
    if (responseCount) responseCount.textContent = String(payload.response_count || 0);
    if (pairedCount) pairedCount.textContent = String(payload.paired_count || 0);
    if (boundary) {
      boundary.textContent = payload.boundary
        ? 'Descriptive only · not causal or diagnostic'
        : '';
    }
    renderResponses(responses);
    renderCorrelations(correlations);
  }

  async function refreshAll() {
    try {
      await loadInstrument();
      await refreshTrends();
      setStatus('');
    } catch (err) {
      setStatus(err.message || 'PROM data unavailable.', true);
    }
  }

  function collectResponses() {
    const values = [];
    if (!form || !state.instrument) return values;
    for (let index = 1; index <= state.instrument.item_count; index += 1) {
      const control = form.elements['item_' + index];
      values.push(Number(control && control.value));
    }
    return values;
  }

  async function submitResponse(event) {
    event.preventDefault();
    if (!window.apiClient || !form || !saveBtn) return;
    const responses = collectResponses();
    saveBtn.disabled = true;
    setStatus('Saving...');
    try {
      const resp = await fetch(window.apiClient.createPromResponse(), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          responses,
          notes: notes && notes.value ? notes.value : null,
        }),
      });
      const payload = await readJsonResponse(resp);
      if (!resp.ok) {
        throw new Error(readApiError(payload, 'Failed to save PROM response.'));
      }
      if (notes) notes.value = '';
      await refreshTrends();
      setStatus('Response saved.');
    } catch (err) {
      setStatus(err.message || 'Failed to save PROM response.', true);
    } finally {
      saveBtn.disabled = false;
    }
  }

  function activate() {
    if (!state.activated) {
      state.activated = true;
      refreshAll();
    }
  }

  if (form) {
    form.addEventListener('submit', submitResponse);
  }

  window.PromDashboard = {
    activate,
  };
}());
