export function formatDateTime(ts) {
  if (!ts) return "-";
  const d = typeof ts === "number" ? new Date(ts) : new Date(String(ts).replace(" ", "T") + (String(ts).endsWith("Z") ? "" : "Z"));
  if (isNaN(d.getTime())) return String(ts);
  const dateStr = d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  const timeStr = d.toLocaleTimeString("en-IN", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
  return `${dateStr}, ${timeStr}`;
}

export function formatDuration(ms) {
  if (ms == null || ms < 0 || isNaN(ms)) return "-";
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const remS = s % 60;
  return `${m}m ${remS}s`;
}
