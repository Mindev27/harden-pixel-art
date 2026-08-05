# PixelGridAnimationSpec v1

Use this format only after approving a static PixelGridSpec base asset. Every
frame starts from the unchanged base and applies its own independent delta.
Frames never inherit changes from the previous frame.

```json
{
  "format": "pixel-grid-animation-spec",
  "version": 1,
  "base": "sprite.json",
  "columns": 4,
  "loop": true,
  "return_to_base": true,
  "frames": [
    {
      "name": "base",
      "duration_ms": 120,
      "clear": [],
      "set": []
    },
    {
      "name": "move",
      "duration_ms": 100,
      "clear": [[8, 12]],
      "set": [[8, 10, "3"]]
    },
    {
      "name": "return",
      "duration_ms": 120,
      "clear": [],
      "set": []
    }
  ]
}
```

## Required fields

- `format`: exactly `pixel-grid-animation-spec`.
- `version`: integer `1`.
- `base`: path to a PixelGridSpec JSON file, resolved relative to the animation
  spec. Base palette entry 0 must be `#00000000`.
- `columns`: output sprite-sheet columns from 1 through the frame count.
- `loop`: boolean. When true, GIF previews loop.
- `return_to_base`: boolean. When true, the last frame must resolve exactly to
  the base.
- `frames`: 2 through 12 frame objects.

Each frame requires `duration_ms` from 20 through 10000 and accepts an optional
`name`. `clear` and `set` default to empty arrays.

## Delta operations

- `clear`: `[x, y]` makes the coordinate transparent.
- `set`: `[x, y, symbol]` assigns a nontransparent base-palette symbol.
- Coordinates start at `[0, 0]` in the top-left.
- A coordinate may be modified at most once per frame.
- Use `clear`, not palette symbol `0`, to remove a pixel.
- The first frame must resolve exactly to the base.

Keep deltas small enough to preserve identity, but redraw all pixels required by
the pose. Inspect both per-frame review metrics and motion warnings. Mechanical
delta validation does not prove that the animation is natural.
