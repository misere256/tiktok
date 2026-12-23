import { request } from "../api";
import type { StoredScene } from "../scene/spec";
import type * as T from "./types";

const send = <R>(method: string, path: string, body?: unknown) => request<R>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) });
const file = <R>(path: string, f: Blob, signal?: AbortSignal) => request<R>(path, { method: "PUT", body: f, headers: { "Content-Type": "application/octet-stream" }, signal });
type Ok = { ok: boolean };

/** Fichier produit par l'app : enregistré dans un dossier (app installée) ou téléchargé (navigateur). Renvoie le chemin s'il y en a un. */
async function deliver(path: string): Promise<string | null> {
  const res = await fetch(`/api${path}`, { method: "POST" });
  const isJson = res.headers.get("Content-Type")?.includes("json");
  if (!res.ok) throw new Error((isJson && (await res.json()).detail) || `Erreur ${res.status}`);
  if (isJson) return (await res.json()).path;
  const a = document.createElement("a");
  const url = URL.createObjectURL(await res.blob());
  a.href = url;
  a.download = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "clipdeck";
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return null;
}

export const studio = {
  styles: {
    list: () => request<T.Style[]>("/styles"),
    get: (id: number) => request<T.StyleDetails>(`/styles/${id}`),
    create: (name: string) => send<T.Style>("POST", "/styles", { name }),
    update: (id: number, patch: { name?: string; sheet?: Partial<T.Sheet> }) => send<T.Style & { copied: T.OriginalityReport["matches"] }>("PATCH", `/styles/${id}`, patch),
    remove: (id: number) => send<Ok>("DELETE", `/styles/${id}`),
    addExample: (id: number, url: string) => send<T.Example>("POST", `/styles/${id}/examples`, { url }),
    uploadExample: (id: number, f: File) => file<T.Example>(`/styles/${id}/examples/file?name=${encodeURIComponent(f.name)}`, f),
    updateExample: (id: number, transcript: string) => send<T.Example>("PATCH", `/styles/examples/${id}`, { transcript }),
    retryExample: (id: number) => send<T.Example>("POST", `/styles/examples/${id}/retry`),
    removeExample: (id: number) => send<Ok>("DELETE", `/styles/examples/${id}`),
  },
  texts: {
    list: () => request<T.TextItem[]>("/texts"),
    create: (body: Partial<T.TextItem>) => send<T.TextItem>("POST", "/texts", body),
    update: (id: number, patch: Partial<T.TextItem>) => send<T.TextItem>("PATCH", `/texts/${id}`, patch),
    remove: (id: number) => send<Ok>("DELETE", `/texts/${id}`),
    check: (body: string, id: number) => send<T.OriginalityReport>("POST", "/texts/check", { body, text_id: id }),
  },
  assets: {
    list: () => request<T.Asset[]>("/assets"),
    upload: (f: File) => file<T.Asset>(`/assets?name=${encodeURIComponent(f.name)}`, f),
    remove: (id: number) => send<Ok>("DELETE", `/assets/${id}`),
  },
  scenes: {
    list: () => request<T.SceneItem[]>("/scenes"),
    templates: () => request<T.Template[]>("/scenes/templates"),
    get: (id: number) => request<T.SceneDetails>(`/scenes/${id}`),
    create: (body: { name: string; template?: string; spec?: StoredScene; project_id?: number | null }) => send<T.SceneItem>("POST", "/scenes", body),
    update: (id: number, patch: { name?: string; spec?: StoredScene }) => send<T.SceneItem>("PATCH", `/scenes/${id}`, patch),
    remove: (id: number) => send<Ok>("DELETE", `/scenes/${id}`),
    render: (id: number, quality: T.Quality, engine: T.Engine) => send<T.RenderItem>("POST", `/scenes/${id}/render`, { quality, engine }),
  },
  renders: {
    list: () => request<T.RenderItem[]>("/renders"),
    frame: (id: number, n: number, image: Blob, signal: AbortSignal) => file<Ok>(`/renders/${id}/frames/${n}`, image, signal),
    finish: (id: number) => send<T.RenderItem>("POST", `/renders/${id}/finish`),
    stop: (id: number) => send<Ok>("POST", `/renders/${id}/stop`),
    remove: (id: number) => send<Ok>("DELETE", `/renders/${id}`),
  },
  montages: {
    list: () => request<T.MontageItem[]>("/montages"),
    get: (id: number) => request<T.MontageDetails>(`/montages/${id}`),
    create: (title: string, project_id: number | null) => send<T.MontageDetails>("POST", "/montages", { title, project_id }),
    update: (id: number, patch: Partial<T.MontageItem>) => send<T.MontageDetails>("PATCH", `/montages/${id}`, patch),
    render: (id: number, quality: T.Quality) => send<T.MontageDetails>("POST", `/montages/${id}/render?quality=${quality}`),
    stop: (id: number) => send<Ok>("POST", `/montages/${id}/stop`),
    remove: (id: number) => send<Ok>("DELETE", `/montages/${id}`),
    captions: (body: { text: string; start: number; end: number; words_per_cue: number }) => send<T.Cue[]>("POST", "/montages/captions", body),
  },
  blender: {
    status: () => request<T.BlenderStatus>("/studio/blender"),
    set: (path: string | null) => send<T.BlenderStatus>("PUT", "/studio/blender", { path }),
  },
  pack: {
    export: () => deliver("/studio/export"),
    import: (f: File) => file<Record<"styles" | "examples" | "texts" | "scenes", number>>("/studio/import", f),
  },
  ai: {
    status: () => request<T.AiStatus>("/ai/status"),
    configure: (body: { key?: string; model?: string; cap?: number }) => send<T.AiStatus>("PUT", "/ai/config", body),
    forgetKey: () => send<T.AiStatus>("DELETE", "/ai/key"),
    prompt: (body: T.AiRequest) => send<{ text: string }>("POST", "/ai/prompt", body),
    start: (body: T.AiRequest) => send<T.AiRun>("POST", "/ai/runs", body),
    run: (id: number) => request<T.AiRun>(`/ai/runs/${id}`),
    runs: () => request<T.AiRun[]>("/ai/runs"),
    extension: () => deliver("/ai/extension"),
    skill: (topic: string) => deliver(`/ai/skills/${topic}`),
  },
  cancelJob: (id: number) => send<unknown>("POST", `/jobs/${id}/cancel`),
};
