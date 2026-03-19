# Sticker Maker

A Python desktop tool for creating print-then-cut PNGs for Cricut Design Space.

Takes a logo or image, removes the background, builds a smooth rounded "sticker bubble" silhouette around the visible artwork, and exports a single transparent PNG. The transparency boundary defines the Cricut cut path — no separate SVG needed.

## Requirements

- Python 3.10+
- pipenv

## Installation

```bash
cd sticker_fixes
pipenv install pillow opencv-python numpy
```

### Additional Packages

On some systems you may need to install additional dependencies for OpenCV or Tkinter to work properly:

**Debian/Ubuntu:**
```bash
sudo apt install python3-tk
```

**Fedora:**
```bash
sudo dnf install python3-tkinter
```

**Note:** The OpenCV PyPI package is `opencv-python`, not `cv2`. If you get `ModuleNotFoundError: No module named 'cv2'`, run:
```bash
pipenv install opencv-python
```

## Usage

```bash
pipenv run python3 sticker_maker.py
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
2. Adjust sliders to taste
3. Click **Process**
4. **File > Export PNG** (Ctrl+E) — save the final transparent PNG
5. Import the PNG into Cricut Design Space as a print-then-cut image

## Controls

| Slider | Default | Description |
|--------|---------|-------------|
| BG Tolerance | 30 | How aggressively the background is removed. Raise for light gray backgrounds. |
| Border Size | 40 | Pixel thickness of the sticker bubble border around the artwork. |
| Merge Strength | 30 | Closes gaps between nearby elements (icon + text). Raise if they get separate bubbles. |
| Smoothing | 25 | Softens jagged edges on the bubble outline. |
| Corner Rounding | 15 | Rounds off sharp corners for a more natural bubble shape. |
| Min Hole Size | 500 | Interior holes smaller than this (in pixels) are filled in. |

## Presets and Defaults

- **Settings > Save Preset** (Ctrl+S) — save current slider values to a JSON file
- **Settings > Load Preset** (Ctrl+L) — load a preset, applying only matching keys
- **Settings > Save as Defaults** — writes `sticker_defaults.json`, used on every launch
- **Settings > Reset to Defaults** — restores values from `sticker_defaults.json` or built-in defaults

Preset files are simple JSON and forward-compatible — missing keys are ignored, so older presets work with newer versions of the tool.

## License

Internal use.
