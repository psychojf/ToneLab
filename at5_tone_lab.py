"""AT5 Tone Lab: Tkinter interface on top of at5core.

Every pane is a small class registered in one of the lists below; MainWindow builds whatever is
registered. A pane gets (parent widget, window) and implements refresh(), plus on_select() when it
follows the selected block. The library and the side panes are built in a Section - a card with a
header - whose 'info' variable is the short text at the right of that header. A pane adds its own
commands to the menus of the top bar with window.menu_item(), and explains its widgets with
Tooltip. What the user arranges by hand (window places, dividers, column widths) goes through
UiState and comes back at the next start."""
import json
import os
import re
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import at5core as core

FONT = "Segoe UI"
# bg: behind everything. well: lists and the chain. panel: the cards. field: what can be typed in or pressed.
COLORS = {"bg": "#131519", "well": "#191c21", "panel": "#20232a", "field": "#2c3039", "line": "#3b404c",
          "text": "#eceef2", "soft": "#c8cdd7", "dim": "#939aa8", "faint": "#636a78",
          "accent": "#f0a030", "pick": "#2d5d94",
          "fx": "#35628f", "amp": "#9a5127", "cab": "#3f7a4a", "off": "#30343c",
          "select": "#ffd166", "changed": "#ff6b5e", "zone": "#3f8f5e",
          "error": "#ff7b72", "warning": "#e3b341", "good": "#6fcf8f",
          "stripe": "#1f2229", "shadow": "#0c0d10", "led": "#454a55"}
LIGHT = {"fx": "#6aa5df", "amp": "#e08a4a", "cab": "#6fbf80"}       # the stripe that says what a block is


