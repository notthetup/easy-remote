# easy-remote

A rechargeable two-button (rocker) IR remote that lets a child make a Mitsubishi Electric aircon one degree warmer or cooler, within limits set by a parent. Built around a Seeed XIAO ESP32-C6. The design and every decision behind it are in [docs/design.md](docs/design.md).

## Layout

- `dimensions.toml`: mechanical source of truth shared by the PCB and the enclosure.
- `firmware/core`: setpoint logic and the Mitsubishi 144-bit encoder and decoder. Plain `no_std` Rust, tested on the host.
- `firmware/device`: ESP32-C6 binaries on esp-hal 1.2, `remote` and `capture`.
- [Enclosure](enclosure/README.md) explains the FreeCAD model, printing and fit checks.
- [PCB](hardware/README.md) shows the KiCad layout and explains how to prepare the board for fabrication and assembly.

## Commands

```sh
# Core logic tests (host)
cd firmware/core && cargo test

# Build and flash (needs the riscv32imac-unknown-none-elf target and espflash)
cd firmware/device
cargo run --release --bin capture   # print frames from the original remote
cargo run --release --bin remote    # the remote itself

# Enclosure: writes enclosure/build/{*.step,*.stl,easy-remote.FCStd}
/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd enclosure/build.py
```
