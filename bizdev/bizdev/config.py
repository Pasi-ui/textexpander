import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def load(name):
    with open(os.path.join(ROOT, "config", name), encoding="utf-8") as f:
        return json.load(f)
def businesses():
    return load("businesses.json")
def senders():
    return load("senders.json")
def db_path():
    return os.environ.get("BIZDEV_DB", os.path.join(ROOT, "data", "crm.sqlite"))
