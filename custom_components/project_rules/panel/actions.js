// Project Rules panel -- actions of a rule and their entities.
// Mixin of RulesPanel (see project-rules-panel.js).

// Services with a form; any other data is written in YAML.
// attr: the choices are read from this attribute of the entities.
const FIELDS = {
  "light.turn_on": [{ key: "brightness_pct", min: 1, max: 100, integer: true }],
  // The mode is optional: left empty, the thermostat keeps its mode
  "climate.set_temperature": [
    { key: "temperature", required: true },
    { key: "hvac_mode", attr: "hvac_modes", optional: true },
  ],
  "climate.set_hvac_mode": [{ key: "hvac_mode", attr: "hvac_modes" }],
  "cover.set_cover_position": [{ key: "position", min: 0, max: 100, integer: true, required: true }],
  "number.set_value": [{ key: "value", required: true }],
  "input_number.set_value": [{ key: "value", required: true }],
  "select.select_option": [{ key: "option", attr: "options" }],
  "input_select.select_option": [{ key: "option", attr: "options" }],
};

const ENTITY_ID = /^[a-z0-9_]+\.[a-z0-9_]+$/;

// A Home Assistant template ("{{ states('input_number.x') }}"), rendered
// by the server when the command is sent
const TEMPLATE = /\{[{%#]/;
const isTemplate = (v) => typeof v === "string" && TEMPLATE.test(v);
// What a number field accepts: a number (comma or dot), an entity whose
// state is the value, or a template
const ENTITY_OR_TEMPLATE = "\\s*[a-z0-9_]+\\.[a-z0-9_]+\\s*|.*\\{[\\{%#][\\s\\S]*";
const NUMBER_OR_TEMPLATE = "\\s*-?\\d+(?:[.,]\\d+)?\\s*|" + ENTITY_OR_TEMPLATE;
const INTEGER_OR_TEMPLATE = "\\s*-?\\d+\\s*|" + ENTITY_OR_TEMPLATE;
// An entity is stored as the template reading its state, and shown back as
// the entity alone
const STATES_OF = /^\{\{\s*states\(\s*(['"])([a-z0-9_]+\.[a-z0-9_]+)\1\s*\)\s*\}\}$/;
const entityOfTemplate = (v) => (typeof v === "string" && STATES_OF.exec(v.trim())?.[2]) || null;
// Entities offered in a number field
const VALUE_DOMAINS = ["input_number", "number", "sensor"];

// Form fields of a service, null when its data is only written in YAML
function formFields(service) {
  return FIELDS[service] || (/\.(turn_on|turn_off|toggle)$/.test(service) ? [] : null);
}

// JSON values are valid YAML: one "key: value" per line
export function dumpYaml(data) {
  return Object.entries(data || {}).map(([k, v]) => `${/^[a-z_]\w*$/i.test(k) && !/^(y|n|yes|no|on|off|true|false|null)$/i.test(k) ? k : JSON.stringify(k)}: ${JSON.stringify(v)}`).join("\n");
}

export const ActionsMixin = (Base) => class extends Base {
  /* ============================================================
   * Names
   * ============================================================ */
  async _loadCommandServices() {
    try {
      const { services } = await this._ws("project_rules/command/services");
      const changed = JSON.stringify(services) !== JSON.stringify(this._commandServices);
      this._commandServices = services;
      if (changed && this._expandedRule) this._refreshActions(this._expandedRule);
    } catch (e) { console.error(e); }
  }

  _domainName(domain) {
    return this._hass?.localize?.(`component.${domain}.title`) || domain;
  }

  _serviceName(service) {
    const [domain, name] = service.split(".");
    const label = this._hass?.localize?.(`component.${domain}.services.${name}.name`)
      || this._hass?.services?.[domain]?.[name]?.name;
    return label ? `${label} (${service})` : service;
  }

  // Entities a rule applies to (same as Rule.target_ids in models.py)
  _ruleTargets(rule) {
    if (rule.no_action) return rule.hold_ids || [];
    return [...new Set((rule.actions || []).flatMap(a => a.entity_ids || []))];
  }

  // Type of the entities of an action ("" while it has none: any type)
  _actionDomain(action) {
    return (action.entity_ids || [])[0]?.split(".")[0] || "";
  }

  // Choices every selected entity offers (the others would refuse it)
  _commonChoices(entityIds, attr) {
    const lists = entityIds.map(id => this._hass?.states?.[id]?.attributes?.[attr]).filter(Array.isArray);
    return lists.length ? lists.reduce((a, b) => a.filter(x => b.includes(x))).map(String) : [];
  }

  /* ============================================================
   * Rule editor: entities
   * ============================================================ */
  // Selected entities and a field adding one. at: attributes telling which
  // list it is (an action, or the entities of a "do nothing" rule).
  _renderEntityPicker(entityIds, domain, at) {
    return `<div class="entity-picker">
      ${entityIds.map(id => `<span class="ms-item selected entity-chip" title="${this._esc(id)}">${this._esc(this._haEntityName(id))}${this._hass?.states?.[id] ? "" : ` (${this._esc(this._t("target_missing"))})`}
        <button data-action="entity-remove" ${at} data-entity="${this._esc(id)}" aria-label="${this._esc(this._t("entity_remove") + " " + this._haEntityName(id))}">&#10005;</button></span>`).join("")}
      <input type="text" data-action="entity-add" ${at} list="entities-${this._esc(domain)}" placeholder="${this._esc(this._t(entityIds.length ? "entity_add_more" : "entity_add"))}" aria-label="${this._esc(this._t("entity_add"))}" autocapitalize="off" spellcheck="false">
    </div>`;
  }

  // Suggestions, once per type used in the editor ("" = every type)
  _renderEntityLists(domains, available) {
    const ids = Object.keys(this._hass?.states || {}).sort();
    return [...new Set(domains)].map(d => `<datalist id="entities-${this._esc(d)}">${ids
      .filter(id => (d ? id.startsWith(d + ".") : !available || available[id.split(".")[0]]))
      .map(id => `<option value="${this._esc(id)}">${this._esc(this._haEntityName(id))}</option>`).join("")}</datalist>`).join("");
  }

  /* ============================================================
   * Rule editor: actions
   * ============================================================ */
  _renderActions(rule) {
    const rid = this._esc(rule.id);
    if (rule.no_action) {
      return `<div class="form-group"><label>${this._t("hold_entities")}</label>
        ${this._renderEntityPicker(rule.hold_ids || [], "", `data-rule="${rid}" data-idx="hold"`)}
        ${this._renderEntityLists([""], null)}</div>`;
    }
    const actions = rule.actions || [];
    return `${actions.map((a, i) => this._renderAction(rule, a, i, actions.length)).join("")}
      ${actions.length ? "" : `<div class="command-note">${this._esc(this._t("actions_none"))}</div>`}
      <button class="btn btn-secondary btn-sm" data-action="action-add" data-rule="${rid}">+ ${this._t("action_add")}</button>
      ${this._renderEntityLists(actions.map(a => this._actionDomain(a)), this._commandServices)}
      ${this._renderValueEntities()}`;
  }

  // Suggestions of a number field: entities holding a number
  _renderValueEntities() {
    const ids = Object.keys(this._hass?.states || {}).sort()
      .filter(id => VALUE_DOMAINS.includes(id.split(".")[0]) && !isNaN(parseFloat(this._hass.states[id].state)));
    return `<datalist id="value-entities">${ids
      .map(id => `<option value="${this._esc(id)}">${this._esc(this._haEntityName(id))}</option>`).join("")}</datalist>`;
  }

  _renderAction(rule, action, idx, count) {
    const at = `data-rule="${this._esc(rule.id)}" data-idx="${idx}"`;
    const domain = this._actionDomain(action);
    const services = (this._commandServices || {})[domain] || [];
    const option = (s, label) => `<option value="${this._esc(s)}"${s === action.service ? " selected" : ""}>${this._esc(label)}</option>`;
    let service = "";
    if (domain && !services.length && !action.service) {
      service = `<div class="command-note">${this._esc(this._t("commands_no_service"))}</div>`;
    } else if (domain) {
      service = `<div class="form-group"><label>${this._t("action_service")}</label>
        <select data-action="action-service" ${at} aria-label="${this._esc(this._t("action_service"))}">
          ${services.includes(action.service) ? "" : option(action.service, `${action.service} (${this._t("command_unavailable")})`)}
          ${services.map(s => option(s, this._serviceName(s))).join("")}
        </select></div>
        <div class="command-body">${this._renderActionData(action, at)}</div>`;
    }
    return `<div class="condition-card">
      <div class="cond-header">
        <span class="cond-type">${this._esc(this._t("action_title").replace("{n}", idx + 1))}${domain ? " – " + this._esc(this._domainName(domain)) : ""}</span>
        <span class="cond-head-right">
          ${this._moveBtns(at, "action-up", "action-down", "action_up", "action_down", idx === 0, idx === count - 1)}
          <button class="btn-icon" data-action="action-delete" ${at} title="${this._t("delete")}" aria-label="${this._esc(this._t("action_delete").replace("{n}", idx + 1))}">&#10005;</button>
        </span>
      </div>
      <div class="form-group"><label>${this._t("action_entities")}</label>
        ${this._renderEntityPicker(action.entity_ids || [], domain, at)}</div>
      ${service}
    </div>`;
  }

  _renderActionData(action, at) {
    const fields = formFields(action.service);
    const yaml = action.yaml !== undefined || !fields
      || Object.keys(action.data || {}).some(k => !fields.some(f => f.key === k))
      // A number field takes a template too, a list of choices does not
      || fields.some(f => f.attr && isTemplate((action.data || {})[f.key]));
    if (yaml) {
      const text = action.yaml ?? dumpYaml(action.data);
      return `<textarea class="ha-yaml" rows="${Math.max(2, text.split("\n").length + 1)}" spellcheck="false" data-action="action-yaml" ${at} placeholder="${this._esc(this._t("command_yaml_placeholder"))}" aria-label="${this._esc(this._t("command_data"))}">${this._esc(text)}</textarea>`;
    }
    return fields.map(f => this._renderActionField(action, f, at)).join("")
      + `<button class="btn btn-secondary btn-sm" data-action="action-to-yaml" ${at}>${this._t("command_edit_yaml")}</button>`;
  }

  _renderActionField(action, f, at) {
    const value = (action.data || {})[f.key];
    const attrs = `data-action="action-field" ${at} data-key="${f.key}"`;
    let input;
    if (f.attr) {
      const choices = this._commonChoices(action.entity_ids || [], f.attr);
      const shown = value === undefined || choices.includes(String(value)) ? choices : [String(value), ...choices];
      input = `<select ${attrs}${f.optional ? "" : " required"}><option value="">${this._esc(this._t(f.optional ? "action_keep" : "action_choose"))}</option>${shown.map(o => `<option value="${this._esc(o)}"${String(value) === o ? " selected" : ""}>${this._esc(o)}</option>`).join("")}</select>`;
    } else {
      // Text, not type="number": an entity or a template is accepted as well
      const shown = value === undefined || value === null ? "" : entityOfTemplate(value) || String(value);
      input = `<span class="entity-field"><input type="text" spellcheck="false" autocapitalize="off" list="value-entities" data-entity-hint ${attrs} value="${this._esc(shown)}"`
        + ` pattern="${f.integer ? INTEGER_OR_TEMPLATE : NUMBER_OR_TEMPLATE}"`
        + ` placeholder="${this._esc(this._t("command_number_or_template"))}"`
        + ` title="${this._esc(this._t("command_number_or_template_hint"))}"`
        + `${f.integer ? ' data-integer="1"' : ""}${f.min != null ? ` data-min="${f.min}"` : ""}${f.max != null ? ` data-max="${f.max}"` : ""}${f.required ? " required" : ""}>${this._entityHint(shown)}</span>`;
    }
    // A template or an entity is long: the field takes the whole line
    const wide = !f.attr && isTemplate(value) ? " wide" : "";
    return `<label class="command-field${wide}"><span>${this._esc(this._t("command_" + f.key))}</span>${input}</label>`;
  }

  // Only this block is rebuilt: the rest of the editor keeps its focus
  _refreshActions(ruleId) {
    const box = this.shadowRoot.querySelector(`[data-rule-actions="${CSS.escape(ruleId)}"]`);
    const rule = this._edRule(ruleId);
    if (box && rule) box.innerHTML = this._renderActions(rule);
  }

  // Draft action of the element, or the holder of the "do nothing" entities
  _actionAt(el) {
    const rule = this._edRule(el.dataset.rule);
    if (!rule) return null;
    if (el.dataset.idx === "hold") return { rule, ids: rule.hold_ids = rule.hold_ids || [] };
    const idx = parseInt(el.dataset.idx, 10);
    const action = (rule.actions || [])[idx];
    return action ? { rule, idx, action, ids: action.entity_ids = action.entity_ids || [] } : null;
  }

  _onActionButton(name, el) {
    if (name === "action-add") {
      const rule = this._edRule(el.dataset.rule);
      if (!rule) return;
      rule.actions = [...(rule.actions || []), { service: "", entity_ids: [], data: {} }];
      this._refreshActions(rule.id);
      this._focusEntityInput(rule.id, rule.actions.length - 1);
      return;
    }
    const at = this._actionAt(el);
    if (!at) return;
    const { rule, idx, action, ids } = at;
    if (name === "entity-remove") {
      ids.splice(ids.indexOf(el.dataset.entity), 1);
    } else if (name === "action-delete") {
      rule.actions.splice(idx, 1);
    } else if (name === "action-to-yaml") {
      action.yaml = dumpYaml(action.data);
    } else {
      const to = idx + (name === "action-up" ? -1 : 1);
      if (to < 0 || to >= rule.actions.length) return;
      [rule.actions[idx], rule.actions[to]] = [rule.actions[to], rule.actions[idx]];
    }
    this._refreshActions(rule.id);
    if (name === "entity-remove") this._focusEntityInput(rule.id, el.dataset.idx);
  }

  _focusEntityInput(ruleId, idx) {
    this.shadowRoot.querySelector(`[data-action="entity-add"][data-rule="${CSS.escape(ruleId)}"][data-idx="${idx}"]`)?.focus();
  }

  // An entity was picked in the suggestions, or typed and validated
  _onEntityAdd(el) {
    const id = el.value.trim().toLowerCase();
    const at = this._actionAt(el);
    if (!id || !at) return;
    const domain = id.split(".")[0];
    const expected = at.action ? this._actionDomain(at.action) : "";
    if (!ENTITY_ID.test(id) || !this._hass?.states?.[id]) {
      this._setInputInvalid(el, this._t("error_target_not_entity").replace("{detail}", () => id));
    } else if (expected && domain !== expected) {
      this._setInputInvalid(el, this._t("entity_other_type").replace("{type}", () => this._domainName(expected)));
    } else {
      if (!at.ids.includes(id)) at.ids.push(id);
      // First entity, or another type than before: the settings are only
      // kept when an entity is replaced by one of the same type
      if (at.action && at.action.service.split(".")[0] !== domain) {
        // Most useful first: turn on, else a service with a form
        const services = (this._commandServices || {})[domain] || [];
        Object.assign(at.action, { data: {}, yaml: undefined });
        at.action.service = services.find(s => s === domain + ".turn_on") || services.find(s => FIELDS[s]) || services[0] || "";
      }
      this._refreshActions(at.rule.id);
      this._focusEntityInput(at.rule.id, el.dataset.idx);
      return;
    }
    this._showToast(el.title, true);
  }

  _onActionService(el) {
    const at = this._actionAt(el);
    if (!at || !at.action) return;
    Object.assign(at.action, { service: el.value, data: {}, yaml: undefined });
    this._refreshActions(at.rule.id);
  }

  _onActionField(el) {
    const at = this._actionAt(el);
    if (!at || !at.action) return;
    const data = at.action.data = at.action.data || {};
    const key = el.dataset.key;
    const text = el.value.trim();
    if (el.tagName !== "SELECT") el.closest(".command-field")?.classList.toggle("wide", isTemplate(text) || /[a-z]/i.test(text));
    if (text === "") { delete data[key]; return; }
    if (el.tagName === "SELECT") { data[key] = el.value; return; }
    if (isTemplate(text)) { data[key] = text; return; }
    if (ENTITY_ID.test(text)) {
      // Its state is read when the command is sent
      if (this._hass?.states && !this._hass.states[text]) {
        this._setInputInvalid(el, this._t("command_entity_unknown").replace("{entity}", text));
        return;
      }
      data[key] = `{{ states('${text}') }}`;
      return;
    }
    // Not a number: refused when saving (see _ruleEditorInvalid)
    if (el.validity.patternMismatch) {
      this._setInputInvalid(el, this._t(el.dataset.integer ? "command_whole_number" : "command_number_or_entity"));
      return;
    }
    const number = Number(text.replace(",", "."));
    const { min, max } = el.dataset;
    if ((min !== undefined && number < Number(min)) || (max !== undefined && number > Number(max))) {
      this._setInputInvalid(el, this._t("command_out_of_range").replace("{min}", min ?? "…").replace("{max}", max ?? "…"));
      return;
    }
    data[key] = el.dataset.integer ? Math.round(number) : number;
  }

  _onActionYaml(el) {
    const at = this._actionAt(el);
    if (at && at.action) at.action.yaml = el.value;
  }

  // Actions as saved; the YAML text is parsed by the server
  _actionsPayload(actions) {
    return (actions || []).map(a => ({
      service: a.service,
      entity_ids: [...(a.entity_ids || [])],
      ...(a.yaml === undefined || a.yaml.trim() === dumpYaml(a.data)
        ? { data: a.data || {} } : { data_yaml: a.yaml }),
    }));
  }

  // First action without entity (or service), before saving
  _incompleteAction(rule) {
    if (rule.no_action) return (rule.hold_ids || []).length ? null : "hold";
    const idx = (rule.actions || []).findIndex(a => !(a.entity_ids || []).length || !a.service);
    return idx < 0 ? null : idx;
  }

  async _onRuleExecute(ruleId) {
    // The saved commands are sent, not those being edited
    if (this._ruleDraftDirty()) {
      this._showToast(this._t("rule_execute_unsaved"), true);
      return;
    }
    try {
      this._updateConfigFromResult(await this._ws("project_rules/rule/execute", { rule_id: ruleId }), { render: false });
      this._showToast(this._t("rule_execute_done"));
    } catch (e) { console.error(e); this._showError(e); }
  }

  /* ============================================================
   * Live state of a rule, in its row
   * ============================================================ */
  // idle: the rule is shown for another scenario than the active one
  _renderRuleLive(rule, idle = false) {
    const live = idle ? {} : this._config.live_targets || {};
    const targets = this._ruleTargets(rule);
    if (!targets.length) {
      return `<div class="command-note">${this._esc(this._t(rule.no_action ? "hold_none" : "actions_none"))}</div>`;
    }
    const chips = targets.map(id => {
      const state = live[id] || {};
      const wins = state.rule_id === rule.id;
      const title = idle ? "" : wins ? this._t("target_wins") : (state.rule_name ? this._t("target_winner") + this._colon() + state.rule_name : this._t("target_no_winner"));
      return `<span class="target-chip${wins ? " active" : ""}" title="${this._esc(title ? id + " – " + title : id)}">${this._esc(this._haEntityName(id))}</span>`;
    });
    return `<div class="target-chips">${chips.join("")}</div>${targets.map(id => this._renderTargetIssue(rule, id, live[id] || {})).join("")}`;
  }

  _renderTargetIssue(rule, id, state) {
    const lines = [];
    const command = state.command;
    if (!this._hass?.states?.[id]) lines.push(`<span class="command-error">${this._esc(this._t("target_missing"))}</span>`);
    if (command && command.status === "paused") {
      // Shown on the paused rule and on the rule winning meanwhile
      if (command.rule_id === rule.id || state.rule_id === rule.id) {
        const until = command.until ? this._t("command_paused_until").replace("{time}", this._pauseTime(command.until)) : this._t("command_paused_rule");
        lines.push(`<span class="command-paused">${this._lucideIcon("pause", 12)} ${this._esc(until)}</span> <button class="btn btn-secondary btn-sm" data-action="target-resume" data-id="${this._esc(id)}">${this._t("target_resume")}</button>`);
      }
    } else if (command && command.rule_id === rule.id) {
      const failed = command.status === "failed" || command.status === "retry" || command.status === "unconfirmed";
      lines.push(`<span${failed ? ' class="command-error"' : ""}>${this._esc(this._t("command_status_" + command.status))}${command.error ? this._esc(this._colon() + command.error) : ""}</span>`);
    }
    if (state.safety_latched === rule.id) {
      lines.push(`${this._esc(this._t("target_held"))} <button class="btn btn-secondary btn-sm" data-action="target-rearm" data-id="${this._esc(id)}">${this._t("target_rearm")}</button>`);
    }
    return lines.map(l => `<div class="target-issue">${this._esc(this._haEntityName(id))}${this._colon()}${l}</div>`).join("");
  }

  // Only the live parts: an open editor is left alone
  _patchLive() {
    for (const el of this.shadowRoot.querySelectorAll("[data-rule-live]")) {
      const rule = (this._config.rules || {})[el.dataset.ruleLive];
      if (rule) el.innerHTML = this._renderRuleLive(rule, el.hasAttribute("data-idle"));
    }
    for (const el of this.shadowRoot.querySelectorAll("[data-project-active]")) {
      const project = (this._config.projects || {})[el.dataset.projectActive];
      if (project) el.innerHTML = this._renderActiveScenario(project);
    }
  }

  // "HH:MM" of an ISO time, in the time zone of Home Assistant
  _pauseTime(iso) {
    const tz = this._hass?.config?.time_zone;
    try {
      return new Date(iso).toLocaleTimeString(this._hass?.language || undefined, { hour: "2-digit", minute: "2-digit", ...(tz ? { timeZone: tz } : {}) });
    } catch (e) { return iso; }
  }

  async _onTargetResume(id) {
    try {
      this._updateConfigFromResult(await this._ws("project_rules/target/resume", { target_id: id }));
    } catch (e) { console.error(e); this._showError(e); }
  }

  async _onTargetRearm(id) {
    try {
      const result = await this._ws("project_rules/rearm", { target_ids: [id] });
      this._updateConfigFromResult(result);
      if (result.rearm.refused.length) this._showToast(this._t("target_rearm_refused"), true);
    } catch (e) { console.error(e); this._showError(e); }
  }
};
