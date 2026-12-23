import json
import os
from pathlib import Path


def _app_dir():
    base = os.environ.get("APPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Eclipse"


APP_DIR = _app_dir()
PATH = APP_DIR / "config.json"

PANEL_TOOLS = (
    ("select", "Выбор"),
    ("arrow", "Стрелка"),
    ("rect", "Рамка"),
    ("brush", "Кисть"),
    ("highlighter", "Маркер"),
    ("text", "Текст"),
    ("blur", "Мозаика"),
    ("gaussian", "Блюр"),
    ("ellipse", "Круг"),
    ("lasso", "Лассо"),
    ("spotlight", "Акцент"),
    ("stamp", "Штамп"),
    ("sticker", "Стикер"),
    ("ruler", "Линейка"),
    ("picker", "Пипетка"),
)

PANEL_ACTIONS = (
    ("wrap", "Обёртка"),
    ("grain", "Шум"),
    ("undo", "Отменить"),
    ("trim", "Обрезка"),
    ("copy", "Копировать"),
    ("save", "Сохранить"),
    ("pin", "Закрепить"),
    ("dnd", "Перетащить"),
    ("collapse", "Свернуть"),
)

PANEL_ACTION_KEYS = {key for key, _label in PANEL_ACTIONS}
PANEL_ITEMS = PANEL_ACTIONS + PANEL_TOOLS
PANEL_ITEM_LABELS = dict(PANEL_ITEMS)
PANEL_DEFAULT_ORDER = [key for key, _label in PANEL_ITEMS]
PANEL_DEFAULT_SPLIT = len(PANEL_ACTIONS)
PANEL_STYLES = ("expanded", "minimal")
PANEL_STYLE_LABELS = {
    "expanded": "Расширенная (снизу, с подписями)",
    "minimal": "Минималистичная (справа, только иконки)",
}

DEFAULTS = {
    "capture_hotkey": "alt+shift+s",
    "window_hotkey": "alt+shift+e",
    "repeat_hotkey": "ctrl+shift+printscreen",
    "delay_hotkey": "ctrl+shift+d",
    "quick_copy_hotkey": "ctrl+alt+c",
    "quick_save_hotkey": "ctrl+alt+s",
    "monitor_hotkey": "ctrl+alt+m",
    "save_dir": str(Path.home() / "Pictures" / "Screenshots"),
    "save_format": "PNG",
    "wrap_default": False,
    "wrap_padding": 36,
    "wrap_radius": 16,
    "grain_strength": 9,
    "wrap_preset": 0,
    "wrap_frame": "none",
    "accent_color": "#0A84FF",
    "panel_style": "expanded",
    "panel_order": list(PANEL_DEFAULT_ORDER),
    "panel_row_split": PANEL_DEFAULT_SPLIT,
    "panel_hidden": [],
}


def _saved_split(cfg, order):
    raw = cfg.get("panel_row_split") if isinstance(cfg, dict) else None
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    if 0 <= raw <= len(order):
        return raw
    return None


def panel_order(cfg):
    order = []
    raw = cfg.get("panel_order") if isinstance(cfg, dict) else None
    if isinstance(raw, (list, tuple)):
        for key in raw:
            if key in PANEL_ITEM_LABELS and key not in order:
                order.append(key)
    for key in PANEL_DEFAULT_ORDER:
        if key not in order:
            order.append(key)
    if _saved_split(cfg, order) is None:
        # Legacy configs had tools first and no row boundary: actions belong on top.
        actions = [key for key in order if key in PANEL_ACTION_KEYS]
        tools = [key for key in order if key not in PANEL_ACTION_KEYS]
        order = actions + tools
    return order


def panel_row_split(cfg):
    order = panel_order(cfg)
    raw = _saved_split(cfg, order)
    if raw is not None:
        return raw
    return len([key for key in order if key in PANEL_ACTION_KEYS])


def panel_hidden(cfg):
    raw = cfg.get("panel_hidden") if isinstance(cfg, dict) else None
    hidden = []
    if isinstance(raw, (list, tuple)):
        for key in raw:
            if key in PANEL_ITEM_LABELS and key not in hidden:
                hidden.append(key)
    return hidden


def active_panel_items(cfg):
    hidden = set(panel_hidden(cfg))
    return [key for key in panel_order(cfg) if key not in hidden]


def active_panel_rows(cfg):
    order = panel_order(cfg)
    split = panel_row_split(cfg)
    hidden = set(panel_hidden(cfg))
    return (
        [key for key in order[:split] if key not in hidden],
        [key for key in order[split:] if key not in hidden],
    )


def _insert_before_active(keys, active_keys, target_index, key):
    if target_index <= 0:
        if active_keys:
            pos = keys.index(active_keys[0])
        else:
            pos = 0
    elif target_index >= len(active_keys):
        if active_keys:
            pos = keys.index(active_keys[-1]) + 1
        else:
            pos = len(keys)
    else:
        pos = keys.index(active_keys[target_index])
    keys.insert(pos, key)


def move_panel_item(cfg, key, target_row, target_index):
    """Move a visible panel item into row 0/1 at an index among that row's visible items."""
    order = panel_order(cfg)
    split = panel_row_split(cfg)
    if key not in order:
        return order, split
    rows = [order[:split], order[split:]]
    if key in rows[0]:
        rows[0].remove(key)
    else:
        rows[1].remove(key)
    target_row = 0 if target_row <= 0 else 1
    hidden = set(panel_hidden(cfg))
    active = [item for item in rows[target_row] if item not in hidden]
    _insert_before_active(rows[target_row], active, target_index, key)
    return rows[0] + rows[1], len(rows[0])


def reorder_panel_flat(cfg, key, target_index):
    """Move a visible panel item in the flat vertical order, keeping the row split index."""
    order = panel_order(cfg)
    split = panel_row_split(cfg)
    if key not in order:
        return order, split
    order.remove(key)
    hidden = set(panel_hidden(cfg))
    active = [item for item in order if item not in hidden]
    _insert_before_active(order, active, target_index, key)
    return order, split


def panel_style(cfg):
    style = cfg.get("panel_style") if isinstance(cfg, dict) else None
    return style if style in PANEL_STYLES else "expanded"


def load():
    try:
        data = json.loads(PATH.read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    cfg = {**DEFAULTS, **data}
    cfg["panel_style"] = panel_style(cfg)
    cfg["panel_order"] = panel_order(cfg)
    cfg["panel_row_split"] = panel_row_split(cfg)
    cfg["panel_hidden"] = panel_hidden(cfg)
    return cfg


def save(cfg):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), "utf-8")
