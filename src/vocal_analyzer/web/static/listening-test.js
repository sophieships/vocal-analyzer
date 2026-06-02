(function () {
  'use strict';

  const state = {
    activated: false,
    session: null,
    currentIndex: 0,
    trialStartedAt: 0,
  };

  const summaryEl = document.getElementById('listening-summary');
  const statusEl = document.getElementById('listening-status');
  const consentPanel = document.getElementById('listening-consent-panel');
  const consentForm = document.getElementById('listening-consent-form');
  const consentCheck = document.getElementById('listening-consent');
  const communityTask = document.getElementById('listening-community-task');
  const raterGroup = document.getElementById('listening-rater-group');
  const startBtn = document.getElementById('listening-start-btn');
  const trialPanel = document.getElementById('listening-trial-panel');
  const trialKind = document.getElementById('listening-trial-kind');
  const progressEl = document.getElementById('listening-progress');
  const audioEl = document.getElementById('listening-audio');
  const ratingForm = document.getElementById('listening-rating-form');
  const confidenceInput = document.getElementById('listening-confidence');
  const confidenceValue = document.getElementById('listening-confidence-value');
  const submitBtn = document.getElementById('listening-submit-btn');
  const completePanel = document.getElementById('listening-complete-panel');
  const completeText = document.getElementById('listening-complete-text');
  const newSessionBtn = document.getElementById('listening-new-session-btn');
  const COMMUNITY_TOKEN_KEY = 'vocalAnalyzer.communityListeningToken.v1';

  function readApiError(data, fallback) {
    if (!data) return fallback;
    return data.message || data.error || data.detail || fallback;
  }

  function setStatus(message, isError) {
    if (!statusEl) return;
    statusEl.textContent = message || '';
    statusEl.classList.toggle('listening-status-error', Boolean(isError));
  }

  async function readJsonResponse(resp) {
    let payload = null;
    try {
      payload = await resp.json();
    } catch (_err) {
      payload = null;
    }
    return payload;
  }

  async function refreshStimulusSummary() {
    if (!summaryEl || !window.apiClient) return;
    try {
      const resp = await fetch(window.apiClient.listeningStimuli());
      const payload = await readJsonResponse(resp);
      if (!resp.ok) {
        throw new Error(readApiError(payload, 'Listening-test stimuli unavailable.'));
      }
      const total = payload.stimulus_count || 0;
      const calibration = payload.calibration_count || 0;
      summaryEl.textContent = (
        total + ' local stimuli · ' + calibration + ' calibration'
      );
      if (startBtn) startBtn.disabled = total === 0;
      setStatus(total ? 'Ready' : 'No stimuli configured.', total === 0);
    } catch (err) {
      summaryEl.textContent = 'Stimulus manifest unavailable.';
      if (startBtn) startBtn.disabled = true;
      setStatus(err.message, true);
    }
  }

  function makeParticipantToken() {
    if (window.crypto && window.crypto.getRandomValues) {
      const bytes = new Uint8Array(16);
      window.crypto.getRandomValues(bytes);
      return Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
    }
    return String(Date.now()) + Math.random().toString(36).slice(2).padEnd(16, '0');
  }

  function communityParticipantToken() {
    try {
      const existing = window.localStorage && window.localStorage.getItem(COMMUNITY_TOKEN_KEY);
      if (existing && existing.length >= 16) return existing;
      const token = makeParticipantToken();
      if (window.localStorage) window.localStorage.setItem(COMMUNITY_TOKEN_KEY, token);
      return token;
    } catch (_err) {
      return makeParticipantToken();
    }
  }

  function currentTrial() {
    if (!state.session || !Array.isArray(state.session.trials)) return null;
    return state.session.trials[state.currentIndex] || null;
  }

  function firstUnratedIndex(session) {
    const trials = Array.isArray(session.trials) ? session.trials : [];
    const idx = trials.findIndex(trial => !trial.rated);
    return idx === -1 ? trials.length : idx;
  }

  function showPanel(panel) {
    if (consentPanel) consentPanel.classList.toggle('hidden', panel !== 'consent');
    if (trialPanel) trialPanel.classList.toggle('hidden', panel !== 'trial');
    if (completePanel) completePanel.classList.toggle('hidden', panel !== 'complete');
  }

  function resetRatingForm() {
    if (!ratingForm) return;
    ratingForm.reset();
    if (confidenceInput) confidenceInput.value = '3';
    if (confidenceValue) confidenceValue.textContent = '3';
  }

  function renderTrial() {
    const trial = currentTrial();
    if (!trial) {
      showCompletion();
      return;
    }
    showPanel('trial');
    resetRatingForm();
    if (trialKind) {
      trialKind.textContent = trial.kind === 'calibration' ? 'Calibration' : 'Trial';
    }
    if (progressEl && state.session) {
      progressEl.textContent = trial.position + ' / ' + state.session.trial_count;
    }
    if (audioEl) {
      audioEl.pause();
      audioEl.removeAttribute('src');
      audioEl.load();
      audioEl.src = trial.audio_url;
    }
    state.trialStartedAt = Date.now();
    setStatus('');
  }

  function showCompletion() {
    showPanel('complete');
    if (audioEl) {
      audioEl.pause();
      audioEl.removeAttribute('src');
      audioEl.load();
    }
    if (completeText && state.session) {
      const noun = state.session.collection_mode === 'community_validation'
        ? 'validation ratings'
        : 'ratings';
      completeText.textContent = (
        state.session.rated_count + ' of ' + state.session.trial_count
        + ' ' + noun + ' saved locally.'
      );
    }
    setStatus('Complete');
  }

  async function startSession(event) {
    event.preventDefault();
    if (!window.apiClient || !consentCheck || !startBtn) return;
    if (!consentCheck.checked) {
      setStatus('Consent is required.', true);
      return;
    }
    startBtn.disabled = true;
    setStatus('Starting...');
    try {
      const body = {
        consented: true,
        rater_group: raterGroup && raterGroup.value ? raterGroup.value : null,
      };
      const useCommunityTask = Boolean(communityTask && communityTask.checked);
      if (useCommunityTask) {
        body.participant_token = communityParticipantToken();
      }
      const endpoint = useCommunityTask
        ? window.apiClient.createCommunityListeningSession()
        : window.apiClient.createListeningSession();
      const resp = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const payload = await readJsonResponse(resp);
      if (!resp.ok) {
        throw new Error(readApiError(payload, 'Failed to start listening test.'));
      }
      state.session = payload;
      state.currentIndex = firstUnratedIndex(payload);
      renderTrial();
    } catch (err) {
      setStatus(err.message, true);
      startBtn.disabled = false;
    }
  }

  async function submitRating(event) {
    event.preventDefault();
    const trial = currentTrial();
    if (!window.apiClient || !ratingForm || !trial || !state.session || !submitBtn) {
      return;
    }
    const formData = new FormData(ratingForm);
    const perceivedGender = formData.get('perceived_gender');
    if (!perceivedGender) {
      setStatus('Choose a rating.', true);
      return;
    }
    submitBtn.disabled = true;
    const reactionTime = Math.max(0, Date.now() - state.trialStartedAt);
    try {
      const resp = await fetch(
        window.apiClient.createListeningRating(state.session.session_id, trial.trial_id),
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            perceived_gender: perceivedGender,
            confidence: Number(formData.get('confidence') || 3),
            reaction_time_ms: reactionTime,
          }),
        },
      );
      const payload = await readJsonResponse(resp);
      if (!resp.ok) {
        const error = new Error(readApiError(payload, 'Failed to save rating.'));
        error.code = payload && payload.code;
        throw error;
      }
      state.session = payload.session;
      state.currentIndex = firstUnratedIndex(state.session);
      renderTrial();
    } catch (err) {
      if (err.code === 'listening_attention_check_failed') {
        showPanel('complete');
      }
      setStatus(err.message, true);
    } finally {
      submitBtn.disabled = false;
    }
  }

  function newSession() {
    state.session = null;
    state.currentIndex = 0;
    showPanel('consent');
    if (consentForm) consentForm.reset();
    if (startBtn) startBtn.disabled = false;
    setStatus('Ready');
  }

  function activate() {
    if (!state.activated) {
      state.activated = true;
      refreshStimulusSummary();
    }
  }

  if (consentForm) consentForm.addEventListener('submit', startSession);
  if (ratingForm) ratingForm.addEventListener('submit', submitRating);
  if (newSessionBtn) newSessionBtn.addEventListener('click', newSession);
  if (confidenceInput && confidenceValue) {
    confidenceInput.addEventListener('input', () => {
      confidenceValue.textContent = confidenceInput.value;
    });
  }

  window.ListeningTest = {
    activate,
    refreshStimulusSummary,
  };
}());
