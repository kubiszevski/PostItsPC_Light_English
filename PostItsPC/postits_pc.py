from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
import tkinter as tk
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from typing import Callable, Optional
from uuid import uuid4

APP_NAME = "Haftnotiz"
ACCENT = "#D25C20"
ACCENT_HOVER = "#E36A2C"
WINDOW_BG = "#141414"
PANEL_BG = "#1C1C1C"
ROW_BG = "#252525"
ROW_OPEN_BG = "#2B2725"
ROW_SELECTED_BG = "#372C27"
BORDER = "#393939"
TEXT = "#F2F2F2"
MUTED = "#9E9E9E"

APP_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / "PostItsPC"
DATA_FILE = APP_DIR / "postits.json"
HISTORY_DIR = APP_DIR / "history"
BACKUP_DIR = APP_DIR / "backups"
COLORS_FILE = APP_DIR / "colors.json"

COLORS = {
    "Yellow": {"body": "#FFF59D", "bar": "#F9E66D", "text": "#2C2C2C"},
    "Blue": {"body": "#BDE8FF", "bar": "#8DD7FA", "text": "#17324D"},
    "Green": {"body": "#C8F7C5", "bar": "#9FE69A", "text": "#173A1C"},
    "Pink": {"body": "#FFD1E3", "bar": "#F5AFCB", "text": "#4C2032"},
    "Orange": {"body": "#FFD4A8", "bar": "#F7B875", "text": "#4A2B0F"},
    "Purple": {"body": "#E4D3FF", "bar": "#CBB0F5", "text": "#34214F"},
}


