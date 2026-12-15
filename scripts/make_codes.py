"""Make each patient's check-in QR code from aura/patients.json (pip install segno).

The code holds only the destination and an ID, never the patient's name.
"""
import json
from pathlib import Path

import segno

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "codes"
OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.glob("*.png"):
    old.unlink()
for patient, entry in json.loads((ROOT / "aura" / "patients.json").read_text()).items():
    path = OUT / f"{patient}_{entry['name']}_{entry['stops'].replace('+', '-then-')}.png"
    segno.make(f"AURA:DEST:{entry['stops']}:{patient}", error="m", micro=False).save(str(path), scale=24, border=4)
    print(path.relative_to(ROOT))

# a code AURA must refuse, for demonstrations
segno.make("AURA:DEST:Z:P999", error="m", micro=False).save(str(OUT / "not_a_patient.png"), scale=24, border=4)
print((OUT / "not_a_patient.png").relative_to(ROOT))
