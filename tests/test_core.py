import ctypes
import struct
import tempfile
import unittest
import winreg
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pyperclip
from PIL import Image

from eclipse import APP_VERSION, app, autostart, clipboard, config, dnd, history, hotkeys, icon, monitors, overlay, theme, ui


class HotkeyTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(hotkeys.parse("alt+shift+s"), (0x0005, 0x53))
        self.assertEqual(hotkeys.parse("Ctrl+F5"), (0x0002, 0x74))
        self.assertEqual(hotkeys.parse("f9"), (0, 0x78))
        self.assertEqual(hotkeys.parse("PrintScreen"), (0, 0x2C))
        self.assertEqual(hotkeys.parse("ctrl+printscreen"), (0x0002, 0x2C))
        self.assertEqual(hotkeys.parse("ctrl+shift+printscreen"), (0x0006, 0x2C))
        for bad in ("s", "alt+shift+", "alt+shift+РЅРµС‚", "hyper+s"):
            with self.assertRaises(ValueError):
                hotkeys.parse(bad)


class SnippingTest(unittest.TestCase):
    TEST_KEY = r"Software\EclipseUnitTest\Keyboard"

    def setUp(self):
        hotkeys._snip_prev = hotkeys._UNSET
        hotkeys._snip_registered = False
        hotkeys._snip_hold = False
        self.patch = mock.patch.object(hotkeys, "SNIP_KEY", self.TEST_KEY)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        hotkeys._snip_prev = hotkeys._UNSET
        hotkeys._snip_hold = False
        hotkeys._snip_registered = False
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.TEST_KEY)
        except OSError:
            pass

    def _read(self):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.TEST_KEY) as key:
            try:
                return winreg.QueryValueEx(key, hotkeys.SNIP_VALUE)[0]
            except FileNotFoundError:
                return None

    def test_hold_disables_and_restores(self):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.TEST_KEY) as key:
            winreg.SetValueEx(key, hotkeys.SNIP_VALUE, 0, winreg.REG_DWORD, 1)
        hotkeys.hold_snipping(True)
        self.assertEqual(self._read(), 0)
        hotkeys.hold_snipping(False)
        self.assertEqual(self._read(), 1)

    def test_absent_value_is_deleted_on_restore(self):
        hotkeys.hold_snipping(True)
        self.assertEqual(self._read(), 0)
        hotkeys.hold_snipping(False)
        self.assertIsNone(self._read())


class ConfigTest(unittest.TestCase):
    def test_roundtrip_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(config, "APP_DIR", Path(tmp)), mock.patch.object(
                config, "PATH", Path(tmp) / "config.json"
            ):
                cfg = config.load()
                self.assertEqual(cfg["capture_hotkey"], "alt+shift+s")
                self.assertEqual(cfg["grain_strength"], 9)
                cfg["save_dir"] = str(Path(tmp) / "shots")
                config.save(cfg)
                self.assertEqual(config.load()["save_dir"], cfg["save_dir"])

    def test_panel_config_filters_and_roundtrip(self):
        actions = [key for key, _label in config.PANEL_ACTIONS]
        tools = [key for key, _label in config.PANEL_TOOLS]
        self.assertEqual(config.DEFAULTS["panel_style"], "expanded")
        self.assertEqual(config.PANEL_DEFAULT_ORDER, actions + tools)
        self.assertEqual(config.PANEL_DEFAULT_SPLIT, len(actions))
        self.assertEqual(config.active_panel_rows({}), (actions, tools))
        self.assertEqual(config.panel_style({}), "expanded")
        self.assertEqual(config.panel_style({"panel_style": "minimal"}), "minimal")
        self.assertEqual(config.panel_style({"panel_style": "bogus"}), "expanded")
        self.assertEqual(config.active_panel_items({}), list(config.PANEL_DEFAULT_ORDER))
        cfg = {
            "panel_order": ["copy", "copy", "bogus", "arrow"],
            "panel_hidden": ["arrow", "bogus", "arrow", "select"],
        }
        self.assertEqual(config.panel_order(cfg)[:4], ["copy", "wrap", "grain", "undo"])
        self.assertEqual(len(config.panel_order(cfg)), len(config.PANEL_ITEMS))
        self.assertEqual(config.panel_hidden(cfg), ["arrow", "select"])
        active = config.active_panel_items(cfg)
        self.assertNotIn("arrow", active)
        self.assertNotIn("select", active)
        rows = config.active_panel_rows(cfg)
        self.assertEqual(rows[0][0], "copy")
        self.assertEqual(len(rows[0]), len(actions))
        self.assertEqual(rows[1][:2], ["rect", "brush"])
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(config, "APP_DIR", Path(tmp)), mock.patch.object(
                config, "PATH", Path(tmp) / "config.json"
            ):
                saved = {
                    **config.DEFAULTS,
                    "panel_style": "minimal",
                    "panel_order": ["save", "copy", "arrow"],
                    "panel_row_split": 2,
                    "panel_hidden": ["grain"],
                }
                config.save(saved)
                loaded = config.load()
                self.assertEqual(loaded["panel_style"], "minimal")
                self.assertEqual(loaded["panel_order"][:3], ["save", "copy", "arrow"])
                self.assertEqual(loaded["panel_row_split"], 2)
                self.assertEqual(loaded["panel_hidden"], ["grain"])
                self.assertEqual(config.active_panel_items(loaded)[:2], ["save", "copy"])

    def test_panel_rows_move_and_legacy_migration(self):
        actions = [key for key, _label in config.PANEL_ACTIONS]
        tools = [key for key, _label in config.PANEL_TOOLS]
        legacy = {"panel_order": tools + actions}
        self.assertEqual(config.panel_order(legacy), actions + tools)
        self.assertEqual(config.panel_row_split(legacy), len(actions))
        base = {"panel_order": actions + tools, "panel_row_split": len(actions)}
        order, split = config.move_panel_item(base, "undo", 0, 0)
        self.assertEqual(order[:3], ["undo", "wrap", "grain"])
        self.assertEqual(split, len(actions))
        order, split = config.move_panel_item(base, "arrow", 0, len(actions))
        self.assertEqual(order[len(actions)], "arrow")
        self.assertEqual(split, len(actions) + 1)
        rows = config.active_panel_rows({"panel_order": order, "panel_row_split": split})
        self.assertEqual(rows[0][-1], "arrow")
        order, split = config.move_panel_item(base, "copy", 1, 0)
        self.assertEqual(split, len(actions) - 1)
        rows = config.active_panel_rows({"panel_order": order, "panel_row_split": split})
        self.assertEqual(rows[1][0], "copy")
        hidden_cfg = {**base, "panel_hidden": ["rect"]}
        order, _split = config.move_panel_item(hidden_cfg, "gaussian", 1, 0)
        self.assertEqual(order.index("gaussian"), order.index("select") - 1)
        self.assertEqual(config.panel_hidden(hidden_cfg), ["rect"])
        order, split = config.reorder_panel_flat(base, "arrow", 0)
        self.assertEqual(order[0], "arrow")
        self.assertEqual(split, len(actions))


class HistoryTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(config, "APP_DIR", Path(tmp)):
                image = Image.new("RGB", (64, 32), (59, 130, 246))
                items = [
                    {
                        "kind": "image",
                        "image": image,
                        "thumb": image.resize((16, 8)),
                        "size": (640, 480),
                        "time": datetime(2026, 12, 21, 10, 30, 5),
                        "key": "abc",
                    },
                    {
                        "kind": "text",
                        "text": "РїСЂРёРІРµС‚",
                        "time": datetime(2026, 12, 21, 10, 31, 0),
                    },
                ]
                history.save(items)
                loaded = history.load()
                self.assertEqual(len(loaded), 2)
                self.assertEqual(loaded[0]["size"], (640, 480))
                self.assertEqual(loaded[0]["image"].size, (64, 32))
                self.assertEqual(loaded[0]["key"], "abc")
                self.assertEqual(loaded[1]["text"], "РїСЂРёРІРµС‚")
                self.assertEqual(loaded[1]["time"], datetime(2026, 12, 21, 10, 31, 0))
                # Rewriting keeps existing image files instead of duplicating them.
                history.save(loaded)
                self.assertEqual(len(list((Path(tmp) / "history").glob("*.png"))), 2)
                self.assertFalse((Path(tmp) / "history.json.tmp").exists())


class WatcherTest(unittest.TestCase):
    def test_dedupes_same_clipboard(self):
        entries = []
        watcher = clipboard.Watcher(entries.append)
        with mock.patch.object(
            clipboard.ImageGrab, "grabclipboard", return_value=None
        ), mock.patch.object(pyperclip, "paste", return_value="hello"):
            watcher._poll()
            watcher._poll()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["kind"], "text")


