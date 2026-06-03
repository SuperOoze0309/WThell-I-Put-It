"""
Super Ooze Lab :: tiny CLI object memory

Usage:
  python src/demo.py add "<object>" "<location>" <confidence> "<note>"
  python src/demo.py find "<object>"
  python src/demo.py list

Examples:
  python src/demo.py add "Apple Pencil" "sofa" 0.78 "near the black backpack"
  python src/demo.py find "apple pencil"
  python src/demo.py list
"""

import json
import os
import sys
from datetime import datetime

# Path to the memory file, relative to the project root
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_FILE = os.path.join(PROJECT_ROOT, "examples", "sample_memory.json")


def load_memory():
    """Read the memory file. Return empty list if it doesn't exist or is invalid."""
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_memory(records):
    """Write records to the memory file."""
    os.makedirs(os.path.dirname(MEMORY_FILE), exist_ok=True)
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
        f.write("\n")


def cmd_add(args):
    """Add a new observation to memory."""
    if len(args) < 3:
        print('Usage: python src/demo.py add "<object>" "<location>" <confidence> "<note>"')
        sys.exit(1)

    obj_name = args[0]
    location = args[1]
    note = args[3] if len(args) > 3 else ""

    try:
        confidence = float(args[2])
        if not 0.0 <= confidence <= 1.0:
            raise ValueError
    except ValueError:
        print("Error: confidence must be a number between 0.0 and 1.0")
        sys.exit(1)

    record = {
        "object": obj_name,
        "location": location,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "confidence": confidence,
        "source": "manual_cli",
        "note": note,
    }

    records = load_memory()
    records.append(record)
    save_memory(records)

    print(f"  [ok]  {obj_name} @ {location}  (confidence: {confidence})")
    if note:
        print(f"        note: {note}")


def cmd_find(args):
    """Find the most recent observation of an object (case-insensitive)."""
    if len(args) < 1:
        print('Usage: python src/demo.py find "<object>"')
        sys.exit(1)

    query = args[0].lower()
    records = load_memory()

    matches = [r for r in records if r.get("object", "").lower() == query]

    if not matches:
        print(f"  I don't remember seeing {args[0]} anywhere. :(")
        return

    latest = matches[-1]
    loc = latest["location"]
    conf = latest["confidence"]

    if conf >= 0.9:
        phrase = "was last seen"
    elif conf >= 0.7:
        phrase = "was probably last seen"
    elif conf >= 0.5:
        phrase = "may have been last seen"
    else:
        phrase = "was maybe last seen"

    print(f"  {latest['object']} {phrase} @ {loc}.")
    print(f"  (recorded {latest['timestamp']}, confidence: {conf})")

    if latest.get("note"):
        print(f"  note: {latest['note']}")


def cmd_list(_args):
    """List all observations in memory."""
    records = load_memory()

    if not records:
        print("  No observations yet.")
        return

    print(f"  {len(records)} observation(s):")
    print("")
    for r in records:
        obj = r.get("object", "?")
        loc = r.get("location", "?")
        ts = r.get("timestamp", "?")
        conf = r.get("confidence", "?")
        note = r.get("note", "")
        line = f"  [{ts}]  {obj} @ {loc}  (confidence: {conf})"
        if note:
            line += f"  -- {note}"
        print(line)


def print_usage():
    print("Super Ooze Lab :: object memory CLI")
    print("")
    print("Usage:")
    print('  python src/demo.py add "<object>" "<location>" <confidence> "<note>"')
    print('  python src/demo.py find "<object>"')
    print("  python src/demo.py list")
    print("")
    print("Examples:")
    print('  python src/demo.py add "Apple Pencil" "sofa" 0.78 "near the black backpack"')
    print('  python src/demo.py find "apple pencil"')
    print("  python src/demo.py list")


def main():
    if len(sys.argv) < 2:
        print_usage()
        return

    command = sys.argv[1].lower()
    args = sys.argv[2:]

    if command == "add":
        cmd_add(args)
    elif command == "find":
        cmd_find(args)
    elif command == "list":
        cmd_list(args)
    else:
        print(f"Unknown command: {command}")
        print("")
        print_usage()


if __name__ == "__main__":
    main()
