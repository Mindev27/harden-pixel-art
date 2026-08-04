#!/usr/bin/env python3
"""Build and audit strict native-resolution pixel assets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, UnidentifiedImageError


REPORT_VERSION = 1
EXIT_PASS = 0
EXIT_CONTRACT = 1
EXIT_ERROR = 2


class PixelArtError(Exception):
    """Raised for invalid input or an unreadable asset."""


def _pixel_data(image: Image.Image) -> list[Any]:
    """Return flat pixel data across supported Pillow versions."""
    flattened = getattr(image, "get_flattened_data", None)
    if flattened is not None:
        return list(flattened())
    return list(image.getdata())


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be a positive integer")
    return parsed


def _byte_value(value: str) -> int:
    parsed = int(value)
    if not 0 <= parsed <= 255:
        raise argparse.ArgumentTypeError("value must be between 0 and 255")
    return parsed


def _load_rgba(path: Path) -> tuple[Image.Image, str | None]:
    try:
        with Image.open(path) as opened:
            opened.load()
            return opened.convert("RGBA"), opened.format
    except (OSError, UnidentifiedImageError) as exc:
        raise PixelArtError(f"cannot read image {path}: {exc}") from exc


def _resize_native(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    if image.size == size:
        return image.convert("RGBA")
    resampling = (
        Image.Resampling.BOX
        if image.width >= size[0] and image.height >= size[1]
        else Image.Resampling.NEAREST
    )
    premultiplied = image.convert("RGBa")
    return premultiplied.resize(size, resampling).convert("RGBA")


def _binarize_alpha(image: Image.Image, threshold: int) -> Image.Image:
    cleaned: list[tuple[int, int, int, int]] = []
    for red, green, blue, alpha in _pixel_data(image):
        if alpha < threshold:
            cleaned.append((0, 0, 0, 0))
        else:
            cleaned.append((red, green, blue, 255))
    result = Image.new("RGBA", image.size)
    result.putdata(cleaned)
    return result


def _quantize_visible(image: Image.Image, max_colors: int) -> Image.Image:
    pixels = _pixel_data(image)
    visible_rgb = [(red, green, blue) for red, green, blue, alpha in pixels if alpha == 255]
    unique = set(visible_rgb)
    if len(unique) <= max_colors:
        return image
    strip = Image.new("RGB", (len(visible_rgb), 1))
    strip.putdata(visible_rgb)
    indexed = strip.quantize(
        colors=max_colors,
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE,
    )
    palette = indexed.getpalette()
    mapped_visible: list[tuple[int, int, int]] = []
    for index in _pixel_data(indexed):
        offset = int(index) * 3
        mapped_visible.append(tuple(palette[offset : offset + 3]))
    mapped_iter = iter(mapped_visible)
    output: list[tuple[int, int, int, int]] = []
    for red, green, blue, alpha in pixels:
        if alpha == 0:
            output.append((0, 0, 0, 0))
        else:
            mapped = next(mapped_iter)
            output.append((*mapped, 255))
    result = Image.new("RGBA", image.size)
    result.putdata(output)
    return result


def normalize_image(
    source: Image.Image,
    *,
    width: int,
    height: int,
    max_colors: int,
    alpha_threshold: int,
) -> Image.Image:
    """Normalize an image to the hard native pixel contract."""
    if max_colors > 256:
        raise PixelArtError("max colors cannot exceed 256")
    resized = _resize_native(source.convert("RGBA"), (width, height))
    binary = _binarize_alpha(resized, alpha_threshold)
    return _quantize_visible(binary, max_colors)


def _check(name: str, passed: bool, expected: Any, actual: Any) -> dict[str, Any]:
    return {
        "name": name,
        "passed": passed,
        "expected": expected,
        "actual": actual,
    }


def audit_image(
    native_path: Path,
    *,
    width: int,
    height: int,
    max_colors: int,
    preview_path: Path | None = None,
    scale: int | None = None,
) -> dict[str, Any]:
    """Reopen files from disk and independently verify hard invariants."""
    native, native_format = _load_rgba(native_path)
    pixels = _pixel_data(native)
    alpha_values = sorted({alpha for _, _, _, alpha in pixels})
    visible_colors = sorted(
        {(red, green, blue) for red, green, blue, alpha in pixels if alpha == 255}
    )
    transparent_rgb_nonzero = sum(
        1
        for red, green, blue, alpha in pixels
        if alpha == 0 and (red != 0 or green != 0 or blue != 0)
    )
    visible_pixels = sum(1 for _, _, _, alpha in pixels if alpha == 255)

    checks = [
        _check("png_format", native_format == "PNG", "PNG", native_format),
        _check("native_dimensions", native.size == (width, height), [width, height], list(native.size)),
        _check("binary_alpha", set(alpha_values).issubset({0, 255}), [0, 255], alpha_values),
        _check("transparent_rgb_zero", transparent_rgb_nonzero == 0, 0, transparent_rgb_nonzero),
        _check("visible_color_limit", len(visible_colors) <= max_colors, f"<= {max_colors}", len(visible_colors)),
        _check("nonempty", visible_pixels > 0, "> 0 visible pixels", visible_pixels),
    ]

    preview_metrics: dict[str, Any] | None = None
    if preview_path is not None:
        if scale is None:
            raise PixelArtError("preview audit requires an integer scale")
        preview, preview_format = _load_rgba(preview_path)
        expected_size = (width * scale, height * scale)
        expected_preview = native.resize(expected_size, Image.Resampling.NEAREST)
        exact_match = _pixel_data(preview) == _pixel_data(expected_preview)
        checks.extend(
            [
                _check("preview_png_format", preview_format == "PNG", "PNG", preview_format),
                _check("preview_dimensions", preview.size == expected_size, list(expected_size), list(preview.size)),
                _check("preview_nearest_exact", exact_match, True, exact_match),
            ]
        )
        preview_metrics = {"path": str(preview_path), "scale": scale}

    passed = all(item["passed"] for item in checks)
    return {
        "report_version": REPORT_VERSION,
        "status": "PASS" if passed else "FAIL",
        "asset": str(native_path),
        "contract": {
            "width": width,
            "height": height,
            "max_visible_colors": max_colors,
            "binary_alpha": True,
        },
        "metrics": {
            "visible_colors": len(visible_colors),
            "visible_pixels": visible_pixels,
            "alpha_values": alpha_values,
            "preview": preview_metrics,
        },
        "checks": checks,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_asset(args: argparse.Namespace) -> int:
    if args.colors > 256:
        raise PixelArtError("max colors cannot exceed 256")
    source_path = Path(args.input)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    source_copy = output_dir / "source.png"
    native_path = output_dir / "native.png"
    preview_path = output_dir / f"preview-x{args.scale}.png"
    report_path = output_dir / "report.json"

    source, _ = _load_rgba(source_path)
    normalized = normalize_image(
        source,
        width=args.width,
        height=args.height,
        max_colors=args.colors,
        alpha_threshold=args.alpha_threshold,
    )
    normalized.save(native_path, format="PNG")
    preview_size = (args.width * args.scale, args.height * args.scale)
    normalized.resize(preview_size, Image.Resampling.NEAREST).save(preview_path, format="PNG")
    source.save(source_copy, format="PNG")

    report = audit_image(
        native_path,
        width=args.width,
        height=args.height,
        max_colors=args.colors,
        preview_path=preview_path,
        scale=args.scale,
    )
    report["operation"] = "build"
    report["source"] = str(source_path)
    report["alpha_threshold"] = args.alpha_threshold
    _write_json(report_path, report)
    print(json.dumps(report, sort_keys=True))
    return EXIT_PASS if report["status"] == "PASS" else EXIT_CONTRACT


def audit_asset(args: argparse.Namespace) -> int:
    if args.colors > 256:
        raise PixelArtError("max colors cannot exceed 256")
    report = audit_image(
        Path(args.input),
        width=args.width,
        height=args.height,
        max_colors=args.colors,
        preview_path=Path(args.preview) if args.preview else None,
        scale=args.scale,
    )
    report["operation"] = "audit"
    if args.report:
        _write_json(Path(args.report), report)
    print(json.dumps(report, sort_keys=True))
    return EXIT_PASS if report["status"] == "PASS" else EXIT_CONTRACT


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pixelart",
        description="Build and audit strict native-resolution pixel assets.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="normalize a precursor and audit the outputs")
    build.add_argument("input")
    build.add_argument("--width", type=_positive_int, required=True)
    build.add_argument("--height", type=_positive_int, required=True)
    build.add_argument("--colors", type=_positive_int, required=True)
    build.add_argument("--alpha-threshold", type=_byte_value, default=128)
    build.add_argument("--scale", type=_positive_int, default=8)
    build.add_argument("--output-dir", required=True)
    build.set_defaults(handler=build_asset)

    audit = subparsers.add_parser("audit", help="independently audit a native PNG")
    audit.add_argument("input")
    audit.add_argument("--preview")
    audit.add_argument("--width", type=_positive_int, required=True)
    audit.add_argument("--height", type=_positive_int, required=True)
    audit.add_argument("--colors", type=_positive_int, required=True)
    audit.add_argument("--scale", type=_positive_int)
    audit.add_argument("--report")
    audit.set_defaults(handler=audit_asset)
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = create_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        return int(args.handler(args))
    except PixelArtError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