def load_custom_colors() -> None:
    """Load user-created color tags while keeping the built-in palette intact."""
    if not COLORS_FILE.exists():
        return
    try:
        payload = json.loads(COLORS_FILE.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return
        for name, palette in payload.items():
            if isinstance(name, str) and isinstance(palette, dict) and {
                "body", "bar", "text"
            }.issubset(palette):
                COLORS[name] = {
                    "body": str(palette["body"]),
                    "bar": str(palette["bar"]),
                    "text": str(palette["text"]),
                }
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pass


def save_custom_colors() -> None:
    built_in = {"Yellow", "Blue", "Green", "Pink", "Orange", "Purple"}
    custom = {name: palette for name, palette in COLORS.items() if name not in built_in}
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        COLORS_FILE.write_text(json.dumps(custom, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass

# Hashes preserve compatibility with earlier localized data without exposing
# localized labels in the current code or interface.
LEGACY_COLOR_HASHES = {
    "985037bfee17370a77724436d3c36fd4f0a70cb3": "Yellow",
    "1768d39c5bb4a98329b02421d5cdd1466cfe6998": "Blue",
    "2030abee0fb9718bf4eee0d1d3bcd091a3265900": "Green",
    "5efc86ca883e265ab0bf38d45731d8612695cafa": "Pink",
    "4571e3d8f8c497e608fcae852fa7da157969bf86": "Orange",
    "4bf83285e0cde86218e590e2de62b4e06460278a": "Purple",
}
LEGACY_TITLE_HASHES = {
    "5dca3e587eb581233b5c54fc443a02c507c9e06d": "New note",
    "a3685460eaacd4c8034682c607c9ddb9cf34db9e": "Untitled",
}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def program_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def icon_path() -> Optional[Path]:
    candidates = [program_dir() / "postits.ico"]
    if getattr(sys, "_MEIPASS", None):
        candidates.append(Path(sys._MEIPASS) / "postits.ico")
    return next((candidate for candidate in candidates if candidate.exists()), None)


def open_folder(path: Path) -> None:
    os.startfile(str(path))


def readable_time(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return value or "Unknown"


@dataclass
class NoteData:
    id: str
    title: str = "New note"
    content: str = ""
    color: str = "Yellow"
    geometry: str = "300x220+120+120"
    pinned: bool = True
    visible: bool = True
    visible_seconds: int = 0
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_dict(cls, raw: dict) -> "NoteData":
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in raw.items() if key in allowed}
        note = cls(**values)
        try:
            note.visible_seconds = max(0, int(note.visible_seconds))
        except (TypeError, ValueError):
            note.visible_seconds = 0
        color_hash = hashlib.sha1(str(note.color).casefold().encode("utf-8")).hexdigest()
        note.color = LEGACY_COLOR_HASHES.get(color_hash, note.color)
        if note.color not in COLORS:
            note.color = "Yellow"
        title_hash = hashlib.sha1(str(note.title).casefold().encode("utf-8")).hexdigest()
        note.title = LEGACY_TITLE_HASHES.get(title_hash, note.title)
        fallback_time = note.updated_at or now_iso()
        note.created_at = note.created_at or fallback_time
        note.updated_at = note.updated_at or note.created_at
        return note


class NoteStore:
    def __init__(self, path: Path = DATA_FILE) -> None:
        self.path = path
        APP_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        self._history_signatures: dict[str, str] = {}

    def load(self) -> dict[str, NoteData]:
        if not self.path.exists():
            return {}
        try:
            with self.path.open("r", encoding="utf-8") as file:
                payload = json.load(file)
            raw_notes = payload.get("notes", []) if isinstance(payload, dict) else []
            notes = {}
            for item in raw_notes:
                if isinstance(item, dict) and item.get("id"):
                    note = NoteData.from_dict(item)
                    notes[note.id] = note
            return notes
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            damaged = self.path.with_name(f"postits_damaged_{datetime.now():%Y%m%d_%H%M%S}.json")
            try:
                shutil.copy2(self.path, damaged)
            except OSError:
                pass
            return {}

    def save(self, notes: dict[str, NoteData]) -> None:
        payload = {
            "version": 2,
            "saved_at": now_iso(),
            "notes": [asdict(note) for note in notes.values()],
        }
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as file:
            json.dump(payload, file, ensure_ascii=False, separators=(",", ":"))
        temporary.replace(self.path)

    def backup(self) -> Path:
        destination = BACKUP_DIR / f"sticky_notes_{datetime.now():%Y%m%d_%H%M%S}.json"
        if self.path.exists():
            shutil.copy2(self.path, destination)
        else:
            destination.write_text('{"version":2,"notes":[]}', encoding="utf-8")
        return destination

    def history_path(self, note_id: str) -> Path:
        return HISTORY_DIR / f"{note_id}.jsonl"

    @staticmethod
    def _history_state(note: NoteData) -> dict:
        return {
            "title": note.title,
            "content": note.content,
            "color": note.color,
            "geometry": note.geometry,
            "pinned": note.pinned,
            "visible": note.visible,
            "visible_seconds": note.visible_seconds,
            "created_at": note.created_at,
            "updated_at": note.updated_at,
        }

    @staticmethod
    def _state_signature(state: dict) -> str:
        return json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def _load_last_history_signature(self, note_id: str) -> str:
        path = self.history_path(note_id)
        if not path.exists() or path.stat().st_size == 0:
            return ""
        try:
            with path.open("rb") as file:
                file.seek(0, os.SEEK_END)
                position = file.tell() - 1
                buffer = bytearray()
                while position >= 0:
                    file.seek(position)
                    byte = file.read(1)
                    if byte == b"\n" and buffer:
                        break
                    if byte != b"\n":
                        buffer.extend(byte)
                    position -= 1
            line = bytes(reversed(buffer)).decode("utf-8")
            entry = json.loads(line)
            state = entry.get("state", {})
            return self._state_signature(state) if isinstance(state, dict) else ""
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return ""

    def ensure_history(self, note: NoteData) -> None:
        signature = self._load_last_history_signature(note.id)
        self._history_signatures[note.id] = signature
        if not signature:
            self.record_history(note, "created")

    def record_history(self, note: NoteData, event: str = "changed") -> bool:
        state = self._history_state(note)
        signature = self._state_signature(state)
        previous = self._history_signatures.get(note.id)
        if previous is None:
            previous = self._load_last_history_signature(note.id)
        if signature == previous:
            self._history_signatures[note.id] = signature
            return False
        entry = {"timestamp": now_iso(), "event": event, "state": state}
        path = self.history_path(note.id)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")
        self._history_signatures[note.id] = signature
        return True

    def read_history(self, note_id: str, latest_limit: int = 999) -> tuple[list[dict], bool]:
        path = self.history_path(note_id)
        if not path.exists():
            return [], False

        first_entry: Optional[dict] = None
        latest_lines: deque[str] = deque(maxlen=latest_limit)
        total = 0
        try:
            with path.open("r", encoding="utf-8") as file:
                for line in file:
                    line = line.strip()
                    if not line:
                        continue
                    total += 1
                    if first_entry is None:
                        try:
                            first_entry = json.loads(line)
                        except json.JSONDecodeError:
                            first_entry = {}
                    else:
                        latest_lines.append(line)
        except OSError:
            return [], False

        entries: list[dict] = []
        if first_entry:
            entries.append(first_entry)
        for line in latest_lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            entries.append(entry)

        was_limited = total > len(entries)
        return entries, was_limited

    def delete_history(self, note_id: str) -> None:
        self._history_signatures.pop(note_id, None)
        try:
            self.history_path(note_id).unlink(missing_ok=True)
        except OSError:
            pass


class ToolTip:
    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self.window: Optional[tk.Toplevel] = None
        self.job: Optional[str] = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event: tk.Event) -> None:
        self._hide()
        self.job = self.widget.after(500, self._show)

    def _show(self) -> None:
        self.job = None
        if self.window or not self.text:
            return
        x = self.widget.winfo_rootx() + 4
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.window = tk.Toplevel(self.widget)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        tk.Label(
            self.window,
            text=self.text,
            bg="#101010",
            fg=TEXT,
            bd=1,
            relief="solid",
            padx=6,
            pady=3,
            font=("Segoe UI", 8),
        ).pack()
        self.window.geometry(f"+{x}+{y}")

    def _hide(self, _event: Optional[tk.Event] = None) -> None:
        if self.job:
            try:
                self.widget.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.window:
            self.window.destroy()
            self.window = None


class IconButton(tk.Canvas):
    def __init__(
        self,
        parent: tk.Widget,
        icon: str,
        command: Callable[[], None],
        tooltip: str,
        size: int = 27,
        background: str = ROW_BG,
        foreground: str = TEXT,
        hover: str = ACCENT,
        accent_fill: bool = False,
    ) -> None:
        super().__init__(
            parent,
            width=size,
            height=size,
            bg=background,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            takefocus=True,
        )
        self.icon = icon
        self.command = command
        self.size = size
        self.background = background
        self.foreground = foreground
        self.hover = hover
        self.accent_fill = accent_fill
        self.icon_active = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)
        ToolTip(self, tooltip)
        self._draw(False)

    def set_palette(self, background: str, foreground: str, hover: str) -> None:
        self.background = background
        self.foreground = foreground
        self.hover = hover
        self._draw(False)

    def set_icon(self, icon: str) -> None:
        self.icon = icon
        self._draw(False)

    def set_active(self, active: bool) -> None:
        self.icon_active = active
        self._draw(False)

    def _enter(self, _event: tk.Event) -> None:
        self._draw(True)

    def _leave(self, _event: tk.Event) -> None:
        self._draw(False)

    def _click(self, _event: Optional[tk.Event] = None) -> None:
        self.command()

    def _draw(self, hovered: bool) -> None:
        self.delete("all")
        background = self.hover if hovered or self.accent_fill else self.background
        foreground = "#FFFFFF" if hovered or self.accent_fill else self.foreground
        self.configure(bg=background)
        s = self.size
        c = s / 2
        width = 1.7

        if self.icon == "plus":
            self.create_line(c, 7, c, s - 7, fill=foreground, width=2)
            self.create_line(7, c, s - 7, c, fill=foreground, width=2)
        elif self.icon == "show":
            self.create_oval(5, 8, s - 5, s - 8, outline=foreground, width=width)
            self.create_oval(c - 2.5, c - 2.5, c + 2.5, c + 2.5, fill=foreground, outline="")
        elif self.icon == "hide":
            self.create_oval(5, 8, s - 5, s - 8, outline=foreground, width=width)
            self.create_oval(c - 2.5, c - 2.5, c + 2.5, c + 2.5, fill=foreground, outline="")
            self.create_line(5, 5, s - 5, s - 5, fill=foreground, width=2)
        elif self.icon == "backup":
            self.create_line(c, 5, c, 16, fill=foreground, width=width)
            self.create_line(c - 4, 12, c, 16, c + 4, 12, fill=foreground, width=width)
            self.create_line(6, 18, 6, 22, s - 6, 22, s - 6, 18, fill=foreground, width=width)
        elif self.icon == "search":
            self.create_oval(6, 5, 17, 16, outline=foreground, width=width)
            self.create_line(15, 15, 22, 22, fill=foreground, width=2)
        elif self.icon == "drag":
            for x in (9, 15):
                for y in (8, 13, 18):
                    self.create_oval(x - 1.3, y - 1.3, x + 1.3, y + 1.3, fill=foreground, outline="")
        elif self.icon == "color":
            self.create_oval(7, 7, s - 7, s - 7, fill=foreground, outline="")
        elif self.icon == "pin":
            self.create_polygon(c - 5, 7, c + 5, 7, c + 2, 12, c + 2, 16, c - 2, 16, c - 2, 12,
                                fill=foreground if self.icon_active else "", outline=foreground, width=width)
            self.create_line(c, 16, c, 22, fill=foreground, width=width)
        elif self.icon == "trash":
            self.create_line(8, 8, s - 8, 8, fill=foreground, width=width)
            self.create_line(11, 6, s - 11, 6, fill=foreground, width=width)
            self.create_rectangle(9, 10, s - 9, s - 6, outline=foreground, width=width)
            self.create_line(12, 12, 12, s - 9, fill=foreground)
            self.create_line(s - 12, 12, s - 12, s - 9, fill=foreground)
        elif self.icon == "close":
            self.create_line(8, 8, s - 8, s - 8, fill=foreground, width=2)
            self.create_line(s - 8, 8, 8, s - 8, fill=foreground, width=2)
        elif self.icon == "resize":
            self.create_line(s - 12, s - 5, s - 5, s - 12, fill=foreground, width=width)
            self.create_line(s - 8, s - 5, s - 5, s - 8, fill=foreground, width=width)


class HistoryWindow:
    def __init__(self, app: "StickyNotesApp", note: NoteData) -> None:
        self.app = app
        self.note = note
        self.entries, self.was_limited = app.store.read_history(note.id)
        self.window = tk.Toplevel(app.root)
        self.window.title(f"History — {note.title}")
        self.window.geometry("620x380")
        self.window.minsize(470, 280)
        self.window.configure(bg=WINDOW_BG)
        self._build_ui()

    def _build_ui(self) -> None:
        header = tk.Frame(self.window, bg=WINDOW_BG)
        header.pack(fill="x", padx=10, pady=(9, 6))
        tk.Label(
            header,
            text=self.note.title,
            bg=WINDOW_BG,
            fg=TEXT,
            font=("Segoe UI Semibold", 11),
            anchor="w",
        ).pack(fill="x")
        subtitle = f"Created: {readable_time(self.note.created_at)}"
        if self.was_limited:
            subtitle += "  •  Showing the first and latest 999 snapshots"
        tk.Label(
            header,
            text=subtitle,
            bg=WINDOW_BG,
            fg=MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))
        tk.Frame(self.window, bg=ACCENT, height=1).pack(fill="x", padx=10)

        body = tk.PanedWindow(
            self.window,
            orient="horizontal",
            bg=BORDER,
            sashwidth=3,
            bd=0,
            relief="flat",
        )
        body.pack(fill="both", expand=True, padx=10, pady=10)

        left = tk.Frame(body, bg=PANEL_BG)
        right = tk.Frame(body, bg=PANEL_BG)
        body.add(left, minsize=190)
        body.add(right, minsize=260)

        self.listbox = tk.Listbox(
            left,
            bg=ROW_BG,
            fg=TEXT,
            selectbackground=ACCENT,
            selectforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Consolas", 9),
            activestyle="none",
        )
        list_scroll = ttk.Scrollbar(left, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=list_scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        list_scroll.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self._show_selected)

        self.details = tk.Text(
            right,
            bg=ROW_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            bd=0,
            wrap="word",
            padx=10,
            pady=9,
            font=("Segoe UI", 9),
            state="disabled",
        )
        detail_scroll = ttk.Scrollbar(right, orient="vertical", command=self.details.yview)
        self.details.configure(yscrollcommand=detail_scroll.set)
        self.details.pack(side="left", fill="both", expand=True)
        detail_scroll.pack(side="right", fill="y")

        if not self.entries:
            self.listbox.insert("end", "No history found")
            return
        for entry in self.entries:
            timestamp = readable_time(str(entry.get("timestamp", "")))
            event = str(entry.get("event", "changed"))
            self.listbox.insert("end", f"{timestamp}  {event}")
        self.listbox.selection_set(len(self.entries) - 1)
        self.listbox.see(len(self.entries) - 1)
        self._show_selected()

    def _show_selected(self, _event: Optional[tk.Event] = None) -> None:
        selection = self.listbox.curselection()
        if not selection or not self.entries:
            return
        entry = self.entries[selection[0]]
        state = entry.get("state", {}) if isinstance(entry, dict) else {}
        lines = [
            f"Snapshot: {readable_time(str(entry.get('timestamp', '')))}",
            f"Event: {entry.get('event', 'changed')}",
            f"Created: {readable_time(str(state.get('created_at', '')))}",
            f"Updated: {readable_time(str(state.get('updated_at', '')))}",
            f"Color: {state.get('color', '')}",
            f"Pinned: {'Yes' if state.get('pinned') else 'No'}",
            f"Open: {'Yes' if state.get('visible') else 'No'}",
            f"Position: {state.get('geometry', '')}",
            "",
            "Title",
            str(state.get("title", "")),
            "",
            "Content",
            str(state.get("content", "")),
        ]
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(lines))
        self.details.configure(state="disabled")


