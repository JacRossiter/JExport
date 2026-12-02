"""Export logic. Everything is built from temporary copies, so the user's scene is never modified."""

import ast
import os
import re
import time
from dataclasses import dataclass, field

import bpy
from mathutils import Matrix, Vector

MERGE_TAG = "&"
IGNORE_TAG = "*"
NO_MERGE_TAG = "!"
COLLISION_PREFIXES = ("UCX_", "UBX_", "USP_", "UCP_")
SOCKET_PREFIX = "SOCKET_"
GEOMETRY_TYPES = {'MESH', 'CURVE', 'SURFACE', 'META', 'FONT'}
TEMP_PREFIX = "JEX_TEMP_"

_bake_re = re.compile(r"(^|_)(high|low|hi|lo)($|_)", re.IGNORECASE)
_bad_path_chars = re.compile(r'[<>:"/\\|?*]')
_dup_suffix_re = re.compile(r"\.\d{3}$")


@dataclass
class ExportUnit:
    """One FBX file: a & collection merged into one mesh, or a single loose object."""
    name: str
    source: object  # the & collection, or the object for single exports
    merge: bool
    is_bake: bool
    folder: str = ""
    objects: list = field(default_factory=list)
    unmerged: list = field(default_factory=list)
    collision: list = field(default_factory=list)
    sockets: list = field(default_factory=list)
    origin: object = None
    errors: list = field(default_factory=list)    # unit is skipped
    warnings: list = field(default_factory=list)  # unit is exported anyway
    needs_material: bool = False

    @property
    def all_objects(self):
        extra = [self.origin] if self.origin else []
        return self.objects + self.unmerged + self.collision + self.sockets + extra


@dataclass
class ExportResult:
    time: str
    files: list
    errors: list


last_result = None  # shown in the panel after each export


# ---------------------------------------------------------------------------
# Naming
# ---------------------------------------------------------------------------

def clean_name(name):
    return name.replace(MERGE_TAG, "").strip()


def strip_tags(name):
    return re.sub(r"[&*]", "", name).lstrip(NO_MERGE_TAG).strip()


def is_merge_collection(col):
    return MERGE_TAG in col.name


def is_ignored_collection(col):
    # '!' on a collection reads naturally as "not this", so treat it like '*'
    return IGNORE_TAG in col.name or col.name.startswith(NO_MERGE_TAG)


def is_bake_name(name):
    return bool(_bake_re.search(name))


def is_collision(obj):
    return obj.name.upper().startswith(COLLISION_PREFIXES)


def is_socket(obj):
    return obj.type == 'EMPTY' and obj.name.upper().startswith(SOCKET_PREFIX)


def is_origin(obj):
    return obj.type == 'EMPTY' and "origin" in obj.name.lower()


def is_instancer(obj):
    return obj.type == 'EMPTY' and obj.instance_type == 'COLLECTION' and obj.instance_collection is not None


def is_geometry(obj):
    return obj.type in GEOMETRY_TYPES or is_instancer(obj)


def _is_damaged(part, settings):
    for token in settings.damaged_parts.split(","):
        token = token.strip().strip("_")
        if token and re.fullmatch(re.escape(token) + r"\d*", part, re.IGNORECASE):
            return True
    return False


def material_name_for(mesh_name, settings):
    """SM_X_E1_Main -> MI_X_E1, and damaged variants SM_X_E1_Bkn1 -> MI_X_E1_Dmg."""
    base = mesh_name
    if settings.mesh_prefix and base.startswith(settings.mesh_prefix):
        base = base[len(settings.mesh_prefix):]
    parts = base.split("_")
    dropped = []
    if settings.strip_segments and len(parts) > settings.strip_segments:
        dropped = parts[-settings.strip_segments:]
        parts = parts[:-settings.strip_segments]
    name = settings.material_prefix + "_".join(parts)
    if any(_is_damaged(p, settings) for p in dropped):
        name += settings.damaged_suffix
    return name


def _safe(name):
    return _bad_path_chars.sub("_", name)


