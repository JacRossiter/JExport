import os

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty

from . import core


def _report_export(op, exported, errors, nothing):
    for err in errors:
        op.report({'WARNING'}, err)
    if not exported and not errors:
        op.report({'WARNING'}, nothing)
        return {'CANCELLED'}
    if exported:
        op.report({'INFO'}, f"Exported {len(exported)} FBX file(s)")
    return {'FINISHED'}


def _collections_poll(cls, context):
    if not core.target_collections(context):
        cls.poll_message_set("Select a collection in the outliner")
        return False
    return True


class JEXPORT_OT_export(bpy.types.Operator):
    bl_idname = "jexport.export"
    bl_label = "JExport"
    bl_description = "Export every & collection and loose object to FBX"
    bl_options = {'REGISTER'}

    bake: BoolProperty(name="Bake", default=False, options={'SKIP_SAVE'},
                       description="Export only _high / _low meshes to the bake folder")
    selected_only: BoolProperty(name="Selected Only", default=False, options={'SKIP_SAVE'},
                                description="Only export meshes that contain a selected object "
                                            "(or the active collection if nothing is selected)")
    unit_name: StringProperty(name="Mesh", default="", options={'SKIP_SAVE'},
                              description="Export only the mesh with this name")

    @classmethod
    def description(cls, context, props):
        if props.unit_name:
            return f"Export only {props.unit_name}"
        if props.bake:
            return "Export _high / _low meshes to the bake folder"
        if props.selected_only:
            return "Export meshes containing selected objects, or the active outliner collection if nothing is selected"
        return "Export every & collection and loose object to FBX"

    def execute(self, context):
        try:
            exported, errors = core.export(context, self.bake, self.selected_only, self.unit_name or None)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        what = "bake (_high/_low) meshes" if self.bake else "meshes"
        if self.selected_only:
            what += " with a selected object"
        return _report_export(self, exported, errors, f"No {what} to export")


class JEXPORT_OT_export_collection(bpy.types.Operator):
    bl_idname = "jexport.export_collection"
    bl_label = "Export Collection"
    bl_description = "Export the meshes in the selected collection(s), including _high / _low bake meshes"
    bl_options = {'REGISTER'}

    poll = classmethod(_collections_poll)

    def execute(self, context):
        cols = core.target_collections(context)
        try:
            exported, errors = core.export(context, bake=None, within=core.objects_in(cols))
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        names = ", ".join(c.name for c in cols)
        return _report_export(self, exported, errors, f"Nothing to export in {names}")


class JEXPORT_OT_select_unit(bpy.types.Operator):
    bl_idname = "jexport.select_unit"
    bl_label = "Select Mesh Parts"
    bl_description = "Select the objects that make up this export"
    bl_options = {'REGISTER', 'UNDO'}

    unit_name: StringProperty(options={'SKIP_SAVE'})
    bake: BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def description(cls, context, props):
        # The list shows one line per export; everything else is in this tooltip
        units = core.gather_units(context, props.bake, name=props.unit_name)
        if not units:
            return cls.bl_description
        settings = context.scene.jexport
        lines = [text for text, _ in core.unit_details(units[0], settings)]
        try:
            folder = core.output_dir(settings, props.bake)
            lines.append("To: " + core.unit_path(folder, units[0], settings))
        except RuntimeError:
            pass
        lines.append("Click to select its parts")
        return "\n".join(lines)

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        units = core.gather_units(context, self.bake, name=self.unit_name)
        if not units:
            return {'CANCELLED'}
        for o in context.selected_objects:
            o.select_set(False)
        objs = [o for o in units[0].all_objects if o.name in context.view_layer.objects]
        for o in objs:
            o.select_set(True)
        if objs:
            context.view_layer.objects.active = objs[0]
        return {'FINISHED'}


