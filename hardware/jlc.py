#!/usr/bin/env python3
"""Build the JLCPCB order files into hardware/fab/.

    python3 hardware/jlc.py

  easy-remote-gerbers.zip   Gerbers + Excellon drill (PTH/NPTH separate) for the PCB order
  easy-remote-bom.csv       JLC assembly BOM: Comment, Designator, Footprint, LCSC Part #
  easy-remote-cpl.csv       JLC placement file: Designator, Mid X, Mid Y, Layer, Rotation (mm)

Only fitted parts with an LCSC number go to JLC (all on the top side). Hand-soldered parts (XIAO, IR LED, receiver,
switches, battery) and do-not-populate parts are left out. Check rotations in JLC's placement preview before ordering.
"""

import csv, os, shutil, subprocess, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PCB, SCH = os.path.join(HERE, "easy-remote.kicad_pcb"), os.path.join(HERE, "easy-remote.kicad_sch")
OUT = os.path.join(HERE, "fab")
CLI = shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
LAYERS = "F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts"


def run(*args):
    subprocess.run([CLI, *args], check=True, capture_output=True, text=True)


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    with tempfile.TemporaryDirectory() as tmp:
        # PCB order: gerbers and drill files, zipped flat
        g = os.path.join(tmp, "gerbers") + os.sep
        os.makedirs(g)
        run("pcb", "export", "gerbers", "--layers", LAYERS, "--subtract-soldermask", "--check-zones", "-o", g, PCB)
        run("pcb", "export", "drill", "--format", "excellon", "--excellon-separate-th", "--generate-map",
            "--map-format", "gerberx2", "-o", g, PCB)
        with zipfile.ZipFile(os.path.join(OUT, "easy-remote-gerbers.zip"), "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(os.listdir(g)):
                z.write(os.path.join(g, name), name)

        # Assembly BOM: fitted parts that carry an LCSC number, grouped by part
        raw = os.path.join(tmp, "bom.csv")
        run("sch", "export", "bom", "--fields", "Reference,Value,Footprint,LCSC", "--exclude-dnp",
            "--ref-range-delimiter", "", "-o", raw, SCH)
        groups = {}
        with open(raw, newline="") as f:
            for row in csv.DictReader(f):
                if not row["LCSC"].strip():
                    continue
                key = (row["Value"], row["Footprint"].split(":")[-1], row["LCSC"].strip())
                groups.setdefault(key, []).append(row["Reference"])
        jlc = set()
        with open(os.path.join(OUT, "easy-remote-bom.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
            for (value, fp, lcsc), refs in sorted(groups.items(), key=lambda kv: kv[1][0]):
                w.writerow([value, ",".join(refs), fp, lcsc])
                jlc.update(refs)

        # Placement for exactly those parts
        pos = os.path.join(tmp, "pos.csv")
        run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-dnp", "-o", pos, PCB)
        with open(pos, newline="") as f, open(os.path.join(OUT, "easy-remote-cpl.csv"), "w", newline="") as o:
            w = csv.writer(o)
            w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
            placed = set()
            for row in csv.DictReader(f):
                if row["Ref"] in jlc:
                    w.writerow([row["Ref"], f"{float(row['PosX']):.4f}mm", f"{float(row['PosY']):.4f}mm",
                                row["Side"].capitalize(), f"{float(row['Rot']) % 360:.0f}"])
                    placed.add(row["Ref"])
    missing = jlc - placed
    print(f"{len(jlc)} parts for JLC assembly in {len(groups)} BOM lines" + (f"; missing from board: {sorted(missing)}" if missing else ""))
    print("wrote", ", ".join(sorted(os.listdir(OUT))))


if __name__ == "__main__":
    main()
