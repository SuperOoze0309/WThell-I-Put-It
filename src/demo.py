"""
Super Ooze Lab :: tiny CLI object memory

Commands:
  add      Record where you saw an object
  find     Find an object's last known location
  history  Show all sightings of an object
  list     Show observations (optionally filtered by object)
  recent   Show the most recent N observations
  stats    Show memory statistics
  help     Show detailed help for a command
"""

import json
import os
import sys
from datetime import datetime

# --- config ----------------------------------------------------------------

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_FILE = os.path.join(PROJECT_ROOT, "examples", "sample_memory.json")

# --- file I/O --------------------------------------------------------------

def load_memory():
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_memory(records):
    os.makedirs(os.path.dirname(MEMORY_FILE), exist_ok=True)
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
        f.write("\n")

# --- helpers ---------------------------------------------------------------

def confidence_phrase(conf):
    if conf >= 0.9:
        return "was last seen"
    if conf >= 0.7:
        return "was probably last seen"
    if conf >= 0.5:
        return "may have been last seen"
    return "was maybe last seen"


def fmt_record(r):
    """Format a single record as one line."""
    obj = r.get("object", "?")
    loc = r.get("location", "?")
    ts  = r.get("timestamp", "?")
    c   = r.get("confidence", "?")
    note = r.get("note", "")
    line = f"  [{ts}]  {obj} @ {loc}  (confidence: {c})"
    if note:
        line += f"  -- {note}"
    return line


def require_nonempty(value, label):
    if not value or not value.strip():
        print(f"Error: {label} must not be empty.")
        sys.exit(1)

# --- commands --------------------------------------------------------------

def cmd_add(args):
    if len(args) < 3:
        print('Usage: python src/demo.py add "<object>" "<location>" <confidence> "<note>"')
        sys.exit(1)

    obj_name = args[0].strip()
    location = args[1].strip()
    note     = args[3].strip() if len(args) > 3 else ""

    require_nonempty(obj_name, "object name")
    require_nonempty(location, "location")

    try:
        confidence = float(args[2])
        if not 0.0 <= confidence <= 1.0:
            raise ValueError
    except ValueError:
        print("Error: confidence must be a number between 0.0 and 1.0")
        sys.exit(1)

    record = {
        "object":     obj_name,
        "location":   location,
        "timestamp":  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "confidence": confidence,
        "source":     "manual_cli",
        "note":       note,
    }

    records = load_memory()
    records.append(record)
    save_memory(records)

    print(f"  [ok]  {obj_name} @ {location}  (confidence: {confidence})")
    if note:
        print(f"        note: {note}")


def cmd_find(args):
    if len(args) < 1:
        print('Usage: python src/demo.py find "<object>"')
        sys.exit(1)

    query   = args[0].lower()
    records = load_memory()
    matches = [r for r in records if r.get("object", "").lower() == query]

    if not matches:
        print(f"  I don't remember seeing {args[0]} anywhere. :(")
        return

    latest = matches[-1]
    conf   = latest["confidence"]

    print(f"  {latest['object']} {confidence_phrase(conf)} @ {latest['location']}.")
    print(f"  (recorded {latest['timestamp']}, confidence: {conf})")
    if latest.get("note"):
        print(f"  note: {latest['note']}")

    # show total sighting count
    count = len(matches)
    if count > 1:
        times = "time" if count == 1 else "times"
        print(f"  (seen {count} {times} total)")


def cmd_history(args):
    if len(args) < 1:
        print('Usage: python src/demo.py history "<object>"')
        sys.exit(1)

    query   = args[0].lower()
    records = load_memory()
    matches = [r for r in records if r.get("object", "").lower() == query]

    if not matches:
        print(f"  No records for {args[0]}.")
        return

    print(f"  History for {matches[0]['object']} ({len(matches)} sightings):")
    print("")
    for r in matches:
        print(fmt_record(r))


