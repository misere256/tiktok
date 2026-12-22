/** 83.4 → "1:23" ; precise → "1:23.4" */
export function fmtTime(seconds: number | null | undefined, precise = false): string {
  if (seconds == null || isNaN(seconds)) return "--:--";
  const s = Math.max(0, seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const secStr = precise ? sec.toFixed(1).padStart(4, "0") : String(Math.floor(sec)).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${secStr}` : `${m}:${secStr}`;
}

/** Accepte "1:23", "1:23.5", "83", "1:02:03" */
export function parseTime(text: string): number | null {
  const parts = text.trim().replace(",", ".").split(":").map((p) => p.trim());
  if (parts.some((p) => p === "" || isNaN(Number(p)))) return null;
  return parts.reduce((acc, p) => acc * 60 + Number(p), 0);
}

export function fmtViews(n: number | null | undefined): string {
  if (n == null) return "";
  if (n >= 1e9) return `${(n / 1e9).toFixed(1).replace(".", ",")} Md vues`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1).replace(".", ",")} M vues`;
  if (n >= 1e3) return `${Math.round(n / 1e3)} k vues`;
  return `${n} vues`;
}

export function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
}

export const clamp = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v));

export const PROJECT_STATUSES: { value: string; label: string }[] = [
  { value: "idea", label: "Idée" },
  { value: "research", label: "Recherche" },
  { value: "ready", label: "Extraits prêts" },
  { value: "edited", label: "Monté" },
  { value: "published", label: "Publié" },
];