def mix(a, b, t):
    """The colour a fraction t of the way from a to b, both '#rrggbb'."""
    pa, pb = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def round_rect(canvas, x0, y0, x1, y1, r, **kw):
    """A rectangle with rounded corners on a canvas: one smoothed polygon, so fill and outline work as usual."""
    r = max(0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    points = (x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
              x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0)
    return canvas.create_polygon(points, smooth=True, **kw)


def zebra(tree):
    """Every other row of a table a shade lighter, so a long line is easy to follow across."""
    tree.tag_configure("odd", background=COLORS["stripe"])
    for i, iid in enumerate(tree.get_children()):
        tags = [t for t in tree.item(iid, "tags") or () if t != "odd"]
        tree.item(iid, tags=tags + ["odd"] if i % 2 else tags)

CENTER_TABS, SIDE_PANES, TOOLBAR_PARTS, CHAIN_PARTS, LIBRARY_PARTS = [], [], [], [], []


def register(registry, title=""):
    """Class decorator: add a pane to one of the registries above."""
    def wrap(cls):
        registry.append((title, cls))
        return cls
    return wrap


GEOMETRY = re.compile(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$")


def screen_of(widget):
    """(left, top, right, bottom) of the whole desktop, every monitor included."""
    try:
        import ctypes
        metric = ctypes.windll.user32.GetSystemMetrics
        left, top = metric(76), metric(77)
        return left, top, left + metric(78), top + metric(79)
    except (AttributeError, OSError):                 # not Windows
        return 0, 0, widget.winfo_screenwidth(), widget.winfo_screenheight()


def on_screen(geometry, screen):
    """A saved 'WxH+X+Y' as it can be used now: the position is dropped when the title bar would be
    out of reach (a monitor that is gone), and anything unreadable gives ''."""
    m = GEOMETRY.match(geometry or "")
    if not m:
        return ""
    w, h, x, y = (int(v) for v in m.groups())
    left, top, right, bottom = screen
    reachable = x + w - 120 >= left and x + 120 <= right and top - 20 <= y <= bottom - 60
    return geometry if reachable else f"{w}x{h}"


class UiState:
    """The layout the user arranged by hand - window places, dividers, column widths, the open tab -
    kept in a JSON file and put back at the next start. Without a path nothing is read or written."""

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.data, self.collectors = {}, []
        if self.path is not None and self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                loaded = None
            self.data = loaded if isinstance(loaded, dict) else {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        """Ask every widget that is still there for its layout, then write the file."""
        self.collectors = [collect for collect in self.collectors if collect() is not False]
        if self.path is None:
            return
        try:
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass                                      # a layout that cannot be written is not worth an error box

    def window(self, top, key):
        """Give a window the size and place it had last time, and keep following it."""
        was = self.get(key) or {}
        place = on_screen(was.get("geometry", ""), screen_of(top))
        if place:
            top.geometry(place)
        if was.get("zoomed"):
            try:
                top.state("zoomed")
            except tk.TclError:
                pass

        def note(event=None):
            if event is not None and event.widget is not top:
                return None
            try:
                shown = top.state()
            except tk.TclError:
                return False                          # the window is gone
            if shown in ("normal", "zoomed"):
                entry = dict(self.get(key) or {})
                if shown == "normal":                 # the size to come back to when it is not maximised
                    entry["geometry"] = top.geometry()
                entry["zoomed"] = shown == "zoomed"
                self.set(key, entry)
            return None

        top.bind("<Configure>", note, add="+")
        self.collectors.append(note)

    def sashes(self, paned, key):
        """Put the dividers of a paned window back once it has a size, as if the window had simply been
        resized since they were saved: the difference goes to the panes that have a weight."""
        vertical = str(paned.cget("orient")) == "vertical"
        placed = []

        def extent():
            return paned.winfo_height() if vertical else paned.winfo_width()

        def place():
            if placed or not paned.winfo_exists() or extent() <= 1:
                return
            placed.append(True)
            was = self.get(key) or {}
            weights = [int(paned.pane(pane, "weight")) for pane in paned.panes()]
            at = was.get("at", [])
            if len(at) != len(weights) - 1:
                return
            grow = extent() - was.get("extent", extent())
            for _twice in range(2):                   # a divider cannot pass its neighbour: settle in two rounds
                for i, pos in enumerate(at):
                    paned.sashpos(i, round(pos + grow * sum(weights[:i + 1]) / (sum(weights) or 1)))

        def collect():
            if not paned.winfo_exists():
                return False
            if placed:                                # never shown (a tab not visited): keep what was saved
                self.set(key, {"extent": extent(), "at": [paned.sashpos(i) for i in range(len(paned.panes()) - 1)]})
            return None

        paned.bind("<Configure>", lambda _e: paned.after_idle(place), add="+")
        self.collectors.append(collect)

    def columns(self, tree, key):
        """Give a table the column widths it had last time, and remember the ones the user drags."""
        names = ("#0",) + tuple(tree["columns"])
        for name, width in (self.get(key) or {}).items():
            if name in names:
                tree.column(name, width=int(width))

        def collect(_event=None):
            if not tree.winfo_exists():
                return False
            self.set(key, {name: int(tree.column(name, "width")) for name in names})
            return None

        tree.bind("<ButtonRelease-1>", collect, add="+")
        self.collectors.append(collect)


def apply_theme(root):
    """One dark look for everything - fonts, colours and the ttk styles - on top of clam. Returns its name."""
    c = COLORS
    for name, family, size, weight in (("TkDefaultFont", FONT, 10, "normal"), ("TkTextFont", FONT, 10, "normal"),
                                       ("TkMenuFont", FONT, 10, "normal"), ("TkHeadingFont", FONT, 9, "bold"),
                                       ("TkFixedFont", "Consolas", 10, "normal")):
        tkfont.nametofont(name, root=root).configure(family=family, size=size, weight=weight)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=c["panel"], foreground=c["text"], fieldbackground=c["field"],
                    bordercolor=c["line"], lightcolor=c["panel"], darkcolor=c["panel"], troughcolor=c["well"],
                    insertcolor=c["text"], selectbackground=c["pick"], selectforeground="#ffffff",
                    focuscolor=c["line"], font="TkDefaultFont")
    style.map(".", foreground=[("disabled", c["faint"])])
    style.configure("Bar.TFrame", background=c["bg"])
    style.configure("Card.TFrame", background=c["panel"])
    style.configure("Head.TFrame", background=c["field"])
    style.configure("Dim.TLabel", foreground=c["dim"])
    style.configure("Title.TLabel", font=(FONT, 13, "bold"))
    style.configure("Column.TLabel", foreground=c["dim"], font=(FONT, 9, "bold"))
    style.configure("Head.TLabel", background=c["field"], font=(FONT, 9, "bold"))
    style.configure("Info.Head.TLabel", foreground=c["dim"], font=(FONT, 9))
    style.configure("Bar.TLabel", background=c["bg"], foreground=c["soft"])
    style.configure("Dim.Bar.TLabel", foreground=c["dim"])
    style.configure("Preset.Bar.TLabel", foreground=c["text"], font=(FONT, 16, "bold"))
    flat = {"lightcolor": c["field"], "darkcolor": c["field"], "bordercolor": c["line"]}
    lit = [("disabled", c["panel"]), ("pressed", c["faint"]), ("active", c["line"])]
    for name in ("TButton", "TMenubutton"):
        style.configure(name, padding=(12, 4), width=-6, background=c["field"], relief="flat",
                        arrowcolor=c["soft"], **flat)
        style.map(name, background=lit, lightcolor=lit, darkcolor=lit, foreground=[("disabled", c["faint"])])
    style.configure("Small.TButton", padding=(6, 1), font=(FONT, 9))
    style.configure("Tool.TButton", padding=(2, 4))
    gold = [("disabled", c["panel"]), ("pressed", "#c98416"), ("active", "#ffb84d")]
    style.configure("Primary.TButton", background=c["accent"], foreground="#1b1407", font=(FONT, 10, "bold"),
                    lightcolor=c["accent"], darkcolor=c["accent"], bordercolor=c["accent"])
    style.map("Primary.TButton", background=gold, lightcolor=gold, darkcolor=gold,
              bordercolor=[("disabled", c["line"])], foreground=[("disabled", c["faint"])])
    focus = {"bordercolor": [("focus", c["accent"])], "lightcolor": [("focus", c["field"])]}
    style.configure("TEntry", padding=(6, 4), **flat)
    style.map("TEntry", **focus)
    style.configure("TCombobox", padding=(6, 4), background=c["field"], arrowcolor=c["soft"], arrowsize=14, **flat)
    style.map("TCombobox", fieldbackground=[("readonly", c["field"])], foreground=[("readonly", c["text"])],
              selectbackground=[("readonly", c["field"])], selectforeground=[("readonly", c["text"])],
              background=[("active", c["line"])], **focus)
    style.configure("TCheckbutton", indicatorbackground=c["field"], indicatorforeground=c["accent"],
                    upperbordercolor=c["dim"], lowerbordercolor=c["dim"], indicatorsize=15, padding=2)
    style.map("TCheckbutton", background=[("active", c["panel"])], indicatorbackground=[("pressed", c["line"])])
    row = tkfont.nametofont("TkDefaultFont", root=root).metrics("linespace") + 9
    style.configure("Treeview", background=c["well"], fieldbackground=c["well"], foreground=c["text"],
                    rowheight=row, lightcolor=c["well"], darkcolor=c["well"])
    style.configure("Treeview.Heading", background=c["field"], foreground=c["soft"], font="TkHeadingFont",
                    padding=(6, 4), relief="flat", **flat)
    style.map("Treeview.Heading", background=[("active", c["line"])])
    style.map("Treeview", background=[("selected", c["pick"])], foreground=[("selected", "#ffffff")])
    style.configure("TNotebook", background=c["bg"], tabmargins=(0, 2, 0, 0))
    style.configure("TNotebook.Tab", padding=(20, 7), background=c["bg"], foreground=c["dim"],
                    font=(FONT, 10, "bold"), lightcolor=c["bg"], darkcolor=c["bg"])
    style.map("TNotebook.Tab", padding=[("selected", (20, 7))], lightcolor=[("selected", c["accent"])],
              background=[("selected", c["panel"]), ("active", c["field"])],
              foreground=[("selected", c["text"]), ("active", c["text"])])
    style.configure("TPanedwindow", background=c["bg"])
    style.configure("Sash", sashthickness=8, gripcount=6, background=c["bg"], bordercolor=c["bg"],
                    lightcolor=c["faint"])
    for way, sticky in (("Vertical", "ns"), ("Horizontal", "we")):          # no arrows: a thumb in a trough
        style.layout(f"{way}.TScrollbar", [(f"{way}.Scrollbar.trough", {"sticky": sticky, "children": [
            (f"{way}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    thumb = [("pressed", c["dim"]), ("active", c["faint"])]
    style.configure("TScrollbar", background=c["line"], troughcolor=c["well"], bordercolor=c["well"],
                    lightcolor=c["line"], darkcolor=c["line"], gripcount=0, arrowsize=12, relief="flat")
    style.map("TScrollbar", background=thumb, lightcolor=thumb, darkcolor=thumb)
    for key, value in (("*TCombobox*Listbox.background", c["field"]), ("*TCombobox*Listbox.foreground", c["text"]),
                       ("*TCombobox*Listbox.selectBackground", c["pick"]),
                       ("*TCombobox*Listbox.selectForeground", "#ffffff"), ("*Menu.background", c["field"]),
                       ("*Menu.foreground", c["text"]), ("*Menu.activeBackground", c["pick"]),
                       ("*Menu.activeForeground", "#ffffff"), ("*Menu.disabledForeground", c["faint"]),
                       ("*Menu.activeBorderWidth", 0), ("*Menu.relief", "flat")):
        root.option_add(key, value)
    root.configure(bg=c["bg"])
    return "clam"


def app_icon(root):
    """Put tonelab.ico on every window of the application - bundled inside the exe, or next to the
    script. Run from the sources, the process also gets its own taskbar identity, so the taskbar shows
    this icon rather than the one of pythonw. Without the file nothing changes."""
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    icon = here / "tonelab.ico"
    if not getattr(sys, "frozen", False):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JFG.AT5ToneLab")
        except (AttributeError, OSError):
            pass
    if icon.is_file():
        try:
            root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass


def dark_title(top):
    """Ask Windows for a dark title bar on this window, to go with the rest. Elsewhere nothing happens."""
    def apply(event=None):
        if event is not None and event.widget is not top:
            return
        try:
            import ctypes
            on = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(int(top.wm_frame(), 16)), 20,
                                                       ctypes.byref(on), ctypes.sizeof(on))
        except (AttributeError, OSError, ValueError, tk.TclError):
            pass

    top.bind("<Map>", apply, add="+")
    if top.winfo_ismapped():
        apply()


class Tooltip:
    """A short explanation that appears when the pointer rests on a widget. text is a string, or a
    function of the pointer event that gives one - '' for nothing - so that a table or the chain can
    explain the row or the block under the pointer."""
    DELAY, WRAP = 450, 430

    def __init__(self, widget, text):
        self.widget, self.text = widget, text
        self.tip, self.job = None, None
        self.wanted, self.muted = "", None        # the text shown or about to be; the one a click sent away
        widget.bind("<Enter>", self._move, add="+")
        widget.bind("<Motion>", self._move, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._press, add="+")
        widget.bind("<Destroy>", self.hide, add="+")

    def text_at(self, event):
        return self.text(event) if callable(self.text) else self.text

    def _move(self, event):
        text = self.text_at(event)
        if text in (self.wanted, self.muted):
            return
        self.hide()
        self.muted = None
        if text:
            self.wanted = text
            self.job = self.widget.after(self.DELAY, self.show, text, event.x_root, event.y_root)

    def _leave(self, _event=None):
        self.hide()
        self.muted = None

    def _press(self, event):
        self.muted = self.text_at(event)          # a click means it was read: not again until the pointer moves on
        self.hide()

    def show(self, text, x, y):
        """Put the tip next to the pointer at (x, y), and keep it on the screen."""
        self.hide()
        if not self.widget.winfo_exists():
            return
        self.wanted = text
        tip = self.tip = tk.Toplevel(self.widget, bg=COLORS["faint"])
        tip.withdraw()                            # placed first, shown after
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(tip, text=text, justify="left", wraplength=self.WRAP, bg=COLORS["field"], fg=COLORS["text"],
                 font=(FONT, 9), padx=9, pady=6).pack(padx=1, pady=1)
        tip.update_idletasks()
        wide, high = tip.winfo_reqwidth(), tip.winfo_reqheight()
        left, top, right, bottom = screen_of(self.widget)
        x = max(left, min(x + 14, right - wide - 4))
        y = y + 20 if y + 20 + high <= bottom else y - high - 12
        tip.geometry(f"+{x}+{max(top, y)}")
        tip.deiconify()

    def hide(self, _event=None):
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None
        self.wanted = ""


class Section(ttk.Frame):
    """A card with a header: an accent bar, the title in capitals and, on the right, the text of its
    'info' variable. Whatever is packed in the card comes under that header; 'head' is the header
    itself, for the few panes that put something more in it."""

    def __init__(self, parent, title, **kw):
        super().__init__(parent, style="Card.TFrame", **kw)
        self.info = tk.StringVar()
        self.head = ttk.Frame(self, style="Head.TFrame")
        self.head.pack(side="top", fill="x")
        tk.Frame(self.head, bg=COLORS["accent"], width=4).pack(side="left", fill="y")
        ttk.Label(self.head, text=title.upper(), style="Head.TLabel").pack(side="left", padx=(8, 14), pady=5)
        ttk.Label(self.head, textvariable=self.info, style="Info.Head.TLabel").pack(side="right", padx=10)


class AutoScrollbar(ttk.Scrollbar):
    """A scrollbar that is only there when there is something to scroll. It is placed with grid."""

    def set(self, first, last):
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
        super().set(first, last)


def scrollbars(widget, across=False, down=True):
    """Lay a list, a text or a canvas out in its parent - which holds nothing else - with scrollbars
    that hide when everything is in view."""
    holder = widget.master
    holder.rowconfigure(0, weight=1)
    holder.columnconfigure(0, weight=1)
    widget.grid(row=0, column=0, sticky="nsew")
    if down:
        bar = AutoScrollbar(holder, orient="vertical", command=widget.yview)
        widget.configure(yscrollcommand=bar.set)
        bar.grid(row=0, column=1, sticky="ns")
    if across:
        bar = AutoScrollbar(holder, orient="horizontal", command=widget.xview)
        widget.configure(xscrollcommand=bar.set)
        bar.grid(row=1, column=0, sticky="ew")


def badge(parent, text, bg, fg, tip=""):
    """A small coloured label, packed next to the previous one."""
    label = tk.Label(parent, text=text, bg=bg, fg=fg, font=(FONT, 8, "bold"), padx=7, pady=1)
    label.pack(side="left", padx=(0, 6))
    if tip:
        Tooltip(label, tip)
    return label


class Slider(tk.Canvas):
    """A slider drawn by hand: the track, lit up to the knob; under it, in green, the stretch where the
    factory presets keep this knob and a tick on their median. on_move(value) follows the drag,
    on_set(value) is called when the button is released."""
    W, H, PAD, R = 240, 28, 10, 7

    def __init__(self, parent, lo, hi, value, zone=None, median=None, on_move=None, on_set=None):
        super().__init__(parent, width=self.W, height=self.H, bg=COLORS["panel"], highlightthickness=0,
                         cursor="hand2")
        self.lo, self.hi, self.value = lo, hi, value
        self.zone, self.median, self.on_move, self.on_set = zone, median, on_move, on_set
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._drop)
        self.draw()

    def x_of(self, value):
        return self.PAD + (self.W - 2 * self.PAD) * (value - self.lo) / (self.hi - self.lo)

    def value_at(self, x):
        part = min(max((x - self.PAD) / (self.W - 2 * self.PAD), 0.0), 1.0)
        return self.lo + part * (self.hi - self.lo)

    def draw(self):
        self.delete("all")
        mid, x = self.H // 2 - 3, self.x_of(self.value)
        band = mid + 10                                   # the factory stretch runs under the track
        if self.zone:
            x0, x1 = self.x_of(self.zone[0]), self.x_of(self.zone[1])
            self.create_line(x0, band, max(x1, x0 + 2), band, fill=COLORS["zone"], width=3, capstyle="round")
        if self.median is not None:
            at = self.x_of(self.median)
            self.create_line(at, band - 4, at, band + 4, fill=COLORS["good"], width=2)
        self.create_line(self.PAD, mid, self.W - self.PAD, mid, fill=COLORS["field"], width=6, capstyle="round")
        self.create_line(self.PAD, mid, max(x, self.PAD + 1), mid, fill=mix(COLORS["accent"], COLORS["panel"], 0.45),
                         width=6, capstyle="round")
        self.create_oval(x - self.R - 2, mid - self.R - 2, x + self.R + 2, mid + self.R + 2,
                         fill=mix(COLORS["accent"], COLORS["panel"], 0.7), width=0)
        self.create_oval(x - self.R, mid - self.R, x + self.R, mid + self.R, fill=COLORS["accent"],
                         outline=mix(COLORS["accent"], "#000000", 0.35), width=1)

    def _drag(self, event):
        self.value = self.value_at(event.x)
        self.draw()
        if self.on_move:
            self.on_move(self.value)

    def _drop(self, _event):
        if self.on_set:
            self.on_set(self.value)


class MainWindow:
    """The application window: the menus on top, the library on the left, the open preset in the
    middle, lint and history on the right, the status bar at the bottom."""
    MENUS = ("File", "Edit", "Block", "Library", "View", "Help")
    SIDE = 360                                # width the two sides start with
    FADE = 8.0                                # seconds a message stays in the status bar
    SOURCE_TIPS = {"mine": "One of your own presets: it can be edited and saved.",
                   "factory": "A factory preset, read-only. Fork... makes a copy that can be edited.",
                   "workspace": "A preset from one of the workspace folders of tonelab_config.json."}

    def __init__(self, root, bench, state=None):
        self.root, self.bench = root, bench
        self.state = state or UiState()
        self.session = None
        self.selection = None                 # (section, slot index or None) of the selected block
        self.panes, self.guards = [], []      # guards: callables that may veto leaving the open preset
        self.amplitube = False
        self.help_window = None
        root.title("AT5 Tone Lab")
        root.geometry("1600x900")
        root.minsize(1000, 620)
        self.state.window(root, "window.main")
        self.theme = apply_theme(root)
        dark_title(root)
        self._top_bar()
        self._status_bar()
        split = ttk.Panedwindow(root, orient="horizontal")
        split.pack(fill="both", expand=True, padx=6)
        left, center, right = (ttk.Frame(split, style="Bar.TFrame", width=self.SIDE),
                               ttk.Frame(split, style="Bar.TFrame"),
                               ttk.Frame(split, style="Bar.TFrame", width=self.SIDE))
        for side in (left, right):               # the sides keep their width, the centre takes the rest
            side.pack_propagate(False)
        split.add(left, weight=0)
        split.add(center, weight=1)
        split.add(right, weight=0)
        self.split, self.center = split, center
        self.state.sashes(split, "split.main")
        head = ttk.Frame(center, style="Bar.TFrame")
        head.pack(fill="x", padx=(6, 0), pady=(0, 8))
        self.toolbar = ttk.Frame(head, style="Bar.TFrame")
        self.toolbar.pack(side="right", anchor="s")      # first, so that a long name never pushes it out
        names = ttk.Frame(head, style="Bar.TFrame")
        names.pack(side="left", fill="x", expand=True)
        self.title, self.name = tk.StringVar(), tk.StringVar()      # title: everything about the preset in one line
        ttk.Label(names, textvariable=self.name, style="Preset.Bar.TLabel").pack(anchor="w")
        self.badges, self.marks = ttk.Frame(names, style="Bar.TFrame"), []
        self.badges.pack(anchor="w", fill="x")
        self.tabs = ttk.Notebook(center)
        self.tabs.pack(fill="both", expand=True)
        self.tab_frames = {}
        card = Section(left, "Library")
        card.pack(fill="both", expand=True)
        self.library = LibraryPane(card, self)
        for _title, cls in TOOLBAR_PARTS:
            self.panes.append(cls(self.toolbar, self))
        for title, cls in CENTER_TABS:
            frame = ttk.Frame(self.tabs)
            self.tabs.add(frame, text=title)
            self.tab_frames[title] = frame
            self.panes.append(cls(frame, self))
        self.stack = ttk.Panedwindow(right, orient="vertical")
        self.stack.pack(fill="both", expand=True)
        for title, cls in SIDE_PANES:
            card = Section(self.stack, title)
            self.stack.add(card, weight=1)
            self.panes.append(cls(card, self))
        self.state.sashes(self.stack, "split.side")
        self._own_menus()
        if self.state.get("tab") in self.tab_frames:
            self.tabs.select(self.tab_frames[self.state.get("tab")])
        self.state.collectors.append(lambda: self.state.set("tab", self.tabs.tab(self.tabs.select(), "text")))
        self.library.refresh()
        self.refresh_all()

    # ---- the bars
    def _top_bar(self):
        """The name of the application and the menus. The panes fill the menus with menu_item()."""
        bar = tk.Frame(self.root, bg=COLORS["bg"])
        bar.pack(side="top", fill="x")
        tk.Label(bar, text="AT5 TONE LAB", bg=COLORS["bg"], fg=COLORS["accent"], font=(FONT, 10, "bold"),
                 padx=14).pack(side="left")
        self.menus, self.menu_rules = {}, {}
        for title in self.MENUS:
            button = tk.Menubutton(bar, text=title, underline=0, bg=COLORS["bg"], fg=COLORS["soft"],
                                   activebackground=COLORS["field"], activeforeground=COLORS["text"],
                                   relief="flat", borderwidth=0, highlightthickness=0, padx=10, pady=6,
                                   font="TkMenuFont")
            menu = tk.Menu(button, tearoff=False, postcommand=lambda t=title: self.menu_states(t))
            button.configure(menu=menu)
            button.pack(side="left")
            self.menus[title], self.menu_rules[title] = menu, []
        tk.Frame(self.root, bg=COLORS["panel"], height=1).pack(side="top", fill="x")

    def _status_bar(self):
        """Left: what just happened. Right: the size of the library and whether AmpliTube is running."""
        bar = ttk.Frame(self.root, style="Bar.TFrame")
        bar.pack(side="bottom", fill="x")
        tk.Frame(self.root, bg=COLORS["panel"], height=1).pack(side="bottom", fill="x")
        self.status, self.facts, self.amp_state = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self._said = 0.0                      # when the message of the status bar was put there
        running = ttk.Label(bar, textvariable=self.amp_state, style="Dim.Bar.TLabel")
        running.pack(side="right", padx=(0, 12), pady=4)
        self.light = tk.Label(bar, text="●", bg=COLORS["bg"], fg=COLORS["faint"], font=(FONT, 9))
        self.light.pack(side="right", padx=(18, 4))
        self.pc_findings = []
        facts = ttk.Label(bar, textvariable=self.facts, style="Dim.Bar.TLabel")
        facts.pack(side="right")
        Tooltip(facts, lambda _e: ("ProgramChangePresetList.ik:\n" + "\n".join(f.message for f in self.pc_findings))
                if self.pc_findings else "")
        self.message = ttk.Label(bar, textvariable=self.status, style="Bar.TLabel", anchor="w")
        self.message.pack(side="left", fill="x", expand=True, padx=12)
        for widget in (running, self.light):
            Tooltip(widget, AMPLITUBE_WARNING)

    def _own_menus(self):
        """What belongs to the window itself, after what the panes have put in the menus."""
        self.menus["File"].add_separator()
        self.menu_item("File", "Rescan the library", self.rescan, "F5")
        self.menus["File"].add_separator()
        self.menu_item("File", "Exit", self.close, "Alt+F4")
        for n, title in enumerate(self.tab_frames, start=1):
            self.menu_item("View", f"{title} tab", lambda t=title: self.show_tab(t), f"Ctrl+{n}")
            self.root.bind(f"<Control-Key-{n}>", lambda _e, t=title: self.show_tab(t))
        self.menu_item("Help", "How it works", self.help, "F1")
        self.root.bind("<F1>", lambda _e: self.help())
        self.root.bind("<F5>", lambda _e: self.rescan())

    def menu_item(self, menu, label, command, key="", when=None):
        """Add a command to a menu of the top bar. key is the shortcut written next to it - whoever
        owns the command binds it - and when() tells whether the command is available right now."""
        target = self.menus[menu]
        target.add_command(label=label, command=command, accelerator=key)
        if when is not None:
            self.menu_rules[menu].append((target.index("end"), when))

    def menu_states(self, menu):
        """Just before a menu opens: grey what cannot be done now."""
        for index, when in self.menu_rules[menu]:
            self.menus[menu].entryconfigure(index, state="normal" if when() else "disabled")

    # ---- dialogs (the tests replace these three)
    def confirm(self, title, message):
        return messagebox.askyesno(title, message, parent=self.root)

    def inform(self, title, message):
        messagebox.showinfo(title, message, parent=self.root)

    def ask_text(self, title, prompt, initial=""):
        return run_dialog(PromptDialog(self.root, title, prompt, initial))

    # ---- operations
    def close(self):
        """Leave the application, unless a guard refuses. The layout is saved on the way out."""
        if not all(guard() for guard in self.guards):
            return False
        self.state.save()
        self.root.destroy()
        return True

    def open_path(self, path):
        """Open a preset in the middle pane. Returns False when a guard refuses or the file is unreadable."""
        if not all(guard() for guard in self.guards):
            return False
        try:
            self.session = self.bench.open(path)
        except (core.PresetError, core.UsageError, OSError) as e:
            self.inform("Cannot open preset", str(e))
            return False
        self.selection = None
        self.refresh_all()
        return True

    def edit(self, fn):
        """Apply fn(preset) as one undoable change and redraw. Returns False when it is refused."""
        if self.session is None:
            return False
        try:
            self.session.edit(fn)
        except PermissionError as e:
            self.set_status(str(e))
            return False
        except (KeyError, ValueError, core.PresetError) as e:
            self.set_status("refused: " + str(e).strip("'\""))
            return False
        self.refresh_all()
        return True

    def select_block(self, section, index):
        self.selection = None if section is None else (section, index)
        for pane in self.panes:
            if hasattr(pane, "on_select"):
                pane.on_select()

    def show_tab(self, title):
        self.tabs.select(self.tab_frames[title])

    def rescan(self):
        """Read the preset folders again: what AmpliTube or a script wrote meanwhile shows up in the library."""
        self.bench.refresh()
        self.library.refresh()
        self.refresh_status()
        self.set_status("library rescanned", good=True)
        return True

    def help(self):
        """Open the help window, or bring it back to the front."""
        if self.help_window is None or not self.help_window.winfo_exists():
            self.help_window = HelpDialog(self.root)
            self.state.window(self.help_window, "window.help")
        self.help_window.lift()
        return self.help_window

    def refresh_all(self):
        s = self.session
        for child in self.badges.winfo_children():
            child.destroy()
        self.marks = []
        if s is None:
            self.title.set("No preset open")
            self.name.set("No preset open")
            self.root.title("AT5 Tone Lab")
            ttk.Label(self.badges, text="Pick a preset in the library on the left - Ctrl+F searches it.",
                      style="Dim.Bar.TLabel").pack(side="left")
        else:
            lock = "" if s.editable else "   (read-only)"
            star = " *" if s.dirty else ""
            self.title.set(f"{s.path.stem}{star}   [{s.source} {s.preset.chain}]{lock}")
            self.name.set(s.path.stem)
            self.root.title(f"{s.path.stem}{star} - AT5 Tone Lab")
            self._badges(s)
        for pane in self.panes:
            pane.refresh()
        self.set_status("")
        self.refresh_status()

    def _badges(self, s):
        """Under the name of the preset: where it comes from, its chain, and what stands in the way of a save."""
        paths = core.ACTIVE_PATHS.get(s.preset.chain)
        chain = "The chain layout of the preset." + (f" Live amp paths: {', '.join(paths)}." if paths else "")
        marks = [(s.source.upper(), COLORS["field"], COLORS["soft"], self.SOURCE_TIPS.get(s.source, "")),
                 (s.preset.chain, COLORS["field"], COLORS["soft"], chain)]
        if s.dirty:
            marks.append(("MODIFIED", COLORS["accent"], "#1b1407",
                          "There are unsaved changes. Save... reviews and writes them, Revert drops them."))
        if not s.editable:
            why = ("Factory presets are never modified." if s.source == "factory"
                   else "This file is in the AmpliTube 4 format and is never modified.")
            marks.append(("READ-ONLY", "#5c2b2b", COLORS["error"], why + " Fork... makes a copy that can be edited."))
        for text, bg, fg, tip in marks:
            badge(self.badges, text, bg, fg, tip)
        self.marks = [text for text, _bg, _fg, _tip in marks]

    def set_status(self, text, good=False):
        """Say something in the status bar: amber for what was refused or is missing, green for what
        went well. In the running application it goes away by itself after a moment."""
        self.status.set(text)
        self.message.configure(foreground=COLORS["good" if good else "warning"])
        self._said = time.monotonic()

    def refresh_status(self):
        total, flagged = self.bench.index.db.execute(
            "select count(*), sum((errors + warnings) > 0 or broken != '') from presets").fetchone()
        self.pc_findings = self.bench.lint_pc()
        pc = f", {len(self.pc_findings)} broken PC" if self.pc_findings else ""
        self.facts.set(f"{total} presets, {flagged or 0} with lint findings{pc}")
        self.amp_state.set("AmpliTube: RUNNING - reload the preset there after saving" if self.amplitube
                           else "AmpliTube: not running")
        self.light.configure(fg=COLORS["warning" if self.amplitube else "faint"])

    def start_polling(self, every_ms=5000):
        """Keep the AmpliTube indicator up to date and wipe a message that has been read. Started by
        main(), never by the tests."""
        self.amplitube = core.amplitube_running()
        self.refresh_status()
        if time.monotonic() - self._said > self.FADE:
            self.status.set("")
        self.root.after(every_ms, self.start_polling, every_ms)


class LibraryPane:
    """Search box, source filter and the list of presets. Selecting one row opens it."""
    SOURCES = ("all", "mine", "factory", "workspace")
    HEADINGS = (("name", "#0", "Preset", 120), ("source", "source", "Source", 62), ("chain", "chain", "Chain", 88),
                ("lint", "lint", "Lint", 52))
    HINT = "Search:  name   amp:mesa   is:lint   -fx:gate"
    SEARCH_TIP = ("Type to filter the library. Plain words are looked up in the name and the content of the presets.\n\n"
                  "amp:  cab:  fx:  mic:      gear of the live chain, as in amp:\"brit 8000\"\n"
                  "ir:      the file name of a custom IR\n"
                  "chain:      the chain layout, as in chain:Chain12\n"
                  "tag:      any tag of the Meta tab, as in tag:metal\n"
                  "is:      customir, tonex, multiamp, lint or broken\n"
                  "p:      a parameter against a number, as in p:Drive>7\n\n"
                  "A leading - excludes: -fx:gate.   Esc empties the box.   Ctrl+F comes back here.")
    SOURCE_TIP = ("Where the presets come from.\nmine: your own presets.\nfactory: the presets that came with "
                  "AmpliTube, read-only.\nworkspace: the extra folders of tonelab_config.json.")

    def __init__(self, parent, win):
        self.win = win
        self.query, self.source, self.count = tk.StringVar(), tk.StringVar(value="all"), parent.info
        self._job, self.rows = None, {}
        top = ttk.Frame(parent)
        top.pack(fill="x", padx=8, pady=(8, 4))
        wipe = ttk.Button(top, text="✕", width=3, style="Tool.TButton", command=lambda: self.query.set(""))
        wipe.pack(side="right", padx=(4, 0))
        self.entry = ttk.Entry(top, textvariable=self.query)
        self.entry.pack(side="left", fill="x", expand=True)
        hint = tk.Label(self.entry, text=self.HINT, bg=COLORS["field"], fg=COLORS["faint"], font=(FONT, 9),
                        cursor="xterm")
        hint.bind("<Button-1>", lambda _e: self.entry.focus_set())
        row = ttk.Frame(parent)
        row.pack(fill="x", padx=8, pady=(0, 6))
        ttk.Label(row, text="Source", style="Dim.TLabel").pack(side="left")
        box = ttk.Combobox(row, textvariable=self.source, values=self.SOURCES, state="readonly", width=10)
        box.pack(side="left", padx=(6, 0))
        self.tools = ttk.Frame(row)
        self.tools.pack(side="right")
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tree = ttk.Treeview(holder, columns=("source", "chain", "lint"), selectmode="extended")
        self.order = ("name", False)              # sort column, and whether it is descending
        for name, column, title, width in self.HEADINGS:
            self.tree.heading(column, text=title, anchor="w", command=lambda n=name: self.sort_by(n))
            self.tree.column(column, width=width, anchor="w", stretch=column == "#0")
        for mark in ("broken", "error", "warning"):
            self.tree.tag_configure(mark, foreground=COLORS["error" if mark == "broken" else mark])
        scrollbars(self.tree)

        def placeholder(*_):
            if self.query.get():
                hint.place_forget()
            else:
                hint.place(x=7, rely=0.5, anchor="w")

        placeholder()
        self.query.trace_add("write", placeholder)
        self.query.trace_add("write", lambda *_: self._later())
        box.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        self.entry.bind("<Escape>", lambda _e: self.query.set(""))
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Destroy>", lambda _e: self._cancel())
        for widget in (self.entry, hint):
            Tooltip(widget, self.SEARCH_TIP)
        Tooltip(wipe, "Empty the search box.")
        Tooltip(box, self.SOURCE_TIP)
        Tooltip(self.tree, self.tip)
        win.menu_item("Library", "Search...", self.focus_search, "Ctrl+F")
        win.root.bind("<Control-f>", lambda _e: self.focus_search())
        was = win.state.get("library") or {}
        if was.get("sort") in self.SORT_KEYS:
            self.order = (was["sort"], bool(was.get("descending")))
        source = was.get("source")
        source = "mine" if source == "jf" else source            # "jf" was the old name of "mine"
        if source in self.SOURCES:
            self.source.set(source)
        win.state.columns(self.tree, "columns.library")
        win.state.collectors.append(lambda: win.state.set("library", {
            "sort": self.order[0], "descending": self.order[1], "source": self.source.get()}))
        self.parts = [cls(self.tools, win) for _title, cls in LIBRARY_PARTS]

    def focus_search(self):
        self.entry.focus_set()
        self.entry.selection_range(0, "end")

    def tip(self, event):
        """Tooltip of the list: how to sort on the headings, where a preset is and what lint found on the rows."""
        if self.tree.identify_region(event.x, event.y) == "heading":
            return "Click a heading to sort the list, click it again to reverse the order."
        r = self.rows.get(self.tree.identify_row(event.y))
        if r is None:
            return ""
        lines = [r["name"], str(Path(r["path"]).parent)]
        if r["broken"]:
            lines.append(f"Unreadable: {r['broken']}")
        elif r["errors"] or r["warnings"]:
            lines.append("Lint: " + ", ".join(f"{n} {word}{'s' if n > 1 else ''}" for n, word in (
                (r["errors"], "error"), (r["warnings"], "warning")) if n))
        return "\n".join(lines)

    def _later(self):
        """Typing only searches once the keyboard has been quiet for a moment."""
        self._cancel()
        self._job = self.tree.after(200, self.refresh)

    def _cancel(self):
        """Drop the delayed search, if one is waiting."""
        if self._job is not None:
            self.tree.after_cancel(self._job)
            self._job = None

    SORT_KEYS = {"name": lambda r: r["name"].lower(), "source": lambda r: r["source"], "chain": lambda r: r["chain"],
                 "lint": lambda r: (bool(r["broken"]), r["errors"], r["warnings"])}

    def sort_by(self, column):
        """Clicking a heading sorts by that column; clicking it again reverses the order."""
        self.order = (column, self.order[0] == column and not self.order[1])
        self.refresh()

    def refresh(self):
        self._cancel()
        query = self.query.get().strip()
        if self.source.get() != "all":
            query = f"{query} src:{self.source.get()}".strip()
        rows = self.win.bench.index.search(query, limit=5000)        # already ordered by name
        rows = sorted(rows, key=self.SORT_KEYS[self.order[0]], reverse=self.order[1])
        keep = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        self.tree.tag_configure("odd", background=COLORS["stripe"])
        for i, r in enumerate(rows):
            badge_ = "broken" if r["broken"] else " ".join(
                x for x in (f"E{r['errors']}" if r["errors"] else "", f"W{r['warnings']}" if r["warnings"] else "") if x)
            mark = "broken" if r["broken"] else "error" if r["errors"] else "warning" if r["warnings"] else ""
            tags = ((mark,) if mark else ()) + (("odd",) if i % 2 else ())
            self.tree.insert("", "end", iid=r["path"], text=r["name"], values=(r["source"], r["chain"], badge_),
                             tags=tags)
            self.rows[r["path"]] = r
        self.tree.selection_set([iid for iid in keep if self.tree.exists(iid)])
        self.count.set(f"{len(rows)} presets")
        for name, column, title, _width in self.HEADINGS:           # an arrow on the heading the list is sorted by
            arrow = ("  ▼" if self.order[1] else "  ▲") if name == self.order[0] else ""
            self.tree.heading(column, text=title + arrow)

    def selected_paths(self):
        return [Path(iid) for iid in self.tree.selection()]

    def _on_select(self, _event=None):
        chosen = self.tree.selection()
        current = self.win.session
        if len(chosen) == 1 and (current is None or str(current.path) != chosen[0]):
            self.win.open_path(chosen[0])


SECTION = "section"      # 'index' value meaning the free area of a section rather than one of its blocks


class Dialog(tk.Toplevel):
    """A window of the application's own: dark, closed by Escape, with a 'result' that stays None
    when it is cancelled."""

    def __init__(self, parent, title):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=COLORS["panel"])
        self.result = None
        self.bind("<Escape>", lambda _e: self.destroy())
        dark_title(self)

    def buttons(self, label, accept, row=None):
        """Cancel and the button that accepts, at the right of a row; a new row at the bottom when none is given."""
        if row is None:
            row = ttk.Frame(self)
            row.pack(side="bottom", fill="x", padx=12, pady=12)
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right")
        self.ok = ttk.Button(row, text=label, style="Primary.TButton", command=accept)
        self.ok.pack(side="right", padx=6)
        return row

    def center(self):
        """For a dialog too small to have a place of its own to remember: fixed size, over the upper
        middle of the window, and placed before it is shown."""
        self.resizable(False, False)
        self.withdraw()
        self.update_idletasks()
        left, top, _right, _bottom = screen_of(self)
        x = self.master.winfo_rootx() + (self.master.winfo_width() - self.winfo_reqwidth()) // 2
        y = self.master.winfo_rooty() + (self.master.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, left)}+{max(y, top)}")
        self.deiconify()


def run_dialog(dialog):
    """Show a Toplevel modally and return its 'result' attribute."""
    dialog.transient(dialog.master)
    dialog.grab_set()
    dialog.master.wait_window(dialog)
    return dialog.result


class PromptDialog(Dialog):
    """Asks for one line of text, in the middle of the window. result is what was typed, or None."""

    def __init__(self, parent, title, prompt, initial=""):
        super().__init__(parent, title)
        ttk.Label(self, text=prompt, wraplength=560, justify="left").pack(anchor="w", padx=14, pady=(14, 8))
        self.text = tk.StringVar(value=initial)
        entry = ttk.Entry(self, textvariable=self.text, width=60)
        entry.pack(fill="x", padx=14)
        self.buttons("OK", self.accept)
        entry.bind("<Return>", lambda _e: self.accept())
        entry.focus_set()
        entry.selection_range(0, "end")
        self.center()

    def accept(self):
        self.result = self.text.get()
        self.destroy()


class RulesDialog(Dialog):
    """Tick the lint rules to fix. result is the list of the ticked rules, or None when cancelled."""

    def __init__(self, parent, title, intro, rules, ticked=()):
        super().__init__(parent, title)
        ttk.Label(self, text=intro, wraplength=620, justify="left").pack(anchor="w", padx=14, pady=(14, 8))
        self.ticks = {}
        for rule, what in rules:
            self.ticks[rule] = tk.BooleanVar(value=rule in ticked)
            ttk.Checkbutton(self, text=f"{rule}    {what}", variable=self.ticks[rule]).pack(anchor="w", padx=14, pady=2)
            self.ticks[rule].trace_add("write", lambda *_: self.follow())
        self.buttons("Preview", self.accept)
        self.bind("<Return>", lambda _e: self.accept())
        self.follow()
        self.center()

    def chosen(self):
        return [rule for rule, tick in self.ticks.items() if tick.get()]

    def follow(self):
        """Preview is only there when something is ticked."""
        self.ok.state(["!disabled"] if self.chosen() else ["disabled"])

    def accept(self):
        if self.chosen():
            self.result = self.chosen()
            self.destroy()


class SectionDialog(Dialog):
    """Pick one section of a preset from a list that shows what is in each: rows are (section, lane,
    what is in it, whether it is in the live path). result is the section, or None when cancelled."""

    def __init__(self, parent, title, intro, rows, chosen=""):
        super().__init__(parent, title)
        ttk.Label(self, text=intro, wraplength=660, justify="left").pack(anchor="w", padx=14, pady=(14, 8))
        self.buttons("Preview", self.accept)
        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True, padx=14)
        self.tree = ttk.Treeview(holder, columns=("section", "lane", "gear"), show="headings", selectmode="browse",
                                 height=min(len(rows), 21))
        for col, heading, width in (("section", "Section", 110), ("lane", "Path", 70), ("gear", "What is in it", 480)):
            self.tree.heading(col, text=heading, anchor="w")
            self.tree.column(col, width=width, anchor="w")
        self.tree.tag_configure("off", foreground=COLORS["dim"])       # outside the live path, as in the chain
        for section, lane, gear, live in rows:
            self.tree.insert("", "end", iid=section, values=(section, lane, gear), tags=() if live else ("off",))
        scrollbars(self.tree)
        if self.tree.exists(chosen):
            self.tree.selection_set(chosen)
            self.tree.see(chosen)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.follow())
        self.tree.bind("<Double-Button-1>", lambda e: self.accept() if self.tree.identify_row(e.y) else None)
        self.bind("<Return>", lambda _e: self.accept())
        self.tree.focus_set()
        self.follow()
        self.center()

    def follow(self):
        """Preview is only there when a section is picked."""
        self.ok.state(["!disabled"] if self.tree.selection() else ["disabled"])

    def accept(self):
        if self.tree.selection():
            self.result = self.tree.selection()[0]
            self.destroy()


class TagDialog(Dialog):
    """Pick a tag and the value to give it; the list of values offers what values_of(tag) returns.
    result is (tag, value), or None when cancelled."""

    def __init__(self, parent, title, intro, keys, values_of, key=""):
        super().__init__(parent, title)
        ttk.Label(self, text=intro, wraplength=520, justify="left").pack(anchor="w", padx=14, pady=(14, 8))
        self.values_of, self.offered = values_of, []
        self.key, self.value = tk.StringVar(value=key if key in keys else keys[0]), tk.StringVar()
        form = ttk.Frame(self)
        form.pack(fill="x", padx=14)
        ttk.Label(form, text="Tag", style="Dim.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 12), pady=4)
        ttk.Combobox(form, textvariable=self.key, values=list(keys), state="readonly", width=26).grid(
            row=0, column=1, sticky="w")
        ttk.Label(form, text="Value", style="Dim.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 12), pady=4)
        self.box = ttk.Combobox(form, textvariable=self.value, width=52)
        self.box.grid(row=1, column=1, sticky="w")
        ttk.Label(form, text="Type it, or pick one of the values the library already uses.",
                  style="Dim.TLabel").grid(row=2, column=1, sticky="w", pady=(2, 0))
        self.buttons("Preview", self.accept)
        self.key.trace_add("write", lambda *_: self.offer())
        self.box.bind("<Return>", lambda _e: self.accept())
        self.offer()
        self.box.focus_set()
        self.center()

    def offer(self):
        """The list of values follows the tag."""
        self.offered = list(self.values_of(self.key.get()))
        self.box.configure(values=self.offered)

    def accept(self):
        self.result = (self.key.get(), self.value.get().strip())
        self.destroy()


class ChainCanvas(tk.Canvas):
    """Draws a chain model: one row per lane, one box per gear, each box as wide as what is written
    in it, on the cable that runs through the lane. Also used by the diff view."""
    BH, GAP, LANE_H, LEFT, PAD, TOP = 46, 6, 78, 76, 10, 18
    MIN_W, MAX_W = 88, 304                # a block is never narrower; a text too long for the widest ends with "..."
    SLOT = 34                             # the dashed slot of an empty section

    def __init__(self, parent, on_click=None, on_menu=None, on_double=None, **kw):
        super().__init__(parent, bg=COLORS["well"], highlightthickness=0, **kw)
        self.on_click, self.on_menu, self.on_double = on_click, on_menu, on_double
        self.boxes, self.items, self.areas, self.labels, self.blocks, self.free = {}, {}, {}, {}, {}, {}
        self._hot = None                      # the block under the pointer
        self.name_font = tkfont.Font(root=self, family=FONT, size=10, weight="bold")
        self.text_font = tkfont.Font(root=self, family=FONT, size=9)
        self.bind("<Button-1>", lambda e: self._event(e, self.on_click))
        self.bind("<Button-3>", lambda e: self._event(e, self.on_menu))
        self.bind("<Double-Button-1>", lambda e: self._event(e, self.on_double))
        self.bind("<Motion>", self._hover)
        self.bind("<Leave>", self._leave, add="+")
        self.bind("<MouseWheel>", self._wheel)
        Tooltip(self, self.tip)

    def fit(self, text, font):
        """The text as it fits in the widest block: cut short with an ellipsis when it has to be."""
        room = self.MAX_W - 2 * self.PAD
        if font.measure(text) <= room:
            return text
        while text and font.measure(text + "…") > room:
            text = text[:-1]
        return text + "…"

    def plan(self, model):
        """([(lane title, [[section, header, [(block, name, detail, width)], width]])], columns).
        Lanes with the same number of sections - the three paths - share their column widths, so
        their amps and cabs stay under one another."""
        lanes = []
        for lane in model:
            row = []
            for sec in lane["sections"]:
                # an empty section says how much room it has in its dashed slot, not in its header: the
                # header alone would make the section three times wider than the slot
                header = sec["section"] + (f"  +{sec['free']} free" if sec["free"] and sec["blocks"] else "")
                blocks = []
                for b in sec["blocks"]:
                    name = self.fit(b["name"], self.name_font)
                    detail = self.fit("bypassed" if b["bypass"] else b["detail"], self.text_font)
                    wide = max(self.name_font.measure(name), self.text_font.measure(detail)) + 2 * self.PAD
                    blocks.append((b, name, detail, max(wide, self.MIN_W)))
                wide = (sum(w + self.GAP for _b, _name, _detail, w in blocks)
                        or (self.SLOT + self.GAP) * bool(sec["free"]))        # an empty section: its dashed slot
                row.append([sec, header, blocks, max(wide, self.text_font.measure(header) + self.GAP)])
            if row:
                lanes.append((lane["lane"], row))
        columns = {}
        for _title, row in lanes:
            shared = columns.setdefault(len(row), [0] * len(row))
            for j, entry in enumerate(row):
                shared[j] = max(shared[j], entry[3])
        return lanes, columns

    def draw(self, model, selected=None, highlight=(), empty=""):
        """boxes: (section, index) -> rectangle; items: -> canvas id of the box; labels: -> canvas ids
        of its two lines of text; areas: section -> rectangle. empty is what to say when there is no chain."""
        self.delete("all")
        self.boxes, self.items, self.areas, self.labels, self.blocks, self.free = {}, {}, {}, {}, {}, {}
        self._hot = None
        lanes, columns = self.plan(model)
        if not lanes and empty:
            self.create_text(28, 26, text=empty, anchor="nw", fill=COLORS["dim"], font=(FONT, 11))
        y, width = 12, 0
        for title, row in lanes:
            top = y + self.TOP
            mid = top + self.BH // 2
            live = any(entry[0]["active"] for entry in row)
            pill = min(self.name_font.measure(title) + 18, self.LEFT - 14)          # the lane name on a tab
            round_rect(self, 6, mid - 12, 6 + pill, mid + 12, 8, width=0,
                       fill=COLORS["field" if live else "panel"])
            self.create_text(6 + pill / 2, mid, text=title, anchor="center", font=self.name_font,
                             fill=COLORS["text" if live else "faint"])
            x = self.LEFT
            for j, (sec, header, blocks, _wide) in enumerate(row):
                start = x
                name_, _sep, spare = header.partition("  ")          # the section in grey, its free room fainter
                self.create_text(x, y, text=name_, anchor="nw", fill=COLORS["dim"], font=self.text_font)
                if spare:
                    self.create_text(x + self.text_font.measure(name_ + "  "), y, text=spare, anchor="nw",
                                     fill=COLORS["faint"], font=self.text_font)
                if sec["free"] and not blocks and self.on_menu:      # an empty section shows where gear can go
                    round_rect(self, x, top, x + self.SLOT, top + self.BH, 6, fill=COLORS["well"],
                               outline=COLORS["faint"], dash=(3, 3))
                    self.create_text(x + self.SLOT / 2, mid, text=f"+{sec['free']}", fill=COLORS["dim"],
                                     font=self.text_font)
                for b, name, detail, wide in blocks:
                    self._block(b, name, detail, x, top, wide, sec["active"], selected, highlight)
                    x += wide + self.GAP
                x = start + columns[len(row)][j]
                self.areas[sec["section"]] = (start, y, x, top + self.BH)
                self.free[sec["section"]] = sec["free"]
                x += 10
            cable = COLORS["line" if live else "panel"]
            self.create_line(6 + pill, mid, x - 8, mid, width=3, tags="cable", fill=cable, capstyle="round",
                             arrow="last", arrowshape=(9, 10, 5))
            width = max(width, x)
            y += self.LANE_H
        self.tag_lower("cable")
        self.configure(scrollregion=(0, 0, width + 10, y + 4))

    def _block(self, b, name, detail, x, top, wide, active, selected, highlight):
        """One block of the chain: shadow, halo when selected, body, sheen, LED, name and detail."""
        key = (b["section"], b["index"])
        off = b["bypass"] or not active
        body = COLORS["off"] if off else COLORS[b["kind"]]
        edge = COLORS["select"] if key == selected else COLORS["changed"] if key in highlight else COLORS["panel"]
        box = (x, top, x + wide, top + self.BH)
        round_rect(self, x + 1, top + 3, x + wide + 1, top + self.BH + 3, 7, width=0, fill=COLORS["shadow"])
        if key == selected:                              # a soft halo round the chosen block
            round_rect(self, x - 3, top - 3, x + wide + 3, top + self.BH + 3, 9, fill="",
                       outline=mix(COLORS["select"], COLORS["well"], 0.6), width=3)
        self.items[key] = round_rect(self, *box, 7, fill=body, outline=edge, width=1 if edge == COLORS["panel"] else 2)
        self.create_line(x + 7, top + 1, x + wide - 7, top + 1, fill=mix(body, "#ffffff", 0.18))
        led = COLORS["led"] if off else LIGHT[b["kind"]]   # lit when the block is in the sound
        if not off:
            round_rect(self, x + 3, top + 8, x + 8, top + self.BH - 8, 3, width=0, fill=mix(led, body, 0.5))
        round_rect(self, x + 4, top + 9, x + 7, top + self.BH - 9, 2, width=0, fill=led)
        self.labels[key] = (
            self.create_text(x + self.PAD, top + (6 if detail else 14), text=name, anchor="nw",
                             font=self.name_font, fill=COLORS["dim"] if off else COLORS["text"]),
            self.create_text(x + self.PAD, top + 25, text=detail, anchor="nw", font=self.text_font,
                             fill=COLORS["faint"] if off else mix(COLORS["text"], body, 0.22)))
        self.boxes[key] = box
        self.blocks[key] = (b, active)

    def hit(self, x, y):
        """(section, index) of the block at these canvas coordinates, (section, SECTION) on the rest of
        a section, None elsewhere."""
        for key, (x0, y0, x1, y1) in self.boxes.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return key
        for section, (x0, y0, x1, y1) in self.areas.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return (section, SECTION)
        return None

    def tip(self, event):
        """Tooltip: the whole name of the block under the pointer, where it sits and what can be done to it."""
        found = self.hit(self.canvasx(event.x), self.canvasy(event.y))
        if found is None:
            return ""
        section, index = found
        if index == SECTION:
            free = self.free.get(section, 0)
            if not free or not self.on_menu:
                return ""
            return f"{section}: {free} free slot(s).\nDouble-click or right-click here to add gear."
        b, active = self.blocks[found]
        lines = [b["name"]] + ([b["detail"]] if b["detail"] else [])
        lines.append(section if index is None else f"{section}, slot {index}")
        if b["bypass"]:
            lines.append("Bypassed.")
        elif not active:
            lines.append("Outside the live path of this chain layout.")
        if self.on_menu:
            lines.append("Click: parameters.  Double-click: bypass or enable.  Right-click: more.")
        return "\n".join(lines)

    def _hover(self, event):
        """The hand over a block that can be clicked, and its edge lit while the pointer is on it."""
        over = self.hit(self.canvasx(event.x), self.canvasy(event.y))
        hot = over if over in self.items and self.on_click else None
        self.configure(cursor="hand2" if hot else "")
        if hot == self._hot:
            return
        for key, colour in ((self._hot, COLORS["panel"]), (hot, COLORS["soft"])):
            if key in self.items and self.itemcget(self.items[key], "outline") in (COLORS["panel"], COLORS["soft"]):
                self.itemconfigure(self.items[key], outline=colour)     # the selected or changed edge stays
        self._hot = hot

    def _leave(self, _event=None):
        if self._hot in self.items and self.itemcget(self.items[self._hot], "outline") == COLORS["soft"]:
            self.itemconfigure(self.items[self._hot], outline=COLORS["panel"])
        self._hot = None

    def _wheel(self, event):
        if self.yview() != (0.0, 1.0):
            self.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _event(self, event, callback):
        found = self.hit(self.canvasx(event.x), self.canvasy(event.y))
        if found and callback:
            callback(found[0], found[1], event)


class GearPicker(Dialog):
    """Pick one gear of a kind ('fx', 'amp' or 'cab') from the catalogue. result is its GUID, or None."""
    TITLES = {"fx": "Pick an effect", "amp": "Pick an amp", "cab": "Pick a cabinet"}

    def __init__(self, parent, catalog, kind):
        super().__init__(parent, self.TITLES.get(kind, f"Pick {kind}"))
        skip = {core.norm_guid(core.EMPTY), core.norm_guid(core.CUSTOM_IR)}
        self.gears = sorted((g for key, g in catalog.by_guid.items() if g.kind == kind and key not in skip),
                            key=lambda g: g.name.lower())
        self.shown = []
        self.query, self.count = tk.StringVar(), tk.StringVar()
        ttk.Label(self, text="Type to filter, Up and Down to choose, Enter to pick.", style="Dim.TLabel").pack(
            anchor="w", padx=12, pady=(12, 6))
        entry = ttk.Entry(self, textvariable=self.query)
        entry.pack(fill="x", padx=12)
        row = self.buttons("OK", self.accept)
        ttk.Label(row, textvariable=self.count, style="Dim.TLabel").pack(side="left")
        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True, padx=12, pady=(8, 0))
        self.listbox = tk.Listbox(holder, height=18, width=52, bg=COLORS["well"], fg=COLORS["text"],
                                  selectbackground=COLORS["pick"], selectforeground="#ffffff", highlightthickness=0,
                                  borderwidth=0, activestyle="none", exportselection=False)
        scrollbars(self.listbox)
        self.query.trace_add("write", lambda *_: self.fill())
        self.listbox.bind("<Double-Button-1>", lambda _e: self.accept())
        entry.bind("<Return>", lambda _e: self.accept())
        entry.bind("<Down>", lambda _e: self.step(1))
        entry.bind("<Up>", lambda _e: self.step(-1))
        entry.focus_set()
        self.fill()

    def fill(self):
        needle = core.squash(self.query.get())
        self.shown = [g for g in self.gears if needle in core.squash(f"{g.name} {g.short} {g.keywords}")]
        self.listbox.delete(0, "end")
        for g in self.shown:
            self.listbox.insert("end", f"{g.name}    {g.keywords}")
        self.count.set(f"{len(self.shown)} of {len(self.gears)}")

    def step(self, by):
        """Move the choice in the list without leaving the search box."""
        if self.shown:
            chosen = self.listbox.curselection()
            at = min(max((chosen[0] if chosen else -1) + by, 0), len(self.shown) - 1)
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(at)
            self.listbox.see(at)
        return "break"

    def accept(self):
        chosen = self.listbox.curselection()
        if chosen:
            self.result = self.shown[chosen[0]].guid
        elif len(self.shown) == 1:
            self.result = self.shown[0].guid
        self.destroy()


@register(CENTER_TABS, "Chain")
class ChainTab:
    """The signal chain on top, and under it whatever is registered in CHAIN_PARTS."""
    LEGEND = (("fx", "FX"), ("amp", "Amp"), ("cab", "Cab"), ("off", "Off"))
    KEYS = {"Bypass": "Ctrl+B", "Enable": "Ctrl+B", "Move left": "Alt+Left", "Move right": "Alt+Right"}

    def __init__(self, parent, win):
        self.win = win
        split = ttk.Panedwindow(parent, orient="vertical")
        split.pack(fill="both", expand=True)
        top, bottom = Section(split, "Signal chain"), Section(split, "Parameters")
        split.add(top, weight=3)
        split.add(bottom, weight=2)
        self.split = split
        win.state.sashes(split, "split.chain")
        top.info.set("click: parameters     double-click: bypass     right-click: more")
        for kind, label in reversed(self.LEGEND):            # packed from the right: the last one comes first
            ttk.Label(top.head, text=label, style="Info.Head.TLabel").pack(side="right", padx=(3, 12))
            tk.Frame(top.head, bg=COLORS[kind], width=12, height=12, highlightthickness=1,
                     highlightbackground=COLORS["faint"]).pack(side="right")
        holder = ttk.Frame(top)
        holder.pack(fill="both", expand=True)
        self.canvas = ChainCanvas(holder, on_click=self.clicked, on_menu=self.popup, on_double=self.double,
                                  height=16 + 5 * ChainCanvas.LANE_H)       # the five lanes of a preset
        scrollbars(self.canvas, across=True)
        win.menus["Block"].configure(postcommand=self.fill_menu)
        win.root.bind("<Control-b>", lambda _e: self.shortcut("Bypass", "Enable"))
        win.root.bind("<Alt-Left>", lambda _e: self.shortcut("Move left"))
        win.root.bind("<Alt-Right>", lambda _e: self.shortcut("Move right"))
        for _title, cls in CHAIN_PARTS:
            win.panes.append(cls(bottom, win))

    def refresh(self):
        s = self.win.session
        self.canvas.draw(self.win.bench.chain_model(s.preset) if s else [], selected=self.win.selection,
                         empty="" if s else "No preset open.\n\nPick one in the library on the left.")

    def on_select(self):
        self.refresh()

    def clicked(self, section, index, _event=None):
        if index != SECTION:
            self.win.select_block(section, index)

    def double(self, section, index, _event=None):
        """Double-click: a block is bypassed or enabled, the free part of a section takes new gear."""
        actions = dict(self.actions(section, index))
        for label in ("Add gear...",) if index == SECTION else ("Bypass", "Enable"):
            if label in actions:
                return actions[label]()
        return False

    def shortcut(self, *labels):
        """Run the first of these actions that the selected block offers. This is what the keys do."""
        if self.win.session is None or self.win.selection is None:
            self.win.set_status("select a block of the chain first")
            return False
        actions = dict(self.actions(*self.win.selection))
        for label in labels:
            if label in actions:
                return actions[label]()
        return False

    def fill(self, menu, section, index):
        """Put what can be done to a block or a section in a menu, under a line that names it."""
        actions = self.actions(section, index)
        if not actions:
            return
        if index == SECTION:
            title = section
        else:
            name = self.win.bench.catalog.name(self.win.session.preset.gear_guid(section, index))
            title = f"{name}  -  {section if index is None else f'{section} slot {index}'}"
        menu.add_command(label=title, state="disabled")
        menu.add_separator()
        for label, command in actions:
            if label.startswith("Replace"):
                menu.add_separator()
            menu.add_command(label=label, command=command, accelerator=self.KEYS.get(label, ""))

    def fill_menu(self):
        """The Block menu of the top bar: the same as a right-click on the selected block."""
        menu = self.win.menus["Block"]
        menu.delete(0, "end")
        if self.win.session is not None and self.win.selection is not None:
            self.fill(menu, *self.win.selection)
        if menu.index("end") is None:
            menu.add_command(label="Select a block of the chain first", state="disabled")

    def popup(self, section, index, event):
        if index != SECTION:
            self.win.select_block(section, index)           # what the menu is about is the block that is outlined
        menu = tk.Menu(self.canvas, tearoff=False)
        self.fill(menu, section, index)
        if menu.index("end") is not None:
            menu.tk_popup(event.x_root, event.y_root)

    def pick_gear(self, kind):
        dialog = GearPicker(self.win.root, self.win.bench.catalog, kind)
        self.win.state.window(dialog, "window.gear")
        return run_dialog(dialog)

    def pick_ir_open(self):
        return filedialog.askopenfilename(parent=self.win.root, title="Load Custom IR",
                                          filetypes=[("WAV impulse response", "*.wav"), ("All files", "*.*")])

    def pick_ir_save(self, initial):
        return filedialog.asksaveasfilename(parent=self.win.root, title="Export Custom IR", defaultextension=".wav",
                                            initialfile=initial, filetypes=[("WAV audio", "*.wav")])

    def actions(self, section, index):
        """What can be done to a block or to a section, as [(label, callable)]."""
        s = self.win.session
        if s is None:
            return []
        p = s.preset
        if index == SECTION:
            free = [x.index for x in p.slots(section) if x.empty] if section in core.SLOT_SECTIONS else []
            return [("Add gear...", lambda: self.put(section, free[0]))] if free else []
        if index is None:                                   # an amp or a cab
            on = p.section(section).get("Bypass") != "1"
            out = [("Bypass" if on else "Enable", lambda: self.win.edit(
                lambda q: q.section(section).set("Bypass", "1" if on else "0")))]
            if section in core.AMP_SECTIONS:
                out.append(("Replace amp...", lambda: self.replace_amp(section)))
            elif section in core.CAB_SECTIONS:
                out.append(("Replace cab...", lambda: self.replace_cab(section)))
                out.append(("Load Custom IR...", lambda: self.load_ir(section)))
                guid, cab = p.cab(section)
                if (core.norm_guid(guid) == core.norm_guid(core.CUSTOM_IR) and cab is not None
                        and cab.get("CustomIRBufferL") and cab.get("CustomIRBufferR")):
                    out.append(("Export IR...", lambda: self.export_ir(section)))
            return out
        slot = p.slots(section)[index]
        out = [("Enable" if slot.bypassed else "Bypass",
                lambda: self.win.edit(lambda q: q.set_bypass(section, index, not slot.bypassed)))]
        if index > 0:
            out.append(("Move left", lambda: self.move(section, index, index - 1)))
        if index < p.slot_count(section) - 1:
            out.append(("Move right", lambda: self.move(section, index, index + 1)))
        out.append(("Replace...", lambda: self.put(section, index)))
        out.append(("Remove", lambda: self.remove(section, index)))
        return out

    def defaults(self, guid):
        """Factory attribute set for a gear about to be inserted; the new gear always starts enabled."""
        return {k: v for k, v in self.win.bench.schema.defaults(guid).items() if k != "Bypass"}

    def put(self, section, index):
        guid = self.pick_gear("fx")
        if guid and self.win.edit(lambda q: q.set_gear(section, index, guid, self.defaults(guid))):
            self.win.select_block(section, index)
            return True
        return False

    def replace_amp(self, section):
        guid = self.pick_gear("amp")
        if guid and self.win.edit(lambda q: q.set_amp(section, guid, self.defaults(guid))):
            self.win.select_block(section, None)
            return True
        return False

    def replace_cab(self, section):
        guid = self.pick_gear("cab")
        params = {k: v for k, v in self.win.bench.schema.cab_defaults(guid).items() if k != "Bypass"} if guid else {}
        if guid and self.win.edit(lambda q: q.set_cab(section, guid, params)):
            self.win.select_block(section, None)
            return True
        return False

    def load_ir(self, section):
        s = self.win.session
        if s is None or not s.editable:
            self.win.set_status("read-only preset: fork it first")
            return False
        path = self.pick_ir_open()
        if not path:
            return False
        try:
            left, right = core.read_wav_ir(path)
        except (core.PresetError, OSError) as e:
            self.win.set_status(f"refused: {e}")
            return False
        if self.win.edit(lambda q: q.set_custom_ir(section, Path(path).name, left, right)):
            self.win.select_block(section, None)
            return True
        return False

    def export_ir(self, section):
        s = self.win.session
        if s is None:
            return False
        _guid, cab = s.preset.cab(section)
        raw_name = (cab.get("CustomIRName") if cab is not None else "") or f"{s.path.stem}_{section}.wav"
        initial = raw_name if raw_name.lower().endswith(".wav") else f"{raw_name}.wav"
        dest = self.pick_ir_save(initial)
        if not dest:
            return False
        try:
            s.preset.export_custom_ir(section, dest)
        except (core.PresetError, OSError) as e:
            self.win.inform("Cannot export IR", str(e))
            return False
        self.win.set_status(f"exported {Path(dest).name}", good=True)
        return True

    def move(self, section, src, dst):
        if self.win.edit(lambda q: q.move_slot(section, src, dst)):
            self.win.select_block(section, dst)
            return True
        return False

    def remove(self, section, index):
        if self.win.edit(lambda q: q.set_gear(section, index, core.EMPTY, {})):
            self.win.select_block(None, None)
            return True
        return False


class ParamRow:
    """One parameter line: name, editing widget, value with its unit, factory hint."""

    def __init__(self, parent, row, panel, section, index, spec):
        self.panel, self.spec, self.key = panel, spec, (section, index, spec["name"])
        self.value = tk.StringVar()
        later = panel.win.root.after_idle          # never rebuild the panel from inside a widget callback
        label = ttk.Label(parent, text=spec["label"], width=20)
        label.grid(row=row, column=0, sticky="w", padx=(12, 8), pady=3)
        Tooltip(label, self.about())
        kind = spec["widget"]
        if kind == "check":
            self.value.set(spec["stored"])
            ttk.Checkbutton(parent, variable=self.value, onvalue="1", offvalue="0",
                            command=lambda: later(lambda: self.set(self.value.get()))).grid(row=row, column=1, sticky="w")
        elif kind == "combo":
            labels = spec.get("labels", {})
            self.names = {labels.get(c, c): c for c in spec["choices"]}     # what the box shows -> what is stored
            self.value.set(labels.get(spec["stored"], spec["stored"]))
            self.box = box = ttk.Combobox(parent, textvariable=self.value, values=list(self.names),
                                          state="readonly", width=26)
            box.grid(row=row, column=1, sticky="w")
            box.bind("<<ComboboxSelected>>", lambda _e: later(lambda: self.choose(self.value.get())))
            box.bind("<MouseWheel>", panel.wheel)         # the wheel scrolls the rows, it does not turn the choice
            if spec["stored"] in labels:
                Tooltip(box, f"Stored in the preset as {spec['stored']}")
        elif kind == "slider":
            slider = Slider(parent, spec["lo"], spec["hi"], spec["shown"], spec.get("zone"), spec.get("median"),
                            on_move=lambda v: self.value.set(self.text(v)),
                            on_set=lambda _v: later(lambda: self.set(float(self.value.get()))))
            slider.grid(row=row, column=1, sticky="w")
            Tooltip(slider, self.about())
            self.value.set(self.text(spec["shown"]))
            self._entry(parent, row, 2, 9)
            ttk.Label(parent, text=spec["unit"], style="Dim.TLabel").grid(row=row, column=3, sticky="w", padx=2)
            if "median" in spec:                   # where the factory presets keep this knob (5th to 95th percentile)
                button = ttk.Button(parent, text="median", width=8, style="Small.TButton",
                                    command=lambda: later(lambda: self.set(spec["median"])))
                button.grid(row=row, column=4, padx=8)
                Tooltip(button, f"Set {spec['label']} to the median of the factory presets: "
                                f"{self.text(spec['median'])} {spec['unit']}".rstrip() + ".")
                hint = f"factory {self.text(spec['zone'][0])} - {self.text(spec['zone'][1])}"
                ttk.Label(parent, text=hint + ("" if spec["reliable"] else " ?"),
                          style="Dim.TLabel").grid(row=row, column=5, sticky="w")
        else:
            self.value.set(self.text(spec["shown"]) if "shown" in spec else spec["stored"])
            self._entry(parent, row, 1, 30)
            ttk.Label(parent, text=spec["unit"], style="Dim.TLabel").grid(row=row, column=3, sticky="w", padx=2)

    def _entry(self, parent, row, column, width):
        entry = ttk.Entry(parent, textvariable=self.value, width=width)
        entry.grid(row=row, column=column, sticky="w", padx=4)
        entry.bind("<Return>", lambda _e: self.panel.win.root.after_idle(lambda: self.set_text(self.value.get())))
        Tooltip(entry, "Type a value and press Enter.")

    def about(self):
        """What the tooltip of this line says: the name as AmpliTube writes it, the range, the factory presets."""
        spec = self.spec
        lines = [spec["name"]]
        if spec["widget"] == "slider":
            unit = f" {spec['unit']}" if spec["unit"] else ""
            lines.append(f"Range: {self.text(spec['lo'])} to {self.text(spec['hi'])}{unit}")
            if "zone" in spec:
                lines.append(f"The factory presets keep it between {self.text(spec['zone'][0])} and "
                             f"{self.text(spec['zone'][1])}{unit} - the green stretch - with a median of "
                             f"{self.text(spec['median'])}{unit}, the tick.")
                if not spec["reliable"]:
                    lines.append("Fewer than 5 factory presets use it: a hint, nothing more.")
        return "\n".join(lines)

    @staticmethod
    def text(number):
        return f"{number:.4g}"

    def set(self, shown):
        """Store a value given in display units (dB for a linear gain, and so on)."""
        return self.panel.commit(*self.key, shown)

    def choose(self, shown):
        """Store what was picked in a choice box: a mic is shown by its name and stored as its GUID."""
        return self.set(self.names.get(shown, shown))

    def set_text(self, text):
        """Store what was typed: a decimal comma is fine, anything that is not a number is refused."""
        try:
            value = core.parse_value(text)
        except ValueError as e:
            self.panel.win.set_status(str(e))
            return False
        if "shown" in self.spec and not isinstance(value, float):
            self.panel.win.set_status(f"{self.spec['label']} takes a number")
            return False
        return self.set(value)


@register(CHAIN_PARTS)
class ParamPanel:
    """Parameters of the selected block, one generated row per parameter."""
    LEGEND = "green: where the factory presets keep the knob     tick: their median"
    LOCKED = "read-only preset: Fork... makes a copy that can be edited"

    def __init__(self, parent, win):
        self.win = win
        self.rows = {}
        self.heading, self.note, self.info = tk.StringVar(), tk.StringVar(), parent.info
        ttk.Label(parent, textvariable=self.heading, style="Title.TLabel").pack(anchor="w", padx=12, pady=(8, 0))
        ttk.Label(parent, textvariable=self.note, style="Dim.TLabel", wraplength=820, justify="left").pack(
            anchor="w", padx=12)
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True, pady=(6, 2))
        self.canvas = tk.Canvas(holder, bg=COLORS["panel"], highlightthickness=0, height=180, yscrollincrement=20)
        scrollbars(self.canvas, across=True)
        self.body = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind_all("<MouseWheel>", self.wheel, add="+")

    def wheel(self, event):
        """The wheel scrolls the rows whenever the pointer is over them, whatever widget it is on."""
        try:
            under = self.canvas.winfo_containing(event.x_root, event.y_root)
        except KeyError:                                  # the drop-down of a choice box
            under = None
        if under is not None and str(under).startswith(str(self.canvas)) and self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(-2 if event.delta > 0 else 2, "units")
        return "break"

    def on_select(self):
        self.refresh()
        self.canvas.yview_moveto(0)

    def refresh(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.rows = {}
        s, sel = self.win.session, self.win.selection
        self.heading.set("Select a block")
        self.note.set("Click a block of the chain to see and change its parameters." if s is not None else "")
        self.info.set("")
        if s is None or sel is None:
            return
        section, index = sel
        guid = s.preset.gear_guid(section, index)
        if core.norm_guid(guid) in ("", core.norm_guid(core.EMPTY)):
            return
        bench = self.win.bench
        self.heading.set(f"{bench.catalog.name(guid)}   -   {section if index is None else f'{section} slot {index}'}")
        self.note.set(bench.schema.note(guid))
        self.info.set(self.LEGEND if s.editable else self.LOCKED)
        for row, name in enumerate(s.preset.param_names(section, index)):
            spec = bench.param_spec(s.preset, section, index, name)
            if spec["widget"] != "blob":
                self.rows[name] = ParamRow(self.body, row, self, section, index, spec)

    def commit(self, section, index, name, shown):
        guid = self.win.session.preset.gear_guid(section, index)
        stored = self.win.bench.schema.from_display(guid, name, shown)
        if self.win.edit(lambda p: p.set_param(section, index, name, stored)):
            return True
        self.refresh()                                    # refused: the widgets go back to what is stored
        return False


AMPLITUBE_WARNING = ("AmpliTube is running and keeps the loaded preset in memory. Reload the preset there after "
                     "saving, or saving from its own window will overwrite this change.")


class ChangesTable(ttk.Treeview):
    """Table of semantic changes. With tree=True the first column groups them under one row per preset."""
    COLUMNS = (("kind", "Change", 100), ("where", "Where", 210), ("name", "Parameter", 150),
               ("a", "Before", 170), ("b", "After", 170))

    def __init__(self, parent, tree=False, **kw):
        super().__init__(parent, columns=[c for c, _t, _w in self.COLUMNS],
                         show="tree headings" if tree else "headings", **kw)
        if tree:
            self.heading("#0", text="Preset", anchor="w")
            self.column("#0", width=220, anchor="w")
        for col, title, width in self.COLUMNS:
            self.heading(col, text=title, anchor="w")
            self.column(col, width=width, anchor="w")

    def fill(self, changes, parent=""):
        for c in changes:
            self.insert(parent, "end", values=(c.kind, c.where, c.name, c.a, c.b))
        if not parent:
            zebra(self)


class SaveDialog(Dialog):
    """Shows what is about to be written and asks for a note. result is the note, or None when cancelled."""

    def __init__(self, parent, title, changes, warning=""):
        super().__init__(parent, title)
        self.warning = warning
        if warning:
            ttk.Label(self, text=warning, foreground=COLORS["warning"], wraplength=780, justify="left").pack(
                anchor="w", padx=12, pady=(12, 0))
        ttk.Label(self, text=f"{len(changes)} change(s) will be written. The version on disk stays in the history.",
                  style="Dim.TLabel").pack(anchor="w", padx=12, pady=(12, 0))
        row = ttk.Frame(self)
        row.pack(side="bottom", fill="x", padx=12, pady=12)
        ttk.Label(row, text="Note").pack(side="left")
        self.note = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.note)
        entry.pack(side="left", fill="x", expand=True, padx=8)
        self.buttons("Save", self.accept, row)
        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True, padx=12, pady=(8, 0))
        self.table = ChangesTable(holder, height=14)
        scrollbars(self.table)
        self.table.fill(changes)
        entry.bind("<Return>", lambda _e: self.accept())
        Tooltip(entry, "A few words on what this version is: they show in the history. It can stay empty.")
        entry.focus_set()

    def accept(self):
        self.result = self.note.get().strip()
        self.destroy()


@register(TOOLBAR_PARTS)
class Toolbar:
    """Undo, redo, revert, save and fork for the open preset; also asks before unsaved changes are lost."""

    def __init__(self, parent, win):
        self.win = win
        self.buttons = {}
        parts = {       # label: (command, menu, shortcut, tooltip)
            "Undo": (self.undo, "Edit", "Ctrl+Z", "Take back the last change."),
            "Redo": (self.redo, "Edit", "Ctrl+Y", "Do again the change that was taken back."),
            "Revert": (self.revert, "File", "", "Drop every unsaved change: back to the file as it is on disk."),
            "Fork...": (self.fork, "File", "Ctrl+D", "Copy this preset, as it is on disk, under a new name and open "
                                                     "the copy. This is how a factory preset gets edited."),
            "Save...": (self.save, "File", "Ctrl+S", "Review the changes, add a note and write the file. The version "
                                                     "it replaces stays in the history.")}
        for label, (command, _menu, key, tip) in parts.items():
            button = ttk.Button(parent, text=label, command=command,
                                style="Primary.TButton" if label == "Save..." else "TButton")
            button.pack(side="left", padx=(14 if label == "Revert" else 4, 0))
            Tooltip(button, f"{tip}  ({key})" if key else tip)
            self.buttons[label] = button
        for label in ("Save...", "Fork...", "Revert", "Undo", "Redo"):          # the order they have in the menus
            command, menu, key, _tip = parts[label]
            win.menu_item(menu, label, command, key, when=lambda b=label: self.available()[b])
        win.root.bind("<Control-z>", lambda _e: self.undo())
        win.root.bind("<Control-y>", lambda _e: self.redo())
        win.root.bind("<Control-s>", lambda _e: self.save())
        win.root.bind("<Control-d>", lambda _e: self.fork())
        win.guards.append(self.guard)

    def available(self):
        """Which of the buttons can be used right now."""
        s = self.win.session
        return {"Undo": bool(s and s.can_undo), "Redo": bool(s and s.can_redo), "Revert": bool(s and s.dirty),
                "Save...": bool(s and s.dirty and s.editable), "Fork...": s is not None}

    def refresh(self):
        for label, on in self.available().items():
            self.buttons[label].state(["!disabled"] if on else ["disabled"])

    def guard(self):
        """Called before the open preset is left: unsaved changes need a yes."""
        s = self.win.session
        return s is None or not s.dirty or self.win.confirm(
            "Unsaved changes", f"Discard the unsaved changes to {s.path.stem}?")

    def undo(self):
        if self.win.session is not None and self.win.session.undo():
            self.win.refresh_all()
            return True
        return False

    def redo(self):
        if self.win.session is not None and self.win.session.redo():
            self.win.refresh_all()
            return True
        return False

    def revert(self):
        s = self.win.session
        if s is None or not s.dirty or not self.win.confirm("Revert", "Drop every unsaved change?"):
            return False
        s.revert()
        self.win.refresh_all()
        return True

    def dialog(self):
        s = self.win.session
        self.win.amplitube = core.amplitube_running()
        return SaveDialog(self.win.root, f"Save {s.path.stem}", s.changes(),
                          AMPLITUBE_WARNING if self.win.amplitube else "")

    def review(self):
        """Show the pending changes. Returns the note, or None when the user cancels."""
        dialog = self.dialog()
        self.win.state.window(dialog, "window.save")
        self.win.state.columns(dialog.table, "columns.changes")
        return run_dialog(dialog)

    def save(self):
        s = self.win.session
        if s is None or not s.dirty:
            self.win.set_status("nothing to save")
            return False
        note = self.review()
        if note is None:
            return False
        try:
            try:
                s.save(note)
            except core.ConflictError:
                if not self.win.confirm("File changed on disk", f"{s.path.name} was modified by another program "
                                        "since it was opened.\nOverwrite it? Its current content stays in the history."):
                    return False
                s.save(note, force=True)
        except OSError as e:
            self.win.inform("Not saved", str(e))
            return False
        self.win.bench.refresh()
        self.win.library.refresh()
        self.win.refresh_all()
        self.win.set_status(f"saved {s.path.name}", good=True)
        return True

    def fork(self):
        """Copy the file on disk into the library root under a new name and open the copy."""
        s = self.win.session
        if s is None:
            return None
        name = self.win.ask_text("Fork", "Name of the copy:", f"{s.path.stem} (fork)")
        if not name:
            return None
        try:
            dest = self.win.bench.store.fork(s.path, name.strip())
        except OSError as e:
            self.win.inform("Not forked", str(e))
            return None
        self.win.bench.refresh()
        self.win.library.refresh()
        return dest if self.win.open_path(dest) else None


@register(CENTER_TABS, "Mixer")
class MixerTab:
    """Preset Input/Output dB sliders on top, and the Studio mixer grid underneath."""
    TEXT, FLAGS = ("Level", "Pan", "Width", "PhaseDelay"), ("Mute", "Solo", "Phase")
    IO_TIPS = {"Input": "Preset input trim before the chain, in dB (0 dB = unity gain).",
               "Output": "Preset master output trim after RackMaster, in dB (0 dB = unity gain)."}
    TIPS = {"Strip": "The DI and, for each cab, its two microphones, its room and its bus.",
            "Level": "Level of the strip, in dB.", "Pan": "Pan of the strip, as AmpliTube stores it.",
            "Width": "Stereo width of the strip, as AmpliTube stores it.",
            "PhaseDelay": "Phase delay of the strip, as AmpliTube stores it."}

    def __init__(self, parent, win):
        self.win = win
        self.io, self.io_sliders, self.cells, self.dormant = {}, {}, {}, set()
        levels = Section(parent, "Preset levels")
        levels.pack(fill="x", pady=(0, 8))
        levels.info.set("drag or type dB     tick: 0 dB unity gain")
        self.io_frame = ttk.Frame(levels)
        self.io_frame.pack(fill="x", padx=14, pady=10)
        card = Section(parent, "Studio mixer")
        card.pack(fill="both", expand=True)
        card.info.set("Enter, or leaving a cell, stores what was typed     dimmed: a cab outside the live path")
        self.frame = ttk.Frame(card)
        self.frame.pack(fill="both", expand=True, padx=14, pady=12)

    def refresh(self):
        for holder in (self.io_frame, self.frame):
            for child in holder.winfo_children():
                child.destroy()
        self.io, self.io_sliders, self.cells, self.dormant = {}, {}, {}, set()
        s = self.win.session
        if s is None:
            return
        later = self.win.root.after_idle
        for r, (which, raw_db) in enumerate((("Input", s.preset.input_db), ("Output", s.preset.output_db))):
            shown = max(raw_db, -60.0)
            lo, hi = min(-15.0, shown), max(15.0, shown)
            initial = f"{shown:.4g}"
            var = tk.StringVar(value=initial)
            self.io[which] = var
            lbl = ttk.Label(self.io_frame, text=which, width=14)
            lbl.grid(row=r, column=0, sticky="w", padx=6, pady=3)
            Tooltip(lbl, self.IO_TIPS[which])
            slider = Slider(self.io_frame, lo, hi, shown, median=0.0,
                            on_move=lambda v, sv=var: sv.set(f"{v:.4g}"),
                            on_set=lambda _v, w=which, sv=var: later(lambda: self.commit_io(w, sv.get())))
            slider.grid(row=r, column=1, sticky="w")
            Tooltip(slider, self.IO_TIPS[which])
            self.io_sliders[which] = slider
            entry = ttk.Entry(self.io_frame, textvariable=var, width=9)
            entry.grid(row=r, column=2, sticky="w", padx=6)
            entry.bind("<Return>", lambda _e, w=which, sv=var: later(lambda: self.commit_io(w, sv.get())))
            entry.bind("<FocusOut>", lambda _e, w=which, sv=var, init=initial:
                       later(lambda: self.commit_io(w, sv.get())) if sv.get() != init else None)
            ttk.Label(self.io_frame, text="dB", style="Dim.TLabel").grid(row=r, column=3, sticky="w", padx=2)
            zero = ttk.Button(self.io_frame, text="0 dB", width=6, style="Small.TButton",
                              command=lambda w=which: later(lambda: self.commit_io(w, 0.0)))
            zero.grid(row=r, column=4, padx=8)
            Tooltip(zero, f"Reset {which} to 0 dB (unity gain).")
        for col, title in enumerate(("Strip",) + self.TEXT + self.FLAGS):
            head = ttk.Label(self.frame, text=title, style="Column.TLabel")
            head.grid(row=0, column=col, sticky="w", padx=6, pady=(0, 6))
            if title in self.TIPS:
                Tooltip(head, self.TIPS[title])
        group = None
        for r, row in enumerate(self.win.bench.mixer_rows(s.preset), start=1):
            if not row["active"]:
                self.dormant.add(row["prefix"])
            first = row["strip"].split()[0]                   # DI, Cab1, Cab2, Cab3: a little air between them
            above, group = (10 if group not in (None, first) else 2), first
            ttk.Label(self.frame, text=row["strip"], width=14,
                      style="TLabel" if row["active"] else "Dim.TLabel").grid(row=r, column=0, sticky="w", padx=6,
                                                                              pady=(above, 2))
            for col, field in enumerate(self.TEXT + self.FLAGS, start=1):
                if field not in row["fields"]:
                    continue
                var = tk.StringVar(value=row["fields"][field])
                self.cells[(row["prefix"], field)] = var
                send = self._sender(row["prefix"], field, var)
                if field in self.FLAGS:
                    widget = ttk.Checkbutton(self.frame, variable=var, onvalue="1", offvalue="0", command=send)
                else:
                    widget = ttk.Entry(self.frame, textvariable=var, width=9)
                    widget.bind("<Return>", lambda _e, go=send: go())
                    widget.bind("<FocusOut>", lambda _e, go=send: go())
                widget.grid(row=r, column=col, sticky="w", padx=6, pady=(above, 2))

    def _sender(self, prefix, field, var):
        def send():
            s = self.win.session
            if s is not None and var.get() != s.preset.section("Studio").get(f"{prefix}_{field}"):
                self.win.root.after_idle(lambda: self.commit(prefix, field, var.get()))
        return send

    def commit_io(self, which, raw):
        """Store Preset Input or Output level in dB."""
        try:
            value = float(raw) if isinstance(raw, (int, float)) else core.parse_value(raw)
        except ValueError as e:
            self.win.set_status(str(e))
            self.refresh()
            return False
        if not isinstance(value, float) or not (-120.0 <= value <= 60.0):
            self.win.set_status(f"{which} takes a dB number between -120 and +60")
            self.refresh()
            return False
        fn = (lambda p: p.set_input_db(value)) if which == "Input" else (lambda p: p.set_output_db(value))
        if self.win.edit(fn):
            return True
        self.refresh()
        return False

    def commit(self, prefix, field, text):
        """Store one mixer value. Levels are in dB, pans and flags as AmpliTube stores them."""
        try:
            value = core.parse_value(text)
        except ValueError as e:
            self.win.set_status(str(e))
            return False
        if not isinstance(value, float):
            self.win.set_status(f"{field} takes a number")
            return False
        return self.win.edit(lambda p: p.set_param("Studio", None, f"{prefix}_{field}", value))


@register(CENTER_TABS, "Meta")
class MetaTab:
    """Tags of the preset. Enumerated tags offer the values already used in the library."""
    FREE = ("Description", "Artist", "Band", "Song", "Album", "KeyWords")

    def __init__(self, parent, win):
        self.win = win
        self.fields = {}
        card = Section(parent, "Tags")
        card.pack(fill="both", expand=True)
        card.info.set("Enter, or leaving a field, stores what was typed     the lists offer what the library already uses")
        self.frame = ttk.Frame(card)
        self.frame.pack(fill="both", expand=True, padx=14, pady=12)

    def choices(self, key):
        return self.win.bench.index.meta_values(key)

    def refresh(self):
        for child in self.frame.winfo_children():
            child.destroy()
        self.fields = {}
        s = self.win.session
        meta = s.preset.root.find("MetaInfo") if s is not None else None
        if meta is None:
            return
        for row, (key, value) in enumerate(meta.attrib.items()):
            ttk.Label(self.frame, text=key, width=22, style="Dim.TLabel").grid(row=row, column=0, sticky="w", padx=6,
                                                                               pady=3)
            var = tk.StringVar(value=value)
            self.fields[key] = var
            send = self._sender(key, var)
            if key in self.FREE:
                widget = ttk.Entry(self.frame, textvariable=var, width=80)
            else:
                widget = ttk.Combobox(self.frame, textvariable=var, values=self.choices(key), width=30)
                widget.bind("<<ComboboxSelected>>", lambda _e, go=send: go())
                widget.bind("<MouseWheel>", lambda _e: "break")      # the wheel must never change a tag on its way
            widget.bind("<Return>", lambda _e, go=send: go())
            widget.bind("<FocusOut>", lambda _e, go=send: go())
            widget.grid(row=row, column=1, sticky="w", padx=6, pady=3)

    def _sender(self, key, var):
        def send():
            s = self.win.session
            if s is not None and var.get() != s.preset.section("MetaInfo").get(key):
                self.win.root.after_idle(lambda: self.commit(key, var.get()))
        return send

    def commit(self, key, value):
        return self.win.edit(lambda p: p.set_meta(**{key: value}))


@register(CENTER_TABS, "XML")
class XmlTab:
    """The preset as it would be written, read-only, with the IR blobs shortened."""

    def __init__(self, parent, win):
        self.win = win
        card = Section(parent, "Preset file")
        card.pack(fill="both", expand=True)
        card.info.set("read-only: the file as it would be written, the IR data shortened")
        holder = ttk.Frame(card)
        holder.pack(fill="both", expand=True)
        self.text = tk.Text(holder, wrap="none", bg=COLORS["well"], fg=COLORS["soft"], font="TkFixedFont",
                            highlightthickness=0, borderwidth=0, padx=10, pady=8, state="disabled")
        scrollbars(self.text, across=True)

    def content(self):
        s = self.win.session
        if s is None:
            return ""
        xml = s.preset.to_bytes().decode("utf-8")
        return re.sub(r'="([^"]{200,})"', lambda m: f'="<blob {len(m.group(1))} chars>"', xml)

    def refresh(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.content())
        self.text.configure(state="disabled")


class DiffView(ttk.Frame):
    """Two chains side by side with the touched blocks outlined, and the table of changes under them."""

    def __init__(self, parent, bench, a, b, title_a, title_b):
        super().__init__(parent, style="Bar.TFrame")
        self.changes = core.diff(a, b, bench.catalog)
        top = ttk.Frame(self, style="Bar.TFrame")
        top.pack(fill="both", expand=True)
        top.rowconfigure(0, weight=1)
        self.sides = []
        for col, (preset, title) in enumerate(((a, title_a), (b, title_b))):
            box = Section(top, title)
            box.grid(row=0, column=col, sticky="nsew", padx=4, pady=4)
            top.columnconfigure(col, weight=1)
            holder = ttk.Frame(box)
            holder.pack(fill="both", expand=True)
            canvas = ChainCanvas(holder, height=400)
            scrollbars(canvas, across=True)
            canvas.draw(bench.chain_model(preset), highlight=self.marks(bench, preset))
            self.sides.append(canvas)
        under = Section(self, "Changes")
        under.pack(fill="both", expand=True, padx=4, pady=4)
        under.info.set(f"{len(self.changes)} change(s)     outlined in red above: the blocks they are about")
        holder = ttk.Frame(under)
        holder.pack(fill="both", expand=True)
        self.table = ChangesTable(holder, height=12)
        scrollbars(self.table)
        self.table.fill(self.changes)

    def marks(self, bench, preset):
        """Blocks of this preset that a change is about."""
        out = set()
        for c in self.changes:
            m = re.fullmatch(r"(\w+)(?:\[(.*)\])?", c.where)
            if not m:
                continue
            section, name = m.groups()
            if section in core.AMP_SECTIONS or section in core.CAB_SECTIONS:
                out.add((section, None))
            elif section in core.SLOT_SECTIONS and name and preset.root.find(section) is not None:
                out |= {(section, s.index) for s in preset.slots(section)
                        if not s.empty and bench.catalog.name(s.guid) == name}
        return out


def open_diff(win, a, b, title_a, title_b):
    """Show the difference between two presets in its own window. Returns the DiffView."""
    top = tk.Toplevel(win.root)
    top.title(f"{title_a}   vs   {title_b}")
    top.geometry("1320x780")
    top.configure(bg=COLORS["bg"])
    dark_title(top)
    win.state.window(top, "window.diff")
    view = DiffView(top, win.bench, a, b, title_a, title_b)
    view.pack(fill="both", expand=True)
    win.state.columns(view.table, "columns.changes")
    return view


@register(LIBRARY_PARTS)
class ComparePart:
    """Library button: compare the two selected presets."""

    def __init__(self, parent, win):
        self.win = win
        button = ttk.Button(parent, text="Compare", command=self.compare)
        button.pack(side="left", padx=(0, 4))
        Tooltip(button, "Select two presets in the list - Ctrl+click the second one - to see their chains side by "
                        "side and every parameter that differs.")
        win.menu_item("Library", "Compare the two selected presets", self.compare)

    def compare(self):
        paths = self.win.library.selected_paths()
        if len(paths) != 2:
            self.win.set_status("select exactly two presets to compare")
            return None
        try:
            a, b = core.Preset.load(paths[0]), core.Preset.load(paths[1])
        except (core.PresetError, OSError) as e:
            self.win.inform("Cannot compare", str(e))
            return None
        return open_diff(self.win, a, b, paths[0].stem, paths[1].stem)


@register(SIDE_PANES, "Lint")
class LintPane:
    """Findings of the linter on the preset as it is being edited, and how each one gets fixed:
    auto (safe, part of Fix all), asks first (it deletes values) or by hand."""
    SHADES = {"error": COLORS["error"], "warning": COLORS["warning"], "info": COLORS["dim"]}
    HOW = {"auto": "auto", "asks": "asks first", "manual": "by hand"}

    def __init__(self, parent, win):
        self.win = win
        self.findings, self.info = [], parent.info
        self.detail = tk.StringVar()
        bar = ttk.Frame(parent)
        bar.pack(side="bottom", fill="x", padx=8, pady=8)
        self.fix_button = ttk.Button(bar, text="Fix", command=self.fix_selected)
        self.fix_all_button = ttk.Button(bar, text="Fix all auto", command=self.fix_all_safe)
        show = ttk.Button(bar, text="Show", command=self.show)
        for button, tip in (
                (self.fix_button, "Apply the fix of the selected finding. A fix that deletes values asks first."),
                (self.fix_all_button, "Apply every fix marked auto: none of them loses a value you set. Findings "
                                      "marked 'asks first' or 'by hand' are left alone."),
                (show, "Select, in the chain, the block the selected finding is about. A double-click on the "
                       "finding does the same.")):
            button.pack(side="left", padx=(0, 4))
            Tooltip(button, tip)
        note = ttk.Label(parent, textvariable=self.detail, style="Dim.TLabel", justify="left", wraplength=320)
        note.pack(side="bottom", fill="x", padx=10, pady=(6, 0))
        note.bind("<Configure>", lambda e: note.configure(wraplength=max(120, e.width - 4)))
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.tree = ttk.Treeview(holder, columns=("rule", "where", "message", "fix"), show="headings", height=9,
                                 selectmode="browse")
        for col, title, width in (("rule", "Rule", 40), ("where", "Where", 84), ("message", "Finding", 150),
                                  ("fix", "Fix", 66)):
            self.tree.heading(col, text=title, anchor="w")
            self.tree.column(col, width=width, anchor="w", stretch=col == "message")
        for severity, colour in self.SHADES.items():
            self.tree.tag_configure(severity, foreground=colour)
        win.state.columns(self.tree, "columns.lint")
        scrollbars(self.tree)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.describe())
        self.tree.bind("<Double-Button-1>", lambda e: self.show() if self.tree.identify_row(e.y) else None)
        Tooltip(self.tree, self.tip)

    @staticmethod
    def how(f):
        """One line: what Fix does to this finding, or what to change by hand."""
        kind, text = core.fix_plan(f)
        head = {"auto": "Fix, automatic and safe: ", "asks": "Fix, asks first: ", "manual": "By hand: "}[kind]
        return head + text + ("" if text.endswith(".") else ".")

    def tip(self, event):
        """Tooltip of a finding: all of its text, which the column cuts short, and what Fix would do."""
        row = self.tree.identify_row(event.y)
        if not row:
            return ""
        f = self.findings[int(row)]
        title = core.RULES.get(f.rule, ("",))[0]
        return f"{f.rule} {title}  -  {f.severity}\n{f'{f.param}: ' if f.param else ''}{f.message}\n\n{self.how(f)}"

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        s = self.win.session
        self.findings = s.findings() if s is not None else []
        for i, f in enumerate(self.findings):
            where = f.section + ("" if f.index is None else f".{f.index}")
            message = f"{f.param}: {f.message}" if f.param else f.message
            self.tree.insert("", "end", iid=str(i), values=(f.rule, where, message, self.HOW[core.fix_plan(f)[0]]),
                             tags=(f.severity,))
        zebra(self.tree)
        count = {kind: sum(1 for f in self.findings if f.severity == kind) for kind in self.SHADES}
        parts = [f"{count[kind]} {kind}{'s' if count[kind] > 1 and kind != 'info' else ''}"
                 for kind in self.SHADES if count[kind]]
        self.info.set("" if s is None else ", ".join(parts) or "nothing found")
        self.describe()

    def describe(self):
        """Under the list: how the selected finding gets fixed, or with nothing selected the tally of all."""
        f = self.selected()
        kinds = [core.fix_plan(x)[0] for x in self.findings]
        auto = kinds.count("auto")
        self.fix_button.state(["!disabled"] if f is not None and f.fix else ["disabled"])
        self.fix_all_button.configure(text=f"Fix all auto ({auto})")
        self.fix_all_button.state(["!disabled"] if auto else ["disabled"])
        if f is not None:
            title = core.RULES.get(f.rule, ("",))[0]
            self.detail.set(f"{f.rule} {title}  -  {f.severity}\n{self.how(f)}")
        elif self.findings:
            self.detail.set(f"{auto} automatic, {kinds.count('asks')} asking first, {kinds.count('manual')} by "
                            f"hand. Select a finding to see what its fix does.")
        else:
            self.detail.set("")

    def selected(self):
        chosen = self.tree.selection()
        return self.findings[int(chosen[0])] if chosen else None

    def fix_selected(self):
        f = self.selected()
        if f is None or not f.fix:
            self.win.set_status(self.how(f) if f is not None else "select a finding first")
            return False
        if not core.is_safe_fix(f) and not self.win.confirm(
                "Destructive fix", f"This fix {core.fix_plan(f)[1]}. It cannot guess what you meant:\n\n"
                                   f"{f.message}\n\nApply it?"):
            return False
        return self.win.edit(lambda p: core.apply_fix(p, f, self.win.bench.schema))

    def fix_all_safe(self):
        todo = [f for f in self.findings if core.is_safe_fix(f)]
        if not todo:
            self.win.set_status("nothing can be fixed automatically")
            return False
        return self.win.edit(lambda p: [core.apply_fix(p, f, self.win.bench.schema) for f in todo])

    def show(self):
        """Select the block a finding is about, in the Chain tab."""
        f = self.selected()
        if f is None or f.section not in core.SLOT_SECTIONS + core.AMP_SECTIONS + core.CAB_SECTIONS:
            self.win.set_status("this finding is not about a block of the chain")
            return False
        self.win.tabs.select(self.win.tab_frames["Chain"])
        self.win.select_block(f.section, f.index)
        return True


