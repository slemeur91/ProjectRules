// Project Rules panel -- status tab: every project, its scenario and the
// state of each of its targets.
// Mixin of RulesPanel (see project-rules-panel.js).

// Command statuses still being handled
const BUSY = ["running", "waiting", "value_waiting", "retry"];

export const StatusMixin = (Base) => class extends Base {
  /* ============================================================
   * TAB: Status
   * ============================================================ */
  _renderStatus() {
    const projects = this._sortedProjects();
    if (!projects.length) return `<div class="empty-state">${this._esc(this._t("status_none"))}</div>`;
    const rows = projects.map(p => ({ project: p, targets: this._statusTargets(p.id) }));
    const counts = {};
    for (const { targets } of rows) {
      for (const t of targets) counts[t.status.kind] = (counts[t.status.kind] || 0) + 1;
    }
    let html = `<div class="st-summary">`;
    for (const kind of ["ok", "out", "busy", "error", "free"]) {
      if (!counts[kind] && kind !== "ok") continue;
      html += `<span class="st-chip st-${kind}">${this._esc(this._t("status_count_" + kind).replace("{n}", counts[kind] || 0))}</span>`;
    }
    html += `</div>`;
    for (const { project, targets } of rows) html += this._renderStatusProject(project, targets);
    return html;
  }

  // Targets of a project, by name, with their status
  _statusTargets(projectId) {
    const live = this._config.live_targets || {};
    return Object.entries(this._config.targets || {})
      .filter(([, pid]) => pid === projectId)
      .map(([id]) => ({ id, name: this._haEntityName(id), live: live[id] || {}, status: this._targetStatus(id, live[id] || {}) }))
      .sort((a, b) => a.name.localeCompare(b.name, this._hass?.language || undefined));
  }

  _statusOpen(project) {
    const own = (this._statusCollapsed || {})[project.id];
    return own === undefined ? project.enabled : !own;
  }

  _renderStatusProject(project, targets) {
    const open = this._statusOpen(project);
    const since = project.enabled && project.scenario_since && this._renderActiveScenario(project)
      ? `<span class="st-muted">${this._esc(this._t("status_since").replace("{time}", this._sinceTime(project.scenario_since)))}</span>` : "";
    const off = project.enabled ? "" : `<span class="st-chip st-free">${this._esc(this._t("status_project_off"))}</span>`;
    let html = `<section class="st-project${open ? " open" : ""}${project.enabled ? "" : " off"}">
      <div class="st-head">
        <button class="project-head-main" data-action="status-toggle" data-id="${this._esc(project.id)}" aria-expanded="${open}">
          <span class="project-chevron" aria-hidden="true">▾</span>
          <ha-icon icon="${this._esc(project.icon)}"></ha-icon>
          <span class="project-name">${this._esc(project.name)}</span>
        </button>
        <span class="project-bar-end">
          ${off}${project.enabled ? this._renderActiveScenario(project) : ""}${since}
          <span class="st-muted st-count">${this._esc(this._t("status_targets").replace("{n}", targets.length))}</span>
          <label class="toggle" title="${this._esc(this._t("project_enabled_hint"))}">
            <input type="checkbox" ${project.enabled ? "checked" : ""} data-action="project-enabled" data-id="${this._esc(project.id)}" aria-label="${this._esc(this._t("project_enabled"))}">
            <span class="toggle-slider"></span>
          </label>
        </span>
      </div>`;
    if (open) {
      html += project.enabled ? "" : `<div class="project-off">${this._esc(this._t("project_off"))}</div>`;
      html += targets.length ? this._renderStatusTable(project, targets) : `<div class="empty-state">${this._esc(this._t("status_no_target"))}</div>`;
    }
    return html + `</section>`;
  }

  _renderStatusTable(project, targets) {
    const numbers = new Map(this._numberedRules(Object.fromEntries(
      Object.entries(this._config.rules || {}).filter(([, r]) => r.project_id === project.id)))
      .map(({ r, n }) => [r.id, n]));
    let html = `<div class="table-scroll"><table class="st-table">
      <thead><tr><th class="st-target">${this._esc(this._t("status_col_target"))}</th><th class="st-state">${this._esc(this._t("status_col_state"))}</th><th class="st-rule">${this._esc(this._t("status_col_rule"))}</th><th class="st-status">${this._esc(this._t("status_col_status"))}</th></tr></thead><tbody>`;
    for (const [title, group] of this._statusGroups(project, targets, numbers)) {
      html += `<tr class="st-group"><th colspan="4" scope="colgroup">${this._esc(title)}<span class="rule-section-count">${group.length}</span></th></tr>`
        + group.map(t => this._renderStatusRow(t, numbers)).join("");
    }
    return html + `</tbody></table></div>`;
  }

  // Targets by origin of their rule: independent of the scenario, the active
  // scenario, none. In the order of the rules, then by name.
  _statusGroups(project, targets, numbers) {
    const active = (this._config.scenarios || {})[project.active_scenario_id];
    const groups = [
      [this._t("rule_section_independent"), []],
      [this._t("rule_section_scenario") + (active ? this._colon() + active.name : ""), []],
      [this._t("status_no_rule"), []],
    ];
    for (const t of targets) {
      const rule = t.live.rule_id && (this._config.rules || {})[t.live.rule_id];
      groups[!rule ? 2 : rule.independent ? 0 : 1][1].push(t);
    }
    const rank = (t) => numbers.get(t.live.rule_id) || 0;
    for (const [, list] of groups) list.sort((a, b) => rank(a) - rank(b));
    return groups.filter(([, list]) => list.length);
  }

  _renderStatusRow(t, numbers) {
    const rule = this._statusRuleHtml(t.live, numbers);
    const state = this._statusStateParts(t.id, t.live);
    const st = t.status;
    const stateHtml = `${this._esc(state.main)}${state.sub ? `<div class="st-muted">${this._esc(state.sub)}</div>` : ""}`;
    return `<tr>
      <td title="${this._esc(t.id)}">${this._esc(t.name)}<div class="st-sub">${stateHtml}</div><div class="st-sub">${rule}</div></td>
      <td class="st-state">${stateHtml}</td>
      <td class="st-rule">${rule}</td>
      <td><span class="st-chip st-${st.kind}">${this._esc(st.label)}</span>${st.sub || st.button ? `<div class="st-muted">${this._esc(st.sub || "")}${st.button || ""}</div>` : ""}</td>
    </tr>`;
  }

  _statusRuleHtml(live, numbers) {
    const rule = live.rule_id && (this._config.rules || {})[live.rule_id];
    if (!rule) return `<span class="st-muted">${this._esc(this._t("status_no_rule"))}</span>`;
    const num = numbers.get(rule.id);
    return `<a class="st-rule-link" href="#" data-action="status-goto-rule" data-id="${this._esc(rule.id)}" title="${this._esc(this._t("status_goto_rule"))}">${num ? `#${num} ` : ""}${this._esc(rule.name)}</a>`
      + (rule.safety ? `<span class="st-safety" title="${this._esc(this._t("rule_safety"))}">${this._lucideIcon("shield", 13)}</span>` : "");
  }

  // Status of a target: kind (chip colour and summary), label, line below,
  // button
  _targetStatus(id, live) {
    const btn = (action, label) => `<button class="btn btn-secondary btn-sm" data-action="${action}" data-id="${this._esc(id)}">${this._esc(this._t(label))}</button>`;
    const command = live.command;
    if (!this._hass?.states?.[id]) return { kind: "error", label: this._t("target_missing") };
    if (live.safety_latched) {
      return { kind: "error", label: this._t("status_latched"), button: btn("target-rearm", "target_rearm") };
    }
    if (command && command.status === "paused") {
      const sub = command.until
        ? this._t("status_until").replace("{time}", this._pauseTime(command.until))
        : this._t("status_until_rule");
      return { kind: "out", label: this._t("status_out"), sub, button: btn("target-resume", "target_resume") };
    }
    if (command && (command.status === "failed" || command.status === "unconfirmed")) {
      return {
        kind: "error", label: this._t("command_status_" + command.status), sub: command.error || "",
        button: live.rule_id ? btn("target-execute", "status_resend") : "",
      };
    }
    if (command && BUSY.includes(command.status)) {
      return { kind: "busy", label: this._t("command_status_" + command.status), sub: command.error || "" };
    }
    if (!live.rule_id) return { kind: "free", label: this._t("status_free") };
    return { kind: "ok", label: this._t("status_applied"), sub: live.since ? this._agoText(live.since) : "" };
  }

  // Current state of a target, with the set point, position or brightness,
  // and what its rule asks when it differs
  _statusStateParts(id, live) {
    const s = this._hass?.states?.[id];
    if (!s) return { main: "—", sub: "" };
    const attr = (name, value) => this._fmtAttr(s, name, value === undefined ? s.attributes[name] : value);
    let main = this._fmtState(s);
    let sub = "";
    const domain = id.split(".")[0];
    if (domain === "climate" && s.attributes.temperature != null) {
      main = attr("temperature") + " · " + main;
      if (s.attributes.current_temperature != null) sub = this._t("status_measured") + this._colon() + attr("current_temperature");
    } else if (domain === "cover" && s.attributes.current_position != null) {
      main += " · " + attr("current_position");
    } else if (domain === "light" && s.state === "on" && s.attributes.brightness != null) {
      main += " · " + Math.round(s.attributes.brightness * 100 / 255) + " %";
    }
    const expected = (live.expected || []).map(c => {
      let text;
      if (c.key === "state") text = this._fmtState(s, String(c.value));
      else if (c.key === "@brightness") text = Math.round(Number(c.value) * 100 / 255) + " %";
      else text = attr(c.key.slice(1), c.value);
      return (c.negate ? "≠ " : "") + text;
    });
    if (expected.length) sub = this._t("status_expected") + this._colon() + expected.join(", ");
    return { main, sub };
  }

  _fmtState(s, value) {
    try {
      if (this._hass.formatEntityState) return this._hass.formatEntityState(value === undefined ? s : { ...s, state: value });
    } catch (e) { /* plain value below */ }
    return value === undefined ? s.state : value;
  }

  _fmtAttr(s, name, value) {
    try {
      if (this._hass.formatEntityAttributeValue) return this._hass.formatEntityAttributeValue(s, name, value);
    } catch (e) { /* plain value below */ }
    return String(value);
  }

  // "3 h 12 min ago"
  _agoText(iso) {
    const minutes = Math.floor((Date.now() - new Date(iso).getTime()) / 60000);
    if (!(minutes >= 1)) return this._t("status_just_now");
    const d = Math.floor(minutes / 1440), h = Math.floor(minutes % 1440 / 60), m = minutes % 60;
    const parts = d ? [d + " " + this._t("unit_day"), h + " h"] : h ? [h + " h", m + " min"] : [m + " min"];
    return this._t("status_ago").replace("{d}", parts.join(" "));
  }

  // "07:00" today, else the date and time
  _sinceTime(iso) {
    const tz = this._hass?.config?.time_zone;
    const lang = this._hass?.language || undefined;
    const opts = tz ? { timeZone: tz } : {};
    try {
      const date = new Date(iso);
      const day = (x) => x.toLocaleDateString(lang, opts);
      return day(date) === day(new Date())
        ? this._pauseTime(iso)
        : date.toLocaleString(lang, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", ...opts });
    } catch (e) { return iso; }
  }

  _onStatusToggle(projectId) {
    const project = (this._config.projects || {})[projectId];
    if (!project) return;
    this._statusCollapsed = { ...(this._statusCollapsed || {}), [projectId]: this._statusOpen(project) };
    this._render();
  }

  // Opens the rule in the rules tab of its project
  _onStatusGotoRule(ruleId) {
    const rule = (this._config.rules || {})[ruleId];
    if (!rule) return;
    this._projectId = rule.project_id;
    this._projectCollapsed = false;
    this._resetProjectView();
    // Kept by the renders that follow (the tab refreshes its live state)
    this._flashRule = ruleId;
    this._expandedList = null;
    this._revealRule(ruleId);
    this._switchTab("rules");
    setTimeout(() => this._ruleRow(ruleId)?.scrollIntoView({ block: "center", behavior: "smooth" }), 300);
    setTimeout(() => {
      if (this._flashRule !== ruleId) return;
      this._flashRule = null;
      this.shadowRoot.querySelector(".rule-row.st-flash")?.classList.remove("st-flash");
    }, 2500);
  }

  async _onTargetExecute(id) {
    try {
      this._updateConfigFromResult(await this._ws("project_rules/target/execute", { target_id: id }));
      this._showToast(this._t("rule_execute_done"));
    } catch (e) { console.error(e); this._showError(e); }
  }
};
