import { studio } from "../studio/api";
import type { RenderItem } from "../studio/types";
import type { ResolvedScene } from "./spec";

const PARALLEL = 3;

/** Rendu sans Blender : chaque image est calculée ici, envoyée à l'app, puis assemblée en vidéo. */
export async function record(render: RenderItem, scene: ResolvedScene, modelUrl: (id: number) => string | null, onProgress: (p: number) => void, signal: AbortSignal): Promise<void> {
  const { Viewer } = await import("./viewer");
  const { width, height, fps, frames } = render.output;
  const viewer = new Viewer(document.createElement("canvas"), true);
  const sending = new Set<Promise<unknown>>();
  let failure: Error | null = null;
  try {
    viewer.resize(width, height);
    await viewer.load(scene, modelUrl);
    for (let i = 0; i < frames; i++) {
      if (signal.aborted) throw new DOMException("Arrêté", "AbortError");
      const p: Promise<unknown> = studio.renders.frame(render.id, i, await viewer.capture(i / fps), signal).catch((e) => { failure ??= e; }).finally(() => sending.delete(p));
      sending.add(p);
      if (sending.size >= PARALLEL) await Promise.race(sending);
      if (failure) throw failure;
      onProgress((i + 1) / frames);
      await new Promise((r) => setTimeout(r)); // la page reste réactive
    }
    await Promise.all(sending);
    if (failure) throw failure;
    await studio.renders.finish(render.id);
  } catch (e) {
    await studio.renders.stop(render.id).catch(() => {});
    throw e;
  } finally {
    viewer.dispose();
  }
}