class StickyNoteWindow:
    EDIT_SAVE_DELAY_MS = 850
    GEOMETRY_SAVE_DELAY_MS = 650

    def __init__(self, app: "StickyNotesApp", note: NoteData) -> None:
        self.app = app
        self.note = note
        self.window = tk.Toplevel(app.root)
        self.window.overrideredirect(True)
        if (app_icon := icon_path()):
            try:
                self.window.iconbitmap(str(app_icon))
            except tk.TclError:
                pass
        self.window.geometry(note.geometry)
        self.window.minsize(220, 150)
        self.window.attributes("-topmost", bool(note.pinned))
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        self.title_var = tk.StringVar(value=note.title)
        self.status_var = tk.StringVar(value="")
        self.stats_var = tk.StringVar(value="")
        self._edit_job: Optional[str] = None
        self._geometry_job: Optional[str] = None
        self._timer_job: Optional[str] = None
        self._visible_started_at: Optional[float] = time.monotonic() if note.visible else None
        self._drag_offset_x = 0
        self._drag_offset_y = 0
        self._resizing = False

        self._build_ui()
        self.apply_color(note.color)
        self.editor.insert("1.0", note.content)
        self.editor.edit_modified(False)
        self._update_stats()

        self.window.bind("<Configure>", self._on_configure)
        self.window.bind("<Control-s>", lambda _event: self.save_now())
        self.window.bind("<Control-S>", lambda _event: self.save_now())
        self.window.bind("<Escape>", lambda _event: self.close())
        self.editor.bind("<Control-BackSpace>", self._delete_previous_word)
        self.editor.bind("<Control-KeyPress-BackSpace>", self._delete_previous_word)

        if not note.visible:
            self.window.withdraw()
        else:
            self._schedule_timer()

    def _build_ui(self) -> None:
        self.top_bar = tk.Frame(self.window, height=30, bd=0, highlightthickness=0)
        self.top_bar.pack(fill="x")
        self.top_bar.pack_propagate(False)

        self.drag_button = IconButton(self.top_bar, "drag", lambda: None, "Drag", size=28)
        self.drag_button.pack(side="left", padx=(1, 0), pady=1)

        self.title_entry = tk.Entry(
            self.top_bar,
            textvariable=self.title_var,
            relief="flat",
            bd=0,
            font=("Segoe UI Semibold", 9),
        )
        self.title_entry.pack(side="left", fill="x", expand=True, padx=(1, 2), pady=5)
        self.title_entry.bind("<KeyRelease>", self._schedule_edit_save)

        self.color_button = IconButton(self.top_bar, "color", self.show_color_menu, "Change color", size=28)
        self.color_button.pack(side="left", pady=1)
        self.pin_button = IconButton(self.top_bar, "pin", self.toggle_pin, "Pin / unpin", size=28)
        self.pin_button.set_active(self.note.pinned)
        self.pin_button.pack(side="left", pady=1)
        self.trash_button = IconButton(self.top_bar, "trash", self.request_delete, "Delete", size=28)
        self.trash_button.pack(side="left", pady=1)
        self.close_button = IconButton(self.top_bar, "close", self.close, "Close", size=28)
        self.close_button.pack(side="left", pady=1)

        self.editor = tk.Text(
            self.window,
            width=1,
            height=1,
            wrap="word",
            undo=True,
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            font=("Segoe UI", 10),
            insertwidth=2,
        )
        self.editor.pack(fill="both", expand=True)
        self.editor.bind("<<Modified>>", self._on_editor_modified)

        self.footer = tk.Frame(self.window, height=20, bd=0, highlightthickness=0)
        self.footer.pack(fill="x")
        self.footer.pack_propagate(False)
        self.status_label = tk.Label(
            self.footer,
            textvariable=self.status_var,
            anchor="w",
            font=("Segoe UI", 7),
        )
        self.status_label.pack(side="right", padx=6)
        self.stats_label = tk.Label(
            self.footer,
            textvariable=self.stats_var,
            anchor="e",
            font=("Segoe UI", 7),
        )
        self.stats_label.pack(side="left", padx=6)

        self.resize_grip = tk.Canvas(
            self.window,
            width=18,
            height=18,
            bg=self.footer.cget("bg"),
            bd=0,
            highlightthickness=0,
            cursor="size_nw_se",
        )
        self.resize_grip.create_line(5, 14, 14, 5, fill=TEXT, width=1)
        self.resize_grip.create_line(8, 14, 14, 8, fill=TEXT, width=1)
        self.resize_grip.create_line(11, 14, 14, 11, fill=TEXT, width=1)
        self.resize_grip.place(relx=1.0, rely=1.0, x=-1, y=-1, anchor="se")
        windowing_system = self.window.tk.call("tk", "windowingsystem")
        resize_cursor = {
            "win32": "size_nw_se",
            "aqua": "resizebottomright",
            "x11": "bottom_right_corner",
        }.get(windowing_system, "size_nw_se")
        self.resize_grip.configure(cursor=resize_cursor)
        self.resize_grip.bind("<ButtonPress-1>", self._start_resize)

        for widget in (self.top_bar, self.drag_button, self.status_label):
            widget.bind("<ButtonPress-1>", self._start_drag, add="+")
            widget.bind("<B1-Motion>", self._drag, add="+")
            widget.bind("<ButtonRelease-1>", self._finish_drag, add="+")

        for widget in (
            self.window,
            self.top_bar,
            self.drag_button,
            self.title_entry,
            self.editor,
            self.footer,
            self.status_label,
            self.resize_grip,
            self.color_button,
            self.pin_button,
            self.trash_button,
            self.close_button,
        ):
            widget.bind("<Button-3>", self.show_context_menu, add="+")

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_offset_x = event.x_root - self.window.winfo_x()
        self._drag_offset_y = event.y_root - self.window.winfo_y()

    def _drag(self, event: tk.Event) -> None:
        x = event.x_root - self._drag_offset_x
        y = event.y_root - self._drag_offset_y
        x_text = f"+{x}" if x >= 0 else str(x)
        y_text = f"+{y}" if y >= 0 else str(y)
        self.window.geometry(f"{x_text}{y_text}")

    def _finish_drag(self, _event: tk.Event) -> None:
        self._commit_geometry("moved")

    def _start_resize(self, event: tk.Event) -> str:
        self._resizing = True
        self._resize_origin_x = event.x_root
        self._resize_origin_y = event.y_root
        self._resize_width = self.window.winfo_width()
        self._resize_height = self.window.winfo_height()
        self.window.bind("<B1-Motion>", self._resize)
        self.window.bind("<ButtonRelease-1>", self._finish_resize)
        return "break"

    def _resize(self, event: tk.Event) -> str:
        if not self._resizing:
            return "break"
        width = max(220, self._resize_width + event.x_root - self._resize_origin_x)
        height = max(150, self._resize_height + event.y_root - self._resize_origin_y)
        self.window.geometry(f"{width}x{height}")
        return "break"

    def _finish_resize(self, _event: tk.Event) -> str:
        self._resizing = False
        self.window.unbind("<B1-Motion>")
        self.window.unbind("<ButtonRelease-1>")
        self._commit_geometry("resized")
        return "break"

    def _on_configure(self, _event: tk.Event) -> None:
        if self._geometry_job:
            try:
                self.window.after_cancel(self._geometry_job)
            except tk.TclError:
                pass
        self._geometry_job = self.window.after(self.GEOMETRY_SAVE_DELAY_MS, self._commit_geometry)

    def _commit_geometry(self, event: str = "geometry") -> None:
        self._geometry_job = None
        if self.window.state() != "normal":
            return
        geometry = self.window.geometry()
        if geometry == self.note.geometry:
            return
        self.note.geometry = geometry
        self.note.updated_at = now_iso()
        self.app.commit_note(self.note, event, refresh_list=False)

    def _on_editor_modified(self, _event: tk.Event) -> None:
        if self.editor.edit_modified():
            self.editor.edit_modified(False)
            self._update_stats()
            self._schedule_edit_save()

    def _update_stats(self) -> None:
        content = self.editor.get("1.0", "end-1c")
        self.stats_var.set(
            f"{len(content)}  |  {content.count(chr(10)) + 1}  |  {self._format_duration()}"
        )

    def _format_duration(self) -> str:
        elapsed = self.note.visible_seconds
        if self._visible_started_at is not None:
            elapsed += max(0, int(time.monotonic() - self._visible_started_at))
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    def _schedule_timer(self) -> None:
        if self._timer_job:
            return
        self._timer_job = self.window.after(1000, self._update_timer)

    def _update_timer(self) -> None:
        self._timer_job = None
        if self._visible_started_at is not None:
            self._update_stats()
            self._schedule_timer()

    def _accumulate_visible_time(self) -> None:
        if self._visible_started_at is None:
            return
        self.note.visible_seconds += max(0, int(time.monotonic() - self._visible_started_at))
        self._visible_started_at = time.monotonic()

    def _delete_previous_word(self, event: tk.Event) -> str:
        widget = event.widget
        try:
            selection = widget.tag_ranges("sel")
        except tk.TclError:
            selection = ()

        try:
            if selection:
                widget.delete("sel.first", "sel.last")
                return "break"

            before_cursor = widget.get("1.0", "insert")
            delete_to = len(before_cursor)
            delete_from = delete_to

            while delete_from > 0 and before_cursor[delete_from - 1].isspace():
                delete_from -= 1
            while delete_from > 0 and not before_cursor[delete_from - 1].isspace():
                delete_from -= 1

            if delete_from < delete_to:
                widget.delete(f"1.0+{delete_from}c", "insert")
        except tk.TclError:
            pass
        return "break"

    def _schedule_edit_save(self, _event: Optional[tk.Event] = None) -> None:
        self.status_var.set("Saving...")
        if self._edit_job:
            try:
                self.window.after_cancel(self._edit_job)
            except tk.TclError:
                pass
        self._edit_job = self.window.after(self.EDIT_SAVE_DELAY_MS, self.save_now)

    def _sync_editor_state(self) -> tuple[bool, bool]:
        title = self.title_var.get().strip() or "Untitled"
        content = self.editor.get("1.0", "end-1c")
        title_changed = title != self.note.title
        content_changed = content != self.note.content
        self.note.title = title
        self.note.content = content
        if self.window.state() == "normal":
            self.note.geometry = self.window.geometry()
        return title_changed, content_changed

    def save_now(self) -> None:
        if self._edit_job:
            try:
                self.window.after_cancel(self._edit_job)
            except tk.TclError:
                pass
            self._edit_job = None
        title_changed, content_changed = self._sync_editor_state()
        if not title_changed and not content_changed:
            self.status_var.set("")
            return
        self.note.updated_at = now_iso()
        self.app.commit_note(self.note, "edited", refresh_list=title_changed)
        self.status_var.set("Saved")
        self.window.after(900, lambda: self.status_var.set(""))

    def apply_color(self, color_name: str) -> None:
        palette = COLORS[color_name]
        self.window.configure(bg=palette["body"])
        self.top_bar.configure(bg=palette["bar"])
        self.footer.configure(bg=palette["bar"])
        self.title_entry.configure(
            bg=palette["bar"], fg=palette["text"], insertbackground=palette["text"]
        )
        self.editor.configure(
            bg=palette["body"], fg=palette["text"], insertbackground=palette["text"]
        )
        self.status_label.configure(bg=palette["bar"], fg=palette["text"])
        self.stats_label.configure(bg=palette["bar"], fg=palette["text"])
        for button in (
            self.drag_button,
            self.color_button,
            self.pin_button,
            self.trash_button,
            self.close_button,
        ):
            button.set_palette(palette["bar"], palette["text"], palette["body"])
        self.resize_grip.configure(bg=palette["bar"])
        self.resize_grip.itemconfigure("all", fill=palette["text"])
        self.pin_button.set_active(self.note.pinned)

    def show_color_menu(self) -> None:
        x = self.color_button.winfo_rootx()
        y = self.color_button.winfo_rooty() + self.color_button.winfo_height()
        self.app.show_color_menu(self.note.id, x, y)

    def change_color(self, color_name: str) -> None:
        self._sync_editor_state()
        if color_name == self.note.color:
            return
        self.note.color = color_name
        self.note.updated_at = now_iso()
        self.apply_color(color_name)
        self.app.commit_note(self.note, "color changed", refresh_list=True)

    def toggle_pin(self) -> None:
        self._sync_editor_state()
        self.note.pinned = not self.note.pinned
        self.note.updated_at = now_iso()
        self.window.attributes("-topmost", self.note.pinned)
        self.pin_button.set_active(self.note.pinned)
        self.app.commit_note(self.note, "pinned" if self.note.pinned else "unpinned", refresh_list=True)

    def show(self, refresh_list: bool = True) -> None:
        self._sync_editor_state()
        if not self.note.visible:
            self.note.visible = True
            self._visible_started_at = time.monotonic()
            self.note.updated_at = now_iso()
            self.app.commit_note(self.note, "opened", refresh_list=refresh_list)
        self.note.geometry = self.window.geometry()
        self.window.deiconify()
        self.window.lift()
        self.window.attributes("-topmost", bool(self.note.pinned))
        self._update_stats()
        self._schedule_timer()
        self.editor.focus_set()

    def close(self, refresh_list: bool = True) -> None:
        self._sync_editor_state()
        if self.window.state() == "normal":
            self.note.geometry = self.window.geometry()
        if self.note.visible:
            self._accumulate_visible_time()
            self.note.visible = False
            self.note.updated_at = now_iso()
            self.app.commit_note(self.note, "closed", refresh_list=refresh_list)
        if self._timer_job:
            try:
                self.window.after_cancel(self._timer_job)
            except tk.TclError:
                pass
            self._timer_job = None
        self._update_stats()
        self.window.withdraw()

    def request_delete(self) -> None:
        self._sync_editor_state()
        self.app.request_delete(self.note.id, parent=self.window)

    def show_context_menu(self, event: tk.Event) -> str:
        self.app.show_note_context_menu(self.note.id, event.x_root, event.y_root)
        return "break"

    def destroy(self) -> None:
        for job in (self._edit_job, self._geometry_job, self._timer_job):
            if job:
                try:
                    self.window.after_cancel(job)
                except tk.TclError:
                    pass
        self.window.destroy()


