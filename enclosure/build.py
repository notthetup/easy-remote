"""Build the enclosure from ../dimensions.toml with FreeCAD (headless).

    freecadcmd enclosure/build.py

Writes enclosure/build/: easy-remote.FCStd (all parts, for inspection) and one STEP and STL per printed part.
Coordinates are the PCB frame from dimensions.toml: x across, y along from the USB-C end, z up from the PCB top.

First pass: shells, rocker opening, light pipes, IR and USB-C openings, bosses and standoffs, and the rocker
paddle with its fulcrum rib and retaining pins. Still to do: the USB-C end hook lip, the sun and snowflake
reliefs, and split-line lips.
"""

import os
import tomllib

import FreeCAD as App
import Part

V = App.Vector
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "build")

with open(os.path.join(HERE, "..", "dimensions.toml"), "rb") as f:
    D = tomllib.load(f)
enc, pcb, xiao, sw, rk = D["enclosure"], D["pcb"], D["xiao"], D["switch"], D["rocker"]
led, irl, irr, scr = D["feedback_led"], D["ir_led"], D["ir_receiver"], D["screws"]


def rounded_box(width, length, x0, y0, z0, z1, r):
    """Box with its four vertical edges rounded to radius r (plan view)."""
    box = Part.makeBox(width, length, z1 - z0, V(x0, y0, z0))
    vertical = [e for e in box.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 1e-6]
    return box.makeFillet(r, vertical) if r > 0 else box


def cyl(d, x, y, z0, z1):
    return Part.makeCylinder(d / 2, z1 - z0, V(x, y, z0))


def x_cyl(d, x0, x1, y, z):
    return Part.makeCylinder(d / 2, x1 - x0, V(x0, y, z), V(1, 0, 0))


def y_cyl(d, x, y0, y1, z):
    return Part.makeCylinder(d / 2, y1 - y0, V(x, y0, z), V(0, 1, 0))


# --- Shell ----------------------------------------------------------------------------------------------------

y0 = -pcb["y_offset"]
W, L, w = enc["width"], enc["length"], enc["wall"]
z_top, z_bot = enc["top"], enc["bottom"]
split = -pcb["thickness"]  # top and back shells meet at the PCB underside

outer = rounded_box(W, L, -W / 2, y0, z_bot, z_top, enc["plan_radius"])
rim = [e for e in outer.Edges
       if any(all(abs(v.Point.z - z) < 1e-6 for v in e.Vertexes) for z in (z_top, z_bot))]
outer = outer.makeFillet(enc["edge_fillet"], rim)
inner = rounded_box(W - 2 * w, L - 2 * w, -W / 2 + w, y0 + w, z_bot + w, z_top - w, enc["plan_radius"] - w)
shell = outer.cut(inner)

top = shell.common(Part.makeBox(W + 2, L + 2, z_top - split + 1, V(-W / 2 - 1, y0 - 1, split)))
back = shell.common(Part.makeBox(W + 2, L + 2, split - z_bot + 1, V(-W / 2 - 1, y0 - 1, z_bot - 1)))

# Rocker opening, with 0.4 mm clearance all round.
pivot = rk["pivot_y"]
gap = 0.4
top = top.cut(rounded_box(rk["width"] + 2 * gap, rk["length"] + 2 * gap, -rk["width"] / 2 - gap,
                          pivot - rk["length"] / 2 - gap, z_top - w - 1, z_top + 1, 3.0))

# Feedback LED light pipe.
top = top.cut(cyl(led["light_pipe_diameter"], 0, led["y"], z_top - w - 1, z_top + 1))

# IR LED and receiver openings in the IR end wall.
y_end = y0 + L
top = top.cut(y_cyl(irl["diameter"] + 0.3, irl["x"], y_end - w - 1, y_end + 1, irl["diameter"] / 2))
rw, rh = irr["window"]
top = top.cut(Part.makeBox(rw, w + 2, rh, V(irr["x"] - rw / 2, y_end - w - 1, 0.5)))

# Bosses: from the top shell down to the PCB top, with a heat-set insert hole from below.
for x, y in scr["positions"]:
    top = top.fuse(cyl(scr["boss_diameter"], x, y, 0, z_top - w + 0.1))
    top = top.cut(cyl(scr["insert_diameter"], x, y, -0.1, scr["insert_depth"]))
top = top.removeSplitter()

# --- Back shell -----------------------------------------------------------------------------------------------

# USB-C opening; the receptacle hangs below the XIAO, which hangs below the PCB.
usb_z = split - xiao["pcb_thickness"] - xiao["usb_height"] / 2
back = back.cut(Part.makeBox(xiao["usb_width"] + 0.6, w + 2, xiao["usb_height"] + 0.6,
                             V(-(xiao["usb_width"] + 0.6) / 2, y0 - 1, usb_z - (xiao["usb_height"] + 0.6) / 2)))

# Charge LED pinhole.
cx, cy = xiao["charge_led"]
back = back.cut(cyl(1.5, cx, cy, z_bot - 1, z_bot + w + 1))

# Standoffs under the PCB, with a screw clearance hole and a counterbore for the head.
for x, y in scr["positions"]:
    back = back.fuse(cyl(scr["boss_diameter"], x, y, z_bot + w - 0.1, split))
    back = back.cut(cyl(scr["pcb_hole"], x, y, z_bot - 1, split + 1))
    back = back.cut(cyl(scr["head_diameter"] + 0.3, x, y, z_bot - 1, z_bot + scr["counterbore_depth"]))
back = back.removeSplitter()

# --- Rocker paddle --------------------------------------------------------------------------------------------

p_bot = sw["height"] + rk["switch_gap"]
p_top = p_bot + rk["thickness"]
paddle = rounded_box(rk["width"], rk["length"], -rk["width"] / 2, pivot - rk["length"] / 2, p_bot, p_top, 3.0)
# Fulcrum rib down to the PCB, across the full width.
paddle = paddle.fuse(Part.makeBox(rk["width"] - 4, 1.2, p_bot, V(-(rk["width"] - 4) / 2, pivot - 0.6, 0)))
# Tactile ridge across the fulcrum.
paddle = paddle.fuse(x_cyl(1.6, -rk["width"] / 2 + 2, rk["width"] / 2 - 2, pivot, p_top + rk["ridge_height"] - 0.8))
# Retaining pins: they sit under the top shell, so the paddle cannot be pulled out once the shell is closed.
pin_z = z_top - w - rk["pin_diameter"] / 2 - 0.1
paddle = paddle.fuse(x_cyl(rk["pin_diameter"], -rk["width"] / 2 - 1.8, rk["width"] / 2 + 1.8, pivot, pin_z))
paddle = paddle.removeSplitter()

# --- Output ---------------------------------------------------------------------------------------------------

os.makedirs(OUT, exist_ok=True)
doc = App.newDocument("easy_remote")
for name, shape in [("top_shell", top), ("back_shell", back), ("rocker", paddle)]:
    assert shape.isValid(), name
    doc.addObject("Part::Feature", name).Shape = shape
    shape.exportStep(os.path.join(OUT, f"{name}.step"))
    shape.exportStl(os.path.join(OUT, f"{name}.stl"))
    bb = shape.BoundBox
    print(f"{name:11s} {bb.XLength:5.1f} x {bb.YLength:5.1f} x {bb.ZLength:5.1f} mm, {shape.Volume / 1000:5.2f} cm³")
doc.recompute()
doc.saveAs(os.path.join(OUT, "easy-remote.FCStd"))