@register(SIDE_PANES, "History")
class HistoryPane:
    """Versions of the open preset, newest first."""

    def __init__(self, parent, win):
        self.win = win
        self.rows, self.info = [], parent.info
        bar = ttk.Frame(parent)
        bar.pack(side="bottom", fill="x", padx=8, pady=8)
        for label, command, tip in (
                ("Restore", self.restore, "Put the selected version back on disk. What it replaces stays in the "
                                          "history, so this can be undone the same way."),
                ("Diff", self.diff, "Compare one selected version with the preset as it is now, or Ctrl+click a "
                                    "second version to compare the two. A double-click compares with now."),
                ("Fork...", self.fork, "Make a new preset out of the selected version and open it."),
                ("Keep", self.keep, "Mark the selected version as one to keep - or take the mark off: a kept "
                                    "version is protected from any future clean-up.")):
            button = ttk.Button(bar, text=label, command=command)
            button.pack(side="left", padx=(0, 4))
            Tooltip(button, tip)
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        self.tree = ttk.Treeview(holder, columns=("when", "origin", "note"), show="headings", height=8,
                                 selectmode="extended")
        for col, title, width in (("when", "When", 122), ("origin", "Origin", 84), ("note", "Note", 140)):
            self.tree.heading(col, text=title, anchor="w")
            self.tree.column(col, width=width, anchor="w", stretch=col == "note")
        win.state.columns(self.tree, "columns.history")
        scrollbars(self.tree)
        self.tree.bind("<Double-Button-1>", self._double)
        Tooltip(self.tree, self.tip)

    def tip(self, event):
        """Tooltip of a version: when, where it comes from, and the whole note."""
        row = self.tree.identify_row(event.y)
        if not row:
            return ""
        h = self.rows[int(row)]
        kept = "  (kept)" if h["keeper"] else ""
        return f"{h['ts'].replace('T', ' ')}  -  {h['origin']}{kept}" + (f"\n{h['note']}" if h["note"] else "")

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        s = self.win.session
        self.rows = self.win.bench.store.history(s.path) if s is not None else []
        for i, h in enumerate(self.rows):
            origin = h["origin"] + ("  (kept)" if h["keeper"] else "")
            self.tree.insert("", "end", iid=str(i), values=(h["ts"].replace("T", " "), origin, h["note"]))
        zebra(self.tree)
        self.info.set("" if s is None else f"{len(self.rows)} version{'' if len(self.rows) == 1 else 's'}")

    def selected(self):
        chosen = self.tree.selection()
        if not chosen:
            self.win.set_status("select a version first")
            return None
        if len(chosen) > 1:
            self.win.set_status("select a single version")
            return None
        return self.rows[int(chosen[0])]

    def _double(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
            self.diff()

    @staticmethod
    def _label(h):
        return f"{h['ts'].replace('T', ' ')}  {h['origin']}"

    def _load(self, h):
        return core.Preset.from_bytes(self.win.bench.store.read_version(h["sha1"]), self.win.session.path)

    def restore(self):
        h, s = self.selected(), self.win.session
        if h is None:
            return False
        lost = "\nUnsaved changes will be lost." if s.dirty else ""
        if not self.win.confirm("Restore", f"Put back the version of {h['ts'].replace('T', ' ')}?{lost}"):
            return False
        try:
            self.win.bench.store.restore(s.path, h["sha1"])
        except OSError as e:
            self.win.inform("Not restored", str(e))
            return False
        s.reload()
        self.win.bench.refresh()
        self.win.library.refresh()
        self.win.refresh_all()
        return True

    def diff(self):
        """Compare one selected version with now, or two selected versions (older vs newer) with each other."""
        s = self.win.session
        if s is None:
            return None
        chosen = sorted((int(i) for i in self.tree.selection()), reverse=True)   # rows are newest-first
        if len(chosen) == 1:
            h = self.rows[chosen[0]]
            return open_diff(self.win, self._load(h), s.preset, self._label(h), "now")
        if len(chosen) == 2:
            old, new = self.rows[chosen[0]], self.rows[chosen[1]]
            return open_diff(self.win, self._load(old), self._load(new), self._label(old), self._label(new))
        self.win.set_status("select one or two versions to compare")
        return None

    def fork(self):
        h, s = self.selected(), self.win.session
        if h is None:
            return None
        name = self.win.ask_text("Fork this version", "Name of the new preset:", f"{s.path.stem} ({h['sha1'][:8]})")
        if not name:
            return None
        try:
            dest = self.win.bench.fork_version(s.path, h["sha1"], name.strip())
        except OSError as e:
            self.win.inform("Not forked", str(e))
            return None
        self.win.bench.refresh()
        self.win.library.refresh()
        return dest if self.win.open_path(dest) else None

    def keep(self):
        """Toggle the 'keeper' mark that protects a version from any future clean-up."""
        h = self.selected()
        if h is None:
            return False
        self.win.bench.store.set_keeper(h["id"], not h["keeper"])
        self.refresh()
        return True


class BatchDialog(Dialog):
    """Preview of a batch operation: one row per preset, its changes underneath.
    result is the note to record, or None when cancelled."""

    def __init__(self, parent, title, previews):
        super().__init__(parent, title)
        self.geometry("1100x620")
        writable = sum(1 for item in previews if item["preset"] is not None)
        ttk.Label(self, text=f"{writable} preset(s) would be written. Nothing has been written yet.",
                  style="Dim.TLabel").pack(anchor="w", padx=12, pady=(12, 0))
        row = ttk.Frame(self)
        row.pack(side="bottom", fill="x", padx=12, pady=12)
        ttk.Label(row, text="Note").pack(side="left")
        self.note = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.note)
        entry.pack(side="left", fill="x", expand=True, padx=8)
        self.buttons("Apply", self.accept, row)
        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True, padx=12, pady=(8, 0))
        self.table = ChangesTable(holder, tree=True, height=20)
        scrollbars(self.table)
        for item in previews:
            summary = item["error"] or f"{len(item['changes'])} change(s)"
            node = self.table.insert("", "end", text=item["path"].stem, values=("", summary, "", "", ""),
                                     open=len(previews) <= 3)
            self.table.fill(item["changes"], parent=node)
        Tooltip(entry, "A few words on why: they show in the history of every preset that is written.")
        entry.focus_set()

    def accept(self):
        self.result = self.note.get().strip()
        self.destroy()


