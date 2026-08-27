HAFTNOTIZ
===============

Open the app
------------
Double-click Haftnotiz.exe. The executable is standalone and uses the included
application icon in the taskbar. open_haftnotiz.bat remains available as a
Python fallback.
You can create your own desktop shortcut to that BAT file.

Main window
-----------
The main window is intentionally small and lightweight.
The top buttons contain icons only:
- Plus: create a note
- Eye: show all notes
- Crossed eye: close all notes
- Download tray: save a JSON backup
- Magnifying glass: search
- Sort: order notes by recent activity, color tag, or title

Notes that are currently open appear first in the list.
A small colored dot shows each note's color.
Pinned note titles are bold.
Double-click a note in the list to open or close it.

Sticky-note controls
--------------------
- Dotted handle: drag
- Colored circle: change color
- Pin: pin or unpin
- Trash can: permanently delete
- X: close without deleting
- Bottom-right grip: resize

The footer of every note shows the live character count (including spaces)
and line count, plus the accumulated time that the note has been visible.
The thin footer is always shown, including on small notes. Use the colored
circle or the right-click menu to choose a tag. "Add new color..." creates a
custom color tag that is saved for future sessions.

Right-click menu
----------------
Right-click a note in the list or on the sticky note itself to:
- Open or close
- Delete
- Pin or unpin
- Change color
- View history

Storage and performance
-----------------------
The app uses only Python's built-in Tkinter library. It has no external
packages, background services, polling loops, or internet access.
Edits are saved after a short pause instead of on every keystroke.
The note list is only rebuilt when a visible list property changes.
History is loaded only when you request it.

Current notes:
    %APPDATA%\PostItsPC\postits.json

Custom color tags:
    %APPDATA%\PostItsPC\colors.json

Per-note history:
    %APPDATA%\PostItsPC\history\<note-id>.jsonl

Each history line contains a timestamp and a compact snapshot. Identical
snapshots are not written twice. The history viewer keeps memory use bounded
by showing the first snapshot and up to the latest 999 snapshots.

Existing notes from previous versions are migrated automatically.
