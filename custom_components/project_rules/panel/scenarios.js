// Project Rules panel -- Scenarios tab.
// Mixin of RulesPanel (see project-rules-panel.js).
import { SCENARIO_ICON_CHOICES, SUN_CONDITIONS, sunOffset } from "./constants.js";
import { hourText } from "./time.js";

export const ScenariosMixin = (Base) => class extends Base {
  /* ============================================================
   * TAB: Scenarios
   * ============================================================ */
  _renderScenarios() {
    const scenarios = this._projectScenarios();
    const rules = this._projectRules();
    const activeId = this._project().active_scenario_id;
    const entries = Object.values(scenarios);

    // The choice of the scenario first, folded
    let html = this._renderScenarioSelection();
    // Not repeated in each scenario
    html += this._renderIndependentCard(rules);
    html += '<div class="card-grid">';

    for (const sc of entries) {
      const isActive = sc.id === activeId;
      const isEditing = this._editingScenario === sc.id;

      if (isEditing) {
        html += this._renderScenarioEditForm(sc, rules, isActive);
      } else {
        html += this._renderScenarioCard(sc, rules, isActive);
      }
    }

    // Add
    if (this._addingScenario) {
      html += this._renderScenarioAddForm();
    } else {
      html += `<button class="add-card" data-action="scenario-add-start">+ ${this._t("scenario_add")}</button>`;
    }

    html += '</div>';
    return html;
  }

  /* ---------- Automatic choice of the scenario ---------- */
  _selId(index) {
    return `@sel:${this._projectId}:${index}`;
  }

  _selEditing() {
    const e = this._selEdit;
    return e && e.pid === this._projectId && this._ruleDraft && this._ruleDraft.id === e.id ? e : null;
  }

  // Entry as saved by project/update
  _selPayload(rule) {
    const { ops, between } = this._ruleGroups(rule);
    return {
      scenario_id: rule.scenario_id || "",
      condition_operator: between,
      group_operators: ops,
      conditions: (rule.conditions || []).map(c => ({
        type: c.type, params: this._condParamsPayload(c.params),
        group: Math.min(parseInt(c.group, 10) || 0, Math.max(ops.length - 1, 0)),
        negate: !!c.negate,
      })),
    };
  }

  _renderScenarioSelection() {
    const project = this._project();
    if (!project) return "";
    const scenarios = this._projectScenarios();
    const entries = project.scenario_selection || [];
    const auto = project.scenario_mode === "auto";
    const editing = this._selEditing();
    const open = this._selOpen || !!editing;
    const summary = this._t(auto ? "sel_mode_auto" : "sel_mode_manual")
      + (auto ? ` · ${this._t("sel_count").replace("{n}", entries.length)}` : "");
    const head = `<button class="card-header sel-head" data-action="sel-toggle" aria-expanded="${open}">
        <span class="project-chevron" aria-hidden="true">▾</span>
        <span>${this._esc(this._t("sel_title"))}</span>
        <span class="sel-summary">${this._esc(summary)}</span>
      </button>`;
    if (!open) return `<div class="card sel-card collapsed">${head}</div>`;
    const scName = (id) => (scenarios[id] ? scenarios[id].name : id);
    let body = `<div class="sel-mode">
      <button class="btn btn-sm${auto ? "" : " active"}" data-action="sel-mode" data-mode="manual">${this._esc(this._t("sel_mode_manual"))}</button>
      <button class="btn btn-sm${auto ? " active" : ""}" data-action="sel-mode" data-mode="auto">${this._esc(this._t("sel_mode_auto"))}</button>
    </div>
    <div class="settings-hint">${this._esc(this._t("sel_hint"))}</div>`;
    if (auto && project.enabled === false) body += `<div class="settings-unsaved-warning">${this._lucideIcon("info", 16)} ${this._esc(this._t("sel_project_off"))}</div>`;

    body += '<div class="sel-list">';
    if (!entries.length && !(editing && editing.index < 0)) body += `<div class="scenario-no-rules">${this._esc(this._t("sel_none"))}</div>`;
    entries.forEach((entry, i) => {
      if (editing && editing.index === i) { body += this._renderSelEditor(editing); return; }
      const pseudo = { ...entry, id: this._selId(i) };
      const chips = (entry.conditions || []).length ? this._condChipsHtml(pseudo) : `<span class="chip">${this._esc(this._t("sel_always"))}</span>`;
      const missing = !scenarios[entry.scenario_id];
      body += `<div class="sel-row">
        <div class="sel-main"><span class="sel-if">${this._esc(this._t("sel_if"))}</span>${chips}</div>
        <span class="sel-arrow">→</span>
        <span class="chip${missing ? " chip-error" : ""}">${this._esc(scName(entry.scenario_id))}</span>
        <span class="sel-actions">
          ${this._moveBtns(`data-index="${i}"`, "sel-up", "sel-down", "rule_cond_up", "rule_cond_down", !!editing || i === 0, !!editing || i === entries.length - 1)}
          <button class="btn-icon" data-action="sel-edit" data-index="${i}" title="${this._esc(this._t("edit"))}"${editing ? " disabled" : ""}>${this._lucideIcon("pencil", 16)}</button>
          <button class="btn-icon" data-action="sel-delete" data-index="${i}" title="${this._esc(this._t("delete"))}"${editing ? " disabled" : ""}>&#10005;</button>
        </span>
      </div>`;
    });
    if (editing && editing.index < 0) body += this._renderSelEditor(editing);
    body += '</div>';
    if (!editing) body += `<button class="btn btn-sm" data-action="sel-add">+ ${this._esc(this._t("sel_add"))}</button>`;

    // Otherwise: the default scenario
    const def = project.default_scenario_id || "";
    body += `<div class="rule-inline-row sel-default">
      <span class="rule-inline-label">${this._esc(this._t("sel_default"))}</span>
      <select data-sel-default>
        <option value="">${this._esc(this._t("sel_default_keep"))}</option>
        ${Object.values(scenarios).map(sc => `<option value="${this._esc(sc.id)}"${sc.id === def ? " selected" : ""}>${this._esc(sc.name)}</option>`).join("")}
      </select>
    </div>`;

    body += this._renderProjectNotify(project);
    body += this._renderProjectPause(project);
    return `<div class="card sel-card open">${head}
      <div class="card-body">${body}</div></div>`;
  }

  _renderSelEditor(editing) {
    const rule = this._ruleDraft.rule;
    const scenarios = Object.values(this._projectScenarios());
    return `<div class="rule-editor expanded sel-editor" data-sel-editor="${this._esc(editing.id)}">
      <div class="rule-inline-row">
        <span class="rule-inline-label">${this._esc(this._t("sel_scenario"))}</span>
        <select data-sel-field="scenario">
          ${scenarios.map(sc => `<option value="${this._esc(sc.id)}"${sc.id === rule.scenario_id ? " selected" : ""}>${this._esc(sc.name)}</option>`).join("")}
        </select>
      </div>
      <div class="rule-conditions-label"><span>${this._esc(this._t("sel_conditions"))}</span></div>
      ${this._renderConditionGroups(rule)}
      <div class="rule-editor-actions">
        <button class="btn btn-secondary" data-action="sel-cancel">${this._esc(this._t("cancel"))}</button>
        <button class="btn btn-primary" data-action="sel-save">${this._esc(this._t("save"))}</button>
      </div>
    </div>`;
  }

  _openSelEditor(index) {
    const project = this._project();
    if (!project) return;
    const entries = project.scenario_selection || [];
    const saved = index >= 0 ? entries[index] : null;
    const firstScenario = Object.keys(this._projectScenarios())[0] || "";
    const id = this._selId(index >= 0 ? index : entries.length);
    const rule = saved ? this._clone(saved) : {
      scenario_id: firstScenario, conditions: [], condition_operator: "and", group_operators: ["and"],
    };
    rule.id = id;
    this._setExpandedRule(null);
    this._expandedRule = id;
    this._ruleDraft = { id, rule };
    this._selEdit = { id, pid: this._projectId, index, orig: JSON.stringify(this._selPayload(rule)) };
    if (!this._collapsedConds) this._collapsedConds = new Set();
    for (const k of [...this._collapsedConds]) if (k.startsWith(id + ":")) this._collapsedConds.delete(k);
    (rule.conditions || []).forEach((_, i) => this._collapsedConds.add(id + ":" + i));
    this._render();
    this._startCondPreview();
  }

  _closeSelEditor() {
    this._setExpandedRule(null);
    this._selEdit = null;
  }

  _syncSelDraftFromDom() {
    const e = this._selEditing();
    if (!e || !this.shadowRoot) return;
    const el = this.shadowRoot.querySelector('[data-sel-field="scenario"]');
    if (el) this._ruleDraft.rule.scenario_id = el.value;
  }

  _selDirty() {
    const e = this._selEditing();
    if (!e) return false;
    this._syncSelDraftFromDom();
    return JSON.stringify(this._selPayload(this._ruleDraft.rule)) !== e.orig;
  }

  async _saveProject(data) {
    try {
      const result = await this._ws("project_rules/project/update", { project_id: this._projectId, ...data });
      this._updateConfigFromResult(result);
      return true;
    } catch (e) { console.error(e); this._showError(e); return false; }
  }

  async _onSelSave() {
    const e = this._selEditing();
    if (!e) return;
    const editor = this.shadowRoot.querySelector(".sel-editor");
    let invalid = null;
    for (const el of editor ? editor.querySelectorAll("input, select, textarea") : []) {
      if (el.disabled || el.type === "hidden") continue;
      if (el.classList.contains("input-invalid") || this._fieldBadValidity(el)) { invalid = el; break; }
    }
    if (invalid) {
      this._showToast(this._t("rule_invalid_fields"), true);
      invalid.focus();
      return;
    }
    await this._flushHaValidations(e.id);
    this._syncSelDraftFromDom();
    const entry = this._selPayload(this._ruleDraft.rule);
    const list = [...(this._project().scenario_selection || [])].map(x => this._clone(x));
    if (e.index >= 0 && e.index < list.length) list[e.index] = entry; else list.push(entry);
    try {
      const result = await this._ws("project_rules/project/update", { project_id: this._projectId, scenario_selection: list });
      this._closeSelEditor();
      this._updateConfigFromResult(result);
    } catch (err) { console.error(err); this._showError(err); }
  }

  _onSelCancel() {
    const close = () => { this._closeSelEditor(); this._render(); };
    if (this._selDirty()) this._showConfirm(this._t("rule_unsaved_confirm"), close, this._t("discard"));
    else close();
  }

  _onSelMove(index, delta) {
    const list = [...(this._project().scenario_selection || [])];
    const to = index + delta;
    if (to < 0 || to >= list.length) return;
    [list[index], list[to]] = [list[to], list[index]];
    this._saveProject({ scenario_selection: list });
  }

  _onSelDelete(index) {
    this._showConfirm(this._t("sel_delete_confirm"), () => {
      const list = (this._project().scenario_selection || []).filter((_, i) => i !== index);
      this._saveProject({ scenario_selection: list });
    }, this._t("delete"));
  }

  /* ---------- Notification of the scenario changes ---------- */
  _renderProjectNotify(project) {
    const channels = (this._config.settings || {}).notification_channels || [];
    const d = this._projNotifyDraft && this._projNotifyDraft.pid === project.id ? this._projNotifyDraft : null;
    const n = d || project.notify || {};
    const chosen = n.channels || [];
    let html = `<div class="rule-conditions-label"><span>${this._lucideIcon("bell", 14)} ${this._esc(this._t("sel_notify"))}</span></div>
      <div class="settings-hint">${this._esc(this._t("sel_notify_hint"))}</div>`;
    const known = new Set(channels.map(c => c.id));
    const list = [...channels, ...chosen.filter(id => !known.has(id)).map(id => ({ id, name: id, missing: true }))];
    if (!list.length) return html + `<div class="settings-hint">${this._esc(this._t("rule_notify_no_channel"))}</div>`;
    html += `<div class="notify-block" data-proj-notify-block="${this._esc(project.id)}">
      <div class="multi-select">${list.map(c => `<button class="ms-item${chosen.includes(c.id) ? " selected" : ""}${c.missing ? " chip-error" : ""}" data-action="proj-notify-channel" data-channel="${this._esc(c.id)}">${this._esc(this._channelLabel(c))}</button>`).join("")}</div>
      <div class="form-group"><label>${this._t("rule_notify_title")}</label><input type="text" maxlength="1000" data-proj-notify="title" value="${this._esc(n.title || "")}" placeholder="{project}"></div>
      <div class="form-group"><label>${this._t("rule_notify_message")}</label><textarea rows="2" maxlength="1000" data-proj-notify="message">${this._esc(n.message || "")}</textarea></div>
      <div class="rule-editor-actions"><button class="btn btn-primary" data-action="proj-notify-save">${this._esc(this._t("save"))}</button></div>
    </div>`;
    return html;
  }

  // Change outside the rule: the settings, or a mode of this project
  _renderProjectPause(project) {
    const d = this._projPauseDraft && this._projPauseDraft.pid === project.id ? this._projPauseDraft : null;
    const saved = project.manual_pause || {};
    const mode = d ? d.mode : (saved.mode || "");
    const minutes = d ? d.minutes : (saved.minutes ?? "");
    const s = this._config.settings || {};
    const def = this._t("pause_mode_settings").replace("{mode}", this._t("pause_mode_" + (s.manual_pause_mode === "off" ? "rule" : s.manual_pause_mode || "first")));
    const options = [["", def], ...["first", "duration", "rule"].map(m => [m, this._t("pause_mode_" + m)])];
    return `<div class="rule-conditions-label"><span>${this._lucideIcon("pause", 14)} ${this._esc(this._t("proj_pause"))}</span></div>
      <div class="settings-hint">${this._esc(this._t("proj_pause_hint"))}</div>
      <div class="notify-block" data-proj-pause-block="${this._esc(project.id)}">
        <div class="form-group"><label>${this._L("settings_pause_mode")}</label>
          <select data-proj-pause="mode">${options.map(([v, l]) => `<option value="${v}"${v === mode ? " selected" : ""}>${this._esc(l)}</option>`).join("")}</select></div>
        <div class="form-group"><label>${this._L("settings_pause_minutes")}</label>
          <input type="number" step="1" min="1" max="1440" data-proj-pause="minutes" value="${this._esc(String(minutes))}" placeholder="${this._esc(String(this._num(s.manual_pause_minutes, 60)))}"></div>
        <div class="rule-editor-actions"><button class="btn btn-primary" data-action="proj-pause-save">${this._esc(this._t("save"))}</button></div>
      </div>`;
  }

  _syncProjPauseDraft() {
    const block = this.shadowRoot && this.shadowRoot.querySelector("[data-proj-pause-block]");
    if (!block) return;
    const draft = {
      pid: block.dataset.projPauseBlock,
      mode: block.querySelector('[data-proj-pause="mode"]').value,
      minutes: block.querySelector('[data-proj-pause="minutes"]').value.trim(),
    };
    const saved = ((this._config.projects || {})[draft.pid] || {}).manual_pause || {};
    const same = draft.mode === (saved.mode || "") && draft.minutes === String(saved.minutes ?? "");
    this._projPauseDraft = same ? null : draft;
  }

  async _onProjPauseSave() {
    this._syncProjPauseDraft();
    const d = this._projPauseDraft;
    if (!d || d.pid !== this._projectId) return;
    const n = parseInt(d.minutes, 10);
    const manual_pause = d.mode ? { mode: d.mode, minutes: Number.isFinite(n) ? n : null } : null;
    if (await this._saveProject({ manual_pause })) {
      this._projPauseDraft = null;
      this._render();
      this._showToast();
    }
  }

  // Unsaved inputs of the scenario change notification survive re-renders
  _syncProjNotifyDraft() {
    const root = this.shadowRoot;
    const block = root && root.querySelector("[data-proj-notify-block]");
    if (!block) return;
    const draft = {
      pid: block.dataset.projNotifyBlock,
      channels: [...block.querySelectorAll('[data-action="proj-notify-channel"].selected')].map(el => el.dataset.channel),
      title: block.querySelector('[data-proj-notify="title"]').value,
      message: block.querySelector('[data-proj-notify="message"]').value,
    };
    // Kept only while it differs from the saved notification
    const saved = ((this._config.projects || {})[draft.pid] || {}).notify || {};
    const same = JSON.stringify(draft.channels) === JSON.stringify(saved.channels || [])
      && draft.title === (saved.title || "") && draft.message === (saved.message || "");
    this._projNotifyDraft = same ? null : draft;
  }

  async _onProjNotifySave() {
    this._syncProjNotifyDraft();
    const d = this._projNotifyDraft;
    if (!d || d.pid !== this._projectId) return;
    const notify = d.channels.length
      ? { channels: d.channels, title: d.title.trim(), message: d.message.trim() } : null;
    if (await this._saveProject({ notify })) {
      this._projNotifyDraft = null;
      this._render();
      this._showToast();
    }
  }

  // Rules in the order of the Rules tab: those independent of the scenario,
  // then highest priority first, ties broken by rule id -- the same order the engine uses to pick the winning rule.
  _rulesByPriority(rules) {
    return Object.values(rules || {}).sort((a, b) =>
      // Same tie-break as the engine (plain code point order of the ids)
      (!!b.independent - !!a.independent) || ((b.priority ?? 0) - (a.priority ?? 0)) || (String(a.id) < String(b.id) ? -1 : String(a.id) > String(b.id) ? 1 : 0));
  }

  // Rules that belong to a scenario (scenario_ids null = every scenario;
  // a safety rule is active in all of them). An independent rule is not shown
  // in any.
  _ruleInScenario(rule, scenarioId) {
    return !rule.independent && (!!rule.safety || !Array.isArray(rule.scenario_ids) || rule.scenario_ids.includes(scenarioId));
  }

  /* ---------- Planning of the time ranges ---------- */
  // Minutes of the day (0..1439) where a time_between condition holds; the
  // end minute is included, same start and end = all day (as the engine).
  _timeRangeMinutes(params) {
    const parse = (v) => {
      const m = /^(\d{1,2}):(\d{2})/.exec(String(v || ""));
      return m ? (parseInt(m[1], 10) * 60 + parseInt(m[2], 10)) % 1440 : null;
    };
    // Emptied: start and end of the day, as for the engine
    const a = parse(params.start_time || params.start || "00:00");
    const b = parse(params.end_time || params.end || "23:59");
    if (a === null || b === null) return null;
    return (min) => (a === b ? true : a <= b ? min >= a && min <= b : min >= a || min <= b);
  }

  // Minutes of today where a sun condition holds, null when the hours of the
  // sun are not known. Same windows as engine.py. The test gives null when the
  // event does not happen today: not met, also with NOT.
  _sunMinutes(rule, cond) {
    const sun = this._config?.sun_times || {};
    const { event, night } = SUN_CONDITIONS[cond.type];
    if (!(event in sun)) return null;
    const twilight = event === "dawn" || event === "dusk";
    const morning = sun[twilight ? "dawn" : "sunrise"], evening = sun[twilight ? "dusk" : "sunset"];
    const offset = sunOffset(cond);
    if (offset === null || (night ? morning === null || evening === null : sun[event] === null)) return () => null;
    const after = cond.type.startsWith("time_after");
    if (!night) {
      if (!after) return (m) => m < morning + offset || (evening !== null && m >= evening);
      // After midnight, the night that began yesterday evening
      const before = sun[twilight ? "dusk_before" : "sunset_before"];
      return (m) => m >= evening + offset || (morning !== null && before !== null && m < morning && m >= before + offset);
    }
    // A daytime window goes on until the night conditions of the project
    // begin, or begins when they end: no gap between them
    const others = Object.values({ ...(this._config.rules || {}), [rule.id]: rule })
      .filter(r => r.enabled !== false && r.project_id === rule.project_id)
      .flatMap(r => r.conditions || []).filter(c => c.type === night).map(sunOffset).filter(o => o !== null);
    return after
      ? (m) => m >= morning + offset && m < evening + Math.max(0, ...others)
      : (m) => m < evening + offset && m >= morning + Math.min(0, ...others);
  }

  // Minutes of the day where a condition holds, null when it does not follow
  // the time
  _condMinutes(rule, cond) {
    if (cond.type === "time_between") return this._timeRangeMinutes(cond.params || {});
    return SUN_CONDITIONS[cond.type] ? this._sunMinutes(rule, cond) : null;
  }

  // Rule over the day, minute by minute: true (its hours hold and nothing
  // else is asked), "maybe" (it also depends on other conditions), false.
  // Null when no condition follows the time.
  _rulePlanning(rule) {
    const conds = rule.conditions || [];
    const tests = conds.map(c => this._condMinutes(rule, c));
    if (!tests.some(t => typeof t === "function")) return null;
    const { ops, n, between } = this._ruleGroups(rule);
    const and = (vals) => (vals.includes(false) ? false : vals.every(v => v === true) ? true : "maybe");
    const or = (vals) => (vals.includes(true) ? true : vals.every(v => v === false) ? false : "maybe");
    const slots = [];
    for (let min = 0; min < 1440; min++) {
      const groups = [];
      for (let g = 0; g < n; g++) {
        const vals = [];
        conds.forEach((c, i) => {
          if ((parseInt(c.group, 10) || 0) !== g) return;
          let v = typeof tests[i] === "function" ? tests[i](min) : "maybe";
          if (v === null) v = false; else if (c.negate && v !== "maybe") v = !v;
          vals.push(v);
        });
        if (vals.length) groups.push(ops[g] === "or" ? or(vals) : and(vals));
      }
      slots.push(groups.length ? (between === "or" ? or(groups) : and(groups)) : true);
    }
    return slots;
  }

  // Consecutive minutes with the same value -> [{from, to, value}] (to excluded)
  _planningSegments(slots) {
    const segs = [];
    let from = 0;
    for (let min = 1; min <= 1440; min++) {
      if (min === 1440 || slots[min] !== slots[from]) {
        if (slots[from] !== false) segs.push({ from, to: min, value: slots[from] });
        from = min;
      }
    }
    return segs;
  }

  _nowMinute() {
    return this._minuteOf(new Date());
  }

  // Minutes since midnight of a date, in the time zone of Home Assistant
  _minuteOf(date) {
    const tz = this._hass?.config?.time_zone;
    try {
      const parts = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: tz || undefined })
        .formatToParts(date);
      const get = (t) => parseInt(parts.find(p => p.type === t)?.value || "0", 10);
      return get("hour") * 60 + get("minute");
    } catch (e) {
      return date.getHours() * 60 + date.getMinutes();
    }
  }

  // The "now" line of the active scenario's planning moves on its own while
  // the Scenarios tab is shown (no re-render: only the line is moved).
  _syncNowTimer() {
    const shown = this.isConnected && this._activeTab === "scenarios"
      && !!(this.shadowRoot && this.shadowRoot.querySelector(".pl-now"));
    if (shown && !this._nowTimer) {
      this._nowTimer = setInterval(() => this._tickNow(), 30000);
    } else if (!shown && this._nowTimer) {
      clearInterval(this._nowTimer);
      this._nowTimer = null;
    }
  }

  _tickNow() {
    this._syncNowTimer();
    if (!this._nowTimer) return;
    const now = this._nowMinute();
    const label = this._nowLabel(now);
    this.shadowRoot.querySelectorAll(".pl-now").forEach(el => {
      el.style.left = (now / 1440 * 100).toFixed(2) + "%";
      el.title = label;
    });
  }

  _nowLabel(min) {
    return `${this._t("sc_plan_now")} ${this._clock(min)}`;
  }

  // Hours above the bars of a day
  _renderHourTicks() {
    return `<div class="pl-ticks${this._amPm ? " pl-ampm" : ""}">${[0, 6, 12, 18, 24].map(h => `<span style="left:${h / 24 * 100}%">${hourText(h, this._amPm)}</span>`).join("")}</div>`;
  }

  _renderScenarioPlanning(sc, entries, isActive) {
    const rows = [];
    let untimed = 0;
    entries.forEach((r) => {
      const slots = this._rulePlanning(r);
      if (!slots) { untimed++; return; }
      rows.push({ r, segs: this._planningSegments(slots) });
    });
    if (!rows.length) return "";
    const now = isActive ? this._nowMinute() : null;
    const pct = (m) => (m / 1440 * 100).toFixed(2) + "%";
    const nowMark = now === null ? "" : `<span class="pl-now" style="left:${pct(now)}" title="${this._esc(this._nowLabel(now))}"></span>`;
    let html = `<div class="sc-planning">
      <div class="pl-row pl-axis"><span></span>${this._renderHourTicks()}</div>`;
    // "Repos · Etage Confort" in the card of Repos: "Etage Confort"
    const prefix = String(sc.name || "").toLowerCase();
    const short = (name) => {
      const m = /^(.+?)\s*[·:\-–]\s+(.+)$/.exec(name);
      return m && m[1].toLowerCase() === prefix ? m[2] : name;
    };
    for (const [row, { r, segs }] of rows.entries()) {
      const off = r.enabled === false || (!r.safety && (sc.rules_disabled || []).includes(r.id));
      const color = row % 5;
      const bars = segs.map(s => {
        const tip = `${this._timelineText([s])} · ${r.name}${s.value === "maybe" ? " (" + this._t("sc_plan_conditional") + ")" : ""}${off ? " · " + this._t("sc_plan_off") : ""}`;
        return `<span class="pl-seg pl-c${color}${s.value === "maybe" ? " pl-maybe" : ""}${off ? " pl-off" : ""}" style="left:${pct(s.from)};width:${pct(s.to - s.from)}" title="${this._esc(tip)}"></span>`;
      }).join("");
      html += `<div class="pl-row"><span class="pl-name" title="${this._esc(r.name)}">${this._esc(short(r.name))}</span><div class="pl-bar">${bars}${nowMark}</div></div>`;
    }
    if (untimed) html += `<div class="pl-foot">${this._esc(this._t("sc_plan_untimed").replace("{n}", untimed))}</div>`;
    return html + "</div>";
  }

  // The rules independent of the scenario, above the scenarios. Their toggle
  // is the one of the Rules tab.
  _renderIndependentCard(rules) {
    const entries = this._rulesByPriority(rules).filter(r => r.independent);
    if (!entries.length) return "";
    const row = (r) => `<div class="sc-rule-row${r.enabled === false ? " sc-rule-off" : ""}">
        <span class="sc-rule-label"><span>${this._esc(r.name)}</span>${r.safety ? this._safetyBadge() : ""}</span>
        <label class="toggle">
          <input type="checkbox" ${r.enabled === false ? "" : "checked"} data-action="rule-toggle-enabled" data-id="${this._esc(r.id)}" aria-label="${this._esc(this._t("rule_enabled_aria").replace("{name}", () => r.name || r.id))}">
          <span class="toggle-slider"></span>
        </label>
      </div>`;
    return `<div class="scenario-card sc-independent">
      <div class="sc-header"><div>
        <div class="sc-name">${this._esc(this._t("rule_section_independent"))}</div>
        <div class="rule-section-hint">${this._esc(this._t("scenario_independent_hint"))}</div>
      </div></div>
      ${this._renderScenarioPlanning({ name: "" }, entries, true)}
      <div class="sc-rules">${entries.map(row).join("")}</div>
    </div>`;
  }

  _safetyBadge() {
    return `<span class="rule-safety-badge" title="${this._esc(this._t("rule_safety"))}">${this._lucideIcon("shield", 12)}${this._esc(this._t("rule_safety_badge"))}</span>`;
  }

  _renderScenarioCard(sc, rules, isActive) {
    const ruleEntries = this._rulesByPriority(rules).filter(r => this._ruleInScenario(r, sc.id));
    let html = `<div class="scenario-card${isActive ? " active-scenario" : ""}">
      <div class="sc-header">
        <div class="sc-name">
          ${sc.icon ? `<ha-icon icon="${this._esc(sc.icon)}" class="scenario-card-icon"></ha-icon>` : ""}${this._esc(sc.name)}
          ${isActive ? `<span class="chip">${this._t("active")}</span>` : ""}
        </div>
        <div class="sc-actions">
          ${!isActive ? `<button class="btn btn-primary btn-sm" data-action="scenario-activate" data-id="${this._esc(sc.id)}">${this._t("activate")}</button>` : ""}
          <button class="btn btn-secondary btn-sm" data-action="scenario-edit" data-id="${this._esc(sc.id)}">${this._t("edit")}</button>
          <button class="btn btn-danger btn-sm" data-action="scenario-delete" data-id="${this._esc(sc.id)}">${this._t("delete")}</button>
        </div>
      </div>`;

    html += this._renderScenarioPlanning(sc, ruleEntries, isActive);

    // Rules list with enabled/disabled toggles
    html += '<div class="sc-rules">';
    if (ruleEntries.length === 0) {
      html += `<div class="scenario-no-rules">${this._t(Object.keys(rules || {}).length ? "scenario_no_member_rules" : "scenario_no_rules")}</div>`;
    } else {
      for (const r of ruleEntries) {
        const disabled = !r.safety && (sc.rules_disabled || []).includes(r.id);
        // A rule switched off in the Rules tab never runs, whatever the
        // scenario says: show it greyed out. Its scenario toggle stays usable
        // and takes effect once the rule is enabled again.
        const ruleOff = r.enabled === false;
        html += `<div class="sc-rule-row${ruleOff ? " sc-rule-off" : ""}"${ruleOff ? ` title="${this._esc(this._t("scenario_rule_off_hint"))}"` : ""}>
          <span class="sc-rule-label"><span${disabled ? ' class="sc-rule-disabled"' : ""}>${this._esc(r.name)}</span>${r.safety ? this._safetyBadge() : ""}${ruleOff ? `<span class="sc-rule-off-badge">${this._esc(this._t("scenario_rule_off"))}</span>` : ""}</span>
          ${r.safety ? `<span class="sc-rule-always">${this._esc(this._t("scenario_rule_always"))}</span>` : `<label class="toggle">
            <input type="checkbox" ${!disabled ? "checked" : ""} data-action="scenario-rule-toggle" data-scenario="${this._esc(sc.id)}" data-rule="${this._esc(r.id)}">
            <span class="toggle-slider"></span>
          </label>`}
        </div>`;
      }
    }
    html += '</div></div>';
    return html;
  }

  _renderScenarioIconPicker(currentIcon) {
    const selected = (currentIcon || "").trim();
    const inGrid = SCENARIO_ICON_CHOICES.includes(selected);
    const customValue = inGrid ? "" : selected;
    let grid = "";
    for (const ic of SCENARIO_ICON_CHOICES) {
      const cls = ic === selected ? "icon-picker-btn selected" : "icon-picker-btn";
      grid += `<button type="button" class="${cls}" data-action="scenario-icon-pick" data-icon="${this._esc(ic)}" title="${this._esc(ic)}"><ha-icon icon="${this._esc(ic)}"></ha-icon></button>`;
    }
    return `
      <input type="hidden" data-scenario-field="icon" value="${this._esc(selected)}">
      <div class="icon-picker-grid">${grid}</div>
      <details class="icon-picker-custom"${customValue ? " open" : ""}>
        <summary>${this._t("scenario_icon_custom")}</summary>
        <div class="icon-picker-custom-body">
          <input type="text" data-scenario-icon-custom value="${this._esc(customValue)}" placeholder="mdi:lightbulb">
          <div class="icon-picker-custom-hint">${this._t("scenario_icon_custom_hint")}</div>
        </div>
      </details>`;
  }

  // What is typed in a scenario form ("": the new one) survives the renders
  _typedScenario(id, name, icon) {
    const form = this.shadowRoot.querySelector(`[data-scenario-form="${CSS.escape(id)}"]`);
    if (!form) return { name, icon };
    return { name: form.querySelector('[data-scenario-field="name"]').value, icon: this._readScenarioIcon(form, icon) };
  }

  _renderScenarioEditForm(sc, rules, isActive) {
    const typed = this._typedScenario(sc.id, sc.name, sc.icon || "");
    let html = `<div class="inline-form" data-scenario-form="${this._esc(sc.id)}">
      <div class="form-group">
        <label>${this._t("name")}</label>
        <input type="text" value="${this._esc(typed.name)}" data-scenario-field="name">
      </div>
      <div class="form-group">
        <label>${this._t("scenario_icon")}</label>
        ${this._renderScenarioIconPicker(typed.icon)}
      </div>
      <div class="form-actions">
        <button class="btn btn-secondary" data-action="scenario-edit-cancel">${this._t("cancel")}</button>
        <button class="btn btn-primary" data-action="scenario-edit-save" data-id="${this._esc(sc.id)}">${this._t("save")}</button>
      </div>
    </div>`;
    return html;
  }

  _renderScenarioAddForm() {
    const typed = this._typedScenario("", "", "mdi:home");
    let html = `<div class="inline-form" data-scenario-form="">
      <div class="form-group">
        <label>${this._t("name")}</label>
        <input type="text" value="${this._esc(typed.name)}" data-scenario-field="name" placeholder="${this._t("name")}">
      </div>
      <div class="form-group">
        <label>${this._t("scenario_icon")}</label>
        ${this._renderScenarioIconPicker(typed.icon)}
      </div>
      <div class="form-actions">
        <button class="btn btn-secondary" data-action="scenario-add-cancel">${this._t("cancel")}</button>
        <button class="btn btn-primary" data-action="scenario-add-save">${this._t("add")}</button>
      </div>
    </div>`;
    return html;
  }

  async _onScenarioActivate(scenarioId) {
    try {
      const result = await this._ws("project_rules/scenario/update", { scenario_id: scenarioId, activate: true });
      this._updateConfigFromResult(result);
    } catch (e) { console.error(e); this._showError(e); }
  }

  // Calls are serialized per scenario: each one starts from the list the
  // previous call returned, so quick successive clicks are all kept.
  _onScenarioRuleToggle(scenarioId, ruleId, checked, el = null) {
    if (!this._scRuleQueue) this._scRuleQueue = {};
    if (!this._scRuleQueueLen) this._scRuleQueueLen = {};
    this._scRuleQueueLen[scenarioId] = (this._scRuleQueueLen[scenarioId] || 0) + 1;
    const run = async () => {
      let rerender = false;
      try {
        const scenario = (this._config.scenarios || {})[scenarioId];
        if (!scenario) return;
        let disabled = [...(scenario.rules_disabled || [])];
        if (checked) {
          disabled = disabled.filter(id => id !== ruleId);
        } else if (!disabled.includes(ruleId)) {
          disabled.push(ruleId);
        }
        const result = await this._ws("project_rules/scenario/update", { scenario_id: scenarioId, rules_disabled: disabled });
        // More clicks queued: keep their checkboxes as clicked until the last one
        const more = this._scRuleQueueLen[scenarioId] > 1;
        this._updateConfigFromResult(result, more ? { render: false } : {});
      } catch (e) {
        console.error(e);
        if (el && el.isConnected) el.checked = !checked;
        rerender = true;
        this._showError(e);
      } finally {
        this._scRuleQueueLen[scenarioId] -= 1;
        // Last queued call failed or an earlier result was not rendered
        if (rerender && this._scRuleQueueLen[scenarioId] === 0) this._render();
      }
    };
    const prev = this._scRuleQueue[scenarioId] || Promise.resolve();
    const next = prev.then(run, run);
    this._scRuleQueue[scenarioId] = next;
    return next;
  }

  _onScenarioIconPick(btn) {
    const form = btn.closest(".inline-form");
    if (!form) return;
    const icon = btn.dataset.icon || "";
    const hidden = form.querySelector('[data-scenario-field="icon"]');
    if (hidden) hidden.value = icon;
    const custom = form.querySelector('[data-scenario-icon-custom]');
    if (custom) custom.value = "";
    form.querySelectorAll('[data-action="scenario-icon-pick"]').forEach(el => {
      el.classList.toggle("selected", el === btn);
    });
  }

  _readScenarioIcon(form, fallback) {
    const custom = form.querySelector('[data-scenario-icon-custom]')?.value || "";
    if (custom.trim()) return custom.trim();
    const picked = form.querySelector('[data-scenario-field="icon"]')?.value || "";
    return picked.trim() || fallback;
  }

  async _onScenarioAddSave(btn) {
    const form = btn.closest(".inline-form");
    if (!form) return;
    const name = form.querySelector('[data-scenario-field="name"]')?.value || "";
    if (this._nameMissing(form, name)) return;
    const icon = this._readScenarioIcon(form, "mdi:home");
    try {
      const result = await this._ws("project_rules/scenario/add", { project_id: this._projectId, name: name.trim(), icon: icon });
      this._addingScenario = false;
      this._updateConfigFromResult(result);
    } catch (e) { console.error(e); this._showError(e); }
  }

  async _onScenarioEditSave(btn) {
    const scenarioId = btn.dataset.id;
    const form = btn.closest(".inline-form");
    if (!form) return;
    const name = form.querySelector('[data-scenario-field="name"]')?.value || "";
    if (this._nameMissing(form, name)) return;
    const icon = this._readScenarioIcon(form, "mdi:home");
    try {
      const result = await this._ws("project_rules/scenario/update", { scenario_id: scenarioId, name: name.trim(), icon: icon });
      this._editingScenario = null;
      this._updateConfigFromResult(result);
    } catch (e) { console.error(e); this._showError(e); }
  }

  _onScenarioDelete(scenarioId) {
    // A project always has an active scenario: never asks before refusing
    if (this._project()?.active_scenario_id === scenarioId) {
      const last = Object.keys(this._projectScenarios()).length === 1;
      this._showToast(this._t(last ? "scenario_last" : "error_scenario_active"), true);
      return;
    }
    // Rules only used in this scenario: the server switches them off
    const alone = this._rulesByPriority(this._projectRules()).filter(r => r.enabled !== false && !r.safety && !r.independent
      && Array.isArray(r.scenario_ids) && r.scenario_ids.length === 1 && r.scenario_ids[0] === scenarioId);
    const message = this._t("confirm_delete") + (alone.length
      ? " " + this._t("scenario_delete_rules").replace("{rules}", () => alone.map(r => r.name).join(", ")) : "");
    this._showConfirm(message, async () => {
      try {
        const result = await this._ws("project_rules/scenario/delete", { scenario_id: scenarioId });
        this._updateConfigFromResult(result);
      } catch (e) { console.error(e); this._showError(e); }
    });
  }
};
