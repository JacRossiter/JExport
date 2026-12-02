import bpy

from . import core

MAX_PREVIEW = 40
FILTER_FROM = 7  # show the filter box from this many exports


class _JExportPanel:
    bl_category = "JExport"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'


def _export_button(layout, text, icon, bake=False, selected_only=False, unit_name="", emboss=True):
    op = layout.operator("jexport.export", text=text, icon=icon, emboss=emboss)
    op.bake = bake
    op.selected_only = selected_only
    op.unit_name = unit_name
    return op


def _draw_unit(col, unit, settings):
    """One line per export; hover the name for details, or turn on Details for extra lines."""
    row = col.row(align=True)
    left = row.row(align=True)
    left.alignment = 'LEFT'
    left.alert = bool(unit.errors)
    icon = 'ERROR' if unit.errors else ('AUTOMERGE_ON' if unit.merge else 'MESH_DATA')
    op = left.operator("jexport.select_unit", text=unit.name, icon=icon, emboss=False)
    op.unit_name = unit.name
    op.bake = unit.is_bake

    right = row.row(align=True)
    right.alignment = 'RIGHT'
    if unit.warnings and not settings.show_details:
        right.label(text="", icon='ERROR')
    sub = right.row(align=True)
    sub.enabled = not unit.errors
    _export_button(sub, "", 'EXPORT', bake=unit.is_bake, unit_name=unit.name, emboss=False)

    if settings.show_details:
        for text, alert in core.unit_details(unit, settings):
            line = col.row()
            line.alert = alert
            line.enabled = alert
            line.label(text="      " + text)


def _draw_list(layout, units, settings):
    box = layout.box()
    if not units:
        box.label(text="Nothing to export yet", icon='INFO')
        box.label(text="Select objects, then:")
        box.operator("jexport.new_export_mesh", icon='ADD')
        return

    problems = sum(1 for u in units if u.errors or u.warnings)
    header = box.row(align=True)
    text = f"{len(units)} export" + ("" if len(units) == 1 else "s")
    if problems:
        text += f", {problems} with problems"
    header.label(text=text, icon='ERROR' if problems else 'NONE')
    filtering = len(units) >= FILTER_FROM
    if filtering:
        header.prop(settings, "list_filter", text="", icon='VIEWZOOM')
    header.prop(settings, "show_details", text="", icon='LONGDISPLAY')

    needle = settings.list_filter.strip().lower() if filtering else ""
    shown = [u for u in units if needle in u.name.lower()] if needle else units
    col = box.column(align=True)
    for unit in shown[:MAX_PREVIEW]:
        _draw_unit(col, unit, settings)
    hidden = len(units) - min(len(shown), MAX_PREVIEW)
    if hidden:
        col.label(text=f"{hidden} more not shown" + (" (filtered)" if needle else ", use the filter"))


class JEXPORT_PT_main(_JExportPanel, bpy.types.Panel):
    bl_label = "JExport"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.jexport
        try:
            units = core.gather_units(context)
            bake_units = core.gather_units(context, bake=True)
        except Exception as e:  # never let a bad scene break the panel
            layout.label(text=f"Couldn't read scene: {e}", icon='ERROR')
            return
        ready = [u for u in units if not u.errors]

        row = layout.row(align=True)
        row.scale_y = 1.5
        sub = row.row(align=True)
        sub.enabled = bool(ready)
        _export_button(sub, f"Export All ({len(ready)})", 'EXPORT')
        op = row.operator("jexport.open_folder", text="", icon='FILE_FOLDER')
        op.bake = False

        row = layout.row(align=True)
        _export_button(row, "Selected", 'RESTRICT_SELECT_OFF', selected_only=True)
        sub = row.row(align=True)
        sub.enabled = bool(bake_units)
        _export_button(sub, f"Bake ({len(bake_units)})", 'RENDER_STILL', bake=True)

        _draw_list(layout, units, settings)

        result = core.last_result
        if result:
            col = layout.column(align=True)
            icon = 'ERROR' if result.errors else 'CHECKMARK'
            text = f"Last export {result.time}: {len(result.files)} file(s)"
            if result.errors:
                text += f", {len(result.errors)} problem(s)"
            col.label(text=text, icon=icon)
            for err in result.errors[:3]:
                sub = col.row()
                sub.alert = True
                sub.label(text="    " + err)