class ClipboardImageTest(unittest.TestCase):
    def test_image_roundtrip(self):
        previous = pyperclip.paste()
        try:
            img = Image.new("RGB", (8, 8), (59, 130, 246))
            clipboard.copy_image(img)
            back = clipboard.ImageGrab.grabclipboard()
            self.assertIsInstance(back, Image.Image)
            self.assertEqual(back.size, (8, 8))
        finally:
            pyperclip.copy(previous)

    def test_rgba_puts_png_and_32bit_dib(self):
        previous = pyperclip.paste()
        try:
            img = Image.new("RGBA", (6, 4), (0, 0, 0, 0))
            img.putpixel((3, 2), (255, 0, 0, 255))
            dib, has_alpha = clipboard._dib_bytes(img)
            self.assertTrue(has_alpha)
            self.assertEqual(len(dib), 40 + 6 * 4 * 4)
            header = struct.unpack("<IiiHHIIiiII", dib[:40])
            self.assertEqual(header[:5], (40, 6, 4, 1, 32))
            # Bottom-up row for y=2 sits at y index 1 in the DIB.
            pixel_offset = 40 + (1 * 6 + 3) * 4
            self.assertEqual(dib[pixel_offset:pixel_offset + 4], bytes((0, 0, 255, 255)))
            transparent_offset = 40 + (3 * 6 + 0) * 4
            self.assertEqual(dib[transparent_offset + 3], 0)
            clipboard.copy_image(img)
            self.assertTrue(clipboard.user32.IsClipboardFormatAvailable(clipboard.PNG_FORMAT))
            self.assertTrue(clipboard.user32.IsClipboardFormatAvailable(clipboard.CF_DIB))
            back = clipboard.ImageGrab.grabclipboard()
            self.assertIsInstance(back, Image.Image)
            self.assertEqual(back.mode, "RGBA")
            self.assertEqual(back.size, (6, 4))
            self.assertEqual(back.getpixel((0, 0))[3], 0)
            self.assertEqual(back.getpixel((3, 2)), (255, 0, 0, 255))
            self.assertEqual(
                clipboard._image_key(img), clipboard._image_key(img.convert("RGB"))
            )
        finally:
            pyperclip.copy(previous)


