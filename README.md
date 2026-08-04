# Harden Pixel Art

Turn AI-generated pixel-art-like images into verifiable native-resolution PNG
assets. The image model produces a precursor; local code owns the final pixels.

## Guarantees

- exact native dimensions;
- a maximum visible-color count;
- alpha values restricted to `0` or `255`;
- zero RGB values in fully transparent pixels;
- integer nearest-neighbor previews;
- a machine-readable PASS/FAIL report;
- a nonzero exit code when a hard contract fails.

The project guarantees raster constraints, not artistic quality or natural
animation. Visual review remains a separate gate.

## Quick start

```bash
uv sync

uv run python skills/harden-pixel-art/scripts/pixelart.py build source.png \
  --width 32 \
  --height 32 \
  --colors 16 \
  --scale 8 \
  --output-dir output
```

The build writes:

```text
output/
├── source.png
├── native.png
├── preview-x8.png
└── report.json
```

Audit an existing native asset and its preview independently:

```bash
uv run python skills/harden-pixel-art/scripts/pixelart.py audit output/native.png \
  --preview output/preview-x8.png \
  --width 32 \
  --height 32 \
  --colors 16 \
  --scale 8 \
  --report output/audit.json
```

## Design

The Codex Skill orchestrates image generation and review. The bundled Python
script is the deterministic trust boundary. It has no image-provider SDK and
does not depend on another pixel-art project.

```text
image generator -> source.png -> build -> native.png -> independent audit
                                                        |
                                                        +-> PASS only
```

Runtime dependencies are intentionally limited to Pillow. The CLI uses only
Python's standard library otherwise.

## Development

```bash
uv run python -m unittest discover -s tests -v
python /path/to/skill-creator/scripts/quick_validate.py skills/harden-pixel-art
```

Animation support will build on the same raster contract with locked idle
frames, shared palettes, fixed anchors, sprite sheets, and motion warnings.

## License

MIT
