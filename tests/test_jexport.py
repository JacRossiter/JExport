"""JExport test suite. Runs in a blank background Blender and writes only to a temp folder.

    blender -b --factory-startup --python tests/test_jexport.py
    blender -b --factory-startup --python tests/test_jexport.py -- <output folder>
"""
import importlib
import os
import re
import shutil
import sys
import tempfile

import bmesh
import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(REPO))
JExport = importlib.import_module(os.path.basename(REPO))
JExport.register()
core = JExport.core
OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else os.path.join(tempfile.mkdtemp(), "out")
shutil.rmtree(OUT, ignore_errors=True)
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


sc = bpy.context.scene
vl = bpy.context.view_layer
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
sc.jexport.export_dir = os.path.join(OUT, "")
sc.jexport.bake_dir = os.path.join(OUT, "bake", "")


def col(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or sc.collection).children.link(c)
    return c


def cube(name, c, loc=(0, 0, 0), mat=None, size=1):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    bm.to_mesh(me)
    bm.free()
    me.uv_layers.new(name="UV_" + name)
    if mat:
        me.materials.append(bpy.data.materials.get(mat) or bpy.data.materials.new(mat))
    o = bpy.data.objects.new(name, me)
    o.location = loc
    c.objects.link(o)
    return o


def empty(name, c, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    c.objects.link(e)
    if parent:
        e.parent = parent
    return e


# --- & collection with everything
mace = col("&SM_WEAP_Mace_E1_Main")
handle = cube("Handle", mace, (2, 0, 0))
handle.modifiers.new("b", 'BEVEL').segments = 3
cube("Head", mace, (2, 0, 1), mat="M_Metal")
cube("Spike!", mace, (2, 0, 2))
cube("UCX_box", mace, (2, 0, 1))
empty("origin", mace, (2, 0, 0))
empty("SOCKET_Grip", mace, (2, 0, 0.5))
cube("Stud", col("details", mace), (2, 1, 1))
cutter = cube("Cutter", mace, (2, 0, 0), size=0.3)
handle.modifiers.new("bool", 'BOOLEAN').object = cutter
hidden_render = cube("NotForExport", mace, (9, 9, 9))
hidden_render.hide_render = True
src = col("bolt_src")
cube("Bolt", src, (0, 0, 0), size=0.2)
vl.layer_collection.children["bolt_src"].exclude = True
inst = empty("bolt_inst", mace, (2, 0, 3))
inst.instance_type = 'COLLECTION'
inst.instance_collection = src
# GN host: instances an icosphere on each of its 8 verts
g = cube("GNHost", mace, (2, 0, 4), size=0.5)
tree = bpy.data.node_groups.new("inst", 'GeometryNodeTree')
tree.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
ni, no = tree.nodes.new("NodeGroupInput"), tree.nodes.new("NodeGroupOutput")
iop = tree.nodes.new("GeometryNodeInstanceOnPoints")
ico = tree.nodes.new("GeometryNodeMeshIcoSphere")
j = tree.nodes.new("GeometryNodeJoinGeometry")
tree.links.new(ni.outputs[0], iop.inputs["Points"])
tree.links.new(ico.outputs["Mesh"], iop.inputs["Instance"])
tree.links.new(ni.outputs[0], j.inputs[0])
tree.links.new(iop.outputs[0], j.inputs[0])
tree.links.new(j.outputs[0], no.inputs[0])
g.modifiers.new("GN", 'NODES').node_group = tree

# --- plain collection
props = col("Props")
crate = cube("SM_Crate", props, (5, 5, 0))
cube("UCX_SM_Crate_01", props, (5, 5, 0))
empty("SOCKET_Top", props, (0, 0, 0.5), parent=crate)
cube("BadName", props, (6, 5, 0))
cube("SM_Dup", props, (7, 5, 0))
cube("d", col("&SM_Dup"))
col("&SM_Empty")
cube("ignored1", col("!boolean_cutters"))
cube("ignored2", col("*wip"))
cam_off = col("CamOff")
cam_off.hide_render = True
cube("SM_CamOffChild", cam_off)

# --- bake
cube("hi", col("&Mace_high"))
cube("Mace_low", col("Bake"), (0, 3, 0))

# ---- gather
units = core.gather_units(bpy.context)
by = {u.name: u for u in units}
print("UNITS:", [(u.name, u.errors, u.warnings) for u in units])
m = by.get("SM_WEAP_Mace_E1_Main")
check(m is not None, "mace unit found")
check(sorted(o.name for o in m.objects) == sorted(["Handle", "Head", "Stud", "bolt_inst", "GNHost"]),
      f"mace merge list {[o.name for o in m.objects]}")
check([o.name for o in m.unmerged] == ["Spike!"], "! object separate")
check(m.origin and m.origin.name == "origin" and [s.name for s in m.sockets] == ["SOCKET_Grip"], "origin + socket")
check(cutter not in m.all_objects and hidden_render not in m.all_objects, "cutter + camera-off skipped")
check(m.needs_material, "mace flagged for material")
crate_u = by["SM_Crate"]
check([c.name for c in crate_u.collision] == ["UCX_SM_Crate_01"] and [s.name for s in crate_u.sockets] == ["SOCKET_Top"],
      "plain crate collision + socket")
check(any("start" in w for w in by["BadName"].warnings), "BadName prefix warning")
dups = [u for u in units if u.name == "SM_Dup"]
check(len(dups) == 2 and sum(bool(u.errors) for u in dups) == 1, "duplicate name flagged once")
check(by.get("SM_Empty") is not None and by["SM_Empty"].errors, "empty & collection flagged")
check(not any(n in by for n in ("ignored1", "ignored2", "SM_CamOffChild", "Mace_low", "Mace_high")),
      "ignored/bake excluded from engine list")
bake_units = [u.name for u in core.gather_units(bpy.context, bake=True)]
check(sorted(bake_units) == ["Mace_high", "Mace_low"], f"bake list {bake_units}")

# ---- state before export
for o in bpy.context.selected_objects:
    o.select_set(False)
crate.select_set(True)
handle.select_set(True)
vl.objects.active = handle
bpy.ops.object.mode_set(mode='EDIT')


def snap():
    return (sorted(o.name for o in bpy.data.objects), sorted(c.name for c in bpy.data.collections),
            sorted(x.name for x in bpy.data.materials), sorted(x.name for x in bpy.data.meshes))


before = snap()
r = bpy.ops.jexport.export()
check(r == {'FINISHED'}, "export all finished")
check(handle.mode == 'EDIT' and vl.objects.active == handle, "edit mode + active restored")
bpy.ops.object.mode_set(mode='OBJECT')
check(set(bpy.context.selected_objects) == {crate, handle}, "selection restored")
check(snap() == before, "scene data unchanged after export")
res = core.last_result
print("RESULT", [os.path.basename(f) for f in res.files], res.errors)
check(sorted(os.path.basename(f) for f in res.files) ==
      sorted(["SM_WEAP_Mace_E1_Main.fbx", "SM_Crate.fbx", "BadName.fbx", "SM_Dup.fbx"]), "expected files")
check(len(res.errors) == 2, "two blocked units reported (dup + empty)")

bpy.ops.jexport.export(bake=True)
check(sorted(os.listdir(os.path.join(OUT, "bake"))) == ["Mace_high.fbx", "Mace_low.fbx"], "bake files")

# ---- single + selected
shutil.rmtree(OUT)
bpy.ops.jexport.export(unit_name="SM_Crate")
check(os.listdir(OUT) == ["SM_Crate.fbx"], "single unit export")
shutil.rmtree(OUT)
for o in bpy.context.selected_objects:
    o.select_set(False)
for lc in vl.layer_collection.children:
    if lc.collection == mace:
        vl.active_layer_collection = lc
bpy.ops.jexport.export(selected_only=True)
check(os.listdir(OUT) == ["SM_WEAP_Mace_E1_Main.fbx"], "selected via active collection")

# ---- inspect merged FBX in a separate scene
existing = set(bpy.data.objects)
check_scene = bpy.data.scenes.new("check")
with bpy.context.temp_override(scene=check_scene, view_layer=check_scene.view_layers[0]):
    bpy.ops.import_scene.fbx(filepath=os.path.join(OUT, "SM_WEAP_Mace_E1_Main.fbx"))
imp = {o.name: o for o in set(bpy.data.objects) - existing}
print("IMPORTED", {n: (o.type, len(o.data.vertices) if o.type == 'MESH' else None,
                       [mm.name for mm in o.data.materials] if o.type == 'MESH' else None,
                       o.parent.name if o.parent else None) for n, o in imp.items()})
main = imp.get("SM_WEAP_Mace_E1_Main")
print("UV CHANNELS", [uv.name for uv in main.data.uv_layers] if main else None)
check(main is not None and [uv.name for uv in main.data.uv_layers] == ["UV_Handle"], "single UV channel, cutter UV dropped")
nverts = len(main.data.vertices) if main else 0
# handle(bevel+bool) + head + stud + bolt instance + GN host + 8 icospheres(12 verts)
check(nverts > 8 + 8 + 8 + 8 + 8 * 12 + 24, f"bevel+boolean+instances merged ({nverts} verts)")
mats = [mm.name for mm in main.data.materials] if main else []
check("MI_WEAP_Mace_E1" in mats and any(x.startswith("M_Metal") for x in mats), f"materials kept + generated {mats}")
check("Spike" in imp and "UCX_SM_WEAP_Mace_E1_Main_01" in imp, "separate + collision objects")
sock = next((o for n, o in imp.items() if n.startswith("SOCKET_Grip")), None)
check(sock is not None and sock.parent == main and abs(sock.matrix_world.translation.z - 0.5) < 1e-3,
      "socket parented, at pivot-relative 0.5")
check(not any("Cutter" in n or "NotForExport" in n for n in imp), "no cutter in fbx")

# ---- operators that edit the scene
for o in bpy.context.selected_objects:
    o.select_set(False)
a = cube("PartA", props)
b = cube("PartB", props, (1, 0, 0))
a.select_set(True)
b.select_set(True)
vl.objects.active = a
sc.cursor.location = (0, 0, 1)
bpy.ops.jexport.new_export_mesh(name="SM_New_Thing", pivot='CURSOR')
newc = bpy.data.collections.get("&SM_New_Thing")
new_org = [o for o in newc.objects if core.is_origin(o)] if newc else []
check(newc is not None and {o.name for o in newc.objects if not core.is_origin(o)} == {"PartA", "PartB"}
      and len(new_org) == 1 and tuple(new_org[0].location) == (0, 0, 1)
      and newc.name in props.children, "new export mesh created next to objects with origin at cursor")
bpy.ops.jexport.tag_collection(tag='IGNORE')
check(newc.name == "*SM_New_Thing", "tag ignore")
bpy.ops.jexport.tag_collection(tag='MERGE')
check(newc.name == "&SM_New_Thing", "tag merge")
bpy.ops.jexport.assign_materials()
check(handle.material_slots and handle.material_slots[0].material.name == "MI_WEAP_Mace_E1", "assign missing materials")

# ---- material naming
st = sc.jexport
for mesh, want in [
    ("SM_WEAP_ST_TW_Mace_E2_Main", "MI_WEAP_ST_TW_Mace_E2"),
    ("SM_WEAP_ST_TW_Mace_E2_Dmg", "MI_WEAP_ST_TW_Mace_E2_Dmg"),
    ("SM_WEAP_ST_TW_Mace_E2_Bkn", "MI_WEAP_ST_TW_Mace_E2_Dmg"),
    ("SM_WEAP_ST_TW_Mace_E2_Bkn1", "MI_WEAP_ST_TW_Mace_E2_Dmg"),
    ("SM_WEAP_ST_TW_Mace_E2_bkn12", "MI_WEAP_ST_TW_Mace_E2_Dmg"),
    ("SM_WEAP_ST_TW_Mace_E2_Bknob", "MI_WEAP_ST_TW_Mace_E2"),
    ("SM_Rock", "MI_Rock"),
]:
    got = core.material_name_for(mesh, st)
    check(got == want, f"material {mesh} -> {got}")
cube("p", col("&SM_WEAP_X_E1_Bkn1"))
bpy.ops.jexport.export(unit_name="SM_WEAP_X_E1_Bkn1")
existing = set(bpy.data.objects)
with bpy.context.temp_override(scene=check_scene, view_layer=check_scene.view_layers[0]):
    bpy.ops.import_scene.fbx(filepath=os.path.join(OUT, "SM_WEAP_X_E1_Bkn1.fbx"))
got = [mm.name for o in set(bpy.data.objects) - existing for mm in o.data.materials]
check(got == ["MI_WEAP_X_E1_Dmg"], f"damaged fbx material {got}")

# ---- outliner right-click actions (selected_ids is what the outliner provides)
check(hasattr(bpy.types, "JEXPORT_MT_collection") and hasattr(bpy.types, "OUTLINER_MT_collection"), "outliner menu registered")
axe = col("&Axe")
cube("blade", axe, (10, 0, 2))
cube("shaft", axe, (10, 0, 0))
cube("Axe_low", axe, (10, 0, 0))  # stays inside the merge, not a bake unit on its own
loose = col("Loose")
rock = cube("Rock", loose, (20, 0, 0))
cube("SM_Tree", loose, (22, 0, 0))
cube("Sword_high", col("Sword_high"), (30, 0, 0))


def outliner(*cols):
    return bpy.context.temp_override(selected_ids=list(cols))


with outliner(axe, loose):
    bpy.ops.jexport.tag_collection(tag='IGNORE')
check(axe.name == "*Axe" and loose.name == "*Loose", "tag two selected collections")
with outliner(axe, loose):
    bpy.ops.jexport.tag_collection(tag='NONE')
with outliner(axe):
    bpy.ops.jexport.tag_collection(tag='MERGE')
check(axe.name == "&Axe" and loose.name == "Loose", "plain + merge tags")

with outliner(loose):
    check(not bpy.ops.jexport.set_pivot.poll(), "pivot disabled on plain collection")
with outliner(axe):
    bpy.ops.jexport.set_pivot(location='BOTTOM')
org = next((o for o in axe.objects if core.is_origin(o)), None)
check(org is not None and tuple(round(v, 3) for v in org.location) == (10, 0, -0.5), f"pivot bottom centre {org and tuple(org.location)}")
sc.cursor.location = (10, 0, 1)
with outliner(axe):
    bpy.ops.jexport.set_pivot(location='CURSOR')
check(len([o for o in axe.objects if core.is_origin(o)]) == 1 and org.location.z == 1, "pivot moved, not duplicated")
with outliner(axe):
    bpy.ops.jexport.add_socket(name="Grip")
check("SOCKET_Grip" in axe.objects or any(o.name.startswith("SOCKET_Grip") for o in axe.objects), "socket added to & collection")
for o in bpy.context.selected_objects:
    o.select_set(False)
vl.objects.active = rock
with outliner(loose):
    bpy.ops.jexport.add_socket(name="SOCKET_Top")
sock = vl.objects.active
check(sock.name.startswith("SOCKET_Top") and sock.parent == rock and sock.select_get(), "socket parented to active mesh in plain collection")

with outliner(axe, loose):
    bpy.ops.jexport.add_prefix()
check(axe.name == "&SM_Axe" and rock.name == "SM_Rock" and "SM_Tree" in bpy.data.objects, f"prefix added {axe.name} {rock.name}")

shutil.rmtree(OUT, ignore_errors=True)
with outliner(axe):
    bpy.ops.jexport.export_collection()
check(os.listdir(OUT) == ["SM_Axe.fbx"], f"export collection: {os.listdir(OUT)}")
shutil.rmtree(OUT, ignore_errors=True)
with outliner(loose, bpy.data.collections["Sword_high"]):
    bpy.ops.jexport.export_collection()
files = sorted(os.path.relpath(os.path.join(r, f), OUT) for r, d, fs in os.walk(OUT) for f in fs)
check(files == ["SM_Rock.fbx", "SM_Tree.fbx", os.path.join("bake", "Sword_high.fbx")], f"export plain + bake collection: {files}")

with outliner(loose):
    bpy.ops.jexport.assign_materials(selected_collections=True)
check(rock.material_slots and rock.material_slots[0].material.name == "MI_Rock", "assign materials on collection")
check(not bpy.data.objects["blade"].material_slots, "other collections untouched by collection material assign")

# ---- FBX presets
user_presets = core.fbx_presets()
print("USER PRESETS", list(user_presets))
if "Selected_Triangulated" in user_presets:
    v = core.read_preset(user_presets["Selected_Triangulated"])
    check("use_selection" not in v and "object_types" not in v and v.get("use_triangles") is True,
          "user preset read, selection/object types left to JExport")

preset_dir = tempfile.mkdtemp()
fake = os.path.join(preset_dir, "Tri_Test.py")
with open(fake, "w", encoding="utf-8") as f:
    f.write("import bpy\nop = bpy.context.active_operator\n\n"
            "op.use_selection = True\nop.use_triangles = True\nop.mesh_smooth_type = 'FACE'\n"
            "op.removed_in_old_blender = 5\nop.global_scale = 1.0\n"
            "open(r'" + os.path.join(preset_dir, "PWNED") + "', 'w')\n")
real_presets = core.fbx_presets
core.fbx_presets = lambda: {**real_presets(), "Tri_Test": fake}
sc.jexport.fbx_preset = "Tri_Test"
v = core.fbx_settings(sc.jexport)
check(v == {"use_triangles": True, "mesh_smooth_type": 'FACE', "global_scale": 1.0}, f"preset filtered {v}")
check(not os.path.exists(os.path.join(preset_dir, "PWNED")), "preset file not executed")
shutil.rmtree(OUT, ignore_errors=True)
with outliner(axe):
    bpy.ops.jexport.export_collection()
existing = set(bpy.data.objects)
with bpy.context.temp_override(scene=check_scene, view_layer=check_scene.view_layers[0]):
    bpy.ops.import_scene.fbx(filepath=os.path.join(OUT, "SM_Axe.fbx"))
axe_imp = next(o for o in set(bpy.data.objects) - existing if o.name.startswith("SM_Axe"))
check(all(len(p.vertices) == 3 for p in axe_imp.data.polygons), "preset applied: mesh triangulated")
sc.jexport.fbx_preset = "Does_Not_Exist"
shutil.rmtree(OUT, ignore_errors=True)
try:
    bpy.ops.jexport.export()
    raised = ""
except RuntimeError as e:
    raised = str(e)
check("not found" in raised and not os.path.exists(OUT), "missing preset stops export with an error")
sc.jexport.fbx_preset = ""
core.fbx_presets = real_presets

# ---- a curve whose Geometry Nodes output a mesh is exported once, not twice
from mathutils import Matrix
wire_col = col("&SM_Wire")
cu = bpy.data.curves.new("wire", 'CURVE')
cu.dimensions = '3D'
sp = cu.splines.new('POLY')
sp.points.add(3)
for i, pt in enumerate(sp.points):
    pt.co = (i, 0, 0, 1)
wire = bpy.data.objects.new("wire", cu)
wire_col.objects.link(wire)
ng = bpy.data.node_groups.new("WireTube", 'GeometryNodeTree')
ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
n_in, n_out = ng.nodes.new("NodeGroupInput"), ng.nodes.new("NodeGroupOutput")
n_mesh, n_prof = ng.nodes.new("GeometryNodeCurveToMesh"), ng.nodes.new("GeometryNodeCurvePrimitiveCircle")
n_prof.inputs["Radius"].default_value = 0.1
ng.links.new(n_in.outputs[0], n_mesh.inputs["Curve"])
ng.links.new(n_prof.outputs["Curve"], n_mesh.inputs["Profile Curve"])
ng.links.new(n_mesh.outputs["Mesh"], n_out.inputs[0])
wire.modifiers.new("Tube", 'NODES').node_group = ng
vl.update()
dg = bpy.context.evaluated_depsgraph_get()
once = bpy.data.meshes.new_from_object(wire.evaluated_get(dg), depsgraph=dg)
expected = len(once.polygons)
bpy.data.meshes.remove(once)
temp = core.TempScene(bpy.context)
try:
    got = sum(len(m.polygons) for m in core._geometry_meshes(temp, [wire], dg, Matrix()))
finally:
    temp.cleanup()
check(expected > 0 and got == expected, f"geometry nodes curve exported once: {got} faces, expected {expected}")

# ---- UV channel names come from a part that has UVs, even when the first part has none
uv_col = col("&SM_UVMix")
bare = bpy.data.meshes.new("bare")
bare.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
uv_col.objects.link(bpy.data.objects.new("a_bare", bare))
mapped = bpy.data.meshes.new("mapped")
mapped.from_pydata([(2, 0, 0), (3, 0, 0), (2, 1, 0)], [], [(0, 1, 2)])
mapped.uv_layers.new(name="UVMap")
uv_col.objects.link(bpy.data.objects.new("b_mapped", mapped))
vl.update()
unit = next(u for u in core.gather_units(bpy.context) if u.name == "SM_UVMix")
temp = core.TempScene(bpy.context)
try:
    main = core.build_unit(temp, unit, sc.jexport, bpy.context.evaluated_depsgraph_get())
    uv_names = [uv.name for uv in main.data.uv_layers]
finally:
    temp.cleanup()
check(uv_names == ["UVMap"], f"merged UV channel keeps its name: {uv_names}")

# ---- Only & Collections leaves loose objects out of the list
sc.jexport.merge_only = False
loose = [u.name for u in core.gather_units(bpy.context) if not u.merge]
sc.jexport.merge_only = True
only = core.gather_units(bpy.context)
sc.jexport.merge_only = False
check(loose and only and all(u.merge for u in only), f"merge-only lists {len(only)} merge units, hides {len(loose)} loose")

# ---- list tooltip carries the details that are no longer drawn as extra lines
from types import SimpleNamespace
tip_col = col("&SM_Tip_E1_Bkn1")
cube("t1", tip_col)
cube("t2", tip_col, (1, 0, 0))
tip = JExport.operators.JEXPORT_OT_select_unit.description(
    bpy.context, SimpleNamespace(unit_name="SM_Tip_E1_Bkn1", bake=False))
print("TOOLTIP:\n" + tip)
check("2 merged" in tip and "new material: MI_Tip_E1_Dmg" in tip and "SM_Tip_E1_Bkn1.fbx" in tip,
      "tooltip has parts, material and path")

# ---- every icon used in ui.py exists in this Blender
valid = {i.identifier for i in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items}
ui_src = open(os.path.join(REPO, "ui.py"), encoding="utf-8").read()
used = set(re.findall(r"icon='([A-Z0-9_]+)'", ui_src))
used |= set(re.findall(r"\('[A-Z]+', '([A-Z0-9_]+)'\)", ui_src))  # (location, icon) pairs
check(used and not used - valid, f"ui icons exist {sorted(used - valid)}")

JExport.unregister()
print("\nSUMMARY:", "ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
