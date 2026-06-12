"""
Super Ooze Lab :: tiny CLI object memory

Commands:
  add      Record where you saw an object
  find     Find an object's last known location
  history  Show all sightings of an object
  list     Show observations (optionally filtered by object name)
  recent   Show the most recent N observations
  stats    Show memory statistics
  help     Show detailed help for a command
  import   Import demo data from JSON into SQLite
"""

import json
import os
import sys
from datetime import datetime

# --- config ----------------------------------------------------------------

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMORY_FILE = os.path.join(PROJECT_ROOT, "examples", "sample_memory.json")

# Try to import backend database for SQLite-backed commands
try:
    sys.path.insert(0, os.path.join(PROJECT_ROOT, "backend"))
    import database as db
    _HAS_BACKEND = True
except ImportError:
    _HAS_BACKEND = False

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
    obj  = r.get("object_name", "?")
    loc  = r.get("location_hint", "?")
    ts   = r.get("timestamp", "?")
    c    = r.get("confidence", "?")
    notes = r.get("notes", "")
    line = f"  [{ts}]  {obj} @ {loc}  (confidence: {c})"
    if notes:
        line += f"  -- {notes}"
    return line


def require_nonempty(value, label):
    if not value or not value.strip():
        print(f"Error: {label} must not be empty.")
        sys.exit(1)

# --- commands --------------------------------------------------------------

def cmd_add(args):
    if len(args) < 3:
        print('Usage: python src/demo.py add "<object_name>" "<location_hint>" <confidence> "<notes>"')
        sys.exit(1)

    obj_name = args[0].strip()
    location = args[1].strip()
    notes    = args[3].strip() if len(args) > 3 else ""

    require_nonempty(obj_name, "object name")
    require_nonempty(location, "location hint")

    try:
        confidence = float(args[2])
        if not 0.0 <= confidence <= 1.0:
            raise ValueError
    except ValueError:
        print("Error: confidence must be a number between 0.0 and 1.0")
        sys.exit(1)

    record = {
        "object_name":  obj_name,
        "object_type":  "unknown",
        "location_hint": location,
        "camera_id":    "manual_cli",
        "confidence":   confidence,
        "timestamp":    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "image_path":   "",
        "bbox":         None,
        "status":       "observed",
        "notes":        notes,
    }

    # write to JSON file
    records = load_memory()
    records.append(record)
    save_memory(records)

    # also write to SQLite if available
    if _HAS_BACKEND:
        try:
            db.init_db(migrate_json=False)
            db.add_observation(record)
        except Exception:
            pass  # backend not running or not set up

    print(f"  [ok]  {obj_name} @ {location}  (confidence: {confidence})")
    if notes:
        print(f"        notes: {notes}")


def cmd_find(args):
    if len(args) < 1:
        print('Usage: python src/demo.py find "<object_name>"')
        sys.exit(1)

    query   = args[0].lower()
    records = load_memory()
    matches = [r for r in records if r.get("object_name", "").lower() == query]

    if not matches:
        print(f"  I don't remember seeing {args[0]} anywhere. :(")
        return

    latest = matches[-1]
    conf   = latest["confidence"]

    print(f"  {latest['object_name']} {confidence_phrase(conf)} @ {latest['location_hint']}.")
    print(f"  (recorded {latest['timestamp']}, confidence: {conf})")
    if latest.get("notes"):
        print(f"  notes: {latest['notes']}")

    count = len(matches)
    if count > 1:
        print(f"  (seen {count} times total)")


def cmd_history(args):
    if len(args) < 1:
        print('Usage: python src/demo.py history "<object_name>"')
        sys.exit(1)

    query   = args[0].lower()
    records = load_memory()
    matches = [r for r in records if r.get("object_name", "").lower() == query]

    if not matches:
        print(f"  No records for {args[0]}.")
        return

    print(f"  History for {matches[0]['object_name']} ({len(matches)} sightings):")
    print("")
    for r in matches:
        print(fmt_record(r))


def cmd_list(args):
    records = load_memory()

    if args:
        query   = args[0].lower()
        records = [r for r in records if r.get("object_name", "").lower() == query]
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
        obj = r.get("object_name", "?")
        objects[obj] = objects.get(obj, 0) + 1

    unique     = len(objects)
    most_seen  = max(objects, key=objects.get)
    most_count = objects[most_seen]
    latest_obj = records[-1].get("object_name", "?")

    print(f"  Total observations : {total}")
    print(f"  Unique objects      : {unique}")
    print(f"  Most seen           : {most_seen} ({most_count}x)")
    print(f"  Latest object       : {latest_obj}")
    print("")
    print("  Objects tracked:")
    for obj in sorted(objects, key=objects.get, reverse=True):
        print(f"    {obj:20s}  {objects[obj]}x")


def cmd_import(_args):
    """Import demo data from examples/sample_memory.json into SQLite database."""
    if not _HAS_BACKEND:
        print("  Error: backend/database.py not found. Is the backend installed?")
        print("  Run:  cd backend && pip install -r requirements.txt")
        sys.exit(1)

    try:
        db.init_db(migrate_json=True)
        stats = db.get_stats()
        print(f"  Import complete.")
        print(f"  Total observations: {stats['total']}")
        print(f"  Unique objects: {stats['unique_objects']}")
    except Exception as e:
        print(f"  Import failed: {e}")
        sys.exit(1)


def cmd_help(args):
    if args:
        command = args[0].lower()
        help_map = {
            "add": (
                'python src/demo.py add "<object_name>" "<location_hint>" <confidence> "<notes>"',
                'Record a new observation.',
                '  python src/demo.py add "keys" "entry table" 0.91 "next to the cat treats"',
            ),
            "find": (
                'python src/demo.py find "<object_name>"',
                "Find an object's most recent location (case-insensitive).",
                '  python src/demo.py find "apple pencil"',
            ),
            "history": (
                'python src/demo.py history "<object_name>"',
                "Show every observation for a specific object.",
                '  python src/demo.py history "keys"',
            ),
            "list": (
                'python src/demo.py list [object_name]',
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
            "import": (
                'python src/demo.py import',
                "Import demo data from examples/sample_memory.json into SQLite database.",
                '  python src/demo.py import',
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
        print("  add      Record where you saw an object")
        print("  find     Find an object's last known location")
        print("  history  Show all sightings of an object")
        print("  list     Show observations (optionally filtered)")
        print("  recent   Show the most recent N observations")
        print("  stats    Show memory statistics")
        print("  import   Import demo data into SQLite database")
        print("  help     Show detailed help for a command")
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
    "import":  cmd_import,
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
