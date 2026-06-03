from datetime import datetime

memory = []


def observe_object(name, location, confidence=0.85, note=""):
    record = {
        "name": name.lower(),
        "location": location,
        "confidence": confidence,
        "note": note,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    memory.append(record)
    print(f"  [obs] {name} @ {location}  (confidence: {confidence})")


def find_object(name):
    name = name.lower()
    matches = [item for item in memory if item["name"] == name]

    if not matches:
        print(f"  I don't remember seeing {name} anywhere. :(")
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

    print(f"  {name} {phrase} @ {loc}.")
    print(f"  (recorded {latest['time']}, confidence: {conf})")

    if latest["note"]:
        print(f"  note: {latest['note']}")


# -- Demo run --
if __name__ == "__main__":
    print("=== Super Ooze Lab :: object memory demo ===\n")

    # Simulate a few observations with different confidence levels
    observe_object("Apple Pencil", "desk, under the notebook",
                   confidence=0.86, note="partially covered by paper")
    observe_object("keys", "entry table",
                   confidence=0.91, note="next to the cat treats")
    observe_object("water bottle", "kitchen counter",
                   confidence=0.94, note="next to the coffee machine")
    observe_object("Apple Pencil", "sofa",
                   confidence=0.78, note="near the black backpack")
    observe_object("keys", "bathroom shelf",
                   confidence=0.52, note="might have been moved by the cat")

    print("")

    # Look up a few objects
    find_object("Apple Pencil")
    print("")
    find_object("keys")
    print("")
    find_object("wallet")
