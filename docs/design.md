# easy-remote: design

A two-button IR remote that lets a six-year-old make the bedroom aircon one degree warmer or cooler at night, within limits set by a parent. It targets a Mitsubishi Electric MSY-GE10VA (cooling-only wall split, original remote KM09G).

This document records the decisions settled during the design review. Anything still unverified is listed under [Risks and bring-up](#risks-and-bring-up).

## Requirements

- One rocker: press the top half for 1 °C warmer, the bottom half for 1 °C cooler.
- The temperature stays within 23–28 °C, starting at 25 °C.
- The response feels instant, and the child can tell the press registered.
- The remote can be used by touch in the dark.
- Battery life of several months between charges, charged over USB-C without opening the case.
- No display, no power switch, and no screws on the front. The battery can't be reached without a screwdriver.
- Rounded and durable, with no small parts that can be pulled off. There is a younger sibling in the house.
- Home Assistant and any radio features are out of scope for v1, but the hardware must allow them later without changes.

## Behaviour

The Mitsubishi protocol sends the whole operating state in every frame. There is no "one degree up" command, so the remote keeps the setpoint itself and sends the full state on every press.

| Parameter | Value |
|---|---|
| Range | 23–28 °C, step 1 °C, clamped |
| Default | 25 °C (first boot and after any full power loss) |
| Power | On in every frame, so a press also turns the aircon on |
| Mode | Cool (the unit is cooling-only) |
| Fan / vane | Auto / Auto |
| Held press | Counts as one press, no auto-repeat |
| Rapid presses | Each press steps once, and the latest state is sent when the current frame finishes |
| Press at a limit | The clamped state is sent again, followed by a double blink |
| Feedback | LED on while transmitting; a double blink at a limit |
| Setpoint storage | RTC memory (survives deep sleep, lost on full power loss) |
| Configuration | Firmware constants, changed by reflashing over USB-C |

The setpoint will sometimes be out of date: if a parent changes the temperature with the original remote, the child's next press continues from the child remote's own last value. We accept this because the result is always predictable and always within 23–28 °C.

At a limit the remote still sends the clamped state. This costs nothing and resyncs the aircon if it was switched off or changed from the original remote.

### Firmware state machine

The C6 wakes from deep sleep on a low level on either button pin. A level-triggered wake fires again straight away if a button is still held, so the firmware always waits for both buttons to be released before going back to sleep.

```mermaid
stateDiagram-v2
    [*] --> DeepSleep
    DeepSleep --> Step: wake on GPIO1 or GPIO2 low
    Step --> Transmit: setpoint ± 1, clamp to 23–28
    Transmit --> Listen: LED off, double blink if at limit
    Transmit --> Transmit: press during frame, step and resend latest
    Listen --> Step: new press within 1.5 s
    Listen --> WaitRelease: 1.5 s with no press
    WaitRelease --> DeepSleep: both buttons released
```

"Transmit" means encoding the 18-byte frame, then sending it twice through RMT with the LED on. Presses during transmission are latched and handled when the frame finishes. Each latched press steps once, and the remote sends only the latest state.

### IR protocol

This is the 144-bit `MITSUBISHI_AC` protocol, as implemented in IRremoteESP8266 (`ir_Mitsubishi.h`). The closest confirmed match is an Asia-market MS-GK24VA with a KM14A remote. That the KM09G uses the same protocol is likely but not yet confirmed; the `capture` firmware binary will check it.

- The frame is 18 bytes, sent LSB first. It starts with the fixed header `23 CB 26 01 00`.
- The power bit is in byte 5. Mode is in byte 6, temperature − 16 in byte 7, and fan and vane in byte 9.
- Byte 17 is the checksum: the low byte of the sum of bytes 0–16.
- Carrier: 38 kHz at about 33 % duty.
- Timings: header 3400 µs mark and 1750 µs space; bit mark 450 µs; one-space 1300 µs, zero-space 420 µs. The frame is sent twice with a gap of about 15.5 ms.
- A typical press transmits for about 0.31–0.33 s.

We write our own encoder (about 60 lines of Rust) and use IRremoteESP8266 only as the spec. The library itself bit-bangs in software, and on the C6 FreeRTOS preemption stretches the timing (upstream issue #2260).

## Electronics

### Block diagram

```mermaid
flowchart LR
    USB[USB-C] --> XIAO
    BAT[502030 LiPo<br/>protected] -->|BAT pads| XIAO[XIAO ESP32-C6<br/>charger + LDO]
    SWU[Switch: warmer] -->|D1 / GPIO1| XIAO
    SWD[Switch: cooler] -->|D2 / GPIO2| XIAO
    XIAO -->|D3 / GPIO21 RMT| Q1[AO3400A]
    BAT --> R1[15 Ω] --> IR[TSAL6200] --> Q1
    XIAO -->|D4 / GPIO22| LED[Feedback LED]
    XIAO -->|D5 / GPIO23 power| RX[TSOP38238]
    RX -->|D6 / GPIO16| XIAO
    XIAO -.->|D7 / GPIO17 enable| DIV[Switched divider<br/>unfitted]
    DIV -.->|A0 / GPIO0| XIAO
```

### Pin map

Only D0–D2 among the edge pads are LP GPIOs, which are the pins that can wake the C6 from deep sleep, so the buttons go there. The pads on the XIAO's underside (GPIO4–7) stay unused. GPIO4 and GPIO5 are strapping pins.

| XIAO pad | GPIO | Use | Notes |
|---|---|---|---|
| D0 / A0 | GPIO0 | Battery sense (unfitted) | ADC1_CH0 |
| D1 | GPIO1 | Warmer switch | LP GPIO, ext1 wake, 100 kΩ pull-up to 3V3, 100 nF to GND |
| D2 | GPIO2 | Cooler switch | Same as D1 |
| D3 | GPIO21 | IR TX (RMT channel) | Drives the gate of Q1 through 100 Ω; 100 kΩ gate pull-down keeps the LED off in sleep |
| D4 | GPIO22 | Feedback LED | About 1 kΩ to the LED, tuned at bring-up for a dim glow |
| D5 | GPIO23 | IR receiver power | TSOP drawn directly from the GPIO (about 0.4 mA), 100 nF at VS; off in sleep |
| D6 | GPIO16 | IR receiver output | RMT RX; used only by the `capture` binary |
| D7 | GPIO17 | Divider enable (unfitted) | Drives the switched divider's FET |
| D8–D10 | GPIO19, 20, 18 | Unused | Brought to test pads |

Used inside the XIAO module: GPIO3 (RF switch power), GPIO14 (antenna select), GPIO15 (user LED) and GPIO9 (BOOT).

### Circuit notes

- **IR driver.** The battery feeds the IR LED through a 15 Ω resistor (0805), and an AO3400A switches it on the low side. Peak current is about 190 mA at 4.2 V, 155 mA at 3.7 V and 130 mA at 3.3 V, all within the TSAL6200's 200 mA pulsed rating at a 38 kHz carrier. Two 22 µF ceramic capacitors (0805) sit next to the LED. In a 9 µs carrier pulse they droop about 30 mV, so the XIAO's supply is unaffected. An unfitted 1206 footprint allows a 100 µF part if bring-up shows otherwise.
- **Second IR LED.** D2 and R6 stay in the schematic but are excluded from the board. The IR end has no room for a second 5 mm LED beside D1 and the receiver, and an angled LED would need its own opening in the shell. If range from the bed falls short, the first thing to try is a narrower-beam LED in D1's footprint (TSAL6100, ±10°).
- **Battery.** The protected cell's leads solder flat to two SMD pads (BT1, 2.54 mm pitch) on the carrier's underside in the IR-end bay, past the receiver's leads: VBAT at x = 3.23, GND at x = 5.77, y = 60. Each lead passes between two of the receiver's pins, so the pads sit clear of the pack's end and the leads have room to bend. VBAT reaches pad 1 on the top layer between U2's pins 1 and 2 and drops through a via. GND comes from the bottom pour. The XIAO's BAT+ and BAT− pads are on its underside, so the carrier has plated holes beneath them, soldered from the carrier's top side (the XIAO sits on the bottom side; see below).
- **Battery sense (unfitted).** An AO3401A high-side switch, driven by a 2N7002 from D7, feeds a 2 × 200 kΩ divider into A0 with 100 nF across the lower resistor. With the switch it draws nothing in sleep. With the parts fitted, it lets later BLE firmware report the battery level.
- **Antenna.** A rule area excludes pads, tracks, vias and copper fills on both carrier layers beneath the XIAO's ceramic antenna. The cooler switch sits 1.25 mm closer to the rocker pivot to clear it. The battery starts 3 mm beyond the module.
- **Test pads.** 3V3, GND, VBAT and the unused GPIOs, for current measurements and bring-up. The IR gate has no test pad of its own (TP4 is excluded from the board, as there is no room for it beside the gate); probe it on R4 pad 1.

### Bill of materials

References match `hardware/easy-remote.kicad_sch`. LCSC numbers are JLC basic or preferred parts, so economic assembly adds no extended-part fees.

| Ref | Part | LCSC | Fitted by |
|---|---|---|---|
| U1 | Seeed XIAO ESP32-C6 | – | Hand (castellated) |
| BT1 | Protected LiPo 502030, 250–300 mAh, with leads, 30 mm or less overall (the enclosure takes up to 31.6 mm) | – | Hand |
| SW1, SW2 | Omron B3S-1000, 6 × 6 × 4.3 mm SMD tact switch, 1.47 N (SMD keeps the underside clear for the XIAO and battery) | – | Hand |
| D1 | Vishay TSAL6200, 940 nm, 5 mm | – | Hand |
| D2 | TSAL6200 (second LED) | – | Not on board |
| U2 | Vishay TSOP38238 | – | Hand |
| D3 | KENTO KT-0805G green LED, 0805 | C2297 | JLC |
| Q1 | AO3400A, SOT-23 | C20917 | JLC |
| Q2, Q3 | AO3401A, 2N7002 (battery sense) | C15127, C8545 | Unfitted |
| R5 | 15 Ω 0805 | C17480 | JLC |
| R6 | 15 Ω 0805 (second IR LED) | C17480 | Not on board |
| R3 | 100 Ω 0603 | C22775 | JLC |
| R7 | 1 kΩ 0603 | C21190 | JLC |
| R1, R2, R4 | 100 kΩ 0603 | C25803 | JLC |
| R8, R11 | 100 kΩ 0603 (battery sense gate pull-up and pull-down) | C25803 | Unfitted |
| R9, R10 | 200 kΩ 0603 | C25811 | Unfitted |
| C1, C2, C6 | 100 nF 0603 | C14663 | JLC |
| C7 | 100 nF 0603 | C14663 | Unfitted |
| C3, C4 | 22 µF 25 V 0805 | C45783 | JLC |
| C5 | 100 µF 1206 | C15008 | Unfitted |
| TP1–TP3, TP5–TP7 | 1.5 mm test pads: 3V3, GND, VBAT, D8–D10 | – | – |
| TP4 | IR gate test pad | – | Not on board |

The 15 Ω resistor is 0805 rather than 1206 because JLC's basic library has no 15 Ω 1206. Its average dissipation during a 0.33 s transmission is about 80 mW, within the 0805's 125 mW rating. JLC's basic library has no yellow-green LED, so D3 is the basic green 0805 part. At about 2.7 V forward voltage, 1 kΩ gives roughly 0.6 mA, a dim glow that bring-up can tune.

The XIAO footprint (`hardware/lib/easy-remote.pretty/XIAO-ESP32C6-Carrier`) takes its pad positions from Seeed's official `XIAO-ESP32-C6-SMD` and turns BAT+ and BAT− into plated holes. The symbol library is Seeed's, copied into `hardware/lib/`.

### Shopping list

JLC assembles the parts marked JLC above. Everything else is bought separately:

- Seeed XIAO ESP32-C6
- Vishay TSAL6200 IR LED
- Vishay TSOP38238 IR receiver (only needed for bring-up; it stays unfitted in the finished remote)
- 2× Omron B3S-1000 tact switches, or the stiffer B3S-1002 if the rocker feels too light
- Protected 502030 LiPo with leads, 30 mm or less overall (measure it: the enclosure takes up to 31.6 mm)
- 2× M2 × 10 socket head screws and 2× M2 × 3 brass heat-set inserts
- 0.5 mm foam pad for under the battery
- PLA (PLA+ or Bambu PLA Tough for drop margin) for the shells, plus orange and blue PLA for the paddle halves

### Power budget

| Item | Assumption | Per day |
|---|---|---|
| Deep sleep | 17 µA (Seeed and Qoitech, ESP-IDF) to 54 µA (one Rust esp-hal measurement) | 0.41–1.30 mAh |
| Per press | 0.2 s wake at 25 mA, 0.33 s transmit at about 42 mA average, 1.5 s listen at 25 mA, about 0.016 mAh | – |
| 20 presses | | 0.31 mAh |
| Total | | 0.72–1.61 mAh |

With 80 % of a 300 mAh cell usable, that gives 5 to 11 months, ignoring self-discharge. The 1.5 s listen window dominates the per-press cost. If needed, it can use light sleep (about 3 mA) instead of staying fully awake. Charging takes about 3.5 hours at the XIAO's fixed 100 mA.

## Mechanical

### Form

The body is a rocker-style shell, 70 × 30 × 16.7 mm in the first-pass CAD, printed in PLA with generous radii. The IR LED (4 mm left of centre) looks out of the top end. The IR receiver (4.5 mm right of centre) lies on its back beside it with the lens facing up. Standing upright it would be 6.95 mm tall, more than the 6.4 mm inside the top shell, and lying flat it can't face the end wall. It has no opening in the shell, because the `capture` binary only runs during bring-up, with the top shell off. USB-C sits 0.7 mm back from the bottom end face.

- **Rocker.** A single PLA paddle with side pins that sit in slots in the top shell, and a fulcrum rib underneath. The pins are trapped once the shell is closed, so the paddle can't be pried out. Each end of the paddle rests about 0.2 mm above its switch, so neither switch is preloaded and pressing the middle does nothing.
- **Touch cues.** The paddle's top half is printed orange with a debossed sun, the bottom half blue with a debossed snowflake, both 0.5 mm deep. A 0.5 mm groove across the fulcrum marks the split. The cues are debossed rather than raised so the paddle prints face down with no supports, which also leaves the surface that presses the switches clean and accurate. The build writes the two halves as `rocker_warm` and `rocker_cool` for a two-colour print. The paddle sits 1 mm below a raised rim, so lying on the remote or squeezing it against a mattress can't press it, but a fingertip can.
- **Light pipes.** A 2 mm light-pipe dot in the top shell between the rocker and the IR end shows the feedback LED. A pinhole light pipe in the back shell near USB-C shows the XIAO's red charging LED: flashing while charging, off when full.
- **Closing.** Two M2 × 10 socket head screws go in from the back near the IR end. Each passes through a back-shell standoff and the PCB into an M2 × 3 brass heat-set insert in a top-shell boss, so the PCB is clamped between boss and standoff. The insert hole is 4.5 mm deep so the screw tip clears its bottom, and the screw heads sit in counterbores. Bosses and standoffs are joined to the side wall by a web. At the USB-C end, where the XIAO leaves no room for a screw, a snap hook on each side wall holds the shells together. Each hook hangs from the top shell through a notch in the PCB edge, flexes inward as the back shell goes on, and its barb catches a groove in the back shell's side wall. The barb's top face slopes at about 30°, so a firm pull releases it once the screws are out. The hooks print upright, so they bend across the layer lines, PLA's weakest direction. Each arm is therefore long and thin: 0.75 mm thick, hanging from a root block under the roof with about 7.7 mm of free length and a 0.4 mm gap to the wall. Snapping on strains it about 0.7 %, well inside what PLA layers take. A no-flex hook-and-swing catch was considered and dropped: it only works at the end wall, which the USB-C opening and the PCB edge leave no room for. A lap joint runs round the split line: the back shell's inner half-wall rises 1 mm into a rebate in the top shell, with 0.15 mm clearance, so the seam has no straight path in.
- **Battery.** The pack sits under the rocker on a 0.5 mm foam pad, top face against the PCB underside. A 2 mm fence on the back-shell floor locates it, open at the IR end apart from two corner stops. Each lead leaves the protection board at mid-height, passes under the receiver's lead stubs (0.6 mm clear), S-bends up against the PCB, and has its last 2 mm stripped and soldered along its BT1 pad. The build models the pack, its leads, the PCB, the XIAO and the IR parts' lead stubs, and prints a fit report. The longest pack that fits is 31.6 mm, limited by the screw standoffs.

### Layout and stack-up

Putting the XIAO on the underside of the carrier, end to end with the battery, keeps the body short. The battery (5 mm) and the XIAO (about 4.5 mm with USB-C) then share the same layer, so the XIAO adds no thickness. A 3 mm gap separates the XIAO's antenna end from the cell. The top side carries only the switches, the IR parts and the feedback LED. The switches are SMD parts so that no leads poke through into the XIAO and battery. All positions live in `dimensions.toml`.

```mermaid
flowchart TB
    subgraph TopSide[Carrier top side]
        direction LR
        T1[IR LED + TSOP<br/>top end] --- T2[Feedback LED] --- T3[SW1 warmer] --- T4[SW2 cooler]
    end
    subgraph BottomSide[Carrier bottom side]
        direction LR
        B1[Antenna keep-out] --- B2[Battery 502030<br/>under the rocker] --- B3[XIAO, USB-C at bottom end]
    end
    TopSide --- PCB[Carrier PCB 1.6 mm] --- BottomSide
```

### Printing

Parts are sized for a Bambu A1 Mini (180 mm cube) in PLA with a 0.4 mm nozzle; all three fit on one plate. A tougher PLA (PLA+ or Bambu PLA Tough) gives more margin against drops at no extra printing effort. PLA softens at 55–60 °C, so keep the remote off sunny windowsills. The STLs come out of the build already in print orientation: the top shell and the paddle face down, the back shell back down. None needs supports. Each rim that lies on the bed is a 3 mm fillet cut back to a 45° bevel where the fillet would overhang more steeply. The only bridges are the USB-C opening, the counterbore ceilings, and the debossed cues and groove, all 10 mm or shorter.

- **Paddle colours.** Load `rocker_warm` and `rocker_cool` together as one object with two parts and assign the two AMS lite slots. The fulcrum rib belongs to the cool half, so the filament changes stop after the first 2.7 mm.
- **Snap hooks.** These print upright and bend across the layer lines. The long arm keeps the strain near 0.7 % (the build prints the figure), so plain PLA settings are fine. If a hook does crack, the screws still hold the shells.
- **Seam skin.** The top shell's outer wall is 0.7 mm thick at the rebate. Bambu Studio's default Arachne wall generator prints it as two narrow lines.

| Layer (top to bottom) | Thickness |
|---|---|
| Rim above paddle | about 1.0 mm |
| Paddle | 2.5 mm |
| Switch-to-paddle gap | 0.2 mm |
| 6 × 6 tact switch | 4.3 mm |
| Carrier PCB | 1.6 mm |
| Battery or XIAO | 5.0 mm |
| Clearance | 0.5 mm |
| Back shell | 1.6 mm |
| **Total** | **about 16.7–17.5 mm** |

## Tooling and repo layout

```
docs/design.md               this document
dimensions.toml              single source for outline, switch, LED, XIAO, battery and screw positions
hardware/                    KiCad 10 project
enclosure/build.py           FreeCAD script: shells and rocker from dimensions.toml; build/ holds FCStd, STEP and STL outputs
firmware/core/               no_std library: setpoint logic, Mitsubishi encoder and decoder; host tests
firmware/device/             esp-hal 1.2 crate for the ESP32-C6
  src/bin/remote.rs          the remote
  src/bin/capture.rs         prints frames from the original remote over USB serial
```

The encoder, decoder and setpoint logic live in `firmware/core` with host-side unit tests. The two binaries only wire them to the hardware. KiCad 10 bundles Python 3.9, which has no `tomllib`, so placing the board outline and key parts from `dimensions.toml` will need either `tomli` installed into KiCad's Python or a DXF outline exported by the enclosure script. If the measured sleep current under esp-hal turns out unacceptable, the fallback is ESP-IDF in C on the same board.

## Risks and bring-up

| Risk | How we check | Fallback |
|---|---|---|
| KM09G uses a different protocol | Run the `capture` binary and compare against the 144-bit layout | Adjust the encoder, or replay captured frames per setpoint |
| Rust deep-sleep current about 3× ESP-IDF | Measure on BAT with a PPK2 or similar; check RF switch (GPIO3) and pin states | ESP-IDF in C |
| Wake latency feels slow | Toggle a GPIO at the start of `main` and measure press → first IR mark (target under 150 ms) | Custom bootloader with deep-sleep validation skipped |
| Range or aim from the bed | Test from the child's bed position | Narrower-beam LED (TSAL6100) in D1's footprint |
| Accidental presses in bed | Lie on it, roll it under a pillow | Raise the rim or use a firmer switch |
| Charging LED not visible | Inspect the printed light pipe | Reposition the pinhole or use a clear insert |
| Battery pack longer than specified | Measure the pack, protection board included, before fitting: the enclosure takes up to 31.6 mm. Many 502030 packs are specified up to 33 mm | A shorter pack (for example 502025), or move the screw standoffs |

## Plan

```mermaid
flowchart LR
    A[Design review<br/>this doc] --> B[dimensions.toml]
    B --> C[KiCad schematic + PCB]
    B --> D[FreeCAD enclosure]
    C --> E[JLC order]
    D --> F[Print + fit check<br/>with a dummy PCB]
    E --> G[Bring-up:<br/>capture, sleep current, latency]
    A --> H[Firmware:<br/>encoder + tests]
    H --> G
    F --> I[Assembly + range test]
    G --> I
```

1. Review this document.
2. Write `dimensions.toml` from the layout above, and confirm the exact switch, cell and LED parts.
3. Draw the schematic and PCB in KiCad 10 in parallel with the FreeCAD enclosure, both driven from `dimensions.toml`. Print a shell and a 1.6 mm dummy board to check fit before ordering.
4. Write the firmware encoder and setpoint logic with host tests while the boards are being made.
5. Order the PCBs from JLC with economic assembly.
6. Bring-up in this order: `capture` against the KM09G (top shell off, original remote held over the receiver), then IR transmit, sleep current, wake latency, and finally a range test from the bed.
