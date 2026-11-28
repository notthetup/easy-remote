# Enclosure

The enclosure is a 70 × 30 × 16.7 mm PLA shell with a recessed rocker. The warm and cool ends have flat faces for glow-in-the-dark stickers. A groove marks the pivot. A rib under the rocker bears on the PCB and the top shell traps the rocker's side pins. The raised rim helps keep both switches from being pressed accidentally.

![FreeCAD view of the assembled enclosure and its orange and blue rocker](images/enclosure-assembled.png)

## How it goes together

![FreeCAD exploded view showing the rocker, top shell, carrier, XIAO, battery and back shell](images/enclosure-exploded.png)

The XIAO and battery sit end to end under the carrier. A fence and a 0.5 mm foam pad locate the battery in the back shell. At the USB-C end, two snap hooks pass through notches in the carrier and catch the back shell. At the IR end, two M2 × 10 screws pass through the back shell and PCB into M2 × 3 heat-set inserts in the top shell. The top light pipe is for the feedback LED, and the pinhole in the back is for the XIAO charge LED.

## Build and print

[dimensions.toml](../dimensions.toml) holds the shared mechanical dimensions. Run this command from the repository root.

```sh
freecadcmd enclosure/build.py
```

On macOS, the FreeCAD app bundles the executable at `/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd`. The script writes `easy-remote.FCStd`, `assembly.step` and the individual STEP and STL files to `enclosure/build/`.

- Slice `top_shell.stl`, `back_shell.stl` and `rocker.stl` for a single-colour rocker. For two colours, import `rocker_warm.stl` and `rocker_cool.stl` as parts of one object and keep their relative positions.
- The STLs are already oriented for printing with a 0.4 mm nozzle. The top shell and rocker print face down, and the back shell prints back down. The parts are designed to print without supports.
- Dry-fit the carrier, battery and USB-C cable before closing the case. Check that the rocker returns freely, the IR LED sits in its opening and the charge LED is visible through the pinhole. Run receiver capture with the top shell off.

The [mechanical design notes](../docs/design.md#mechanical) cover the stack-up, print orientation and fastening details.
