// Project Rules panel -- shared constants.

/* ============================================================
 * Curated scenario icon choices (Material Design Icons)
 * ============================================================ */
// Keep in sync with MAX_CONDITION_GROUPS in models.py
export const MAX_CONDITION_GROUPS = 10;

export const SCENARIO_ICON_CHOICES = [
  "mdi:home", "mdi:home-variant",
  "mdi:white-balance-sunny", "mdi:weather-sunny",
  "mdi:weather-night", "mdi:moon-waning-crescent",
  "mdi:weather-sunset", "mdi:weather-sunset-up",
  "mdi:snowflake", "mdi:weather-partly-cloudy",
  "mdi:airplane", "mdi:beach",
  "mdi:car", "mdi:office-building",
  "mdi:television", "mdi:movie-open",
  "mdi:gamepad-variant", "mdi:music",
  "mdi:sofa", "mdi:bed",
  "mdi:silverware-fork-knife", "mdi:coffee",
  "mdi:account-group", "mdi:party-popper",
  "mdi:sleep", "mdi:shield-home",
  "mdi:fire", "mdi:weather-windy",
  "mdi:gesture-tap", "mdi:cog",
  "mdi:star", "mdi:heart",
  "mdi:folder-outline", "mdi:lightbulb",
  "mdi:thermometer", "mdi:water",
];

/* ============================================================
 * Condition type metadata
 * ============================================================ */
// Stability duration ("Depuis au moins (min)"): the condition only counts once
// met that long, like the "for:" of a native HA condition (0 = immediately).
const FOR = { key: "for_minutes", type: "number", default: 0, step: 1, min: 0 };

// Sun conditions: event read, and for the daytime windows the night condition
// of the project that moves their other end (as engine.py)
export const SUN_CONDITIONS = {
  time_after_dawn: { event: "dawn", night: "time_after_dusk" },
  time_before_dawn: { event: "dawn" },
  time_after_sunrise: { event: "sunrise", night: "time_after_sunset" },
  time_before_sunrise: { event: "sunrise" },
  time_after_sunset: { event: "sunset" },
  time_before_sunset: { event: "sunset", night: "time_before_sunrise" },
  time_after_dusk: { event: "dusk" },
  time_before_dusk: { event: "dusk", night: "time_before_dawn" },
};

// Minutes before / after the event, null when misconfigured
export const sunOffset = (cond) => {
  const n = Number(cond.params?.offset ?? 0);
  return Number.isFinite(n) ? Math.trunc(n) : null;
};

export const CONDITION_PARAMS = {
  sun_elevation_above: [{ key: "elevation", type: "number", default: 10, step: 0.5 }, FOR],
  sun_elevation_below: [{ key: "elevation", type: "number", default: 60, step: 0.5 }, FOR],
  temperature_above: [{ key: "temperature", type: "number", default: 25 }, FOR],
  temperature_below: [{ key: "temperature", type: "number", default: 15 }, FOR],
  time_between: [
    { key: "start_time", type: "time", default: "08:00" },
    { key: "end_time", type: "time", default: "20:00" }
  ],
  time_after_sunrise: [{ key: "offset", type: "number", default: 0 }],
  time_after_sunset: [{ key: "offset", type: "number", default: 0 }],
  time_before_sunrise: [{ key: "offset", type: "number", default: 0 }],
  time_before_sunset: [{ key: "offset", type: "number", default: -60 }],
  time_after_dawn: [{ key: "offset", type: "number", default: 0 }],
  time_before_dawn: [{ key: "offset", type: "number", default: 0 }],
  time_after_dusk: [{ key: "offset", type: "number", default: 0 }],
  time_before_dusk: [{ key: "offset", type: "number", default: 0 }],
  state_is: [
    { key: "entity_id", type: "entity", default: "" },
    { key: "state", type: "text", default: "on" },
    FOR
  ],
  numeric_state: [
    { key: "entity_id", type: "entity", default: "" },
    { key: "operator", type: "select", options: ["above", "below"], default: "above" },
    { key: "value", type: "number", default: 0 },
    { key: "hysteresis", type: "number", default: 0, step: 0.1 },
    FOR
  ],
  weather_is: [{ key: "weather", type: "multiselect", options: ["sunny", "clear-night", "partlycloudy", "cloudy", "fog", "rainy", "pouring", "lightning", "lightning-rainy", "hail", "snowy", "snowy-rainy", "windy", "windy-variant", "exceptional"], default: ["sunny"] }, FOR],
  day_of_week: [{ key: "days", type: "dayselect", default: ["mon","tue","wed","thu","fri"] }],
  workday: [{ key: "state", type: "select", options: ["on", "off"], default: "on" }]
};

// "Add condition" menu, grouped by theme. The legacy "state_is" and
// "numeric_state" types are no longer offered (existing ones keep working and
// can be converted): the "Entités" group creates native HA conditions.
export const CONDITION_MENU = [
  { label: "cond_group_sun", items: ["sun_elevation_above", "sun_elevation_below"].map(t => ({ value: t, label: "cond_" + t })) },
  { label: "cond_group_temperature", items: ["temperature_above", "temperature_below"].map(t => ({ value: t, label: "cond_" + t })) },
  { label: "cond_group_time", items: ["time_between", "time_after_dawn", "time_before_dawn", "time_after_sunrise", "time_before_sunrise", "time_after_sunset", "time_before_sunset", "time_after_dusk", "time_before_dusk", "day_of_week", "workday"].map(t => ({ value: t, label: "cond_" + t })) },
  { label: "cond_group_weather", items: [{ value: "weather_is", label: "cond_weather_is" }] },
  { label: "cond_group_entities", items: [
    { value: "ha:state", label: "cond_menu_ha_state" },
    { value: "ha:numeric", label: "cond_menu_ha_numeric" },
    { value: "ha:yaml", label: "cond_menu_ha_yaml" },
  ] },
];
