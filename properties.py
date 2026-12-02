import bpy
from bpy.props import BoolProperty, IntProperty, StringProperty


class JEXPORT_Settings(bpy.types.PropertyGroup):
    export_dir: StringProperty(
        name="Export Folder",
        subtype="DIR_PATH",
        options={'PATH_SUPPORTS_BLEND_RELATIVE'},
        default="//",
        description="Folder for engine FBX files. '//' is relative to the .blend file",
    )
    bake_dir: StringProperty(
        name="Bake Folder",
        subtype="DIR_PATH",
        options={'PATH_SUPPORTS_BLEND_RELATIVE'},
        default="//bake/",
        description="Folder for _high / _low bake FBX files",
    )
    collection_folders: BoolProperty(
        name="Collections as Folders",
        default=False,
        description="Plain (untagged) collections become sub-folders: "
                    "Weapons > Maces > &SM_Mace exports to <folder>/Weapons/Maces/SM_Mace.fbx",
    )
    merge_only: BoolProperty(
        name="Only & Collections",
        default=False,
        description="Export only & (merge) collections. Loose objects in plain collections are left out, "
                    "which suits files that also hold reference meshes, kits and work in progress",
    )
    centre: BoolProperty(
        name="Move to World Origin",
        default=True,
        description="Export each mesh with its pivot at world zero. "
                    "For & collections the pivot is an empty named 'origin', otherwise world zero",
    )
    auto_material: BoolProperty(
        name="Generate Missing Materials",
        default=True,
        description="Faces without a material get one named from the mesh, e.g. "
                    "SM_WEAP_Mace_E1_Main -> MI_WEAP_Mace_E1",
    )
    mesh_prefix: StringProperty(
        name="Mesh Prefix",
        default="SM_",
        description="Prefix every exported mesh name should start with",
    )
    material_prefix: StringProperty(
        name="Material Prefix",
        default="MI_",
        description="Prefix for generated material names (replaces the mesh prefix)",
    )
    strip_segments: IntProperty(
        name="Drop Trailing Parts",
        default=1,
        min=0,
        max=5,
        description="How many trailing _Parts of the mesh name to drop for the material name. "
                    "1 turns SM_X_E1_Main into MI_X_E1",
    )
    damaged_parts: StringProperty(
        name="Damaged Parts",
        default="Dmg, Bkn",
        description="Comma-separated name parts that use the damaged material. "
                    "A trailing number also matches, so Bkn covers Bkn1, Bkn2",
    )
    damaged_suffix: StringProperty(
        name="Damaged Suffix",
        default="_Dmg",
        description="Added to the material name for damaged parts: SM_X_E1_Bkn1 -> MI_X_E1_Dmg",
    )
    show_details: BoolProperty(
        name="Details",
        default=False,
        description="Show parts, pivot and material under each export in the list",
    )
    list_filter: StringProperty(
        name="Filter",
        default="",
        options={'TEXTEDIT_UPDATE'},
        description="Only list exports whose name contains this text",
    )
    fbx_preset: StringProperty(
        name="FBX Preset",
        default="",
        description="FBX export preset to use (made in File > Export > FBX). Empty uses JExport's Unreal defaults",
    )
