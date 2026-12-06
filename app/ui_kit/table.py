"""Level 4 of the kit: a table drawn as text on one canvas.

A label per cell made long tables (hundreds of rows) slow to build and to tear down on every click; one canvas with
text items is fast at any length.
"""

from __future__ import annotations

from dataclasses import dataclass
import tkinter as tk


@dataclass
class Column:
    title: str
    align: str = ""          # "w" or "e"; empty: the first column left, the others right
    color: object = None     # colour token/value, or a callable(row values) -> colour


class Table(tk.Canvas):
    """columns: Column objects or plain titles; rows: sequences of values (shown with str()).
    cell_color(row index, column index, row values) -> colour or None: a hook for highlighting single cells
    (e.g. the fastest times in green); it wins over the column colour."""

    def __init__(self, parent, style, columns, rows, *, cell_color=None, size=9, head_size=8, bg=None):
        self.style = style
        self.columns = [column if isinstance(column, Column) else Column(column) for column in columns]
        background = bg or parent.cget("bg")
        head_font, cell_font = style.font(head_size, "bold"), style.font(size)
        self.pad = style.px(4)
        texts = [[str(value) for value in values] for values in rows]
        self.widths = [max([head_font.measure(column.title)] + [cell_font.measure(row[index]) for row in texts])
                       + 2 * self.pad for index, column in enumerate(self.columns)]
        self.head_height = head_font.metrics("linespace") + style.px(2)
        self.line = cell_font.metrics("linespace") + style.px(5)
        super().__init__(parent, bg=background, highlightthickness=0, bd=0, width=sum(self.widths),
                         height=self.head_height + self.line * len(rows))
        self.lefts = [sum(self.widths[:index]) for index in range(len(self.columns))]
        for index, column in enumerate(self.columns):
            self._put(index, self.head_height // 2, column.title, style.muted, head_font)
        for row, values in enumerate(rows):
            y = self.head_height + self.line * row + self.line // 2
            for index, column in enumerate(self.columns):
                color = column.color(values) if callable(column.color) else style.color(column.color)
                if cell_color is not None:
                    color = cell_color(row, index, values) or color
                self._put(index, y, texts[row][index], color or style.text, cell_font)

    def _put(self, index, y, value, color, font):
        align = self.columns[index].align or ("w" if index == 0 else "e")
        x = self.lefts[index] + self.pad if align == "w" else self.lefts[index] + self.widths[index] - self.pad
        self.create_text(x, y, text=value, fill=color, font=font, anchor=align)
