# JExport 2

One-click FBX export to Unreal Engine 5 for Blender 4.2+ (tested on 5.2 LTS).
Based on JExport and Frankie Hobbins' GameExport.

## Install
Download the zip from [Releases](https://github.com/JacRossiter/JExport/releases) (or build one, see below), then
**Edit > Preferences > Get Extensions > ⌄ > Install from Disk** and pick the zip.

The panel is in the 3D view sidebar (N), tab **JExport**. Export All is also in **File > Export**.

## Quick start
1. Select the parts of your mesh.
2. **Quick Setup > New Export Mesh from Selection**, type `SM_WEAP_ST_TW_Mace_E1_Main`, pick a pivot.
3. **Export All**.

You get `SM_WEAP_ST_TW_Mace_E1_Main.fbx`: one mesh, modifiers applied, and any face without a material
gets `MI_WEAP_ST_TW_Mace_E1`.

## The panel
- **Export All / Selected / Bake.** *Selected* uses the selected objects, or the active outliner collection if nothing is selected.
- **The list** shows one line per FBX. Hover a name for its parts, pivot, material and output path; click it to
  select its parts, or click the arrow to export just that one. A warning icon flags problems; blocked exports
  (duplicate name, nothing inside) are red and skipped. The lines icon shows details inline, and a filter box
  appears once there are 7+ exports.
- **Last export** shows the time, file count and any problems.
- **Quick Setup** creates export meshes, tags the active collection as Merge / Plain / Ignore and places its pivot.

## Right-click a collection
In the outliner, right-click one or more collections > **JExport**:
- **Export Collection**: just the meshes in it (bake meshes go to the bake folder)
- **Merge on Export / Export Objects Separately / Don't Export**: sets the `&` / plain / `*` tag
- **Pivot at 3D Cursor / Bottom Centre / Active Object / Clear Pivot**: creates or moves the `origin` empty (`&` collections)
- **Add Socket at 3D Cursor**: asks for a name, creates `SOCKET_Name` (parented to the active mesh in plain collections)
- **Add SM_ Prefix**: renames `&` collections, or the objects in a plain collection, that are missing it
- **Assign Missing Materials** and **Open Export Folder**

## Rules
| In the outliner | Effect |
|---|---|
| `&SM_Name` collection | Everything inside (including sub-collections) merged into one mesh `SM_Name` |
| Plain collection | Each object exported as its own FBX |
| `*` or `!` collection | Ignored |
| Camera (render) icon off | Not exported |
| Boolean cutter | Never exported (detected from Boolean modifiers) |
| `!` in an object name | Inside a `&` collection: in the same FBX but not merged |
| `origin` empty | Inside a `&` collection: sets the pivot |
| `SOCKET_Name` empty | Exported as an Unreal socket |
| `UCX_` / `UBX_` / `USP_` / `UCP_` mesh | Collision, renamed to `UCX_SM_Name_01` etc. |
| `_high` / `_low` | Skipped by Export, exported by **Bake** to the bake folder |
| Collection / Geometry Nodes instances | Realized and merged in |

## Settings
- **Export / Bake Folder:** `//` is relative to the .blend, e.g. `//../` is the folder above it.
- **Collections as Folders:** plain collections become sub-folders:
  `Weapons > Maces > &SM_Mace` → `<export folder>/Weapons/Maces/SM_Mace.fbx`.
- **Only & Collections:** export only `&` collections and leave loose objects out, for files that also hold
  reference meshes and kits.
- **Move to World Origin:** export with the pivot at world zero.
- **FBX Preset:** pick any preset saved in Blender's FBX exporter (File > Export > FBX, the + next to Operator Presets).
  It controls scale, axes, smoothing, triangulation and so on. JExport always decides *what* goes in each file,
  so the preset's "Selected Objects", "Object Types" and batch settings are ignored. With no preset, JExport uses
  Unreal-friendly defaults (scale 1, face smoothing, not triangulated).
- **Naming & Materials:** mesh prefix, material prefix and how many trailing `_Parts` to drop
  (`SM_X_E1_Main` → `MI_X_E1`). Damaged parts (default `Dmg, Bkn`, trailing numbers included) get the damaged
  material: `SM_X_E1_Dmg` / `SM_X_E1_Bkn1` → `MI_X_E1_Dmg`.
  **Assign Missing Materials** applies the same names to your real objects.

Exports work on temporary copies: your scene, selection and edit mode are left exactly as they were.

## Development
Build the installable zip from this folder:

    blender --command extension build

Run the tests (a blank background Blender; nothing is written outside a temp folder):

    blender -b --factory-startup --python tests/test_jexport.py

## Credits
Jac Rossiter (original JExport) and Frankie Hobbins (GameExport, which this version is rebuilt from).
Licensed under the GPL v3 or later, see [LICENSE](LICENSE).
