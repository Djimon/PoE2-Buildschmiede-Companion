import sys
import tkinter as tk
import tkinter.font as tkfont
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from ui_kit import (OFFSCREEN, Check, Column, ScrollArea, Section, Split, StatBlock, Style, Switch, Tab,  # noqa: E402
                    TabBar, Table, ToolWindow)

THEME = SimpleNamespace(panel="#101010", edge="#303030", text="#e0e0e0", accent="#e0b050", control="#1a1a1a",
                        active="#2a2418", field_color="#0c0c0c")


class Layout:
    def __init__(self, root):
        self.root, self.fonts = root, {}

    def px(self, value):
        return value

    def font(self, family, points, weight="normal"):
        key = (family, points, weight)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(root=self.root, family=family, size=-round(points * 4 / 3), weight=weight)
        return self.fonts[key]


def app_for(root):
    return SimpleNamespace(root=root, theme=THEME, current=SimpleNamespace(layout=Layout(root)),
                           theme_font=lambda heading=False: "TkDefaultFont")


def labels(widget):
    found = [widget] if isinstance(widget, tk.Label) else []
    for child in widget.winfo_children():
        found += labels(child)
    return found


class KitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:                              # one Tk for all tests: many in one process can fail on Windows
            cls.root = tk.Tk()
        except tk.TclError as error:      # no display
            raise unittest.SkipTest(str(error))
        cls.root.withdraw()
        cls.app = app_for(cls.root)
        cls.style = Style(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        # Tk delivers clicks only to shown widgets: a window far off screen
        self.top = tk.Toplevel(self.root)
        self.top.overrideredirect(True)
        self.top.geometry(f"+{OFFSCREEN}+{OFFSCREEN}")

    def click(self, widget):
        self.top.update()
        widget.event_generate("<Button-1>", x=2, y=2)
        self.top.update()

    def tearDown(self):
        for child in self.root.winfo_children():
            child.destroy()

    def test_style_tokens_and_values(self):
        self.assertEqual(self.style.color("accent"), THEME.accent)
        self.assertEqual(self.style.color("field"), THEME.field_color)
        self.assertEqual(self.style.color("bad"), "#ff907f")
        self.assertEqual(self.style.color("#123456"), "#123456")
        self.assertNotEqual(self.style.muted, THEME.text)

    def test_tabs_open_one_is_not_clickable_others_are(self):
        picked = []
        for look in ("header", "panel", "chips", "switch"):
            bar = TabBar(self.top, self.style, [Tab("a", "Eins", count=3, hint="Strg+1"), Tab("b", "Zwei")], "a",
                         picked.append, look=look)
            bar.pack()
            texts = [label.cget("text") for label in labels(bar)]
            self.assertIn("Eins  3", texts, look)
            self.click(next(label for label in labels(bar) if label.cget("text") == "Zwei"))
            self.click(next(label for label in labels(bar) if label.cget("text") == "Eins  3"))
        self.assertEqual(picked, ["b"] * 4)

    def test_switch_and_check_report_the_new_value(self):
        seen = []
        switch = Switch(self.top, self.style, [("sum", "Σ Summe"), ("order", "↓ Verlauf")], "sum", seen.append)
        check = Check(self.top, self.style, "Städte", True, seen.append)
        dot = Check(self.top, self.style, "Omen", False, seen.append, look="dot")
        for widget in (switch, check, dot):
            widget.pack()
        self.click(next(label for label in labels(switch) if label.cget("text") == "↓ Verlauf"))
        self.click(check.label)
        self.assertEqual(dot.label.cget("text"), "○ Omen")
        self.click(dot.label)
        self.assertEqual(seen, ["order", False, True])

    def test_table_columns_fit_their_widest_cell_and_cells_can_be_highlighted(self):
        rows = [("Kingsmarch", 53, "2:45 h"), ("A", 1, "–")]
        table = Table(self.root, self.style, [Column("Gebiet"), "Stufe", Column("Zeit", color="info")], rows,
                      cell_color=lambda row, column, _values: "#00ff00" if (row, column) == (1, 2) else None)
        font = self.style.font(9)
        self.assertGreaterEqual(table.widths[0], font.measure("Kingsmarch"))
        colors = {table.itemcget(item, "text"): table.itemcget(item, "fill") for item in table.find_all()}
        self.assertEqual(colors["2:45 h"], "#87ecff")
        self.assertEqual(colors["–"], "#00ff00")
        self.assertEqual(table.itemcget(table.find_all()[0], "anchor"), "w")       # first column left

    def test_scroll_area_scrolls_only_when_the_content_overflows(self):
        top = tk.Toplevel(self.root)
        top.geometry(f"+{OFFSCREEN}+{OFFSCREEN}")
        area = ScrollArea(top, self.style, width=200, height=100)
        area.pack()
        for index in range(3):
            tk.Label(area.inner, text=f"Zeile {index}").pack()
        top.update()
        self.assertFalse(area.bar.needed())
        for index in range(40):
            tk.Label(area.inner, text=f"Mehr {index}").pack()
        top.update()
        self.assertTrue(area.bar.needed())
        area.scroll(3)
        self.assertGreater(area.position(), 0)
        area.fit(max_height=50)
        self.assertEqual(int(area.canvas.cget("height")), 50)

    def test_containers_build(self):
        split = Split(self.root, self.style, orientation="horizontal")
        self.assertIsNot(split.left, split.right)
        stacked = Split(self.root, self.style, orientation="vertical")
        self.assertIs(stacked.left, stacked.right)                # one column: the same frame
        section = Section(self.root, self.style, "WÄHRUNG", line=False)
        self.assertEqual(section.title.cget("text"), "WÄHRUNG")
        block = StatBlock(self.root, self.style, "5:19 h", "Gesamtzeit", parts=[("⚔ 2:17 h", "accent")])
        self.assertIn("5:19 h", [label.cget("text") for label in labels(block)])

    def test_tool_window_redraws_in_place_and_keeps_the_scroll_position(self):
        class Window(ToolWindow):
            builds = 0

            def build(self):
                Window.builds += 1
                outer = self.frame()
                self.titlebar(outer, title="Test")
                area = self.scroll_area(outer, "list", width=200, height=80)
                area.pack()
                for index in range(60):
                    tk.Label(area.inner, text=f"Zeile {index}").pack()

        window = Window(self.app)
        window.redraw()
        window.win.geometry(f"+{OFFSCREEN}+{OFFSCREEN + 10}")
        window.win.deiconify()
        self.root.update()
        window.scrolls["list"].scroll(10)
        position = window.scrolls["list"].position()
        first = window.win
        window.redraw(keep_scroll=True)
        self.assertIsNot(window.win, first)                       # drawn anew and swapped in
        self.assertFalse(first.winfo_exists())
        self.assertEqual((window.win.winfo_x(), window.win.winfo_y()), (OFFSCREEN, OFFSCREEN + 10))
        self.assertAlmostEqual(window.scrolls["list"].position(), position, places=2)
        self.assertEqual(Window.builds, 2)
        window.close()
        self.assertFalse(window.alive())


if __name__ == "__main__":
    unittest.main()
