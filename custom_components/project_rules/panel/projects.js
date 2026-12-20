// Project Rules panel -- projects (selector, add, rename, delete).
// Mixin of RulesPanel (see project-rules-panel.js).

const DEFAULT_ICON = "mdi:folder-outline";

export const ProjectsMixin = (Base) => class extends Base {
  /* ============================================================
   * Current project and its content
   * ============================================================ */
  _project() {
    return ((this._config && this._config.projects) || {})[this._projectId] || null;
  }

  // Entries of a config section (rules, scenarios) of the current project
  _ofProject(section) {
    const all = (this._config && this._config[section]) || {};
    return Object.fromEntries(Object.entries(all).filter(([, e]) => e.project_id === this._projectId));
  }

  _projectRules() { return this._ofProject("rules"); }

  _projectScenarios() { return this._ofProject("scenarios"); }

  // Entities used by the rules of the current project
  _projectTargets() {
    const targets = (this._config && this._config.targets) || {};
    return Object.keys(targets).filter(id => targets[id] === this._projectId).sort();
  }

  // Projects in the order they are shown (by name)
  _sortedProjects() {
    return Object.values((this._config && this._config.projects) || {})
      .sort((a, b) => a.name.localeCompare(b.name, this._hass?.language || undefined));
  }

  // The current project no longer exists (or none yet): the first one shown
  _ensureProject() {
    if (this._project()) return;
    this._projectId = (this._sortedProjects()[0] || {}).id || null;
    this._projectCollapsed = false;
    this._resetProjectView();
  }

  // Nothing of the previous project may stay open or filtered
  _resetProjectView() {
    this._ruleFilter = { target: "", scenario: "" };
    this._ruleFolded = new Set();
    this._ruleOpen = undefined;
    this._addingRule = false;
    this._addingScenario = false;
    this._editingScenario = null;
    this._projectForm = null;
    this._selOpen = false;
  }

  _openProject(projectId) {
    this._projectId = projectId;
    this._projectCollapsed = false;
    this._resetProjectView();
    this._setExpandedRule(null);
    this._stopCondPreview();
    this._render();
  }

  // Unsaved rule edits: confirmed first (cancelling re-renders the selector)
  _onProjectSelect(projectId) {
    this._confirmLeaveRule(() => this._openProject(projectId));
  }

  // A project is opened, or the open one closed (only one open at a time)
  _onProjectToggle(projectId) {
    if (projectId !== this._projectId) { this._onProjectSelect(projectId); return; }
    if (this._projectCollapsed) { this._projectCollapsed = false; this._render(); return; }
    this._confirmLeaveRule(() => {
      this._projectCollapsed = true;
      this._resetProjectView();
      this._setExpandedRule(null);
      this._stopCondPreview();
      this._render();
    });
  }

  /* ============================================================
   * Projects, one under the other: only the open one shows its content
   * ============================================================ */
  _renderProjectList() {
    const iconBtn = (action, label, content) => `<button class="btn-icon" data-action="${action}" title="${this._esc(this._t(label))}" aria-label="${this._esc(this._t(label))}">${content}</button>`;
    const form = this._projectForm;
    let html = '<div class="project-list">';
    for (const project of this._sortedProjects()) {
      const open = project.id === this._projectId && !this._projectCollapsed;
      html += `<section class="project-section${open ? " open" : ""}${project.enabled ? "" : " off"}">
        <div class="project-head">
          <button class="project-head-main" data-action="project-toggle" data-id="${this._esc(project.id)}" aria-expanded="${open}">
            <span class="project-chevron" aria-hidden="true">▾</span>
            <ha-icon icon="${this._esc(project.icon)}"></ha-icon>
            <span class="project-name">${this._esc(project.name)}</span>
          </button>
          ${open ? iconBtn("project-edit-start", "project_edit", this._lucideIcon("pencil", 16)) + iconBtn("project-delete", "project_delete", "&#10005;") : ""}
          <span class="project-bar-end">
            <span data-project-active="${this._esc(project.id)}">${this._renderActiveScenario(project)}</span>
            <label class="toggle" title="${this._esc(this._t("project_enabled_hint"))}">
              <input type="checkbox" ${project.enabled ? "checked" : ""} data-action="project-enabled" data-id="${this._esc(project.id)}" aria-label="${this._esc(this._t("project_enabled"))}">
              <span class="toggle-slider"></span>
            </label>
          </span>
        </div>`;
      if (open) {
        html += `<div class="project-body">
          ${project.enabled ? "" : `<div class="project-off">${this._esc(this._t("project_off"))}</div>`}
          ${form && form.id === project.id ? this._renderProjectForm() : ""}
          ${this._renderTab()}
        </div>`;
      }
      html += "</section>";
    }
    html += "</div>";
    html += form && !form.id
      ? this._renderProjectForm()
      : `<button class="btn btn-secondary btn-sm project-add" data-action="project-add-start">+ ${this._t("project_add")}</button>`;
    return html;
  }

  // Active scenario of a project, in its header
  _renderActiveScenario(project) {
    const active = (this._config.scenarios || {})[project.active_scenario_id];
    if (!active || active.project_id !== project.id) return "";
    return `<span class="scenario-badge" title="${this._esc(this._t("project_active_scenario"))}">${active.icon ? `<ha-icon icon="${this._esc(active.icon)}" class="scenario-badge-icon"></ha-icon>` : ""}${this._esc(active.name)}</span>`;
  }

  // No project at all: only the creation is offered
  _renderNoProject() {
    if (this._projectForm) return this._renderProjectForm();
    return `<div class="empty-state">${this._esc(this._t("project_none"))}</div>
      <button class="btn btn-primary" data-action="project-add-start">+ ${this._t("project_create")}</button>`;
  }

  // The form content lives in _projectForm, so it survives a re-render
  _renderProjectForm() {
    const form = this._projectForm;
    if (!form) return "";
    const adding = !form.id;
    return `<div class="inline-form" data-project-form="${this._esc(form.id)}">
      <div class="form-group">
        <label for="project-name">${this._t("name")}</label>
        <input type="text" id="project-name" value="${this._esc(form.name)}" data-project-field="name" data-enter="project-save" maxlength="100">
      </div>
      <div class="form-group">
        <label>${this._t("scenario_icon")}</label>
        ${this._renderScenarioIconPicker(form.icon)}
      </div>
      <div class="form-actions">
        <button class="btn btn-secondary" data-action="project-cancel">${this._t("cancel")}</button>
        <button class="btn btn-primary" data-action="project-save">${this._t(adding ? "project_create" : "save")}</button>
      </div>
    </div>`;
  }

  // id "" = new project, else the project being edited
  _openProjectForm(id) {
    const project = id ? this._project() : null;
    this._projectForm = { id, name: project ? project.name : "", icon: project ? project.icon : DEFAULT_ICON };
    this._render();
    this.shadowRoot.querySelector("#project-name")?.focus();
  }

  _captureProjectForm() {
    const form = this._projectForm;
    const el = form && this.shadowRoot.querySelector("[data-project-form]");
    // Another form is still displayed: not its values
    if (!el || el.dataset.projectForm !== form.id) return;
    form.name = el.querySelector('[data-project-field="name"]').value;
    form.icon = this._readScenarioIcon(el, DEFAULT_ICON);
  }

  async _onProjectSave() {
    if (!this._projectForm) return;
    this._captureProjectForm();
    const { id, name, icon } = this._projectForm;
    const input = this.shadowRoot.querySelector("#project-name");
    if (!name.trim()) {
      if (input) { this._setInputInvalid(input, this._t("error_name_required")); input.focus(); }
      this._showToast(this._t("error_name_required"), true);
      return;
    }
    if (!id) {
      // The new project is opened: unsaved rule edits are confirmed first
      this._confirmLeaveRule(() => this._addProject(name.trim(), icon));
      return;
    }
    try {
      const result = await this._ws("project_rules/project/update", { project_id: id, name: name.trim(), icon });
      this._projectForm = null;
      this._updateConfigFromResult(result);
    } catch (e) { console.error(e); this._showError(e); }
  }

  async _addProject(name, icon) {
    try {
      const result = await this._ws("project_rules/project/add", { name, icon });
      this._projectForm = null;
      this._updateConfigFromResult(result, { render: false });
      this._openProject(result.new_project_id);
    } catch (e) { console.error(e); this._showError(e); }
  }

  async _onProjectEnabled(checked, el) {
    try {
      const result = await this._ws("project_rules/project/update", { project_id: el.dataset.id || this._projectId, enabled: checked });
      this._updateConfigFromResult(result);
    } catch (e) {
      console.error(e);
      el.checked = !checked;
      this._showError(e);
    }
  }

  _onProjectDelete() {
    const project = this._project();
    const counts = {
      name: project.name,
      rules: Object.keys(this._projectRules()).length,
      scenarios: Object.keys(this._projectScenarios()).length,
      targets: this._projectTargets().length,
    };
    const message = this._t("project_delete_confirm").replace(/\{(\w+)\}/g, (m, key) => counts[key]);
    this._showConfirm(message, async () => {
      try {
        const result = await this._ws("project_rules/project/delete", { project_id: project.id });
        this._updateConfigFromResult(result);
      } catch (e) { console.error(e); this._showError(e); }
    }, this._t("project_delete"), { offerExport: true });
  }
};
