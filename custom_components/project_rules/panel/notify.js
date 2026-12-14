// Project Rules panel -- Notifications of a rule.
// Mixin of RulesPanel (see project-rules-panel.js).
//
// The list lives in the rule draft and is changed there. "_open" and "_start"
// only serve the editor: they are never saved (see _notifyPayload).

// Same limit as the server (MAX_RULE_NOTIFICATIONS)
const MAX_NOTIFICATIONS = 20;
const onStart = (n) => (n.on_start === undefined ? true : !!n.on_start);

export const NotifyMixin = (Base) => class extends Base {
  // Alone, a notification is shown open
  _notifyOpen(list, n) {
    return n._open === undefined ? list.length === 1 : n._open;
  }

  // Channels of the settings, then those a notification still names although
  // they were deleted: shown, to be removed
  _notifyChannels(n) {
    const channels = (this._config.settings || {}).notification_channels || [];
    const known = new Set(channels.map(c => c.id));
    return [...channels, ...(n.channels || []).filter(id => !known.has(id)).map(id => ({ id, name: id, missing: true }))];
  }

  _renderRuleNotify(rule) {
    return `<div class="rule-conditions-label"><span>${this._lucideIcon("bell", 14)} ${this._t("rule_notify")}${this._hintToggle(rule.id, "rule_notify_hint")}</span></div>
      ${this._hintPanel(rule.id, "rule_notify_hint")}
      <div class="notify-list" data-rule-notify="${this._esc(rule.id)}">${this._renderNotifyList(rule)}</div>`;
  }

  _renderNotifyList(rule) {
    const list = rule.notify || [];
    if (!list.length && !this._notifyChannels({}).length) {
      return `<div class="settings-hint">${this._esc(this._t("rule_notify_no_channel"))}</div>`;
    }
    return list.map((n, idx) => this._renderNotifyCard(rule, list, n, idx)).join("")
      + (list.length < MAX_NOTIFICATIONS
        ? `<button class="btn btn-secondary btn-sm" data-action="notify-add" data-rule="${this._esc(rule.id)}">+ ${this._esc(this._t("rule_notify_add"))}</button>` : "");
  }

  _renderNotifyCard(rule, list, n, idx) {
    const at = `data-rule="${this._esc(rule.id)}" data-idx="${idx}"`;
    const open = this._notifyOpen(list, n);
    const title = this._esc(this._t("rule_notify_n").replace("{n}", idx + 1));
    const button = (action, key, content) => `<button class="btn-icon" data-action="${action}" ${at} title="${this._esc(this._t(key))}" aria-label="${this._esc(this._t(key) + " – ")}${title}">${content}</button>`;
    let html = `<div class="condition-card notify-card${open ? "" : " collapsed"}">
      <div class="cond-header">
        <button class="notify-toggle" data-action="notify-toggle" ${at} aria-expanded="${open}" title="${this._esc(this._t(open ? "cond_collapse" : "cond_expand"))}">
          <span class="cond-chevron" aria-hidden="true">&#9662;</span><span class="cond-type">${title}</span>
          ${open ? "" : `<span class="notify-summary">${this._esc(this._notifySummary(n))}</span>`}</button>
        <span class="cond-head-right">
          ${button("notify-duplicate", "rule_notify_duplicate", this._lucideIcon("copy", 16))}
          ${button("notify-delete", "delete", "&#10005;")}
        </span>
      </div>`;
    if (!open) return html + "</div>";

    const start = onStart(n), end = !!n.on_end, chosen = n.channels || [];
    const error = (shown, key) => (shown ? `<div class="notify-missing">${this._esc(this._t(key))}</div>` : "");
    const moment = (key, checked) => `<label><input type="checkbox" data-action="notify-moment" ${at} data-key="${key}"${checked ? " checked" : ""}> ${this._t("rule_notify_" + key)}</label>`;
    const textarea = (key, label) => `<div class="form-group"><label>${this._t(label)}</label><textarea rows="2" maxlength="1000" data-action="notify-text" ${at} data-key="${key}" aria-label="${this._esc(this._t(label))}">${this._esc(n[key] || "")}</textarea></div>`;
    html += `<div class="notify-block">
      <div><div class="notify-label">${this._esc(this._t("rule_notify_channels"))}</div>
        <div class="multi-select">${this._notifyChannels(n).map(c => `<button class="ms-item${chosen.includes(c.id) ? " selected" : ""}${c.missing ? " chip-error" : ""}" aria-pressed="${chosen.includes(c.id)}" data-action="notify-channel" ${at} data-channel="${this._esc(c.id)}">${this._esc(c.name)}</button>`).join("")}</div>
        ${error(!chosen.length, "rule_notify_need_channel")}</div>
      <div><div class="notify-label">${this._esc(this._t("rule_notify_when"))}</div>
        <div class="notify-moments">${moment("on_start", start)}${moment("on_end", end)}</div>
        ${error(!start && !end, "rule_notify_need_moment")}</div>
      <div class="form-group"><label>${this._t("rule_notify_title")}</label><input type="text" maxlength="1000" data-action="notify-text" ${at} data-key="title" aria-label="${this._esc(this._t("rule_notify_title"))}" value="${this._esc(n.title || "")}" placeholder="{project}"></div>
      ${textarea("message", "rule_notify_message")}
      ${start && end ? textarea("message_end", "rule_notify_message_end") : ""}
    </div>`;
    return html + "</div>";
  }

  // One line telling what a collapsed notification does
  _notifySummary(n) {
    const names = this._notifyChannels(n).filter(c => (n.channels || []).includes(c.id)).map(c => c.name);
    const moments = [onStart(n) && "on_start", n.on_end && "on_end"].filter(Boolean).map(k => this._t("rule_notify_" + k));
    const text = String(n.message || "").trim();
    return [
      names.join(", ") || this._t("rule_notify_need_channel"),
      moments.join(" + ") || this._t("rule_notify_need_moment"),
      text,
    ].filter(Boolean).join(" · ");
  }

  // Only this block is rebuilt: the rest of the editor keeps its focus.
  // focus: selector, inside the block, of what gets the focus back.
  _refreshNotify(ruleId, focus) {
    const box = this.shadowRoot.querySelector(`[data-rule-notify="${CSS.escape(ruleId)}"]`);
    const rule = this._edRule(ruleId);
    if (!box || !rule) return;
    box.innerHTML = this._renderNotifyList(rule);
    if (focus) box.querySelector(focus)?.focus();
  }

  _onNotifyButton(name, el) {
    const rule = this._edRule(el.dataset.rule);
    if (!rule) return;
    const list = rule.notify = rule.notify || [];
    const idx = parseInt(el.dataset.idx, 10);
    const n = list[idx];
    let focus = `[data-action="${name}"][data-idx="${idx}"]`;
    // The new one is open, the others are folded to make room
    const insert = (at, added) => {
      if (list.length >= MAX_NOTIFICATIONS) return;
      for (const other of list) other._open = false;
      list.splice(at, 0, { ...added, _open: true });
      focus = `[data-action="notify-toggle"][data-idx="${at}"]`;
    };
    if (name === "notify-add") {
      const channels = this._notifyChannels({});
      insert(list.length, {
        channels: channels.length === 1 ? [channels[0].id] : [], on_start: true, on_end: false,
        title: "", message: "", message_end: "",
      });
    } else if (!n) {
      return;
    } else if (name === "notify-toggle") {
      n._open = !this._notifyOpen(list, n);
    } else if (name === "notify-duplicate") {
      insert(idx + 1, { ...n, channels: [...(n.channels || [])] });
    } else if (name === "notify-delete") {
      list.splice(idx, 1);
      focus = `[data-action="notify-add"]`;
    } else if (name === "notify-channel") {
      const id = el.dataset.channel, chosen = n.channels || [];
      n.channels = chosen.includes(id) ? chosen.filter(c => c !== id) : [...chosen, id];
      focus += `[data-channel="${CSS.escape(id)}"]`;
    }
    this._refreshNotify(rule.id, focus);
  }

  _onNotifyMoment(el) {
    const n = (this._edRule(el.dataset.rule)?.notify || [])[parseInt(el.dataset.idx, 10)];
    if (!n) return;
    const endOnly = () => !onStart(n) && !!n.on_end;
    const before = endOnly();
    n[el.dataset.key] = el.checked;
    // "At the end" alone has a single message: the one written for the end.
    // The other is kept aside, in case the moments change again.
    if (!before && endOnly() && n.message_end) {
      Object.assign(n, { _start: n.message, message: n.message_end, message_end: "" });
    } else if (before && !endOnly() && n._start !== undefined) {
      Object.assign(n, { message: n._start, message_end: n.message, _start: undefined });
    }
    this._refreshNotify(el.dataset.rule, `[data-action="notify-moment"][data-idx="${el.dataset.idx}"][data-key="${el.dataset.key}"]`);
  }

  _onNotifyText(el) {
    const n = (this._edRule(el.dataset.rule)?.notify || [])[parseInt(el.dataset.idx, 10)];
    if (n) n[el.dataset.key] = el.value;
  }

  // First notification that would never be sent: {idx, key} of what it lacks
  _incompleteNotify(rule) {
    const list = rule.notify || [];
    for (let idx = 0; idx < list.length; idx++) {
      if (!(list[idx].channels || []).length) return { idx, key: "rule_notify_need_channel" };
      if (!onStart(list[idx]) && !list[idx].on_end) return { idx, key: "rule_notify_need_moment" };
    }
    return null;
  }

  _showIncompleteNotify(rule, { idx, key }) {
    rule.notify[idx]._open = true;
    this._refreshNotify(rule.id, `[data-idx="${idx}"][data-action="${key === "rule_notify_need_channel" ? "notify-channel" : "notify-moment"}"]`);
    this._showToast(this._t("rule_notify_n").replace("{n}", idx + 1) + this._colon() + this._t(key), true);
  }

  // Notifications as saved
  _notifyPayload(list) {
    return (list || []).map(n => ({
      channels: [...(n.channels || [])], on_start: onStart(n), on_end: !!n.on_end,
      title: String(n.title || "").trim(), message: String(n.message || "").trim(),
      message_end: String(n.message_end || "").trim(),
    }));
  }
};