class JEXPORT_PT_setup(_JExportPanel, bpy.types.Panel):
    bl_label = "Quick Setup"
    bl_parent_id = "JEXPORT_PT_main"

    def draw(self, context):
        layout = self.layout
        layout.operator("jexport.new_export_mesh", text="New Export Mesh from Selection", icon='ADD')

        lc = context.view_layer.active_layer_collection
        if lc == context.view_layer.layer_collection:
            layout.label(text="Click a collection in the outliner to tag it", icon='INFO')
            return
        col = lc.collection
        box = layout.box()
        box.prop(col, "name", text="", icon='OUTLINER_COLLECTION')
        row = box.row(align=True)
        merge = core.is_merge_collection(col)
        ignore = core.is_ignored_collection(col)
        row.operator("jexport.tag_collection", text="Merge", icon='AUTOMERGE_ON', depress=merge).tag = 'MERGE'
        row.operator("jexport.tag_collection", text="Plain", icon='MESH_DATA', depress=not (merge or ignore)).tag = 'NONE'
        row.operator("jexport.tag_collection", text="Ignore", icon='CANCEL', depress=ignore).tag = 'IGNORE'
        if merge:
            row = box.row(align=True)
            row.label(text="Pivot:")
            for loc, icon in (('CURSOR', 'PIVOT_CURSOR'), ('BOTTOM', 'ANCHOR_BOTTOM'),
                              ('ACTIVE', 'PIVOT_ACTIVE'), ('CLEAR', 'X')):
                row.operator("jexport.set_pivot", text="", icon=icon).location = loc
            row.operator("jexport.add_socket", text="Socket", icon='EMPTY_AXIS')


class JEXPORT_PT_settings(_JExportPanel, bpy.types.Panel):
    bl_label = "Settings"
    bl_parent_id = "JEXPORT_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        s = context.scene.jexport

        col = layout.column()
        col.prop(s, "export_dir")
        col.prop(s, "bake_dir")
        box = col.box()
        box.scale_y = 0.7
        try:
            box.label(text=core.output_dir(s, False), icon='FILE_FOLDER')
        except RuntimeError as e:
            box.alert = True
            box.label(text=str(e), icon='ERROR')
        col.prop(s, "collection_folders")
        col.prop(s, "merge_only")

        col.prop(s, "centre")

        layout.separator()
        _draw_preset(layout, s)


DEFAULT_PRESET_LABEL = "Unreal (JExport default)"


def _preset_label(name):
    return bpy.path.display_name(name) if name else DEFAULT_PRESET_LABEL


def _draw_preset(layout, s):
    split = layout.split(factor=0.4)
    left = split.row()
    left.alignment = 'RIGHT'
    left.label(text="FBX Preset")
    split.menu("JEXPORT_MT_fbx_presets", text=_preset_label(s.fbx_preset), icon='PRESET')

    # Show the settings that matter most, so it's clear what the preset does
    try:
        values = core.fbx_settings(s)
    except RuntimeError as e:
        row = layout.row()
        row.alert = True
        row.label(text=str(e), icon='ERROR')
        return
    lines = [
        f"Scale {values.get('global_scale', 1.0):g}   Forward {values.get('axis_forward', '-Z')}   Up {values.get('axis_up', 'Y')}",
        f"Smoothing {values.get('mesh_smooth_type', 'OFF').title()}   Triangulate {'On' if values.get('use_triangles') else 'Off'}",
    ]
    col = layout.column(align=True)
    col.enabled = False
    for line in lines:
        col.label(text=line)


class JEXPORT_MT_fbx_presets(bpy.types.Menu):
    bl_idname = "JEXPORT_MT_fbx_presets"
    bl_label = "FBX Preset"

    def draw(self, context):
        layout = self.layout
        current = context.scene.jexport.fbx_preset
        layout.operator("jexport.set_fbx_preset", text=DEFAULT_PRESET_LABEL,
                        icon='CHECKMARK' if not current else 'BLANK1').name = ""
        layout.separator()
        presets = core.fbx_presets()
        for name in presets:
            layout.operator("jexport.set_fbx_preset", text=_preset_label(name),
                            icon='CHECKMARK' if name == current else 'BLANK1').name = name
        if not presets:
            layout.label(text="No FBX presets saved yet")
        layout.separator()
        layout.operator("export_scene.fbx", text="Make a Preset in the FBX Exporter...", icon='ADD')