@register(LIBRARY_PARTS)
class BatchPart:
    """Library menu: operations on every selected preset, always previewed before anything is written."""
    RULES = (       # the lint rules that have a fix which cannot lose a value
        ("R03", "Misnamed parameters get their factory name. Those that have none are left alone."),
        ("R04", "Missing parameters are added, with their factory value."),
        ("R07", "TONEX with two cabs in a row, or none: its own cab goes off, or the cab section back on."),
        ("R09", "A GUID shared with another preset is replaced by a new one."))

    def __init__(self, parent, win):
        self.win = win
        button = ttk.Menubutton(parent, text="Batch")
        menu = tk.Menu(button, tearoff=False)
        win.menus["Library"].add_separator()
        for label, command in (("Lint + fix...", self.ask_fix), ("Transplant section...", self.ask_transplant),
                               ("Retag...", self.ask_retag)):
            menu.add_command(label=label, command=command)
            win.menu_item("Library", f"Batch: {label[0].lower()}{label[1:]}", command)
        button["menu"] = menu
        button.pack(side="left")
        Tooltip(button, "One operation on every preset selected in the list: fix what lint found, copy a section "
                        "of the open preset into them, or set a tag. A preview comes first: nothing is written "
                        "before Apply.")

    def paths(self):
        paths = self.win.library.selected_paths()
        if not paths:
            self.win.set_status("select presets in the library first")
        return paths

    def review(self, title, previews):
        """Show the preview. Returns the note, or None when the user cancels."""
        dialog = BatchDialog(self.win.root, title, previews)
        self.win.state.window(dialog, "window.batch")
        self.win.state.columns(dialog.table, "columns.batch")
        return run_dialog(dialog)

    def run(self, title, previews, origin):
        """Preview, then write what was approved. Returns [(path, reason it was not written or '')], or None."""
        if not previews:
            self.win.set_status("nothing to change")
            return None
        note = self.review(title, previews)
        if note is None:
            return None
        results = self.win.bench.commit(previews, origin, note)
        failed = [(path, why) for path, why in results if why]
        self.win.bench.refresh()
        self.win.library.refresh()
        s = self.win.session
        if s is not None and not s.dirty and any(path == s.path and not why for path, why in results):
            s.reload()
        self.win.refresh_all()
        text = f"{len(results) - len(failed)} preset(s) written"
        if failed:
            text += "\n\nNot written:\n" + "\n".join(f"{path.name}: {why}" for path, why in failed)
        self.win.inform(title, text)
        return results

    def fix(self, rules_text, destructive=False):
        rules = {r.strip().upper() for r in rules_text.split(",") if r.strip()}
        paths = self.paths()
        if not paths or not rules:
            return None
        previews = self.win.bench.preview_fix(paths, rules, destructive)
        return self.run("Lint + fix", previews, "fix:" + ",".join(sorted(rules)))

    def transplant(self, section):
        """Copy a section of the open preset, as it is shown now, into every other selected preset."""
        s = self.win.session
        if s is None:
            self.win.set_status("open the preset to copy from first")
            return None
        source = s.preset
        paths = [p for p in self.paths() if p != s.path]
        previews = self.win.bench.preview_edit(paths, lambda p: p.transplant_section(source, section))
        return self.run(f"Transplant {section} from {s.path.stem}", previews, f"transplant:{section}")

    def retag(self, key, value):
        previews = self.win.bench.preview_edit(self.paths(), lambda p: p.set_meta(**{key: value}))
        return self.run(f"Retag {key}", previews, f"retag:{key}")

    def others(self):
        """The selected presets a section can be copied into: all of them but the open one."""
        s = self.win.session
        return [p for p in self.win.library.selected_paths() if s is None or p != s.path]

    def sections(self, preset):
        """What can be copied out of a preset: [(section, lane, what is in it, whether it is in the live path)]."""
        rows = []
        for lane in self.win.bench.chain_model(preset):
            for sec in lane["sections"]:
                gear = [b["name"] + (f" - {b['detail']}" if b["detail"] else "") + (" (bypassed)" if b["bypass"] else "")
                        for b in sec["blocks"]]
                rows.append((sec["section"], lane["lane"],
                             ",  ".join(gear) or "empty", sec["active"]))
        if preset.root.find("Studio") is not None:
            rows.append(("Studio", "Mixer", "the levels, pans and switches of the Mixer tab", True))
        return rows

    def tag_keys(self):
        """The tags that can be set: the ones the library is indexed on, then the others the open preset has."""
        s = self.win.session
        meta = s.preset.root.find("MetaInfo") if s is not None else None
        return list(core.META_KEYS) + [k for k in (meta.attrib if meta is not None else ()) if k not in core.META_KEYS]

    # ---- the pick-lists (the tests replace these three, as they replace review)
    def pick_rules(self):
        """Ask which lint rules to fix. Returns the list of rules, or None when the user cancels."""
        return run_dialog(RulesDialog(
            self.win.root, "Lint + fix", f"What to fix in the {len(self.paths())} selected preset(s). Only the "
            "fixes that cannot lose a value you typed are on this list. A preview comes next: nothing is written yet.",
            self.RULES, ("R03", "R04")))

    def pick_section(self):
        """Ask which section of the open preset to copy. Returns the section, or None when the user cancels."""
        s = self.win.session
        return run_dialog(SectionDialog(
            self.win.root, "Transplant section", f"Copy one section of {s.path.stem}, as it is shown now, into the "
            f"{len(self.others())} other selected preset(s), where it replaces the whole section: an empty one "
            "empties it there. A preview comes next: nothing is written yet.", self.sections(s.preset),
            self.win.selection[0] if self.win.selection else "RackMaster"))

    def pick_tag(self):
        """Ask which tag to set and to what. Returns (tag, value), or None when the user cancels."""
        return run_dialog(TagDialog(
            self.win.root, "Retag", f"Set one tag in the {len(self.paths())} selected preset(s). A preview comes "
            "next: nothing is written yet.", self.tag_keys(), self.win.bench.index.meta_values, "Style"))

    def ask_fix(self):
        if not self.paths():
            return None
        rules = self.pick_rules()
        return self.fix(",".join(rules)) if rules else None

    def ask_transplant(self):
        if self.win.session is None:
            self.win.set_status("open the preset to copy from first")
            return None
        if not self.others():
            self.win.set_status("select, in the library, the presets to copy into")
            return None
        section = self.pick_section()
        return self.transplant(section) if section else None

    def ask_retag(self):
        if not self.paths():
            return None
        tag = self.pick_tag()
        return self.retag(*tag) if tag else None


