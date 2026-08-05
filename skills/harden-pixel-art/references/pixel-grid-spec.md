# PixelGridSpec v1

Use this format as the editable source for one static native pixel asset.

```json
{
  "format": "pixel-grid-spec",
  "version": 1,
  "width": 8,
  "height": 8,
  "max_visible_colors": 3,
  "palette": [
    "#00000000",
    "#20262a",
    "#b77a32",
    "#d7d4a8"
  ],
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

## Required fields

- `format`: exactly `pixel-grid-spec`.
- `version`: integer `1`.
- `width`, `height`: integers from 1 through 512.
- `max_visible_colors`: integer from 1 through 36. Transparent entries do not
  count as visible colors.
- `palette`: 1 through 36 unique colors. Use `#RRGGBB` for opaque colors or
  `#RRGGBBAA` with alpha `00` or `ff`. Transparency must be exactly
  `#00000000`.
- `rows`: exactly `height` strings, each containing exactly `width` symbols.

Grid symbols map to palette entries in this order:

```text
0123456789abcdefghijklmnopqrstuvwxyz
```

For example, `a` selects palette entry 10. Use lowercase grid symbols. A row
must not contain a symbol whose palette entry is missing.

Extra top-level metadata is allowed, but the renderer ignores it.

## Authoring sequence

1. Fill all rows with the transparent index.
2. Draw the outer silhouette with one dark opaque index.
3. Fill primary material clusters.
4. Add only identity-critical internal features.
5. Add highlights last and remove isolated noise.
6. Render and inspect the enlarged preview after each meaningful revision.

The JSON is the editable source. Never edit the enlarged preview and never use
it as the native asset.