def _missing_material(obj):
    if obj.type not in GEOMETRY_TYPES:
        return False
    return not obj.material_slots or any(s.material is None for s in obj.material_slots)


# ---------------------------------------------------------------------------
# Gathering
# ---------------------------------------------------------------------------

def boolean_cutters():
    """Objects used as Boolean operands. They shape other meshes and are never exported."""
    cutters = set()
    for o in bpy.data.objects:
        for m in o.modifiers:
            if m.type != 'BOOLEAN':
                continue
            if m.operand_type == 'OBJECT' and m.object:
                cutters.add(m.object)
            elif m.operand_type == 'COLLECTION' and m.collection:
                cutters.update(m.collection.all_objects)
    return cutters


def _child_ok(layer_col):
    col = layer_col.collection
    return not (layer_col.exclude or col.hide_viewport or col.hide_render or is_ignored_collection(col))


class _Gather:
    def __init__(self):
        self.cutters = boolean_cutters()
        self.units = []

    def usable(self, obj):
        return not obj.hide_render and obj not in self.cutters

    def collect(self, layer_col, out):
        for o in layer_col.collection.objects:
            if o not in out and self.usable(o):
                out.append(o)
        for child in layer_col.children:
            if _child_ok(child):
                self.collect(child, out)
        return out

    def merge_unit(self, layer_col, in_bake, folder):
        col = layer_col.collection
        unit = ExportUnit(clean_name(col.name), col, True, in_bake, folder)
        for o in self.collect(layer_col, []):
            if is_socket(o):
                unit.sockets.append(o)
            elif is_origin(o):
                unit.origin = unit.origin or o
            elif not is_geometry(o):
                continue
            elif is_collision(o):
                unit.collision.append(o)
            elif NO_MERGE_TAG in o.name:
                unit.unmerged.append(o)
            else:
                unit.objects.append(o)
        if not unit.objects:
            unit.errors.append("No meshes inside to merge")
        return unit

    def walk(self, layer_col, in_bake=False, parent_folder="", is_root=True):
        col = layer_col.collection
        in_bake = in_bake or is_bake_name(col.name)
        folder = parent_folder if is_root else os.path.join(parent_folder, _safe(col.name))

        if not is_root and is_merge_collection(col):
            self.units.append(self.merge_unit(layer_col, in_bake, parent_folder))
            return

        # Plain collection: each object is its own FBX.
        objs = [o for o in col.objects if self.usable(o)]
        for o in objs:
            if not is_geometry(o) or is_collision(o):
                continue
            unit = ExportUnit(o.name, o, False, in_bake or is_bake_name(o.name), folder, objects=[o])
            # Unreal convention: UCX_<MeshName>_01 belongs to <MeshName>
            unit.collision = [c for c in objs if is_collision(c) and c.name[4:].startswith(o.name)]
            unit.sockets = [s for s in o.children if is_socket(s) and self.usable(s)]
            self.units.append(unit)

        for child in layer_col.children:
            if _child_ok(child):
                self.walk(child, in_bake, folder, False)


def _validate(units, settings):
    seen = set()
    for u in units:
        key = ((u.folder if settings.collection_folders else ""), u.name.lower())
        if key in seen:
            u.errors.append("Another export already uses this name")
        seen.add(key)
        if settings.mesh_prefix and not u.is_bake and not u.name.startswith(settings.mesh_prefix):
            u.warnings.append(f"Name doesn't start with {settings.mesh_prefix}")
        if _dup_suffix_re.search(u.name):
            u.warnings.append("Name ends in a Blender duplicate number (.001)")
        if _bad_path_chars.search(u.name):
            u.warnings.append("Name has characters that aren't allowed in file names")
        if " " in u.name:
            u.warnings.append("Name contains spaces")
        if settings.auto_material and not u.is_bake:
            u.needs_material = any(_missing_material(o) for o in u.objects + u.unmerged)


