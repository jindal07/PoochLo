"""Generates data/seed/work_orders.json: SIMULATED maintenance history for the demo plant.

    python3 data/seed/build_work_orders.py

Deterministic (fixed seed). Dates are stored as "days ago", so the history stays recent whenever
it is loaded. The mix is designed, not observed: 10 faults fixed at the second attempt, 2 at the
third and 14 first time, which gives a baseline first-time-fix rate of 26/40 = 65%. One extra
work order (C2, E-47, 4 days ago) is the open thread the demo picks up.
"""
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
CAT = json.loads((HERE / "fault_catalogue.json").read_text())
rng = random.Random(20261206)

PAIRS = [("C1", "E-12"), ("C1", "E-31"), ("C1", "E-47"), ("C2", "E-12"), ("C2", "E-31"), ("CNC-3", "SP-21"),
         ("CNC-3", "CL-05"), ("CV-L3", "OL-2"), ("CV-L3", "TRK"), ("P4", "CAV"), ("P4", "SEAL")]
SLOTS = [58, 40, 22]  # first day of each window, in days ago; windows are far enough apart that
                      # a root fix in one is never within 7 days of the next incident
TECHS = ["Ramesh", "Suresh", "Ravi", "Anil"]


def step(asset, fault, kind, days_ago, tech, incident):
    c = CAT[fault]
    return {
        "incident": incident, "asset": asset, "fault": fault, "kind": kind, "days_ago": days_ago,
        "hour": rng.choice([7, 9, 11, 14, 16, 19, 22]), "minute": rng.choice([5, 20, 35, 50]),
        "duration_min": rng.randint(10, 25) if kind == "quick" else rng.randint(35, 110),
        "tech": tech,
        "title": f"[{fault}] {asset}: {c['name']}",
        "description": f"{asset} stopped with {fault} ({c['name'].lower()}). Raised by {tech}.",
        "resolution": c[kind],
    }


orders = []
# The thread the demo follows, fixed by hand. C2 has two cooler fan motors (M2A, M2B).
orders += [
    step("C2", "E-47", "quick", 30, "Ramesh", "C2-E47-nov"),
    step("C2", "E-47", "root", 26, "Ramesh", "C2-E47-nov"),
    step("C2", "E-47", "quick", 4, "Suresh", "C2-E47-now"),
]
orders[1]["resolution"] = "Replaced the bearing BRG-6205 on cooling fan motor M2A; the fan was running slow. Cooler fins were not the cause."
orders[1]["duration_min"] = 45
orders[2]["resolution"] = "Cleaned the cooler fins and reset. Did not check the fan motors."

slots = [(a, f, s) for (a, f) in PAIRS for s in SLOTS]
rng.shuffle(slots)
patterns = ["QR"] * 9 + ["QQR"] * 2 + ["R"] * 14
rng.shuffle(patterns)
for n, (pattern, (asset, fault, slot)) in enumerate(zip(patterns, slots)):
    day = slot - rng.randint(0, 2)
    incident = f"{asset}-{fault}-{n:02d}"
    tech = rng.choice(TECHS)
    for i, k in enumerate(pattern):
        orders.append(step(asset, fault, "quick" if k == "Q" else "root", day, tech if i == 0 else rng.choice(TECHS), incident))
        day -= rng.randint(2, 3)  # the fault comes back two or three days after a quick fix

orders.sort(key=lambda o: (-o["days_ago"], o["hour"]))
(HERE / "work_orders.json").write_text(json.dumps(orders, indent=1, ensure_ascii=False) + "\n")

matured = [o for o in orders if o["days_ago"] > 7]
ftf = sum(1 for o in matured if o["kind"] == "root")
print(f"{len(orders)} work orders; matured {len(matured)}; first-time fixed {ftf}; baseline FTFR {ftf}/{len(matured)} = {ftf / len(matured):.0%}")
