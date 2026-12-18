// Formatting helpers for money, token counts, durations and dates.
//
// Pure functions with no DOM access, so they also run under Node (see
// ct_tests/web/units.cjs). Numbers always use en-US grouping: the interface is
// English and a figure must read the same on every machine.
import { DEPTH_PRESETS, RATING_LABEL } from "./contracts.js";

const DASH = "\u2013"; // en dash, also used for "no value"
const INT = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const DEC2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function isNumber(value) {
  return value !== null && value !== undefined && value !== "" && Number.isFinite(Number(value));
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

export function plural(n, one, many) {
  return `${int(n)} ${n === 1 ? one : many}`;
}

/** 182340 -> "182,340". */
export function int(value) {
  return isNumber(value) ? INT.format(Number(value)) : DASH;
}

/** 182340 -> "182.3k", 1250000 -> "1.3M". For tight spaces only. */
export function compact(value) {
  if (!isNumber(value)) return DASH;
  const n = Number(value);
  const abs = Math.abs(n);
  const one = (x) => String(Math.round(x * 10) / 10);
  if (abs < 1000) return String(Math.round(n));
  if (abs < 999950) return `${one(n / 1000)}k`;
  return `${one(n / 1e6)}M`;
}

/** 0.74 -> "$0.74". Returns null when the amount is unknown, so the caller
 *  has to say so in words ("cost unknown"). */
export function money(value) {
  if (!isNumber(value)) return null;
  const n = Number(value);
  if (n > 0 && n < 0.005) return "< $0.01";
  return `$${DEC2.format(n)}`;
}

/** (0.2, 0.9) -> "$0.20–$0.90". Null when either end is unknown. */
export function moneyRange(low, high) {
  const lo = money(low);
  const hi = money(high);
  if (lo === null || hi === null) return null;
  return lo === hi ? lo : `${lo}${DASH}${hi}`;
}

/** 184.2 -> "184.20". A price has no currency sign: quotes carry none. */
export function price(value) {
  return isNumber(value) ? DEC2.format(Number(value)) : DASH;
}

/** 0.0347 -> "+3.5%". */
export function percent(fraction, digits = 1) {
  if (!isNumber(fraction)) return DASH;
  const n = Number(fraction) * 100;
  const sign = n > 0 ? "+" : n < 0 ? "\u2212" : "";
  return `${sign}${Math.abs(n).toFixed(digits)}%`;
}

/** 312.4 -> "5 min 12 s". */
export function duration(seconds) {
  if (!isNumber(seconds)) return DASH;
  const total = Math.max(0, Math.round(Number(seconds)));
  if (total < 60) return `${total} s`;
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return m ? `${h} h ${m} min` : `${h} h`;
  return s ? `${m} min ${s} s` : `${m} min`;
}

/** 134 -> "02:14", 3734 -> "1:02:14". The running clock on the tape. */
export function clock(seconds) {
  if (!isNumber(seconds)) return "--:--";
  const total = Math.max(0, Math.floor(Number(seconds)));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`;
}

// ---------------------------------------------------------------------------
// Dates. The API speaks UTC ISO-8601 timestamps and YYYY-MM-DD dates. Dates
// are shown as written (ISO is exact and reads the same everywhere);
// timestamps are shown in the reader's local time.
// ---------------------------------------------------------------------------

function toDate(value) {
  if (value instanceof Date) return value;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** Local calendar date of a Date as YYYY-MM-DD. */
export function localISODate(date = new Date()) {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

/** UTC calendar date of a Date as YYYY-MM-DD. */
export function utcISODate(date = new Date()) {
  return date.toISOString().slice(0, 10);
}

/** The latest analysis date the server accepts and the reader calls "today":
 *  the earlier of the local and the UTC date (the server rejects dates after
 *  UTC today, and local "today" can be a day ahead of it). */
export function runToday(now = new Date()) {
  const local = localISODate(now);
  const utc = utcISODate(now);
  return local < utc ? local : utc;
}

function dayNumber(iso) {
  const [y, m, d] = String(iso).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / 86400000;
}

/** Whole days from ISO date a to ISO date b. */
export function daysBetween(a, b) {
  return Math.round(dayNumber(b) - dayNumber(a));
}

export function addDays(iso, days) {
  return new Date((dayNumber(iso) + days) * 86400000).toISOString().slice(0, 10);
}

export function isISODate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ""))) return false;
  const d = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === value;
}

/** The server marks a run "backdated" when its analysis date is more than one
 *  calendar day before the UTC date it was created on (schema.sql). */
export function isBackdated(tradeDate, now = new Date()) {
  return isISODate(tradeDate) && daysBetween(tradeDate, utcISODate(now)) > 1;
}

/** "09:31:04" in local time. The tape's timestamp. */
export function timeOfDay(ts) {
  const d = toDate(ts);
  if (!d) return "--:--:--";
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}

/** "2026-12-17 14:36" in local time. */
export function dateTime(ts) {
  const d = toDate(ts);
  if (!d) return DASH;
  return `${localISODate(d)} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

/** "just now", "4 min ago", "2 h ago", "3 d ago", then the local date. */
export function relative(ts, now = new Date()) {
  const d = toDate(ts);
  if (!d) return DASH;
  const seconds = Math.round((now.getTime() - d.getTime()) / 1000);
  if (seconds < 45) return "just now";
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  if (seconds < 86400 * 14) return `${Math.round(seconds / 86400)} d ago`;
  return localISODate(d);
}

// ---------------------------------------------------------------------------
// Domain words
// ---------------------------------------------------------------------------

/** "OVERWEIGHT" -> "Overweight". Null and unknown values give null. */
export function ratingLabel(rating) {
  return RATING_LABEL[rating] || null;
}

/** 3 -> "Standard"; a depth that is not a preset is "Custom". */
export function depthName(depth, presets = DEPTH_PRESETS) {
  for (const [name, value] of Object.entries(presets || {})) {
    if (value === Number(depth)) return name.charAt(0).toUpperCase() + name.slice(1);
  }
  return "Custom";
}

export function rounds(n) {
  return Number(n) === 1 ? "1 round" : `${n} rounds`;
}

export const STATUS_LABEL = {
  queued: "Queued",
  running: "In session",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const AGENT_STATUS_LABEL = {
  pending: "pending",
  in_progress: "in session",
  completed: "filed",
};

/** ["a", "b", "c"] -> "a, b and c". */
export function listWords(items) {
  const list = items.filter(Boolean);
  if (list.length <= 1) return list.join("");
  return `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`;
}