def gather_units(context, bake=False, selected_only=False, name=None, within=None):
    """Export units in the scene. bake=None returns engine and bake units together.
    `within` limits the result to units that use any of those objects."""
    g = _Gather()
    g.walk(context.view_layer.layer_collection)
    units = []
    for b in ((False, True) if bake is None else (bake,)):
        group = [u for u in g.units if u.is_bake == b]
        _validate(group, context.scene.jexport)
        units += group

    if context.scene.jexport.merge_only:
        units = [u for u in units if u.merge]

    if name is not None:
        units = [u for u in units if u.name == name]

    if selected_only:
        picked = set(context.selected_objects)
        if not picked:
            # Nothing selected in the viewport: use the collection that's active in the outliner
            active = context.view_layer.active_layer_collection
            if active != context.view_layer.layer_collection:
                picked = set(active.collection.all_objects)
        units = [u for u in units if not picked.isdisjoint(u.all_objects)]

    if within is not None:
        units = [u for u in units if not within.isdisjoint(u.all_objects)]
    return units


def unit_details(unit, settings):
    """Lines describing a unit, as (text, is_problem)."""
    parts = []
    if unit.merge:
        parts.append(f"{len(unit.objects)} merged")
    if unit.unmerged:
        parts.append(f"{len(unit.unmerged)} separate")
    if unit.origin:
        parts.append("pivot: " + unit.origin.name)
    if unit.collision:
        parts.append(f"{len(unit.collision)} collision")
    if unit.sockets:
        parts.append(f"{len(unit.sockets)} socket")
    lines = [("  ·  ".join(parts), False)] if parts else []
    if unit.needs_material:
        lines.append(("new material: " + material_name_for(unit.name, settings), False))
    lines += [(msg, True) for msg in unit.errors + unit.warnings]
    return lines


def unit_for_object(units, obj):
    return next((u for u in units if obj in u.all_objects), None)


# ---------------------------------------------------------------------------
# Building temporary export objects
# ---------------------------------------------------------------------------

class TempScene:
    """Holds every temporary datablock so cleanup always runs, even after an error."""

    def __init__(self, context):
        self.collection = bpy.data.collections.new(TEMP_PREFIX + "EXPORT")
        context.scene.collection.children.link(self.collection)
        self.objects = []
        self.meshes = []
        self.new_materials = []
        self.renamed = []  # (object, original_name)

    def claim_name(self, name):
        """Move any existing object off `name` so a temp object can take it exactly."""
        existing = bpy.data.objects.get(name)
        if existing and existing not in self.objects:
            self.renamed.append((existing, name))
            existing.name = TEMP_PREFIX + name

    def new_object(self, name, data=None):
        self.claim_name(name)
        obj = bpy.data.objects.new(name, data)
        self.collection.objects.link(obj)
        self.objects.append(obj)
        return obj

    def clear_objects(self):
        for o in self.objects:
            bpy.data.objects.remove(o, do_unlink=True)
        for m in self.meshes:
            if m.users == 0:
                bpy.data.meshes.remove(m)
        self.objects.clear()
        self.meshes.clear()
        for obj, name in reversed(self.renamed):
            obj.name = name
        self.renamed.clear()

    def cleanup(self):
        self.clear_objects()
        bpy.data.collections.remove(self.collection)
        for mat in self.new_materials:
            if mat.users == 0:
                bpy.data.materials.remove(mat)


def _to_mesh(temp, evaluated, depsgraph, matrix, uv_names=None):
    """Mesh copy of an evaluated object (modifiers applied), baked into `matrix` space."""
    mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
    temp.meshes.append(mesh)
    # Drop UV maps a modifier pulled in (a Boolean adds the cutter's), which would shift the real UV channels
    if uv_names:
        for uv in list(mesh.uv_layers):
            if uv.name not in uv_names:
                mesh.uv_layers.remove(uv)
    # Respect object-linked material slots
    for i, slot in enumerate(evaluated.material_slots):
        if i < len(mesh.materials):
            mesh.materials[i] = slot.material
    mesh.transform(matrix)
    if matrix.determinant() < 0:
        mesh.flip_normals()
    return mesh


