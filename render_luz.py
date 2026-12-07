"""Se ejecuta dentro de Blender: renderiza SOLO la luz (terreno blanco, sol + cielo) como imagen en grises.
   blender -b -P render_luz.py -- params.json   |   python render_luz.py params.json  (módulo bpy)"""
import sys, json, math, numpy as np, bpy
from mathutils import Vector
P = json.load(open(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else sys.argv[1]))
z = np.load(P["z"]); STEP = P["paso"]; z = z[::STEP, ::STEP]; h, w = z.shape; cs = P["pix_m"] * STEP
Wm, Hm = (w - 1) * cs, (h - 1) * cs
bpy.ops.wm.read_factory_settings(use_empty=True)
xs = np.arange(w, dtype=np.float32) * cs; ys = (h - 1 - np.arange(h, dtype=np.float32)) * cs
X, Y = np.meshgrid(xs, ys)
verts = np.stack([X, Y, z], -1).reshape(-1, 3).astype(np.float32)
idx = np.arange(h * w).reshape(h, w)
quads = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4).astype(np.int32)
me = bpy.data.meshes.new("t"); me.vertices.add(len(verts)); me.vertices.foreach_set("co", verts.ravel())
me.loops.add(len(quads) * 4); me.loops.foreach_set("vertex_index", quads.ravel())
me.polygons.add(len(quads)); me.polygons.foreach_set("loop_start", np.arange(0, len(quads) * 4, 4, dtype=np.int32))
me.polygons.foreach_set("loop_total", np.full(len(quads), 4, np.int32)); me.update(calc_edges=True)
me.polygons.foreach_set("use_smooth", np.ones(len(quads), bool))
ob = bpy.data.objects.new("t", me); bpy.context.scene.collection.objects.link(ob)
mat = bpy.data.materials.new("m"); mat.use_nodes = True; nt = mat.node_tree; nt.nodes.clear()
pb = nt.nodes.new("ShaderNodeBsdfDiffuse"); pb.inputs["Color"].default_value = (0.8, 0.8, 0.8, 1); o = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(pb.outputs[0], o.inputs["Surface"]); ob.data.materials.append(mat)
sun = bpy.data.lights.new("s", "SUN"); sun.energy = P["sol"]; sun.angle = math.radians(P.get("angulo", 5))
so = bpy.data.objects.new("s", sun); bpy.context.scene.collection.objects.link(so)
a, e = math.radians(P["azimut"]), math.radians(P["elevacion"])
so.rotation_euler = (-Vector((math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)))).to_track_quat("-Z", "Y").to_euler()
cam = bpy.data.cameras.new("c"); cam.type = "ORTHO"; cam.ortho_scale = max(Wm, Hm); cam.clip_start = 10; cam.clip_end = 100000
co = bpy.data.objects.new("c", cam); bpy.context.scene.collection.objects.link(co); co.location = (Wm / 2, Hm / 2, 40000)
sc = bpy.context.scene; sc.camera = co
sc.render.engine = "CYCLES"; sc.cycles.samples = P["muestras"]; sc.cycles.use_denoising = True; sc.cycles.device = "CPU"
sc.render.resolution_x = P["ancho"]; sc.render.resolution_y = int(round(P["ancho"] * Hm / Wm)); sc.render.resolution_percentage = 100
sc.render.threads = 0; sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "None"
wd = bpy.data.worlds.new("w"); wd.use_nodes = True; bg = wd.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (1, 1, 1, 1); bg.inputs["Strength"].default_value = P["ambiente"]; sc.world = wd
sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_mode = "BW"; sc.render.image_settings.color_depth = "16"
sc.render.filepath = P["salida"]
bpy.ops.render.render(write_still=True); print("LUZ OK", sc.render.resolution_x, sc.render.resolution_y)
