---
name: harden-pixel-art
description: Author, animate, render, and validate true native-resolution pixel graphics from deterministic PixelGridSpec and PixelGridAnimationSpec files with exact pixel placement, limited palettes, binary alpha, base-locked frame deltas, and nearest-neighbor previews. Use when Codex creates or revises pixel art, sprites, icons, tiles, animation loops, or small game assets that must be real grid-authored pixels rather than AI images that merely look pixelated; also use to audit existing native PNG assets. Treat high-resolution image generation and automatic downscaling as optional reference paths, never as the trusted final output.
---

# Harden Pixel Art

Make code own every final pixel. For 16x16 through 64x64 assets, author a
PixelGridSpec instead of delivering an image-generator output or crushing a
high-resolution picture into the target size.

Read [references/pixel-grid-spec.md](references/pixel-grid-spec.md) before
creating or editing a spec.

## Core workflow

1. Resolve the native width, height, visible-color limit, transparent
   background requirement, and intended canvas occupancy. Default to `32x32`,
   16 visible colors, transparency, and an integer preview scale of 8.
2. Plan a readable silhouette and compact palette. Spend pixels on identity and
   pose before highlights or texture.
3. Write a PixelGridSpec JSON file. Use one grid symbol per native pixel.
4. Run `scripts/pixelart.py render` and require exit code 0 plus `status: PASS`
   in `report.json`.
5. Inspect the checkerboard `review-xN.png` and the exact transparent
   `preview-xN.png`. Read `visual_warnings` in the report, then check silhouette,
   anatomy, negative space, clusters, isolated noise, and canvas occupancy.
6. Edit the grid rows or palette and rerender until the visual gate passes. Do
   not weaken the contract or hand-edit the report.
7. Deliver `native.png` as the authoritative asset. Label the enlarged PNG as a
   preview only and keep the spec as the editable source.

```bash
python scripts/pixelart.py render sprite.json \
  --scale 8 \
  --output-dir output
```

The renderer writes `spec.json`, `native.png`, an exact `preview-xN.png`, a
checkerboard `review-xN.png`, and `report.json`.

## Authoring rules

- Use palette index `0` for `#00000000` when transparency is needed.
- Prefer a few intentional color clusters over scattered single pixels.
- Keep the subject large enough to read while preserving action-safe padding.
- Use palette changes for material separation and lighting, not fake smoothing.
- Remove details that the target resolution cannot represent cleanly.
- Never add antialiasing, partial alpha, gradients, or subpixel coordinates.
- Reject a visually unreadable result even when the mechanical report passes.
- Treat visual warnings as review prompts, not automatic proof of failure.

## Image-generation boundary

Use an image generator only for optional concept, pose, or palette references.
Never promote its bitmap directly to the final asset. Do not claim that prompts
such as `pixel art` or `no anti-aliasing` create a trustworthy native grid.

`build` remains a best-effort compatibility path for existing bitmaps. Clearly
state that it guarantees raster constraints but cannot reconstruct intentional
pixel clusters or preserve excessive detail. Prefer `render` for new assets.

## Existing-asset audit

```bash
python scripts/pixelart.py audit native.png \
  --preview preview-x8.png \
  --width 32 \
  --height 32 \
  --colors 16 \
  --scale 8 \
  --report audit.json
```

Treat any nonzero exit code as a failed hard contract.

## Structured animation workflow

Read
[references/pixel-grid-animation-spec.md](references/pixel-grid-animation-spec.md)
before creating an animation.

1. Approve and retain one static PixelGridSpec as the base.
2. Plan a short pose sequence and fixed timing.
3. Author each frame as an independent `clear`/`set` delta from the base. Never
   inherit changes from the previous frame.
4. Keep the first frame base-locked. Use `return_to_base` for one-shot actions
   that must recover to idle.
5. Run `animate-grid`, require `status: PASS`, and inspect `review.gif`, the
   review sheet, per-frame visual warnings, and motion warnings.
6. Revise delta coordinates until motion and identity pass visual review.

```bash
python scripts/pixelart.py animate-grid animation.json \
  --scale 8 \
  --output-dir output
```

The renderer writes base-locked frame PNGs, exact and checkerboard sheets,
transparent and checkerboard GIFs, and a report.

Treat the older bitmap-strip `animate` command as a compatibility experiment.
Do not use it to promise identity preservation or natural motion.

## Hard boundaries

- Do not use bilinear, bicubic, Lanczos, or fractional preview scaling.
- Do not count transparent pixels as visible palette colors.
- Do not accept partial alpha or hidden RGB under transparency.
- Do not describe mechanical validation as proof of artistic quality.
- Do not silently increase resolution or palette size to force a pass.
