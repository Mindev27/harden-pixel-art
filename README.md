# Harden Pixel Art

Author pixel assets as explicit grids, render them into native-resolution PNGs,
and reject outputs that violate the raster contract. Code owns every final
pixel; image generation is optional reference material, not the trust boundary.

## Guarantees

- exact native dimensions;
- one declared grid symbol per native pixel;
- a maximum visible-color count;
- alpha values restricted to `0` or `255`;
- zero RGB values in fully transparent pixels;
- integer nearest-neighbor previews;
- independent animation deltas from an immutable base grid;
- exact first-frame and optional last-frame base locks;
- a machine-readable PASS/FAIL report;
- a nonzero exit code when a hard contract fails.

The project guarantees raster constraints, not artistic quality. Visual review
remains a separate gate.

## Quick start: author a grid

Create a `sprite.json` PixelGridSpec:

```json
{
  "format": "pixel-grid-spec",
  "version": 1,
  "width": 8,
  "height": 8,
  "max_visible_colors": 3,
  "palette": ["#00000000", "#20262a", "#b77a32", "#d7d4a8"],
  "rows": [
    "00011000",
    "00122100",
    "01233210",
    "01222210",
    "00122100",
    "00100100",
    "01000010",
    "00000000"
  ]
}
```

```bash
uv sync

uv run python skills/harden-pixel-art/scripts/pixelart.py render sprite.json \
  --scale 8 \
  --output-dir output
```

The renderer validates the spec before writing:

```text
output/
├── spec.json
├── native.png
├── preview-x8.png
├── review-x8.png
└── report.json
```

Malformed rows, missing palette entries, partial alpha, hidden RGB under
transparency, and excessive colors fail closed. The report also includes
non-blocking visual warnings for edge contact, isolated pixels, and fragmented
silhouettes. `review-x8.png` composites the sprite over a checkerboard without
changing the authoritative transparent preview.

Try the bundled example:

```bash
uv run python skills/harden-pixel-art/scripts/pixelart.py render \
  examples/pickaxe-16.json \
  --scale 16 \
  --output-dir output/pickaxe
```

Audit an existing native asset and its preview independently:

```bash
uv run python skills/harden-pixel-art/scripts/pixelart.py audit output/native.png \
  --preview output/preview-x8.png \
  --width 8 \
  --height 8 \
  --colors 3 \
  --scale 8 \
  --report output/audit.json
```

## Existing bitmap compatibility

`build` remains available for normalizing existing images. It guarantees the
raster contract, not attractive pixel clusters or preservation of detail.

```bash
uv run python skills/harden-pixel-art/scripts/pixelart.py build source.png \
  --width 64 \
  --height 64 \
  --colors 32 \
  --scale 4 \
  --output-dir output
```

## Grid-native animation

PixelGridAnimationSpec frames are independent `clear` and `set` patches over
one approved PixelGridSpec base. Frames cannot silently inherit mutations from
the previous frame.

```bash
uv run python skills/harden-pixel-art/scripts/pixelart.py animate-grid \
  examples/pickaxe-glint.animation.json \
  --scale 16 \
  --output-dir output/pickaxe-glint
```

The animation renderer writes native frame PNGs, exact and checkerboard sprite
sheets, transparent and checkerboard GIFs, and `report.json`. The first frame
must match the base exactly. `return_to_base: true` also locks the last frame.

## Legacy bitmap animation

The bitmap-strip animation path enforces layout and raster constraints but does
not guarantee identity or natural motion. It remains available for compatibility
but is not the preferred authoring path.

```bash
uv run python skills/harden-pixel-art/scripts/pixelart.py animate generated-strip.png \
  --idle idle.png \
  --frame-count 8 \
  --columns 8 \
  --width 32 \
  --height 32 \
  --colors 16 \
  --fps 10 \
  --scale 8 \
  --return-to-idle \
  --output-dir output/mining
```

## Design

The Codex Skill authors and visually reviews PixelGridSpec source and structured
animation deltas. The bundled Python script is the deterministic trust boundary.
It has no image-provider SDK and does not depend on another pixel-art project.

```text
request -> PixelGridSpec -> render -> native PNG -> audit -> visual review
              |                                           |
              +-> frame deltas -> animate-grid -> GIF ----+
```

Runtime dependencies are intentionally limited to Pillow. The CLI uses only
Python's standard library otherwise.

## Development

```bash
uv run python -m unittest discover -s tests -v
python /path/to/skill-creator/scripts/quick_validate.py skills/harden-pixel-art
```

## License

MIT
