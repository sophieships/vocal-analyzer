import {application} from '../application/bootstrap';
import {COMPARE_FIELDS, methodChanged} from './compare-logic';
import type {SessionSummary} from '../application/generated';
interface HistoryCallbacks {onLoad: (id: string) => void; onRerun: (id: string) => void; onExportJson: (id: string, name: string) => void; onDownloadAudio: (id: string, name: string) => void; onDelete: (id: string) => void}
/**
 * Sidebar history panel — lists persisted sessions with load / rerun / delete.
 */

// eslint-disable-next-line no-unused-vars
export class HistorySidebar {
  private _listEl: HTMLElement;
  private _emptyEl: HTMLElement;
  private _sessions: SessionSummary[];
  private _onLoad: HistoryCallbacks["onLoad"];
  private _onRerun: HistoryCallbacks["onRerun"];
  private _onExportJson: HistoryCallbacks["onExportJson"];
  private _onDownloadAudio: HistoryCallbacks["onDownloadAudio"];
  private _onDelete: HistoryCallbacks["onDelete"];
  constructor(listEl: HTMLElement, emptyEl: HTMLElement, callbacks: HistoryCallbacks) {
    this._listEl = listEl;
    this._emptyEl = emptyEl;
    this._onLoad = callbacks.onLoad;
    this._onRerun = callbacks.onRerun;
    this._onExportJson = callbacks.onExportJson;
    this._onDownloadAudio = callbacks.onDownloadAudio;
    this._onDelete = callbacks.onDelete;
    this._sessions = [];
  }

  async refresh() {
    try {
      const sessions = [];
      let cursor: string | null = null;
      do {
        const payload = await application.listSessions(cursor || undefined);
        const items = Array.isArray(payload) ? payload : payload.items;
        sessions.push(...(items || []));
        cursor = Array.isArray(payload) ? null : payload.next_cursor;
      } while (cursor);
      this._sessions = sessions;
    } catch (err) {
      console.warn('History refresh error:', err);
      this._showUnavailable();
      return;
    }
    this._render();
  }

  _showUnavailable() {
    this._sessions = [];
    this._listEl.hidden = true;
    this._emptyEl.hidden = false;
    this._emptyEl.textContent = 'History unavailable.';
  }

  _render() {
    if (!this._sessions.length) {
      this._listEl.hidden = true;
      this._emptyEl.hidden = false;
      this._emptyEl.textContent = 'No sessions yet.';
      return;
    }

    this._emptyEl.hidden = true;
    this._listEl.hidden = false;
    this._listEl.replaceChildren();

    let previous: SessionSummary | null = null;
    for (const session of this._sessions) {
      const li = document.createElement('li');
      li.className = 'history-item';
      li.dataset.sessionId = session.id;

      const info = document.createElement('div');
      info.className = 'history-item-info';
      info.addEventListener('click', () => this._onLoad(session.id));

      const name = document.createElement('span');
      name.className = 'history-item-name';
      name.textContent = session.label || session.filename || 'Untitled';
      name.title = session.filename || '';

      const time = document.createElement('span');
      time.className = 'history-item-time';
      time.textContent = this._formatTime(session.timestamp);

      info.appendChild(name);
      info.appendChild(time);
      const changed = previous ? COMPARE_FIELDS.filter(field => methodChanged(previous, session, field.key)).map(field => field.label) : [];
      if (changed.length) {
        const notice = document.createElement('span');
        notice.className = 'history-item-time';
        notice.textContent = 'Method changed: ' + changed.join(', ');
        info.appendChild(notice);
      }
      previous = session;

      const actions = document.createElement('div');
      actions.className = 'history-item-actions';

      const rerunBtn = document.createElement('button');
      rerunBtn.className = 'history-action-btn';
      rerunBtn.title = 'Re-run with current settings';
      rerunBtn.textContent = '\u21BB';
      rerunBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this._onRerun(session.id);
      });

      const exportBtn = document.createElement('button');
      exportBtn.className = 'history-action-btn';
      exportBtn.title = 'Export result JSON';
      exportBtn.textContent = '{}';
      exportBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this._onExportJson(session.id, session.filename || session.label || 'session');
      });

      const audioBtn = document.createElement('button');
      audioBtn.className = 'history-action-btn';
      audioBtn.title = 'Download original audio';
      audioBtn.textContent = '\u266B';
      audioBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this._onDownloadAudio(session.id, session.filename || 'audio');
      });

      const deleteBtn = document.createElement('button');
      deleteBtn.className = 'history-action-btn history-action-delete';
      deleteBtn.title = 'Delete';
      deleteBtn.textContent = '\u2715';
      deleteBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this._onDelete(session.id);
      });

      actions.appendChild(rerunBtn);
      actions.appendChild(exportBtn);
      actions.appendChild(audioBtn);
      actions.appendChild(deleteBtn);

      li.appendChild(info);
      li.appendChild(actions);
      this._listEl.appendChild(li);
    }
  }

  _formatTime(iso: string) {
    try {
      const d = new Date(iso);
      const now = new Date();
      const diff = now.getTime() - d.getTime();
      if (diff < 60000) return 'just now';
      if (diff < 3600000) return Math.floor(diff / 60000) + 'm ago';
      if (diff < 86400000) return Math.floor(diff / 3600000) + 'h ago';
      if (diff < 604800000) return Math.floor(diff / 86400000) + 'd ago';
      return d.toLocaleDateString();
    } catch (_err) {
      return '';
    }
  }
}
