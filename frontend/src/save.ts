import type { Saveable } from "./types";

/** Enregistrement des extraits sur le téléphone qui affiche l'app */

const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Mac/.test(navigator.platform) && navigator.maxTouchPoints > 1);

/** iPhone / iPad en HTTPS : la feuille de partage permet « Enregistrer la vidéo » dans Photos */
export function canSaveToPhotos(): boolean {
  if (!isIOS || typeof navigator.canShare !== "function") return false;
  return navigator.canShare({ files: [new File(["x"], "x.mp4", { type: "video/mp4" })] });
}

export const clipFileName = (c: Saveable) => decodeURIComponent(c.file_url?.split("?")[0].split("/").pop() ?? `extrait-${c.id}.mp4`);
export const downloadUrl = (c: Saveable) => `${c.file_url}${c.file_url?.includes("?") ? "&" : "?"}dl=1`;

export function startDownload(c: Saveable): void {
  const a = document.createElement("a");
  a.href = downloadUrl(c);
  a.download = clipFileName(c);
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** Extraits exportés depuis ce téléphone, à proposer dès qu'ils sont prêts */
const KEY = "clipdeck.toSave";
export const TRACKED = "clipdeck:tracked";

export function trackedExports(): number[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((n) => typeof n === "number") : [];
  } catch {
    return [];
  }
}

export function setTrackedExports(ids: number[]): void {
  localStorage.setItem(KEY, JSON.stringify(ids.slice(-100)));
  window.dispatchEvent(new Event(TRACKED));
}
