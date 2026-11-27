"""Build the enclosure from ../dimensions.toml with FreeCAD (headless).

    freecadcmd enclosure/build.py

Writes enclosure/build/: easy-remote.FCStd (all parts, for inspection) and one STEP and STL per printed part.
Coordinates are the PCB frame from dimensions.toml: x across, y along from the USB-C end, z up from the PCB top.

Shells with a lap joint at the split, rocker opening, light pipes, IR LED and USB-C openings, bosses and standoffs,
USB-C end snap hooks, and the rocker paddle with its fulcrum rib, retaining pins and sun and snowflake reliefs.
The paddle is also written as two halves, rocker_warm and rocker_cool, for a two-colour print.
"""

import math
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
led, irl, scr = D["feedback_led"], D["ir_led"], D["screws"]
hk, lip, rel = D["hook"], D["lip"], D["relief"]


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


def bar(length, width, h, z, angle, x=0.0, y=0.0, r0=0.0):
    """Flat bar of the given length from radius r0 outward along angle (degrees), centred on (x, y)."""
    b = Part.makeBox(length, width, h, V(r0, -width / 2, z))
    b.rotate(V(0, 0, 0), V(0, 0, 1), angle)
    b.translate(V(x, y, 0))
    return b


def mirrored(shape):
    """The shape fused with its mirror image across the centreline (x = 0)."""
    return shape.fuse(shape.mirror(V(0, 0, 0), V(1, 0, 0)))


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


def band(d, z0, z1):
    """Ring from the inner wall face outward by d."""
    ring = rounded_box(W - 2 * w + 2 * d, L - 2 * w + 2 * d, -W / 2 + w - d, y0 + w - d, z0, z1,
                       enc["plan_radius"] - w + d)
    return ring.cut(rounded_box(W - 2 * w, L - 2 * w, -W / 2 + w, y0 + w, z0 - 1, z1 + 1, enc["plan_radius"] - w))


# Lap joint: the back shell's inner half-wall rises into a rebate in the top shell, so the seam has no straight path in.
lc = lip["clearance"]
top = top.cut(band(lip["width"] + lc, split - 0.1, split + lip["height"] + lc))
back = back.fuse(band(lip["width"], split - 0.1, split + lip["height"]))

# Rocker opening, with 0.4 mm clearance all round.
pivot = rk["pivot_y"]
gap = 0.4
top = top.cut(rounded_box(rk["width"] + 2 * gap, rk["length"] + 2 * gap, -rk["width"] / 2 - gap,
                          pivot - rk["length"] / 2 - gap, z_top - w - 1, z_top + 1, 3.0))

# Feedback LED light pipe.
top = top.cut(cyl(led["light_pipe_diameter"], 0, led["y"], z_top - w - 1, z_top + 1))

# IR LED opening in the IR end wall. The receiver faces up and needs no opening (capture runs with the shell off).
y_end = y0 + L
top = top.cut(y_cyl(irl["diameter"] + 0.3, irl["x"], y_end - w - 1, y_end + 1, irl["z"]))

# Bosses: from the top shell down to the PCB top, with a heat-set insert hole from below.
for x, y in scr["positions"]:
    top = top.fuse(cyl(scr["boss_diameter"], x, y, 0, z_top - w + 0.1))
    top = top.cut(cyl(scr["insert_diameter"], x, y, -0.1, scr["insert_depth"]))

# Snap hooks at the USB-C end, one per side wall. Each hangs from the top shell through a notch in the PCB edge,
# flexes inward as the back shell goes on, and its barb catches a groove in the back shell's side wall. The barb's
# top face slopes at about 30 degrees, so a firm pull releases it once the screws are out.
xi = W / 2 - w                          # inner wall face
x1 = xi - 0.15                          # hook outer face
x0, hz, b = x1 - hk["thickness"], split - hk["depth"], hk["barb"]
hy, hl = hk["y"], hk["length"]
arm = Part.makeBox(hk["thickness"], hl, 0.5 - hz, V(x0, hy, hz))
root = Part.makeBox(xi + 0.1 - x0, hl, 2.5, V(x0, hy, 0.5))
barb = Part.Face(Part.makePolygon([V(x1 - 0.1, hy, hz), V(x1 + b, hy, hz + 0.7), V(x1 + b, hy, hz + 0.9),
                                   V(x1 - 0.1, hy, hz + 1.2), V(x1 - 0.1, hy, hz)])).extrude(V(0, hl, 0))
top = top.fuse(mirrored(arm.fuse(root).fuse(barb)))
top = top.removeSplitter()

# --- Back shell -----------------------------------------------------------------------------------------------

# USB-C opening; the receptacle hangs below the XIAO, which hangs below the PCB.
usb_z = split - xiao["pcb_thickness"] - xiao["usb_height"] / 2
usb_opening_height = xiao["usb_height"] + 0.6
usb_bottom_extra = xiao["usb_opening_bottom_extra"]
back = back.cut(Part.makeBox(xiao["usb_width"] + 0.6, w + 2, usb_opening_height + usb_bottom_extra,
                             V(-(xiao["usb_width"] + 0.6) / 2, y0 - 1, usb_z - usb_opening_height / 2 - usb_bottom_extra)))

# Charge LED pinhole.
cx, cy = xiao["charge_led"]
back = back.cut(cyl(1.5, cx, cy, z_bot - 1, z_bot + w + 1))

# Grooves for the hook barbs.
back = back.cut(mirrored(Part.makeBox(x1 + b + 0.1 - (xi - 0.1), hl + 0.4, 1.6, V(xi - 0.1, hy - 0.2, hz - 0.2))))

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

# Touch reliefs: a sun over the warmer switch, a snowflake over the cooler one.
z, h, yw, yc = p_top - 0.1, rel["height"] + 0.1, sw["warmer_y"], sw["cooler_y"]
sun = cyl(5.0, 0, yw, z, p_top + rel["height"])
for a in range(0, 360, 45):
    sun = sun.fuse(bar(2.2, 1.0, h, z, a, 0, yw, 3.0))
snow = cyl(1.6, 0, yc, z, p_top + rel["height"])
for a in range(0, 360, 60):
    snow = snow.fuse(bar(5.0, 0.9, h, z, a, 0, yc))
    tx, ty = 3.2 * math.cos(math.radians(a)), 3.2 * math.sin(math.radians(a))
    for t in (-45, 45):
        snow = snow.fuse(bar(1.8, 0.8, h, z, a + t, tx, yc + ty))
paddle = paddle.fuse(sun).fuse(snow).removeSplitter()
warm = paddle.common(Part.makeBox(40, 40, 30, V(-20, pivot, -10)))
cool = paddle.common(Part.makeBox(40, 40, 30, V(-20, pivot - 40, -10)))

# --- Output ---------------------------------------------------------------------------------------------------

os.makedirs(OUT, exist_ok=True)
doc = App.newDocument("easy_remote")
for name, shape in [("top_shell", top), ("back_shell", back), ("rocker", paddle),
                    ("rocker_warm", warm), ("rocker_cool", cool)]:
    assert shape.isValid(), name
    doc.addObject("Part::Feature", name).Shape = shape
    shape.exportStep(os.path.join(OUT, f"{name}.step"))
    shape.exportStl(os.path.join(OUT, f"{name}.stl"))
    bb = shape.BoundBox
    print(f"{name:11s} {bb.XLength:5.1f} x {bb.YLength:5.1f} x {bb.ZLength:5.1f} mm, {shape.Volume / 1000:5.2f} cm³")
doc.recompute()
doc.saveAs(os.path.join(OUT, "easy-remote.FCStd"))
