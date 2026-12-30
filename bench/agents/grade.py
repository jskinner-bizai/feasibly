"""Grade a roster an agent wrote. Usage: python grade.py cafe answer.json"""

import json
import pathlib
import sys

from feasibly import check

here = pathlib.Path(__file__).parent
job, file = sys.argv[1], pathlib.Path(sys.argv[2])
if file.suffix != ".json":
    sys.exit(f"{file.name} is prose. Apply each change it suggests to the '{job}' problem and solve that instead.")
answer = json.loads(file.read_text())
c = check(json.loads((here / "truth.json").read_text())[job], answer)
print("valid" if c["valid"] else f"breaks {len(c['violations'])} rules")
for v in c["violations"]:
    print(" -", v["text"])
if job == "sick-call":
    old = json.loads((here / "sick-call-previous.json").read_text())["assignments"]
    new = answer.get("plan", answer)["assignments"]
    print("assignments changed:", sum(len(set(old[s]) ^ set(new.get(s, []))) for s in old), "(fewest possible is 10)")
