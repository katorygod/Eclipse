import tempfile
import unittest
import winreg
from datetime import datetime
from pathlib import Path
from unittest import mock

import pyperclip
from PIL import Image

from eclipse import app, autostart, clipboard, config, history, hotkeys, overlay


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
                cfg["save_dir"] = str(Path(tmp) / "shots")
                config.save(cfg)
                self.assertEqual(config.load()["save_dir"], cfg["save_dir"])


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
        img = Image.new("RGB", (8, 8), (59, 130, 246))
        clipboard.copy_image(img)
        back = clipboard.ImageGrab.grabclipboard()
        self.assertIsInstance(back, Image.Image)
        self.assertEqual(back.size, (8, 8))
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


if __name__ == "__main__":
    unittest.main()

