"""Constants for the Project Rules integration."""
from typing import Final

DOMAIN: Final = "project_rules"

# Display name. Also used, as literals, in
# manifest.json, hacs.json, strings.json, translations/ and panel/.
NAME: Final = "Project Rules"

# Defaults
DEFAULT_SCAN_INTERVAL: Final = 60  # seconds

# Minimum delay between two evaluations triggered by changes (seconds). The
# default of Home Assistant (10) would delay the commands as much.
REFRESH_COOLDOWN: Final = 1

# Seconds after startup before commands are sent and a safety rule may hold a
# target (sensor stabilisation)
STARTUP_GRACE_PERIOD: Final = 120

# Storage
STORAGE_KEY: Final = f"{DOMAIN}.storage"
STORAGE_VERSION: Final = 1
# Runtime key of the store (never exported nor imported): targets held by a
# safety rule with manual re-arm (target id -> rule id)
SAFETY_LATCH_KEY: Final = "safety_latched"
# Same: last winning rule handled for each target (target id -> rule id)
HANDLED_RULES_KEY: Final = "handled_rules"
# Same: projects just imported, whose next winners are only recorded (nothing
# is sent nor notified), also after a restart
BASELINE_PROJECTS_KEY: Final = "baseline_projects"
# Same: scenario last chosen by the automatic selection of each project
# (project id -> scenario id). A scenario chosen by hand stays until the
# selection chooses another one, also after a restart.
SCENARIO_CHOICE_KEY: Final = "scenario_choices"
# Same: rules acting at the last update (winning a target, or matching for a
# rule without target), whose start/end may be notified. Missing: the next
# update only records them.
NOTIFIED_RULES_KEY: Final = "notified_rules"
# Same: rules whose start was seen, for the notifications sent after a delay
# (rule id -> [start timestamp, longest delay already handled, in minutes]).
# Wall clock: the time HA was stopped counts.
NOTIFY_SINCE_KEY: Final = "notify_since"
# Delay of a start notification (minutes; 0: right away)
NOTIFY_DELAY_MAX: Final = 1440
# Same: since when each target follows its winning rule (target id ->
# [rule id, timestamp]) and each project its active scenario (project id ->
# [scenario id, timestamp]), for the status tab. Wall clock.
RULE_SINCE_KEY: Final = "rule_since"
SCENARIO_SINCE_KEY: Final = "scenario_since"
# Same: scenario ids saved before they held their project (former id -> id):
# an automation may still use them (see ids.py)
FORMER_SCENARIOS_KEY: Final = "former_scenario_ids"
# Same: targets paused after a manual change (target id -> pause, see
# CommandExecutor)
PAUSED_TARGETS_KEY: Final = "paused_targets"
# Same: start (timestamp) of the stability durations running, so a restart
# does not make them start again (see RuleEngine)
STABLE_SINCE_KEY: Final = "stable_since"

# Check of the state after sending, and target left outside the rule after a
# change made elsewhere (by hand or by another automation)
DEFAULT_VERIFY_DELAY: Final = 60
VERIFY_DELAY_MIN: Final = 10
VERIFY_DELAY_MAX: Final = 3600
# "duration": outside the rule for the minutes; "rule": until another rule
# wins; "first": whichever comes first. The former "off" (only respected,
# not followed) is read as "rule" (see pause_mode).
PAUSE_MODE_OFF: Final = "off"
PAUSE_MODE_DURATION: Final = "duration"
PAUSE_MODE_RULE: Final = "rule"
PAUSE_MODE_FIRST: Final = "first"
PAUSE_MODES: Final = (PAUSE_MODE_DURATION, PAUSE_MODE_RULE, PAUSE_MODE_FIRST)
DEFAULT_PAUSE_MODE: Final = PAUSE_MODE_FIRST
DEFAULT_PAUSE_MINUTES: Final = 60
PAUSE_MINUTES_MIN: Final = 1
PAUSE_MINUTES_MAX: Final = 1440


def pause_mode(value: object) -> object:
    """Mode as stored by any version: the former "off" is now "rule"."""
    return PAUSE_MODE_RULE if value == PAUSE_MODE_OFF else value


# Activity log
LOG_STORAGE_KEY: Final = f"{DOMAIN}.log"
# Keys used before the domain was renamed from "rules": read once when the new
# keys are still empty, then saved under the new keys.
LEGACY_STORAGE_KEY: Final = "rules.storage"
LEGACY_LOG_STORAGE_KEY: Final = "rules.log"
LOG_RETENTION_DAYS: Final = 3
LOG_EVENT_STATUS: Final = "status"
LOG_EVENT_RULE: Final = "rule"
LOG_EVENT_COMMAND: Final = "command"
LOG_EVENT_SCENARIO: Final = "scenario"
LOG_EVENT_NOTIFY: Final = "notification"

# Panel push signal (dispatched when coordinator data changes). A dispatcher
# signal instead of a bus event: bus events are written to the recorder
# database, which grew by one row per update cycle.
SIGNAL_DATA_UPDATED: Final = f"{DOMAIN}_updated"