class JEXPORT_OT_new_export_mesh(bpy.types.Operator):
    bl_idname = "jexport.new_export_mesh"
    bl_label = "New Export Mesh"
    bl_description = "Move the selected objects into a new & collection that exports as one merged mesh"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Name", description="Mesh and FBX name, e.g. SM_WEAP_ST_TW_Mace_E1_Main")
    pivot: EnumProperty(
        name="Pivot",
        items=(
            ('WORLD', "World Origin", "Pivot at world zero"),
            ('BOTTOM', "Bottom Centre", "Add an origin empty at the bottom centre of the objects"),
            ('CURSOR', "3D Cursor", "Add an origin empty at the 3D cursor"),
            ('ACTIVE', "Active Object", "Add an origin empty at the active object's origin"),
        ),
        default='WORLD',
    )

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.selected_objects

    def invoke(self, context, event):
        prefix = context.scene.jexport.mesh_prefix
        source = context.active_object if context.active_object in context.selected_objects else context.selected_objects[0]
        self.name = core.add_prefix(core.strip_tags(source.name), prefix)
        return context.window_manager.invoke_props_dialog(self, width=360)

    def execute(self, context):
        name = core.strip_tags(self.name)
        if not name:
            self.report({'ERROR'}, "Enter a name")
            return {'CANCELLED'}
        objs = list(context.selected_objects)
        active = context.active_object if context.active_object in objs else objs[0]

        col = bpy.data.collections.new(core.MERGE_TAG + name)
        core.collection_for_new_unit(context, active).children.link(col)
        for o in objs:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            col.objects.link(o)
        if self.pivot != 'WORLD':
            core.set_pivot(context, col, self.pivot)

        # Make the new collection active in the outliner
        for lc in _layer_collections(context.view_layer.layer_collection):
            if lc.collection == col:
                context.view_layer.active_layer_collection = lc
                break
        self.report({'INFO'}, f"Created {col.name} with {len(objs)} object(s)")
        return {'FINISHED'}


class JEXPORT_OT_tag_collection(bpy.types.Operator):
    bl_idname = "jexport.tag_collection"
    bl_label = "Tag Collection"
    bl_description = "Set how the collection exports"
    bl_options = {'REGISTER', 'UNDO'}

    tag: EnumProperty(
        items=(
            ('MERGE', "Merge", "Merge everything inside into one mesh (&)"),
            ('IGNORE', "Ignore", "Don't export anything inside (*)"),
            ('NONE', "Plain", "Export each object inside as its own FBX"),
        ),
        options={'SKIP_SAVE'},
    )

    @classmethod
    def description(cls, context, props):
        return {
            'MERGE': "Merge everything inside into one mesh on export (adds &)",
            'IGNORE': "Don't export anything inside (adds *)",
            'NONE': "Export each object inside as its own FBX (removes tags)",
        }[props.tag]

    poll = classmethod(_collections_poll)

    def execute(self, context):
        for col in core.target_collections(context):
            core.set_tag(col, self.tag)
        return {'FINISHED'}


class JEXPORT_OT_set_pivot(bpy.types.Operator):
    bl_idname = "jexport.set_pivot"
    bl_label = "Set Pivot"
    bl_description = "Place the pivot ('origin' empty) of the merged mesh"
    bl_options = {'REGISTER', 'UNDO'}

    location: EnumProperty(
        items=(
            ('CURSOR', "3D Cursor", ""),
            ('BOTTOM', "Bottom Centre", ""),
            ('ACTIVE', "Active Object", ""),
            ('CLEAR', "World Origin", ""),
        ),
        options={'SKIP_SAVE'},
    )

    @classmethod
    def description(cls, context, props):
        return {
            'CURSOR': "Put the pivot of the merged mesh at the 3D cursor",
            'BOTTOM': "Put the pivot at the bottom centre of the collection's meshes",
            'ACTIVE': "Put the pivot at the active object's origin",
            'CLEAR': "Remove the origin empty so the world origin is the pivot",
        }[props.location]

    @classmethod
    def poll(cls, context):
        if not any(core.is_merge_collection(c) for c in core.target_collections(context)):
            cls.poll_message_set("Only & (Merge on Export) collections have a pivot")
            return False
        return True

    def execute(self, context):
        for col in core.target_collections(context):
            if core.is_merge_collection(col):
                core.set_pivot(context, col, self.location)
        return {'FINISHED'}


