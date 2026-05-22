#!/usr/bin/env python3
"""
Sticker Maker - Creates print-then-cut PNGs for Cricut Design Space.

Takes a logo/image, removes the background, builds a smooth rounded
"sticker bubble" silhouette around the visible artwork, and exports
a single transparent PNG where the transparency boundary defines
the Cricut cut path.

Requires: pip install pillow opencv-python numpy
"""

import argparse
import json
import logging
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageTk

log = logging.getLogger("sticker_maker")


class StickerMaker:
    """Main application class for the Sticker Maker GUI."""

    # Hard-coded fallback defaults
    BUILTIN_DEFAULTS = {
        "tolerance": 30.0,
        "border": 40.0,
        "merge": 30.0,
        "smooth": 25.0,
        "round": 15.0,
        "min_hole": 500.0,
        "pipeline": "Hull + Fillet",
    }

    # Available pipeline strategies (display name → method name)
    PIPELINES = {
        "Hull + Fillet": "_pipeline_hull_fillet",
        "Hull + Blur": "_pipeline_hull_blur",
        "Classic": "_pipeline_classic",
        "Morph + Fillet": "_pipeline_morph_fillet",
        "Convex Wrap": "_pipeline_convex_wrap",
        "Tight Outline": "_pipeline_tight_outline",
        "Edge Detect": "_pipeline_edge_detect",
    }

    # Path for optional user defaults file (next to the script)
    DEFAULTS_PATH = Path(__file__).parent / "sticker_defaults.json"

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Sticker Maker - Cricut Print-Then-Cut")
        self.root.geometry("1100x820")
        self.root.minsize(900, 700)

        self.source_image: Optional[np.ndarray] = None  # BGR, original
        self.source_alpha: Optional[np.ndarray] = None   # original alpha if present
        self.source_path: Optional[Path] = None
        self.result_image: Optional[Image.Image] = None  # final PIL RGBA

        # Preview zoom/pan state
        self._zoom = 0.0       # 0.0 = auto-fit, >0 = explicit zoom level
        self._pan_x = 0        # pan offset in image pixels
        self._pan_y = 0
        self._drag_start = None  # (x, y) for drag panning

        # Load defaults: built-in, then overlay user defaults file if present
        defaults = self._load_defaults()

        # --- Slider variables ---
        self.var_tolerance = tk.DoubleVar(value=defaults["tolerance"])
        self.var_border = tk.DoubleVar(value=defaults["border"])
        self.var_merge = tk.DoubleVar(value=defaults["merge"])
        self.var_smooth = tk.DoubleVar(value=defaults["smooth"])
        self.var_round = tk.DoubleVar(value=defaults["round"])
        self.var_min_hole = tk.DoubleVar(value=defaults["min_hole"])
        self.var_pipeline = tk.StringVar(value=defaults.get("pipeline", "Hull + Fillet"))

        # Map setting keys to their tk vars for load/save
        self._settings_map = {
            "tolerance": self.var_tolerance,
            "border": self.var_border,
            "merge": self.var_merge,
            "smooth": self.var_smooth,
            "round": self.var_round,
            "min_hole": self.var_min_hole,
        }

        self._build_gui()

    # ------------------------------------------------------------------ #
    #  GUI layout
    # ------------------------------------------------------------------ #
    def _build_gui(self):
        # Menu bar
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open Image...", accelerator="Ctrl+O",
                              command=self._open_file)
        file_menu.add_command(label="Export PNG...", accelerator="Ctrl+E",
                              command=self._export)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", accelerator="Ctrl+X",
                              command=self.root.quit)
        menubar.add_cascade(label="File", menu=file_menu)

        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(label="Load Preset...", accelerator="Ctrl+L",
                                  command=self._load_preset)
        settings_menu.add_command(label="Save Preset...", accelerator="Ctrl+S",
                                  command=self._save_preset)
        settings_menu.add_separator()
        settings_menu.add_command(label="Save as Defaults",
                                  command=self._save_as_defaults)
        settings_menu.add_command(label="Reset to Defaults",
                                  command=self._reset_to_defaults)
        menubar.add_cascade(label="Settings", menu=settings_menu)

        # Keyboard shortcuts
        self.root.bind("<Control-o>", lambda e: self._open_file())
        self.root.bind("<Control-e>", lambda e: self._export())
        self.root.bind("<Control-x>", lambda e: self.root.quit())
        self.root.bind("<Control-l>", lambda e: self._load_preset())
        self.root.bind("<Control-s>", lambda e: self._save_preset())
        self.root.bind("<Control-p>", lambda e: self._auto_process())

        # Top bar: file controls
        top = ttk.Frame(self.root, padding=6)
        top.pack(fill=tk.X)

        ttk.Button(top, text="Open Image...", command=self._open_file).pack(side=tk.LEFT, padx=(0, 6))
        self.lbl_file = ttk.Label(top, text="No file loaded", foreground="gray")
        self.lbl_file.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(top, text="Export PNG...", command=self._export).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(top, text="Process", command=self._process).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(top, text="Auto+Process", command=self._auto_process).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(top, text="Auto", command=self._auto_estimate).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(top, text="Compare", command=self._compare_pipelines).pack(side=tk.RIGHT, padx=(6, 0))

        # Main area: preview left, controls right
        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))
        main.columnconfigure(0, weight=3)
        main.columnconfigure(1, weight=0)
        main.rowconfigure(0, weight=1)

        # Preview panel
        preview_frame = ttk.LabelFrame(main, text="Preview", padding=4)
        preview_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        preview_frame.rowconfigure(0, weight=1)
        preview_frame.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(preview_frame, bg="#cccccc", width=600, height=500)
        self.canvas.grid(row=0, column=0, sticky="nsew")

        # Controls panel
        ctrl_frame = ttk.LabelFrame(main, text="Controls", padding=8)
        ctrl_frame.grid(row=0, column=1, sticky="nsew")

        # Pipeline selector
        pipe_frame = ttk.Frame(ctrl_frame)
        pipe_frame.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(pipe_frame, text="Pipeline").pack(anchor=tk.W)
        pipe_combo = ttk.Combobox(pipe_frame, textvariable=self.var_pipeline,
                                  values=list(self.PIPELINES.keys()),
                                  state="readonly", width=20)
        pipe_combo.pack(fill=tk.X)

        self._add_slider(ctrl_frame, "BG Tolerance", self.var_tolerance, 0, 120,
                         "How aggressively to detect and remove the background.\n"
                         "Higher = more pixels treated as background.")
        self._add_slider(ctrl_frame, "Border Size (px)", self.var_border, 5, 120,
                         "Thickness of the sticker bubble border\n"
                         "around the artwork.")
        self._add_slider(ctrl_frame, "Merge Strength", self.var_merge, 0, 80,
                         "Hull tightness for merging elements.\n"
                         "Higher = bridges larger gaps (icon + text).")
        self._add_slider(ctrl_frame, "Smoothing", self.var_smooth, 1, 60,
                         "Controls how rounded/smooth the bubble\n"
                         "outline is. Higher = smoother.")
        self._add_slider(ctrl_frame, "Corner Rounding", self.var_round, 0, 40,
                         "Rounds off sharp corners and angles in the\n"
                         "bubble shape. Higher = more bubble-like.")
        self._add_slider(ctrl_frame, "Min Hole Size", self.var_min_hole, 50, 5000,
                         "Holes inside the bubble smaller than this\n"
                         "(in pixels) will be filled in.")

        ttk.Separator(ctrl_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)

        # Info label
        info = ttk.Label(ctrl_frame, text=(
            "Workflow:\n"
            "1. Open a logo/image\n"
            "2. Adjust sliders\n"
            "3. Click Process\n"
            "4. Export PNG\n\n"
            "The exported PNG's\n"
            "transparency boundary\n"
            "is the Cricut cut line."
        ), justify=tk.LEFT, foreground="#555555")
        info.pack(anchor=tk.W, pady=(0, 10))

        # Status bar
        self.status = ttk.Label(self.root, text="Ready", relief=tk.SUNKEN, padding=2)
        self.status.pack(fill=tk.X, side=tk.BOTTOM)

        # Bind canvas resize, zoom, and pan
        self.canvas.bind("<Configure>", lambda e: self._update_preview())
        self.canvas.bind("<Button-4>", lambda e: self._zoom_preview(1.2))   # scroll up
        self.canvas.bind("<Button-5>", lambda e: self._zoom_preview(0.8))   # scroll down
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)               # Windows/macOS
        self.canvas.bind("<ButtonPress-1>", self._pan_start)
        self.canvas.bind("<B1-Motion>", self._pan_move)
        self.canvas.bind("<Double-Button-1>", lambda e: self._zoom_reset())

    def _add_slider(self, parent, label: str, var: tk.DoubleVar,
                    from_: float, to: float, tooltip: str):
        frame = ttk.Frame(parent)
        frame.pack(fill=tk.X, pady=(0, 8))

        lbl = ttk.Label(frame, text=label)
        lbl.pack(anchor=tk.W)

        # Row with slider, [-], [+], and entry
        row = ttk.Frame(frame)
        row.pack(fill=tk.X)

        scale = ttk.Scale(row, from_=from_, to=to, variable=var,
                          orient=tk.HORIZONTAL)
        scale.pack(side=tk.LEFT, fill=tk.X, expand=True)

        def clamp_and_set(value):
            clamped = max(from_, min(to, value))
            var.set(round(clamped, 2))
            _sync_entry()

        def decrement():
            clamp_and_set(var.get() - 1)

        def increment():
            clamp_and_set(var.get() + 1)

        ttk.Button(row, text="-", width=2, command=decrement).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(row, text="+", width=2, command=increment).pack(side=tk.LEFT, padx=(2, 4))

        entry = ttk.Entry(row, width=7, justify=tk.RIGHT)
        entry.pack(side=tk.LEFT)

        def _sync_entry(*_args):
            """Keep entry in sync when var changes (slider or buttons)."""
            val = var.get()
            # Show as int if it's a whole number, otherwise 2 decimal places
            text = str(int(val)) if val == int(val) else f"{val:.2f}"
            entry.delete(0, tk.END)
            entry.insert(0, text)

        def _on_entry_commit(_event=None):
            """Parse entry text and update var."""
            try:
                value = float(entry.get())
                clamp_and_set(value)
            except ValueError:
                _sync_entry()  # revert to current var value

        var.trace_add("write", _sync_entry)
        entry.bind("<Return>", _on_entry_commit)
        entry.bind("<FocusOut>", _on_entry_commit)

        # Initialize entry with current value
        _sync_entry()

        # Simple tooltip via binding
        tip_text = tooltip

        def show_tip(event, text=tip_text, widget=lbl):
            self.status.config(text=text.replace("\n", " "))

        def hide_tip(event):
            self.status.config(text="Ready")

        lbl.bind("<Enter>", show_tip)
        lbl.bind("<Leave>", hide_tip)

    # ------------------------------------------------------------------ #
    #  Settings / Presets
    # ------------------------------------------------------------------ #
    def _get_settings_dict(self) -> dict:
        """Return current slider values as a plain dict."""
        d = {key: var.get() for key, var in self._settings_map.items()}
        d["pipeline"] = self.var_pipeline.get()
        return d

    def _apply_settings_dict(self, data: dict):
        """Apply settings from a dict, ignoring unknown keys."""
        for key, var in self._settings_map.items():
            if key in data:
                try:
                    var.set(float(data[key]))
                except (ValueError, TypeError):
                    pass
        if "pipeline" in data and data["pipeline"] in self.PIPELINES:
            self.var_pipeline.set(data["pipeline"])

    def _load_defaults(self) -> dict:
        """Load defaults: built-in, then overlay user defaults file if present."""
        defaults = dict(self.BUILTIN_DEFAULTS)
        if self.DEFAULTS_PATH.exists():
            try:
                with open(self.DEFAULTS_PATH) as f:
                    user_defaults = json.load(f)
                for key in defaults:
                    if key in user_defaults:
                        if key == "pipeline":
                            defaults[key] = str(user_defaults[key])
                        else:
                            defaults[key] = float(user_defaults[key])
            except (json.JSONDecodeError, OSError) as e:
                log.warning("Could not load defaults file: %s", e)
        return defaults

    def _save_as_defaults(self):
        """Save current slider values as the user defaults file."""
        data = self._get_settings_dict()
        try:
            with open(self.DEFAULTS_PATH, "w") as f:
                json.dump(data, f, indent=2)
            self.status.config(text=f"Defaults saved to {self.DEFAULTS_PATH.name}")
        except OSError as e:
            messagebox.showerror("Save Error", str(e))

    def _reset_to_defaults(self):
        """Reset sliders to defaults (user defaults file if present, else built-in)."""
        defaults = self._load_defaults()
        self._apply_settings_dict(defaults)
        self.status.config(text="Settings reset to defaults")

    def _load_preset(self):
        """Load a preset JSON file and apply matching settings."""
        path = filedialog.askopenfilename(
            title="Load Preset",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
            self._apply_settings_dict(data)
            self.status.config(text=f"Preset loaded: {Path(path).name}")
        except (json.JSONDecodeError, OSError) as e:
            messagebox.showerror("Load Error", str(e))

    def _save_preset(self):
        """Save current slider values to a preset JSON file."""
        path = filedialog.asksaveasfilename(
            title="Save Preset",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return
        try:
            with open(path, "w") as f:
                json.dump(self._get_settings_dict(), f, indent=2)
            self.status.config(text=f"Preset saved: {Path(path).name}")
        except OSError as e:
            messagebox.showerror("Save Error", str(e))

    # ------------------------------------------------------------------ #
    #  File I/O
    # ------------------------------------------------------------------ #
    def _open_file(self):
        path = filedialog.askopenfilename(
            title="Select Logo / Image",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.webp *.bmp *.tiff"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return

        self.source_path = Path(path)

        # Read with PIL first to handle alpha correctly
        pil_img = Image.open(path)
        if pil_img.mode == "RGBA":
            # Separate alpha
            arr = np.array(pil_img)
            self.source_alpha = arr[:, :, 3].copy()
            bgr = cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2BGR)
        else:
            pil_img = pil_img.convert("RGB")
            arr = np.array(pil_img)
            bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            self.source_alpha = None

        self.source_image = bgr
        self.result_image = None
        self.lbl_file.config(text=self.source_path.name, foreground="black")
        self.status.config(text=f"Loaded: {self.source_path.name}  "
                           f"({bgr.shape[1]}x{bgr.shape[0]})")

        # Show original as preview
        self._show_pil_on_canvas(pil_img.convert("RGBA"))

    def _export(self):
        if self.result_image is None:
            messagebox.showwarning("No Result", "Process an image first.")
            return

        stem = self.source_path.stem if self.source_path else "sticker"
        default_name = f"{stem}_sticker.png"

        path = filedialog.asksaveasfilename(
            title="Export Sticker PNG",
            defaultextension=".png",
            initialfile=default_name,
            filetypes=[("PNG files", "*.png")],
        )
        if not path:
            return

        self.result_image.save(path, "PNG", optimize=True)
        self.status.config(text=f"Exported: {path}")

    # ------------------------------------------------------------------ #
    #  Core processing pipeline
    # ------------------------------------------------------------------ #
    def _auto_process(self):
        """Run auto-estimation then process in one step."""
        if self.source_image is None:
            messagebox.showwarning("No Image", "Open an image first.")
            return
        self._auto_estimate()
        self._process()

    def _compare_pipelines(self):
        """Open a window showing all pipelines side-by-side."""
        if self.source_image is None:
            messagebox.showwarning("No Image", "Open an image first.")
            return

        self.status.config(text="Generating comparison...")
        self.root.update_idletasks()

        try:
            self._build_comparison()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.status.config(text=f"Compare error: {e}")

    def _build_comparison(self):
        bgr = self.source_image
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        params = self._get_pipeline_params()

        pipeline_names = list(self.PIPELINES.keys())
        n = len(pipeline_names)

        # Grid layout: aim for roughly 3 columns
        cols = 3
        rows = (n + cols - 1) // cols

        # Thumbnail size — fit reasonably in a window
        thumb_w = min(300, w)
        scale = thumb_w / w
        thumb_h = int(h * scale)
        padding = 4
        label_h = 20

        tile_w = thumb_w + padding * 2
        tile_h = thumb_h + padding * 2 + label_h
        grid_w = cols * tile_w
        grid_h = rows * tile_h

        # Build the comparison sheet
        sheet = Image.new("RGB", (grid_w, grid_h), (80, 80, 80))
        from PIL import ImageDraw, ImageFont
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
        except (IOError, OSError):
            font = ImageFont.load_default()

        for idx, name in enumerate(pipeline_names):
            col = idx % cols
            row = idx // cols
            x0 = col * tile_w + padding
            y0 = row * tile_h + padding

            # Run pipeline
            mask = self._run_named_pipeline(name, params)
            if mask is None:
                continue

            # Compose RGBA thumbnail
            rgba = np.dstack([rgb, mask])
            pil_rgba = Image.fromarray(rgba, "RGBA")
            thumb = pil_rgba.resize((thumb_w, thumb_h), Image.LANCZOS)

            # Checkerboard background for transparency
            checker = self._make_checkerboard(thumb_w, thumb_h, 8)
            checker.paste(thumb, (0, 0), thumb)

            sheet.paste(checker, (x0, y0))

            # Label
            text_y = y0 + thumb_h + 2
            # Highlight current pipeline
            current = self.var_pipeline.get()
            color = "#00ff88" if name == current else "#ffffff"
            draw.text((x0 + 4, text_y), name, fill=color, font=font)

        # Show in a new window
        win = tk.Toplevel(self.root)
        win.title("Pipeline Comparison")
        win.geometry(f"{grid_w + 20}x{grid_h + 40}")

        # Make tiles clickable — use a canvas
        canvas = tk.Canvas(win, width=grid_w, height=grid_h, bg="#505050")
        canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self._compare_photo = ImageTk.PhotoImage(sheet)
        canvas.create_image(0, 0, image=self._compare_photo, anchor=tk.NW)

        def on_click(event):
            col = event.x // tile_w
            row = event.y // tile_h
            idx = row * cols + col
            if 0 <= idx < len(pipeline_names):
                selected = pipeline_names[idx]
                self.var_pipeline.set(selected)
                win.destroy()
                self._process()

        canvas.bind("<Button-1>", on_click)
        self.status.config(text="Click a tile to select that pipeline.")

    def _process(self):
        if self.source_image is None:
            messagebox.showwarning("No Image", "Open an image first.")
            return

        self.status.config(text="Processing...")
        self.root.update_idletasks()

        try:
            self._run_pipeline()
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.status.config(text=f"Error: {e}")
            messagebox.showerror("Processing Error", str(e))

    def _run_pipeline(self):
        """Dispatch to the selected pipeline strategy."""
        pipeline_name = self.var_pipeline.get()
        bubble_mask = self._run_named_pipeline(pipeline_name)
        if bubble_mask is not None:
            self._compose_result(self.source_image, bubble_mask)

    def _run_named_pipeline(self, pipeline_name: str,
                            params: Optional[dict] = None) -> Optional[np.ndarray]:
        """Run a pipeline by name and return the bubble mask.

        If params is None, reads from current slider values.
        Returns the bubble mask array, or None on error.
        """
        method_name = self.PIPELINES.get(pipeline_name)
        if not method_name or not hasattr(self, method_name):
            log.error("Unknown pipeline: %s", pipeline_name)
            return None

        log.debug("Pipeline: %s", pipeline_name)
        method = getattr(self, method_name)
        p = params if params is not None else self._get_pipeline_params()
        return method(p)

    def _get_pipeline_params(self):
        """Read current slider values into a dict for pipeline methods."""
        bgr = self.source_image
        h, w = bgr.shape[:2]
        return {
            "bgr": bgr,
            "h": h, "w": w,
            "tolerance": self.var_tolerance.get(),
            "border_px": int(round(self.var_border.get())),
            "merge_px": int(round(self.var_merge.get())),
            "smooth_px": int(round(self.var_smooth.get())),
            "round_px": int(round(self.var_round.get())),
            "min_hole": int(round(self.var_min_hole.get())),
        }

    def _build_foreground(self, bgr, h, w, tolerance, min_hole, **_kw):
        """Common step: detect foreground, apply alpha, remove noise."""
        fg_mask = self._detect_foreground(bgr, tolerance)
        log.debug("  Foreground pixels: %d / %d", np.count_nonzero(fg_mask), h * w)

        if self.source_alpha is not None:
            alpha_mask = (self.source_alpha > 10).astype(np.uint8) * 255
            fg_mask = cv2.bitwise_and(fg_mask, alpha_mask)
            log.debug("  Alpha combined: %d", np.count_nonzero(fg_mask))

        noise_threshold = max(20, int(h * w * 0.0002))
        fg_mask = self._remove_small_components(fg_mask, min_area=noise_threshold)
        log.debug("  After noise removal: %d", np.count_nonzero(fg_mask))
        return fg_mask

    def _apply_border(self, mask, border_px, **_kw):
        """Common step: dilate mask outward for bubble border."""
        if border_px > 0:
            kern_size = border_px * 2 + 1
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                               (kern_size, kern_size))
            return cv2.dilate(mask, kernel, iterations=1)
        return mask.copy()

    def _compose_result(self, bgr, bubble_mask):
        """Common step: compose RGBA, update preview."""
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        rgba = np.dstack([rgb, bubble_mask])
        self.result_image = Image.fromarray(rgba, "RGBA")
        log.debug("  Result: %s, mode=%s",
                  self.result_image.size, self.result_image.mode)
        self._show_pil_on_canvas(self.result_image)
        self.status.config(text="Processing complete. Ready to export.")

    # ---- Pipeline: Hull + Fillet ----
    def _pipeline_hull_fillet(self, p):
        """Hull-based merge, Gaussian de-jag, then corner filleting.

        Best for: logos with icon + text, clean backgrounds.
        Flow: mask -> hull merge -> dilate -> de-jag -> fillet
        """
        fg_mask = self._build_foreground(**p)
        hull_mask = self._concave_hull_mask(fg_mask, p["merge_px"])
        hull_mask = self._fill_holes(hull_mask, min_hole_area=p["min_hole"])
        bubble_mask = self._apply_border(hull_mask, **p)

        dejag_k = max(3, (p["border_px"] // 3) * 2 + 1)
        bubble_mask = cv2.GaussianBlur(bubble_mask, (dejag_k, dejag_k), 0)
        _, bubble_mask = cv2.threshold(bubble_mask, 127, 255, cv2.THRESH_BINARY)

        bubble_mask = self._smooth_mask(bubble_mask, p["smooth_px"], p["round_px"])
        return self._fill_holes(bubble_mask, min_hole_area=0)

    # ---- Pipeline: Hull + Blur ----
    def _pipeline_hull_blur(self, p):
        """Hull-based merge with Gaussian blur smoothing.

        Best for: when fillet is too angular but you want hull-based merging.
        Flow: mask -> hull merge -> dilate -> Gaussian smooth -> morph round
        """
        fg_mask = self._build_foreground(**p)
        hull_mask = self._concave_hull_mask(fg_mask, p["merge_px"])
        hull_mask = self._fill_holes(hull_mask, min_hole_area=p["min_hole"])
        bubble_mask = self._apply_border(hull_mask, **p)

        if p["smooth_px"] > 0:
            ksize = p["smooth_px"] * 2 + 1
            bubble_mask = cv2.GaussianBlur(bubble_mask, (ksize, ksize), 0)
            _, bubble_mask = cv2.threshold(bubble_mask, 127, 255,
                                           cv2.THRESH_BINARY)

        if p["round_px"] > 0:
            rk = p["round_px"] * 2 + 1
            rk_kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rk, rk))
            bubble_mask = cv2.morphologyEx(bubble_mask, cv2.MORPH_OPEN, rk_kern)
            bubble_mask = cv2.morphologyEx(bubble_mask, cv2.MORPH_CLOSE, rk_kern)

        return self._fill_holes(bubble_mask, min_hole_area=0)

    # ---- Pipeline: Classic ----
    def _pipeline_classic(self, p):
        """Original morph-close merge with Gaussian blur smoothing.

        Best for: simple shapes, when fillet creates too-angular outlines.
        Flow: mask -> morph close -> dilate -> Gaussian smooth -> morph round
        """
        fg_mask = self._build_foreground(**p)

        if p["merge_px"] > 0:
            kern_size = p["merge_px"] * 2 + 1
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                               (kern_size, kern_size))
            fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)

        fg_mask = self._remove_small_components(fg_mask, min_area=p["min_hole"])
        fg_mask = self._fill_holes(fg_mask, min_hole_area=p["min_hole"])
        bubble_mask = self._apply_border(fg_mask, **p)

        if p["smooth_px"] > 0:
            ksize = p["smooth_px"] * 2 + 1
            bubble_mask = cv2.GaussianBlur(bubble_mask, (ksize, ksize), 0)
            _, bubble_mask = cv2.threshold(bubble_mask, 127, 255,
                                           cv2.THRESH_BINARY)

        if p["round_px"] > 0:
            rk = p["round_px"] * 2 + 1
            round_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rk, rk))
            bubble_mask = cv2.morphologyEx(bubble_mask, cv2.MORPH_OPEN,
                                           round_kernel)
            bubble_mask = cv2.morphologyEx(bubble_mask, cv2.MORPH_CLOSE,
                                           round_kernel)

        return self._fill_holes(bubble_mask, min_hole_area=0)

    # ---- Pipeline: Morph + Fillet ----
    def _pipeline_morph_fillet(self, p):
        """Morph-close merge with corner fillet smoothing.

        Best for: when hull merge is too aggressive but you want clean corners.
        Flow: mask -> morph close -> dilate -> de-jag -> fillet
        """
        fg_mask = self._build_foreground(**p)

        if p["merge_px"] > 0:
            kern_size = p["merge_px"] * 2 + 1
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                               (kern_size, kern_size))
            fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)

        fg_mask = self._remove_small_components(fg_mask, min_area=p["min_hole"])
        fg_mask = self._fill_holes(fg_mask, min_hole_area=p["min_hole"])
        bubble_mask = self._apply_border(fg_mask, **p)

        dejag_k = max(3, (p["border_px"] // 3) * 2 + 1)
        bubble_mask = cv2.GaussianBlur(bubble_mask, (dejag_k, dejag_k), 0)
        _, bubble_mask = cv2.threshold(bubble_mask, 127, 255, cv2.THRESH_BINARY)

        bubble_mask = self._smooth_mask(bubble_mask, p["smooth_px"], p["round_px"])
        return self._fill_holes(bubble_mask, min_hole_area=0)

    # ---- Pipeline: Convex Wrap ----
    def _pipeline_convex_wrap(self, p):
        """Pure convex hull wrapping — simplest, always produces a clean shape.

        Best for: compact logos, when you want the smoothest possible outline.
        Flow: mask -> convex hull -> dilate -> Gaussian smooth
        """
        fg_mask = self._build_foreground(**p)

        # Convex hull of all foreground points
        contours, _ = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            all_pts = np.vstack(contours)
            hull = cv2.convexHull(all_pts)
            hull_mask = np.zeros_like(fg_mask)
            cv2.drawContours(hull_mask, [hull], -1, 255, cv2.FILLED)
        else:
            hull_mask = fg_mask

        bubble_mask = self._apply_border(hull_mask, **p)

        if p["smooth_px"] > 0:
            ksize = p["smooth_px"] * 2 + 1
            bubble_mask = cv2.GaussianBlur(bubble_mask, (ksize, ksize), 0)
            _, bubble_mask = cv2.threshold(bubble_mask, 127, 255,
                                           cv2.THRESH_BINARY)

        return self._fill_holes(bubble_mask, min_hole_area=0)

    # ---- Pipeline: Tight Outline ----
    def _pipeline_tight_outline(self, p):
        """Follows artwork closely with minimal expansion.

        Best for: when you want the cut line close to the actual artwork.
        Flow: mask -> small morph close -> small dilate -> de-jag -> fillet
        """
        fg_mask = self._build_foreground(**p)

        # Use merge just for bridging very close components
        close_px = max(1, p["merge_px"] // 3)
        kern_size = close_px * 2 + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                           (kern_size, kern_size))
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)

        fg_mask = self._fill_holes(fg_mask, min_hole_area=p["min_hole"])

        # Use a smaller border (half the setting)
        small_border = max(3, p["border_px"] // 2)
        bubble_mask = self._apply_border(fg_mask, border_px=small_border)

        dejag_k = max(3, (small_border // 3) * 2 + 1)
        bubble_mask = cv2.GaussianBlur(bubble_mask, (dejag_k, dejag_k), 0)
        _, bubble_mask = cv2.threshold(bubble_mask, 127, 255, cv2.THRESH_BINARY)

        bubble_mask = self._smooth_mask(bubble_mask, p["smooth_px"], p["round_px"])
        return self._fill_holes(bubble_mask, min_hole_area=0)

    # ---- Pipeline: Edge Detect ----
    def _pipeline_edge_detect(self, p):
        """Detects an existing die-cut border drawn into the image.

        Best for: AI-generated sticker images (e.g. ChatGPT) that already
        have a visible border outline with drop shadow baked into the PNG.
        Finds the border contour rather than generating a new silhouette.
        Works with both white and colored backgrounds.

        Uses a hybrid strategy:
        - White/light backgrounds: color-distance threshold (the border
          is white-on-white so Canny can't see it, but the drop shadow
          creates a clear brightness boundary).
        - Colored/dark backgrounds: Canny edge detection on the color-
          distance map, then flood-fill from image borders to find the
          sticker interior (the border line blocks the flood).
        """
        bgr = p["bgr"]
        h, w = p["h"], p["w"]
        img_area = h * w

        # Sample background color from corners
        sample_size = max(5, min(h // 10, w // 10, 30))
        corners = [
            bgr[0:sample_size, 0:sample_size],
            bgr[0:sample_size, w - sample_size:w],
            bgr[h - sample_size:h, 0:sample_size],
            bgr[h - sample_size:h, w - sample_size:w],
        ]
        samples = np.vstack([c.reshape(-1, 3) for c in corners])
        bg_color = np.median(samples, axis=0).astype(np.float32)
        bg_brightness = float(np.mean(bg_color))
        log.debug("  Edge detect bg color (BGR): %s, brightness: %.0f",
                  bg_color, bg_brightness)

        # Color distance from background for every pixel
        diff = np.linalg.norm(bgr.astype(np.float32) - bg_color, axis=2)

        # Choose strategy based on background brightness.
        # White/light bg (>220): the border is white so Canny can't see
        # it — use color-distance threshold instead.
        # Colored/dark bg (<220): Canny + flood-fill to find the border
        # edge precisely, excluding the drop shadow/glow.
        if bg_brightness > 220:
            interior = self._edge_detect_threshold(
                diff, h, w, img_area, p)
        else:
            interior = self._edge_detect_canny_flood(
                diff, h, w, img_area, p)

        # Also incorporate source alpha if present
        if self.source_alpha is not None:
            alpha_mask = (self.source_alpha > 10).astype(np.uint8) * 255
            interior = cv2.bitwise_and(interior, alpha_mask)

        # Clean up noise — remove tiny specks
        noise_threshold = max(50, int(img_area * 0.001))
        interior = self._remove_small_components(
            interior, min_area=noise_threshold)

        # Fill holes inside the detected sticker region
        interior = self._fill_holes(
            interior, min_hole_area=p["min_hole"])

        # Find contours and keep the largest (the sticker outline)
        contours, _ = cv2.findContours(interior, cv2.RETR_EXTERNAL,
                                        cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            log.warning("  Edge detect: no contours found")
            return interior

        contours = sorted(contours, key=cv2.contourArea, reverse=True)
        largest = contours[0]
        log.debug("  Largest contour area: %d (of %d contours)",
                  cv2.contourArea(largest), len(contours))

        bubble_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(bubble_mask, [largest], -1, 255, cv2.FILLED)

        # Include other significant contours (>5% of largest)
        largest_area = cv2.contourArea(largest)
        for cnt in contours[1:]:
            if cv2.contourArea(cnt) > largest_area * 0.05:
                cv2.drawContours(bubble_mask, [cnt], -1, 255, cv2.FILLED)

        # Apply border expansion if set
        if p["border_px"] > 0:
            bubble_mask = self._apply_border(bubble_mask, **p)

        # Smooth the detected edge
        if p["smooth_px"] > 0:
            ksize = p["smooth_px"] * 2 + 1
            bubble_mask = cv2.GaussianBlur(bubble_mask, (ksize, ksize), 0)
            _, bubble_mask = cv2.threshold(bubble_mask, 127, 255,
                                            cv2.THRESH_BINARY)

        if p["round_px"] > 0:
            rk = p["round_px"] * 2 + 1
            rk_kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rk, rk))
            bubble_mask = cv2.morphologyEx(bubble_mask, cv2.MORPH_OPEN,
                                            rk_kern)
            bubble_mask = cv2.morphologyEx(bubble_mask, cv2.MORPH_CLOSE,
                                            rk_kern)

        return self._fill_holes(bubble_mask, min_hole_area=0)

    def _edge_detect_threshold(self, diff, h, w, img_area, p):
        """Edge detect sub-strategy for white/light backgrounds.

        Uses color-distance threshold to find sticker region.  On white
        backgrounds the border line is near-white, so Canny can't see it,
        but the drop shadow creates a clear color-distance boundary.
        """
        # Map tolerance (0-120) to color distance threshold.
        # Default tolerance 30 → threshold ~25, which works well for
        # typical AI-generated sticker images with subtle shadows.
        color_thresh = max(5, p["tolerance"] * 0.5 + 10)
        log.debug("  White bg: color distance threshold: %.1f", color_thresh)

        content_mask = (diff > color_thresh).astype(np.uint8) * 255

        # Fill holes (bright areas inside the sticker)
        content_mask = self._fill_holes(
            content_mask, min_hole_area=p["min_hole"])

        return content_mask

    def _edge_detect_canny_flood(self, diff, h, w, img_area, p):
        """Edge detect sub-strategy for colored/dark backgrounds.

        Uses Canny on the color-distance map to find the border edge,
        then flood-fills from image borders.  Everything the flood can't
        reach (blocked by the border edge) is the sticker interior.
        """
        # Normalize color distance to 0-255 for Canny
        diff_max = max(diff.max(), 1)
        diff_norm = np.clip(diff / diff_max * 255, 0, 255).astype(np.uint8)

        blurred = cv2.GaussianBlur(diff_norm, (5, 5), 1.5)

        # Map tolerance to Canny sensitivity
        canny_low = max(10, int(15 + p["tolerance"] * 0.3))
        canny_high = canny_low * 3
        log.debug("  Colored bg: Canny %d/%d", canny_low, canny_high)

        edges = cv2.Canny(blurred, canny_low, canny_high)

        # Close gaps in the edge line so flood fill is blocked
        close_size = max(5, min(15, 5 + p["merge_px"] // 8))
        close_kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (close_size, close_size))
        edges_closed = cv2.dilate(edges, close_kernel, iterations=2)
        edges_closed = cv2.morphologyEx(
            edges_closed, cv2.MORPH_CLOSE, close_kernel)

        # Flood fill from image border points to mark the exterior
        flood_mask = edges_closed.copy()
        fill_mask = np.zeros((h + 2, w + 2), dtype=np.uint8)

        border_seeds = [
            (0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1),
            (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2),
        ]
        for sx, sy in border_seeds:
            if flood_mask[sy, sx] == 0:
                cv2.floodFill(flood_mask, fill_mask, (sx, sy), 128)

        # Interior = not reached by flood, plus the edge pixels
        interior = (
            (flood_mask != 128) & (flood_mask != 255)
        ).astype(np.uint8) * 255
        interior = cv2.bitwise_or(interior, edges_closed)

        # Dilate to push past the border line width (~8-15px typical)
        border_line_px = max(3, close_size)
        border_line_kern = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE,
            (border_line_px * 2 + 1, border_line_px * 2 + 1))
        interior = cv2.dilate(interior, border_line_kern, iterations=1)

        return interior

    def _detect_foreground(self, bgr: np.ndarray, tolerance: int) -> np.ndarray:
        """Detect foreground by comparing each pixel to the dominant background color.

        Samples corners to estimate background color, then marks pixels that
        differ from it beyond the tolerance as foreground.
        """
        h, w = bgr.shape[:2]

        # Sample corner regions (top-left, top-right, bottom-left, bottom-right)
        sample_size = max(5, min(h // 10, w // 10, 30))
        corners = [
            bgr[0:sample_size, 0:sample_size],
            bgr[0:sample_size, w - sample_size:w],
            bgr[h - sample_size:h, 0:sample_size],
            bgr[h - sample_size:h, w - sample_size:w],
        ]
        samples = np.vstack([c.reshape(-1, 3) for c in corners])
        bg_color = np.median(samples, axis=0).astype(np.float32)

        # Color distance from background
        diff = np.linalg.norm(bgr.astype(np.float32) - bg_color, axis=2)
        fg_mask = (diff > tolerance).astype(np.uint8) * 255

        return fg_mask

    @staticmethod
    def _concave_hull_mask(mask: np.ndarray, tightness: int) -> np.ndarray:
        """Build a merged silhouette around all foreground regions.

        Dilates the foreground to bridge nearby gaps, then extracts the
        outer silhouette contour and fills it. This produces a clean
        merged shape without the bloating artifacts of morphological close.

        tightness controls how far apart components can be and still merge:
          - Higher values bridge larger gaps between elements
          - Lower values keep components more separate
          - 0 = no merging, just fill existing contours
        """
        if tightness <= 0:
            return mask

        h, w = mask.shape

        # Dilate foreground to bridge gaps up to 2*tightness pixels apart
        kern_size = tightness * 2 + 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                           (kern_size, kern_size))
        dilated = cv2.dilate(mask, kernel, iterations=1)

        # Extract external contours of the dilated result — this is the
        # merged outer silhouette, ignoring internal detail
        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return mask

        # Fill the silhouette contours to get a solid merged shape
        result = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(result, contours, -1, 255, cv2.FILLED)

        # Erode back by the same amount to restore original size
        # (we dilated only to find bridges, not to expand the shape)
        result = cv2.erode(result, kernel, iterations=1)

        # Ensure we don't lose any original foreground pixels
        result = cv2.bitwise_or(result, mask)

        return result

    def _remove_small_components(self, mask: np.ndarray,
                                 min_area: int) -> np.ndarray:
        """Remove connected components smaller than min_area."""
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
            mask, connectivity=8
        )
        cleaned = np.zeros_like(mask)
        for i in range(1, num_labels):  # skip background label 0
            if stats[i, cv2.CC_STAT_AREA] >= min_area:
                cleaned[labels == i] = 255
        return cleaned

    def _fill_holes(self, mask: np.ndarray, min_hole_area: int) -> np.ndarray:
        """Fill holes (black regions inside white) in a binary mask.

        If min_hole_area > 0, only fills holes smaller than that area.
        If min_hole_area == 0, fills all holes.
        """
        # Flood-fill from top-left corner of inverted mask to find exterior
        inv = cv2.bitwise_not(mask)
        h, w = inv.shape

        # Use flood fill on a padded copy
        padded = np.zeros((h + 2, w + 2), dtype=np.uint8)
        padded[1:-1, 1:-1] = inv

        if min_hole_area == 0:
            # Fill all holes: flood from corner to mark exterior, rest is holes
            # Padding must be 255 so it connects to the exterior of the inverted mask
            padded = np.full((h + 2, w + 2), 255, dtype=np.uint8)
            padded[1:-1, 1:-1] = inv
            flood = padded.copy()
            cv2.floodFill(flood, None, (0, 0), 128)
            # Anything still 255 in flood is an interior hole (not reachable from exterior)
            holes = (flood[1:-1, 1:-1] == 255).astype(np.uint8) * 255
            return cv2.bitwise_or(mask, holes)
        else:
            # Find hole components and fill only small ones
            num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
                inv, connectivity=8
            )
            filled = mask.copy()
            for i in range(1, num_labels):
                area = stats[i, cv2.CC_STAT_AREA]
                # Check if this component touches the border (exterior)
                component_mask = (labels == i).astype(np.uint8)
                if (component_mask[0, :].any() or component_mask[-1, :].any() or
                        component_mask[:, 0].any() or component_mask[:, -1].any()):
                    continue  # exterior region, skip
                if area < min_hole_area:
                    filled[labels == i] = 255
            return filled

    def _smooth_mask(self, mask: np.ndarray, smooth_strength: int,
                     round_radius: int) -> np.ndarray:
        """Smooth a binary mask using adaptive corner filleting.

        Simplifies contours to find dominant straight edges, then rounds
        only the corners where edges meet. Straight segments stay straight.

        smooth_strength controls how aggressively the contour is simplified
        (higher = fewer vertices, straighter edges).
        round_radius controls the fillet radius at corners (higher = rounder).
        """
        if smooth_strength < 1 and round_radius < 1:
            return mask

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return mask

        result = np.zeros_like(mask)

        for cnt in contours:
            filleted = self._fillet_contour(cnt, smooth_strength, round_radius)
            if filleted is not None and len(filleted) >= 3:
                cv2.drawContours(result, [filleted], -1, 255, cv2.FILLED)
            else:
                cv2.drawContours(result, [cnt], -1, 255, cv2.FILLED)

        return result

    @staticmethod
    def _fillet_contour(contour: np.ndarray, simplify: int,
                        radius: int) -> Optional[np.ndarray]:
        """Simplify a contour and round its corners with arc fillets.

        Straight edges are preserved. Only corners get rounded.
        simplify: epsilon for polygon simplification (higher = fewer vertices).
        radius: fillet arc radius in pixels.
        """
        perimeter = cv2.arcLength(contour, True)
        if perimeter < 10:
            return contour

        # Simplify: reduce contour to dominant vertices
        epsilon = max(1.0, simplify * 0.8)
        simplified = cv2.approxPolyDP(contour, epsilon, True)
        pts = simplified.reshape(-1, 2).astype(np.float64)
        n = len(pts)

        if n < 3:
            return contour

        if radius < 1:
            return simplified

        # Build filleted polygon by rounding each corner
        fillet_radius = float(radius)
        output_pts = []

        for i in range(n):
            p_prev = pts[(i - 1) % n]
            p_curr = pts[i]
            p_next = pts[(i + 1) % n]

            # Vectors from current point to neighbors
            v_in = p_prev - p_curr
            v_out = p_next - p_curr
            len_in = np.linalg.norm(v_in)
            len_out = np.linalg.norm(v_out)

            if len_in < 1e-6 or len_out < 1e-6:
                output_pts.append(p_curr)
                continue

            # Unit vectors
            u_in = v_in / len_in
            u_out = v_out / len_out

            # Angle between edges at this corner
            dot = np.clip(np.dot(u_in, u_out), -1.0, 1.0)
            angle = np.arccos(dot)

            # Nearly straight (angle close to pi) — no fillet needed
            if angle > np.pi - 0.05:
                output_pts.append(p_curr)
                continue

            # Fillet: the tangent length from the corner to where the arc starts
            half_angle = angle / 2.0
            tan_len = fillet_radius / np.tan(half_angle) if half_angle > 1e-6 else 0

            # Clamp tangent length so it doesn't exceed half the edge length
            max_tan = min(len_in, len_out) * 0.45
            if tan_len > max_tan:
                tan_len = max_tan

            # Tangent points on each edge
            t_in = p_curr + u_in * tan_len
            t_out = p_curr + u_out * tan_len

            # Arc center: offset from corner along the angle bisector
            bisector = u_in + u_out
            bis_len = np.linalg.norm(bisector)
            if bis_len < 1e-6:
                output_pts.append(p_curr)
                continue
            bisector = bisector / bis_len

            # Distance from corner to arc center
            actual_radius = tan_len * np.tan(half_angle)
            if actual_radius < 1e-6:
                output_pts.append(p_curr)
                continue
            center_dist = actual_radius / np.sin(half_angle)
            center = p_curr + bisector * center_dist

            # Generate arc points from t_in to t_out around center
            angle_in = np.arctan2(t_in[1] - center[1], t_in[0] - center[0])
            angle_out = np.arctan2(t_out[1] - center[1], t_out[0] - center[0])

            # Determine arc direction (always take the shorter arc on the
            # outside of the polygon)
            cross = u_in[0] * u_out[1] - u_in[1] * u_out[0]
            if cross > 0:
                # CW arc
                if angle_out > angle_in:
                    angle_out -= 2 * np.pi
                n_arc = max(4, int(abs(angle_in - angle_out) * actual_radius / 3))
                arc_angles = np.linspace(angle_in, angle_out, n_arc)
            else:
                # CCW arc
                if angle_out < angle_in:
                    angle_out += 2 * np.pi
                n_arc = max(4, int(abs(angle_out - angle_in) * actual_radius / 3))
                arc_angles = np.linspace(angle_in, angle_out, n_arc)

            for a in arc_angles:
                output_pts.append(center + actual_radius * np.array([np.cos(a), np.sin(a)]))

        if len(output_pts) < 3:
            return simplified

        result = np.array(output_pts, dtype=np.int32)
        return result.reshape(-1, 1, 2)

    def _auto_estimate(self):
        """Analyze the loaded image and set sliders to estimated-good values."""
        if self.source_image is None:
            messagebox.showwarning("No Image", "Open an image first.")
            return

        bgr = self.source_image
        h, w = bgr.shape[:2]
        img_diag = np.sqrt(h * h + w * w)

        # --- Tolerance: analyze background uniformity ---
        sample_size = max(5, min(h // 10, w // 10, 30))
        corners = [
            bgr[0:sample_size, 0:sample_size],
            bgr[0:sample_size, w - sample_size:w],
            bgr[h - sample_size:h, 0:sample_size],
            bgr[h - sample_size:h, w - sample_size:w],
        ]
        samples = np.vstack([c.reshape(-1, 3) for c in corners]).astype(np.float32)
        bg_color = np.median(samples, axis=0)
        bg_std = np.std(np.linalg.norm(samples - bg_color, axis=1))
        # If background is very uniform, low tolerance works; noisy needs more
        tolerance = max(10, min(80, bg_std * 3 + 15))

        # --- Build a quick foreground mask to analyze content ---
        diff = np.linalg.norm(bgr.astype(np.float32) - bg_color, axis=2)
        quick_mask = (diff > tolerance).astype(np.uint8) * 255
        if self.source_alpha is not None:
            alpha_mask = (self.source_alpha > 10).astype(np.uint8) * 255
            quick_mask = cv2.bitwise_and(quick_mask, alpha_mask)

        fg_ratio = np.count_nonzero(quick_mask) / (h * w)

        # --- Find bounding boxes of components to gauge gaps ---
        num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
            quick_mask, connectivity=8
        )
        # Filter out tiny noise
        min_component = max(50, h * w * 0.001)
        valid = [i for i in range(1, num_labels)
                 if stats[i, cv2.CC_STAT_AREA] >= min_component]

        if len(valid) >= 2:
            # For each component, find the gap to its nearest neighbor.
            # Use the nearest-neighbor gap (not all-pairs) to avoid being
            # thrown off by distant components.
            bboxes = []
            centers = []
            for i in valid:
                bx = stats[i, cv2.CC_STAT_LEFT]
                by = stats[i, cv2.CC_STAT_TOP]
                bw = stats[i, cv2.CC_STAT_WIDTH]
                bh = stats[i, cv2.CC_STAT_HEIGHT]
                bboxes.append((bx, by, bx + bw, by + bh))
                centers.append((bx + bw / 2, by + bh / 2))

            # For each component, find its nearest neighbor gap
            nn_gaps = []
            for i in range(len(bboxes)):
                x1a, y1a, x2a, y2a = bboxes[i]
                best_gap = float("inf")
                for j in range(len(bboxes)):
                    if i == j:
                        continue
                    x1b, y1b, x2b, y2b = bboxes[j]
                    # Signed distances between bbox edges
                    dx = max(0, x1b - x2a, x1a - x2b)
                    dy = max(0, y1b - y2a, y1a - y2b)
                    gap = max(dx, dy)
                    best_gap = min(best_gap, gap)
                if best_gap < float("inf"):
                    nn_gaps.append(best_gap)

            if nn_gaps:
                # Use the 75th percentile of nearest-neighbor gaps
                # This bridges most gaps without being thrown off by outliers
                nn_gaps.sort()
                p75 = nn_gaps[int(len(nn_gaps) * 0.75)]
                merge = max(5, min(80, int(p75 * 1.5 + 5)))
            else:
                merge = max(5, int(img_diag * 0.04))
        else:
            merge = max(5, int(img_diag * 0.04))

        # --- Border: scale with shorter dimension to avoid overflow on
        #     wide/tall images, but use diagonal for square-ish ones ---
        short_side = min(h, w)
        border = max(15, min(120, int(short_side * 0.12)))

        # --- Smoothing: scale with image size ---
        smooth = max(5, min(55, int(short_side * 0.10)))

        # --- Corner rounding: scale with image size ---
        round_val = max(5, min(35, int(short_side * 0.06)))

        # --- Min hole: scale with image area ---
        min_hole = max(100, min(5000, int(h * w * 0.005)))

        log.info("Auto-estimate: tol=%.1f, border=%d, merge=%d, smooth=%d, "
                 "round=%d, hole=%d (diag=%.0f, fg_ratio=%.2f, components=%d)",
                 tolerance, border, merge, smooth, round_val, min_hole,
                 img_diag, fg_ratio, len(valid))

        self.var_tolerance.set(round(tolerance, 1))
        self.var_border.set(border)
        self.var_merge.set(merge)
        self.var_smooth.set(smooth)
        self.var_round.set(round_val)
        self.var_min_hole.set(min_hole)

        self.status.config(text="Auto-estimated settings applied. Click Process.")

    # ------------------------------------------------------------------ #
    #  Preview rendering
    # ------------------------------------------------------------------ #
    def _show_pil_on_canvas(self, pil_image: Image.Image):
        """Display a PIL RGBA image on the canvas, fitting it to canvas size."""
        self._preview_source = pil_image
        # Reset zoom/pan for new image
        self._zoom = 0.0
        self._pan_x = 0
        self._pan_y = 0
        # Try immediately, and also schedule a deferred draw in case
        # the canvas hasn't been laid out yet
        self.root.update_idletasks()
        self._update_preview()
        self.root.after(50, self._update_preview)

    def _get_auto_scale(self):
        """Calculate the auto-fit scale for the current image and canvas."""
        if not hasattr(self, "_preview_source") or self._preview_source is None:
            return 1.0
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 10 or ch < 10:
            return 1.0
        iw, ih = self._preview_source.size
        return min(cw / iw, ch / ih, 1.0)

    def _zoom_preview(self, factor):
        """Zoom in/out by a factor, preserving aspect ratio."""
        if not hasattr(self, "_preview_source") or self._preview_source is None:
            return
        auto_scale = self._get_auto_scale()
        current = self._zoom if self._zoom > 0 else auto_scale
        new_zoom = current * factor
        # Clamp between 10% of auto and 10x
        new_zoom = max(auto_scale * 0.1, min(auto_scale * 10, new_zoom))
        self._zoom = new_zoom
        self._update_preview()
        pct = int(self._zoom / auto_scale * 100)
        self.status.config(text=f"Zoom: {pct}% (scroll to zoom, drag to pan, "
                           "double-click to reset)")

    def _on_mousewheel(self, event):
        """Handle MouseWheel event (Windows/macOS style)."""
        if event.delta > 0:
            self._zoom_preview(1.2)
        else:
            self._zoom_preview(0.8)

    def _zoom_reset(self):
        """Reset to auto-fit zoom."""
        self._zoom = 0.0
        self._pan_x = 0
        self._pan_y = 0
        self._update_preview()
        self.status.config(text="Zoom reset to fit.")

    def _pan_start(self, event):
        """Start drag panning."""
        self._drag_start = (event.x, event.y)

    def _pan_move(self, event):
        """Pan the preview by dragging."""
        if self._drag_start is None:
            return
        if self._zoom <= 0:
            return  # no panning in auto-fit mode
        dx = event.x - self._drag_start[0]
        dy = event.y - self._drag_start[1]
        self._drag_start = (event.x, event.y)
        # Convert screen delta to image-pixel delta
        scale = self._zoom if self._zoom > 0 else self._get_auto_scale()
        self._pan_x -= dx / scale
        self._pan_y -= dy / scale
        self._update_preview()

    def _update_preview(self, _event=None):
        """Redraw the preview image scaled to fit the current canvas size."""
        if not hasattr(self, "_preview_source") or self._preview_source is None:
            return

        pil_image = self._preview_source
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 10 or ch < 10:
            return

        iw, ih = pil_image.size

        # Determine scale
        if self._zoom > 0:
            scale = self._zoom
        else:
            scale = min(cw / iw, ch / ih, 1.0)

        new_w = max(1, int(iw * scale))
        new_h = max(1, int(ih * scale))

        # Scale the image
        resized = pil_image.resize((new_w, new_h), Image.LANCZOS)

        # Determine the visible crop region if zoomed in
        if new_w > cw or new_h > ch:
            # Center of view in image-pixel coords
            cx = iw / 2 + self._pan_x
            cy = ih / 2 + self._pan_y

            # Clamp center so we don't pan past edges
            half_view_w = cw / scale / 2
            half_view_h = ch / scale / 2
            cx = max(half_view_w, min(iw - half_view_w, cx))
            cy = max(half_view_h, min(ih - half_view_h, cy))
            self._pan_x = cx - iw / 2
            self._pan_y = cy - ih / 2

            # Crop region in the resized image
            crop_x = int((cx - half_view_w) * scale)
            crop_y = int((cy - half_view_h) * scale)
            crop_x = max(0, min(new_w - cw, crop_x))
            crop_y = max(0, min(new_h - ch, crop_y))
            resized = resized.crop((crop_x, crop_y,
                                    crop_x + cw, crop_y + ch))
            disp_w, disp_h = resized.size
        else:
            disp_w, disp_h = new_w, new_h

        # Composite onto checkerboard to show transparency
        display = self._make_checkerboard(disp_w, disp_h, 12)
        display.paste(resized, (0, 0), resized)

        self._tk_photo = ImageTk.PhotoImage(display)
        self.canvas.delete("all")
        self.canvas.create_image(cw // 2, ch // 2, image=self._tk_photo,
                                 anchor=tk.CENTER)

    @staticmethod
    def _make_checkerboard(w: int, h: int, sq: int) -> Image.Image:
        """Create a checkerboard pattern using NumPy (fast)."""
        xs = np.arange(w) // sq
        ys = np.arange(h) // sq
        grid = (xs[np.newaxis, :] + ys[:, np.newaxis]) % 2
        c1, c2 = np.array([200, 200, 200]), np.array([240, 240, 240])
        img_arr = np.where(grid[:, :, np.newaxis] == 0, c1, c2).astype(np.uint8)
        return Image.fromarray(img_arr, "RGB")


def main():
    parser = argparse.ArgumentParser(description="Sticker Maker - Cricut Print-Then-Cut")
    parser.add_argument("-v", "--verbose", action="count", default=0,
                        help="Increase output verbosity (-v for info, -vv for debug)")
    parser.add_argument("-q", "--quiet", action="store_true",
                        help="Suppress all output except errors")
    args = parser.parse_args()

    if args.quiet:
        level = logging.ERROR
    elif args.verbose >= 2:
        level = logging.DEBUG
    elif args.verbose == 1:
        level = logging.INFO
    else:
        level = logging.WARNING

    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")

    root = tk.Tk()
    StickerMaker(root)
    root.mainloop()


if __name__ == "__main__":
    main()