HELP = (
    ("The window", (
        ("Library", "On the left: every preset AmpliTube can load. A click opens one. Ctrl+click or Shift+click "
                    "selects several, for Compare and Batch."),
        ("Preset", "In the middle: the open preset, with its Chain, Mixer, Meta and XML tabs. Nothing is written "
                   "before Save, and every save shows what it is about to write."),
        ("Lint", "On the right: what looks wrong in the open preset, as it is being edited."),
        ("History", "Under it: every version that was saved. Select one to compare with now, or Ctrl+click two to "
                    "compare them with each other. Any version can be restored or forked."),
        ("Batch", "One operation on every preset selected in the library: fix what lint found, copy a section of "
                  "the open preset into them, or set a tag. Each is picked from a list and previewed before "
                  "anything is written."))),
    ("The chain", (
        ("Click", "Select a block: its parameters come up under the chain."),
        ("Double-click", "Bypass or enable a block. On the free part of a section: add gear."),
        ("Right-click", "Move, replace or remove a block; add gear to a section; load or export a Custom IR .wav on "
                        "a cab."),
        ("Colours", "Blue is an effect, copper an amp, green a cab. Grey is bypassed, or outside the live path of "
                    "the chain layout. The yellow outline is the selected block; a red one, in a comparison, a "
                    "block that differs."))),
    ("Parameters", (
        ("Knobs", "Drag the knob, or type a value and press Enter. A decimal comma is fine."),
        ("Green stretch", "Where the factory presets keep that knob (5th to 95th percentile). The tick is their "
                          "median, and the median button sets it."),
        ("dB", "Linear gains are shown and typed in dB."),
        ("Mics, speakers", "Picked by name in a cab's parameters. The preset stores AmpliTube's GUID, as "
                           "AmpliTube writes it."))),
    ("Searching the library", (
        ("words", "Looked up in the name and the content of the presets."),
        ("amp:  cab:  fx:  mic:", "Gear of the live chain, as in amp:\"brit 8000\"."),
        ("ir:", "The file name of a custom IR."),
        ("chain:", "The chain layout, as in chain:Chain12."),
        ("src:", "mine, factory or workspace - what the Source list does."),
        ("tag:", "Any tag of the Meta tab, as in tag:metal."),
        ("is:", "customir, tonex, multiamp, lint or broken."),
        ("p:", "A parameter against a number, as in p:Drive>7 (also >=, <, <=, =)."),
        ("-", "In front of any of these: everything but. As in -fx:gate."))),
    ("Keys", (
        ("Ctrl+F", "Search the library."),
        ("Ctrl+S", "Review the changes and save."),
        ("Ctrl+Z   Ctrl+Y", "Undo, redo."),
        ("Ctrl+D", "Fork: copy the preset under a new name."),
        ("Ctrl+B", "Bypass or enable the selected block."),
        ("Alt+Left   Alt+Right", "Move the selected block in its section."),
        ("Ctrl+1 to Ctrl+4", "The Chain, Mixer, Meta and XML tabs."),
        ("F5", "Rescan the library."),
        ("F1", "This window."),
        ("Esc", "Empty the search box; close a dialog."))),
    ("Lint rules", (
        ("Fix column", "auto: Fix all auto applies it and nothing you set is lost. asks first: the fix deletes "
                       "values, so it asks. by hand: no automatic fix - the line under the list says what to "
                       "change."),
        ("R01", "The file cannot be read."),
        ("R02", "Gear that is not in the catalogue."),
        ("R03", "A parameter that no factory preset has for this gear."),
        ("R04", "Parameters this gear normally has are missing."),
        ("R05", "An amp that carries the parameters of another amp."),
        ("R06", "A Custom IR cab without its IR data, or with data of the wrong size."),
        ("R07", "TONEX: its own cab and the cab section both on, or both off."),
        ("R08", "A value far outside the range of the factory presets."),
        ("R09", "The same GUID as another preset file."),
        ("R10", "The Style or the Type tag is empty."),
        ("R11", "A slot of ProgramChangePresetList.ik points to a missing preset file."))),
    ("Saving", (
        ("Factory presets", "They are read-only. Fork one to work on a copy."),
        ("AmpliTube", "When it is running it keeps the loaded preset in memory: reload the preset there after "
                      "saving here, or its next save overwrites yours. The status bar tells when it runs."))),
)