class SavePathTest(unittest.TestCase):
    def test_sanitize_title(self):
        self.assertEqual(app.sanitize_title("Dota 2"), "Dota-2")
        self.assertEqual(app.sanitize_title('a/b:c*?"<>|  d'), "a-b-c-d")
        self.assertEqual(app.sanitize_title("  ...  "), "screenshot")
        self.assertEqual(app.sanitize_title(""), "screenshot")

    def test_save_path_year_month_and_title(self):
        when = datetime(2026, 12, 21, 21, 40, 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = app.save_path(tmp, "Dota 2", when)
            self.assertEqual(path.parent, Path(tmp) / "2026-12")
            self.assertEqual(path.name, "2026-12-21_21-40-00_Dota-2.png")
            first = path
            path.write_bytes(b"x")
            second = app.save_path(tmp, "Dota 2", when)
            self.assertEqual(second.name, "2026-12-21_21-40-00_Dota-2-2.png")
            self.assertNotEqual(first, second)

    def test_save_formats_extensions_and_encoding(self):
        when = datetime(2026, 12, 21, 21, 40, 0)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(app.save_path(tmp, "T", when, "JPEG").name.endswith(".jpg"))
            self.assertTrue(app.save_path(tmp, "T", when, "WebP").name.endswith(".webp"))
            for fmt, kind, ext in (("JPEG", "JPEG", ".jpg"), ("WebP", "WEBP", ".webp")):
                cfg = {"save_dir": tmp, "save_format": fmt}
                fake = mock.Mock()
                fake.cfg = cfg
                fake.last_title = "Dota 2"
                fake._save_path = lambda f="PNG": app.save_path(tmp, "Dota 2", when, f)
                fake.notify = lambda _m: None
                app.EclipseApp.on_action(fake, "save", Image.new("RGB", (20, 10), "red"))
                saved = list((Path(tmp) / "2026-12").glob(f"*{ext}"))
                self.assertEqual(len(saved), 1)
                with Image.open(saved[0]) as loaded:
                    self.assertEqual(loaded.format, kind)


class OverlayTest(unittest.TestCase):
    def test_pixelate_flattens_blocks(self):
        img = Image.new("RGB", (24, 24), "white")
        img.paste((0, 0, 0), (0, 0, 12, 24))
        result = overlay.pixelate(img, (0, 0, 24, 24), strength=12)
        self.assertEqual(result.size, (24, 24))
        self.assertEqual(result.getpixel((0, 0)), result.getpixel((11, 23)))
        self.assertEqual(result.getpixel((12, 0)), result.getpixel((23, 23)))
        self.assertNotEqual(result.getpixel((0, 0)), result.getpixel((12, 0)))

    def test_gaussian_blur_is_independent_soft_object(self):
        labels = dict(overlay.TOOLS)
        self.assertEqual(labels.get("blur"), "Мозаика")
        self.assertEqual(labels.get("gaussian"), "Блюр")
        img = Image.new("RGB", (40, 40), "black")
        img.paste((255, 255, 255), (16, 0, 24, 40))
        mosaic = overlay.render_objects(img, [{"kind": "blur", "box": (0, 0, 40, 40)}])
        soft = overlay.render_objects(img, [{"kind": "gaussian", "box": (0, 0, 40, 40)}])
        self.assertNotEqual(mosaic.tobytes(), soft.tobytes())
        grays = {soft.getpixel((x, 20)) for x in range(12, 28)}
        self.assertTrue(any(0 < c[0] < 255 for c in grays))
        obj = {"kind": "gaussian", "box": (10, 10, 30, 30), "width": 2}
        self.assertEqual(overlay.object_bbox(obj), (8, 8, 32, 32))
        overlay.move_object(obj, 5, -2)
        self.assertEqual(obj["box"], (15, 8, 35, 28))
        overlay.scale_object(obj, (15, 8), 2, 1)
        self.assertEqual(obj["box"], (15, 8, 55, 28))

    def test_selection_outline_stays_inside_box(self):
        self.assertEqual(overlay.selection_outline_coords((10, 20, 110, 80)), (11, 21, 109, 79))

    def test_arrow_head_tip(self):
        points = overlay.arrow_head(0, 0, 100, 0)
        self.assertEqual(points[0], (100, 0))
        self.assertEqual(len(points), 3)

    def test_wrap_image_adds_padding_and_shadow(self):
        img = Image.new("RGB", (200, 120), "white")
        wrapped = overlay.wrap_image(img, padding=36, radius=16)
        self.assertEqual(wrapped.size, (272, 192))
        self.assertEqual(wrapped.mode, "RGB")
        # center keeps screenshot, outer corner is dark background, below is shadow gradient
        self.assertEqual(wrapped.getpixel((136, 96)), (255, 255, 255))
        self.assertLess(sum(wrapped.getpixel((2, 2))), 300)
        self.assertLess(
            sum(wrapped.getpixel((136, 160))), sum(wrapped.getpixel((136, 188)))
        )

    def test_spotlight_dims_outside_only(self):
        img = Image.new("RGB", (100, 100), (200, 200, 200))
        result = overlay.spotlight(img, (30, 40, 70, 80), opacity=0.6)
        self.assertEqual(result.getpixel((50, 60)), (200, 200, 200))
        outside = result.getpixel((10, 10))
        self.assertTrue(all(70 <= c <= 85 for c in outside), outside)
        outside2 = result.getpixel((90, 90))
        self.assertEqual(outside, outside2)

    def test_draw_stamp_changes_area_and_center(self):
        img = Image.new("RGB", (80, 80), "white")
        result = overlay.draw_stamp(img, 40, 40, 1, radius=16)
        self.assertEqual(result.size, img.size)
        patch = result.crop((24, 24, 56, 56))
        colors = patch.getcolors(maxcolors=100000)
        self.assertTrue(any(c == (255, 255, 255) for _, c in colors))
        self.assertTrue(any(c == (10, 132, 255) for _, c in colors))

    def test_color_palette_and_custom_stamp(self):
        self.assertEqual(overlay.theme.ACCENT, "#0A84FF")
        self.assertEqual(
            [color for _, color in overlay.COLORS],
            ["#0A84FF", "#FF453A", "#32D74B", "#FFD60A", "#FFFFFF", "#1C1C1E"],
        )
        self.assertEqual(overlay.contrast_color("#FFD60A"), "#1C1C1E")
        self.assertEqual(overlay.contrast_color("#0A84FF"), "#FFFFFF")
        img = Image.new("RGB", (80, 80), "white")
        result = overlay.draw_stamp(img, 40, 40, 2, radius=16, color="#FF453A")
        colors = result.crop((24, 24, 56, 56)).getcolors(maxcolors=100000)
        self.assertTrue(any(c == (255, 69, 58) for _, c in colors))

    def test_thickness_scales_shapes_brush_and_text(self):
        ov = overlay.Overlay(None, None)
        values = []
        for key in ("thin", "medium", "thick"):
            ov.thickness = key
            values.append((ov._shape_width(), ov._brush_width(), ov._text_size()))
        for column in range(3):
            self.assertLess(values[0][column], values[1][column])
            self.assertLess(values[1][column], values[2][column])
        self.assertIsNotNone(overlay._text_font(values[1][2]))

    def test_brush_stroke_is_one_undo_step_and_uses_color(self):
        ov = overlay.Overlay(None, None)
        ov.work = Image.new("RGB", (100, 100), "white")
        ov.undo_stack = []
        ov.stamp_count = 0
        ov.color = "#FF453A"
        ov.thickness = "thick"
        ov.tool = "brush"
        ov.drawing = {
            "start": (10, 10),
            "end": (80, 80),
            "points": [(10, 10), (50, 50), (80, 80)],
            "items": [],
        }
        ov._render = lambda: None
        ov._apply_drawing()
        self.assertEqual(len(ov.undo_stack), 1)
        self.assertEqual(ov.work.getpixel((50, 50)), (255, 69, 58))
        ov._undo()
        self.assertEqual(ov.work.getpixel((50, 50)), (255, 255, 255))

    def test_overlay_apply_config_defaults_and_clamps(self):
        ov = overlay.Overlay(None, None)
        ov.apply_config(
            {
                "wrap_default": True,
                "wrap_padding": 24,
                "wrap_radius": 8,
                "accent_color": "#FF453A",
            }
        )
        self.assertTrue(ov.wrap_default)
        self.assertEqual((ov.wrap_padding, ov.wrap_radius), (24, 8))
        self.assertEqual(ov.default_color, "#FF453A")
        ov.apply_config({"wrap_padding": "bad", "wrap_radius": 999, "accent_color": "x"})
        self.assertEqual((ov.wrap_padding, ov.wrap_radius), (36, 100))
        self.assertEqual(ov.default_color, overlay.theme.ACCENT)

    def test_nudge_selection_moves_frame_and_clamps(self):
        regions = []
        ov = overlay.Overlay(None, None, regions.append)
        ov.panel = object()
        ov.vx, ov.vy, ov.vw, ov.vh = 0, 0, 100, 100
        ov.box = (10, 10, 40, 30)
        ov.canvas = mock.Mock()
        ov.work_item = "img"
        ov.outline = "outline"
        ov._nudge_selection(10, -10)
        self.assertEqual(ov.box, (20, 0, 50, 20))
        self.assertEqual(regions[-1], (20, 0, 50, 20))
        ov.canvas.move.assert_any_call("img", 10, -10)
        ov._nudge_selection(-100, 0)
        self.assertEqual(ov.box, (0, 0, 30, 20))
        event = mock.Mock(state=0x0001)
        ov._arrow_key(event, 1, 0)
        self.assertEqual(ov.box, (10, 0, 40, 20))

    def test_panel_position_follows_release_and_clamps(self):
        box = (60, 40, 200, 120)
        x, y = overlay.panel_position(100, box, 500, 80, 0, 0, 1000, 800)
        self.assertEqual((x, y), (0, 128))
        x, y = overlay.panel_position(500, box, 500, 80, 0, 0, 1000, 800)
        self.assertEqual(x, 250)
        x, _ = overlay.panel_position(1000, box, 500, 80, 0, 0, 1000, 800)
        self.assertEqual(x, 500)
        # Near the bottom the panel flips above the selection and stays on screen.
        _, y = overlay.panel_position(100, (10, 700, 900, 790), 500, 120, 0, 0, 1000, 800)
        self.assertEqual(y, 572)
        _, y = overlay.panel_position(100, (0, 0, 1000, 800), 500, 120, 0, 0, 1000, 800)
        self.assertEqual(y, 0)
        # Multi-monitor virtual origin is respected.
        x, y = overlay.panel_position(-1500, box, 500, 80, -1920, 0, 3840, 1080)
        self.assertEqual(x, -1750)

    def test_panel_position_centers_copy_button(self):
        box = (60, 40, 200, 120)
        # Copy button center sits at x=450 inside a 600px panel.
        x, _ = overlay.panel_position(
            500, box, 600, 80, 0, 0, 1000, 800, center=450
        )
        self.assertEqual(x, 50)
        # Clamped to the left/right edges of the monitor.
        x, _ = overlay.panel_position(
            100, box, 600, 80, 0, 0, 1000, 800, center=450
        )
        self.assertEqual(x, 0)
        x, _ = overlay.panel_position(
            900, box, 600, 80, 0, 0, 1000, 800, center=450
        )
        self.assertEqual(x, 400)

    def test_compact_panel_style_positions_and_config(self):
        box = (100, 100, 700, 450)
        x, y = overlay.compact_panel_position(box, 36, 656, 0, 0, 1280, 720)
        self.assertEqual((x, y), (708, 8))
        # Near the screen's right edge the capsule moves inside the selection.
        x, _ = overlay.compact_panel_position(
            (600, 100, 960, 450), 36, 200, 0, 0, 1000, 720
        )
        self.assertEqual(x, 960 - 8 - 36)
        x, _ = overlay.compact_panel_position(
            (0, 0, 1000, 720), 36, 200, 0, 0, 1000, 720
        )
        self.assertEqual(x, 1000 - 8 - 36)
        # Full-screen selection keeps the capsule at the inner right margin.
        x, y = overlay.compact_panel_position(
            (0, 0, 1280, 720), 36, 656, 0, 0, 1280, 720
        )
        self.assertEqual((x, y), (1236, 32))
        # Multi-monitor negative origin (box is window-relative).
        x, _ = overlay.compact_panel_position(
            (120, 100, 420, 450), 36, 200, -1920, 0, 1920, 1080
        )
        self.assertEqual(x, -1492)
        ov = overlay.Overlay(None, lambda *a: None)
        ov.apply_config({
            "panel_style": "minimal",
            "panel_order": ["copy", "arrow"],
            "panel_hidden": ["arrow"],
        })
        self.assertEqual(ov.panel_style, "minimal")
        self.assertEqual(ov.panel_items[0], "copy")
        self.assertNotIn("arrow", ov.panel_items)
        ov.apply_config({})
        self.assertEqual(ov.panel_style, "expanded")
        self.assertEqual(ov.panel_items, config.PANEL_DEFAULT_ORDER)
        self.assertEqual(ov.panel_layout, config.active_panel_rows({}))

    def test_wrap_text_zero_and_long_words(self):
        font = overlay._text_font(20)
        lines = overlay.wrap_text("one two three four five six", font, 70)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(font.getlength(line) <= 70 for line in lines))
        self.assertEqual(" ".join(lines), "one two three four five six")
        long_lines = overlay.wrap_text("abcdefghijklmnopqrstuvwxyz", font, 40)
        self.assertGreater(len(long_lines), 1)
        self.assertEqual("".join(long_lines), "abcdefghijklmnopqrstuvwxyz")
        self.assertEqual(overlay.wrap_text("", font, 80), [""])
        self.assertEqual(overlay.wrap_text("a\n\nb", font, 80), ["a", "", "b"])

    def test_text_commit_wraps_to_box_width(self):
        ov = overlay.Overlay(None, None)
        ov.work = Image.new("RGB", (220, 120), "white")
        ov.undo_stack = []
        ov.stamp_count = 0
        ov.color = "#FF453A"
        ov.canvas = mock.Mock()
        entry = mock.Mock()
        entry.get.return_value = "one two three four five six"
        ov.text_edit = {
            "entry": entry,
            "item": 1,
            "pos": (5, 5),
            "width": 80,
            "size": 20,
        }
        ov._render = lambda: None
        ov._commit_text()
        bbox = Image.eval(ov.work, lambda v: 255 - v).getbbox()
        self.assertIsNotNone(bbox)
        self.assertGreater(bbox[3] - bbox[1], 30)
        self.assertLessEqual(bbox[2], 5 + 82)
        self.assertEqual(len(ov.undo_stack), 1)

    def test_resize_box_clamps_and_keeps_min_size(self):
        box = (20, 20, 120, 100)
        self.assertEqual(
            overlay.resize_box(box, "nw", -15, -10, 400, 300), (5, 10, 120, 100)
        )
        self.assertEqual(
            overlay.resize_box(box, "e", -500, 0, 400, 300), (20, 20, 30, 100)
        )
        self.assertEqual(
            overlay.resize_box(box, "w", 500, 0, 400, 300), (110, 20, 120, 100)
        )
        self.assertEqual(
            overlay.resize_box(box, "se", 1000, 1000, 400, 300), (20, 20, 400, 300)
        )
        self.assertEqual(
            overlay.resize_box(box, "nw", -100, -100, 400, 300), (0, 0, 120, 100)
        )

    def test_eight_handles_hit_test(self):
        ov = overlay.Overlay(None, None)
        ov.box = (10, 20, 110, 80)
        points = ov._handle_points()
        self.assertEqual(set(points), {"nw", "n", "ne", "e", "se", "s", "sw", "w"})
        self.assertEqual(ov._handle_at(10, 20), "nw")
        self.assertEqual(ov._handle_at(60, 20), "n")
        self.assertEqual(ov._handle_at(110, 50), "e")
        self.assertIsNone(ov._handle_at(60, 50))

    def test_panel_alpha_and_collapse_to_pill(self):
        self.assertEqual(overlay.PANEL_ALPHA, 0.85)
        ov = overlay.Overlay(None, None)
        ov.panel = object()

        class FakeWidget:
            packed = False

            def pack(self, **_kw):
                self.packed = True

            def pack_forget(self):
                self.packed = False

        ov.panel_body = FakeWidget()
        ov.panel_pill = FakeWidget()
        ov.panel_body.pack()
        ov._measure_panel = mock.Mock()
        ov._place_panel = mock.Mock()

        ov._key_h(None)
        self.assertTrue(ov.collapsed)
        self.assertFalse(ov.panel_body.packed)
        self.assertTrue(ov.panel_pill.packed)
        self.assertEqual(ov._measure_panel.call_count, 1)
        self.assertEqual(ov._place_panel.call_count, 1)

        ov._toggle_collapsed()
        self.assertFalse(ov.collapsed)
        self.assertTrue(ov.panel_body.packed)
        self.assertFalse(ov.panel_pill.packed)

        # H must not toggle the panel while text is being edited.
        ov.text_edit = object()
        self.assertIsNone(ov._key_h(None))
        self.assertFalse(ov.collapsed)

    def test_select_tool_keeps_panel_raised(self):
        ov = overlay.Overlay(None, None)
        ov.tool_buttons = {}
        ov.canvas = mock.Mock()
        ov.panel = mock.Mock()
        ov.hint = "hint"
        ov._raise_panel = mock.Mock()
        ov._select_tool("brush")
        self.assertEqual(ov.tool, "brush")
        ov._raise_panel.assert_called_once()
        ov._select_tool("brush")
        self.assertIsNone(ov.tool)
        self.assertEqual(ov._raise_panel.call_count, 2)

    def test_collapsed_pill_aligns_to_full_panel_right_edge(self):
        ov = overlay.Overlay(None, None)
        ov.vx, ov.vy, ov.vw, ov.vh = 0, 0, 1000, 800
        ov.panel_anchor = (100, 120)
        ov.panel_copy_center = 0
        ov.panel_size = (500, 80)
        ov.panel_full_size = (500, 80)
        ov.box = (60, 40, 200, 120)
        geoms = []
        ov.panel = mock.Mock()
        ov.panel.geometry.side_effect = lambda g: geoms.append(g)
        ov._place_panel()
        self.assertEqual(geoms[-1], "500x80+100+128")

        ov.collapsed = True
        ov.panel_size = (72, 28)
        ov._place_panel()
        self.assertEqual(geoms[-1], "72x28+528+128")

        # Centered panel: mini right edge equals full panel right edge.
        ov.collapsed = False
        ov.panel_size = (500, 80)
        ov.box = (400, 40, 600, 120)
        ov.panel_anchor = (500, 120)
        ov._place_panel()
        full = geoms[-1]
        full_x, full_w = int(full.split("+")[1]), int(full.split("x")[0])
        ov.collapsed = True
        ov.panel_size = (72, 28)
        ov._place_panel()
        mini = geoms[-1]
        mini_x, mini_w = int(mini.split("+")[1]), int(mini.split("x")[0])
        self.assertEqual(mini, "72x28+928+128")
        self.assertEqual(full_x + full_w, mini_x + mini_w)

    def test_quick_capture_skips_panel_and_acts(self):
        for mode, expected in (("quick_copy", "copy"), ("quick_save", "save")):
            ov = overlay.Overlay(None, None)
            ov.shot = Image.new("RGB", (100, 100), "white")
            ov.vx = ov.vy = 0
            ov.quick_action = mode
            ov.canvas = mock.Mock()
            ov.rect = ov.size_label = None
            ov._act = mock.Mock()
            ov._show_panel = mock.Mock()
            ov._complete_selection((10, 10, 50, 50), (50, 50))
            ov._act.assert_called_once_with(expected)
            ov._show_panel.assert_not_called()
            self.assertIsNone(ov.quick_action)

    def test_text_commit_uses_palette_color_and_undo(self):
        ov = overlay.Overlay(None, None)
        ov.work = Image.new("RGB", (120, 60), "white")
        ov.undo_stack = []
        ov.stamp_count = 0
        ov.color = "#32D74B"
        ov.thickness = "medium"
        ov.canvas = mock.Mock()
        entry = mock.Mock()
        entry.get.return_value = "Hi"
        ov.text_edit = {"entry": entry, "item": 1, "pos": (10, 10)}
        ov._render = lambda: None
        ov._commit_text()
        self.assertIsNone(ov.text_edit)
        self.assertEqual(len(ov.undo_stack), 1)
        colors = ov.work.crop((10, 10, 60, 40)).getcolors(maxcolors=100000)
        self.assertTrue(any(c == (50, 215, 75) for _, c in colors))
        entry.destroy.assert_called_once()
        ov._undo()
        self.assertEqual(ov.work.getpixel((15, 20)), (255, 255, 255))


