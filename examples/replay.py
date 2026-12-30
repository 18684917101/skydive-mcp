"""Replay synthetic AX samples through the production matcher, entirely offline."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import observation

# Fictional flights, airports and gates for a departure board exercise.
FLIGHTS = [
    ("SD101", "HND", "Tokyo", "C17"),
    ("SD204", "PVG", "Shanghai", "B09"),
    ("SD318", "ICN", "Seoul", "A24"),
    ("SD422", "SIN", "Singapore", "D08"),
    ("SD507", "BKK", "Bangkok", "E32"),
    ("SD615", "HKG", "Hong Kong", "C11"),
    ("SD728", "KIX", "Osaka", "B21"),
]


def replay(missing):
    rules = [{"name": code, "match_all": [code, "Gate"]} for code, *_ in FLIGHTS]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        run_id = "sky-" + "0" * 32
        record = {
            "run_id": run_id,
            "status": "ended",
            "observation": {"state": "ready"},
        }
        session = observation.Session(root, run_id, {"checkpoints": rules})
        for i, (code, airport, city, gate) in enumerate(FLIGHTS):
            sample = {
                "bundle_id": "org.example.Flights",
                "window_id": 12 + i % 2,
                "title": "Departures",
                "source": "ax",
                "text": f"{code} · {city} ({airport}) · Gate {gate}",
                "loading": False,
            }
            if missing and i == 3:
                sample = {"error": "window_changed"}
            session.record(sample)
            session.record(sample)
        report, _ = observation.read(root, record, "result", include_excerpt=True)
        assert report["progress"] == {"total": 7, "observed": 6 if missing else 7}
        assert report["verified"] is False
        assert report["execution"] == "ended"
        print(report["execution"], report["coverage"], report["progress"])
        for step in report["checkpoints"]:
            step.pop("first_seen_at", None)
            print("  ", step.get("excerpt", step["name"] + " · missing"))
        return {
            k: report[k]
            for k in ("execution", "coverage", "verified", "progress", "checkpoints")
        }


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true", help="Check the HTML fixture")
    cli.add_argument("--update", action="store_true", help="Replace embedded data")
    args = cli.parse_args()
    result = [replay(False), replay(True)]
    if args.check or args.update:
        html = HERE / "replay.html"
        before, rest = html.read_text().split(
            '<script type="application/json" id="fixture">'
        )
        data, after = rest.split("</script>", 1)
        if args.update:
            fresh = json.dumps(result, ensure_ascii=False, indent=2).replace(
                "<", "\\u003c"
            )
            html.write_text(
                before
                + '<script type="application/json" id="fixture">'
                + fresh
                + "</script>"
                + after
            )
        elif json.loads(data) != result:
            raise SystemExit("Run examples/replay.py --update to refresh replay.html")


if __name__ == "__main__":
    main()
