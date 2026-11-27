# PCB

The 66 × 26 mm carrier is a two-layer, 1.6 mm PCB for the easy-remote. The Seeed XIAO ESP32-C6 mounts underneath, with USB-C at one end and the protected 502030 LiPo beside it. The two Omron switches sit on top under the rocker. The IR transmitter points out the far end of the case, and the green feedback LED lines up with the light pipe.

## Board layout

![KiCad top view, with the USB-C end on the left, the two switches in the middle and the IR end on the right](images/pcb-top.png)

The top view shows the switches between the IR circuit and the XIAO antenna keep-out. The TSAL6200 transmitter is D1. U2 is the TSOP38238 receiver for capturing the original remote during bring-up with the lid off. Leave U2 empty for normal use.

![KiCad bottom view, with the BT1 battery pads on the left and the XIAO module and test pads on the right](images/pcb-bottom.png)

On the underside, U1 is the castellated XIAO footprint and BT1 is where the battery leads solder down flat. The copper keep-out beneath the XIAO antenna applies to both layers. Two edge notches take the enclosure's snap hooks and two holes near the IR end take the M2 screws.

The switches, passives, MOSFETs and feedback LED use KiCad's package STEP models. The IR parts use the project's horizontal models. The [XIAO reference model](lib/3dmodels/XIAO-ESP32C6-Reference.step) uses Seeed's board outline and component positions with simplified package bodies. The battery pack is a separate part in the enclosure model. [Seeed's hardware files](https://wiki.seeedstudio.com/xiao_esp32c6_getting_started/#resources)

## Fabrication and assembly

1. Open [easy-remote.kicad_pro](easy-remote.kicad_pro) in KiCad 10. Use the [schematic](easy-remote.kicad_sch) for the circuit and the [layout](easy-remote.kicad_pcb) for placement. Run ERC and DRC with schematic parity after changes.
2. From the repository root, run `python3 hardware/jlc.py` to generate the Gerber and drill archive, BOM and placement CSV in `hardware/fab/`. Upload those files for top-side economic assembly and check Q1 and D3 rotation in the placement preview.
3. Hand-solder the XIAO, switches, IR transmitter and battery leads. Fit the IR receiver if you need to run `capture`. The [BOM and shopping list](../docs/design.md#bill-of-materials) identify the hand-fitted and optional parts.

See the [enclosure README](../enclosure/README.md) for how the board mounts and what to check before closing the case.