class AutostartTest(unittest.TestCase):
    def test_registry_toggle(self):
        with mock.patch.object(autostart, "VALUE", "EclipseUnitTest"):
            try:
                autostart.set_enabled(True)
                self.assertTrue(autostart.is_enabled())
                autostart.set_enabled(False)
                self.assertFalse(autostart.is_enabled())
            finally:
                autostart.set_enabled(False)


class VectorObjectsTest(unittest.TestCase):
    def _overlay(self, size=(200, 160)):
        ov = overlay.Overlay(None, None)
        ov.work = Image.new("RGB", size, "white")
        ov.base = None
        ov.objects = []
        ov.undo_stack = []
        ov.stamp_count = 0
        ov.box = (0, 0, size[0], size[1])
        ov.canvas = mock.Mock()
        ov.work_item = 1
        ov.obj_frame = None
        ov.obj_handles = {}
        ov.color = "#FF453A"
        ov.thickness = "medium"
        ov.tool = "rect"
        ov.selected = None
        ov.obj_drag = None
        ov.grain = False
        ov.grain_strength = 9
        ov.panel = None
        ov.text_edit = None
        ov.drawing = None
        ov._render = lambda: None
        return ov

    def test_rect_object_hit_move_scale_delete_and_undo(self):
        ov = self._overlay()
        ov.drawing = {"start": (20, 20), "end": (80, 60), "items": []}
        ov._apply_drawing()
        self.assertEqual(len(ov.objects), 1)
        self.assertEqual(ov.objects[0]["kind"], "rect")
        self.assertEqual(ov.work.getpixel((20, 40)), (255, 69, 58))
        self.assertIsNone(ov._object_at(5, 5))
        self.assertIsNotNone(ov._object_at(20, 40))
        self.assertEqual(overlay.object_bbox(ov.objects[0]), (17, 17, 83, 63))

        obj = ov.objects[0]
        ov._begin_object_drag(20, 40)
        ov._drag_object(40, 60)
        self.assertEqual(ov.objects[0]["box"], (40.0, 40.0, 100.0, 80.0))
        ov._up(mock.Mock(x=40, y=60))
        self.assertEqual(len(ov.undo_stack), 2)
        ov._undo()
        self.assertEqual(ov.objects[0]["box"], (20, 20, 80, 60))

        ov._select_object(ov.objects[0])
        ov._begin_object_drag(17, 17)
        self.assertEqual(ov.obj_drag["mode"], "scale")
        ov._drag_object(50, 40)
        self.assertAlmostEqual(ov.objects[0]["box"][0], 51.5, places=2)
        self.assertAlmostEqual(ov.objects[0]["box"][2], 81.5, places=2)
        ov._up(mock.Mock(x=50, y=40))

        ov._select_object(ov.objects[0])
        ov.panel = mock.Mock()
        ov._key_delete(mock.Mock())
        self.assertEqual(ov.objects, [])
        self.assertIsNone(ov.selected)
        self.assertEqual(ov.work.getpixel((40, 40)), (255, 255, 255))

    def test_highlighter_blends_with_alpha(self):
        ov = self._overlay()
        ov.tool = "highlighter"
        ov.drawing = {
            "start": (20, 80),
            "end": (180, 80),
            "points": [(20, 80), (100, 80), (180, 80)],
            "items": [],
        }
        ov._apply_drawing()
        self.assertEqual(ov.objects[0]["kind"], "highlighter")
        self.assertGreater(ov.objects[0]["width"], ov._brush_width())
        r, g, b = ov.work.getpixel((100, 80))
        self.assertEqual(r, 255)
        self.assertGreater(g, 100)
        self.assertLess(g, 230)

    def test_double_click_text_removes_object_and_opens_editor(self):
        ov = self._overlay()
        obj = {
            "kind": "text",
            "pos": (10, 10),
            "text": "Hi",
            "size": 22,
            "width": 100,
            "color": "#FF453A",
        }
        ov.objects = [obj]
        ov.base = ov.work.copy()
        ov._start_text = mock.Mock()
        ov._edit_text(obj)
        self.assertEqual(ov.objects, [])
        kwargs = ov._start_text.call_args.kwargs
        self.assertEqual(kwargs["text"], "Hi")
        self.assertEqual(kwargs["width"], 100)
        self.assertEqual(kwargs["size"], 22)
        self.assertIs(kwargs["target"], obj)

    def test_stamp_is_vector_object(self):
        ov = self._overlay()
        ov.tool = "stamp"
        ov._place_stamp(60, 50)
        self.assertEqual(ov.objects[0]["kind"], "stamp")
        self.assertEqual(ov.objects[0]["number"], 1)
        self.assertIsNotNone(ov._object_at(60, 50))


