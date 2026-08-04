---
name: harden-pixel-art
description: Generate or normalize AI-created pixel-art-like images into strict native-resolution PNG game assets with exact dimensions, limited visible colors, binary alpha, transparent-RGB cleanup, nearest-neighbor previews, and fail-closed audit reports. Use when Codex creates sprites, icons, tiles, or other pixel graphics that must satisfy real raster constraints instead of merely looking pixelated.
---

# Harden Pixel Art

Treat every generated image as a precursor. Never deliver it as the final game
asset without running the bundled hardener and reading its report.

## Workflow

1. Resolve the requested native width, height, maximum visible colors, alpha
   threshold, and integer preview scale. Default to `32x32`, 16 colors, alpha
   threshold 128, and scale 8 when the user leaves them unspecified.
2. Generate or obtain one source image. Preserve it as `source.png`.
3. Run `scripts/pixelart.py build` with the resolved contract.
4. Require exit code 0 and `status: PASS` in `report.json`.
5. Inspect both `native.png` and the enlarged preview for silhouette and semantic
   quality. Do not claim that mechanical validation proves artistic quality.
6. Regenerate the precursor when visual quality is unacceptable. Do not bypass,
   weaken, or hand-edit the audit report.
7. Deliver the native PNG as the authoritative asset. Label the enlarged file as
   a preview only.

## Build

```bash
python scripts/pixelart.py build SOURCE \
  --width 32 \
  --height 32 \
  --colors 16 \
  --alpha-threshold 128 \
  --scale 8 \
  --output-dir OUTPUT
```

## Independent audit

```bash
python scripts/pixelart.py audit NATIVE \
  --preview PREVIEW \
  --width 32 \
  --height 32 \
  --colors 16 \
  --scale 8 \
  --report REPORT
```

Treat any nonzero exit code as a failed hard contract. Do not promote or copy a
failed asset into a game asset directory.

## Hard boundaries

- Do not use bilinear, bicubic, Lanczos, or fractional scaling for previews.
- Do not count fully transparent pixels as visible palette colors.
- Do not accept partial alpha or nonzero RGB hidden under full transparency.
- Do not present a high-resolution preview as the native source asset.
- Do not describe motion quality, silhouettes, or pixel-cluster aesthetics as
  mechanically guaranteed.
