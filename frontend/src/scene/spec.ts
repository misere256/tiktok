/** Format d'une scène, tel que le serveur le valide (backend/app/services/scene_spec.py). */
export type Vec3 = [number, number, number];
export type Ease = "linear" | "smooth" | "in" | "out" | "back" | "hold";

export interface Key { t: number; ease?: Ease; position?: Vec3 | null; rotation?: Vec3 | null; scale?: number | Vec3 | null }
export interface CameraKey { t: number; ease?: Ease; position?: Vec3 | null; target?: Vec3 | null; fov?: number | null }
export interface Repeat { mode: "line" | "circle"; count: number; offset: Vec3; radius: number; rotation: Vec3; scale: number; delay: number }
export interface Material { color: string; metal: number; rough: number; glow: number; glow_color: string | null; glass: number; opacity: number }
export interface SceneObject {
  type: "cube" | "sphere" | "cylinder" | "cone" | "torus" | "plane" | "gem" | "text" | "model";
  name: string; position: Vec3; rotation: Vec3; scale: number | Vec3; material: Material;
  bevel: number; thickness: number; text: string | null; font: string; depth: number; asset_id: number | null;
  keys: Key[]; spin: Vec3 | null; bob: { axis: "x" | "y" | "z"; amplitude: number; period: number; phase: number } | null; repeat: Repeat | null;
}
export interface Light { type: "sun" | "point" | "area"; position: Vec3; target: Vec3; color: string; power: number; size: number }
export interface Camera { position: Vec3; target: Vec3; fov: number; keys: CameraKey[]; orbit: number; shake: number }
export interface ResolvedScene {
  duration: number; fps: number; width: number; height: number; look: "vivid" | "film"; bloom: number;
  background: { color: string; ambient: number }; camera: Camera; lights: Light[]; objects: SceneObject[];
}
export interface Param { type: "color" | "number" | "text" | "choice"; label?: string; value: string | number; min?: number; max?: number; step?: number; options?: string[] }
/** Scène enregistrée : valeurs éventuellement remplacées par « $nom » */
export type StoredScene = Record<string, unknown> & { params?: Record<string, Param> };

const REF = /^\$([A-Za-z_][\w-]*)$/;
const INLINE = /\$\{([A-Za-z_][\w-]*)\}/g;

function substitute(node: unknown, values: Record<string, string | number>): unknown {
  if (Array.isArray(node)) return node.map((v) => substitute(v, values));
  if (node && typeof node === "object") return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, substitute(v, values)]));
  if (typeof node !== "string") return node;
  const get = (name: string) => {
    if (!(name in values)) throw new Error(`réglage inconnu : ${name}`);
    return values[name];
  };
  const m = REF.exec(node);
  return m ? get(m[1]) : node.replace(INLINE, (_, name) => String(get(name)));
}

const byTime = <K extends { t: number }>(keys: K[] | undefined): K[] => [...(keys ?? [])].sort((a, b) => a.t - b.t);
const MATERIAL: Material = { color: "#cccccc", metal: 0, rough: 0.5, glow: 0, glow_color: null, glass: 0, opacity: 1 };
const REPEAT: Repeat = { mode: "line", count: 2, offset: [1, 0, 0], radius: 3, rotation: [0, 0, 0], scale: 1, delay: 0 };
const LIGHT: Light = { type: "area", position: [3, -3, 5], target: [0, 0, 0], color: "#ffffff", power: 5, size: 2 };

function object(o: Partial<SceneObject>): SceneObject {
  return {
    name: "", position: [0, 0, 0], rotation: [0, 0, 0], scale: 1, bevel: 0, thickness: 0.25, text: null, font: "Anton", depth: 0.2, asset_id: null, spin: null,
    ...o,
    type: o.type!,
    material: { ...MATERIAL, ...o.material },
    keys: byTime(o.keys).map((k) => ({ ...k, ease: k.ease ?? "smooth", position: k.position ?? null, rotation: k.rotation ?? null, scale: k.scale ?? null })),
    bob: o.bob ? { ...{ axis: "z" as const, amplitude: 0.1, period: 2, phase: 0 }, ...o.bob } : null,
    repeat: o.repeat ? { ...REPEAT, ...o.repeat } : null,
  };
}

function camera(c: Partial<Camera> = {}): Camera {
  return {
    position: [0, -10, 2], target: [0, 0, 0], fov: 40, orbit: 0, shake: 0, ...c,
    keys: byTime(c.keys).map((k) => ({ ...k, ease: k.ease ?? "smooth", position: k.position ?? null, target: k.target ?? null, fov: k.fov ?? null })),
  };
}

/** Réglages appliqués et valeurs par défaut remplies : équivalent de validate() côté serveur, sans les contrôles. */
export function resolve(stored: StoredScene): ResolvedScene {
  const { params, ...raw } = stored;
  const values = Object.fromEntries(Object.entries(params ?? {}).map(([k, p]) => [k, p.value]));
  const s = substitute(raw, values) as Partial<ResolvedScene>;
  return {
    duration: s.duration ?? 4, fps: s.fps ?? 30, width: s.width ?? 1080, height: s.height ?? 1920, look: s.look ?? "vivid", bloom: s.bloom ?? 0,
    background: { color: "#0c0c0e", ambient: 0.4, ...s.background },
    camera: camera(s.camera),
    lights: (s.lights ?? [LIGHT]).map((l) => ({ ...LIGHT, ...l })),
    objects: (s.objects ?? []).map(object),
  };
}
