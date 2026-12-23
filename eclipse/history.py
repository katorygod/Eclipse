import json
import os
import time
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import config

LIMIT = 30


def _folder():
    return config.APP_DIR / "history"


def make_image_entry(image, meta=None, key=None, when=None):
    """History entry with capped image copy and optional editable-layer metadata."""
    thumb = image.copy()
    thumb.thumbnail((96, 96))
    kept = image.copy()
    kept.thumbnail((512, 512))  # shortcut: thumbnails only, full-res would eat memory
    entry = {
        "kind": "image",
        "image": kept,
        "thumb": thumb,
        "size": image.size,
        "time": when or datetime.now(),
    }
    if key:
        entry["key"] = key
    if meta is not None:
        entry["edit"] = meta
    return entry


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
                if "edit" in rec:
                    try:
                        edit_name = rec["edit"]
                        meta = json.loads((folder / edit_name).read_text("utf-8"))
                        base_name = meta.pop("base_file")
                        base = Image.open(folder / base_name)
                        base.load()
                        meta["base"] = base
                        item["edit"] = meta
                        item["_edit_files"] = (edit_name, base_name)
                    except Exception:
                        item.pop("edit", None)
                        item.pop("_edit_files", None)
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
            edit = item.get("edit")
            edit_files = item.get("_edit_files")
            if edit and not (
                edit_files and all((folder / name).exists() for name in edit_files)
            ):
                stem = Path(files[0]).stem
                json_name = f"{stem}_edit.json"
                base_name = f"{stem}_base.png"
                edit["base"].save(folder / base_name)
                meta = {
                    k: v for k, v in edit.items() if k not in ("base", "_edit_files")
                }
                meta["base_file"] = base_name
                (folder / json_name).write_text(
                    json.dumps(meta, ensure_ascii=False), "utf-8"
                )
                edit_files = (json_name, base_name)
                item["_edit_files"] = edit_files
            if edit_files:
                rec["edit"] = edit_files[0]
                used.update(edit_files)
        records.append(rec)
    path = config.APP_DIR / "history.json"
    tmp = path.with_name("history.json.tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False), "utf-8")
    os.replace(tmp, path)
    for old in folder.iterdir():
        if old.suffix in (".png", ".json") and old.name not in used:
            old.unlink(missing_ok=True)


def _flatten(image, bg):
    if image.mode == "RGBA" or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        flat = Image.new("RGB", rgba.size, bg)
        flat.paste(rgba, mask=rgba.split()[3])
        return flat
    return image.convert("RGB")


def combine(items, orientation="vertical", gap=16, bg=(10, 10, 10)):
    """Stitch 2+ history images vertically or horizontally with a pixel gap."""
    images = []
    for item in items:
        if item.get("kind") != "image":
            raise ValueError("Склеивать можно только изображения")
        images.append(_flatten(item["image"], bg))
    if len(images) < 2:
        raise ValueError("Нужно выбрать минимум 2 скриншота")
    if orientation not in ("vertical", "horizontal"):
        raise ValueError("Неизвестное направление склейки")
    gap = max(0, int(gap))
    if orientation == "vertical":
        width = max(img.width for img in images)
        height = sum(img.height for img in images) + gap * (len(images) - 1)
        out = Image.new("RGB", (width, height), bg)
        y = 0
        for img in images:
            out.paste(img, ((width - img.width) // 2, y))
            y += img.height + gap
        return out
    height = max(img.height for img in images)
    width = sum(img.width for img in images) + gap * (len(images) - 1)
    out = Image.new("RGB", (width, height), bg)
    x = 0
    for img in images:
        out.paste(img, (x, (height - img.height) // 2))
        x += img.width + gap
    return out