def _geometry_meshes(temp, objs, depsgraph, to_local):
    """Meshes for `objs`, including collection instances and Geometry Nodes instances."""
    meshes = [_to_mesh(temp, o.evaluated_get(depsgraph), depsgraph, to_local @ o.matrix_world,
                       [uv.name for uv in o.data.uv_layers] if o.type == 'MESH' else None)
              for o in objs if o.type in GEOMETRY_TYPES]
    hosts = set(objs)
    for inst in depsgraph.object_instances:
        if not inst.is_instance or inst.parent is None or inst.parent.original not in hosts:
            continue
        # A curve whose Geometry Nodes output a mesh is listed as an instance of itself. That mesh
        # is already in the object's own evaluated copy above, so adding it again doubles it.
        if inst.object.original == inst.parent.original and inst.parent.original.type != 'MESH':
            continue
        if inst.object.type in GEOMETRY_TYPES:
            meshes.append(_to_mesh(temp, inst.object, depsgraph, to_local @ inst.matrix_world))
    return [m for m in meshes if len(m.vertices)]


def _match_uv_names(meshes):
    """Name UV channels by index so join() lines them up instead of adding extra channels."""
    # Take the names from the part with the most UV channels (the first part may have none),
    # and put that part first, because join() keeps the first object's channels
    lead = max(range(len(meshes)), key=lambda i: len(meshes[i].uv_layers))
    meshes.insert(0, meshes.pop(lead))
    names = [uv.name for uv in meshes[0].uv_layers]
    for mesh in meshes[1:]:
        for uv in mesh.uv_layers:
            uv.name = TEMP_PREFIX + uv.name
        for i, uv in enumerate(mesh.uv_layers):
            uv.name = names[i] if i < len(names) else f"UVMap.{i:03d}"


def _join(temp, name, meshes, placement):
    if len(meshes) > 1:
        _match_uv_names(meshes)
        parts = [temp.new_object(f"{TEMP_PREFIX}part{i}", m) for i, m in enumerate(meshes)]
        with bpy.context.temp_override(active_object=parts[0], object=parts[0],
                                       selected_objects=parts, selected_editable_objects=parts):
            bpy.ops.object.join()
        for p in parts[1:]:
            temp.objects.remove(p)
        obj = parts[0]
        temp.claim_name(name)
        obj.name = name
    else:
        obj = temp.new_object(name, meshes[0])
    obj.data.name = name
    obj.matrix_world = placement
    return obj


def _fill_materials(temp, mesh, unit_name, settings):
    name = material_name_for(unit_name, settings)
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        temp.new_materials.append(mat)
    if len(mesh.materials) == 0:
        mesh.materials.append(mat)
        return
    for i, m in enumerate(mesh.materials):
        if m is None:
            mesh.materials[i] = mat


def build_unit(temp, unit, settings, depsgraph):
    pivot = Vector((0, 0, 0))
    if unit.origin:
        pivot = unit.origin.matrix_world.translation.copy()
    elif not unit.merge:
        pivot = unit.objects[0].matrix_world.translation.copy()
    to_local = Matrix.Translation(-pivot)
    placement = Matrix() if settings.centre else Matrix.Translation(pivot)
    materials = settings.auto_material and not unit.is_bake

    meshes = _geometry_meshes(temp, unit.objects, depsgraph, to_local)
    if not meshes:
        raise RuntimeError("no geometry after modifiers")
    main = _join(temp, unit.name, meshes, placement)
    if materials:
        _fill_materials(temp, main.data, unit.name, settings)

    for o in unit.unmerged:
        meshes = _geometry_meshes(temp, [o], depsgraph, to_local)
        if meshes:
            extra = _join(temp, o.name.replace(NO_MERGE_TAG, ""), meshes, placement)
            if materials:
                _fill_materials(temp, extra.data, unit.name, settings)

    for i, c in enumerate(unit.collision, start=1):
        meshes = _geometry_meshes(temp, [c], depsgraph, to_local)
        if meshes:
            col_obj = _join(temp, f"{c.name[:4].upper()}{unit.name}_{i:02d}", meshes, placement)
            col_obj.data.materials.clear()

    # Unreal reads SOCKET_ empties parented to the mesh as static mesh sockets
    for s in unit.sockets:
        sock = temp.new_object(s.name)
        sock.parent = main
        sock.matrix_world = placement @ to_local @ s.matrix_world
    return main


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def output_dir(settings, bake):
    folder = (settings.bake_dir if bake else settings.export_dir) or "//"
    if folder.startswith("//") and not bpy.data.filepath:
        raise RuntimeError("Save the .blend first, or set an absolute export folder")
    return os.path.normpath(bpy.path.abspath(folder))