class GrainTest(unittest.TestCase):
    def test_grain_strength_and_clamp(self):
        img = Image.new("RGB", (80, 60), (120, 120, 120))
        self.assertEqual(overlay.add_grain(img, 0).tobytes(), img.tobytes())
        self.assertEqual(overlay.add_grain(img, -5).tobytes(), img.tobytes())
        noisy = overlay.add_grain(img, 20)
        self.assertEqual(noisy.size, img.size)
        self.assertNotEqual(noisy.tobytes(), img.tobytes())
        self.assertEqual(overlay.add_grain(img, 500).size, img.size)

    def test_config_clamps_grain_strength(self):
        ov = overlay.Overlay(None, None)
        ov.apply_config({"grain_strength": 150})
        self.assertEqual(ov.grain_strength, 100)
        ov.apply_config({"grain_strength": "bad"})
        self.assertEqual(ov.grain_strength, 9)


class OverlayHotkeyTest(unittest.TestCase):
    def _overlay(self):
        ov = overlay.Overlay(None, None)
        ov.panel = mock.Mock()
        ov.text_edit = None
        ov.tool = None
        ov.drawing = None
        ov.grain = False
        ov.wrap = False
        ov.wrap_button = None
        ov.grain_button = None
        ov._typing_focus = lambda: False
        ov._render = lambda: None
        ov._toggle_collapsed = mock.Mock()
        ov._select_tool = mock.Mock()
        return ov

    def test_hotkeys_use_physical_keycodes(self):
        ov = self._overlay()
        self.assertEqual(ov._key_press(SimpleNamespace(keycode=87, state=0)), "break")
        self.assertTrue(ov.wrap)
        self.assertEqual(ov._key_press(SimpleNamespace(keycode=71, state=0)), "break")
        self.assertTrue(ov.grain)
        self.assertEqual(ov._key_press(SimpleNamespace(keycode=72, state=0)), "break")
        ov._toggle_collapsed.assert_called_once()
        self.assertEqual(ov._key_press(SimpleNamespace(keycode=86, state=0)), "break")
        ov._select_tool.assert_called_once_with("select")

    def test_hotkeys_ignored_while_typing_or_with_modifiers(self):
        ov = self._overlay()
        ov.text_edit = {"entry": mock.Mock()}
        self.assertIsNone(ov._key_press(SimpleNamespace(keycode=87, state=0)))
        self.assertFalse(ov.wrap)
        ov.text_edit = None
        for state in (0x0004, 0x20000):
            self.assertIsNone(ov._key_press(SimpleNamespace(keycode=77, state=state)))
            self.assertIsNone(ov._key_press(SimpleNamespace(keycode=87, state=state)))
        self.assertFalse(ov.wrap)
        ov._typing_focus = lambda: True
        self.assertIsNone(ov._key_press(SimpleNamespace(keycode=71, state=0)))
        self.assertFalse(ov.grain)

    def test_shift_aligns_brush_and_highlighter(self):
        for tool in ("brush", "highlighter"):
            ov = overlay.Overlay(None, None)
            ov.work = Image.new("RGB", (200, 200), "white")
            ov.base = ov.work.copy()
            ov.objects = []
            ov.undo_stack = []
            ov.box = (0, 0, 200, 200)
            ov.canvas = mock.Mock()
            ov.work_item = 1
            ov.tool = tool
            ov.color = "#FF453A"
            ov.thickness = "medium"
            ov._render = lambda: None
            ov.drawing = {
                "start": (20, 20),
                "end": (20, 20),
                "points": [(20, 20)],
                "items": [],
            }
            ov._move(SimpleNamespace(x=80, y=30, state=0x0001))
            self.assertEqual(ov.drawing["points"][-1], (80, 20), tool)
            ov._move(SimpleNamespace(x=30, y=100, state=0x0001))
            self.assertEqual(ov.drawing["points"][-1], (20, 100), tool)
            ov._move(SimpleNamespace(x=30, y=100, state=0))
            self.assertEqual(ov.drawing["points"][-1], (30, 100), tool)

    def test_shift_alignment_applies_on_release(self):
        ov = overlay.Overlay(None, None)
        ov.work = Image.new("RGB", (200, 200), "white")
        ov.base = ov.work.copy()
        ov.objects = []
        ov.undo_stack = []
        ov.box = (0, 0, 200, 200)
        ov.canvas = mock.Mock()
        ov.work_item = 1
        ov.tool = "brush"
        ov.color = "#FF453A"
        ov.thickness = "medium"
        ov._render = lambda: None
        ov.drawing = {
            "start": (20, 20),
            "end": (20, 20),
            "points": [(20, 20), (50, 25)],
            "items": [],
        }
        ov._up(SimpleNamespace(x=90, y=35, state=0x0001))
        self.assertEqual(ov.objects[0]["points"][-1], (90, 20))


