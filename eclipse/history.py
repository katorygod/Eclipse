import json
import os
import time
from datetime import datetime

from PIL import Image

from . import config

LIMIT = 30


def _folder():
    return config.APP_DIR / "history"


def load():
    """Read the persisted history; missing or broken entries are skipped."""
    try:
        data = json.loads((config.APP_DIR / "history.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    folder = _folder()
    items = []
    for rec in data[:LIMIT]:
        try:
            when = datetime.fromisoformat(rec["time"])
            if rec["kind"] == "text":
                items.append({"kind": "text", "text": rec["text"], "time": when})
            else:
                files = (rec["file"], rec["thumb"])
                image = Image.open(folder / files[0])
                image.load()
                thumb = Image.open(folder / files[1])
                thumb.load()
                item = {
                    "kind": "image",
                    "image": image,
                    "thumb": thumb,
                    "size": tuple(rec.get("size", image.size)),
                    "time": when,
                    "_files": files,
                }
                if "key" in rec:
                    item["key"] = rec["key"]
                items.append(item)
        except Exception:
            continue
    return items


def save(items):
    """Write history.json and its image files; images are capped copies, not originals."""
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    records = []
    used = set()
    for item in items:
        rec = {"kind": item["kind"], "time": item["time"].isoformat(timespec="seconds")}
        if item["kind"] == "text":
            rec["text"] = item["text"]
        else:
            files = item.get("_files")
            if not files or not all((folder / name).exists() for name in files):
                stem = f"{int(time.time() * 1000)}_{len(records)}"
                files = (f"{stem}.png", f"{stem}_t.png")
                item["image"].save(folder / files[0])
                item["thumb"].save(folder / files[1])
                item["_files"] = files
            rec.update(file=files[0], thumb=files[1], size=list(item["size"]))
            if "key" in item:
                rec["key"] = item["key"]
            used.update(files)
        records.append(rec)
    path = config.APP_DIR / "history.json"
    tmp = path.with_name("history.json.tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False), "utf-8")
    os.replace(tmp, path)
    for old in folder.iterdir():
        if old.suffix == ".png" and old.name not in used:
            old.unlink(missing_ok=True)
