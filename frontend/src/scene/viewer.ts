/**
 * Aperçu 3D en direct d'une scène, avec Three.js. Chargé à la demande (le reste de l'app n'en dépend pas).
 * Repère de Blender : Z vers le haut, l'avant regarde vers -Y. Unités : mètres, degrés, secondes.
 */
import * as THREE from "three";
import { TextGeometry } from "three/addons/geometries/TextGeometry.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Font } from "three/addons/loaders/FontLoader.js";
import { TTFLoader } from "three/addons/loaders/TTFLoader.js";
import { cameraAt, copies, type Placement } from "./evaluate";
import type { Material, ResolvedScene, SceneObject } from "./spec";

const RAD = Math.PI / 180;
const fonts = new Map<string, Promise<Font>>();
const models = new Map<string, Promise<THREE.Object3D>>();

function once<T>(store: Map<string, Promise<T>>, key: string, make: () => Promise<T>): Promise<T> {
  let p = store.get(key);
  if (!p) {
    p = make();
    store.set(key, p);
    p.catch(() => store.delete(key)); // un échec réseau ne reste pas en mémoire
  }
  return p;
}

const loadFont = (name: string) =>
  once(fonts, name, async () => new Font((await new TTFLoader().loadAsync(`/api/scenes/fonts/${name}`)) as unknown as ConstructorParameters<typeof Font>[0]));

/** Modèle ramené à 1 mètre et centré, comme dans Blender */
const loadModel = (url: string) =>
  once(models, url, async () => {
    const root = (await new GLTFLoader().loadAsync(url)).scene;
    const box = new THREE.Box3().setFromObject(root);
    const size = box.getSize(new THREE.Vector3());
    const k = 1 / (Math.max(size.x, size.y, size.z) || 1);
    const holder = new THREE.Group(), turned = new THREE.Group();
    root.position.sub(box.getCenter(new THREE.Vector3()));
    turned.add(root);
    turned.rotation.x = 90 * RAD; // glTF a l'axe Y vers le haut
    turned.scale.setScalar(k);
    holder.add(turned);
    return holder;
  });

// Même solide que l'icosphère de Blender (sommets aux pôles)
const GEM_POINTS = [0, 0, -200, 144.72, -105.144, -89.443, -55.277, -170.128, -89.443, -178.885, 0, -89.443, -55.277, 170.128, -89.443, 144.72, 105.144, -89.443,
  55.277, -170.128, 89.443, -144.72, -105.144, 89.443, -144.72, 105.144, 89.443, 55.277, 170.128, 89.443, 178.885, 0, 89.443, 0, 0, 200];
const GEM_FACES = [0, 1, 2, 1, 0, 5, 0, 2, 3, 0, 3, 4, 0, 4, 5, 1, 5, 10, 2, 1, 6, 3, 2, 7, 4, 3, 8, 5, 4, 9, 1, 10, 6, 2, 6, 7, 3, 7, 8, 4, 8, 9, 5, 9, 10, 6, 10, 11, 7, 6, 11, 8, 7, 11, 9, 8, 11, 10, 9, 11];

function textGeometry(o: SceneObject, font: Font): THREE.BufferGeometry {
  const ref = new TextGeometry("H", { font, size: 1, depth: 0, bevelEnabled: false });
  ref.computeBoundingBox();
  const k = 1 / (ref.boundingBox!.max.y - ref.boundingBox!.min.y || 1); // une majuscule mesure 1 mètre
  ref.dispose();
  const bevel = o.bevel * 0.1;
  const g = new TextGeometry(o.text ?? "", { font, size: k, depth: o.depth, curveSegments: 8, bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 3 });
  g.center();
  return g.rotateX(90 * RAD);
}

async function geometry(o: SceneObject): Promise<THREE.BufferGeometry> {
  switch (o.type) {
    case "cube": return o.bevel > 0 ? new RoundedBoxGeometry(1, 1, 1, 5, Math.min(o.bevel, 0.49)) : new THREE.BoxGeometry(1, 1, 1);
    case "sphere": return new THREE.SphereGeometry(0.5, 48, 32);
    case "cylinder": return new THREE.CylinderGeometry(0.5, 0.5, 1, 64).rotateX(90 * RAD);
    case "cone": return new THREE.ConeGeometry(0.5, 1, 64).rotateX(90 * RAD);
    case "torus": return new THREE.TorusGeometry(0.5 - 0.25 * o.thickness, 0.25 * o.thickness, 20, 64);
    case "gem": return new THREE.PolyhedronGeometry(GEM_POINTS, GEM_FACES, 0.5, 0);
    case "text": return textGeometry(o, await loadFont(o.font));
    default: return new THREE.PlaneGeometry(1, 1);
  }
}

