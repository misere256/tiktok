/** Compare le calcul de l'aperçu à celui de Blender. Lancé par `npm test`. */
import { readFileSync } from "node:fs";
import { cameraAt, copies } from "../src/scene/evaluate";
import { resolve } from "../src/scene/spec";

const read = (f: string) => JSON.parse(readFileSync(new URL(`../../../backend/tests/${f}`, import.meta.url), "utf8"));
const cases = read("scene_cases.json"), expected = read("scene_expected.json");
let checked = 0;

function close(a: unknown, b: unknown, where: string): void {
  if (typeof b === "number") {
    checked++;
    if (typeof a !== "number" || Math.abs(a - b) > 1e-4) throw new Error(`${where} : ${a} au lieu de ${b}`);
  } else if (b && typeof b === "object") {
    const keys = new Set([...Object.keys(b), ...Object.keys((a as object) ?? {})]);
    for (const k of keys) close((a as Record<string, unknown>)?.[k], (b as Record<string, unknown>)[k], `${where}.${k}`);
  } else if (a !== b) throw new Error(`${where} : ${a} au lieu de ${b}`);
}

const objects = resolve({ objects: cases.objects }).objects;
const cameras = cases.cameras.map((camera: unknown) => resolve({ camera, objects: [] }).camera);
close(objects, expected.resolved.objects, "objets");
close(cameras, expected.resolved.cameras, "caméras");
close(objects.map((o) => cases.times.map((t: number) => copies(o, t).map((p) => [p.position, p.rotation, p.scale]))), expected.objects, "copies");
close(cameras.map((c: (typeof cameras)[0]) => cases.times.map((t: number) => { const r = cameraAt(c, t); return [r.position, r.target, r.fov]; })), expected.cameras, "caméra");

const r = resolve({ params: { mot: { type: "text", value: "OK" }, n: { type: "number", value: 3 } }, objects: [{ type: "text", text: "$mot #${n}" }, { type: "text", text: "$mot" }] });
if (r.objects[0].text !== "$mot #3" || r.objects[1].text !== "OK") throw new Error(`réglages : ${r.objects.map((o) => o.text)}`);
console.log(`${checked} valeurs identiques entre l'aperçu et Blender`);