class JEXPORT_PT_naming(_JExportPanel, bpy.types.Panel):
    bl_label = "Naming & Materials"
    bl_parent_id = "JEXPORT_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        s = context.scene.jexport

        layout.prop(s, "mesh_prefix")
        layout.prop(s, "material_prefix")
        layout.prop(s, "strip_segments")
        layout.prop(s, "damaged_parts")
        layout.prop(s, "damaged_suffix")
        layout.prop(s, "auto_material")

        # Preview with the active object's export name if there is one, plus a damaged variant
        example = s.mesh_prefix + "WEAP_ST_TW_Mace_E1_Main"
        if context.active_object:
            unit = core.unit_for_object(core.gather_units(context), context.active_object)
            if unit:
                example = unit.name
        examples = [example]
        first_damaged = s.damaged_parts.split(",")[0].strip().strip("_")
        if "_" in example and first_damaged:
            damaged = example.rsplit("_", 1)[0] + "_" + first_damaged
            if damaged != example:
                examples.append(damaged)
        # Stacked rather than side by side, so long names aren't cut off
        box = layout.box()
        col = box.column(align=True)
        for name in examples:
            col.label(text=name, icon='MESH_DATA')
            col.label(text=core.material_name_for(name, s), icon='MATERIAL')
        layout.operator("jexport.assign_materials", icon='MATERIAL')


class JEXPORT_PT_help(_JExportPanel, bpy.types.Panel):
    bl_label = "How It Works"
    bl_parent_id = "JEXPORT_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        col = self.layout.column(align=True)
        rows = (
            ('AUTOMERGE_ON', "&Name collection: merged into one mesh"),
            ('MESH_DATA', "Plain collection: one FBX per object"),
            ('CANCEL', "* or ! collection: ignored"),
            ('RESTRICT_RENDER_OFF', "Camera icon off: not exported"),
            ('MOD_BOOLEAN', "Boolean cutters: never exported"),
            ('UNLINKED', "! in object name: kept separate in &"),
            ('EMPTY_ARROWS', "'origin' empty: sets the pivot"),
            ('EMPTY_AXIS', "SOCKET_ empty: Unreal socket"),
            ('MESH_CUBE', "UCX_ / UBX_ mesh: collision"),
            ('RENDER_STILL', "_high / _low: Bake button only"),
            ('OUTLINER_OB_GROUP_INSTANCE', "Instances are merged in"),
        )
        for icon, text in rows:
            col.label(text=text, icon=icon)
        col.separator()
        col.label(text="Right-click a collection in the outliner", icon='MOUSE_RMB')
        col.label(text="for export, tags, pivot and sockets", icon='BLANK1')


class JEXPORT_MT_collection(bpy.types.Menu):
    """JExport submenu on the outliner's collection right-click menu."""
    bl_idname = "JEXPORT_MT_collection"
    bl_label = "JExport"

    def draw(self, context):
        layout = self.layout
        cols = core.target_collections(context)
        first = cols[0] if cols else None
        merge = bool(first) and core.is_merge_collection(first)
        ignore = bool(first) and core.is_ignored_collection(first)

        layout.operator("jexport.export_collection", icon='EXPORT')
        layout.separator()
        for tag, text, on in (('MERGE', "Merge on Export", merge),
                              ('NONE', "Export Objects Separately", not (merge or ignore)),
                              ('IGNORE', "Don't Export", ignore)):
            icon = 'CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT'
            layout.operator("jexport.tag_collection", text=text, icon=icon).tag = tag
        layout.separator()
        for loc, text, icon in (('CURSOR', "Pivot at 3D Cursor", 'PIVOT_CURSOR'),
                                ('BOTTOM', "Pivot at Bottom Centre", 'ANCHOR_BOTTOM'),
                                ('ACTIVE', "Pivot at Active Object", 'PIVOT_ACTIVE'),
                                ('CLEAR', "Clear Pivot (World Origin)", 'X')):
            layout.operator("jexport.set_pivot", text=text, icon=icon).location = loc
        layout.operator("jexport.add_socket", text="Add Socket at 3D Cursor", icon='EMPTY_AXIS')
        layout.separator()
        layout.operator("jexport.add_prefix", text=f"Add {context.scene.jexport.mesh_prefix} Prefix", icon='SORTALPHA')
        layout.operator("jexport.assign_materials", icon='MATERIAL').selected_collections = True
        layout.operator("jexport.open_folder", icon='FILE_FOLDER')


def menu_outliner_collection(self, context):
    self.layout.separator()
    self.layout.menu(JEXPORT_MT_collection.bl_idname, icon='EXPORT')


def menu_file_export(self, context):
    self.layout.operator("jexport.export", text="JExport (Unreal FBX)")


menus = (
    (bpy.types.OUTLINER_MT_collection, menu_outliner_collection),
    (bpy.types.TOPBAR_MT_file_export, menu_file_export),
)


classes = (
    JEXPORT_MT_collection,
    JEXPORT_MT_fbx_presets,
    JEXPORT_PT_main,
    JEXPORT_PT_setup,
    JEXPORT_PT_settings,
    JEXPORT_PT_naming,
    JEXPORT_PT_help,
)
