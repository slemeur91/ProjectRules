// Project Rules panel -- Notifications of a rule.
// Mixin of RulesPanel (see project-rules-panel.js).
//
// The list lives in the rule draft and is changed there. "_open" and "_start"
// only serve the editor: they are never saved (see _notifyPayload).

// Same limit as the server (MAX_RULE_NOTIFICATIONS)
const MAX_NOTIFICATIONS = 20;
const onStart = (n) => (n.on_start === undefined ? true : !!n.on_start);
// Moments of a notification, in the order shown
const MOMENTS = ["on_start", "on_end", "on_change", "on_resume"];
const hasMoment = (n) => onStart(n) || MOMENTS.slice(1).some(k => n[k]);
// Same limit as the server (NOTIFY_DELAY_MAX)
const MAX_DELAY = 1440;
// Delay of the start as typed: 0 when empty, null when invalid
const startDelay = (n) => {
  const text = String(n.start_delay ?? "").trim();
  if (!text || text === "0") return 0;
  const value = Number(text);
  return Number.isInteger(value) && value >= 1 && value <= MAX_DELAY ? value : null;
};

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

  // Name of a channel in a choice: one that sends nothing now is marked
  _channelLabel(c) {
    return c.name + (c.enabled === false ? ` (${this._t("notify_channel_disabled")})` : "");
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

    const start = onStart(n), end = !!n.on_end, change = !!n.on_change, resume = !!n.on_resume;
    const chosen = n.channels || [];
    const error = (shown, key) => (shown ? `<div class="notify-missing">${this._esc(this._t(key))}</div>` : "");
    const moment = (key, checked, extra = "") => `<div class="notify-moment"><label><input type="checkbox" data-action="notify-moment" ${at} data-key="${key}"${checked ? " checked" : ""}> ${this._t("rule_notify_" + key)}</label>${extra}</div>`;
    const hint = (key) => `<div class="notify-moment-hint">${this._esc(this._t(key))}</div>`;
    // The delay belongs to the start only: it sits on its line
    const [before, after] = this._t("rule_notify_delay").split("{input}");
    const delay = start ? `<span class="notify-delay">— ${this._esc(before)}<input type="text" inputmode="numeric" maxlength="4" data-action="notify-delay" ${at} value="${this._esc(n.start_delay || "")}" placeholder="—" aria-label="${this._esc(this._t("rule_notify_delay_label"))}">${this._esc(after)}</span>` : "";
    const delayHint = start ? `<div class="notify-moment-hint">${this._esc(this._t("rule_notify_delay_hint"))}</div>` : "";
    const endNow = end && start ? `<span class="notify-delay">— ${this._esc(this._t("rule_notify_end_now"))}</span>` : "";
    const textarea = (key, label) => `<div class="form-group"><label>${this._t(label)}</label><textarea rows="2" maxlength="1000" data-action="notify-text" ${at} data-key="${key}" aria-label="${this._esc(this._t(label))}">${this._esc(n[key] || "")}</textarea></div>`;
    html += `<div class="notify-block">
      <div><div class="notify-label">${this._esc(this._t("rule_notify_channels"))}</div>
        <div class="multi-select">${this._notifyChannels(n).map(c => `<button class="ms-item${chosen.includes(c.id) ? " selected" : ""}${c.missing ? " chip-error" : ""}" aria-pressed="${chosen.includes(c.id)}" data-action="notify-channel" ${at} data-channel="${this._esc(c.id)}">${this._esc(this._channelLabel(c))}</button>`).join("")}</div>
        ${error(!chosen.length, "rule_notify_need_channel")}</div>
      <div><div class="notify-label">${this._esc(this._t("rule_notify_when"))}</div>
        <div class="notify-moments">${moment("on_start", start, delay)}${delayHint}${moment("on_end", end, endNow)}
          ${moment("on_change", change)}${hint("rule_notify_on_change_hint")}${moment("on_resume", resume)}${hint("rule_notify_on_resume_hint")}</div>
        ${error(!hasMoment(n), "rule_notify_need_moment")}${error(start && startDelay(n) === null, "rule_notify_bad_delay")}</div>
      <div class="form-group"><label>${this._t("rule_notify_title")}</label><input type="text" maxlength="1000" data-action="notify-text" ${at} data-key="title" aria-label="${this._esc(this._t("rule_notify_title"))}" value="${this._esc(n.title || "")}" placeholder="{project}"></div>
      ${start || end ? textarea("message", "rule_notify_message") : ""}
      ${start && end ? textarea("message_end", "rule_notify_message_end") : ""}
      ${change ? textarea("message_change", "rule_notify_message_change") : ""}
      ${resume ? textarea("message_resume", "rule_notify_message_resume") : ""}
    </div>`;
    return html + "</div>";
  }

  // One line telling what a collapsed notification does
  _notifySummary(n) {
    const names = this._notifyChannels(n).filter(c => (n.channels || []).includes(c.id)).map(c => c.name);
    const delay = onStart(n) ? startDelay(n) : 0;
    const moments = MOMENTS.filter(k => (k === "on_start" ? onStart(n) : n[k])).map(k => this._t("rule_notify_" + k)
      + (k === "on_start" && delay ? ", " + this._t("rule_notify_after").replace("{n}", delay) : ""));
    const text = String((onStart(n) || n.on_end ? n.message : n.message_change || n.message_resume) || "").trim();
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
        on_change: false, on_resume: false, start_delay: "", title: "", message: "", message_end: "",
        message_change: "", message_resume: "",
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

  // Kept as typed (checked on save); the error line follows when it changes
  _onNotifyDelay(el) {
    const n = (this._edRule(el.dataset.rule)?.notify || [])[parseInt(el.dataset.idx, 10)];
    if (!n) return;
    const wasValid = startDelay(n) !== null;
    n.start_delay = el.value;
    if (wasValid !== (startDelay(n) !== null)) {
      this._refreshNotify(el.dataset.rule, `[data-action="notify-delay"][data-idx="${el.dataset.idx}"]`);
    }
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
      if (!hasMoment(list[idx])) return { idx, key: "rule_notify_need_moment" };
      if (onStart(list[idx]) && startDelay(list[idx]) === null) return { idx, key: "rule_notify_bad_delay" };
    }
    return null;
  }

  _showIncompleteNotify(rule, { idx, key }) {
    rule.notify[idx]._open = true;
    const action = { rule_notify_need_channel: "notify-channel", rule_notify_bad_delay: "notify-delay" }[key] || "notify-moment";
    this._refreshNotify(rule.id, `[data-idx="${idx}"][data-action="${action}"]`);
    this._showToast(this._t("rule_notify_n").replace("{n}", idx + 1) + this._colon() + this._t(key), true);
  }

  // Notifications as saved
  _notifyPayload(list) {
    return (list || []).map(n => ({
      channels: [...(n.channels || [])], on_start: onStart(n), on_end: !!n.on_end,
      start_delay: onStart(n) ? startDelay(n) || 0 : 0,
      title: String(n.title || "").trim(), message: String(n.message || "").trim(),
      message_end: String(n.message_end || "").trim(),
      on_change: !!n.on_change, on_resume: !!n.on_resume,
      message_change: n.on_change ? String(n.message_change || "").trim() : "",
      message_resume: n.on_resume ? String(n.message_resume || "").trim() : "",
    }));
  }
};
