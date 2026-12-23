"""Exécuté PAR Blender (jamais par l'app) : construit une scène validée puis rend ses images.

    blender -b --factory-startup -noaudio --python-exit-code 1 -P blender_runner.py -- tache.json

La tâche ne contient que des données. Compatible Blender 3.6 à 5.x : les réglages qui changent de nom d'une
version à l'autre passent par put() ou pick().
"""
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scene_eval import camera_at, copies  # noqa: E402


def say(kind, *values):
    print("CLIPDECK", kind, *values, flush=True)


def put(target, name, value):
    """Règle une propriété si cette version de Blender la connaît."""
    if target is not None and hasattr(target, name):
        try:
            setattr(target, name, value)
            return True
        except (TypeError, ValueError, AttributeError):
            pass
    return False


def pick(inputs, *names):
    for n in names:
        if n in inputs:
            return inputs[n]
    return None


def rgb(hexa):
    """#rrggbb (sRGB) vers les couleurs linéaires de Blender."""
    out = []
    for i in (1, 3, 5):
        c = int(hexa[i : i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)


# ---------------------------------------------------------------- Formes (1 mètre de côté ou de diamètre)

def _finish(bm, name, smooth):
    mesh = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
        if hasattr(mesh, "set_sharp_from_angle"):  # Blender 4.1+
            mesh.set_sharp_from_angle(angle=math.radians(35))
        elif put(mesh, "use_auto_smooth", True):
            mesh.auto_smooth_angle = math.radians(35)
    return mesh


def _torus(bm, tube, around=64, along=24):
    minor = 0.25 * tube
    major = 0.5 - minor
    rings = []
    for i in range(around):
        a = 2 * math.pi * i / around
        ring = []
        for j in range(along):
            b = 2 * math.pi * j / along
            r = major + minor * math.cos(b)
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), minor * math.sin(b))))
        rings.append(ring)
    for i in range(around):
        n = rings[(i + 1) % around]
        for j in range(along):
            k = (j + 1) % along
            bm.faces.new((rings[i][j], n[j], n[k], rings[i][k]))


def shape(obj):
    bm = bmesh.new()
    kind = obj["type"]
    if kind == "cube":
        bmesh.ops.create_cube(bm, size=1)
        if obj["bevel"] > 0:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(obj["bevel"], 0.49), segments=5, profile=0.5, affect="EDGES", clamp_overlap=True)
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=0.5)
    elif kind == "gem":
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=0.5)
    elif kind in ("cylinder", "cone"):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=0.5, radius2=0.5 if kind == "cylinder" else 0, depth=1)
    elif kind == "torus":
        _torus(bm, obj["thickness"])
    else:
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    return _finish(bm, kind, kind not in ("gem", "plane"))


def _text_mesh(body, font, depth, bevel):
    curve = bpy.data.curves.new("texte", "FONT")
    curve.body = body
    curve.font = font
    curve.align_x = "CENTER"
    curve.extrude = depth / 2
    curve.bevel_depth = bevel * 0.1
    curve.bevel_resolution = 2
    holder = bpy.data.objects.new("texte", curve)
    bpy.context.scene.collection.objects.link(holder)
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(holder.evaluated_get(graph))
    bpy.data.objects.remove(holder)
    bpy.data.curves.remove(curve)
    return mesh


def _bounds(meshes_and_matrices):
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    for mesh, m in meshes_and_matrices:
        for v in mesh.vertices:
            p = m @ v.co
            for i in range(3):
                lo[i], hi[i] = min(lo[i], p[i]), max(hi[i], p[i])
    return Vector(lo), Vector(hi)


def text_mesh(obj, fonts):
    """Texte debout, face à -Y, centré ; une majuscule mesure 1 mètre."""
    font = bpy.data.fonts.load(fonts[obj["font"]], check_existing=True)
    ref = _text_mesh("H", font, 0, 0)
    lo, hi = _bounds([(ref, Matrix())])
    k = 1 / max(hi.y - lo.y, 1e-6)
    bpy.data.meshes.remove(ref)
    mesh = _text_mesh(obj["text"], font, obj["depth"] / k, obj["bevel"] / k)
    if not mesh.vertices:
        raise RuntimeError(f"Le texte « {obj['text']} » n'a aucun caractère affichable")
    lo, hi = _bounds([(mesh, Matrix())])
    mid = (lo + hi) / 2
    mesh.transform(Matrix.Rotation(math.radians(90), 4, "X") @ Matrix.Scale(k, 4) @ Matrix.Translation(-mid))
    return mesh


