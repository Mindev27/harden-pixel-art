---
name: harden-pixel-art
description: Generate or normalize AI-created pixel-art-like images and action strips into strict native-resolution PNG game assets with exact dimensions, limited colors, binary alpha, locked idle frames, shared animation palettes, nearest-neighbor previews, and fail-closed audit reports. Use when Codex creates sprites, icons, tiles, sprite sheets, idle loops, wing flaps, mining actions, or other pixel graphics that must satisfy real raster constraints instead of merely looking pixelated.
---

# Harden Pixel Art

Treat every generated image as a precursor. Never deliver it as the final game
asset without running the bundled hardener and reading its report.

## Workflow

1. Resolve the requested native width, height, maximum visible colors, alpha
   threshold, and integer preview scale. Default to `32x32`, 16 colors, alpha
   threshold 128, and scale 8 when the user leaves them unspecified.
2. For a static asset, generate one source image and run `scripts/pixelart.py
   build`.
3. For animation, first approve and audit one native idle PNG. Plan the poses,
   generate the complete equal-cell action strip in one request, and run
   `scripts/pixelart.py animate`. Do not generate frames independently unless
   the user accepts identity drift.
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

## Animate

```bash
python scripts/pixelart.py animate STRIP \
  --idle IDLE \
  --frame-count 8 \
  --columns 8 \
  --width 32 \
  --height 32 \
  --colors 16 \
  --fps 10 \
  --scale 8 \
  --return-to-idle \
  --output-dir OUTPUT
```

Use `--loop` for cycles such as idle or wing flaps. Use `--return-to-idle` for
one-shot actions that recover to the approved pose. Require the generated first
frame to match the idle pixels exactly. Treat `motion_warnings` as visual-review
prompts rather than hard failures.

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