class HelpDialog(Dialog):
    """Everything that is not obvious, on one page."""

    def __init__(self, parent):
        super().__init__(parent, "AT5 Tone Lab - how it works")
        self.geometry("820x760")
        self.configure(bg=COLORS["well"])
        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True)
        text = tk.Text(holder, wrap="word", bg=COLORS["well"], fg=COLORS["text"], font="TkDefaultFont", padx=18,
                       pady=10, highlightthickness=0, borderwidth=0, spacing1=3, spacing3=3, tabs=(200,),
                       cursor="arrow")
        scrollbars(text)
        text.tag_configure("title", font=(FONT, 12, "bold"), foreground=COLORS["accent"], spacing1=16, spacing3=6)
        text.tag_configure("key", font=(FONT, 10, "bold"), foreground=COLORS["soft"])
        text.tag_configure("row", lmargin1=8, lmargin2=200)
        for title, rows in HELP:
            text.insert("end", title.upper() + "\n", "title")
            for key, what in rows:
                text.insert("end", key, ("key", "row"))
                text.insert("end", f"\t{what}\n", "row")
        text.configure(state="disabled")
        self.text = text


def config_problem(error):
    """The .exe has no console: say in a box what is wrong with the config instead of closing silently."""
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("AT5 Tone Lab", f"{error}\n\nOpen tonelab_config.json, beside the program, and set "
                                         "presets_dir to your AmpliTube 5 Presets folder.")
    root.destroy()
    return 1


def main(argv=None, cfg=None):
    """Run the application. --selftest builds the window on the library, opens one preset and exits."""
    argv = sys.argv[1:] if argv is None else list(argv)
    selftest = "--selftest" in argv
    try:
        bench = core.Workbench(cfg)
    except core.ConfigError as e:
        return config_problem(e)
    try:
        bench.refresh()
        bench.snapshot_user_presets()
        root = tk.Tk()
        root.withdraw()                                  # it is shown once it is complete
        app_icon(root)
        layout = None if selftest else Path(bench.cfg.index_db).parent / "tonelab_ui.json"
        win = MainWindow(root, bench, UiState(layout))
        if selftest:
            win.inform = lambda *_: None
            rows = bench.index.search("src:mine", limit=1)
            ok = bool(rows) and win.open_path(rows[0]["path"])
            root.update()
            root.destroy()
            return 0 if ok else 1
        win.start_polling()
        root.protocol("WM_DELETE_WINDOW", win.close)
        root.deiconify()
        root.mainloop()
        return 0
    finally:
        bench.close()


if __name__ == "__main__":
    sys.exit(main())
