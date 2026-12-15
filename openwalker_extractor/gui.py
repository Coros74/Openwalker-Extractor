"""Small desktop frontend. All ROM extraction remains in the shared Python core."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from zipfile import ZipFile
from tkinter import filedialog, messagebox, ttk

from .hgss import extract
from .zip_pack import extract_zip
from .ui_theme import extract_firmware


def available_output(parent: Path, *, zip_output: bool = True) -> Path:
    """Choose a new child of the selected existing folder, never overwrite a pack."""
    parent = parent.expanduser().resolve()
    if not parent.is_dir():
        raise ValueError("Select an existing destination folder.")
    for i in range(1, 10001):
        name = "OpenWalker-sprites" if i == 1 else f"OpenWalker-sprites-{i}"
        candidate = parent / (name + ".zip" if zip_output else name)
        # exists() is false for a dangling symlink; don't use one either.
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
    raise ValueError("No available output folder name. Choose another destination.")


class ExtractorApp:
    def __init__(self, root, *, rom_dialog=None, destination_dialog=None, renderer_dialog=None, dialogs=True):
        self.root = root
        self.rom_dialog = rom_dialog or self._choose_rom_dialog
        self.destination_dialog = destination_dialog or self._destination_dialog
        self.dialogs = dialogs
        self.renderer_dialog=renderer_dialog or self._renderer_dialog
        self.events = queue.Queue()
        self.rom = None
        self.last_output = None
        self.busy = False
        self.error = None
        self.result = None
        root.title("OpenWalker Extractor")
        root.minsize(480, 380)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        panel = ttk.Frame(root, padding=(18, 16))
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text="OpenWalker Extractor", font=("TkDefaultFont", 17, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(panel, text="Extract a portable sprite pack from HGSS or resident assets from local walker firmware.",
                  wraplength=460, justify="left").grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 16))
        ttk.Label(panel, text="Nintendo DS ROM (.nds) or verified firmware (.bin)").grid(row=2, column=0, columnspan=2, sticky="w")
        self.rom_text = tk.StringVar(value="No ROM selected")
        self.path_entry = ttk.Entry(panel, textvariable=self.rom_text, state="readonly")
        self.path_entry.grid(row=3, column=0, sticky="ew", pady=(4, 12))
        self.browse = ttk.Button(panel, text="Browse…", command=self.choose_rom)
        self.browse.grid(row=3, column=1, sticky="e", padx=(8, 0), pady=(4, 12))
        self.box_icons=tk.BooleanVar(value=True)
        self.box_check=ttk.Checkbutton(panel,text="Include full-color PC box icons",variable=self.box_icons)
        self.box_check.grid(row=4,column=0,columnspan=2,sticky="w",pady=(0,8))
        self.music_renderer=None
        self.music_enabled=tk.BooleanVar(value=False)
        self.music_check=ttk.Checkbutton(panel,text="Include original menu music (choose DualRip-cli)",variable=self.music_enabled,
                                         command=self.choose_music_renderer)
        self.music_check.grid(row=5,column=0,columnspan=2,sticky="w",pady=(0,8))
        self.ui_icons=tk.BooleanVar(value=False)
        self.ui_check=ttk.Checkbutton(panel,text="Include original walker UI icons (US HGSS)",variable=self.ui_icons)
        self.ui_check.grid(row=6,column=0,columnspan=2,sticky="w",pady=(0,8))
        self.loose_output=tk.BooleanVar(value=False)
        self.loose_check=ttk.Checkbutton(panel,text="Save a loose folder instead of ZIP",variable=self.loose_output)
        self.loose_check.grid(row=7,column=0,columnspan=2,sticky="w",pady=(0,8))
        self.start = ttk.Button(panel, text="Extract", command=self.choose_destination, state="disabled")
        self.start.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        self.progress = ttk.Progressbar(panel, mode="determinate", maximum=100, value=0)
        self.progress.grid(row=9, column=0, columnspan=2, sticky="ew")
        self.status = tk.StringVar(value="Select a ROM to begin.")
        self.status_label = ttk.Label(panel, textvariable=self.status, wraplength=460, justify="left")
        self.status_label.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 8))
        self.open_folder = ttk.Button(panel, text="Open output folder", command=self.open_result, state="disabled")
        self.open_folder.grid(row=11, column=0, columnspan=2, sticky="w")
        self.offline_note = ttk.Label(panel, text="Offline • your ROM is never modified", foreground="#606060")
        self.offline_note.grid(row=12, column=0, columnspan=2, sticky="w", pady=(12, 0))
        self.panel = panel
        panel.bind("<Configure>", self._fit_layout)
        self.status.trace_add("write", lambda *_: root.after_idle(self._fit_minimum))
        root.after_idle(self._fit_minimum)
        self.root.after(60, self.poll)

    def _fit_layout(self, event):
        wrap = max(200, event.width - 36)
        if int(self.status_label.cget("wraplength")) != wrap:
            self.status_label.configure(wraplength=wrap)
        self.root.after_idle(self._fit_minimum)

    def _fit_minimum(self):
        # The success message contains a potentially long output path. Keep the
        # result button and offline reassurance visible even at minimum size.
        self.root.update_idletasks()
        size = (480, max(380, self.panel.winfo_reqheight()))
        if self.root.minsize() != size:
            self.root.minsize(*size)

    def _choose_rom_dialog(self):
        return filedialog.askopenfilename(parent=self.root, title="Select a HeartGold or SoulSilver ROM",
                                           filetypes=[("HGSS ROM / walker firmware", "*.nds *.bin"), ("All files", "*")])

    def choose_music_renderer(self):
        if not self.music_enabled.get():
            self.music_renderer=None
            return
        chosen=self.renderer_dialog()
        if not chosen or not Path(chosen).is_file():
            self.music_enabled.set(False)
            self.music_renderer=None
            return
        self.music_renderer=Path(chosen).resolve()

    def _renderer_dialog(self):
        return filedialog.askopenfilename(parent=self.root,title="Choose your installed DualRip-cli executable",
                                         filetypes=[("DualRip CLI","DualRip-cli*"),("All files","*")])

    def _destination_dialog(self):
        return filedialog.askdirectory(parent=self.root, title="Choose where to save the sprite pack",
                                       initialdir=str(self.rom.parent), mustexist=True)

    def choose_rom(self):
        if self.busy:
            return
        selection = self.rom_dialog()
        if not selection:
            return
        rom = Path(selection)
        if not rom.is_file():
            self.show_error("The selected ROM file does not exist.")
            return
        self.rom = rom.resolve()
        self.rom_text.set(str(self.rom))
        self.error = None
        self.last_output = None
        self.result = None
        self.open_folder.configure(state="disabled")
        self.status.set("Ready to extract. Click Extract to choose a destination.")
        self.start.configure(state="normal")
        self.progress.configure(mode="determinate", value=0)
        self.path_entry.xview_moveto(1)

    def choose_destination(self):
        if self.busy or self.rom is None:
            return
        folder = self.destination_dialog()
        if not folder:
            return
        try:
            output = available_output(Path(folder), zip_output=not self.loose_output.get() and self.rom.suffix.lower()!=".bin")
        except (ValueError, OSError) as exc:
            self.show_error(str(exc))
            return
        self.busy = True
        self.error = None
        self.result = None
        self.start.configure(state="disabled")
        self.browse.configure(state="disabled")
        self.box_check.configure(state="disabled")
        self.music_check.configure(state="disabled")
        self.ui_check.configure(state="disabled")
        self.loose_check.configure(state="disabled")
        self.open_folder.configure(state="disabled")
        self.status.set("Reading the ROM…")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        # The worker never touches Tk. Main-loop polling keeps the UI responsive.
        worker = threading.Thread(target=self._worker, args=(self.rom, output, self.box_icons.get(), self.music_renderer if self.music_enabled.get() else None, self.ui_icons.get()), daemon=False)
        worker.start()

    def _worker(self, rom, output, box_icons, music_renderer, ui_icons):
        try:
            if rom.suffix.lower()==".bin":
                result=extract_firmware(rom,output)
            else:
                def extract_folder(folder):
                    return extract(rom, folder, box_icons=box_icons, music_renderer=music_renderer, ui_icons=ui_icons, progress=lambda *p: self.events.put(("progress", *p)))
                result=extract_zip(output,extract_folder) if output.suffix.lower()==".zip" else extract_folder(output)
        except Exception as exc:
            self.events.put(("error", str(exc) or type(exc).__name__))
        else:
            self.events.put(("done", output, result))

    def poll(self):
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind, *values = event
            if kind == "progress":
                phase, done, total = values
                self.status.set(phase + "…")
                if total:
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=total, value=done)
            elif kind == "error":
                self.finish()
                self.progress.configure(mode="determinate", maximum=100, value=0)
                self.show_error(values[0])
            elif kind == "done":
                self.last_output, self.result = values
                self.finish()
                self.progress.configure(mode="determinate", maximum=100, value=100)
                if "firmware_graphics" in self.result:
                    self.status.set(f"Complete! {self.result['firmware_graphics']} resident graphics, font and timer metadata saved to:\n{self.last_output}")
                else:
                    self.status.set(f"Complete! {self.result['species']} species and "
                                    f"{self.result['route_backgrounds']} route backgrounds, {self.result['box_icons']} box icons"
                                    + (f", {self.result['ui_icons']} UI icons" if "ui_icons" in self.result else "")
                                    + (" and menu music" if "menu_music" in self.result else "")
                                    + f" saved to:\n{self.last_output}")
                self.open_folder.configure(state="normal")
        self.root.after(60, self.poll)

    def finish(self):
        self.busy = False
        self.progress.stop()
        self.browse.configure(state="normal")
        self.box_check.configure(state="normal")
        self.music_check.configure(state="normal")
        self.ui_check.configure(state="normal")
        self.loose_check.configure(state="normal")
        self.start.configure(state="normal" if self.rom is not None else "disabled")
        self.open_folder.configure(state="normal" if self.last_output else "disabled")

    def show_error(self, message):
        self.error = message
        self.status.set("Extraction failed: " + message)
        if self.dialogs:
            messagebox.showerror("OpenWalker Extractor", message, parent=self.root)

    def open_result(self):
        if self.busy or self.last_output is None:
            return
        try:
            target=self.last_output.parent if self.last_output.is_file() else self.last_output
            if os.name == "nt":
                os.startfile(str(target))
            else:
                env = os.environ.copy()
                if getattr(sys, "frozen", False):
                    original = env.pop("LD_LIBRARY_PATH_ORIG", None)
                    if original is None:
                        env.pop("LD_LIBRARY_PATH", None)
                    else:
                        env["LD_LIBRARY_PATH"] = original
                if env.pop("OPENWALKER_APPIMAGE", None):
                    appdir = env.pop("APPDIR", "")
                    # xdg-open launches host software. Do not pass the bundled
                    # libc, loader, Python or Tcl paths into those processes.
                    for key in list(env):
                        if key in ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT",
                                   "PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY",
                                   "FONTCONFIG_PATH", "FONTCONFIG_FILE", "APPIMAGE") or key.startswith(
                                       ("SHARUN_", "ANYLINUX_", "CROSS_LIBC_")):
                            env.pop(key, None)
                    if appdir:
                        env["PATH"] = os.pathsep.join(
                            path for path in env.get("PATH", "").split(os.pathsep)
                            if path != appdir and not path.startswith(appdir.rstrip("/") + "/"))
                subprocess.Popen(["xdg-open", str(target)], start_new_session=True, env=env)
        except OSError as exc:
            self.show_error(f"Could not open the folder: {exc}")

    def close(self):
        if self.busy:
            if self.dialogs:
                messagebox.showinfo("Extraction in progress", "Please wait for extraction to finish.",
                                    parent=self.root)
        else:
            self.root.destroy()


def smoke(rom, destination, renderer=None):
    """CI-only: run the actual Browse/Extract callbacks and window event loop."""
    root = tk.Tk()
    root.withdraw()
    app = ExtractorApp(root, rom_dialog=lambda: rom, destination_dialog=lambda: destination,
                       renderer_dialog=lambda: renderer, dialogs=False)
    result = [1]
    app.browse.invoke()
    if renderer:app.music_check.invoke()
    app.ui_check.invoke()
    app.start.invoke()

    def check():
        if app.busy:
            root.after(60, check)
            return
        names=set()
        if app.last_output and app.last_output.is_file():
            with ZipFile(app.last_output) as archive:
                names=set(archive.namelist())
        # Reproduce the completed extraction layout in the actual packaged Tk
        # application, including the minimum-sized window. These two widgets
        # used to occupy the exact same grid cell.
        root.deiconify()
        root.geometry("480x380")
        root.update()
        app._fit_minimum()
        root.update()
        layout_ok = (
            int(app.open_folder.grid_info()["row"]) < int(app.offline_note.grid_info()["row"])
            and app.open_folder.winfo_ismapped() and app.offline_note.winfo_ismapped()
            and app.open_folder.winfo_y() + app.open_folder.winfo_height() <= app.offline_note.winfo_y()
            and app.offline_note.winfo_y() + app.offline_note.winfo_height() <= app.panel.winfo_height()
        )
        if (layout_ok and app.result is not None and app.error is None and app.last_output is not None
                and "manifest.json" in names
                and app.result["species"] == 493 and app.result["route_backgrounds"] == 8
                and app.result["box_icons"] == 536
                and app.result.get("ui_icons",0)>0 and "walker.theme.json" in names
                and "box/008-0.rgba" in names
                and (not renderer or ("menu_music" in app.result and "music/pokewalker-menu.wav" in names))
                and app.open_folder.instate(["!disabled"])):
            result[0] = 0
        # A file-based diagnostic works for Windows windowed executables
        # where PyInstaller deliberately removes stdout/stderr.
        report = {"ok": result[0] == 0, "error": app.error,
                  "result": app.result,
                  "output_exists": "manifest.json" in names,
                  "open_enabled": app.open_folder.instate(["!disabled"]),
                  "layout_ok": layout_ok,
                  "status": app.status.get()}
        Path(destination, ".openwalker-smoke-result.json").write_text(
            json.dumps(report), encoding="utf-8")
        root.destroy()

    root.after(80, check)
    root.mainloop()
    return result[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description="OpenWalker Extractor desktop application")
    parser.add_argument("--smoke-test", nargs=2, metavar=("ROM", "DESTINATION"), help=argparse.SUPPRESS)
    parser.add_argument("--smoke-test-music",nargs=3,metavar=("ROM","DESTINATION","RENDERER"),help=argparse.SUPPRESS)
    # PyInstaller GUI-mode does not provide stdout/stderr on Windows, so normal
    # invocation has no command-line output; errors during extraction are dialogs.
    args = parser.parse_args(argv)
    if args.smoke_test_music:
        return smoke(*args.smoke_test_music)
    if args.smoke_test:
        return smoke(*args.smoke_test)
    root = tk.Tk()
    ExtractorApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
