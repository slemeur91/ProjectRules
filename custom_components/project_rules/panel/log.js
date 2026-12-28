// Project Rules panel -- Log tab.
// Mixin of RulesPanel (see project-rules-panel.js).

export const LogMixin = (Base) => class extends Base {
  _renderLog() {
    // The chosen project was deleted: back to all projects
    if (this._logProject && !(this._config.projects || {})[this._logProject]) {
      this._logProject = null;
      this._logEntries = null;
      this._logFailed = false;
    }
    if (this._logFailed) {
      return `<div class="state-msg"><div>${this._esc(this._t("log_load_error"))}</div>
        <button class="btn btn-primary mt-16" data-action="log-retry">${this._esc(this._t("retry"))}</button></div>`;
    }
    if (this._logEntries === null) {
      this._loadLog();
      return '<div class="state-msg"><div class="spinner"></div><div>' + this._t("log_loading") + '</div></div>';
    }

    let html = '';

    // Filter buttons
    const filters = [null, "status", "rule", "command", "scenario", "notification"];
    html += '<div class="log-filter-bar">';
    for (const f of filters) {
      const active = this._logFilter === f ? " active" : "";
      const label = f ? this._t("log_type_" + f) : this._t("log_filter_all");
      html += '<button class="btn btn-sm' + active + '" data-action="log-filter" data-filter="' + (f || '') + '">' + label + '</button>';
    }
    html += '<button class="btn btn-sm btn-danger" data-action="log-clear">' + this._t("log_clear") + '</button>';
    html += '</div>';

    // Project filter: all projects, or one (its entries + global events)
    const projects = Object.values(this._config.projects || {})
      .sort((a, b) => a.name.localeCompare(b.name, this._hass?.language || undefined));
    html += '<div class="log-filter"><label for="log-project-select">' + this._esc(this._t("project")) + '</label>'
      + '<select id="log-project-select" data-action="log-project">'
      + '<option value=""' + (this._logProject ? '' : ' selected') + '>' + this._esc(this._t("log_all_projects")) + '</option>'
      + projects.map(p => '<option value="' + this._esc(p.id) + '"' + (this._logProject === p.id ? ' selected' : '') + '>'
        + this._esc(p.name) + '</option>').join('')
      + '</select>'
      + (this._logProject ? '<span class="log-filter-note">' + this._esc(this._t("log_filter_note")) + '</span>' : '')
      + '</div>';

    let entries = this._logEntries;
    if (this._logFilter) {
      entries = entries.filter(e => e.type === this._logFilter);
    }

    if (entries.length === 0) {
      return html + '<div class="empty-state">' + this._t("log_empty") + '</div>';
    }

    html += '<div class="card"><div class="table-scroll"><table class="data-table">';
    html += '<thead><tr>';
    html += '<th>' + this._t("log_time") + '</th>';
    html += '<th>' + this._t("log_event") + '</th>';
    html += '<th>' + this._t("project") + '</th>';
    html += '<th>' + this._t("log_target") + '</th>';
    html += '<th>' + this._t("log_message") + '</th>';
    html += '</tr></thead><tbody>';

    for (const e of entries) {
      const time = new Date(e.ts * 1000).toLocaleString(this._hass?.language || undefined, { hourCycle: this._amPm ? "h12" : "h23" });
      const typeLabel = this._t("log_type_" + e.type) || e.type;
      const targetName = e.target_id || "–";
      // Current name, or the last known one of a deleted project
      const projectName = this._config.projects?.[e.project_id]?.name || e.project_name || "–";
      const typeClass = e.type === "status" ? "status-paused"
        : e.type === "scenario" ? "status-manual"
        : e.type === "notification" && e.data?.key === "notify_error" ? "status-error" : "";
      html += '<tr>';
      html += '<td class="nowrap">' + this._esc(time) + '</td>';
      html += '<td><span class="status-badge ' + typeClass + '">' + this._esc(typeLabel) + '</span></td>';
      html += '<td>' + this._esc(projectName) + '</td>';
      html += '<td>' + this._esc(targetName) + '</td>';
      html += '<td>' + this._esc(this._formatLogMessage(e)) + '</td>';
      html += '</tr>';
    }
    html += '</tbody></table></div></div>';
    return html;
  }

  // Localize an activity log entry from its structured data (English text
  // without data.key).
  _formatLogMessage(e) {
    const d = e && e.data;
    let key = d && d.key;
    if (!key) return e.message || "";
    if (key === "scenario_change" && d.auto) key = "scenario_change_auto";
    const template = this._t("log_msg_" + key);
    if (template === "log_msg_" + key) return e.message || "";
    const values = { ...d };
    if (key.startsWith("scenario_change")) {
      // Current names when the scenarios still exist, else the logged ones
      const sc = this._config?.scenarios || {};
      if (sc[d.from_id]) values.from = sc[d.from_id].name || d.from_id;
      if (sc[d.to_id]) values.to = sc[d.to_id].name || d.to_id;
    }
    if (key === "pause_end") values.reason = this._t("pause_end_" + d.reason);
    if (key === "manual_pause") values.until = d.until ? this._t("command_paused_until").replace("{time}", this._pauseTime(d.until)) : this._t("command_paused_rule");
    if (key.startsWith("command_") || ["value_changed", "not_applied", "not_applied_failed", "back_available", "manual_change", "manual_pause", "pause_end", "rule", "rule_no_action", "safety_latched", "safety_rearmed", "safety_rearm_refused"].includes(key)) {
      const rule = this._config?.rules?.[d.rule_id];
      values.rule = rule ? rule.name : (d.rule_name || d.rule_id || "");
    }
    const fill = (tpl, vals) => tpl.replace(/\{(\w+)\}/g, (m, name) => (vals[name] != null ? String(vals[name]) : m));
    return fill(template, values);
  }

  async _loadLog() {
    const project = this._logProject || null;
    // Same request already in flight: repeated renders don't refire it
    if (this._logLoading && this._logLoadingProject === project) return;
    const seq = (this._logSeq = (this._logSeq || 0) + 1);
    this._logLoading = true;
    this._logLoadingProject = project;
    let entries;
    try {
      const msg = project
        ? { project_id: project, limit: 1000 }
        : {};
      const result = await this._ws("project_rules/log", msg);
      entries = result.entries || [];
    } catch (e) {
      console.error(e);
      entries = null;
    }
    // Stale response (filter changed, log cleared or newer request): drop it
    if (seq !== this._logSeq) return;
    this._logLoading = false;
    this._logLoadingProject = undefined;
    if ((this._logProject || null) !== project) return;
    this._logEntries = entries;
    // Shown as such: an empty log would be misleading
    this._logFailed = entries === null;
    this._render();
  }
};