class StickyNotesApp:
    STORE_SAVE_DELAY_MS = 300

    def __init__(self) -> None:
        load_custom_colors()
        self.root = tk.Tk()
        self.root.title(APP_NAME)
        if (app_icon := icon_path()):
            try:
                self.root.iconbitmap(str(app_icon))
            except tk.TclError:
                pass
        self.root.geometry("410x250")
        self.root.minsize(360, 190)
        self.root.configure(bg=WINDOW_BG)
        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)

        self.store = NoteStore()
        self.notes = self.store.load()
        self.windows: dict[str, StickyNoteWindow] = {}
        self._store_save_job: Optional[str] = None
        self._selected_id: Optional[str] = None
        self._list_ids: list[str] = []
        self._row_widgets: dict[str, dict[str, tk.Widget]] = {}
        self._history_windows: list[HistoryWindow] = []

        self.search_var = tk.StringVar()
        self.sort_var = tk.StringVar(value="Recent")
        self.search_var.trace_add("write", lambda *_args: self.refresh_list())
        self.sort_var.trace_add("write", lambda *_args: self.refresh_list())

        self._configure_style()
        self._build_manager_ui()

        for note in self.notes.values():
            self.store.ensure_history(note)
            self.windows[note.id] = StickyNoteWindow(self, note)

        if not self.notes:
            self.create_note()
        else:
            self.refresh_list()
            self.schedule_store_save()

        self.root.bind("<Control-n>", lambda _event: self.create_note())
        self.root.bind("<Control-N>", lambda _event: self.create_note())
        self.root.bind("<Control-f>", lambda _event: self.search_entry.focus_set())
        self.root.bind("<Return>", lambda _event: self.toggle_selected())
        self.root.bind("<Up>", lambda _event: self._move_selection(-1))
        self.root.bind("<Down>", lambda _event: self._move_selection(1))

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=ROW_BG,
            troughcolor=PANEL_BG,
            bordercolor=PANEL_BG,
            arrowcolor=MUTED,
            lightcolor=ROW_BG,
            darkcolor=ROW_BG,
            width=8,
        )
        style.map(
            "Dark.Vertical.TScrollbar",
            background=[("active", BORDER), ("pressed", ACCENT)],
        )

    def _build_manager_ui(self) -> None:
        tk.Frame(self.root, bg=ACCENT, height=2).pack(fill="x")
        container = tk.Frame(self.root, bg=WINDOW_BG)
        container.pack(fill="both", expand=True, padx=6, pady=6)

        toolbar = tk.Frame(container, bg=WINDOW_BG, height=28)
        toolbar.pack(fill="x", pady=(0, 6))
        toolbar.pack_propagate(False)

        new_button = IconButton(
            toolbar, "plus", self.create_note, "New note (Ctrl+N)", size=27,
            background=ACCENT, foreground="#FFFFFF", hover=ACCENT_HOVER, accent_fill=True,
        )
        new_button.pack(side="left")
        show_button = IconButton(toolbar, "show", self.show_all, "Show all", size=27)
        show_button.pack(side="left", padx=(4, 0))
        hide_button = IconButton(toolbar, "hide", self.hide_all, "Close all", size=27)
        hide_button.pack(side="left", padx=(4, 0))
        backup_button = IconButton(toolbar, "backup", self.backup_notes, "Backup", size=27)
        backup_button.pack(side="left", padx=(4, 4))
        data_button = tk.Button(
            toolbar,
            text="Data",
            command=self.open_data_folder,
            bg=ROW_BG,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 8),
            padx=6,
            pady=1,
        )
        ToolTip(data_button, "Open the folder with the post-it data")
        data_button.pack(side="left", padx=(0, 4))
        program_button = tk.Button(
            toolbar,
            text="Program",
            command=self.open_program_folder,
            bg=ROW_BG,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 8),
            padx=6,
            pady=1,
        )
        ToolTip(program_button, "Open the folder with the program files")
        program_button.pack(side="left", padx=(0, 6))

        sort_button = tk.Menubutton(
            toolbar,
            text="Sort",
            bg=ROW_BG,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 8),
            padx=6,
            pady=1,
        )
        sort_menu = tk.Menu(sort_button, tearoff=False)
        for option in ("Recent", "Color", "Title"):
            sort_menu.add_radiobutton(
                label=option,
                variable=self.sort_var,
                value=option,
            )
        sort_button.configure(menu=sort_menu)
        ToolTip(sort_button, "Order notes")
        sort_button.pack(side="left", padx=(0, 4))

        search_box = tk.Frame(toolbar, bg=ROW_BG, highlightbackground=BORDER, highlightthickness=1)
        search_box.pack(side="left", fill="both", expand=True)
        search_icon = IconButton(
            search_box, "search", lambda: self.search_entry.focus_set(), "Search", size=25,
            background=ROW_BG, foreground=ACCENT, hover=ROW_BG,
        )
        search_icon.pack(side="left")
        self.search_entry = tk.Entry(
            search_box,
            textvariable=self.search_var,
            bg=ROW_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            bd=0,
            font=("Segoe UI", 9),
        )
        self.search_entry.pack(side="left", fill="both", expand=True, padx=(0, 5), pady=2)

        list_border = tk.Frame(container, bg=ACCENT, padx=1, pady=1)
        list_border.pack(fill="both", expand=True)
        list_frame = tk.Frame(list_border, bg=PANEL_BG)
        list_frame.pack(fill="both", expand=True)

        self.list_canvas = tk.Canvas(
            list_frame,
            bg=PANEL_BG,
            bd=0,
            highlightthickness=0,
            takefocus=True,
        )
        scrollbar = ttk.Scrollbar(
            list_frame,
            orient="vertical",
            command=self.list_canvas.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.list_canvas.configure(yscrollcommand=scrollbar.set)
        self.list_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.list_inner = tk.Frame(self.list_canvas, bg=PANEL_BG)
        self._list_window_id = self.list_canvas.create_window(
            (0, 0), window=self.list_inner, anchor="nw"
        )
        self.list_inner.bind("<Configure>", self._update_scroll_region)
        self.list_canvas.bind("<Configure>", self._resize_list_inner)
        self.list_canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.list_canvas.bind("<Button-4>", self._on_mousewheel)
        self.list_canvas.bind("<Button-5>", self._on_mousewheel)

    def _update_scroll_region(self, _event: Optional[tk.Event] = None) -> None:
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))

    def _resize_list_inner(self, event: tk.Event) -> None:
        self.list_canvas.itemconfigure(self._list_window_id, width=event.width)

    def _open_path(self, path: Path, title: str) -> None:
        try:
            open_folder(path)
        except OSError as error:
            messagebox.showerror(title, str(error), parent=self.root)

    def _on_mousewheel(self, event: tk.Event) -> str:
        if getattr(event, "delta", 0):
            steps = int(-event.delta / 120)
        elif getattr(event, "num", None) == 4:
            steps = -1
        else:
            steps = 1
        self.list_canvas.yview_scroll(steps, "units")
        return "break"

    def _bind_row_events(self, widget: tk.Widget, note_id: str) -> None:
        widget.bind("<Button-1>", lambda _event, item=note_id: self.select_note(item))
        widget.bind("<Double-Button-1>", lambda _event, item=note_id: self.toggle_note(item))
        widget.bind(
            "<Button-3>",
            lambda event, item=note_id: self._row_context_menu(event, item),
        )
        widget.bind("<MouseWheel>", self._on_mousewheel)
        widget.bind("<Button-4>", self._on_mousewheel)
        widget.bind("<Button-5>", self._on_mousewheel)

    def _row_context_menu(self, event: tk.Event, note_id: str) -> str:
        self.select_note(note_id)
        self.show_note_context_menu(note_id, event.x_root, event.y_root)
        return "break"

    def _create_note_row(self, note: NoteData) -> None:
        selected = note.id == self._selected_id
        background = ROW_SELECTED_BG if selected else (ROW_OPEN_BG if note.visible else ROW_BG)
        row = tk.Frame(
            self.list_inner,
            bg=background,
            height=28,
            cursor="hand2",
            highlightthickness=0,
        )
        row.pack(fill="x", padx=2, pady=(2, 0))
        row.pack_propagate(False)

        selection_bar = tk.Frame(row, width=2, bg=ACCENT if selected else background)
        selection_bar.pack(side="left", fill="y")

        indicator = tk.Canvas(
            row,
            width=18,
            height=28,
            bg=background,
            bd=0,
            highlightthickness=0,
        )
        indicator.create_oval(6, 10, 12, 16, fill=COLORS[note.color]["bar"], outline="")
        indicator.pack(side="left")

        title = tk.Label(
            row,
            text=note.title,
            anchor="w",
            bg=background,
            fg=TEXT,
            font=("Segoe UI", 9, "bold" if note.pinned else "normal"),
        )
        title.pack(side="left", fill="both", expand=True, padx=(0, 6))

        self._row_widgets[note.id] = {
            "row": row,
            "selection": selection_bar,
            "indicator": indicator,
            "title": title,
        }
        for widget in (row, selection_bar, indicator, title):
            self._bind_row_events(widget, note.id)

    def _set_row_appearance(self, note_id: str, selected: bool) -> None:
        widgets = self._row_widgets.get(note_id)
        note = self.notes.get(note_id)
        if not widgets or not note:
            return
        background = ROW_SELECTED_BG if selected else (ROW_OPEN_BG if note.visible else ROW_BG)
        widgets["row"].configure(bg=background)
        widgets["title"].configure(bg=background)
        widgets["indicator"].configure(bg=background)
        widgets["selection"].configure(bg=ACCENT if selected else background)

    def select_note(self, note_id: str) -> None:
        previous = self._selected_id
        self._selected_id = note_id
        if previous:
            self._set_row_appearance(previous, False)
        self._set_row_appearance(note_id, True)
        self.list_canvas.focus_set()

    def _move_selection(self, direction: int) -> str:
        if not self._list_ids:
            return "break"
        try:
            index = self._list_ids.index(self._selected_id) if self._selected_id else -1
        except ValueError:
            index = -1
        index = max(0, min(len(self._list_ids) - 1, index + direction))
        note_id = self._list_ids[index]
        self.select_note(note_id)
        self.list_canvas.yview_moveto(max(0.0, index / max(1, len(self._list_ids))))
        return "break"

    def create_note(self) -> None:
        offset = len(self.notes) % 8
        timestamp = now_iso()
        note = NoteData(
            id=str(uuid4()),
            geometry=f"300x220+{120 + offset * 22}+{120 + offset * 22}",
            created_at=timestamp,
            updated_at=timestamp,
        )
        self.notes[note.id] = note
        self.store.ensure_history(note)
        self.windows[note.id] = StickyNoteWindow(self, note)
        self._selected_id = note.id
        self.commit_note(note, "created", refresh_list=True, force_history=False)
        self.windows[note.id].show()
        self.windows[note.id].title_entry.selection_range(0, "end")
        self.windows[note.id].title_entry.focus_set()

    def request_delete(self, note_id: str, parent: Optional[tk.Misc] = None) -> None:
        note = self.notes.get(note_id)
        if not note:
            return
        if messagebox.askyesno(
            "Delete note",
            f'Delete "{note.title}" and its history permanently?',
            parent=parent or self.root,
        ):
            self.delete_note(note_id)

    def delete_note(self, note_id: str) -> None:
        window = self.windows.pop(note_id, None)
        if window:
            window.destroy()
        self.notes.pop(note_id, None)
        self.store.delete_history(note_id)
        if self._selected_id == note_id:
            self._selected_id = None
        self.save_store()
        self.refresh_list()

    def _filtered_ids(self) -> list[str]:
        query = self.search_var.get().strip().casefold()
        notes = list(self.notes.values())
        if self.sort_var.get() == "Color":
            notes.sort(key=lambda note: (note.color.casefold(), note.title.casefold()))
        elif self.sort_var.get() == "Title":
            notes.sort(key=lambda note: note.title.casefold())
        else:
            notes.sort(key=lambda note: note.updated_at or "", reverse=True)
        notes.sort(key=lambda note: note.pinned, reverse=True)
        notes.sort(key=lambda note: note.visible, reverse=True)
        if not query:
            return [note.id for note in notes]
        return [
            note.id
            for note in notes
            if query in note.title.casefold() or query in note.content.casefold()
        ]

    def refresh_list(self) -> None:
        for child in self.list_inner.winfo_children():
            child.destroy()
        self._row_widgets.clear()
        self._list_ids = self._filtered_ids()

        if self._selected_id not in self._list_ids:
            self._selected_id = self._list_ids[0] if self._list_ids else None

        if not self._list_ids:
            empty = tk.Label(
                self.list_inner,
                text="No notes",
                bg=PANEL_BG,
                fg=MUTED,
                font=("Segoe UI", 8),
                pady=18,
            )
            empty.pack(fill="x")
            return

        for note_id in self._list_ids:
            self._create_note_row(self.notes[note_id])
        self.list_inner.update_idletasks()
        self._update_scroll_region()

    def get_selected_id(self) -> Optional[str]:
        return self._selected_id if self._selected_id in self._list_ids else None

    def toggle_note(self, note_id: str) -> None:
        self.select_note(note_id)
        if self.notes[note_id].visible:
            self.windows[note_id].close()
        else:
            self.windows[note_id].show()

    def toggle_selected(self) -> None:
        note_id = self.get_selected_id()
        if note_id:
            self.toggle_note(note_id)

    def show_all(self) -> None:
        for window in self.windows.values():
            window.show(refresh_list=False)
        self.refresh_list()

    def hide_all(self) -> None:
        for window in self.windows.values():
            window.close(refresh_list=False)
        self.refresh_list()

    def toggle_pin(self, note_id: str) -> None:
        window = self.windows.get(note_id)
        if window:
            window.toggle_pin()

    def change_color(self, note_id: str, color_name: str) -> None:
        window = self.windows.get(note_id)
        if window:
            window.change_color(color_name)

    def add_color(self) -> None:
        name = simpledialog.askstring("New color", "Tag name:", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name or name in COLORS:
            messagebox.showwarning("New color", "That tag already exists or is empty.", parent=self.root)
            return
        chosen = colorchooser.askcolor(title="Choose tag color", parent=self.root)[1]
        if not chosen:
            return
        # A light body and a darker bar keep custom tags readable in the note.
        red, green, blue = tuple(int(chosen[i : i + 2], 16) for i in (1, 3, 5))
        body = "#%02X%02X%02X" % (min(255, red + (255 - red) * 3 // 5), min(255, green + (255 - green) * 3 // 5), min(255, blue + (255 - blue) * 3 // 5))
        luminance = (red * 299 + green * 587 + blue * 114) / 1000
        text = "#202020" if luminance > 150 else "#FFFFFF"
        COLORS[name] = {"body": body, "bar": chosen.upper(), "text": text}
        save_custom_colors()
        self.refresh_list()

    def show_color_menu(self, note_id: str, x: int, y: int) -> None:
        menu = tk.Menu(self.root, tearoff=False)
        for color_name in COLORS:
            menu.add_command(
                label=color_name,
                command=lambda selected=color_name: self.change_color(note_id, selected),
            )
        menu.add_separator()
        menu.add_command(label="Add new color...", command=self.add_color)
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def open_data_folder(self) -> None:
        self._open_path(APP_DIR, "Open data folder")

    def open_program_folder(self) -> None:
        self._open_path(program_dir(), "Open program folder")

    def show_note_context_menu(self, note_id: str, x: int, y: int) -> None:
        note = self.notes.get(note_id)
        if not note:
            return
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(
            label="Close" if note.visible else "Open",
            command=lambda: self.toggle_note(note_id),
        )
        menu.add_command(label="Delete", command=lambda: self.request_delete(note_id))
        menu.add_separator()
        menu.add_command(
            label="Unpin" if note.pinned else "Pin",
            command=lambda: self.toggle_pin(note_id),
        )
        color_menu = tk.Menu(menu, tearoff=False)
        for color_name in COLORS:
            color_menu.add_command(
                label=color_name,
                command=lambda selected=color_name: self.change_color(note_id, selected),
            )
        color_menu.add_separator()
        color_menu.add_command(label="Add new color...", command=self.add_color)
        menu.add_cascade(label="Change color", menu=color_menu)
        menu.add_command(label="View history", command=lambda: self.open_history(note_id))
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def open_history(self, note_id: str) -> None:
        note = self.notes.get(note_id)
        if not note:
            return
        window = HistoryWindow(self, note)
        self._history_windows.append(window)
        window.window.bind(
            "<Destroy>",
            lambda _event, item=window: self._remove_history_window(item),
        )

    def _remove_history_window(self, window: HistoryWindow) -> None:
        if window in self._history_windows:
            self._history_windows.remove(window)

    def commit_note(
        self,
        note: NoteData,
        event: str,
        refresh_list: bool,
        force_history: bool = True,
    ) -> None:
        try:
            if force_history:
                self.store.record_history(note, event)
        except OSError as error:
            messagebox.showerror("History error", str(error), parent=self.root)
        self.schedule_store_save()
        if refresh_list:
            self.refresh_list()

    def schedule_store_save(self) -> None:
        if self._store_save_job:
            try:
                self.root.after_cancel(self._store_save_job)
            except tk.TclError:
                pass
        self._store_save_job = self.root.after(self.STORE_SAVE_DELAY_MS, self.save_store)

    def save_store(self) -> None:
        if self._store_save_job:
            try:
                self.root.after_cancel(self._store_save_job)
            except tk.TclError:
                pass
            self._store_save_job = None
        try:
            self.store.save(self.notes)
        except OSError as error:
            messagebox.showerror("Save error", str(error), parent=self.root)

    def backup_notes(self) -> None:
        self.save_store()
        try:
            generated = self.store.backup()
            chosen = filedialog.asksaveasfilename(
                parent=self.root,
                title="Save backup",
                defaultextension=".json",
                initialfile=generated.name,
                filetypes=[("JSON file", "*.json"), ("All files", "*.*")],
            )
            if chosen:
                shutil.copy2(generated, chosen)
        except OSError as error:
            messagebox.showerror("Backup error", str(error), parent=self.root)

    def exit_app(self) -> None:
        for window in list(self.windows.values()):
            try:
                title_changed, content_changed = window._sync_editor_state()
                window._accumulate_visible_time()
                if window.window.state() == "normal":
                    window.note.geometry = window.window.geometry()
                if title_changed or content_changed:
                    window.note.updated_at = now_iso()
                self.store.record_history(window.note, "application closed")
            except (tk.TclError, OSError):
                pass
        self.save_store()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    StickyNotesApp().run()
