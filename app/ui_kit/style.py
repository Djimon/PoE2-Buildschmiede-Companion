"""Level 1 of the kit: colours, fonts and sizes, taken from the overlay theme.

Everything above this level asks a Style for its colours and fonts instead of reading the theme itself. The Style
reads the app's theme on every access, so a theme switch in the overlay reaches every window at its next redraw.
"""

from __future__ import annotations

from poe2_overlay_theme_art import mix_color

# Signal colours that mean the same in every window (good / risky / bad / plain information).
TONES = {"good": "#a0ee7d", "warn": "#f2cd69", "bad": "#ff907f", "info": "#87ecff"}


class Style:
    """Colours and fonts of the overlay theme, with a few derived shades.

    Colour tokens (usable wherever the kit takes a colour name): panel, edge, text, accent, control, active, field,
    muted, card and the TONES. Anything else is taken as a colour value ("#rrggbb")."""

    def __init__(self, app):
        self.app = app
        self.layout = app.current.layout

    # -- theme ---------------------------------------------------------------------------------------------
    @property
    def theme(self):
        return self.app.theme

    def px(self, value):
        return self.layout.px(value)

    def font(self, size=9, weight="normal", heading=False):
        return self.layout.font(self.app.theme_font(heading=heading), size, weight)

    # -- colours -------------------------------------------------------------------------------------------
    @property
    def panel(self):
        return self.theme.panel

    @property
    def edge(self):
        return self.theme.edge

    @property
    def text(self):
        return self.theme.text

    @property
    def accent(self):
        return self.theme.accent

    @property
    def control(self):
        return self.theme.control

    @property
    def active(self):
        return self.theme.active

    @property
    def field(self):
        return self.theme.field_color

    @property
    def muted(self):
        """Secondary text: labels, hints, inactive tabs."""
        return mix_color(self.theme.panel, self.theme.text, 0.62)

    @property
    def card(self):
        """A recessed surface on the panel (item card, boxes)."""
        return mix_color(self.theme.panel, "#000000", 0.3)

    def faint(self, amount, base=None):
        """Text colour faded into `base` (default: the panel) by `amount` (0 = base, 1 = text)."""
        return mix_color(base or self.theme.panel, self.theme.text, amount)

    def hover(self, base):
        """The shade a clickable surface of colour `base` takes under the mouse."""
        return mix_color(base, self.theme.text, 0.08)

    def tint(self, base, color, amount):
        return mix_color(base, color, amount)

    def color(self, token):
        """A token name ("accent", "muted", "bad" ...) or a colour value."""
        if token is None:
            return None
        if token in TONES:
            return TONES[token]
        value = getattr(self, token, None) if token.isidentifier() else None
        return value if isinstance(value, str) else token
