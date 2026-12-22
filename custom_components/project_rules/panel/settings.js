// Project Rules panel -- Settings tab: sections, draft, save, backup.
// Mixin of RulesPanel (see project-rules-panel.js).

import { dumpYaml } from "./actions.js";

// Kinds of notification channels, in the order of the list (see NotifyChannel)
const CHANNEL_KINDS = ["notify", "entity", "tts", "satellite", "script", "service"];
// Domain of the entities offered for a kind
const CHANNEL_DOMAINS = { entity: "notify", tts: "tts", satellite: "assist_satellite", script: "script", player: "media_player" };
// Data a channel "other service" starts with
const SERVICE_DATA = 'title: "{title}"\nmessage: "{message}"';
const DATA_EXAMPLES = {
  notify: "data:\n  priority: high", tts: "language: fr", satellite: "preannounce: false", service: SERVICE_DATA,
};

export const SettingsMixin = (Base) => class extends Base {
  /* ============================================================
   * TAB: Settings
   * ============================================================ */
  // Phones: the settings sections are a horizontal pill strip. A re-render
  // brings it back to the start, which hides a pill chosen near the end:
  // scroll the strip so the active pill sits in the middle.
  _centerActiveSettingsPill() {
    const nav = this.shadowRoot && this.shadowRoot.querySelector(".settings-nav");
    const active = nav && nav.querySelector(".settings-nav-btn.active");
    if (!active || nav.scrollWidth <= nav.clientWidth) return;
    const navRect = nav.getBoundingClientRect();
    const btnRect = active.getBoundingClientRect();
    nav.scrollLeft += btnRect.left - navRect.left - (navRect.width - btnRect.width) / 2;
  }

  _renderSettings() {
    const s = this._config.settings || {};
    const hint = (text) => `<div class="settings-hint">${text}</div>`;
    const hintIntro = (text) => `<div class="settings-hint-intro">${text}</div>`;
    const active = this._activeSettingsSection || "sensors";

    const sections = [
      { id: "sensors", labelKey: "settings_section_sensors", icon: this._lucideIcon("gauge", 16) },
      { id: "automation", labelKey: "settings_section_automation", icon: this._lucideIcon("cog", 16) },
      { id: "notifications", labelKey: "settings_section_notifications", icon: this._lucideIcon("bell", 16) },
      { id: "backup", labelKey: "settings_section_backup", icon: this._lucideIcon("archive", 16) }
    ];

    let html = '<div class="settings-shell">';

    // Sidebar navigation
    html += '<aside class="settings-nav" role="tablist" aria-label="' + this._esc(this._t("settings_nav_label")) + '">';
    for (const sec of sections) {
      const isActive = sec.id === active;
      const cls = "settings-nav-btn" + (isActive ? " active" : "");
      html += '<button class="' + cls + '" role="tab" aria-selected="' + (isActive ? "true" : "false") + '" data-action="settings-section" data-section="' + sec.id + '">';
      html += '<span class="settings-nav-icon">' + sec.icon + '</span>';
      html += '<span class="settings-nav-label">' + this._esc(this._t(sec.labelKey)) + '</span>';
      html += '</button>';
    }
    html += '</aside>';

    // Content column
    html += '<div class="settings-content"><div class="settings-stack">';

    // Sensors section (defaults of the weather, temperature and workday conditions)
    if (active === "sensors") {
      const select = (field, label, hintKey, domain, deviceClass = null) => `<div class="form-group">
          <label>${this._t(label)}</label>
          ${this._renderEntitySelect(field, s[field], domain, deviceClass)}
          ${hint(this._t(hintKey))}
        </div>`;
      html += `<div class="card">
      <div class="card-header">${this._lucideIcon("gauge")} ${this._t("settings_section_sensors")}</div>
      <div class="card-body">
        ${select("outdoor_temp_sensor", "settings_outdoor_temp", "settings_outdoor_temp_hint", "sensor", "temperature")}
        <div class="form-group">
          <label>${this._L("settings_threshold_hysteresis")}</label>
          <input type="number" step="0.1" min="0" max="5" value="${this._num(s.threshold_hysteresis, 0.5)}" data-settings-field="threshold_hysteresis">
          ${hint(this._t("settings_threshold_hysteresis_hint"))}
        </div>
        ${select("weather_entity", "settings_weather", "settings_weather_hint", "weather")}
        ${select("workday_sensor", "settings_workday_sensor", "settings_workday_hint", "binary_sensor")}
      </div>
    </div>`;
    }

    // Automation section
    if (active === "automation") {
      html += `<div class="card">
      <div class="card-header">${this._lucideIcon("cog")} ${this._t("settings_section_automation")}</div>
      <div class="card-body">
        <div class="form-group">
          <label class="checkbox-row">
            <input type="checkbox" data-settings-field="logbook_enabled" ${s.logbook_enabled !== false ? "checked" : ""}>
            <span>${this._t("settings_logbook_enabled")}</span>
          </label>
          ${hint(this._t("settings_logbook_enabled_hint"))}
        </div>
        <div class="form-group">
          <label class="checkbox-row">
            <input type="checkbox" data-settings-field="update_check_enabled" ${s.update_check_enabled !== false ? "checked" : ""}>
            <span>${this._t("settings_update_check_enabled")}</span>
          </label>
          ${hint(this._t("settings_update_check_enabled_hint"))}
        </div>
      </div>
    </div>`;
      html += this._renderPauseSettings(s, hint);
    }

    if (active === "notifications") html += this._renderChannels(hintIntro);

    // Save bar - for all sections except backup and notifications (saved at once)
    if (active !== "backup" && active !== "notifications") {
      html += `<div class="settings-save-bar">
      <button class="btn btn-primary" data-action="settings-save">${this._t("save")}</button>
    </div>`;
    }

    // Backup section
    if (active === "backup") {
      html += `<div class="card">
      <div class="card-header">${this._lucideIcon("archive")} ${this._t("settings_section_backup")}</div>
      <div class="card-body">
        ${hintIntro(this._t("settings_backup_hint"))}
        ${this._settingsDirty() ? `<div class="settings-unsaved-warning">${this._lucideIcon("info", 16)} ${this._esc(this._t("settings_unsaved_warning"))}
          <button class="btn btn-primary" data-action="settings-save">${this._t("save")}</button></div>` : ""}
        <div class="settings-backup-actions">
          <button class="btn" data-action="backup-export">${this._t("settings_export")}</button>
          <button class="btn" data-action="backup-import">${this._t("settings_import")}</button>
          <input type="file" accept=".json" data-action="backup-file" hidden>
        </div>
      </div>
    </div>`;
    }

    html += '</div></div></div>'; // close settings-stack, settings-content, settings-shell
    return html;
  }

  async _onMasterToggle(checked, el = null) {
    try {
      const result = await this._ws("project_rules/settings/update", { enabled: checked });
      this._updateConfigFromResult(result);
    } catch (e) {
      console.error(e);
      if (el) el.checked = !checked;
      this._showError(e);
    }
  }

  // Check of the state after sending, and target left outside the rule after
  // a change made elsewhere. The former "off" mode is now "rule".
  _renderPauseSettings(s, hint) {
    const mode = s.manual_pause_mode === "off" ? "rule" : s.manual_pause_mode || "first";
    const modes = ["first", "duration", "rule"];
    return `<div class="card">
      <div class="card-header">${this._lucideIcon("pause", 16)} ${this._t("settings_pause_title")}</div>
      <div class="card-body">
        ${hint(this._t("settings_pause_intro"))}
        <div class="form-group">
          <label class="checkbox-row">
            <input type="checkbox" data-settings-field="verify_enabled" ${s.verify_enabled !== false ? "checked" : ""}>
            <span>${this._t("settings_verify_enabled")}</span>
          </label>
          ${hint(this._t("settings_verify_enabled_hint"))}
        </div>
        <div class="form-group">
          <label>${this._L("settings_verify_delay")}</label>
          <input type="number" step="1" min="10" max="3600" value="${this._num(s.verify_delay, 60)}" data-settings-field="verify_delay">
          ${hint(this._t("settings_verify_delay_hint"))}
        </div>
        <div class="form-group">
          <label>${this._L("settings_pause_mode")}</label>
          <select data-settings-field="manual_pause_mode">${modes.map(m => `<option value="${m}"${m === mode ? " selected" : ""}>${this._esc(this._t("pause_mode_" + m))}</option>`).join("")}</select>
          ${hint(this._t("settings_pause_mode_hint"))}
        </div>
        <div class="form-group">
          <label>${this._L("settings_pause_minutes")}</label>
          <input type="number" step="1" min="1" max="1440" value="${this._num(s.manual_pause_minutes, 60)}" data-settings-field="manual_pause_minutes">
        </div>
        <div class="form-group">
          <label class="checkbox-row">
            <input type="checkbox" data-settings-field="pause_resume_on_match" ${s.pause_resume_on_match !== false ? "checked" : ""}>
            <span>${this._t("settings_pause_resume_on_match")}</span>
          </label>
          ${hint(this._t("settings_pause_resume_on_match_hint"))}
        </div>
      </div>
    </div>`;
  }

  // Unsaved settings inputs survive section switches and re-renders.
  _captureSettingsDraft() {
    if (this._activeTab !== "settings" || !this.shadowRoot || this._skipSettingsCapture || this._settingsDomStale) return;
    const inputs = this.shadowRoot.querySelectorAll("[data-settings-field]");
    if (!inputs.length) return;
    const draft = this._settingsDraft || {};
    inputs.forEach(input => {
      const kind = input.type === "checkbox" ? "checkbox" : (input.type === "number" ? "number" : "text");
      const field = input.dataset.settingsField;
      const value = kind === "checkbox" ? input.checked : input.value;
      // The stored value the input was rendered with (first capture only)
      const initial = draft[field] ? draft[field].initial : this._settingsInputDefault(input);
      // section: from the first capture, made before another one is shown
      draft[field] = kind === "number"
        ? { kind, value, initial, min: input.min, max: input.max, section: draft[field]?.section || this._activeSettingsSection || "sensors" }
        : { kind, value, initial };
    });
    this._settingsDraft = draft;
  }

  // Value an input was rendered with (the stored setting), not the edited one.
  _settingsInputDefault(input) {
    if (input.type === "checkbox") return input.defaultChecked;
    if (input.tagName === "SELECT") {
      const opt = Array.from(input.options).find(o => o.defaultSelected) || input.options[0];
      return opt ? opt.value : "";
    }
    return input.defaultValue;
  }

  // True when a settings input differs from its stored value.
  _settingsDirty() {
    this._captureSettingsDraft();
    return Object.values(this._settingsDraft || {}).some(d => !this._draftSame(d));
  }

  // Draft entry unchanged? Numbers compare by value ("21.0" == "21").
  _draftSame(d) {
    if (d.kind === "number") {
      const a = String(d.value ?? "").trim(), b = String(d.initial ?? "").trim();
      if (a === "" || b === "") return a === b;
      return Number(a) === Number(b);
    }
    return d.value === d.initial;
  }

  // Run `then` after the user agreed to drop unsaved settings (if any).
  _confirmLeaveSettings(then) {
    if (this._activeTab === "settings" && this._settingsDirty()) {
      this._showConfirm(this._t("settings_unsaved_confirm"), then, this._t("discard"));
    } else then();
  }

  _applySettingsDraft() {
    const draft = this._settingsDraft;
    if (!draft || this._activeTab !== "settings" || !this.shadowRoot) return;
    this.shadowRoot.querySelectorAll("[data-settings-field]").forEach(input => {
      const d = draft[input.dataset.settingsField];
      if (!d) return;
      // Stored value after a server-side change: taken from the fresh render
      if (d.initial === undefined) d.initial = this._settingsInputDefault(input);
      if (d.kind === "checkbox") input.checked = !!d.value;
      else if (input.value !== d.value) input.value = d.value;
    });
  }

  async _onSettingsSave() {
    this._captureSettingsDraft();
    return this._saveSettingsDraft();
  }

  // Why a number cannot be saved ("" when it can)
  _settingsNumberError(value, min, max) {
    const text = String(value ?? "").trim();
    const n = Number(text);
    if (text && Number.isFinite(n) && !(min && n < Number(min)) && !(max && n > Number(max))) return "";
    return min && max ? this._t("command_out_of_range").replace("{min}", min).replace("{max}", max) : this._t("input_invalid_number");
  }

  // Returns true once saved (false when invalid or on error).
  async _saveSettingsDraft() {
    const data = {};
    for (const [field, d] of Object.entries(this._settingsDraft || {})) {
      // Send only the fields really changed: an untouched field must not
      // overwrite a value changed meanwhile elsewhere (other window, import).
      if (this._draftSame(d)) continue;
      if (d.kind === "checkbox") {
        data[field] = !!d.value;
      } else if (d.kind === "number") {
        const error = this._settingsNumberError(d.value, d.min, d.max);
        if (error) { this._showSettingsError(field, d, error); return false; }
        data[field] = Number(d.value);
      } else {
        data[field] = String(d.value ?? "").trim() || null;
      }
    }
    try {
      const result = await this._ws("project_rules/settings/update", data);
      this._settingsDraft = null;
      this._skipSettingsCapture = true;
      try { this._updateConfigFromResult(result); } finally { this._skipSettingsCapture = false; }
      return true;
    } catch (e) { console.error(e); this._showError(e); return false; }
  }

  // The field may be in another section than the one shown
  _showSettingsError(field, d, error) {
    if (d.section && d.section !== (this._activeSettingsSection || "sensors")) {
      this._activeSettingsSection = d.section;
      this._render();
    }
    const input = this.shadowRoot.querySelector(`[data-settings-field="${field}"]`);
    if (input) { this._setInputInvalid(input, error); input.focus(); }
    this._showToast(error, true);
  }

  // Unsaved settings would be missing from the export: offer to save first.
  _onBackupExportClick() {
    if (this._settingsDirty()) {
      this._showConfirm(this._t("settings_export_unsaved_confirm"), async () => {
        if (await this._saveSettingsDraft()) this._openExportWindow();
      }, this._t("settings_save_and_export"));
    } else this._openExportWindow();
  }

  // The whole configuration at once, or what was ticked in the window
  async _onBackupExport(choice = {}) {
    try {
      const result = await this._ws("project_rules/export", choice);
      const json = JSON.stringify(result.data, null, 2);
      const blob = new Blob([json], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const only = choice.general === false && choice.projects.length === 1 ? choice.projects[0] : "backup";
      a.download = `project_rules_${only}.json`;
      a.style.display = "none";
      // Firefox/Safari need the link in the document; revoking right away
      // can cancel the download before it starts.
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 1000);
      return true;
    } catch (e) {
      console.error(e);
      this._showToast(this._t("settings_export_error") + this._colon() + e.message, true);
      return false;
    }
  }

  _onBackupFileSelected(input) {
    const file = input.files && input.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      input.value = "";
      let data;
      try {
        data = JSON.parse(reader.result);
      } catch (e) {
        this._showToast(this._t("settings_import_error") + this._colon() + this._t("import_invalid_json"), true);
        return;
      }
      this._openImportWindow(data);
    };
    reader.readAsText(file);
  }

  /* ---------- What to export or import ---------- */
  // _transfer: { mode, general: ticked (null: not in the file), projects:
  // [{ id, name, on, known }], data: imported file, busy }
  _openExportWindow() {
    this._openTransfer({
      mode: "export", general: true,
      projects: Object.values(this._config.projects || {}).map(p => ({ id: p.id, name: p.name, on: true })),
    });
  }

  _openImportWindow(data) {
    const isMap = (value) => !!value && typeof value === "object" && !Array.isArray(value);
    const known = this._config.projects || {};
    const projects = isMap(data) && isMap(data.projects)
      ? Object.values(data.projects).filter(p => isMap(p) && typeof p.id === "string" && p.id)
        .map(p => ({ id: p.id, name: String(p.name || p.id), on: true, known: Object.hasOwn(known, p.id) })) : [];
    // A file of some projects only holds their channels
    const general = isMap(data) && Object.keys(this._config.settings || {}).some(k => k !== "notification_channels" && Object.hasOwn(data, k));
    if (!projects.length && !general) {
      this._showToast(this._t("import_not_a_backup"), true);
      return;
    }
    this._openTransfer({ mode: "import", general: general || null, projects, data });
  }

  _openTransfer(transfer) {
    this._transfer = transfer;
    this._render();
    setTimeout(() => this.shadowRoot.querySelector('.transfer-dialog [data-transfer="all"]')?.focus(), 0);
  }

  _closeTransfer() {
    if (this._transfer?.busy) return;
    this._transfer = null;
    this._render();
  }

  _transferCount() {
    const t = this._transfer;
    const total = t.projects.length + (t.general === null ? 0 : 1);
    return { total, on: t.projects.filter(p => p.on).length + (t.general ? 1 : 0) };
  }

  _renderTransfer() {
    const t = this._transfer;
    if (!t) return "";
    const { total, on } = this._transferCount();
    const label = this._t(t.mode === "export" ? "settings_export" : "settings_import");
    const line = (key, text, checked, note = "", attrs = "") => `<label class="transfer-line${key === "all" ? " transfer-all" : ""}">
      <input type="checkbox" data-action="transfer-tick" data-transfer="${key}" ${attrs}${checked ? " checked" : ""}${t.busy ? " disabled" : ""}>
      <span class="transfer-name">${this._esc(text)}</span>${note ? `<span class="transfer-note">${this._esc(this._t(note))}</span>` : ""}</label>`;
    const hints = t.mode === "export"
      ? [t.general ? "" : "transfer_hint_export_channels"]
      : [t.projects.some(p => p.on && p.known) ? "transfer_hint_replace" : "", "transfer_hint_untouched", t.general ? "transfer_hint_general" : "transfer_hint_channels"];
    return `<div class="confirm-overlay" data-action="transfer-cancel">
      <div class="confirm-dialog transfer-dialog" role="dialog" aria-modal="true" aria-label="${this._esc(label)}">
        <h3>${this._esc(label)}</h3>
        ${line("all", this._t("transfer_all"), on === total)}
        <div class="transfer-list">
          ${t.general === null ? "" : line("general", this._t("transfer_general"), t.general)}
          ${t.projects.map((p, i) => line("project", p.name, p.on, t.mode === "import" ? (p.known ? "transfer_replaces" : "transfer_new") : "", `data-index="${i}"`)).join("")}
        </div>
        ${hints.filter(Boolean).map(key => `<div class="settings-hint">${this._esc(this._t(key))}</div>`).join("")}
        <div class="actions">
          <button class="btn btn-secondary" data-action="transfer-cancel"${t.busy ? " disabled" : ""}>${this._esc(this._t("cancel"))}</button>
          <button class="btn btn-primary" data-action="transfer-ok"${!on || t.busy ? " disabled" : ""}>${this._esc(this._t(t.mode === "export" ? "transfer_export" : "transfer_import"))}</button>
        </div>
      </div></div>`;
  }

  // Only the window changes: what is behind keeps its state
  _refreshTransfer(focus) {
    const shell = this.shadowRoot.querySelector(".panel-container");
    if (!shell) return;
    const scrolled = shell.querySelector(".transfer-dialog")?.scrollTop || 0;
    this._updateRegion(shell, "transfer", this._renderTransfer());
    const dialog = shell.querySelector(".transfer-dialog");
    if (dialog) dialog.scrollTop = scrolled;
    const all = shell.querySelector('[data-transfer="all"]');
    if (all) {
      const { total, on } = this._transferCount();
      all.indeterminate = on > 0 && on < total;
    }
    if (focus) shell.querySelector(focus)?.focus({ preventScroll: true });
  }

  _onTransferTick(el) {
    const t = this._transfer;
    if (!t) return;
    const what = el.dataset.transfer;
    if (what === "project") t.projects[parseInt(el.dataset.index, 10)].on = el.checked;
    if (what === "general") t.general = el.checked;
    if (what === "all") {
      for (const p of t.projects) p.on = el.checked;
      if (t.general !== null) t.general = el.checked;
    }
    this._refreshTransfer(`[data-transfer="${what}"]` + (what === "project" ? `[data-index="${el.dataset.index}"]` : ""));
  }

  async _onTransferOk() {
    const t = this._transfer;
    if (!t || t.busy || !this._transferCount().on) return;
    const choice = { projects: t.projects.filter(p => p.on).map(p => p.id), general: !!t.general };
    t.busy = true;
    this._refreshTransfer();
    let done;
    try {
      done = t.mode === "export" ? await this._onBackupExport(choice) : await this._importSelection(t.data, choice);
    } finally { t.busy = false; }
    // Refused: the window stays open to change the choice
    if (done) this._closeTransfer(); else this._refreshTransfer();
  }

  async _importSelection(data, choice) {
    try {
      const result = await this._ws("project_rules/import", { data, ...choice });
      // Everything shown now comes from the imported file
      if (choice.general) { this._settingsDraft = null; this._channelForm = null; }
      this._updateConfigFromResult(result);
      this._showToast(this._t("settings_import_success"));
      return true;
    } catch (e) {
      console.error(e);
      this._showError(e);
      return false;
    }
  }

  /* ---------- Notification channels (saved at once) ---------- */
  _channelUses(id) {
    let n = 0;
    for (const r of Object.values(this._config.rules || {})) n += (r.notify || []).filter(x => x.channels.includes(id)).length;
    for (const p of Object.values(this._config.projects || {})) if (p.notify && (p.notify.channels || []).includes(id)) n++;
    return n;
  }

  // What a channel of this kind can use: [id, label] sorted by label
  _channelChoices(kind) {
    const states = this._hass?.states || {}, services = this._hass?.services || {};
    let ids;
    if (kind === "service") {
      ids = Object.keys(services).flatMap(d => Object.keys(services[d]).map(s => d + "." + s));
      return ids.sort().map(id => [id, this._serviceName(id)]);
    }
    if (kind === "notify") {
      ids = Object.keys(services.notify || {}).filter(s => s !== "send_message").map(s => "notify." + s);
      return ids.sort().map(id => [id, id]);
    }
    ids = Object.keys(states).filter(id => id.startsWith(CHANNEL_DOMAINS[kind] + "."));
    // Only what can speak (supported_features absent: not known, offered)
    const feature = { satellite: 1, player: 512 }[kind];
    if (feature) ids = ids.filter(id => ((states[id].attributes.supported_features ?? feature) & feature) !== 0);
    return ids.map(id => [id, this._haEntityName(id)])
      .sort((a, b) => a[1].localeCompare(b[1]))
      .map(([id, name]) => [id, name === id ? id : `${name} (${id})`]);
  }

  // Whether Home Assistant knows the target of a channel now
  _channelTargetKnown(kind, target) {
    if (kind !== "service" && kind !== "notify") return !!this._hass?.states?.[target];
    const [domain, name] = String(target).split(".");
    return !!this._hass?.services?.[domain]?.[name];
  }

  _renderChannelTarget(f) {
    const choices = this._channelChoices(f.kind);
    const label = this._esc(this._t("notify_target_" + f.kind));
    if (f.kind === "service") {
      // Hundreds of services: searched by typing
      return `<div class="form-group"><label>${label}</label>
        <input type="text" data-channel-field="target" list="channel-services" value="${this._esc(f.target)}" placeholder="${this._esc(this._t("notify_service_search"))}" autocomplete="off" autocapitalize="off" spellcheck="false">
        <datalist id="channel-services">${choices.map(([id, name]) => `<option value="${this._esc(id)}">${this._esc(name)}</option>`).join("")}</datalist></div>`;
    }
    const missing = f.target && !choices.some(([id]) => id === f.target)
      ? [[f.target, f.target + (this._channelTargetKnown(f.kind, f.target) ? "" : ` (${this._t("command_unavailable")})`)]] : [];
    return `<div class="form-group"><label>${label}</label>
      <select data-channel-field="target"><option value="">${this._esc(this._t("action_choose"))}</option>
        ${[...missing, ...choices].map(([id, name]) => `<option value="${this._esc(id)}"${id === f.target ? " selected" : ""}>${this._esc(name)}</option>`).join("")}</select>
      ${choices.length ? "" : `<div class="settings-hint">${this._esc(this._t("notify_nothing_" + f.kind))}</div>`}</div>`;
  }

  // Entities of a channel: chips, then the list of those that can be added.
  // key: field of the form ("targets", "players"); kind: see _channelChoices
  _renderChannelEntities(f, key, kind, labels) {
    const ids = f[key] || [];
    const left = this._channelChoices(kind).filter(([id]) => !ids.includes(id));
    return `<div class="form-group"><label>${this._esc(this._t(labels.title))}</label>
      ${ids.length ? `<div class="entity-picker channel-players">${ids.map(id => `<span class="entity-chip" title="${this._esc(id)}">${this._esc(this._haEntityName(id))}${this._hass?.states?.[id] ? "" : ` (${this._esc(this._t("target_missing"))})`}
        <button data-action="channel-entity-remove" data-key="${key}" data-id="${this._esc(id)}" aria-label="${this._esc(this._t("entity_remove") + " " + this._haEntityName(id))}">&#10005;</button></span>`).join("")}</div>` : ""}
      <select data-channel-entity="${key}" aria-label="${this._esc(this._t(labels.title))}"><option value="">${this._esc(this._t(left.length || ids.length ? labels.add : labels.nothing))}</option>
        ${left.map(([id, name]) => `<option value="${this._esc(id)}">${this._esc(name)}</option>`).join("")}</select></div>`;
  }

  // Entities of a "notify entity" channel (a former version saved only one)
  _channelTargets(c) {
    return (c.targets || []).length ? c.targets : [c.target].filter(Boolean);
  }

  // Imported without its recipient: it must be given before enabling it
  _channelComplete(c) {
    return !!c.target && (c.kind !== "tts" || !!(c.players || []).length);
  }

  async _onChannelEnabled(id, enabled) {
    const list = (this._config.settings || {}).notification_channels || [];
    // The box goes back to its former state when it is refused
    if (!await this._saveChannels(list.map(c => (c.id === id ? { ...c, enabled } : c)))) { this._render(); return; }
    // Its form is open: saving it must not undo the switch
    if (this._channelForm?.id !== id) return;
    this._syncChannelForm();
    this._showChannelForm({ ...this._channelForm, enabled });
  }

  // Target shown in the list, with what Home Assistant no longer knows
  _renderChannelSummary(c) {
    const gone = ` <span class="entity-hint-missing">(${this._esc(this._t("command_unavailable"))})</span>`;
    if (c.kind === "entity") {
      return this._channelTargets(c).map(id => this._esc(this._haEntityName(id)) + (this._channelTargetKnown(c.kind, id) ? "" : gone)).join(", ");
    }
    const players = (c.players || []).length ? " → " + c.players.map(id => this._haEntityName(id)).join(", ") : "";
    return this._esc(c.target + players) + (this._channelTargetKnown(c.kind, c.target) ? "" : gone);
  }

  _renderChannels(hintIntro) {
    const channels = (this._config.settings || {}).notification_channels || [];
    const f = this._channelForm;
    let body = hintIntro(this._esc(this._t("notify_channels_intro")));
    if (!channels.length && !f) body += `<div class="settings-hint">${this._esc(this._t("notify_channel_none"))}</div>`;
    for (const c of channels) {
      const uses = this._channelUses(c.id);
      const complete = this._channelComplete(c), todo = this._esc(this._t("notify_channel_to_complete"));
      body += `<div class="channel-row${c.enabled === false ? " channel-off" : ""}">
        <label class="toggle" title="${complete ? this._esc(this._t("notify_channel_enabled_hint")) : todo}">
          <input type="checkbox" data-action="channel-enabled" data-id="${this._esc(c.id)}" aria-label="${this._esc(this._t("notify_channel_enabled_aria").replace("{name}", () => c.name))}"${c.enabled !== false ? " checked" : ""}${complete ? "" : " disabled"}>
          <span class="toggle-slider"></span></label>
        <div class="channel-main"><strong>${this._esc(c.name)}</strong>${complete ? "" : ` <span class="channel-todo">${todo}</span>`}
          <div class="channel-target">${this._esc(this._t("notify_kind_" + c.kind))} · ${complete ? this._renderChannelSummary(c) : this._esc(this._t("notify_channel_no_target"))}${uses ? " · " + this._esc(this._t("notify_channel_used").replace("{n}", uses)) : ""}</div></div>
        ${!complete || (f && f.id === c.id) ? "" : this._renderChannelTest(c.id)}
        <button class="btn-icon" data-action="channel-edit" data-id="${this._esc(c.id)}" title="${this._esc(this._t("edit"))}">${this._lucideIcon("pencil", 16)}</button>
        <button class="btn-icon" data-action="channel-delete" data-id="${this._esc(c.id)}" title="${this._esc(this._t("delete"))}">&#10005;</button>
      </div>`;
    }
    if (f) {
      const opt = (k) => `<option value="${k}" ${f.kind === k ? "selected" : ""}>${this._esc(this._t("notify_kind_" + k))}</option>`;
      body += `<div class="channel-form">
        <div class="form-group"><label>${this._esc(this._t("name"))}</label><input type="text" data-channel-field="name" value="${this._esc(f.name)}"></div>
        <div class="form-group"><label>${this._esc(this._t("notify_channel_kind"))}</label><select data-channel-field="kind">${CHANNEL_KINDS.map(opt).join("")}</select>
          <div class="settings-hint">${this._esc(this._t("notify_hint_" + f.kind))}</div></div>
        ${f.kind === "entity" ? this._renderChannelEntities(f, "targets", "entity", { title: "notify_targets", add: "notify_target_add", nothing: "notify_nothing_entity" }) : this._renderChannelTarget(f)}
        ${f.kind === "tts" ? this._renderChannelEntities(f, "players", "player", { title: "notify_players", add: "notify_player_add", nothing: "notify_nothing_player" }) : ""}
        ${f.kind === "script" ? `<div class="form-group"><label>${this._esc(this._t("notify_title_var"))}</label><input type="text" data-channel-field="title_var" value="${this._esc(f.title_var || "")}"></div>
        <div class="form-group"><label>${this._esc(this._t("notify_message_var"))}</label><input type="text" data-channel-field="message_var" value="${this._esc(f.message_var || "message")}"></div>` : ""}
        <div class="form-group"><label>${this._esc(this._t(f.kind === "service" ? "notify_data" : "notify_data_extra"))}</label>
          <textarea class="ha-yaml" data-channel-field="data_yaml" rows="${Math.max(2, String(f.data_yaml || "").split("\n").length + 1)}" spellcheck="false" placeholder="${this._esc(DATA_EXAMPLES[f.kind] || "")}">${this._esc(f.data_yaml || "")}</textarea>
          <div class="settings-hint">${this._esc(this._t("notify_data_hint"))}</div></div>
        <label class="checkbox-row"><input type="checkbox" data-channel-field="enabled"${f.enabled !== false ? " checked" : ""}> ${this._esc(this._t("notify_channel_enabled"))}</label>
        <div class="rule-editor-actions">
          <button class="btn btn-secondary" data-action="channel-cancel">${this._esc(this._t("cancel"))}</button>
          <button class="btn btn-primary" data-action="channel-save">${this._esc(this._t("save"))}</button>
        </div></div>`;
    } else {
      body += `<div style="margin-top:8px"><button class="btn" data-action="channel-add">${this._esc(this._t("notify_channel_add"))}</button></div>`;
    }
    return `<div class="card">
      <div class="card-header">${this._lucideIcon("bell")} ${this._esc(this._t("settings_section_notifications"))}</div>
      <div class="card-body">${body}</div></div>`;
  }

  // Inputs of the channel form -> this._channelForm (kept across re-renders)
  _syncChannelForm() {
    if (!this._channelForm || !this.shadowRoot || this._channelDomStale) return;
    this.shadowRoot.querySelectorAll("[data-channel-field]").forEach(el => {
      this._channelForm[el.dataset.channelField] = el.type === "checkbox" ? el.checked : el.value;
    });
  }

  // Show a form changed by the code: the inputs still hold the former values,
  // which must not be read back by the render.
  _showChannelForm(form) {
    this._channelForm = form;
    this._channelDomStale = true;
    try { this._render(); } finally { this._channelDomStale = false; }
  }

  _onChannelEdit(id) {
    const c = ((this._config.settings || {}).notification_channels || []).find(x => x.id === id);
    if (!c) return;
    this._showChannelForm({ title_var: "", message_var: "message", ...c, targets: c.kind === "entity" ? [...this._channelTargets(c)] : [], players: [...(c.players || [])], data_yaml: dumpYaml(c.data) });
  }

  // Another kind: the target and the data of the former one make no sense
  _onChannelKind() {
    const before = this._channelForm.kind;
    this._syncChannelForm();
    const f = this._channelForm;
    if (f.kind === before) return;
    f.target = "";
    f.targets = [];
    // Nothing is sent but the data: start with the texts in place
    if (f.kind === "service" && !f.data_yaml.trim()) f.data_yaml = SERVICE_DATA;
    else if (f.data_yaml.trim() === SERVICE_DATA) f.data_yaml = "";
    this._showChannelForm(f);
  }

  _onChannelEntity(key, id, add) {
    this._syncChannelForm();
    const f = this._channelForm;
    if (!f || !id) return;
    f[key] = (f[key] || []).filter(p => p !== id);
    if (add) f[key].push(id);
    this._render();
    this.shadowRoot.querySelector(`[data-channel-entity="${key}"]`)?.focus();
  }

  async _saveChannels(channels) {
    try {
      const result = await this._ws("project_rules/settings/update", { notification_channels: channels });
      this._skipSettingsCapture = true;
      try { this._updateConfigFromResult(result); } finally { this._skipSettingsCapture = false; }
      return true;
    } catch (e) {
      console.error(e);
      // What is wrong (YAML, variable name...) is in the message of the server
      const why = e?.code === "invalid_format" ? String(e.message || "").split(/ for dictionary value| @ data\[/)[0] : "";
      if (why) this._showToast(this._t("error_invalid_format") + " — " + why, true); else this._showError(e);
      return false;
    }
  }

  async _onChannelSave() {
    this._syncChannelForm();
    const f = this._channelForm;
    const name = String(f.name || "").trim(), target = f.kind === "entity" ? (f.targets || [])[0] || "" : String(f.target || "").trim();
    if (name && !target && f.kind === "entity") { this._showToast(this._t("notify_target_required"), true); return; }
    if (!name || !target) { this._showToast(this._t("error_invalid_format"), true); return; }
    if (f.kind === "tts" && !(f.players || []).length) { this._showToast(this._t("notify_player_required"), true); return; }
    // The YAML text is parsed by the server
    const channel = { id: f.id || ("ch_" + Date.now().toString(36)), name, enabled: f.enabled !== false, kind: f.kind, target, data_yaml: f.data_yaml || "" };
    if (f.kind === "entity") channel.targets = f.targets;
    if (f.kind === "tts") channel.players = f.players;
    if (f.kind === "script") {
      channel.title_var = String(f.title_var || "").trim();
      channel.message_var = String(f.message_var || "").trim() || "message";
    }
    const list = [...((this._config.settings || {}).notification_channels || [])];
    const i = list.findIndex(c => c.id === channel.id);
    if (i >= 0) list[i] = channel; else list.push(channel);
    if (await this._saveChannels(list)) { this._channelForm = null; this._render(); }
  }

  _renderChannelTest(id) {
    const busy = this._channelTests?.has(id);
    return `<button class="btn btn-secondary btn-sm" data-action="channel-test" data-id="${this._esc(id)}" title="${this._esc(this._t("notify_test_hint"))}"${busy ? " disabled" : ""}>${this._esc(this._t(busy ? "notify_testing" : "notify_test"))}</button>`;
  }

  // Only the button changes: an open form keeps its focus
  _refreshChannelTest(id) {
    const el = this.shadowRoot?.querySelector(`[data-action="channel-test"][data-id="${CSS.escape(id)}"]`);
    if (el) el.outerHTML = this._renderChannelTest(id);
  }

  async _onChannelTest(id) {
    const tests = this._channelTests = this._channelTests || new Set();
    if (tests.has(id)) return;
    const name = ((this._config.settings || {}).notification_channels || []).find(c => c.id === id)?.name || id;
    tests.add(id);
    this._refreshChannelTest(id);
    try {
      const { error } = await this._ws("project_rules/channel/test", { channel_id: id });
      this._showToast(this._t(error ? "notify_test_failed" : "notify_test_sent")
        .replace("{name}", () => name).replace("{error}", () => error), !!error);
    } catch (e) { console.error(e); this._showError(e); }
    finally {
      tests.delete(id);
      this._refreshChannelTest(id);
    }
  }

  _onChannelDelete(id) {
    const list = (this._config.settings || {}).notification_channels || [];
    const c = list.find(x => x.id === id);
    if (!c) return;
    this._showConfirm(this._t("notify_channel_delete_confirm").replace("{name}", () => c.name),
      () => this._saveChannels(list.filter(x => x.id !== id)), this._t("delete"));
  }
};
