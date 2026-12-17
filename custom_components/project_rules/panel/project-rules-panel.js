/**
 * Project Rules Config Panel
 * Home Assistant custom panel of the rule engine.
 * Vanilla web component with Shadow DOM -- no external dependencies.
 */

import { PanelCore } from "./core.js";
import { EventsMixin } from "./events.js";
import { ActionsMixin } from "./actions.js";
import { ProjectsMixin } from "./projects.js";
import { RulesMixin } from "./rules.js";
import { NotifyMixin } from "./notify.js";
import { ConditionsMixin } from "./conditions.js";
import { HaConditionsMixin } from "./ha-conditions.js";
import { ScenariosMixin } from "./scenarios.js";
import { SettingsMixin } from "./settings.js";
import { LogMixin } from "./log.js";
import { StatusMixin } from "./status.js";

// The element is the core plus one mixin per area; every mixin only adds
// methods (names are unique across the modules).
class RulesPanel extends StatusMixin(LogMixin(SettingsMixin(ScenariosMixin(HaConditionsMixin(ConditionsMixin(NotifyMixin(RulesMixin(ActionsMixin(ProjectsMixin(EventsMixin(PanelCore))))))))))) {}

// After an update the browser may still hold the previous version: defining
// the name again would throw (the new code runs after a page reload).
if (!customElements.get("project-rules-panel")) {
  customElements.define("project-rules-panel", RulesPanel);
}
