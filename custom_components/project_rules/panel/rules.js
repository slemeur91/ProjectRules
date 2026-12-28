// Project Rules panel -- Rules tab: list, filters, editor, drafts, ordering.
// Mixin of RulesPanel (see project-rules-panel.js).
import { parseClock } from "./time.js";

export const RulesMixin = (Base) => class extends Base {
  // "Do nothing" checked/unchecked in the open editor: the safety
  // switch is hidden (a "do nothing" rule is never a safety rule).
  _applyRuleNoAction(ruleId, none) {
    const root = this.shadowRoot;
    const id = CSS.escape(ruleId);
    const rule = this._edRule(ruleId);
    const field = (f) => root.querySelector(`[data-action="rule-field"][data-id="${id}"][data-field="${f}"]`);
    if (rule) rule.no_action = none;
    const help = root.querySelector(`[data-rule-noaction-help="${id}"]`);
    if (help) help.hidden = !none;
    // The entities of the actions are a good start for "do nothing"
    if (rule && none && !(rule.hold_ids || []).length) {
      rule.hold_ids = this._ruleTargets({ ...rule, no_action: false });
    }
    this._refreshActions(ruleId);
    const safety = root.querySelector(`[data-rule-safety="${id}"]`);
    if (safety) safety.hidden = none;
    const safetyOff = root.querySelector(`[data-rule-safety-off="${id}"]`);
    if (safetyOff) safetyOff.hidden = !none;
    if (none) {
      const s = field("safety");
      if (s) s.checked = false;
      if (rule) rule.safety = false;
      this._applyRuleSafety(ruleId, false);
    }
  }

  // Safety on/off in the open editor: a safety rule is active in every
  // scenario (the chosen ones are kept for unchecking).
  _applyRuleSafety(ruleId, on) {
    const rule = this._edRule(ruleId);
    if (rule) rule.safety = on;
    this._applyRuleScenarioChoice(ruleId);
  }

  // The scenarios are only chosen for a rule that depends on them
  _applyRuleScenarioChoice(ruleId) {
    const rule = this._edRule(ruleId);
    if (!rule) return;
    const id = CSS.escape(ruleId);
    const show = (attr, on) => {
      const el = this.shadowRoot.querySelector(`[${attr}="${id}"]`);
      if (el) el.hidden = !on;
    };
    show("data-rule-scenarios", !rule.independent && !rule.safety);
    show("data-rule-scenarios-all", !rule.independent && !!rule.safety);
  }

  /* ============================================================
   * TAB: Rules
   * ============================================================ */
  // Rules tab filter: a rule without scenario list, a safety or independent
  // rule is active in every scenario.
  _ruleMatchesFilter(r, f) {
    if (f.target && !this._ruleTargets(r).includes(f.target)) return false;
    if (f.scenario && !r.safety && !r.independent && Array.isArray(r.scenario_ids) && !r.scenario_ids.includes(f.scenario)) return false;
    return true;
  }

  _renderRuleFilterBar(f, shown, total) {
    const select = (key, allKey, options) => `<select data-action="rule-filter" data-filter-key="${key}" aria-label="${this._esc(this._t(allKey))}">
        <option value="">${this._esc(this._t(allKey))}</option>
        ${options.map(([value, label]) => `<option value="${this._esc(value)}"${f[key] === value ? " selected" : ""}>${this._esc(label)}</option>`).join("")}
      </select>`;
    const activeId = this._project().active_scenario_id;
    // Only a filter: the active scenario is marked, never changed from here
    const scenarios = Object.values(this._projectScenarios())
      .map(sc => [sc.id, sc.id === activeId ? `${sc.name} (${this._t("scenario_active_suffix")})` : sc.name]);
    const filtering = Object.values(f).some(Boolean);
    return `<div class="log-filter rule-filter-bar">
      ${select("scenario", "rule_filter_all_scenarios", scenarios)}
      ${select("target", "filter_all_targets", this._projectTargets().map(id => [id, this._haEntityName(id)]))}
      ${filtering ? `<button class="btn btn-sm" data-action="rule-filter-clear">${this._esc(this._t("rule_filter_clear"))}</button>
      <span class="rule-filter-count">${shown} / ${total}</span>` : ""}
    </div>`;
  }

  // Filter actually applied: a choice pointing at a deleted target or
  // scenario is ignored (the stored choice is left alone while rendering).
  _effectiveRuleFilter() {
    const f = this._ruleFilter;
    return {
      target: f.target && this._projectTargets().includes(f.target) ? f.target : "",
      scenario: f.scenario && this._projectScenarios()[f.scenario] ? f.scenario : "",
    };
  }

  _renderRules() {
    const rules = this._projectRules();
    const all = this._rulesByPriority(rules);
    const f = this._effectiveRuleFilter();
    const filtering = this._ruleFiltering();
    const matching = filtering ? all.filter(r => this._ruleMatchesFilter(r, f)) : all;

    let html = all.length ? this._renderRuleFilterBar(f, matching.length, all.length) : "";
    // Reordering a partial list would be ambiguous: only without filter
    html += filtering
      ? `<div class="rule-reorder-hint">${this._t("rule_filter_reorder_hint")}</div>`
      : `<div class="rule-reorder-hint">${this._t("rule_reorder_hint")}</div>`;

    const groups = this._ruleLists(all);
    const edited = this._editedRuleList(groups);
    // Its scenario was deleted meanwhile
    if (this._addingRule && !groups.some(g => g.key === this._addingRule)) this._addingRule = false;
    const matches = new Set(matching.map(r => r.id));
    // Rows of a group: those matching the filter, and the one being edited
    const ctx = { filtering, edited };
    const view = groups.map(g => {
      const hidden = f.scenario && g.scenario && g.scenario.id !== f.scenario;
      const found = hidden ? [] : g.rules.filter(r => matches.has(r.id));
      return { ...g, count: found.length, shown: g.rules.filter(r => found.includes(r) || (g.key === edited && r.id === this._expandedRule)) };
    });
    const rows = (g) => g.shown.map((r, i) => this._renderRuleBlock(r, g, i, ctx)).join("");
    const empty = (key) => `<div class="rule-section-empty">${this._esc(this._t(key))}</div>`;

    // The independent rules first: they always win
    const independent = view[0];
    html += this._renderRuleGroup(independent, independent.key === edited,
      `<div class="rule-section-hint">${this._esc(this._t("rule_section_independent_hint"))}</div>`
      + (independent.shown.length ? rows(independent) : empty(filtering ? "rule_filter_none" : "rule_independent_none"))
      + this._renderRuleAdd(independent));

    // Then one group per scenario
    const subgroups = view.slice(1).filter(g => !filtering || g.shown.length || g.key === this._addingRule);
    html += `<div class="rule-section-head">
      <div class="rule-section-title">${this._esc(this._t("rule_section_scenario"))}<span class="rule-section-count">${matching.filter(r => !r.independent).length}</span></div>
      <div class="rule-section-hint">${this._esc(this._t("rule_section_scenario_hint"))}</div>
    </div>`;
    html += subgroups.map(g => this._renderRuleGroup(g, g.key === edited, (g.shown.length ? rows(g) : empty("none")) + this._renderRuleAdd(g))).join("")
      || empty(filtering ? "rule_filter_none" : "none");
    return html;
  }

  /* ---------- Lists of rules: independent, then one per scenario ---------- */
  // A rule of several scenarios is in the list of each one.
  _ruleLists(all = this._rulesByPriority(this._projectRules())) {
    const scenarios = Object.values(this._projectScenarios());
    const lists = [{ key: "independent", rules: all.filter(r => r.independent) }];
    for (const sc of scenarios) lists.push({ key: "sc:" + sc.id, scenario: sc, rules: all.filter(r => this._ruleInScenario(r, sc.id)) });
    const none = all.filter(r => !r.independent && !scenarios.some(sc => this._ruleInScenario(r, sc.id)));
    if (none.length) lists.push({ key: "none", rules: none });
    return lists;
  }

  // List showing a rule: the one it was opened from, else the active scenario
  _ruleListOf(ruleId, lists = this._ruleLists()) {
    const keys = lists.filter(l => l.rules.some(r => r.id === ruleId)).map(l => l.key);
    const active = "sc:" + this._project()?.active_scenario_id;
    return [this._expandedList, active].find(k => keys.includes(k)) || keys[0] || null;
  }

  _editedRuleList(lists) {
    return this._expandedRule ? this._ruleListOf(this._expandedRule, lists) : null;
  }

  // One list unfolded at a time: the active scenario at first, then the one
  // chosen (null: none). With a filter, everything found is unfolded and each
  // list is folded on its own.
  _ruleFiltering() {
    return Object.values(this._effectiveRuleFilter()).some(Boolean);
  }

  _ruleListOpen(key) {
    if (this._ruleFiltering()) return !this._ruleFolded.has(key);
    // Always unfolded around the rule being edited or added
    if (key === this._addingRule) return true;
    const lists = this._ruleLists();
    // Not chosen yet, or its scenario was deleted: the active scenario
    const chosen = this._ruleOpen === null || lists.some(l => l.key === this._ruleOpen)
      ? this._ruleOpen : "sc:" + this._project()?.active_scenario_id;
    return key === (this._editedRuleList(lists) || chosen);
  }

  // The list of the rule being closed stays unfolded (chosen under a filter,
  // or new since the rule moved to the other part)
  _keepEditedList() {
    const key = this._editedRuleList(this._ruleLists());
    if (key) this._ruleOpen = key;
  }

  // Unfolds the list of a rule, to show it
  _revealRule(ruleId) {
    const key = this._ruleListOf(ruleId);
    if (!key) return;
    this._expandedList = key;
    this._ruleFolded.delete(key);
    this._ruleOpen = key;
  }

  // The row of a rule, in the list it was opened from
  _ruleRow(ruleId) {
    const rows = [...this.shadowRoot.querySelectorAll(`.rule-row[data-rule-id="${CSS.escape(ruleId)}"]`)];
    return rows.find(r => r.dataset.list === this._expandedList) || rows[0] || null;
  }

  // Unfolding a list folds the previous one, and closes the rule edited there
  _onRuleListToggle(key) {
    const filtering = this._ruleFiltering();
    const edited = this._editedRuleList(this._ruleLists());
    const open = this._ruleListOpen(key) || key === edited;
    const folds = (k) => !!k && (filtering ? open && k === key : open || k !== key);
    const apply = () => {
      if (folds(edited)) { this._setExpandedRule(null); this._stopCondPreview(); }
      if (folds(this._addingRule)) this._addingRule = false;
      if (!filtering) this._ruleOpen = open ? null : key;
      else if (open) this._ruleFolded.add(key);
      else this._ruleFolded.delete(key);
      this._render();
      this.shadowRoot.querySelector(`[data-action="rule-list-toggle"][data-list="${CSS.escape(key)}"]`)?.focus();
    };
    if (folds(edited)) this._confirmLeaveRule(apply); else apply();
  }

  // One rule: its row and, when open, its editor
  _renderRuleBlock(r, group, i, { filtering, edited }) {
    const activeId = this._project().active_scenario_id;
    const key = group.key;
    const first = i === 0;
    const last = i === group.shown.length - 1;
    const isExpanded = this._expandedRule === r.id && key === edited;
    const dragging = this._dragRuleId === r.id && this._dragList === key ? " dragging" : "";
    const dragOver = this._dragOverId === r.id && this._dragList === key ? " drag-over" : "";
    // A rule of several scenarios: what it does is shown in the active one
    const idle = !!group.scenario && group.scenario.id !== activeId && this._ruleInScenario(r, activeId);
    const matchedTargets = (!idle && (this._config.active_rules || {})[r.id]) || [];
    const isActive = matchedTargets.length > 0;

    const activeClass = (isActive ? " rule-active" : "") + (this._flashRule === r.id && key === this._expandedList ? " st-flash" : "");
    // The row and its editor in one frame, like a scenario card
    let html = `<div class="rule-block${activeClass}${isExpanded ? " expanded" : ""}">`;
    html += filtering
      ? `<div class="rule-row${activeClass}" data-rule-id="${this._esc(r.id)}" data-list="${this._esc(key)}">`
      : `<div class="rule-row${activeClass}${dragging}${dragOver}" draggable="true" data-rule-id="${this._esc(r.id)}" data-list="${this._esc(key)}" data-action="rule-drag">`;
    html += `<span class="drag-handle${filtering ? " drag-handle-off" : ""}"${filtering ? "" : ` title="${this._esc(this._t("drag_handle"))}"`}>&#9783;</span>`;
    // Keyboard/touch alternative to drag & drop
    html += this._moveBtns(`data-id="${this._esc(r.id)}" data-list="${this._esc(key)}"`, "rule-prio-up", "rule-prio-down", "rule_priority_up", "rule_priority_down", filtering || first, filtering || last)
      .replace('class="move-btns"', 'class="move-btns move-btns-v"');
    html += `<div class="rule-info" data-action="rule-expand" data-id="${this._esc(r.id)}" data-list="${this._esc(key)}" tabindex="0" role="button" aria-expanded="${isExpanded ? "true" : "false"}">`;
    html += `<div class="rule-name">`;
    html += `<span class="rule-active-dot ${isActive ? "active" : ""}" title="${isActive ? this._t("rule_active_for") + " " + matchedTargets.length + " " + this._t("rule_targets_count") : this._t("rule_inactive")}"></span>`;
    html += group.scenario && !r.safety && (group.scenario.rules_disabled || []).includes(r.id)
      ? `<span class="sc-rule-disabled" title="${this._esc(this._t("rule_scen_off"))}">${this._esc(r.name)}</span>`
      : this._esc(r.name);
    if (r.safety) {
      const badge = this._t("rule_safety_badge") + (r.manual_rearm ? " · " + this._t("rule_rearm_badge") : "");
      html += `<span class="rule-safety-badge" title="${this._esc(this._t("rule_safety"))}">${this._lucideIcon("shield", 12)}${this._esc(badge)}</span>`;
    }
    if ((r.notify || []).length) {
      html += `<span class="rule-notify-badge" title="${this._esc(this._t("rule_notify_badge"))}" aria-label="${this._esc(this._t("rule_notify_badge"))}">${this._lucideIcon("bell", 12)}</span>`;
    }
    html += this._renderRuleScenarios(r);
    html += '</div>';
    html += '<div class="rule-meta">';
    const rg = this._ruleGroups(r);
    html += rg.n > 1
      ? `<span>${this._t("rule_groups_count").replace("{n}", rg.n)}</span>`
      : `<span>${this._t(rg.ops[0] === "or" ? "rule_op_short_or" : "rule_op_short_and")}</span>`;
    html += '</div>';
    // Condition chips
    html += this._condChipsHtml(r, rg);
    // Then what it does
    const services = [...new Set((r.actions || []).map(a => a.service))].join(", ");
    if (r.no_action) {
      html += `<div class="rule-meta mt-6"><span class="rule-target rule-no-action">${this._lucideIcon("hand", 12)}${this._esc(this._t("rule_no_action"))}</span></div>`;
    } else if (services) {
      html += `<div class="rule-meta mt-6"><span class="rule-target">${this._esc(services)}</span></div>`;
    }
    // Entities, and what happens to them
    html += `<div data-rule-live="${this._esc(r.id)}"${idle ? " data-idle" : ""}>${this._renderRuleLive(r, idle)}</div>`;
    html += '</div>'; // rule-info

    // Enable toggle
    html += `<label class="toggle">
      <input type="checkbox" ${r.enabled ? "checked" : ""} data-action="rule-toggle-enabled" data-id="${this._esc(r.id)}" aria-label="${this._esc(this._t("rule_enabled_aria").replace("{name}", () => r.name || r.id))}">
      <span class="toggle-slider"></span>
    </label>`;

    html += `<button class="btn-icon" data-action="rule-duplicate" data-id="${this._esc(r.id)}" title="${this._esc(this._t("rule_duplicate"))}" aria-label="${this._esc(this._t("rule_duplicate"))}">${this._lucideIcon("copy", 16)}</button>`;
    html += `<button class="btn-icon" data-action="rule-delete" data-id="${this._esc(r.id)}" title="${this._t("delete")}">&#10005;</button>`;
    html += '</div>'; // rule-row

    // Expanded editor
    html += `<div class="rule-editor${isExpanded ? " expanded" : ""}">`;
    if (isExpanded) {
      // The editor works on the draft; the row above shows the saved rule.
      html += this._renderRuleEditor(this._edRule(r.id) || r);
    }
    html += '</div>';
    html += '</div>'; // rule-block
    return html;
  }

  // One list, foldable: the independent rules or those of a scenario
  _renderRuleGroup(group, editing, body) {
    const open = editing || this._ruleListOpen(group.key);
    const sc = group.scenario;
    const active = !!sc && sc.id === this._project().active_scenario_id;
    return `<section class="rule-group${open ? " open" : ""}${active ? " active" : ""}">
      <button class="rule-group-title" data-action="rule-list-toggle" data-list="${this._esc(group.key)}" aria-expanded="${open}">
        <span class="project-chevron" aria-hidden="true">▾</span>
        ${sc?.icon ? `<ha-icon icon="${this._esc(sc.icon)}"></ha-icon>` : ""}
        <span class="rule-group-name">${this._esc(sc ? sc.name : this._t(group.key === "none" ? "rule_list_none" : "rule_section_independent"))}</span>
        ${active ? `<span class="chip">${this._esc(this._t("active"))}</span>` : ""}
        <span class="rule-section-count">${group.count}</span>
      </button>
      ${open ? `<div class="rule-group-body">${body}</div>` : ""}
    </section>`;
  }

  // Add button of a list, or its form
  _renderRuleAdd(group) {
    if (group.key === "none") return "";
    if (this._addingRule === group.key) return this._renderRuleAddForm();
    const label = group.scenario
      ? this._t("rule_add_scenario").replace("{name}", () => group.scenario.name) : this._t("rule_add_independent");
    return `<button class="btn btn-secondary btn-sm" data-action="rule-add-start" data-list="${this._esc(group.key)}">+ ${this._esc(label)}</button>`;
  }

  // Scenarios a rule applies to, shown after its name. A scenario where the
  // rule is switched off (Scenarios tab) is struck through.
  // Nothing for a rule of one scenario: its group says it.
  _renderRuleScenarios(rule) {
    if (rule.independent) return "";
    if (rule.safety) return `<span class="rule-scen">${this._esc(this._t("rule_filter_all_scenarios"))}</span>`;
    const scenarios = this._projectScenarios();
    const ids = Object.keys(scenarios);
    const member = rule.scenario_ids == null ? ids : ids.filter(id => rule.scenario_ids.includes(id));
    if (!member.length) {
      return `<span class="rule-scen rule-scen-none">${this._esc(this._t("rule_scen_none"))}</span>`;
    }
    if (member.length === 1) return "";
    const off = (id) => (scenarios[id].rules_disabled || []).includes(rule.id);
    if (member.length === ids.length && !member.some(off)) {
      return `<span class="rule-scen">${this._esc(this._t("rule_filter_all_scenarios"))}</span>`;
    }
    return member.map(id => off(id)
      ? `<span class="rule-scen rule-scen-off" title="${this._esc(this._t("rule_scen_off"))}">${this._esc(scenarios[id].name || id)}</span>`
      : `<span class="rule-scen">${this._esc(scenarios[id].name || id)}</span>`).join("");
  }

  // Condition chips of a rule (or of a scenario selection line)
  _condChipsHtml(r, rg = this._ruleGroups(r)) {
    let html = "";
    if (r.conditions && r.conditions.length > 0) {
      html += '<div class="chip-group mt-6">';
      const chip = (c, ci) => {
        const invalid = c.type === "ha_condition" && this._config.condition_status?.[r.id]?.[String(ci)]?.valid === false;
        const not = c.negate ? `<b class="chip-not">${this._t("rule_cond_not")}</b> ` : "";
        return `<span class="chip${invalid ? " chip-error" : ""}">${not}${this._esc(this._condChipLabel(c))}</span>`;
      };
      if (rg.n > 1) {
        // One bracketed block per group, joined by the between-groups operator
        const parts = [];
        for (let g = 0; g < rg.n; g++) {
          const members = [...r.conditions.entries()].filter(([, c]) => (parseInt(c.group, 10) || 0) === g);
          if (!members.length) continue;
          const inner = this._t(rg.ops[g] === "or" ? "rule_op_short_or" : "rule_op_short_and");
          parts.push(`<span class="chip-block">${members.map(([ci, c]) => chip(c, ci)).join(`<span class="chip-op">${inner}</span>`)}</span>`);
        }
        html += parts.join(`<span class="chip-op chip-op-between">${this._t(rg.between === "or" ? "rule_op_short_or" : "rule_op_short_and")}</span>`);
      } else {
        for (const [ci, c] of r.conditions.entries()) html += chip(c, ci);
      }
      html += '</div>';
    }
    return html;
  }

  _renderRuleEditor(rule) {
    let html = '';
    const rid = this._esc(rule.id);

    // Name on its own line
    html += `<div class="form-group rule-top-row">
      <span class="rule-inline-label">${this._t("name")}</span>
      <input type="text" class="rule-name-input" value="${this._esc(rule.name)}" data-action="rule-field" data-id="${rid}" data-field="name" maxlength="100" aria-label="${this._esc(this._t("name"))}">
    </div>`;

    const none = !!rule.no_action;
    // Scenarios (null = all) and safety switch on one line
    const scenarios = Object.values(this._projectScenarios());
    const safe = !!rule.safety && !none;
    const scope = (value, label) => `<label><input type="radio" name="rule-scope-${rid}" value="${value}" data-action="rule-scope" data-id="${rid}"${!!rule.independent === (value === "independent") ? " checked" : ""}> ${this._esc(this._t(label))}</label>`;
    html += `<div class="rule-inline-row">
      <span class="rule-inline-label">${this._t("rule_scenarios")}${this._hintToggle(rule.id, "rule_scenarios_hint")}</span>
      <div class="rule-scope" role="radiogroup" aria-label="${this._esc(this._t("rule_scenarios"))}">${scope("independent", "rule_scope_independent")}${scope("scenario", "rule_scope_scenario")}</div>
      <div class="multi-select" data-rule-scenarios="${rid}"${safe || rule.independent ? " hidden" : ""}>${scenarios.map(sc => {
        const member = !Array.isArray(rule.scenario_ids) || rule.scenario_ids.includes(sc.id);
        return `<button class="ms-item${member ? " selected" : ""}" data-action="rule-scenario-toggle" data-rule="${rid}" data-scenario="${this._esc(sc.id)}">${this._esc(sc.name)}</button>`;
      }).join("")}</div>
      <span class="rule-scen" data-rule-scenarios-all="${rid}"${safe && !rule.independent ? "" : " hidden"}>${this._esc(this._t("rule_filter_all_scenarios"))}</span>
      <div class="rule-safety-inline" data-rule-safety="${rid}"${none ? " hidden" : ""}>
        <span class="rule-rearm-inline" data-rule-rearm="${rid}"${rule.safety && !none ? "" : " hidden"}>
          <label><input type="checkbox" ${rule.manual_rearm ? "checked" : ""} data-action="rule-field" data-id="${rid}" data-field="manual_rearm"> ${this._t("rule_manual_rearm")}</label>${this._hintToggle(rule.id, "rule_manual_rearm_hint")}
        </span>
        <span>${this._t("rule_safety")}${this._hintToggle(rule.id, "rule_safety_hint")}</span>
        <label class="toggle">
          <input type="checkbox" ${rule.safety && !none ? "checked" : ""} data-action="rule-field" data-id="${rid}" data-field="safety">
          <span class="toggle-slider"></span>
        </label>
      </div>
      <div class="rule-safety-inline rule-safety-off" data-rule-safety-off="${rid}"${none ? "" : " hidden"}>${this._esc(this._t("rule_safety_no_action"))}</div>
      ${this._hintPanel(rule.id, "rule_scenarios_hint")}
      ${this._hintPanel(rule.id, "rule_safety_hint")}
      ${this._hintPanel(rule.id, "rule_manual_rearm_hint")}
    </div>`;

    // Conditions, organised in groups
    const condCount = (rule.conditions || []).length;
    const allCollapsed = condCount > 0 && rule.conditions.every((_, i) => this._isCondCollapsed(rule.id, i));
    html += `<div class="rule-conditions-label"><span>${this._t("rule_conditions")}</span>${condCount > 1
      ? `<button class="cond-collapse-all" data-action="rule-cond-collapse-all" data-rule="${this._esc(rule.id)}">${this._t(allCollapsed ? "cond_expand_all" : "cond_collapse_all")}</button>` : ""}</div>`;
    html += `<div class="rule-timeline" data-rule-timeline="${this._esc(rule.id)}">${this._renderRuleTimeline(rule)}</div>`;
    html += this._renderConditionGroups(rule);

    // Then what the rule does
    html += `<div class="rule-conditions-label"><span>${this._t("rule_actions")}${this._hintToggle(rule.id, "rule_actions_hint")}</span></div>
      ${this._hintPanel(rule.id, "rule_actions_hint")}`;
    // "Do nothing", or the actions below
    html += `<div class="form-group rule-top-row rule-action-row" data-rule-top="${rid}">
      <label class="rule-noaction-inline">
        <input type="checkbox" ${none ? "checked" : ""} data-action="rule-field" data-id="${rid}" data-field="no_action">
        <span>${this._t("rule_no_action")}</span>
      </label>
      <div class="hint-panel rule-noaction-help" data-rule-noaction-help="${rid}"${none ? "" : " hidden"}>${this._esc(this._t("rule_no_action_hint"))}</div>
    </div>`;
    html += `<div data-rule-actions="${rid}">${this._renderActions(rule)}</div>`;

    // Notification (channels of the settings)
    html += this._renderRuleNotify(rule);

    // Save button
    // Cancel and Save are greyed while nothing changed (see _refreshRuleActions)
    html += `<div class="rule-editor-actions">
      <button class="btn btn-secondary rule-execute" data-action="rule-execute" data-id="${this._esc(rule.id)}" title="${this._esc(this._t("rule_execute_hint"))}">${this._t("rule_execute")}</button>
      <button class="btn btn-secondary" data-action="rule-cancel" data-id="${this._esc(rule.id)}" title="${this._esc(this._t("rule_cancel_hint"))}" disabled>${this._t("cancel")}</button>
      <button class="btn btn-primary" data-action="rule-save" data-id="${this._esc(rule.id)}" disabled>${this._t("save")}</button>
    </div>`;

    return html;
  }

  _renderRuleAddForm() {
    // What is typed survives the renders
    const typed = (field) => this.shadowRoot.querySelector(`[data-rule-new-field="${field}"]`);
    let html = `<div class="inline-form mt-16">
      <div class="form-group">
        <label>${this._t("name")}</label>
        <input type="text" value="${this._esc(typed("name")?.value || "")}" data-rule-new-field="name" maxlength="100" placeholder="${this._t("name")}">
      </div>
      <label class="rule-noaction-inline rule-noaction-new">
        <input type="checkbox" data-rule-new-field="no_action"${typed("no_action")?.checked ? " checked" : ""}>
        <span>${this._t("rule_no_action")}</span>
      </label>
      <div class="form-actions">
        <button class="btn btn-secondary" data-action="rule-add-cancel">${this._t("cancel")}</button>
        <button class="btn btn-primary" data-action="rule-add-save">${this._t("add")}</button>
      </div>
    </div>`;
    return html;
  }

  /* ---------- Drag delegation ---------- */
  _handleDragStart(e) {
    const row = e.target.closest('[data-action="rule-drag"]');
    if (!row) return;
    this._dragRuleId = row.dataset.ruleId;
    this._dragList = row.dataset.list;
    row.classList.add("dragging");
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", row.dataset.ruleId);
  }

  _handleDragEnd(e) {
    const row = e.target.closest('[data-action="rule-drag"]');
    if (!row) return;
    this._dragRuleId = null;
    this._dragOverId = null;
    this.shadowRoot.querySelectorAll(".rule-row").forEach(r => {
      r.classList.remove("dragging");
      r.classList.remove("drag-over");
    });
  }

  _handleDragOver(e) {
    const row = e.target.closest('[data-action="rule-drag"]');
    // A rule is only moved within its own list
    if (!row || !this._dragRuleId || row.dataset.list !== this._dragList) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (row.dataset.ruleId !== this._dragRuleId) {
      this._dragOverId = row.dataset.ruleId;
      this.shadowRoot.querySelectorAll(".rule-row").forEach(r => r.classList.remove("drag-over"));
      row.classList.add("drag-over");
    }
  }

  _handleDragLeave(e) {
    const row = e.target.closest('[data-action="rule-drag"]');
    if (row) row.classList.remove("drag-over");
  }

  async _handleDrop(e) {
    const row = e.target.closest('[data-action="rule-drag"]');
    if (!row) return;
    e.preventDefault();
    row.classList.remove("drag-over");
    const draggedId = e.dataTransfer.getData("text/plain");
    const targetId = row.dataset.ruleId;
    if (draggedId !== targetId && draggedId === this._dragRuleId && row.dataset.list === this._dragList) {
      const rules = this._projectRules();
      const sorted = this._rulesByPriority(rules);
      const ids = sorted.map(r => r.id);
      const fromIdx = ids.indexOf(draggedId);
      const toIdx = ids.indexOf(targetId);
      if (fromIdx !== -1 && toIdx !== -1) {
        ids.splice(fromIdx, 1);
        ids.splice(toIdx, 0, draggedId);
        await this._reorderRules(ids);
      }
    }
    this._dragRuleId = null;
    this._dragOverId = null;
  }

  async _reorderRules(ids) {
    try {
      const result = await this._ws("project_rules/rule/reorder", { rule_ids: ids });
      this._updateConfigFromResult(result);
      return true;
    } catch (err) { console.error(err); this._showError(err); return false; }
  }

  // Up/down buttons: move a rule just before or after its neighbour in the list.
  async _onRuleMove(ruleId, delta, list) {
    if (this._ruleMoving) return;
    const rows = (this._ruleLists().find(l => l.key === list)?.rules || []).map(r => r.id);
    const from = rows.indexOf(ruleId);
    const next = rows[from + delta];
    if (from === -1 || next === undefined) return;
    // The order is common to the whole project
    const ids = this._rulesByPriority(this._projectRules()).map(r => r.id).filter(id => id !== ruleId);
    ids.splice(ids.indexOf(next) + (delta > 0 ? 1 : 0), 0, ruleId);
    this._ruleMoving = true;
    let ok = false;
    try { ok = await this._reorderRules(ids); } finally { this._ruleMoving = false; }
    if (!ok) return;
    // Keep keyboard focus on the moved rule (fall back to the other arrow at the ends)
    const row = [...this.shadowRoot.querySelectorAll(`.rule-row[data-rule-id="${CSS.escape(ruleId)}"]`)].find(r => r.dataset.list === list);
    if (!row) return;
    const want = row.querySelector(`[data-action="${delta < 0 ? "rule-prio-up" : "rule-prio-down"}"]`);
    const other = row.querySelector(`[data-action="${delta < 0 ? "rule-prio-down" : "rule-prio-up"}"]`);
    (want && !want.disabled ? want : other)?.focus();
  }

  async _onRuleToggleEnabled(ruleId, checked, el = null) {
    try {
      const result = await this._ws("project_rules/rule/update", { rule_id: ruleId, enabled: checked });
      this._updateConfigFromResult(result);
    } catch (e) {
      console.error(e);
      if (el) el.checked = !checked;
      this._showError(e);
    }
  }

  _onRuleDelete(ruleId) {
    this._showConfirm(this._t("confirm_delete"), async () => {
      try {
        const result = await this._ws("project_rules/rule/delete", { rule_id: ruleId });
        if (this._expandedRule === ruleId) this._setExpandedRule(null);
        this._updateConfigFromResult(result);
      } catch (e) { console.error(e); this._showError(e); }
    });
  }

  _ruleEditorEl(ruleId) {
    const row = this.shadowRoot.querySelector(`.rule-block.expanded .rule-row[data-rule-id="${CSS.escape(ruleId)}"]`);
    return row && row.nextElementSibling && row.nextElementSibling.classList.contains("rule-editor") ? row.nextElementSibling : null;
  }

  // First invalid field of the open rule editor (marked red), or null.
  // An empty/invalid number would otherwise silently keep its old value.
  _ruleEditorInvalid(ruleId) {
    const editor = this._ruleEditorEl(ruleId);
    if (!editor) return null;
    let first = null;
    for (const el of editor.querySelectorAll("input, select, textarea")) {
      if (el.disabled || el.type === "hidden") continue;
      const badTime = el.hasAttribute("data-time") && parseClock(el.value) === null;
      if (badTime || el.classList.contains("input-invalid") || this._fieldBadValidity(el)) {
        if (!el.classList.contains("input-invalid")) this._setInputInvalid(el, this._t(badTime ? "input_invalid_time" : "input_invalid_number"));
        if (!first) first = el;
      }
    }
    return first;
  }

  // Something to save or to drop in the open editor: a change, or a field
  // whose content was not taken (invalid value, entity typed but not added)
  _ruleEditorTouched(ruleId) {
    if (this._ruleDraftDirty()) return true;
    const editor = this._ruleEditorEl(ruleId);
    return !!editor && [...editor.querySelectorAll("input, select, textarea")].some(el => !el.disabled && (
      el.classList.contains("input-invalid") || this._fieldBadValidity(el)
      || (el.hasAttribute("data-time") && parseClock(el.value) === null)
      || (el.dataset.action === "entity-add" && !!el.value.trim())));
  }

  // Cancel and Save of the open rule: usable only once something changed,
  // and not while it is being saved
  _refreshRuleActions() {
    const id = this._ruleDraft?.id;
    const button = (action) => this.shadowRoot?.querySelector(`.rule-editor-actions [data-action="${action}"][data-id="${CSS.escape(id)}"]`);
    const save = id ? button("rule-save") : null;
    if (!save) return;
    const saving = this._ruleSaving === id;
    save.textContent = this._t(saving ? "saving" : "save");
    save.disabled = button("rule-cancel").disabled = !!this._ruleSaving || !this._ruleEditorTouched(id);
  }

  async _onRuleSave(ruleId) {
    if (this._ruleSaving) return;
    // An entity typed but not added yet would be lost
    const pending = [...this.shadowRoot.querySelectorAll(`[data-action="entity-add"][data-rule="${CSS.escape(ruleId)}"]`)].find(el => el.value.trim());
    if (pending) {
      this._showToast(this._t("entity_pending"), true);
      pending.focus();
      return;
    }
    const incomplete = this._incompleteAction(this._edRule(ruleId) || {});
    if (incomplete !== null) {
      this._showToast(incomplete === "hold" ? this._t("hold_none") : this._t("action_incomplete").replace("{n}", incomplete + 1), true);
      this._focusEntityInput(ruleId, incomplete);
      return;
    }
    const unsent = this._incompleteNotify(this._edRule(ruleId) || {});
    if (unsent) {
      this._showIncompleteNotify(this._edRule(ruleId), unsent);
      return;
    }
    const invalid = this._ruleEditorInvalid(ruleId);
    if (invalid) {
      this._showToast(this._t("rule_invalid_fields"), true);
      // Field hidden in a collapsed condition card: expand that card first
      const card = invalid.closest && invalid.closest(".condition-card.collapsed");
      if (card && card.dataset.condCard) {
        const key = card.dataset.condCard;
        const cut = key.lastIndexOf(":");
        const idx = parseInt(key.slice(cut + 1), 10);
        if (Number.isInteger(idx)) this._setCondCollapsed(key.slice(0, cut), idx, false);
      }
      if (invalid.offsetParent !== null) {
        invalid.scrollIntoView({ block: "center", behavior: "smooth" });
        invalid.focus({ preventScroll: true });
      }
      return;
    }
    this._ruleSaving = ruleId;
    this._refreshRuleActions();
    try { await this._sendRule(ruleId); } finally {
      this._ruleSaving = null;
      this._refreshRuleActions();
    }
  }

  async _sendRule(ruleId) {
    // YAML conditions: wait until params.config matches the typed YAML
    await this._flushHaValidations(ruleId);
    const data = this._collectRuleEditorData(ruleId);
    if (!data) return;
    const draft = () => (this._ruleDraft?.id === ruleId ? JSON.stringify(this._ruleDraft.rule) : null);
    const sent = draft();
    // A valid YAML condition the form can show goes back to the form view
    // (templates and other complex conditions stay in YAML).
    (data.conditions || []).forEach((c, idx) => {
      if (!c || c.type !== "ha_condition" || !c.params || c.params.ui !== "yaml") return;
      const live = this._haLive && this._haLive[ruleId + ":" + idx];
      if (live && (live.pending || live.valid === false)) return;
      if (this._haFormModel(c.params.config, c.params.op)) c.params = { ...c.params, ui: "form" };
    });
    try {
      const result = await this._ws("project_rules/rule/update", data);
      // Changed while it was being saved: that stays in the editor, to save
      this._syncRuleDraftFromDom();
      this._updateConfigFromResult(result, { resetDraft: sent !== null && draft() === sent });
      this._refreshCondPreview();
    } catch (e) { console.error(e); this._showError(e); }
  }

  // Apply a structural change (conditions/groups) to the editor draft only:
  // like every other edit it reaches the server with "Save". Callers flush
  // pending HA validations first. indexMap(oldIdx) -> newIdx | null keeps the
  // collapsed state and live HA status of each card with its condition.
  // Resolves to true when applied.
  async _saveRuleStructure(ruleId, conditions, groups, indexMap = null) {
    if (ruleId === this._expandedRule) this._syncRuleDraftFromDom();
    const rule = this._edRule(ruleId);
    if (!rule) { this._render(); return false; }
    // Indices may change: void pending validations and previews.
    this._cancelHaTimers(ruleId);
    this._previewSeq++;
    if (conditions) rule.conditions = conditions.map(c => ({ ...c }));
    if (groups) {
      rule.group_operators = [...groups.ops];
      rule.condition_operator = groups.between;
    }
    // A single group left: its own operator is the rule's operator (the
    // "between groups" one no longer applies).
    const info = this._ruleGroups(rule);
    if (info.n === 1) {
      rule.group_operators = [info.ops[0]];
      rule.condition_operator = info.ops[0];
    }
    if (indexMap) this._remapRuleIndexState(ruleId, indexMap);
    // The DOM still shows the old structure: don't read it back into the
    // draft while re-rendering (indices changed).
    this._noDomSync = true;
    try { this._render(); } finally { this._noDomSync = false; }
    this._refreshCondPreview();
    return true;
  }

  // Move per-condition editor state (collapsed cards, live HA status) to the
  // new condition indices; null drops the entry.
  _remapRuleIndexState(ruleId, indexMap) {
    const pre = ruleId + ":";
    const remap = (keys, put) => {
      for (const key of keys) {
        if (!key.startsWith(pre)) continue;
        const next = indexMap(parseInt(key.slice(pre.length), 10));
        if (next != null) put(pre + next, key);
      }
    };
    if (this._collapsedConds) {
      const old = this._collapsedConds;
      const next = new Set([...old].filter(k => !k.startsWith(pre)));
      remap(old, (k) => next.add(k));
      this._collapsedConds = next;
    }
    if (this._haLive) {
      const old = this._haLive;
      const next = {};
      for (const [k, v] of Object.entries(old)) if (!k.startsWith(pre)) next[k] = v;
      remap(Object.keys(old), (k, from) => { if (!old[from].pending) next[k] = old[from]; });
      this._haLive = next;
    }
  }

  async _onRuleAddSave(btn) {
    const form = btn.closest(".inline-form");
    if (!form) return;
    const name = form.querySelector('[data-rule-new-field="name"]')?.value || "";
    // A double click adds one rule
    if (this._nameMissing(form, name) || this._ruleAdding) return;
    this._ruleAdding = true;
    try {
      const data = { project_id: this._projectId, name: name.trim(), independent: this._addingRule === "independent" };
      if (!data.independent) data.scenario_ids = [this._addingRule.slice(3)];
      if (form.querySelector('[data-rule-new-field="no_action"]')?.checked) data.no_action = true;
      const result = await this._ws("project_rules/rule/add", data);
      this._addingRule = false;
      this._updateConfigFromResult(result);
    } catch (e) { console.error(e); this._showError(e); } finally { this._ruleAdding = false; }
  }

  // Rule as the editor sees it: the draft of the open rule, else the saved one.
  _edRule(ruleId) {
    if (ruleId == null) return null;
    const d = this._ruleDraft;
    if (d && d.id === ruleId) return d.rule;
    const saved = (this._config && this._config.rules || {})[ruleId] || null;
    // The open editor always works on a draft (created on first use)
    if (saved && ruleId === this._expandedRule) {
      this._ruleDraft = { id: ruleId, rule: this._clone(saved) };
      return this._ruleDraft.rule;
    }
    return saved;
  }

  // Copy placed right below the original, active, and opened for editing.
  async _onRuleDuplicate(ruleId) {
    const rule = (this._config.rules || {})[ruleId];
    if (!rule || this._ruleAdding) return;
    this._ruleAdding = true;
    try {
      const suffix = " - " + this._t("rule_copy_suffix");
      // Rule names are limited to 100 characters (room left for " 2", " 3"...)
      const name = rule.name.slice(0, Math.max(1, 97 - suffix.length)).trimEnd() + suffix;
      const result = await this._ws("project_rules/rule/duplicate", { rule_id: ruleId, name });
      this._setExpandedRule(null);
      this._updateConfigFromResult(result);
      if (result.new_rule_id) {
        this._setExpandedRule(result.new_rule_id);
        this._revealRule(result.new_rule_id);
        this._render();
        this._startCondPreview();
        setTimeout(() => this._ruleRow(result.new_rule_id)?.scrollIntoView({ block: "center", behavior: "smooth" }), 50);
      }
    } catch (e) { console.error(e); this._showError(e); } finally { this._ruleAdding = false; }
  }

  // Open another rule editor (or none): the previous draft is discarded.
  _setExpandedRule(ruleId) {
    this._discardRuleDraft();
    this._selEdit = null;
    this._expandedRule = ruleId || null;
    const saved = ruleId ? (this._config && this._config.rules || {})[ruleId] : null;
    if (saved) {
      this._ruleDraft = { id: ruleId, rule: this._clone(saved) };
      // Existing conditions open collapsed; conditions added afterwards open expanded.
      if (!this._collapsedConds) this._collapsedConds = new Set();
      const pre = ruleId + ":";
      for (const k of [...this._collapsedConds]) if (k.startsWith(pre)) this._collapsedConds.delete(k);
      (saved.conditions || []).forEach((_, i) => this._collapsedConds.add(pre + i));
    }
  }

  _discardRuleDraft() {
    const d = this._ruleDraft;
    if (!d) return;
    this._ruleDraft = null;
    // Pending validations/previews refer to the discarded conditions
    this._cancelHaTimers(d.id);
    this._previewSeq++;
    if (this._haLive) {
      const pre = d.id + ":";
      for (const k of Object.keys(this._haLive)) if (k.startsWith(pre)) delete this._haLive[k];
    }
  }

  // Copy the editor fields that live only in the DOM (name, scenario
  // chips) into the draft.
  _syncRuleDraftFromDom() {
    const d = this._ruleDraft;
    if (!d || this._noDomSync || !this.shadowRoot) return;
    const root = this.shadowRoot;
    const id = CSS.escape(d.id);
    const field = (f) => root.querySelector(`[data-action="rule-field"][data-id="${id}"][data-field="${f}"]`);
    const nameEl = field("name");
    if (!nameEl) return; // editor not rendered
    const r = d.rule;
    r.name = nameEl.value;
    const noneEl = field("no_action");
    if (noneEl && !!noneEl.checked !== !!r.no_action) r.no_action = !!noneEl.checked;
    const safetyEl = field("safety");
    if (safetyEl) r.safety = !!safetyEl.checked && !r.no_action;
    const rearmEl = field("manual_rearm");
    if (rearmEl && !!rearmEl.checked !== !!r.manual_rearm) r.manual_rearm = !!rearmEl.checked;
    const scopeEl = root.querySelector(`[data-action="rule-scope"][data-id="${id}"]:checked`);
    if (scopeEl) r.independent = scopeEl.value === "independent";
    const chips = (action, attr) => [...root.querySelectorAll(`[data-action="${action}"][data-rule="${id}"].selected`)].map(el => el.dataset[attr]);
    r.scenario_ids = chips("rule-scenario-toggle", "scenario");
  }

  // True when the open rule's draft differs from the saved rule.
  _ruleDraftDirty() {
    const d = this._ruleDraft;
    if (!d) return false;
    if (this._selEdit && d.id === this._selEdit.id) return this._selDirty();
    const saved = (this._config && this._config.rules || {})[d.id];
    if (!saved) return false;
    this._syncRuleDraftFromDom();
    // Scenario order is not meaningful
    const norm = (p) => JSON.stringify({ ...p, scenario_ids: [...p.scenario_ids].sort() });
    return norm(this._buildRulePayload(d.id, d.rule)) !== norm(this._buildRulePayload(d.id, saved));
  }

  // Run `then` after the user agreed to drop unsaved rule edits (if any).
  _confirmLeaveRule(then) {
    if (this._ruleDraftDirty()) this._showConfirm(this._t("rule_unsaved_confirm"), then, this._t("discard"));
    else then();
  }

  // Condition params as saved: a stability duration of 0 is not stored (the
  // backend drops it), so the draft and the saved rule compare equal.
  _condParamsPayload(params) {
    const p = { ...(params || {}) };
    if ("for_minutes" in p && !(Number(p.for_minutes) > 0)) delete p.for_minutes;
    return p;
  }

  _buildRulePayload(ruleId, rule) {
    const { between: op, ops: groupOps } = this._ruleGroups(rule);
    // scenario_ids null = member of every scenario (all chips selected)
    const scenarioIds = Array.isArray(rule.scenario_ids)
      ? [...rule.scenario_ids] : Object.keys(this._projectScenarios());
    const conditions = (rule.conditions || []).map(c => ({
      type: c.type, params: this._condParamsPayload(c.params),
      group: Math.min(parseInt(c.group, 10) || 0, Math.max(groupOps.length - 1, 0)),
      negate: !!c.negate,
    }));
    return {
      rule_id: ruleId,
      name: String(rule.name ?? "").trim(),
      condition_operator: op,
      group_operators: groupOps,
      scenario_ids: scenarioIds,
      independent: !!rule.independent,
      safety: !!rule.safety && !rule.no_action,
      no_action: !!rule.no_action,
      manual_rearm: !!rule.manual_rearm && !!rule.safety && !rule.no_action,
      actions: this._actionsPayload(rule.actions),
      hold_ids: [...(rule.hold_ids || [])],
      notify: this._notifyPayload(rule.notify),
      conditions: conditions
    };
  }

  // Payload of rule/update for the open editor (draft + DOM-only fields).
  _collectRuleEditorData(ruleId) {
    if (ruleId === this._expandedRule) this._syncRuleDraftFromDom();
    const rule = this._edRule(ruleId);
    if (!rule) return null;
    return this._buildRulePayload(ruleId, rule);
  }
};
