# Sticker Maker

A Python desktop tool for creating print-then-cut PNGs for Cricut Design Space.

Takes a logo or image, removes the background, builds a smooth rounded "sticker bubble" silhouette around the visible artwork, and exports a single transparent PNG. The transparency boundary defines the Cricut cut path — no separate SVG needed.

## Installation

### Option 1: Standalone executable (recommended for end users)

Build a single-file executable with no Python dependency:

```bash
cd sticker_fixes
pipenv install
pipenv run pyinstaller --clean sticker_maker.spec
```

Install to `/opt` and add to the application menu:

```bash
sudo ./install.sh
```

Then launch "Sticker Maker" from your application menu, or run directly:

```bash
/opt/sticker-maker/sticker-maker
```

### Option 2: Run from source (for development)

Requires Python 3.10+ and pipenv.

```bash
cd sticker_fixes
pipenv install pillow opencv-python-headless numpy
pipenv run python3 sticker_maker.py
```

### Additional Packages

On some systems you may need to install Tkinter separately:

**Debian/Ubuntu:**
```bash
sudo apt install python3-tk
```

**Fedora:**
```bash
sudo dnf install python3-tkinter
```

**Note:** The OpenCV PyPI package is `opencv-python-headless` (or `opencv-python`), not `cv2`. If you get `ModuleNotFoundError: No module named 'cv2'`, run:
```bash
pipenv install opencv-python-headless
```

## Usage

From source:
```bash
pipenv run python3 sticker_maker.py
```

Installed:
```bash
/opt/sticker-maker/sticker-maker
```

### Command-line options

| Flag | Effect |
|------|--------|
| (none) | Warnings only |
| `-v` | Info-level logging |
| `-vv` | Debug-level logging (pipeline step details) |
| `-q` | Errors only |

## Workflow

1. **File > Open Image** (Ctrl+O) — load a PNG, JPG, or WebP
2. Click **Auto** to estimate settings, or adjust sliders manually
3. Click **Process** (or **Auto+Process** / Ctrl+P for one click)
4. Try **Compare** to see all pipelines side-by-side, click a tile to select
5. **File > Export PNG** (Ctrl+E) — save the final transparent PNG
6. Import the PNG into Cricut Design Space as a print-then-cut image

Works over X forwarding — run on a remote machine and see the GUI on your local display.

## Pipelines

Six processing strategies are available via the Pipeline dropdown. Each uses the same slider values but applies them differently.

| Pipeline | Merge Method | Smoothing | Best For |
|----------|-------------|-----------|----------|
| **Hull + Fillet** | Dilate/contour hull | De-jag + corner fillet arcs | Logos with icon + text, clean backgrounds |
| **Hull + Blur** | Dilate/contour hull | Gaussian blur + morph rounding | Soft bubble look with hull-based merging |
| **Classic** | Morphological close | Gaussian blur + morph rounding | Simple shapes, softer outlines |
| **Morph + Fillet** | Morphological close | De-jag + corner fillet arcs | When hull is too aggressive but you want clean corners |
| **Convex Wrap** | Convex hull | Gaussian blur | Smoothest possible shape, compact logos |
| **Tight Outline** | Minimal close | De-jag + corner fillet arcs | Cut line close to artwork, minimal border |

### Comparison View

Click **Compare** to open a window showing all 6 pipelines rendered side-by-side with your current slider settings. The current pipeline is highlighted in green. Click any tile to select that pipeline, then **Process** to apply it.

### Adding New Pipelines

Add a method named `_pipeline_yourname(self, p)` that accepts a params dict and returns a bubble mask. Register it in the `PIPELINES` dict. The common helpers (`_build_foreground`, `_apply_border`, `_concave_hull_mask`, `_smooth_mask`, `_fill_holes`) handle the boilerplate.

## Controls

| Slider | Default | Description |
|--------|---------|-------------|
| BG Tolerance | 30 | How aggressively the background is removed. Raise for light gray backgrounds. |
| Border Size | 40 | Pixel thickness of the sticker bubble border around the artwork. |
| Merge Strength | 30 | Hull tightness for merging elements (icon + text). Higher bridges larger gaps. |
| Smoothing | 25 | Controls polygon simplification / blur strength depending on pipeline. |
| Corner Rounding | 15 | Fillet arc radius or morph rounding kernel size depending on pipeline. |
| Min Hole Size | 500 | Interior holes smaller than this (in pixels) are filled in. |

### Auto-Estimation

Click **Auto** to analyze the loaded image and set all sliders automatically based on:
- Background color uniformity (tolerance)
- Nearest-neighbor gaps between components (merge strength)
- Image dimensions (border, smoothing, rounding scaled to shorter side)

**Auto+Process** (Ctrl+P) runs both in one step.

## Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| Ctrl+O | Open image |
| Ctrl+E | Export PNG |
| Ctrl+P | Auto + Process |
| Ctrl+L | Load preset |
| Ctrl+S | Save preset |
| Ctrl+X | Exit |

## Presets and Defaults

- **Settings > Save Preset** (Ctrl+S) — save current slider values and pipeline to a JSON file
- **Settings > Load Preset** (Ctrl+L) — load a preset, applying only matching keys
- **Settings > Save as Defaults** — writes `sticker_defaults.json`, used on every launch
- **Settings > Reset to Defaults** — restores values from `sticker_defaults.json` or built-in defaults

Preset files are simple JSON and forward-compatible — missing keys are ignored, so older presets work with newer versions of the tool. Pipeline selection is included in presets.

## Test Samples

The `samples/` directory contains 5 generated test images covering various layouts:

1. Icon above text (star + text, white background)
2. Text only (two lines, light gray background)
3. Circle badge with small text below
4. Wide banner with text above and below
5. Multiple overlapping shapes with text below

## License

Internal use.
