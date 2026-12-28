// Project Rules panel -- Clock times: 24 h or AM/PM, as in the Home Assistant
// profile of the user. Times are always stored as "HH:MM" (24 h).

const two = (n) => String(n).padStart(2, "0");

// Same choice as the Home Assistant frontend ("Time format" of the profile:
// language, system, 12, 24).
export function usesAmPm(hass) {
  const format = hass?.locale?.time_format;
  if (format === "12") return true;
  if (format === "24") return false;
  const lang = format === "system" ? undefined : hass?.locale?.language || hass?.language || undefined;
  try {
    return new Intl.DateTimeFormat(lang, { hour: "numeric" }).resolvedOptions().hour12 === true;
  } catch (e) {
    return false;
  }
}

// Minutes since midnight -> "20:00" or "8:00 PM"
export function clockText(min, amPm) {
  const total = Math.round(min) % 1440;
  const h = Math.floor(total / 60), m = two(total % 60);
  return amPm ? `${h % 12 || 12}:${m} ${h < 12 ? "AM" : "PM"}` : `${two(h)}:${m}`;
}

// Full hour of an axis: "18h" or "6 PM" (24 = end of the day)
export const hourText = (h, amPm) => (amPm ? `${h % 12 || 12} ${h % 24 < 12 ? "AM" : "PM"}` : `${h}h`);

// Start / end time of a condition ("start_time", "end_time"); very old rules
// store "start" / "end" (as read by engine.py).
export const storedTime = (params, key) => params?.[key] || params?.[key.replace("_time", "")];

// Time shown for a condition: the bounds of the day when it was emptied, as
// for the engine
export const shownTime = (params, key) => storedTime(params, key) || (key === "start_time" ? "00:00" : "23:59");

// Stored or typed time -> minutes since midnight, null when it is not a time.
// Both formats are accepted whatever the profile: "20:00", "20h00", "8:00 PM", "8pm".
export function parseClock(value) {
  const m = /^\s*(\d{1,2})(?:\s*[:.h]\s*(\d{2})(?::\d{2})?)?\s*(?:([ap])\.?\s?m\.?)?\s*$/i.exec(String(value ?? ""));
  if (!m || (m[2] === undefined && !m[3])) return null;
  let h = +m[1];
  const min = +(m[2] || 0);
  if (m[3]) {
    if (h < 1 || h > 12) return null;
    h = h % 12 + (m[3].toLowerCase() === "p" ? 12 : 0);
  }
  return h < 24 && min < 60 ? h * 60 + min : null;
}
