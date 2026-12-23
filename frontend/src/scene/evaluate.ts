/** Jumeau de backend/app/services/scene_eval.py : mêmes valeurs, vérifiées par tests/evaluate.test.ts. */
import type { Camera, Ease, Key, SceneObject, Vec3 } from "./spec";

export interface Placement { position: Vec3; rotation: Vec3; scale: Vec3 }

function ease(kind: Ease, x: number): number {
  switch (kind) {
    case "linear": return x;
    case "in": return x * x * x;
    case "out": return 1 - (1 - x) ** 3;
    case "back": return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2;
    case "hold": return x < 1 ? 0 : 1;
    default: return x * x * (3 - 2 * x);
  }
}

type Value = number | number[];
const mix = (a: Value, b: Value, k: number): Value =>
  Array.isArray(a) ? a.map((x, i) => x + ((b as number[])[i] - x) * k) : a + ((b as number) - a) * k;

function animate<T extends Value>(keys: { t: number; ease?: Ease }[], field: string, base: T, t: number): T {
  const value = (k: object) => (k as Record<string, T | null | undefined>)[field];
  const pts = keys.filter((k) => value(k) != null);
  if (!pts.length) return base;
  if (t <= pts[0].t) return value(pts[0])!;
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i];
    if (t < b.t) {
      const span = b.t - a.t;
      return mix(value(a)!, value(b)!, ease(b.ease ?? "smooth", span > 0 ? (t - a.t) / span : 1)) as T;
    }
  }
  return value(pts[pts.length - 1])!;
}

const vec = (v: number | Vec3): Vec3 => (typeof v === "number" ? [v, v, v] : [v[0], v[1], v[2]]);
const AXES = { x: 0, y: 1, z: 2 };

export function objectAt(o: SceneObject, t: number): Placement {
  const keys: Key[] = o.keys.map((k) => (k.scale != null ? { ...k, scale: vec(k.scale) } : k));
  const position = [...animate(keys, "position", vec(o.position), t)] as Vec3;
  let rotation = [...animate(keys, "rotation", vec(o.rotation), t)] as Vec3;
  const scale = [...animate(keys, "scale", vec(o.scale), t)] as Vec3;
  if (o.spin) rotation = rotation.map((r, i) => r + o.spin![i] * t) as Vec3;
  if (o.bob) position[AXES[o.bob.axis]] += o.bob.amplitude * Math.sin(2 * Math.PI * (t / o.bob.period + o.bob.phase));
  return { position, rotation, scale };
}

export function copies(o: SceneObject, t: number): Placement[] {
  const rep = o.repeat;
  if (!rep || rep.count <= 1) return [objectAt(o, t)];
  const out: Placement[] = [];
  const still = rep.delay ? null : objectAt(o, t);
  for (let i = 0; i < rep.count; i++) {
    const p = still ?? objectAt(o, t - i * rep.delay);
    let position: Vec3, rotation = p.rotation;
    if (rep.mode === "circle") {
      const a = (2 * Math.PI * i) / rep.count;
      position = [p.position[0] + rep.radius * Math.cos(a), p.position[1] + rep.radius * Math.sin(a), p.position[2]];
      rotation = [rotation[0], rotation[1], rotation[2] + (a * 180) / Math.PI];
    } else {
      position = p.position.map((v, k) => v + rep.offset[k] * i) as Vec3;
    }
    const k = rep.scale ** i;
    out.push({ position, rotation: rotation.map((r, j) => r + rep.rotation[j] * i) as Vec3, scale: p.scale.map((s) => s * k) as Vec3 });
  }
  return out;
}

export function cameraAt(c: Camera, t: number): { position: Vec3; target: Vec3; fov: number } {
  const position = [...animate(c.keys, "position", vec(c.position), t)] as Vec3;
  const target = [...animate(c.keys, "target", vec(c.target), t)] as Vec3;
  const fov = animate(c.keys, "fov", c.fov, t);
  if (c.orbit) {
    const a = (c.orbit * t * Math.PI) / 180;
    const dx = position[0] - target[0], dy = position[1] - target[1];
    position[0] = target[0] + dx * Math.cos(a) - dy * Math.sin(a);
    position[1] = target[1] + dx * Math.sin(a) + dy * Math.cos(a);
  }
  if (c.shake) {
    position[0] += c.shake * 0.05 * (Math.sin(t * 17.3) + Math.sin(t * 31.7 + 1));
    position[2] += c.shake * 0.05 * (Math.sin(t * 23.1 + 2) + Math.sin(t * 13.9));
  }
  return { position, target, fov };
}