class JEXPORT_OT_add_socket(bpy.types.Operator):
    bl_idname = "jexport.add_socket"
    bl_label = "Add Socket"
    bl_description = "Add an Unreal socket (SOCKET_ empty) at the 3D cursor"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Name", default="Socket", description="Socket name, SOCKET_ is added for you")

    poll = classmethod(_collections_poll)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def execute(self, context):
        col = core.target_collections(context)[0]
        name = self.name.strip()
        if name.upper().startswith(core.SOCKET_PREFIX):
            name = name[len(core.SOCKET_PREFIX):]
        sock = bpy.data.objects.new(core.SOCKET_PREFIX + (name or "Socket"), None)
        sock.empty_display_type = 'ARROWS'
        sock.empty_display_size = 0.2
        sock.location = context.scene.cursor.location
        col.objects.link(sock)

        # Outside a & collection a socket belongs to the mesh it's parented to
        active = context.active_object
        if not core.is_merge_collection(col):
            if active and active.name in col.objects and active.type in core.GEOMETRY_TYPES:
                sock.parent = active
                sock.matrix_parent_inverse = active.matrix_world.inverted()
            else:
                self.report({'WARNING'}, f"Parent {sock.name} to the mesh it belongs to")

        if sock.name in context.view_layer.objects:
            for o in context.selected_objects:
                o.select_set(False)
            sock.select_set(True)
            context.view_layer.objects.active = sock
        return {'FINISHED'}


class JEXPORT_OT_add_prefix(bpy.types.Operator):
    bl_idname = "jexport.add_prefix"
    bl_label = "Add Mesh Prefix"
    bl_description = "Add the mesh prefix (SM_) to export names that are missing it"
    bl_options = {'REGISTER', 'UNDO'}

    poll = classmethod(_collections_poll)

    def execute(self, context):
        prefix = context.scene.jexport.mesh_prefix
        within = core.objects_in(core.target_collections(context))
        count = 0
        for unit in core.gather_units(context, within=within):
            if not unit.name.startswith(prefix):
                unit.source.name = core.add_prefix(unit.source.name, prefix)
                count += 1
        self.report({'INFO'}, f"Renamed {count} export(s)")
        return {'FINISHED'}


class JEXPORT_OT_assign_materials(bpy.types.Operator):
    bl_idname = "jexport.assign_materials"
    bl_label = "Assign Missing Materials"
    bl_description = "Give objects with empty material slots their naming-convention material (MI_...)"
    bl_options = {'REGISTER', 'UNDO'}

    selected_collections: BoolProperty(default=False, options={'SKIP_SAVE'},
                                       description="Only objects in the selected collection(s)")

    def execute(self, context):
        within = core.objects_in(core.target_collections(context)) if self.selected_collections else None
        count = core.assign_missing_materials(context, within)
        self.report({'INFO'}, f"Filled {count} material slot(s)")
        return {'FINISHED'}


class JEXPORT_OT_set_fbx_preset(bpy.types.Operator):
    bl_idname = "jexport.set_fbx_preset"
    bl_label = "Use FBX Preset"
    bl_description = "Export with this FBX preset"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(options={'SKIP_SAVE'})

    def execute(self, context):
        context.scene.jexport.fbx_preset = self.name
        return {'FINISHED'}


class JEXPORT_OT_open_folder(bpy.types.Operator):
    bl_idname = "jexport.open_folder"
    bl_label = "Open Export Folder"
    bl_description = "Open the export folder in the file browser"

    bake: BoolProperty(default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        try:
            folder = core.output_dir(context.scene.jexport, self.bake)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        os.makedirs(folder, exist_ok=True)
        bpy.ops.wm.path_open(filepath=folder)
        return {'FINISHED'}


def _layer_collections(layer_col):
    yield layer_col
    for child in layer_col.children:
        yield from _layer_collections(child)


classes = (
    JEXPORT_OT_export,
    JEXPORT_OT_export_collection,
    JEXPORT_OT_select_unit,
    JEXPORT_OT_new_export_mesh,
    JEXPORT_OT_tag_collection,
    JEXPORT_OT_set_pivot,
    JEXPORT_OT_add_socket,
    JEXPORT_OT_add_prefix,
    JEXPORT_OT_assign_materials,
    JEXPORT_OT_set_fbx_preset,
    JEXPORT_OT_open_folder,
)