function material(m: Material, flat: boolean): THREE.Material {
  const common = {
    color: m.color, metalness: m.metal, roughness: m.rough, emissive: m.glow_color ?? m.color, emissiveIntensity: m.glow,
    opacity: m.opacity, transparent: m.opacity < 1, side: flat ? THREE.DoubleSide : THREE.FrontSide,
  };
  return m.glass > 0 ? new THREE.MeshPhysicalMaterial({ ...common, transmission: m.glass, ior: 1.45, thickness: 0.5 }) : new THREE.MeshStandardMaterial(common);
}

/** Lumière d'ambiance dégradée du bas (sombre) vers le haut, pour que les métaux aient quelque chose à refléter */
function ambience(renderer: THREE.WebGLRenderer): THREE.WebGLRenderTarget {
  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(10, 32, 24),
    new THREE.ShaderMaterial({
      side: THREE.BackSide,
      vertexShader: "varying vec3 d; void main() { d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
      fragmentShader: "varying vec3 d; void main() { gl_FragColor = vec4(vec3(mix(0.05, 1.2, clamp((normalize(d).z + 0.3) / 0.9, 0.0, 1.0))), 1.0); }",
    }),
  );
  const scene = new THREE.Scene().add(sky);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const target = pmrem.fromScene(scene);
  pmrem.dispose();
  sky.geometry.dispose();
  sky.material.dispose();
  return target;
}

interface Item { spec: SceneObject; mesh?: THREE.InstancedMesh; groups?: THREE.Object3D[]; moving: boolean; placed: boolean }

export class Viewer {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(40, 9 / 16, 0.05, 2000);
  private env: THREE.WebGLRenderTarget;
  private items: Item[] = [];
  private spec: ResolvedScene | null = null;
  private geometries = new Map<string, THREE.BufferGeometry>();
  private materials = new Map<string, THREE.Material>();
  private lights: THREE.Object3D[] = [];
  private version = 0;
  private dead = false;

