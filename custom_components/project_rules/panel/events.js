// Project Rules panel -- Event delegation: clicks, changes, inputs, keyboard, tab switch.
// Mixin of RulesPanel (see project-rules-panel.js).

export const EventsMixin = (Base) => class extends Base {
  /* ============================================================
   * Event delegation (bound once, routes all events)
   * ============================================================ */
  _setupDelegation() {
    if (this._delegationBound) return;
    this._delegationBound = true;
    const root = this.shadowRoot;

    root.addEventListener("click", (e) => this._handleClick(e));
    root.addEventListener("change", (e) => this._handleChange(e));
    root.addEventListener("input", (e) => this._handleInput(e));
    // Every edit of the open rule: Cancel and Save follow
    for (const type of ["click", "change", "input"]) root.addEventListener(type, () => this._refreshRuleActions());
    root.addEventListener("dragstart", (e) => this._handleDragStart(e));
    root.addEventListener("dragend", (e) => this._handleDragEnd(e));
    root.addEventListener("dragover", (e) => this._handleDragOver(e));
    root.addEventListener("dragleave", (e) => this._handleDragLeave(e));
    root.addEventListener("drop", (e) => this._handleDrop(e));
    // A refresh put off while a field was in use runs once the focus left it
    root.addEventListener("focusout", () => setTimeout(() => {
      if (this._liveRenderPending && !this._fieldInUse()) {
        this._liveRenderPending = false;
        this._refreshLive();
      }
    }, 0));
    // Enter/Space activate non-native interactive elements (rows, sort headers)
    root.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const el = e.composedPath()[0];
      if (!el || !el.closest) return;
      // Enter adds the typed entity (leaving the field too)
      if (e.key === "Enter" && el.dataset.action === "entity-add" && !e.isComposing) {
        e.preventDefault();
        this._onEntityAdd(el);
        return;
      }
      // Enter in a one-line form: same as its button
      if (e.key === "Enter" && el.dataset.enter && !e.isComposing) {
        e.preventDefault();
        root.querySelector(`[data-action="${el.dataset.enter}"]`)?.click();
        return;
      }
      const target = el.closest('[data-action][tabindex]');
      if (!target || ["BUTTON", "A", "INPUT", "SELECT", "TEXTAREA", "SUMMARY"].includes(el.tagName)) return;
      e.preventDefault();
      target.click();
    });
  }

  /* ---------- Keyboard (window-level) ---------- */
  _handleKeyDown(e) {
    if (e.key !== "Escape") return;
    if (this._transfer) {
      e.stopPropagation();
      this._closeTransfer();
      return;
    }
    if (this._confirmCallback) {
      e.stopPropagation();
      this._hideConfirm();
      return;
    }
  }

  /* ---------- Click delegation ---------- */
  _handleClick(e) {
    // Tab clicks
    const tabBtn = e.target.closest("[data-tab]");
    if (tabBtn) {
      const tab = tabBtn.dataset.tab;
      this._confirmLeaveRule(() => this._confirmLeaveSettings(() => this._switchTab(tab)));
      return;
    }
    this._handleActionClick(e);
  }

  _switchTab(tab) {
    this._activeTab = tab;
    this._setExpandedRule(null);
    this._settingsDraft = null;
    this._addingRule = false;
    this._addingScenario = false;
    this._editingScenario = null;
    this._projectForm = null;
    this._logEntries = null; this._logFailed = false;
    this._stopCondPreview();
    this._render();
    // Not refreshed while another tab or a rule was open
    this._refreshLive();
    // An integration may have been loaded meanwhile
    if (tab === "rules") this._loadCommandServices();
  }

  _handleActionClick(e) {
    // Route by data-action
    const actionEl = e.target.closest("[data-action]");
    if (!actionEl) return;
    const action = actionEl.dataset.action;

    switch (action) {
      case "toggle-menu":
        // Standard HA event (like ha-menu-button): opens the sidebar/drawer
        // without navigating away (unsaved drafts stay).
        this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
        break;
      case "retry": this._loadConfig(); break;
      case "settings-section":
        // _render() keeps the unsaved inputs of the section left (settings draft)
        this._captureSettingsDraft();
        this._activeSettingsSection = actionEl.dataset.section;
        this._render();
        this._centerActiveSettingsPill();
        break;
      case "project-add-start": this._openProjectForm(""); break;
      case "project-toggle": this._onProjectToggle(actionEl.dataset.id); break;
      case "sel-toggle": this._selOpen = !this._selOpen; this._render(); break;
      case "project-edit-start": this._openProjectForm(this._projectId); break;
      case "project-cancel": this._projectForm = null; this._render(); break;
      case "project-save": this._onProjectSave(); break;
      case "project-delete": this._onProjectDelete(); break;
      case "action-add":
      case "action-delete":
      case "action-to-yaml":
      case "action-up":
      case "action-down":
      case "entity-remove": this._onActionButton(action, actionEl); break;
      case "notify-add":
      case "notify-toggle":
      case "notify-duplicate":
      case "notify-delete":
      case "notify-channel": this._onNotifyButton(action, actionEl); break;
      case "rule-execute": this._onRuleExecute(actionEl.dataset.id); break;
      case "target-rearm": this._onTargetRearm(actionEl.dataset.id); break;
      case "target-resume": this._onTargetResume(actionEl.dataset.id); break;
      case "target-execute": this._onTargetExecute(actionEl.dataset.id); break;
      case "status-toggle": this._onStatusToggle(actionEl.dataset.id); break;
      case "status-goto-rule":
        e.preventDefault();
        this._onStatusGotoRule(actionEl.dataset.id);
        break;
      case "proj-pause-save": this._onProjPauseSave(); break;
      case "day-toggle": this._onDayToggle(actionEl); break;
      case "multiselect-toggle": this._onMultiselectToggle(actionEl); break;
      case "ha-ui": this._onHaUi(actionEl); break;
      case "ha-state-toggle": this._onHaStateToggle(actionEl); break;
      case "ha-state-add": this._onHaStateAdd(actionEl); break;
      case "cond-convert": this._onCondConvert(actionEl); break;
      // Drop the edits (confirmed when there are some) and close the editor
      case "rule-cancel":
        this._confirmLeaveRule(() => {
          this._keepEditedList();
          this._setExpandedRule(null);
          this._render();
          this._stopCondPreview();
        });
        break;
      case "rule-expand": {
        const next = this._expandedRule === actionEl.dataset.id ? null : actionEl.dataset.id;
        this._confirmLeaveRule(() => {
          this._setExpandedRule(next);
          this._expandedList = this._ruleOpen = actionEl.dataset.list;
          this._render();
          if (this._expandedRule) this._startCondPreview(); else this._stopCondPreview();
        });
        break;
      }
      case "rule-prio-up":
      case "rule-prio-down": this._onRuleMove(actionEl.dataset.id, action === "rule-prio-up" ? -1 : 1, actionEl.dataset.list); break;
      case "rule-delete": this._onRuleDelete(actionEl.dataset.id); break;
      case "rule-duplicate": {
        const id = actionEl.dataset.id;
        this._confirmLeaveRule(() => this._onRuleDuplicate(id));
        break;
      }
      case "rule-save": this._onRuleSave(actionEl.dataset.id); break;
      case "rule-delete-condition": this._onRuleDeleteCondition(actionEl.dataset.rule, actionEl.dataset.idx); break;
      case "rule-cond-negate": this._onRuleCondNegate(actionEl); break;
      case "rule-cond-collapse": {
        const idx = parseInt(actionEl.dataset.idx, 10);
        this._setCondCollapsed(actionEl.dataset.rule, idx, !this._isCondCollapsed(actionEl.dataset.rule, idx));
        break;
      }
      case "rule-cond-collapse-all": this._onCondCollapseAll(actionEl.dataset.rule); break;
      case "rule-group-add": this._onRuleGroupAdd(actionEl.dataset.rule); break;
      case "rule-group-delete": this._onRuleGroupDelete(actionEl.dataset.rule, actionEl.dataset.group); break;
      case "rule-cond-up":
      case "rule-cond-down":
        this._onRuleCondReorder(actionEl.dataset.rule, parseInt(actionEl.dataset.idx, 10), action === "rule-cond-up" ? -1 : 1);
        break;
      case "rule-group-up":
      case "rule-group-down":
        this._onRuleGroupReorder(actionEl.dataset.rule, parseInt(actionEl.dataset.group, 10), action === "rule-group-up" ? -1 : 1);
        break;
      case "sel-mode": this._saveProject({ scenario_mode: actionEl.dataset.mode }); break;
      case "sel-add": this._confirmLeaveRule(() => this._openSelEditor(-1)); break;
      case "sel-edit": this._confirmLeaveRule(() => this._openSelEditor(parseInt(actionEl.dataset.index, 10))); break;
      case "sel-up": this._onSelMove(parseInt(actionEl.dataset.index, 10), -1); break;
      case "sel-down": this._onSelMove(parseInt(actionEl.dataset.index, 10), 1); break;
      case "sel-delete": this._onSelDelete(parseInt(actionEl.dataset.index, 10)); break;
      case "sel-cancel": this._onSelCancel(); break;
      case "sel-save": this._onSelSave(); break;
      case "proj-notify-channel": actionEl.classList.toggle("selected"); break;
      case "proj-notify-save": this._onProjNotifySave(); break;
      case "rule-scenario-toggle":
        actionEl.classList.toggle("selected");
        this._syncRuleDraftFromDom();
        break;
      case "hint-toggle": {
        // Panel of the same row: shown or hidden, remembered across renders
        const key = actionEl.dataset.hint;
        this._openHints = this._openHints || new Set();
        const panel = this.shadowRoot.querySelector(`[data-hint-panel="${CSS.escape(key)}"]`);
        const open = !this._openHints.has(key);
        if (open) this._openHints.add(key); else this._openHints.delete(key);
        if (panel) panel.hidden = !open;
        actionEl.classList.toggle("open", open);
        actionEl.setAttribute("aria-expanded", open ? "true" : "false");
        break;
      }
      case "rule-list-toggle": this._onRuleListToggle(actionEl.dataset.list); break;
      case "rule-add-start": this._addingRule = this._ruleOpen = actionEl.dataset.list; this._render(); break;
      case "rule-filter-clear":
        this._ruleFilter = { target: "", scenario: "" };
        this._ruleFolded = new Set();
        this._render();
        break;
      case "rule-add-cancel": this._addingRule = false; this._render(); break;
      case "rule-add-save": this._onRuleAddSave(actionEl); break;
      case "scenario-add-start": this._addingScenario = true; this._render(); break;
      case "scenario-add-cancel": this._addingScenario = false; this._render(); break;
      case "scenario-edit": this._editingScenario = actionEl.dataset.id; this._render(); break;
      case "scenario-edit-cancel": this._editingScenario = null; this._render(); break;
      case "scenario-activate": this._onScenarioActivate(actionEl.dataset.id); break;
      case "scenario-add-save": this._onScenarioAddSave(actionEl); break;
      case "scenario-edit-save": this._onScenarioEditSave(actionEl); break;
      case "scenario-delete": this._onScenarioDelete(actionEl.dataset.id); break;
      case "scenario-icon-pick": this._onScenarioIconPick(actionEl); break;
      case "settings-save": this._onSettingsSave(); break;
      case "channel-add": this._channelForm = { id: "", name: "", kind: "notify", target: "", title_var: "title", message_var: "message", targets: [], players: [], data_yaml: "" }; this._render(); break;
      case "channel-edit": this._onChannelEdit(actionEl.dataset.id); break;
      case "channel-cancel": this._channelForm = null; this._render(); break;
      case "channel-save": this._onChannelSave(); break;
      case "channel-entity-remove": this._onChannelEntity(actionEl.dataset.key, actionEl.dataset.id, false); break;
      case "channel-test": this._onChannelTest(actionEl.dataset.id); break;
      case "channel-delete": this._onChannelDelete(actionEl.dataset.id); break;
      case "backup-export": this._onBackupExportClick(); break;
      case "backup-import": { const fi = this.shadowRoot.querySelector('[data-action="backup-file"]'); if (fi) fi.click(); break; }
      case "backup-file": this._onBackupFileSelected(actionEl); break;
      case "log-filter":
        this._logFilter = actionEl.dataset.filter || null;
        this._render();
        break;
      case "log-retry": this._logFailed = false; this._render(); break;
      case "log-clear":
        // The backend clears the whole log, even with a project filter: say so
        this._showConfirm(this._t(this._logProject ? "log_clear_confirm_all" : "log_clear_confirm"), async () => {
          try {
            await this._ws("project_rules/log/clear");
            this._logSeq = (this._logSeq || 0) + 1;
            this._logLoading = false;
            this._logEntries = [];
            this._render();
          } catch (err) { console.error(err); this._showError(err); }
        });
        break;
      case "confirm-ok": {
        const cb = this._confirmCallback;
        this._hideConfirm();
        if (cb) cb();
        break;
      }
      case "confirm-export": this._onBackupExport(); break;
      case "transfer-ok": this._onTransferOk(); break;
      case "transfer-cancel":
        if (e.target === actionEl) this._closeTransfer();
        break;
      case "confirm-cancel":
        if (e.target === actionEl) this._hideConfirm();
        break;
    }
  }

  /* ---------- Change delegation ---------- */
  _handleChange(e) {
    const el = e.target;

    // Default scenario of the automatic choice: saved at once
    if (el.matches("[data-sel-default]")) {
      this._saveProject({ default_scenario_id: el.value || null });
      return;
    }
    if (el.matches('[data-sel-field="scenario"]')) {
      this._syncSelDraftFromDom();
      return;
    }

    // Channel kind: the form shows other fields
    if (el.matches('[data-channel-field="kind"]')) {
      this._onChannelKind();
      return;
    }
    if (el.matches("[data-channel-entity]")) {
      this._onChannelEntity(el.dataset.channelEntity, el.value, true);
      return;
    }

    // Master toggle
    if (el.matches('[data-action="master-toggle"]')) {
      this._onMasterToggle(el.checked, el);
      return;
    }
    if (el.matches('[data-action="entity-add"]')) {
      if (el.isConnected) this._onEntityAdd(el);
      return;
    }
    if (el.matches('[data-action="notify-moment"]')) {
      this._onNotifyMoment(el);
      return;
    }
    if (el.matches('[data-action="action-service"]')) {
      this._onActionService(el);
      return;
    }
    if (el.matches('[data-action="action-field"]')) {
      this._onActionField(el);
      return;
    }
    if (el.matches('[data-action="transfer-tick"]')) {
      this._onTransferTick(el);
      return;
    }
    if (el.matches('[data-action="channel-enabled"]')) {
      this._onChannelEnabled(el.dataset.id, el.checked);
      return;
    }
    if (el.matches('[data-action="project-enabled"]')) {
      this._onProjectEnabled(el.checked, el);
      return;
    }

    // Rules tab filter
    if (el.matches('[data-action="rule-filter"]')) {
      const key = el.dataset.filterKey;
      if (!(key in this._ruleFilter)) return;
      const value = el.value || "";
      const apply = () => {
        this._ruleFilter[key] = value;
        this._ruleFolded = new Set();
        // The open rule is closed when the new filter no longer shows it
        const open = this._expandedRule && (this._config.rules || {})[this._expandedRule];
        const f = this._effectiveRuleFilter();
        if (open && Object.values(f).some(Boolean) && !this._ruleMatchesFilter(open, f)) {
          this._setExpandedRule(null);
          this._stopCondPreview();
        }
        this._render();
        this.shadowRoot.querySelector('[data-action="rule-filter"][data-filter-key="' + key + '"]')?.focus();
      };
      const next = { ...this._ruleFilter, [key]: value };
      const open = this._expandedRule && (this._config.rules || {})[this._expandedRule];
      const hides = open && Object.values(next).some(Boolean) && !this._ruleMatchesFilter(open, next);
      // Unsaved edits of a rule the filter would hide: confirm first (the
      // select goes back to its previous value when the user cancels)
      if (hides && this._ruleDraftDirty()) this._showConfirm(this._t("rule_unsaved_confirm"), apply, this._t("discard"));
      else apply();
      return;
    }

    // Activity log: one project or all (reloaded from the backend so the
    // entry limit applies to that project only)
    if (el.matches('[data-action="log-project"]')) {
      this._logProject = el.value || null;
      this._logEntries = null; this._logFailed = false;
      this._render();
      return;
    }

    // Rule enabled toggle
    if (el.matches('[data-action="rule-toggle-enabled"]')) {
      this._onRuleToggleEnabled(el.dataset.id, el.checked, el);
      return;
    }

    // Add condition type selector
    if (el.matches('[data-action="rule-add-condition-type"]')) {
      this._onRuleAddCondition(el.dataset.rule, el.value, parseInt(el.dataset.group, 10) || 0, el);
      return;
    }

    // Operator inside a condition group (kept locally until saved)
    if (el.matches('[data-action="rule-group-op"]')) {
      const rule = this._edRule(el.dataset.rule);
      if (rule) {
        const { ops } = this._ruleGroups(rule);
        ops[parseInt(el.dataset.group, 10) || 0] = el.value;
        rule.group_operators = ops;
        if (ops.length === 1) rule.condition_operator = el.value;
        this._refreshCondPreview();
      }
      return;
    }

    // Safety switch: manual re-arm only offered on a safety rule, which
    // does not depend on scenarios
    if (el.matches('[data-action="rule-field"][data-field="safety"]')) {
      const box = this.shadowRoot.querySelector(`[data-rule-rearm="${CSS.escape(el.dataset.id)}"]`);
      if (box) box.hidden = !el.checked;
      this._applyRuleSafety(el.dataset.id, el.checked);
      return;
    }
    // Independent of the scenario: no scenario to choose
    if (el.matches('[data-action="rule-scope"]')) {
      const rule = this._edRule(el.dataset.id);
      if (rule) rule.independent = el.value === "independent";
      this._applyRuleScenarioChoice(el.dataset.id);
      return;
    }
    // "Do nothing": hide the safety switch
    if (el.matches('[data-action="rule-field"][data-field="no_action"]')) {
      this._applyRuleNoAction(el.dataset.id, el.checked);
      return;
    }
    // Operator between groups: update the separators live
    if (el.matches('[data-action="rule-field"][data-field="condition_operator"]')) {
      const rule = this._edRule(el.dataset.id);
      if (rule) rule.condition_operator = el.value;
      this._refreshRuleTimeline(el.dataset.id);
      this.shadowRoot.querySelectorAll(".cond-group-sep").forEach(sep => {
        sep.textContent = this._t(el.value === "or" ? "rule_op_short_or" : "rule_op_short_and");
      });
      return;
    }

    // Move a condition to another group
    if (el.matches('[data-action="rule-cond-group"]')) {
      this._onRuleCondMove(el.dataset.rule, parseInt(el.dataset.idx, 10), parseInt(el.value, 10) || 0, el);
      return;
    }

    // Condition param change
    if (el.matches('[data-action="cond-param"]')) {
      this._updateConditionParam(el, true);
      return;
    }

    // Native HA condition form
    if (el.matches('[data-action="ha-form"]')) {
      this._onHaFormChange(el, false);
      return;
    }

    // Backup file selected
    if (el.matches('[data-action="backup-file"]')) {
      this._onBackupFileSelected(el);
      return;
    }

    // Scenario rule toggle
    if (el.matches('[data-action="scenario-rule-toggle"]')) {
      this._onScenarioRuleToggle(el.dataset.scenario, el.dataset.rule, el.checked, el);
      return;
    }

  }

  /* ---------- Input delegation ---------- */
  _handleInput(e) {
    const el = e.target;
    if (el.hasAttribute && el.hasAttribute("data-entity-hint")) this._updateEntityHint(el);
    if (el.matches('[data-action="entity-add"]')) {
      this._setInputInvalid(el, null);
      // Picked in the suggestions (a typed id is added with Enter or on leave)
      const picked = !e.inputType || e.inputType === "insertReplacementText";
      if (picked && this._hass?.states?.[el.value.trim()]) this._onEntityAdd(el);
      return;
    }
    if (el.matches('[data-project-field="name"], [data-rule-new-field="name"], [data-scenario-field="name"]') && el.value.trim()) { this._setInputInvalid(el, null); return; }

    if (el.matches("[data-settings-field].input-invalid") && !this._settingsNumberError(el.value, el.min, el.max)) {
      this._setInputInvalid(el, null);
      return;
    }

    // Rule editor field marked invalid on save: unmark once corrected
    // (condition numbers are checked again just below).
    if (el.classList && el.classList.contains("input-invalid") && el.closest && el.closest(".rule-editor")
      && !this._fieldBadValidity(el)) {
      this._setInputInvalid(el, null);
    }

    if (el.matches('[data-action="action-field"]')) { this._onActionField(el); return; }
    if (el.matches('[data-action="action-yaml"]')) { this._onActionYaml(el); return; }
    if (el.matches('[data-action="notify-text"]')) { this._onNotifyText(el); return; }
    if (el.matches('[data-action="notify-delay"]')) { this._onNotifyDelay(el); return; }

    // Rule editor fields kept only in the DOM: mirror them into the draft
    if (el.matches('[data-action="rule-field"]')) {
      this._syncRuleDraftFromDom();
      return;
    }

    // Condition param input (live update local state)
    if (el.matches('[data-action="cond-param"]')) {
      this._updateConditionParam(el);
      return;
    }

    // Native HA condition: YAML editor and number fields (live)
    if (el.matches('[data-action="ha-yaml"]')) {
      this._onHaYamlInput(el);
      return;
    }
    if (el.matches('input[type="number"][data-action="ha-form"]')) {
      this._onHaFormChange(el, true);
      return;
    }

  }

  // Native validity without stepMismatch: decimals like 25.5 or 0.5 min are
  // valid values even where the input has an integer step.
  _fieldBadValidity(el) {
    const v = el.validity;
    if (!v) return false;
    return !!(v.badInput || v.rangeUnderflow || v.rangeOverflow || v.valueMissing || v.typeMismatch || v.patternMismatch);
  }

  // Form of a rule or a scenario without a name: said, and the field shown
  _nameMissing(form, name) {
    if (name.trim()) return false;
    const input = form.querySelector('[data-rule-new-field="name"], [data-scenario-field="name"]');
    if (input) { this._setInputInvalid(input, this._t("error_name_required")); input.focus(); }
    this._showToast(this._t("error_name_required"), true);
    return true;
  }

  _setInputInvalid(el, message) {
    if (message) {
      el.classList.add("input-invalid");
      el.setAttribute("aria-invalid", "true");
      el.title = message;
      // Also in full below the condition fields (no tooltip on a phone)
      if (el.matches('[data-action="cond-param"]')) {
        if (!el.nextElementSibling?.classList.contains("field-error")) {
          el.insertAdjacentHTML("afterend", '<div class="field-error" role="alert"></div>');
        }
        el.nextElementSibling.textContent = message;
      }
    } else if (el.classList.contains("input-invalid")) {
      el.classList.remove("input-invalid");
      el.removeAttribute("aria-invalid");
      el.removeAttribute("title");
      if (el.nextElementSibling?.classList.contains("field-error")) el.nextElementSibling.remove();
    }
  }
};