class Step1Test(unittest.TestCase):
    def _overlay(self, size=(100, 80)):
        ov = overlay.Overlay(None, None)
        ov.work = Image.new("RGB", size, "white")
        ov.base = None
        ov.objects = []
        ov.undo_stack = []
        ov.stamp_count = 0
        ov.box = (0, 0, size[0], size[1])
        ov.vx = ov.vy = 0
        ov.vw, ov.vh = size
        ov.canvas = mock.Mock()
        ov.work_item = 1
        ov.outline = 2
        ov.obj_frame = None
        ov.obj_handles = {}
        ov.color = "#FF453A"
        ov.thickness = "medium"
        ov.tool = None
        ov.selected = None
        ov.obj_drag = None
        ov.drawing = None
        ov.text_edit = None
        ov.panel = None
        ov._typing_focus = lambda: False
        ov._render = lambda: None
        return ov

    def test_magnifier_image_zoom_and_hex(self):
        img = Image.new("RGB", (40, 40), "white")
        img.putpixel((20, 20), (255, 0, 0))
        mag = overlay.magnifier_image(img, 20, 20)
        self.assertEqual(mag.size, (overlay.MAG_SIZE, overlay.MAG_SIZE + overlay.MAG_BAR))
        self.assertEqual(overlay.image_hex(img, 20, 20), "#FF0000")
        # Center pixel cell (index 5..4? mapped to cx) is visibly red in the zoom.
        reds = [mag.getpixel((x, y)) for x in range(0, overlay.MAG_SIZE) for y in range(0, overlay.MAG_SIZE)]
        self.assertTrue(any(r > 200 and g < 80 and b < 80 for r, g, b in reds))

    def test_copy_magnifier_hex_and_hotkey(self):
        img = Image.new("RGB", (20, 20), (10, 20, 30))
        ov = self._overlay((20, 20))
        ov.magnifier_args = (img, 5, 5)
        with mock.patch("eclipse.overlay.pyperclip.copy") as copied:
            self.assertEqual(ov._key_press(SimpleNamespace(keycode=67, state=0)), "break")
            copied.assert_called_once_with("#0A141E")
        ov.magnifier_args = None
        self.assertIsNone(ov._key_press(SimpleNamespace(keycode=67, state=0)))

    def test_multi_spotlight_keeps_several_zones(self):
        img = Image.new("RGB", (100, 100), (200, 200, 200))
        objects = [
            {"kind": "spotlight", "box": (10, 10, 30, 30)},
            {"kind": "spotlight", "box": (60, 60, 90, 90)},
        ]
        result = overlay.render_objects(img, objects)
        self.assertEqual(result.getpixel((20, 20)), (200, 200, 200))
        self.assertEqual(result.getpixel((75, 75)), (200, 200, 200))
        outside = result.getpixel((50, 50))
        self.assertTrue(all(70 <= c <= 85 for c in outside), outside)

    def test_cutout_ellipse_lasso_alpha_png_and_wrap(self):
        base = Image.new("RGB", (100, 80), (255, 0, 0))
        oval = overlay.render_objects(
            base, [{"kind": "cutout_ellipse", "box": (20, 20, 80, 60)}]
        )
        self.assertEqual(oval.mode, "RGBA")
        self.assertEqual(oval.getpixel((50, 40))[3], 255)
        self.assertEqual(oval.getpixel((2, 2))[3], 0)
        lasso = overlay.render_objects(
            base,
            [{"kind": "cutout_lasso", "points": [(10, 10), (80, 10), (45, 70)]}],
        )
        self.assertEqual(lasso.getpixel((45, 30))[3], 255)
        self.assertEqual(lasso.getpixel((2, 2))[3], 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cut.png"
            oval.save(path, "PNG")
            with Image.open(path) as loaded:
                self.assertEqual(loaded.mode, "RGBA")
                self.assertEqual(loaded.getpixel((2, 2))[3], 0)
        wrapped = overlay.wrap_image(oval, padding=20, radius=8, gradient=1, frame="mac")
        self.assertEqual(wrapped.mode, "RGB")
        self.assertEqual(wrapped.size, (140, 150))
        self.assertEqual(wrapped.getpixel((70, 20 + 30 + 40)), (255, 0, 0))

    def test_cutout_preview_checkerboard_and_crop(self):
        base = Image.new("RGB", (100, 80), (255, 0, 0))
        oval = overlay.render_objects(
            base, [{"kind": "cutout_ellipse", "box": (20, 20, 80, 60)}]
        )
        preview = overlay.checkerboard_preview(oval)
        self.assertEqual(preview.mode, "RGB")
        self.assertEqual(preview.getpixel((50, 40)), (255, 0, 0))
        dark, light = (0x18, 0x1B, 0x20), (0x23, 0x27, 0x30)
        self.assertEqual(preview.getpixel((2, 2)), light)
        self.assertEqual(preview.getpixel((2, 10)), dark)
        self.assertIs(overlay.checkerboard_preview(base), base)
        cropped = overlay.crop_to_content(oval)
        self.assertEqual(cropped.size, (60, 40))
        self.assertEqual(cropped.mode, "RGBA")
        self.assertEqual(cropped.getpixel((0, 0))[3], 0)
        self.assertEqual(cropped.getpixel((30, 20)), (255, 0, 0, 255))
        lasso = overlay.render_objects(
            base,
            [{"kind": "cutout_lasso", "points": [(10, 10), (80, 10), (45, 70)]}],
        )
        lasso_bbox = lasso.getchannel("A").getbbox()
        lasso_crop = overlay.crop_to_content(lasso)
        self.assertEqual(lasso_crop.size, (lasso_bbox[2] - lasso_bbox[0], lasso_bbox[3] - lasso_bbox[1]))
        self.assertEqual(lasso_crop.getpixel((1, lasso_crop.height - 2))[3], 0)
        self.assertEqual(lasso_crop.getpixel((lasso_crop.width // 2, 2))[3], 255)
        self.assertIs(overlay.crop_to_content(base), base)
        with mock.patch.object(overlay.ImageTk, "PhotoImage") as photo:
            ov = overlay.Overlay(None, None)
            ov._set_work_photo(oval)
            self.assertEqual(photo.call_args[0][0].mode, "RGB")

    def test_act_crops_cutout_without_wrap(self):
        base = Image.new("RGB", (100, 80), (255, 0, 0))
        received = []
        master = mock.Mock()
        master.after = lambda _delay, fn: fn()
        ov = overlay.Overlay(
            master, lambda action, image, pos: received.append((action, image, pos))
        )
        ov.close = lambda: None
        ov.vx = ov.vy = 0
        ov.box = (0, 0, 100, 80)
        ov.base = base
        ov.objects = [{"kind": "cutout_ellipse", "box": (20, 20, 80, 60)}]
        ov.work = overlay.render_objects(base, ov.objects)
        ov._act("copy")
        self.assertEqual(received[-1][0], "copy")
        self.assertEqual(received[-1][1].size, (60, 40))
        self.assertEqual(received[-1][1].mode, "RGBA")
        self.assertEqual(received[-1][1].getpixel((0, 0))[3], 0)
        self.assertEqual(received[-1][1].getpixel((30, 20)), (255, 0, 0, 255))
        ov._act("save")
        self.assertEqual(received[-1][1].size, (60, 40))
        ov.wrap = True
        ov._act("copy")
        self.assertEqual(received[-1][1].mode, "RGB")
        self.assertGreater(received[-1][1].width, 60)

    def test_stickers_render_and_transform(self):
        for icon, _glyph in overlay.STICKERS:
            img = Image.new("RGB", (80, 80), "white")
            obj = {"kind": "sticker", "icon": icon, "center": (40, 40), "size": 60, "color": "#FF453A"}
            out = overlay.render_objects(img, [obj])
            self.assertNotEqual(out.tobytes(), img.tobytes(), icon)
        obj = {"kind": "sticker", "icon": "check", "center": (40, 40), "size": 60, "color": "#FF453A"}
        self.assertEqual(overlay.object_bbox(obj), (10, 10, 70, 70))
        overlay.move_object(obj, 5, -5)
        self.assertEqual(obj["center"], (45, 35))
        overlay.scale_object(obj, (45, 35), 100 / 60, 100 / 60)
        self.assertAlmostEqual(obj["center"][0], 45)
        self.assertAlmostEqual(obj["center"][1], 35)
        self.assertEqual(obj["size"], 100)

    def test_smart_trim_box_and_overlay_crop(self):
        img = Image.new("RGB", (80, 60), "white")
        img.paste((0, 0, 0), (20, 10, 50, 40))
        self.assertEqual(overlay.smart_trim_box(img, padding=5), (15, 5, 55, 45))
        self.assertEqual(overlay.smart_trim_box(img, padding=16), (4, 0, 66, 56))
        uniform = Image.new("RGB", (30, 20), "white")
        self.assertEqual(overlay.smart_trim_box(uniform), (0, 0, 30, 20))

        ov = self._overlay((100, 80))
        ov.shot = Image.new("RGB", (300, 300), "white")
        ov.shot.paste((0, 0, 0), (30, 20, 70, 50))
        ov.box = (10, 10, 110, 90)
        ov.base = ov.shot.crop(ov.box).copy()
        ov.work = ov.base.copy()
        ov.objects = [{"kind": "rect", "box": (20, 10, 60, 40), "color": "#FF453A", "width": 3}]
        ov.panel = object()
        ov.panel_size_label = mock.Mock()
        ov._measure_panel = mock.Mock()
        ov._place_panel = mock.Mock()
        ov._smart_trim()
        self.assertEqual(ov.box, (14, 10, 86, 66))
        self.assertEqual(ov.base.size, (72, 56))
        self.assertEqual(ov.objects[0]["box"], (16, 10, 56, 40))
        self.assertEqual(ov.undo_stack, [])
        ov.canvas.coords.assert_any_call(ov.work_item, 14, 10)
        ov.canvas.coords.assert_any_call(
            ov.outline, *overlay.selection_outline_coords(ov.box)
        )

    def test_measure_extent_and_ruler(self):
        img = Image.new("RGB", (100, 80), "white")
        img.paste((0, 0, 0), (20, 10, 60, 40))
        self.assertEqual(overlay.measure_extent(img, 40, 20), (20, 10, 59, 39))
        self.assertEqual(overlay.measure_extent(img, 0, 0), (0, 0, 99, 79))
        ov = self._overlay((100, 80))
        ov.work = img
        ov._show_ruler(40, 20)
        self.assertTrue(ov.ruler_items)
        texts = [
            call.args[2] if len(call.args) > 2 else call.kwargs.get("text")
            for call in ov.canvas.create_text.call_args_list
        ]
        label = [t for t in texts if isinstance(t, str) and "px" in t][-1]
        self.assertIn("20", label)
        self.assertIn("19", label)

    def test_ellipse_and_lasso_draw_cutout_objects(self):
        ov = self._overlay((100, 80))
        ov.tool = "ellipse"
        ov.drawing = {"start": (10, 10), "end": (70, 60), "items": []}
        ov._apply_drawing()
        self.assertEqual(ov.objects[0]["kind"], "cutout_ellipse")
        self.assertEqual(ov.work.mode, "RGBA")
        self.assertEqual(ov.work.getpixel((0, 0))[3], 0)
        ov.tool = "lasso"
        ov.drawing = {
            "start": (10, 10),
            "end": (70, 60),
            "items": [],
            "points": [(10, 10), (70, 10), (70, 60), (10, 50)],
        }
        ov._apply_drawing()
        self.assertEqual(ov.objects[-1]["kind"], "cutout_lasso")

    def test_blur_and_mosaic_draw_as_separate_objects(self):
        ov = self._overlay((100, 80))
        ov.work = Image.new("RGB", (100, 80), "white")
        ov.work.paste((0, 0, 0), (17, 0, 23, 80))
        for tool in ("gaussian", "blur"):
            ov.tool = tool
            ov.drawing = {"start": (10, 10), "end": (40, 40), "items": []}
            ov._apply_drawing()
        self.assertEqual([o["kind"] for o in ov.objects], ["gaussian", "blur"])
        self.assertTrue(ov.work.tobytes() != Image.new("RGB", (100, 80), "white").tobytes())
        region = ov.work.crop((10, 10, 40, 40))
        reds = region.tobytes()[0::3]
        self.assertTrue(any(0 < r < 255 for r in reds))

    def test_resize_preview_keeps_objects_aligned(self):
        ov = self._overlay((200, 160))
        ov.shot = Image.new("RGB", (300, 300), "white")
        ov.base = ov.work
        ov.box = (50, 50, 150, 130)
        ov.objects = [{"kind": "gaussian", "box": (10, 10, 40, 30)}]
        ov.resizing = {
            "dir": "w",
            "origin": (50, 50),
            "box": (50, 50, 150, 130),
            "rendered_box": (50, 50, 150, 130),
            "last": 0,
            "job": None,
            "work": ov.work,
        }
        ov._set_work_photo = mock.Mock()
        ov.box = (30, 50, 150, 130)
        ov._apply_resize_preview()
        self.assertEqual(ov.base.size, (120, 80))
        self.assertEqual(ov.objects[0]["box"], (30, 10, 60, 30))
        ov.box = (20, 50, 150, 130)
        ov._apply_resize_preview()
        self.assertEqual(ov.base.size, (130, 80))
        self.assertEqual(ov.objects[0]["box"], (40, 10, 70, 30))
        self.assertEqual(ov.resizing["rendered_box"], (20, 50, 150, 130))

    def test_wrap_presets_frames_and_config(self):
        img = Image.new("RGB", (100, 60), "white")
        default = overlay.wrap_image(img)
        self.assertEqual(
            overlay.wrap_image(
                img, gradient=len(overlay.WRAP_GRADIENTS), frame="bad"
            ).tobytes(),
            default.tobytes(),
        )
        for idx in range(len(overlay.WRAP_GRADIENTS)):
            out = overlay.wrap_image(img, padding=20, radius=8, gradient=idx)
            self.assertEqual(out.size, (140, 100))
            self.assertEqual(out.mode, "RGB")
        mac = overlay.wrap_image(img, padding=20, radius=8, frame="mac")
        self.assertEqual(mac.size, (140, 130))
        self.assertEqual(mac.getpixel((20 + 16, 20 + 15)), (255, 95, 87))
        win = overlay.wrap_image(img, padding=20, radius=8, frame="win")
        self.assertEqual(win.size, (140, 134))
        self.assertEqual(win.getpixel((70, 65)), (255, 255, 255))
        cfg = overlay.Overlay(None, None)
        cfg.apply_config({"wrap_preset": 99, "wrap_frame": "win"})
        self.assertEqual(cfg.wrap_preset, len(overlay.WRAP_GRADIENTS) - 1)
        self.assertEqual(cfg.wrap_frame, "win")
        cfg.apply_config({"wrap_frame": "weird"})
        self.assertEqual(cfg.wrap_frame, "none")
        self.assertEqual(config.DEFAULTS["wrap_preset"], 0)
        self.assertEqual(config.DEFAULTS["wrap_frame"], "none")


class Step2Test(unittest.TestCase):
    def test_history_edit_metadata_roundtrip_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(config, "APP_DIR", Path(tmp)):
                image = Image.new("RGB", (80, 50), "white")
                base = Image.new("RGB", (80, 50), (20, 30, 40))
                objects = [
                    {"kind": "arrow", "start": [5, 5], "end": [40, 20], "color": "#FF453A", "width": 3},
                    {"kind": "text", "pos": [10, 10], "text": "Hi", "size": 22, "color": "#FFFFFF"},
                ]
                meta = {
                    "base": base,
                    "objects": objects,
                    "wrap": True,
                    "wrap_padding": 24,
                    "wrap_radius": 8,
                    "wrap_preset": 2,
                    "wrap_frame": "mac",
                    "grain": True,
                    "grain_strength": 12,
                    "region": [100, 200, 180, 250],
                }
                entry = history.make_image_entry(image, meta=meta, key="k1")
                self.assertEqual(entry["size"], (80, 50))
                history.save([entry])
                folder = Path(tmp) / "history"
                self.assertEqual(len(list(folder.glob("*_edit.json"))), 1)
                self.assertEqual(len(list(folder.glob("*_base.png"))), 1)
                loaded = history.load()
                self.assertEqual(len(loaded), 1)
                edit = loaded[0]["edit"]
                self.assertEqual(edit["objects"], objects)
                self.assertEqual(edit["wrap_frame"], "mac")
                self.assertEqual(edit["wrap_preset"], 2)
                self.assertEqual(edit["grain_strength"], 12)
                self.assertEqual(edit["region"], [100, 200, 180, 250])
                self.assertEqual(edit["base"].getpixel((0, 0)), (20, 30, 40))
                # Rewriting keeps the same edit files.
                history.save(loaded)
                self.assertEqual(len(list(folder.glob("*_edit.json"))), 1)
                self.assertEqual(len(list(folder.glob("*.png"))), 3)  # image, thumb, base
                # Removing the entry cleans up its edit JSON and base PNG.
                history.save([])
                self.assertEqual(list(folder.iterdir()), [])

    def test_history_combine_vertical_horizontal_gap_and_alpha(self):
        first = {"kind": "image", "image": Image.new("RGB", (10, 10), "red")}
        second = {"kind": "image", "image": Image.new("RGB", (20, 5), "blue")}
        vertical = history.combine([first, second], "vertical", gap=4)
        self.assertEqual(vertical.size, (20, 19))
        self.assertEqual(vertical.getpixel((0, 0)), (10, 10, 10))
        self.assertEqual(vertical.getpixel((5, 0)), (255, 0, 0))
        self.assertEqual(vertical.getpixel((0, 9)), (10, 10, 10))
        self.assertEqual(vertical.getpixel((10, 9)), (255, 0, 0))
        for y in range(10, 14):
            self.assertEqual(vertical.getpixel((0, y)), (10, 10, 10))
        self.assertEqual(vertical.getpixel((0, 14)), (0, 0, 255))
        horizontal = history.combine([first, second], "horizontal", gap=4)
        self.assertEqual(horizontal.size, (34, 10))
        self.assertEqual(horizontal.getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(horizontal.getpixel((11, 0)), (10, 10, 10))
        self.assertEqual(horizontal.getpixel((14, 0)), (10, 10, 10))
        self.assertEqual(horizontal.getpixel((14, 2)), (0, 0, 255))
        alpha = Image.new("RGBA", (4, 4), (255, 0, 0, 0))
        alpha.putpixel((0, 0), (0, 255, 0, 255))
        combined = history.combine(
            [{"kind": "image", "image": alpha}, {"kind": "image", "image": alpha}],
            "vertical",
            gap=0,
        )
        self.assertEqual(combined.mode, "RGB")
        self.assertEqual(combined.getpixel((0, 0)), (0, 255, 0))
        self.assertEqual(combined.getpixel((1, 1)), (10, 10, 10))
        with self.assertRaises(ValueError):
            history.combine([first], "vertical")
        with self.assertRaises(ValueError):
            history.combine([{"kind": "text", "text": "x"}, first], "vertical")
        with self.assertRaises(ValueError):
            history.combine([first, second], "diagonal")

    def test_edit_meta_captures_layers_and_region(self):
        ov = overlay.Overlay(None, None)
        ov.base = Image.new("RGB", (40, 40), "white")
        ov.box = (10, 20, 50, 60)
        ov.vx, ov.vy = 100, 200
        ov.objects = [{"kind": "rect", "box": (1, 2, 3, 4), "color": "#FF453A", "width": 3}]
        ov.wrap = True
        ov.wrap_padding = 24
        ov.wrap_radius = 8
        ov.wrap_preset = 3
        ov.wrap_frame = "win"
        ov.grain = True
        ov.grain_strength = 15
        meta = ov._edit_meta()
        self.assertEqual(meta["region"], [110, 220, 150, 260])
        self.assertEqual(meta["objects"], ov.objects)
        self.assertEqual((meta["wrap_frame"], meta["wrap_preset"]), ("win", 3))
        self.assertTrue(meta["grain"])
        self.assertIsNot(meta["base"], ov.base)
        self.assertEqual(meta["base"].tobytes(), ov.base.tobytes())

    def test_on_action_copy_records_editable_entry(self):
        entries = []
        fake = mock.Mock()
        fake.notify = lambda _m: None
        fake.watcher = mock.Mock()
        fake._remember_entry = entries.append
        image = Image.new("RGB", (30, 20), "white")
        image._eclipse_meta = {"base": Image.new("RGB", (30, 20), "black"), "objects": []}
        with mock.patch.object(clipboard, "copy_image") as copied:
            app.EclipseApp.on_action(fake, "copy", image)
        copied.assert_called_once_with(image)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["edit"]["objects"], [])
        self.assertEqual(
            fake.watcher._last, ("image", clipboard._image_key(image.convert("RGB")))
        )

    def test_dnd_hdrop_and_com_methods(self):
        path = r"C:\Temp\eclipse_test.png"
        raw = dnd.hdrop_bytes([path])
        self.assertEqual(len(raw), ctypes.sizeof(dnd.DROPFILES) + (len(path) + 2) * 2)
        header = dnd.DROPFILES.from_buffer_copy(raw)
        self.assertEqual(header.pFiles, ctypes.sizeof(dnd.DROPFILES))
        self.assertEqual(bool(header.fWide), True)
        text = raw[ctypes.sizeof(dnd.DROPFILES):].decode("utf-16-le")
        self.assertEqual(text, path + "\0\0")
        data = dnd.FileDataObject(path)
        self.assertEqual(len(data._cbs), 12)
        fmt = dnd.FORMATETC(cfFormat=dnd.CF_HDROP, tymed=dnd.TYMED_HGLOBAL)
        self.assertEqual(data._query_get_data(None, ctypes.byref(fmt)), dnd.S_OK)
        bad = dnd.FORMATETC(cfFormat=1, tymed=dnd.TYMED_HGLOBAL)
        self.assertEqual(data._query_get_data(None, ctypes.byref(bad)), dnd.DV_E_FORMATETC)
        med = dnd.STGMEDIUM()
        self.assertEqual(data._get_data(None, ctypes.byref(fmt), ctypes.byref(med)), dnd.S_OK)
        self.assertEqual(med.tymed, dnd.TYMED_HGLOBAL)
        ptr = dnd.kernel32.GlobalLock(med.hGlobal)
        try:
            size = ctypes.sizeof(dnd.DROPFILES) + (len(path) + 2) * 2
            self.assertEqual(ctypes.string_at(ptr, size), raw)
        finally:
            dnd.kernel32.GlobalUnlock(med.hGlobal)
            dnd.kernel32.GlobalFree(med.hGlobal)
        # QueryInterface through the real vtable slot 0.
        proto = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
        )
        query = proto(data._vtbl[0])
        out = ctypes.c_void_p()
        iid = (ctypes.c_char * 16).from_buffer_copy(dnd.IID_IDATAOBJECT)
        self.assertEqual(query(data.ptr, ctypes.byref(iid), ctypes.byref(out)), dnd.S_OK)
        self.assertEqual(out.value, data.ptr)
        wrong = (ctypes.c_char * 16).from_buffer_copy(dnd.IID_IDROPSOURCE)
        result = query(data.ptr, ctypes.byref(wrong), ctypes.byref(out)) & 0xFFFFFFFF
        self.assertEqual(result, dnd.E_NOINTERFACE)
        # EnumFormatEtc through vtable slot 8 yields CF_HDROP via IEnumFORMATETC.
        enum_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)
        )
        enum_fmt = enum_proto(data._vtbl[8])
        enum_ptr = ctypes.c_void_p()
        self.assertEqual(
            enum_fmt(data.ptr, dnd.DATADIR_GET, ctypes.byref(enum_ptr)), dnd.S_OK
        )
        self.assertTrue(enum_ptr.value)
        enum = data._enums[0]
        self.assertEqual(enum_ptr.value, enum.ptr)
        next_proto = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.POINTER(dnd.FORMATETC),
            ctypes.POINTER(ctypes.c_ulong),
        )
        next_fmt = next_proto(enum._vtbl[3])
        out_fmt = dnd.FORMATETC()
        fetched = ctypes.c_ulong(0)
        self.assertEqual(
            next_fmt(enum.ptr, 1, ctypes.byref(out_fmt), ctypes.byref(fetched)), dnd.S_OK
        )
        self.assertEqual((out_fmt.cfFormat, out_fmt.tymed, fetched.value), (dnd.CF_HDROP, dnd.TYMED_HGLOBAL, 1))
        self.assertEqual(
            next_fmt(enum.ptr, 1, ctypes.byref(out_fmt), ctypes.byref(fetched)), dnd.S_FALSE
        )
        # Outgoing direction is not supported.
        self.assertEqual(
            enum_fmt(data.ptr, 2, ctypes.byref(enum_ptr)) & 0xFFFFFFFF, dnd.E_NOTIMPL
        )
        source = dnd.DropSource()
        self.assertEqual(len(source._cbs), 5)
        self.assertEqual(source._query_continue_drag(None, True, dnd.MK_LBUTTON), dnd.DRAGDROP_S_CANCEL)
        self.assertEqual(source._query_continue_drag(None, False, 0), dnd.DRAGDROP_S_DROP)
        self.assertEqual(source._query_continue_drag(None, False, dnd.MK_LBUTTON), dnd.S_OK)
        self.assertEqual(source._give_feedback(None, 1), dnd.DRAGDROP_S_USEDEFAULTCURSORS)

    def test_pin_alpha_scale_and_click_through(self):
        self.assertEqual(ui.clamp_alpha(0.05), 0.2)
        self.assertEqual(ui.clamp_alpha(5), 1.0)
        self.assertAlmostEqual(ui.clamp_alpha(0.55), 0.55)
        self.assertEqual(ui.scale_window_size((100, 50), 2.0), (200, 100))
        self.assertEqual(ui.scale_window_size((10, 10), 1.0), (24, 24))
        self.assertEqual(ui.scale_window_size((100, 50), 100), (800, 400))
        fake_user = mock.Mock()
        fake_user.GetWindowLongPtrW.return_value = 0
        fake_user.SetWindowLongPtrW.return_value = 0
        with mock.patch.object(ui.ctypes, "windll", mock.Mock(user32=fake_user)):
            ui.set_click_through(1234, True)
            args = fake_user.SetWindowLongPtrW.call_args.args
            self.assertEqual(args[0].value, 1234)
            self.assertEqual(args[1], ui.GWL_EXSTYLE)
            self.assertEqual(args[2] & (ui.WS_EX_TRANSPARENT | ui.WS_EX_LAYERED), ui.WS_EX_TRANSPARENT | ui.WS_EX_LAYERED)
            fake_user.GetWindowLongPtrW.return_value = args[2]
            ui.set_click_through(1234, False)
            args = fake_user.SetWindowLongPtrW.call_args.args
            self.assertFalse(args[2] & ui.WS_EX_TRANSPARENT)
            self.assertTrue(args[2] & ui.WS_EX_LAYERED)

    def test_monitors_mapping_and_fallback(self):
        fake = mock.Mock()
        fake.MonitorFromPoint.return_value = 777

        def fill_info(hmon, ptr):
            info = ptr._obj
            info.rcMonitor.left = -1920
            info.rcMonitor.top = 0
            info.rcMonitor.right = 0
            info.rcMonitor.bottom = 1080
            return 1

        def fill_pt(ptr):
            ptr._obj.x = -50
            ptr._obj.y = 120
            return 1

        fake.GetMonitorInfoW.side_effect = fill_info
        fake.GetCursorPos.side_effect = fill_pt
        with mock.patch.object(monitors, "user32", fake):
            self.assertEqual(monitors.monitor_rect(-50, 120), (-1920, 0, 0, 1080))
            self.assertEqual(monitors.cursor_pos(), (-50, 120))
            self.assertEqual(monitors.cursor_monitor_bbox(), (-1920, 0, 0, 1080))
        fake2 = mock.Mock()
        fake2.MonitorFromPoint.return_value = 0
        fake2.GetCursorPos.return_value = 0
        fake2.GetSystemMetrics.side_effect = lambda i: {76: -1920, 77: 0, 78: 3840, 79: 1080}[i]
        with mock.patch.object(monitors, "user32", fake2):
            self.assertEqual(monitors.cursor_monitor_bbox(), (-1920, 0, 1920, 1080))
        self.assertEqual(config.DEFAULTS["monitor_hotkey"], "ctrl+alt+m")
        self.assertEqual(hotkeys.parse("ctrl+alt+m"), (0x0003, 0x4D))