  constructor(readonly canvas: HTMLCanvasElement, private shadows = false) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.shadowMap.enabled = shadows;
    this.camera.up.set(0, 0, 1);
    this.env = ambience(this.renderer);
    this.scene.environment = this.env.texture;
  }

  resize(width: number, height: number, ratio = 1): void {
    this.renderer.setPixelRatio(ratio);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
  }

  /** Remplace la scène affichée. Formes et matières inchangées sont réutilisées. */
  async load(spec: ResolvedScene, modelUrl: (assetId: number) => string | null): Promise<boolean> {
    const version = ++this.version;
    const geometries = new Map<string, THREE.BufferGeometry>();
    const fresh: THREE.BufferGeometry[] = [];
    const parts = await Promise.all(
      spec.objects.map(async (o) => {
        if (o.type === "model") {
          const url = modelUrl(o.asset_id!);
          if (!url) throw new Error(`Modèle 3D introuvable (${o.name || o.asset_id})`);
          return { key: "", model: await loadModel(url) };
        }
        const key = JSON.stringify([o.type, o.bevel, o.thickness, o.type === "text" ? [o.text, o.font, o.depth] : 0]);
        let g = this.geometries.get(key);
        if (!g) {
          g = await geometry(o);
          fresh.push(g);
        }
        return { key, geometry: g };
      }),
    ).catch((e) => {
      fresh.forEach((g) => g.dispose());
      throw e;
    });
    // Une version plus récente est arrivée pendant le chargement
    if (version !== this.version || this.dead) {
      fresh.forEach((g) => g.dispose());
      return false;
    }

    const materials = new Map<string, THREE.Material>();
    this.clearItems();
    spec.objects.forEach((o, i) => {
      const count = o.repeat ? o.repeat.count : 1;
      const item: Item = { spec: o, moving: !!(o.keys.length || o.spin || o.bob), placed: false };
      const { key, geometry: g, model } = parts[i] as { key: string; geometry?: THREE.BufferGeometry; model?: THREE.Object3D };
      if (g) {
        geometries.set(key, geometries.get(key) ?? g);
        const mk = JSON.stringify([o.material, o.type === "plane"]);
        const mat = materials.get(mk) ?? this.materials.get(mk) ?? material(o.material, o.type === "plane");
        materials.set(mk, mat);
        item.mesh = new THREE.InstancedMesh(geometries.get(key)!, mat, count);
        item.mesh.frustumCulled = false; // les copies bougent : l'enveloppe calculée au départ serait fausse
        item.mesh.castShadow = item.mesh.receiveShadow = this.shadows;
        this.scene.add(item.mesh);
      } else {
        item.groups = Array.from({ length: count }, () => model!.clone());
        item.groups.forEach((x) => {
          x.rotation.order = "ZYX";
          if (this.shadows) x.traverse((n) => { n.castShadow = n.receiveShadow = true; });
          this.scene.add(x);
        });
      }
      this.items.push(item);
    });
    const kept = new Set(geometries.values());
    new Set([...this.geometries.values(), ...fresh]).forEach((g) => kept.has(g) || g.dispose());
    const used = new Set(materials.values());
    this.materials.forEach((m) => used.has(m) || m.dispose());
    this.geometries = geometries;
    this.materials = materials;

    this.setLights(spec);
    this.scene.background = new THREE.Color(spec.background.color);
    this.scene.environmentIntensity = spec.background.ambient;
    this.renderer.toneMapping = spec.look === "film" ? THREE.AgXToneMapping : THREE.NoToneMapping;
    this.spec = spec;
    return true;
  }

  private setLights(spec: ResolvedScene): void {
    this.lights.forEach((l) => {
      this.scene.remove(l);
      (l as THREE.Light).dispose?.();
    });
    this.lights = [];
    let shadows = 0;
    for (const l of spec.lights) {
      if (l.power <= 0) continue;
      const dist2 = Math.max(l.position.reduce((sum, p, i) => sum + (l.target[i] - p) ** 2, 0), 0.01);
      const received = l.power * 0.6; // « power » décrit la lumière reçue sur la cible, comme dans Blender
      let light: THREE.DirectionalLight | THREE.PointLight | THREE.SpotLight;
      if (l.type === "sun") light = new THREE.DirectionalLight(l.color, received);
      else if (l.type === "point") light = new THREE.PointLight(l.color, received * dist2);
      else light = new THREE.SpotLight(l.color, received * dist2, 0, 1.2, 1);
      light.position.set(...l.position);
      if ("target" in light) {
        light.target.position.set(...l.target);
        this.scene.add(light.target);
        this.lights.push(light.target);
      }
      if (this.shadows && l.type !== "point" && shadows++ < 3) {
        light.castShadow = true;
        light.shadow!.mapSize.set(2048, 2048);
        light.shadow!.bias = -0.0005;
        light.shadow!.normalBias = 0.02;
        light.shadow!.radius = 4;
        const cam = light.shadow!.camera;
        if (cam instanceof THREE.OrthographicCamera) {
          cam.left = cam.bottom = -12;
          cam.right = cam.top = 12;
        }
      }
      this.scene.add(light);
      this.lights.push(light);
    }
  }

  private static euler = new THREE.Euler(0, 0, 0, "ZYX"); // = 'XYZ' de Blender
  private static dummy = { m: new THREE.Matrix4(), p: new THREE.Vector3(), q: new THREE.Quaternion(), s: new THREE.Vector3() };

  private place(item: Item, all: Placement[]): void {
    if (item.mesh) {
      const { m, p, q, s } = Viewer.dummy;
      all.forEach((c, i) => {
        Viewer.euler.set(c.rotation[0] * RAD, c.rotation[1] * RAD, c.rotation[2] * RAD);
        item.mesh!.setMatrixAt(i, m.compose(p.set(...c.position), q.setFromEuler(Viewer.euler), s.set(...c.scale)));
      });
      item.mesh.instanceMatrix.needsUpdate = true;
    } else {
      all.forEach((c, i) => {
        const g = item.groups![i];
        g.position.set(...c.position);
        g.rotation.set(c.rotation[0] * RAD, c.rotation[1] * RAD, c.rotation[2] * RAD, "ZYX");
        g.scale.set(...c.scale);
      });
    }
  }

  render(t: number): void {
    if (!this.spec || this.dead) return;
    for (const item of this.items) {
      if (item.placed && !item.moving) continue;
      this.place(item, copies(item.spec, t));
      item.placed = true;
    }
    const c = cameraAt(this.spec.camera, t);
    this.camera.position.set(...c.position);
    this.camera.fov = c.fov;
    this.camera.lookAt(...c.target);
    this.camera.updateProjectionMatrix();
    this.renderer.render(this.scene, this.camera);
  }

  /** Image exacte à l'instant t, en JPEG */
  capture(t: number): Promise<Blob> {
    this.render(t);
    return new Promise((ok, ko) => this.canvas.toBlob((b) => (b ? ok(b) : ko(new Error("Image impossible à lire"))), "image/jpeg", 0.93));
  }

  private clearItems(): void {
    for (const i of this.items) {
      if (i.mesh) {
        this.scene.remove(i.mesh);
        i.mesh.dispose();
      }
      i.groups?.forEach((g) => this.scene.remove(g));
    }
    this.items = [];
  }

  dispose(): void {
    this.dead = true;
    this.clearItems();
    this.geometries.forEach((g) => g.dispose());
    this.materials.forEach((m) => m.dispose());
    this.env.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss(); // le navigateur limite le nombre de contextes 3D ouverts
  }
}
