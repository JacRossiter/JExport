# JExport - FBX exporter for game engines.
# Originally by Jac Rossiter, extended by Frankie Hobbins (GameExport).
# SPDX-License-Identifier: GPL-3.0-or-later

if "bpy" in locals():
    import importlib
    importlib.reload(properties)
    importlib.reload(core)
    importlib.reload(operators)
    importlib.reload(ui)

import bpy

from . import properties, core, operators, ui

classes = (
    properties.JEXPORT_Settings,
    *operators.classes,
    *ui.classes,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.jexport = bpy.props.PointerProperty(type=properties.JEXPORT_Settings)
    for menu, func in ui.menus:
        menu.append(func)


def unregister():
    for menu, func in ui.menus:
        menu.remove(func)
    del bpy.types.Scene.jexport
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