def load_model(path):
    """Importe un .glb et le ramène à 1 mètre, centré. Renvoie [(mesh, matrice, matériaux conservés)]."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    parts = [(o.data, o.matrix_world.copy()) for o in new if o.type == "MESH"]
    if not parts:
        raise RuntimeError("Ce modèle 3D ne contient aucune forme")
    lo, hi = _bounds(parts)
    size = max(hi - lo) or 1
    fit = Matrix.Scale(1 / size, 4) @ Matrix.Translation(-(lo + hi) / 2)
    for o in new:
        bpy.data.objects.remove(o)
    return [(mesh, fit @ m) for mesh, m in parts]


# ---------------------------------------------------------------- Matières, lumières, décor

def material(spec):
    mat = bpy.data.materials.new("matiere")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    i = bsdf.inputs

    def value(v, *names):
        socket = pick(i, *names)
        if socket is not None:
            socket.default_value = v

    value(rgb(spec["color"]), "Base Color")
    value(spec["metal"], "Metallic")
    value(spec["rough"], "Roughness")
    value(spec["glass"], "Transmission Weight", "Transmission")
    value(spec["opacity"], "Alpha")
    value(rgb(spec["glow_color"] or spec["color"]), "Emission Color", "Emission")
    value(spec["glow"], "Emission Strength")
    if spec["opacity"] < 1:
        if not put(mat, "surface_render_method", "BLENDED"):
            put(mat, "blend_method", "BLEND")
    if spec["glass"] > 0:
        if not put(mat, "use_raytrace_refraction", True):
            put(mat, "use_screen_refraction", True)
    return mat


def add_light(scene, spec):
    pos, target = Vector(spec["position"]), Vector(spec["target"])
    aim = target - pos
    dist2 = max(aim.length_squared, 0.01)
    # « power » décrit la lumière reçue sur la cible : le résultat ne dépend pas de la distance
    received = spec["power"] * 0.6
    data = bpy.data.lights.new("lumiere", spec["type"].upper())
    data.color = rgb(spec["color"])[:3]
    if spec["type"] == "sun":
        data.energy = received
        data.angle = math.radians(min(spec["size"] * 2, 60))
    elif spec["type"] == "point":
        data.energy = received * 4 * math.pi * dist2
        data.shadow_soft_size = min(spec["size"] / 4, 5)
    else:
        data.energy = received * math.pi * dist2
        data.shape = "DISK"
        data.size = spec["size"]
    obj = bpy.data.objects.new("lumiere", data)
    obj.location = pos
    if aim.length_squared > 0:
        obj.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(obj)


def add_world(scene, spec):
    """Fond uni à l'image, mais éclairage d'ambiance dégradé : les métaux ont quelque chose à refléter."""
    world = bpy.data.worlds.new("decor")
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    node, link = tree.nodes.new, tree.links.new
    out, mix, path = node("ShaderNodeOutputWorld"), node("ShaderNodeMixShader"), node("ShaderNodeLightPath")
    seen, ambient = node("ShaderNodeBackground"), node("ShaderNodeBackground")
    coord, split, ramp = node("ShaderNodeTexCoord"), node("ShaderNodeSeparateXYZ"), node("ShaderNodeMapRange")
    seen.inputs["Color"].default_value = rgb(spec["color"])
    seen.inputs["Strength"].default_value = 1
    ramp.inputs["From Min"].default_value = -0.3
    ramp.inputs["From Max"].default_value = 0.6
    ramp.inputs["To Min"].default_value = 0.05 * spec["ambient"]
    ramp.inputs["To Max"].default_value = 1.2 * spec["ambient"]
    link(coord.outputs["Generated"], split.inputs[0])
    link(split.outputs["Z"], ramp.inputs["Value"])
    link(ramp.outputs[0], ambient.inputs["Strength"])
    link(path.outputs["Is Camera Ray"], mix.inputs[0])
    link(ambient.outputs[0], mix.inputs[1])
    link(seen.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs["Surface"])


# ---------------------------------------------------------------- Scène et animation

def build(job):
    spec, fps = job["spec"], job["fps"]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    frames = job["frames"]
    put(bpy.context.preferences.edit, "keyframe_new_interpolation_type", "LINEAR")

    meshes, materials, models = {}, {}, {}

    def cached(store, key, make):
        k = json.dumps(key, sort_keys=True)
        if k not in store:
            store[k] = make()
        return store[k]

    for obj in spec["objects"]:
        kind = obj["type"]
        if kind == "model":
            parts = cached(models, obj["asset_id"], lambda o=obj: load_model(job["models"][str(o["asset_id"])]))
            mat = None  # un modèle garde ses propres matières
        else:
            mat = cached(materials, obj["material"], lambda o=obj: material(o["material"]))
            if kind == "text":
                key = [obj[f] for f in ("type", "text", "font", "depth", "bevel")]
                mesh = cached(meshes, [key, obj["material"]], lambda o=obj: text_mesh(o, job["fonts"]))
            else:
                mesh = cached(meshes, [kind, obj["bevel"], obj["thickness"], obj["material"]], lambda o=obj: shape(o))
            if not mesh.materials:
                mesh.materials.append(mat)
            parts = [(mesh, Matrix())]

        holders = []
        for _ in copies(obj, 0):
            if len(parts) == 1 and kind != "model":
                holder = bpy.data.objects.new(obj["name"] or kind, parts[0][0])
            else:
                holder = bpy.data.objects.new(obj["name"] or kind, None)
                for mesh, matrix in parts:
                    child = bpy.data.objects.new("partie", mesh)
                    child.parent = holder
                    child.matrix_local = matrix
                    scene.collection.objects.link(child)
            holder.rotation_mode = "XYZ"
            scene.collection.objects.link(holder)
            holders.append(holder)

        moving = bool(obj["keys"] or obj["spin"] or obj["bob"])
        for f in range(frames if moving else 1):
            for holder, (pos, rot, scale) in zip(holders, copies(obj, f / fps)):
                holder.location = pos
                holder.rotation_euler = [math.radians(a) for a in rot]
                holder.scale = scale
                if moving:
                    for path in ("location", "rotation_euler", "scale"):
                        holder.keyframe_insert(path, frame=f + 1)

    for light in spec["lights"]:
        if light["power"] > 0:
            add_light(scene, light)
    add_world(scene, spec["background"])

    cam_spec = spec["camera"]
    data = bpy.data.cameras.new("camera")
    data.sensor_fit, data.sensor_height = "VERTICAL", 24
    data.clip_start, data.clip_end = 0.05, 2000
    cam = bpy.data.objects.new("camera", data)
    cam.rotation_mode = "QUATERNION"
    scene.collection.objects.link(cam)
    scene.camera = cam
    moving = bool(cam_spec["keys"] or cam_spec["orbit"] or cam_spec["shake"])
    last = None
    for f in range(frames if moving else 1):
        pos, target, fov = camera_at(cam_spec, f / fps)
        aim = Vector(target) - Vector(pos)
        quat = aim.to_track_quat("-Z", "Y") if aim.length_squared > 1e-9 else cam.rotation_quaternion.copy()
        if last is not None and quat.dot(last) < 0:
            quat.negate()  # évite un tour complet entre deux images
        last = quat.copy()
        cam.location, cam.rotation_quaternion = pos, quat
        data.lens = 12 / math.tan(math.radians(fov) / 2)
        if moving:
            cam.keyframe_insert("location", frame=f + 1)
            cam.keyframe_insert("rotation_quaternion", frame=f + 1)
            data.keyframe_insert("lens", frame=f + 1)
    return scene


# ---------------------------------------------------------------- Réglages de rendu

def use_eevee(scene, samples, final):
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):  # 4.2 à 4.5, puis les autres versions
        try:
            scene.render.engine = name
            break
        except TypeError:
            continue
    e = scene.eevee
    put(e, "taa_render_samples", samples)
    put(e, "use_raytracing", True)  # 4.2+
    put(e, "use_shadows", True)
    put(e, "use_ssr", True)  # avant 4.2
    put(e, "use_ssr_refraction", True)
    put(e, "use_gtao", True)
    put(e, "use_soft_shadows", final)
    return "carte graphique"


def use_cycles(scene, samples):
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.samples = samples
    put(c, "use_adaptive_sampling", True)
    put(c, "adaptive_threshold", 0.03)
    put(c, "use_denoising", True)
    put(c, "denoiser", "OPENIMAGEDENOISE")
    put(c, "max_bounces", 8)
    device = "processeur"
    addon = bpy.context.preferences.addons.get("cycles")
    prefs = addon.preferences if addon else None
    for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI") if prefs else ():
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
        except (TypeError, ValueError, RuntimeError):
            continue
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for d in prefs.devices:
                d.use = d.type == kind
            device = found[0].name
            break
    c.device = "CPU" if device == "processeur" else "GPU"
    return device


def configure(scene, job):
    final = job["quality"] == "final"
    r = scene.render
    device = use_cycles(scene, job["samples"]) if job["engine"] == "cycles" else use_eevee(scene, job["samples"], final)
    r.resolution_x, r.resolution_y, r.resolution_percentage = job["width"], job["height"], 100
    r.fps, r.fps_base = job["fps"], 1
    scene.frame_start, scene.frame_end = 1, job["frames"]
    if not put(r, "use_motion_blur", final) and job["engine"] != "cycles":
        put(scene.eevee, "use_motion_blur", final)
    put(r, "motion_blur_shutter", 0.35)
    put(r, "use_persistent_data", True)  # garde la scène en mémoire d'une image à l'autre
    put(r.image_settings, "media_type", "IMAGE")
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    put(r.image_settings, "compression", 15)
    r.use_file_extension = True
    r.use_overwrite, r.use_placeholder = False, False  # reprise : les images déjà faites sont gardées
    r.filepath = os.path.join(job["frames_dir"], "f_")
    view = scene.view_settings
    if job["spec"]["look"] == "vivid" or not put(view, "view_transform", "AgX"):
        put(view, "view_transform", "Standard" if job["spec"]["look"] == "vivid" else "Filmic")
    return device


def main():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
        job = json.load(fh)
    say("STEP", "Préparation de la scène")
    scene = build(job)
    say("DEVICE", configure(scene, job))
    if job.get("check_only"):
        say("CHECKED", len(bpy.data.objects))
        return
    bpy.app.handlers.render_write.append(lambda s, *_: say("FRAME", s.frame_current))
    bpy.ops.render.render(animation=True)
    say("DONE")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        say("ERROR", str(exc).replace("\n", " ")[:500])
        raise