def unit_path(folder, unit, settings):
    sub = unit.folder if settings.collection_folders else ""
    return os.path.join(folder, sub, _safe(unit.name) + ".fbx")


# Used when no preset is chosen: static meshes for Unreal
DEFAULT_FBX = {
    "global_scale": 1.0,
    "apply_unit_scale": True,
    "apply_scale_options": 'FBX_SCALE_NONE',
    "bake_space_transform": False,
    "mesh_smooth_type": 'FACE',
    "use_triangles": False,
    "use_tspace": False,
    "use_custom_props": False,
    "add_leaf_bones": False,
    "bake_anim": False,
    "path_mode": 'STRIP',
    "embed_textures": False,
    "axis_forward": '-Z',
    "axis_up": 'Y',
}

# JExport decides what goes into each file, so presets can't change these
_PRESET_IGNORED = {"filepath", "check_existing", "filter_glob", "collection", "use_selection", "use_visible",
                   "use_active_collection", "batch_mode", "use_batch_own_dir", "object_types", "ui_tab"}
PRESET_SUBDIR = "operator/export_scene.fbx/"


def fbx_presets():
    """{file name: path} of the FBX export presets saved in Blender."""
    found = {}
    for folder in bpy.utils.preset_paths(PRESET_SUBDIR):
        if not os.path.isdir(folder):
            continue
        for f in sorted(os.listdir(folder)):
            if f.endswith(".py"):
                found[f[:-3]] = os.path.join(folder, f)
    return found


def read_preset(path):
    """The op.<setting> = <value> lines of a preset, read as data (the file is never executed)."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    valid = {p.identifier for p in bpy.ops.export_scene.fbx.get_rna_type().properties}
    values = {}
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
            continue
        target = node.targets[0]
        if not (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "op"):
            continue
        if target.attr in valid and target.attr not in _PRESET_IGNORED:
            try:
                values[target.attr] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return values


def fbx_settings(settings):
    """Exporter settings: the chosen preset, or JExport's Unreal defaults."""
    if not settings.fbx_preset:
        return dict(DEFAULT_FBX)
    path = fbx_presets().get(settings.fbx_preset)
    if path is None:
        raise RuntimeError(f"FBX preset '{settings.fbx_preset}' not found. Pick another in Settings")
    return read_preset(path)


def write_fbx(path, collection, fbx_kwargs):
    bpy.ops.export_scene.fbx(
        **fbx_kwargs,
        filepath=path,
        check_existing=False,
        collection=collection.name,
        use_selection=False,
        use_visible=False,
        use_active_collection=False,
        batch_mode='OFF',
        object_types={'MESH', 'EMPTY'},
    )


class _PreserveState:
    """Put the user back in the mode, selection and active object they had before export."""

    def __init__(self, context):
        self.view_layer = context.view_layer
        self.active = context.view_layer.objects.active
        self.mode = self.active.mode if self.active else 'OBJECT'
        self.selected = list(context.selected_objects)

    def __enter__(self):
        if self.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        return self

    def __exit__(self, *exc):
        for o in self.selected:
            try:
                o.select_set(True)
            except (ReferenceError, RuntimeError):
                pass
        try:
            self.view_layer.objects.active = self.active
            if self.active and self.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode=self.mode)
        except (ReferenceError, RuntimeError):
            pass
        return False


def export(context, bake=False, selected_only=False, name=None, within=None):
    """Export matching units. Returns (exported_paths, errors)."""
    return export_units(context, gather_units(context, bake, selected_only, name, within))


