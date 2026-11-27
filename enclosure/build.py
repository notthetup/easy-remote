"""Build the enclosure from ../dimensions.toml with FreeCAD (headless).

    freecadcmd enclosure/build.py

Writes enclosure/build/:
  easy-remote.FCStd   all parts in place, printed and reference, for inspection
  assembly.step       the same, as one STEP
  <part>.step         each printed part in the assembly frame
  <part>.stl          each printed part in its print orientation, resting on z = 0
Coordinates are the PCB frame from dimensions.toml: x across, y along from the USB-C end, z up from the PCB top.

Printed parts: top and back shells with a lap joint at the split, rocker opening, light pipes, IR LED and USB-C
openings, bosses and standoffs, USB-C end snap hooks and a battery cradle; and the rocker paddle with its fulcrum rib,
retaining pins and debossed sun and snowflake. The paddle is also written as two halves, rocker_warm and rocker_cool,
for a two-colour print. Reference parts (not printed): the carrier PCB, the XIAO, the battery pack and its leads.
The script ends with a fit report on the battery and its leads.

Print orientation (Bambu A1 Mini, PLA): the top shell and the paddle print face down, the back shell back down. None
needs supports. Every rim that lies on the bed is a fillet cut back to a 45-degree bevel where it would overhang more.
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
enc, pcb, xiao, bat, sw, rk = D["enclosure"], D["pcb"], D["xiao"], D["battery"], D["switch"], D["rocker"]
led, irl, rx, scr = D["feedback_led"], D["ir_led"], D["ir_receiver"], D["screws"]
hk, lip, rel = D["hook"], D["lip"], D["relief"]


def rounded_box(width, length, x0, y0, z0, z1, r):
    """Box with its four vertical edges rounded to radius r (plan view)."""
    box = Part.makeBox(width, length, z1 - z0, V(x0, y0, z0))
    vertical = [e for e in box.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 1e-6]
    return box.makeFillet(r, vertical) if r > 0 else box


def bed_safe_rims(solid, r, zs):
    """Round the rims at heights zs to radius r. Where a rim lies on the print bed, the fillet's lowest part would
    overhang more than 45 degrees, so that part is replaced by a 45-degree bevel tangent to the fillet."""
    rims = [e for e in solid.Edges if any(all(abs(v.Point.z - z) < 1e-6 for v in e.Vertexes) for z in zs)]
    rounded = solid.makeFillet(r, rims)
    bevel = solid.makeChamfer(r * (2 - math.sqrt(2)), rims)
    h = r * (1 - math.sqrt(0.5))  # height of the fillet's 45-degree point above the rim face
    bb = solid.BoundBox
    for z in zs:
        z0 = z - h if abs(z - bb.ZMax) < 1e-6 else z
        rounded = rounded.fuse(bevel.common(Part.makeBox(bb.XLength + 2, bb.YLength + 2, h, V(bb.XMin - 1, bb.YMin - 1, z0))))
    return rounded.removeSplitter()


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


def tube(points, d):
    """Round wire of diameter d through the points, with rounded bends."""
    points = [p for i, p in enumerate(points) if i == 0 or (p - points[i - 1]).Length > 1e-6]
    s = None
    for i, (a, b) in enumerate(zip(points, points[1:])):
        seg = Part.makeCylinder(d / 2, (b - a).Length, a, b - a)
        if i > 0:
            seg = seg.fuse(Part.makeSphere(d / 2, a))
        s = seg if s is None else s.fuse(seg)
    return s.removeSplitter()


def mirrored(shape):
    """The shape fused with its mirror image across the centreline (x = 0)."""
    return shape.fuse(shape.mirror(V(0, 0, 0), V(1, 0, 0)))


# --- Shell ----------------------------------------------------------------------------------------------------

y0 = -pcb["y_offset"]
W, L, w = enc["width"], enc["length"], enc["wall"]
z_top, z_bot = enc["top"], enc["bottom"]
t = pcb["thickness"]
split = -t  # top and back shells meet at the PCB underside
floor = z_bot + w  # inside face of the back shell
xi = W / 2 - w  # inner face of the side walls

outer = bed_safe_rims(rounded_box(W, L, -W / 2, y0, z_bot, z_top, enc["plan_radius"]), enc["edge_fillet"], (z_top, z_bot))
inner = rounded_box(W - 2 * w, L - 2 * w, -W / 2 + w, y0 + w, floor, z_top - w, enc["plan_radius"] - w)
shell = outer.cut(inner)

top = shell.common(Part.makeBox(W + 2, L + 2, z_top - split + 1, V(-W / 2 - 1, y0 - 1, split)))
back = shell.common(Part.makeBox(W + 2, L + 2, split - z_bot + 1, V(-W / 2 - 1, y0 - 1, z_bot - 1)))


def band(d, z0, z1):
    """Ring from the inner wall face outward by d."""
    ring = rounded_box(W - 2 * w + 2 * d, L - 2 * w + 2 * d, -W / 2 + w - d, y0 + w - d, z0, z1,
                       enc["plan_radius"] - w + d)
    return ring.cut(rounded_box(W - 2 * w, L - 2 * w, -W / 2 + w, y0 + w, z0 - 1, z1 + 1, enc["plan_radius"] - w))


def post(x, y, z0, z1):
    """Boss or standoff, joined to the nearest side wall by a web so no hairline gap is left between them."""
    web = Part.makeBox(xi + 0.5 - abs(x), scr["boss_diameter"], z1 - z0, V(abs(x), y - scr["boss_diameter"] / 2, z0))
    if x < 0:
        web = web.mirror(V(0, 0, 0), V(1, 0, 0))
    return cyl(scr["boss_diameter"], x, y, z0, z1).fuse(web).common(outer)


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
    top = top.fuse(post(x, y, 0, z_top - w + 0.1))
    top = top.cut(cyl(scr["insert_diameter"], x, y, -0.1, scr["insert_depth"]))

# Snap hooks at the USB-C end, one per side wall. Each hangs from the top shell through a notch in the PCB edge,
# flexes inward as the back shell goes on, and its barb catches a groove in the back shell's side wall. The barb's
# top face slopes at about 30 degrees, so a firm pull releases it once the screws are out. The hooks print upright and
# bend across the layer lines, so the arm is long and thin to keep the strain low enough for PLA. It hangs from a root
# block under the roof, clear of the wall by a gap wide enough to print as a real gap.
x1 = xi - hk["gap"]                     # hook outer face
x0, hz, tip = x1 - hk["thickness"], split - hk["depth"], xi + hk["engage"]
hy, hl, rz = hk["y"], hk["length"], hk["root_z"]
arm = Part.makeBox(hk["thickness"], hl, rz - hz, V(x0, hy, hz))
root = Part.makeBox(xi + 0.1 - x0, hl, z_top - w + 0.1 - rz, V(x0, hy, rz))
barb = Part.Face(Part.makePolygon([V(x1 - 0.1, hy, hz), V(tip, hy, hz + 1.2), V(tip, hy, hz + 1.4),
                                   V(x1 - 0.1, hy, hz + 1.9), V(x1 - 0.1, hy, hz)])).extrude(V(0, hl, 0))
top = top.fuse(mirrored(arm.fuse(root).fuse(barb)))
top = top.removeSplitter()
hook_strain = 1.5 * hk["thickness"] * hk["engage"] / (rz - hz - 1.3) ** 2  # cantilever, loaded at the barb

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
back = back.cut(mirrored(Part.makeBox(tip + 0.1 - (xi - 0.1), hl + 0.4, 2.3, V(xi - 0.1, hy - 0.2, hz - 0.2))))

# Standoffs under the PCB, with a screw clearance hole and a counterbore for the head.
for x, y in scr["positions"]:
    back = back.fuse(post(x, y, floor - 0.1, split))
    back = back.cut(cyl(scr["pcb_hole"], x, y, z_bot - 1, split + 1))
    back = back.cut(cyl(scr["head_diameter"] + 0.3, x, y, z_bot - 1, z_bot + scr["counterbore_depth"]))

# Battery cradle: a low fence on the floor that locates the pack. The lead end stays open apart from two corner
# stops, so the leads can leave the protection board and turn up into BT1.
bw, bl, bg, fw = bat["width"], bat["length"], bat["cradle_gap"], bat["cradle_wall"]
by0, by1 = bat["y"], bat["y"] + bat["length"]
fz0, fz1 = floor - 0.1, floor + bat["cradle_height"]
fx = bw / 2 + bg  # inner face of the side fences
fence = Part.makeBox(fw, by1 - bat["pcm_length"] - by0, fz1 - fz0, V(fx, by0, fz0))
fence = fence.fuse(Part.makeBox(fx + fw, fw, fz1 - fz0, V(0, by0 - bg - fw, fz0)))
fence = fence.fuse(Part.makeBox(fx + fw - (bw / 2 - 3), fw, fz1 - fz0, V(bw / 2 - 3, by1 + bg, fz0)))
back = back.fuse(mirrored(fence)).removeSplitter()

# --- Rocker paddle --------------------------------------------------------------------------------------------

p_bot = sw["height"] + rk["switch_gap"]
p_top = p_bot + rk["thickness"]
paddle = rounded_box(rk["width"], rk["length"], -rk["width"] / 2, pivot - rk["length"] / 2, p_bot, p_top, 3.0)
# Fulcrum rib down to the PCB, across the full width.
paddle = paddle.fuse(Part.makeBox(rk["width"] - 4, 1.2, p_bot, V(-(rk["width"] - 4) / 2, pivot - 0.6, 0)))
# Retaining pins: they sit under the top shell, so the paddle cannot be pulled out once the shell is closed.
pin_z = z_top - w - rk["pin_diameter"] / 2 - 0.1
paddle = paddle.fuse(x_cyl(rk["pin_diameter"], -rk["width"] / 2 - 1.8, rk["width"] / 2 + 1.8, pivot, pin_z))
# Tactile groove across the fulcrum.
paddle = paddle.cut(x_cyl(2.0, -rk["width"] / 2 + 2, rk["width"] / 2 - 2, pivot, p_top + 1.0 - rk["groove_depth"]))

# Touch cues, debossed so the face prints flat on the bed: a sun on the warmer half, a snowflake on the cooler one.
z, h = p_top - rel["depth"], rel["depth"] + 1
yw, yc = pivot + rel["offset"], pivot - rel["offset"]
sun = cyl(5.0, 0, yw, z, z + h)
for a in range(0, 360, 45):
    sun = sun.fuse(bar(2.0, 1.2, h, z, a, 0, yw, 3.3))
snow = cyl(1.6, 0, yc, z, z + h)
for a in range(0, 360, 60):
    snow = snow.fuse(bar(4.6, 1.0, h, z, a, 0, yc))
    tx, ty = 3.0 * math.cos(math.radians(a)), 3.0 * math.sin(math.radians(a))
    for s in (-45, 45):
        snow = snow.fuse(bar(1.6, 1.0, h, z, a + s, tx, yc + ty))
paddle = paddle.cut(sun).cut(snow).removeSplitter()

# Colour halves, split at the pivot. The rib below the pins goes wholly to the cool half, so the printer only swaps
# filament for the first 2.7 mm of the face-down print.
rib_top = pin_z - rk["pin_diameter"] / 2
cool_zone = Part.makeBox(40, 40, 30, V(-20, pivot - 40, -10)).fuse(Part.makeBox(40, 2, rib_top + 10, V(-20, pivot - 1, -10)))
cool = paddle.common(cool_zone).removeSplitter()
warm = paddle.cut(cool_zone).removeSplitter()

# --- Reference parts (not printed) ----------------------------------------------------------------------------

board = rounded_box(pcb["width"], pcb["length"], -pcb["width"] / 2, 0, split, 0, pcb["corner_radius"])
for x, y in scr["positions"]:
    board = board.cut(cyl(scr["pcb_hole"], x, y, split - 1, 1))
notch_x = x0 - hk["pcb_notch"]
board = board.cut(mirrored(Part.makeBox(5, hl + 2 * hk["pcb_notch"], t + 2, V(notch_x, hy - hk["pcb_notch"], split - 1))))

module = Part.makeBox(xiao["width"], xiao["length"], xiao["pcb_thickness"],
                      V(-xiao["width"] / 2, xiao["y"], split - xiao["pcb_thickness"]))
module = module.fuse(Part.makeBox(xiao["usb_width"], 7.35, xiao["usb_height"],
                                  V(-xiao["usb_width"] / 2, xiao["y"] - xiao["usb_overhang"], usb_z - xiao["usb_height"] / 2)))

# THT leads of the IR LED and receiver, trimmed below the PCB.
stubs_xy = [(irl["x"] + dx, irl["y"]) for dx in (-1.27, 1.27)] + [(rx["x"] + dx, rx["y"]) for dx in (-2.54, 0, 2.54)]
stubs = Part.makeCompound([cyl(1.5, x, y, split - pcb["tht_protrusion"], split) for x, y in stubs_xy])

# Battery pack on its foam pad, protection board at the IR end.
bz0 = floor + bat["clearance"]
pack = Part.makeBox(bw, bl, bat["thickness"], V(-bw / 2, by0, bz0))
pack = pack.makeFillet(0.5, [e for e in pack.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 1e-6])

# Leads: out of the protection board at mid-height and under the receiver's lead stubs, then an S-bend of the lead's
# minimum radius lays each one flat against the PCB underside, where its bared end solders along a BT1 pad.
zc, rb, ld = bz0 + bat["thickness"] / 2, bat["lead_bend_radius"], bat["lead_diameter"]
z_flat = split - ld / 2
assert z_flat - zc >= 2 * rb - 1e-6, "pack too thin for the leads' S-bend"
leads = []
for x, py in bat["pads"]:
    y_land = py + bat["pad_length"] / 2 - bat["lead_strip"]  # insulation stops here, part way onto the pad
    ys = y_land - 2 * rb  # start of the S-bend
    up = [V(x, ys + rb * math.sin(math.radians(a)), zc + rb - rb * math.cos(math.radians(a))) for a in range(0, 91, 15)]
    # Second bend, centred under the landing point; the straight run between the bends makes up any extra rise.
    over = [V(x, y_land + rb * math.cos(math.radians(a)), z_flat - rb + rb * math.sin(math.radians(a))) for a in range(180, 89, -15)]
    path = ([V(x, by1, zc)] if ys > by1 + 1e-3 else []) + up + over
    bare = Part.makeCylinder(0.25, bat["lead_strip"] - 0.2, V(x, y_land, split - 0.25), V(0, 1, 0))
    leads.append(tube(path, ld).fuse(bare))
leads = Part.makeCompound(leads)

# --- Fit report -----------------------------------------------------------------------------------------------


def fit(a, b):
    """Clearance between two shapes, or how much they overlap."""
    overlap = a.common(b).Volume
    return f"OVERLAP {overlap:.2f} mm³" if overlap > 1e-3 else f"{a.distToShape(b)[0]:.2f} mm"


print("\nBattery fit")
for name, a, b in [("pack to back shell and cradle", pack, back), ("pack to PCB underside", pack, board),
                   ("pack to XIAO (antenna gap)", pack, module), ("pack to IR LED and receiver leads", pack, stubs),
                   ("leads to pack", leads, pack), ("leads to IR LED and receiver leads", leads, stubs),
                   ("leads to back shell", leads, back)]:
    print(f"  {name:36s} {fit(a, b)}")

# Longest pack that fits, from the first thing past its IR end within its width.
limits = [(min(py for _, py in bat["pads"]) + bat["pad_length"] / 2 - bat["lead_strip"] - 2 * rb, "lead bend up to BT1")]
limits += [(y - 0.75, "IR LED and receiver leads") for x, y in stubs_xy if abs(x) < bw / 2 + 0.75]
for x, y in scr["positions"]:
    r, dx = scr["boss_diameter"] / 2, max(abs(x) - bw / 2, 0)
    if dx < r:
        limits.append((y - math.sqrt(r * r - dx * dx), "screw standoff"))
y_max, why = min(limits)
print(f"  longest pack that fits: {y_max - by0:.2f} mm (limited by the {why}); this pack is {bl:.2f} mm")
print(f"\nSnap hook bending strain at the barb: {hook_strain * 100:.2f} % (keep under about 1 % for PLA)")

# --- Output ---------------------------------------------------------------------------------------------------


def print_pose(shape, ref):
    """Turn face-down parts over about the x axis and set everything on z = 0. ref sets the offset, so halves of
    a two-colour part stay registered."""
    s = shape.copy()
    if ref is back:
        s.translate(V(0, 0, -ref.optimalBoundingBox().ZMin))
    else:
        s.rotate(V(0, 0, 0), V(1, 0, 0), 180)
        s.translate(V(0, 0, ref.optimalBoundingBox().ZMax))
    return s


os.makedirs(OUT, exist_ok=True)
doc = App.newDocument("easy_remote")
printed = [("top_shell", top, top), ("back_shell", back, back), ("rocker", paddle, paddle),
           ("rocker_warm", warm, paddle), ("rocker_cool", cool, paddle)]
print()
for name, shape, ref in printed:
    assert shape.isValid(), name
    doc.addObject("Part::Feature", name).Shape = shape
    shape.exportStep(os.path.join(OUT, f"{name}.step"))
    print_pose(shape, ref).exportStl(os.path.join(OUT, f"{name}.stl"))
    bb = shape.optimalBoundingBox()
    print(f"{name:11s} {bb.XLength:5.1f} x {bb.YLength:5.1f} x {bb.ZLength:5.1f} mm, {shape.Volume / 1000:5.2f} cm³")
reference = [("pcb", board), ("xiao", module), ("tht_leads", stubs), ("battery", pack), ("battery_leads", leads)]
for name, shape in reference:
    doc.addObject("Part::Feature", name).Shape = shape
Part.makeCompound([top, back, paddle] + [s for _, s in reference]).exportStep(os.path.join(OUT, "assembly.step"))
doc.recompute()
doc.saveAs(os.path.join(OUT, "easy-remote.FCStd"))