class Step3ThemeTest(unittest.TestCase):
    def test_version_and_dotify_palette(self):
        self.assertEqual(APP_VERSION, "2.0.0")
        self.assertEqual(theme.BG, "#0A0B0A")
        self.assertEqual(theme.CARD, "#121417")
        self.assertEqual(theme.BORDER, "#22262E")
        self.assertEqual(theme.WHITE_PILL, "#FFFFFF")
        self.assertEqual(theme.WHITE_PILL_HOVER, "#E5E7EB")
        self.assertEqual(theme.ON_WHITE, "#0A0B0A")

    def test_fonts_are_readable_and_display_font_is_bounded(self):
        for font in (
            theme.FONT,
            theme.FONT_SMALL,
            theme.FONT_MEDIUM,
            theme.FONT_BOLD,
            theme.FONT_BOLD_SMALL,
            theme.FONT_SUBTITLE,
            theme.FONT_BADGE,
            theme.FONT_EDITOR,
            theme.MONO,
        ):
            self.assertGreaterEqual(font[1], 12, font)
        self.assertIn(theme.FONT_TITLE[1], range(22, 27))
        self.assertEqual(theme.FONT_TITLE[2], "bold")

    @unittest.skipUnless(theme.sys.platform == "win32", "Windows fonts only")
    def test_register_fonts_uses_private_flag(self):
        fake_gdi = mock.Mock()
        fake_gdi.AddFontResourceExW.return_value = 1
        fake_windll = mock.Mock(gdi32=fake_gdi)
        with mock.patch.object(theme.ctypes, "windll", fake_windll):
            loaded = theme.register_fonts()
        self.assertEqual(len(loaded), 3)
        calls = fake_gdi.AddFontResourceExW.call_args_list
        self.assertEqual(len(calls), 3)
        for call, name in zip(calls, theme.FONT_FILES):
            path, flags = call.args[0], call.args[1]
            self.assertEqual(flags, 0x10)
            self.assertTrue(path.endswith(name))
            self.assertTrue(Path(path).exists())

    def test_register_fonts_missing_windll_returns_empty(self):
        with mock.patch.object(theme.ctypes, "windll", None):
            self.assertEqual(theme.register_fonts(), [])

    def test_select_fonts_falls_back_without_bundled_families(self):
        names = (
            "FONT_FAMILY",
            "FONT_MEDIUM_FAMILY",
            "FONT_DISPLAY_FAMILY",
            "MONO_FAMILY",
            "FONT",
            "FONT_SMALL",
            "FONT_MEDIUM",
            "FONT_BOLD",
            "FONT_BOLD_SMALL",
            "FONT_TITLE",
            "FONT_SUBTITLE",
            "FONT_BADGE",
            "FONT_EDITOR",
            "MONO",
        )
        saved = {name: getattr(theme, name) for name in names}
        try:
            with mock.patch("tkinter.font.families", return_value=()):
                theme.select_fonts(None)
            self.assertEqual(theme.FONT_FAMILY, "Segoe UI")
            self.assertEqual(theme.FONT_DISPLAY_FAMILY, "Segoe UI")
            self.assertEqual(theme.MONO_FAMILY, "Consolas")
            self.assertEqual(theme.FONT, ("Segoe UI", 13))
        finally:
            for name, value in saved.items():
                setattr(theme, name, value)

    def test_icon_renders_sizes(self):
        for size in (16, 32, 256):
            img = icon._crescent(size)
            self.assertEqual(img.size, (size, size))
            self.assertGreater(len(img.getcolors(maxcolors=100000)), 4)


if __name__ == "__main__":
    unittest.main()

