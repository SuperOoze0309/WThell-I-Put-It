from datetime import datetime

memory = []

def observe_object(name, location, note=""):
    record = {
        "name": name.lower(),
        "location": location,
        "note": note,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    memory.append(record)
    print(f"Observed: {name} at {location}")

def find_object(name):
    name = name.lower()
    matches = [item for item in memory if item["name"] == name]

    if not matches:
        print(f"I don't remember seeing {name}.")
        return

    latest = matches[-1]
    print(f"{name} was last seen at {latest['location']} at {latest['time']}.")
    if latest["note"]:
        print(f"Note: {latest['note']}")

if __name__ == "__main__":
    observe_object("Apple Pencil", "desk, under the notebook", "partially covered by paper")
    observe_object("keys", "entry table", "next to the cat treats")
    observe_object("Apple Pencil", "sofa", "near the black backpack")

    print()
    find_object("Apple Pencil")
    find_object("wallet")