def cmd_list(args):
    records = load_memory()

    # optional filter
    if args:
        query   = args[0].lower()
        records = [r for r in records if r.get("object", "").lower() == query]
        if not records:
            print(f"  No observations for {args[0]}.")
            return
        label = args[0]
    else:
        label = "total"

    print(f"  {len(records)} observation(s) for {label}:")
    print("")
    for r in records:
        print(fmt_record(r))


def cmd_recent(args):
    n = 5
    if args:
        try:
            n = int(args[0])
            if n < 1:
                raise ValueError
        except ValueError:
            print("Error: please provide a positive number (e.g. recent 10)")
            sys.exit(1)

    records = load_memory()
    if not records:
        print("  No observations yet.")
        return

    recent = records[-n:] if len(records) >= n else records
    print(f"  Most recent {len(recent)} observation(s):")
    print("")
    for r in reversed(recent):
        print(fmt_record(r))


def cmd_stats(_args):
    records = load_memory()

    if not records:
        print("  Memory is empty.")
        return

    total   = len(records)
    objects = {}
    for r in records:
        obj = r.get("object", "?")
        objects[obj] = objects.get(obj, 0) + 1

    unique     = len(objects)
    most_seen  = max(objects, key=objects.get)
    most_count = objects[most_seen]
    latest_obj = records[-1].get("object", "?")

    print(f"  Total observations : {total}")
    print(f"  Unique objects      : {unique}")
    print(f"  Most seen           : {most_seen} ({most_count}x)")
    print(f"  Latest object       : {latest_obj}")
    print("")
    print("  Objects tracked:")
    for obj in sorted(objects, key=objects.get, reverse=True):
        print(f"    {obj:20s}  {objects[obj]}x")


def cmd_help(args):
    if args:
        command = args[0].lower()
        help_map = {
            "add": (
                'python src/demo.py add "<object>" "<location>" <confidence> "<note>"',
                'Record a new observation.',
                '  python src/demo.py add "keys" "entry table" 0.91 "next to the cat treats"',
            ),
            "find": (
                'python src/demo.py find "<object>"',
                "Find an object's most recent location (case-insensitive).",
                '  python src/demo.py find "apple pencil"',
            ),
            "history": (
                'python src/demo.py history "<object>"',
                "Show every observation for a specific object.",
                '  python src/demo.py history "keys"',
            ),
            "list": (
                'python src/demo.py list [object]',
                "List observations. Optionally filter by object name.",
                '  python src/demo.py list\n  python src/demo.py list "Apple Pencil"',
            ),
            "recent": (
                'python src/demo.py recent [n]',
                "Show the most recent N observations (default 5).",
                '  python src/demo.py recent 10',
            ),
            "stats": (
                'python src/demo.py stats',
                "Show memory statistics: totals, unique objects, frequency.",
                '  python src/demo.py stats',
            ),
        }
        if command in help_map:
            usage, desc, example = help_map[command]
            print(f"  {desc}")
            print("")
            print(f"  Usage:   {usage}")
            print(f"  Example: {example}")
        else:
            print(f"  Unknown command: {command}")
    else:
        print("Super Ooze Lab :: object memory CLI")
        print("")
        print("Commands:")
        print('  add      Record where you saw an object')
        print('  find     Find an object\'s last known location')
        print('  history  Show all sightings of an object')
        print('  list     Show observations (optionally filtered)')
        print('  recent   Show the most recent N observations')
        print('  stats    Show memory statistics')
        print('  help     Show detailed help for a command')
        print("")
        print('Run  python src/demo.py help <command>  for details.')

# --- dispatch --------------------------------------------------------------

COMMANDS = {
    "add":     cmd_add,
    "find":    cmd_find,
    "history": cmd_history,
    "list":    cmd_list,
    "recent":  cmd_recent,
    "stats":   cmd_stats,
    "help":    cmd_help,
}


def main():
    if len(sys.argv) < 2:
        cmd_help([])
        return

    command = sys.argv[1].lower()
    args    = sys.argv[2:]

    func = COMMANDS.get(command)
    if func:
        func(args)
    else:
        print(f"Unknown command: {command}")
        print("")
        cmd_help([])


if __name__ == "__main__":
    main()