def export_units(context, units):
    global last_result
    settings = context.scene.jexport
    folders = {b: output_dir(settings, b) for b in {u.is_bake for u in units}}
    fbx_kwargs = fbx_settings(settings)

    errors = [f"{u.name}: {u.errors[0]}" for u in units if u.errors]
    units = [u for u in units if not u.errors]
    exported = []

    if units:
        with _PreserveState(context):
            temp = TempScene(context)
            try:
                for unit in units:
                    try:
                        build_unit(temp, unit, settings, context.evaluated_depsgraph_get())
                        path = unit_path(folders[unit.is_bake], unit, settings)
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        write_fbx(path, temp.collection, fbx_kwargs)
                        exported.append(path)
                    except Exception as e:  # keep going with the other units
                        errors.append(f"{unit.name}: {e}")
                    finally:
                        temp.clear_objects()
            finally:
                temp.cleanup()

    last_result = ExportResult(time.strftime("%H:%M"), exported, errors)
    return exported, errors


# ---------------------------------------------------------------------------
# Scene helpers used by operators
# ---------------------------------------------------------------------------

def assign_missing_materials(context, within=None):
    """Give real scene objects their convention material where a slot is empty."""
    settings = context.scene.jexport
    count = 0
    for unit in gather_units(context, within=within):
        name = material_name_for(unit.name, settings)
        for o in unit.objects + unit.unmerged:
            if not _missing_material(o):
                continue
            mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
            if not o.material_slots:
                o.data.materials.append(mat)
                count += 1
            for slot in o.material_slots:
                if slot.material is None:
                    slot.material = mat
                    count += 1
    return count


def find_parent_collection(scene, col):
    for c in [scene.collection, *scene.collection.children_recursive]:
        if col.name in c.children:
            return c
    return scene.collection


def collection_for_new_unit(context, obj):
    """Where to put a new & collection: next to the object, but never inside another & collection."""
    scene = context.scene
    cols = [c for c in obj.users_collection if c == scene.collection or c in scene.collection.children_recursive]
    col = cols[0] if cols else scene.collection
    while col != scene.collection and is_merge_collection(col):
        col = find_parent_collection(scene, col)
    return col


def target_collections(context):
    """Collections selected in the outliner, or the active collection anywhere else."""
    ids = getattr(context, "selected_ids", None) or []
    cols = [i for i in ids if isinstance(i, bpy.types.Collection)]
    if not cols:
        lc = context.view_layer.active_layer_collection
        if lc != context.view_layer.layer_collection:
            cols = [lc.collection]
    return cols


def objects_in(cols):
    return set().union(*(c.all_objects for c in cols)) if cols else set()


def set_tag(col, tag):
    col.name = {'MERGE': MERGE_TAG, 'IGNORE': IGNORE_TAG, 'NONE': ""}[tag] + strip_tags(col.name)


def add_prefix(name, prefix):
    """Insert `prefix` after any leading tags: &Mace -> &SM_Mace."""
    tags = re.match(r"^[&*!]*", name).group(0)
    rest = name[len(tags):]
    return name if rest.startswith(prefix) else tags + prefix + rest


def bounds_bottom_centre(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    if not pts:
        return Vector((0, 0, 0))
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z))


def set_pivot(context, col, mode):
    """Create or move the 'origin' empty of a & collection. 'CLEAR' removes it (world origin is used)."""
    origins = [o for o in col.all_objects if is_origin(o)]
    if mode == 'CLEAR':
        for o in origins:
            bpy.data.objects.remove(o)
        return None
    if mode == 'CURSOR':
        loc = context.scene.cursor.location.copy()
    elif mode == 'ACTIVE' and context.active_object:
        loc = context.active_object.matrix_world.translation.copy()
    else:
        geo = [o for o in col.all_objects if o.type in GEOMETRY_TYPES and not is_collision(o)]
        loc = bounds_bottom_centre(geo)
    origin = origins[0] if origins else None
    if origin is None:
        origin = bpy.data.objects.new("origin_" + strip_tags(col.name), None)
        origin.empty_display_type = 'ARROWS'
        origin.empty_display_size = 0.5
        col.objects.link(origin)
    origin.matrix_world = Matrix.Translation(loc)
    return origin
