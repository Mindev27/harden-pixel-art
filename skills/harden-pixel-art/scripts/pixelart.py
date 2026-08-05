#!/usr/bin/env python3
"""Build and audit strict native-resolution pixel assets."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageDraw, UnidentifiedImageError


REPORT_VERSION = 1
EXIT_PASS = 0
EXIT_CONTRACT = 1
EXIT_ERROR = 2
GRID_FORMAT = "pixel-grid-spec"
GRID_VERSION = 1
GRID_ANIMATION_FORMAT = "pixel-grid-animation-spec"
GRID_ANIMATION_VERSION = 1
GRID_SYMBOLS = "0123456789abcdefghijklmnopqrstuvwxyz"
GRID_MAX_DIMENSION = 512


class PixelArtError(Exception):
    """Raised for invalid input or an unreadable asset."""


def _grid_int(payload: dict[str, Any], key: str, *, maximum: int) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise PixelArtError(f"grid spec {key} must be an integer")
    if not 1 <= value <= maximum:
        raise PixelArtError(f"grid spec {key} must be between 1 and {maximum}")
    return value


def _parse_grid_color(value: Any, index: int) -> tuple[int, int, int, int]:
    if not isinstance(value, str) or re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value) is None:
        raise PixelArtError(
            f"grid palette entry {index} must be #RRGGBB or #RRGGBBAA"
        )
    red = int(value[1:3], 16)
    green = int(value[3:5], 16)
    blue = int(value[5:7], 16)
    alpha = int(value[7:9], 16) if len(value) == 9 else 255
    if alpha not in {0, 255}:
        raise PixelArtError(f"grid palette entry {index} must use binary alpha")
    if alpha == 0 and (red, green, blue) != (0, 0, 0):
        raise PixelArtError(
            f"grid palette entry {index} must use #00000000 for transparency"
        )
    return red, green, blue, alpha


def load_grid_spec(path: Path) -> tuple[dict[str, Any], Image.Image, int]:
    """Load and validate a PixelGridSpec, then render its native pixels."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PixelArtError(f"cannot read grid spec {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PixelArtError("grid spec root must be an object")
    if payload.get("format") != GRID_FORMAT:
        raise PixelArtError(f"grid spec format must be {GRID_FORMAT!r}")
    if payload.get("version") != GRID_VERSION:
        raise PixelArtError(f"grid spec version must be {GRID_VERSION}")

    width = _grid_int(payload, "width", maximum=GRID_MAX_DIMENSION)
    height = _grid_int(payload, "height", maximum=GRID_MAX_DIMENSION)
    max_visible_colors = _grid_int(
        payload,
        "max_visible_colors",
        maximum=len(GRID_SYMBOLS),
    )

    raw_palette = payload.get("palette")
    if not isinstance(raw_palette, list) or not raw_palette:
        raise PixelArtError("grid spec palette must be a nonempty array")
    if len(raw_palette) > len(GRID_SYMBOLS):
        raise PixelArtError(
            f"grid spec palette cannot exceed {len(GRID_SYMBOLS)} entries"
        )
    palette = [
        _parse_grid_color(value, index)
        for index, value in enumerate(raw_palette)
    ]
    if len(set(palette)) != len(palette):
        raise PixelArtError("grid spec palette entries must be unique")
    visible_palette_colors = {color[:3] for color in palette if color[3] == 255}
    if len(visible_palette_colors) > max_visible_colors:
        raise PixelArtError("grid spec palette exceeds max_visible_colors")

    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) != height:
        raise PixelArtError(f"grid spec rows must contain exactly {height} strings")
    pixels: list[tuple[int, int, int, int]] = []
    for row_index, row in enumerate(rows):
        if not isinstance(row, str) or len(row) != width:
            raise PixelArtError(
                f"grid spec row {row_index} must contain exactly {width} symbols"
            )
        for column_index, symbol in enumerate(row):
            if symbol not in GRID_SYMBOLS:
                raise PixelArtError(
                    f"grid spec row {row_index} column {column_index} has an invalid symbol"
                )
            palette_index = GRID_SYMBOLS.index(symbol)
            if palette_index >= len(palette):
                raise PixelArtError(
                    f"grid spec row {row_index} column {column_index} references "
                    f"missing palette entry {palette_index}"
                )
            pixels.append(palette[palette_index])

    image = Image.new("RGBA", (width, height))
    image.putdata(pixels)
    return payload, image, max_visible_colors


def _patch_coordinate(
    value: Any,
    *,
    width: int,
    height: int,
    frame_index: int,
    operation: str,
) -> tuple[int, int]:
    if not isinstance(value, list) or len(value) < 2:
        raise PixelArtError(
            f"animation frame {frame_index} {operation} entry must start with [x, y]"
        )
    x, y = value[0], value[1]
    if (
        isinstance(x, bool)
        or isinstance(y, bool)
        or not isinstance(x, int)
        or not isinstance(y, int)
    ):
        raise PixelArtError(
            f"animation frame {frame_index} {operation} coordinates must be integers"
        )
    if not 0 <= x < width or not 0 <= y < height:
        raise PixelArtError(
            f"animation frame {frame_index} {operation} coordinate {(x, y)} is outside the canvas"
        )
    return x, y


def load_grid_animation_spec(path: Path) -> dict[str, Any]:
    """Load a base grid and render independent per-frame pixel deltas."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PixelArtError(f"cannot read grid animation spec {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise PixelArtError("grid animation spec root must be an object")
    if payload.get("format") != GRID_ANIMATION_FORMAT:
        raise PixelArtError(
            f"grid animation spec format must be {GRID_ANIMATION_FORMAT!r}"
        )
    if payload.get("version") != GRID_ANIMATION_VERSION:
        raise PixelArtError(
            f"grid animation spec version must be {GRID_ANIMATION_VERSION}"
        )

    base_value = payload.get("base")
    if not isinstance(base_value, str) or not base_value.strip():
        raise PixelArtError("grid animation spec base must be a relative JSON path")
    base_path = path.parent / base_value
    base_payload, base, max_visible_colors = load_grid_spec(base_path)
    palette = [
        _parse_grid_color(value, index)
        for index, value in enumerate(base_payload["palette"])
    ]
    if palette[0] != (0, 0, 0, 0):
        raise PixelArtError(
            "grid animation base palette entry 0 must be #00000000"
        )

    raw_frames = payload.get("frames")
    if not isinstance(raw_frames, list) or not 2 <= len(raw_frames) <= 12:
        raise PixelArtError("grid animation spec must contain 2 through 12 frames")
    columns = _grid_int(payload, "columns", maximum=len(raw_frames))
    loop = payload.get("loop")
    return_to_base = payload.get("return_to_base")
    if not isinstance(loop, bool):
        raise PixelArtError("grid animation spec loop must be boolean")
    if not isinstance(return_to_base, bool):
        raise PixelArtError("grid animation spec return_to_base must be boolean")

    frames: list[Image.Image] = []
    durations: list[int] = []
    frame_names: list[str | None] = []
    width, height = base.size
    for frame_index, raw_frame in enumerate(raw_frames):
        if not isinstance(raw_frame, dict):
            raise PixelArtError(f"animation frame {frame_index} must be an object")
        duration = raw_frame.get("duration_ms")
        if isinstance(duration, bool) or not isinstance(duration, int):
            raise PixelArtError(
                f"animation frame {frame_index} duration_ms must be an integer"
            )
        if not 20 <= duration <= 10000:
            raise PixelArtError(
                f"animation frame {frame_index} duration_ms must be between 20 and 10000"
            )
        name = raw_frame.get("name")
        if name is not None and not isinstance(name, str):
            raise PixelArtError(f"animation frame {frame_index} name must be a string")

        clear_operations = raw_frame.get("clear", [])
        set_operations = raw_frame.get("set", [])
        if not isinstance(clear_operations, list) or not isinstance(set_operations, list):
            raise PixelArtError(
                f"animation frame {frame_index} clear and set must be arrays"
            )
        frame = base.copy()
        touched: set[tuple[int, int]] = set()
        for operation_index, operation in enumerate(clear_operations):
            if not isinstance(operation, list) or len(operation) != 2:
                raise PixelArtError(
                    f"animation frame {frame_index} clear entry {operation_index} must be [x, y]"
                )
            coordinate = _patch_coordinate(
                operation,
                width=width,
                height=height,
                frame_index=frame_index,
                operation="clear",
            )
            if coordinate in touched:
                raise PixelArtError(
                    f"animation frame {frame_index} modifies coordinate {coordinate} more than once"
                )
            touched.add(coordinate)
            frame.putpixel(coordinate, palette[0])
        for operation_index, operation in enumerate(set_operations):
            if not isinstance(operation, list) or len(operation) != 3:
                raise PixelArtError(
                    f"animation frame {frame_index} set entry {operation_index} must be [x, y, symbol]"
                )
            coordinate = _patch_coordinate(
                operation,
                width=width,
                height=height,
                frame_index=frame_index,
                operation="set",
            )
            symbol = operation[2]
            if not isinstance(symbol, str) or len(symbol) != 1 or symbol not in GRID_SYMBOLS:
                raise PixelArtError(
                    f"animation frame {frame_index} set symbol must be one lowercase grid symbol"
                )
            palette_index = GRID_SYMBOLS.index(symbol)
            if palette_index == 0:
                raise PixelArtError(
                    f"animation frame {frame_index} must use clear for transparent pixels"
                )
            if palette_index >= len(palette):
                raise PixelArtError(
                    f"animation frame {frame_index} references missing palette entry {palette_index}"
                )
            if coordinate in touched:
                raise PixelArtError(
                    f"animation frame {frame_index} modifies coordinate {coordinate} more than once"
                )
            touched.add(coordinate)
            frame.putpixel(coordinate, palette[palette_index])
        frames.append(frame)
        durations.append(duration)
        frame_names.append(name)

    if _pixel_data(frames[0]) != _pixel_data(base):
        raise PixelArtError("grid animation first frame must resolve to the exact base grid")
    if return_to_base and _pixel_data(frames[-1]) != _pixel_data(base):
        raise PixelArtError(
            "grid animation return_to_base requires the last frame to resolve to the base grid"
        )
    return {
        "payload": payload,
        "base_path": base_path,
        "base_payload": base_payload,
        "base": base,
        "frames": frames,
        "durations": durations,
        "frame_names": frame_names,
        "columns": columns,
        "loop": loop,
        "return_to_base": return_to_base,
        "max_visible_colors": max_visible_colors,
    }


def _pixel_data(image: Image.Image) -> list[Any]:
    """Return flat pixel data across supported Pillow versions."""
    flattened = getattr(image, "get_flattened_data", None)
    if flattened is not None:
        return list(flattened())
    return list(image.getdata())


def _checkerboard_review(image: Image.Image, scale: int) -> Image.Image:
    """Return an opaque review preview without changing the exact preview."""
    size = (image.width * scale, image.height * scale)
    enlarged = image.convert("RGBA").resize(size, Image.Resampling.NEAREST)
    background = Image.new("RGBA", size, (224, 224, 224, 255))
    draw = ImageDraw.Draw(background)
    tile = max(4, scale * 2)
    darker = (184, 184, 184, 255)
    for top in range(0, size[1], tile):
        for left in range(0, size[0], tile):
            if ((left // tile) + (top // tile)) % 2:
                draw.rectangle(
                    (left, top, min(left + tile - 1, size[0] - 1), min(top + tile - 1, size[1] - 1)),
                    fill=darker,
                )
    return Image.alpha_composite(background, enlarged).convert("RGB")


def _grid_visual_review(
    image: Image.Image,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Report structural visual heuristics without pretending to judge taste."""
    rgba = image.convert("RGBA")
    visible = {
        (index % rgba.width, index // rgba.width)
        for index, pixel in enumerate(_pixel_data(rgba))
        if pixel[3] == 255
    }
    if not visible:
        return {
            "bounding_box": None,
            "bounding_box_fill_ratio": 0.0,
            "canvas_coverage_ratio": 0.0,
            "connected_components": 0,
            "component_sizes": [],
            "isolated_pixels": 0,
            "edge_contacts": [],
        }, []

    xs = [point[0] for point in visible]
    ys = [point[1] for point in visible]
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    bbox_area = (right - left + 1) * (bottom - top + 1)
    edge_contacts = []
    if left == 0:
        edge_contacts.append("left")
    if right == rgba.width - 1:
        edge_contacts.append("right")
    if top == 0:
        edge_contacts.append("top")
    if bottom == rgba.height - 1:
        edge_contacts.append("bottom")

    remaining = set(visible)
    component_sizes: list[int] = []
    neighbor_offsets = [
        (dx, dy)
        for dy in (-1, 0, 1)
        for dx in (-1, 0, 1)
        if (dx, dy) != (0, 0)
    ]
    while remaining:
        seed = remaining.pop()
        stack = [seed]
        size = 0
        while stack:
            x, y = stack.pop()
            size += 1
            for dx, dy in neighbor_offsets:
                neighbor = (x + dx, y + dy)
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
        component_sizes.append(size)
    component_sizes.sort(reverse=True)
    isolated_pixels = sum(1 for size in component_sizes if size == 1)

    metrics = {
        "bounding_box": [left, top, right + 1, bottom + 1],
        "bounding_box_fill_ratio": round(len(visible) / bbox_area, 6),
        "canvas_coverage_ratio": round(len(visible) / (rgba.width * rgba.height), 6),
        "connected_components": len(component_sizes),
        "component_sizes": component_sizes,
        "isolated_pixels": isolated_pixels,
        "edge_contacts": edge_contacts,
    }
    warnings: list[dict[str, Any]] = []
    if edge_contacts:
        warnings.append(
            {
                "code": "canvas_edge_contact",
                "value": edge_contacts,
                "message": "visible pixels touch the canvas edge; inspect cropping and action-safe padding",
            }
        )
    if isolated_pixels:
        warnings.append(
            {
                "code": "isolated_pixels",
                "value": isolated_pixels,
                "message": "isolated visible pixels may be accidental noise",
            }
        )
    if len(component_sizes) > 4:
        warnings.append(
            {
                "code": "fragmented_silhouette",
                "value": len(component_sizes),
                "message": "many disconnected visible components may weaken the silhouette",
            }
        )
    return metrics, warnings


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


def _split_sheet(
    sheet: Image.Image,
    *,
    columns: int,
    rows: int,
    frame_count: int,
) -> list[Image.Image]:
    if frame_count > columns * rows:
        raise PixelArtError("frame count exceeds the source grid capacity")
    if sheet.width % columns != 0 or sheet.height % rows != 0:
        raise PixelArtError("source sheet dimensions must be divisible by columns and rows")
    cell_width = sheet.width // columns
    cell_height = sheet.height // rows
    frames = []
    for index in range(frame_count):
        column = index % columns
        row = index // columns
        box = (
            column * cell_width,
            row * cell_height,
            (column + 1) * cell_width,
            (row + 1) * cell_height,
        )
        frames.append(sheet.crop(box).convert("RGBA"))
    return frames


def _palette_candidates(
    pixels: list[tuple[int, int, int]],
    limit: int,
) -> list[tuple[int, int, int]]:
    if not pixels or limit < 1:
        return []
    unique = sorted(set(pixels))
    if len(unique) <= limit:
        return unique
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    indexed = strip.quantize(
        colors=limit,
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE,
    )
    palette = indexed.getpalette()
    counts: dict[int, int] = {}
    for raw_index in _pixel_data(indexed):
        index = int(raw_index)
        counts[index] = counts.get(index, 0) + 1
    candidates = []
    for index in sorted(counts, key=lambda item: (-counts[item], item)):
        offset = index * 3
        candidates.append(tuple(palette[offset : offset + 3]))
    return candidates


def _map_to_palette(
    image: Image.Image,
    palette: list[tuple[int, int, int]],
) -> Image.Image:
    if not palette:
        raise PixelArtError("cannot map visible pixels without a palette")
    output: list[tuple[int, int, int, int]] = []
    for red, green, blue, alpha in _pixel_data(image.convert("RGBA")):
        if alpha == 0:
            output.append((0, 0, 0, 0))
            continue
        nearest = min(
            palette,
            key=lambda color: (
                (red - color[0]) ** 2
                + (green - color[1]) ** 2
                + (blue - color[2]) ** 2
            ),
        )
        output.append((*nearest, 255))
    result = Image.new("RGBA", image.size)
    result.putdata(output)
    return result


def normalize_animation_frames(
    source_frames: list[Image.Image],
    idle: Image.Image,
    *,
    width: int,
    height: int,
    max_colors: int,
    alpha_threshold: int,
    return_to_idle: bool,
) -> tuple[list[Image.Image], list[tuple[int, int, int]]]:
    """Normalize frames with a shared palette while preserving idle exactly."""
    idle = idle.convert("RGBA")
    if idle.size != (width, height):
        raise PixelArtError("idle dimensions do not match the animation frame contract")
    idle_palette = sorted(
        {
            (red, green, blue)
            for red, green, blue, alpha in _pixel_data(idle)
            if alpha == 255
        }
    )
    if not idle_palette:
        raise PixelArtError("idle frame is empty")
    if len(idle_palette) > max_colors:
        raise PixelArtError("idle frame already exceeds the animation color limit")

    prepared = [
        _binarize_alpha(_resize_native(frame, (width, height)), alpha_threshold)
        for frame in source_frames
    ]
    prepared[0] = idle.copy()
    if return_to_idle and len(prepared) > 1:
        prepared[-1] = idle.copy()

    action_pixels = [
        (red, green, blue)
        for frame in prepared[1:]
        for red, green, blue, alpha in _pixel_data(frame)
        if alpha == 255
    ]
    candidates = _palette_candidates(action_pixels, max_colors)
    shared_palette = list(idle_palette)
    for color in candidates:
        if len(shared_palette) >= max_colors:
            break
        if color not in shared_palette:
            shared_palette.append(color)

    normalized = [idle.copy()]
    for index, frame in enumerate(prepared[1:], start=1):
        if return_to_idle and index == len(prepared) - 1:
            normalized.append(idle.copy())
        else:
            normalized.append(_map_to_palette(frame, shared_palette))
    return normalized, shared_palette


def _compose_sheet(
    frames: list[Image.Image],
    *,
    width: int,
    height: int,
    columns: int,
    rows: int,
) -> Image.Image:
    sheet = Image.new("RGBA", (width * columns, height * rows), (0, 0, 0, 0))
    for index, frame in enumerate(frames):
        x = (index % columns) * width
        y = (index // columns) * height
        sheet.alpha_composite(frame, (x, y))
    return sheet


def _pixel_change_ratio(left: Image.Image, right: Image.Image) -> float:
    left_pixels = _pixel_data(left.convert("RGBA"))
    right_pixels = _pixel_data(right.convert("RGBA"))
    changed = sum(1 for before, after in zip(left_pixels, right_pixels) if before != after)
    return changed / len(left_pixels) if left_pixels else 0.0


def _frame_geometry(frame: Image.Image) -> dict[str, Any]:
    visible = [
        (index % frame.width, index // frame.width)
        for index, pixel in enumerate(_pixel_data(frame.convert("RGBA")))
        if pixel[3] == 255
    ]
    if not visible:
        return {"empty": True, "bbox": None, "anchor_x": None, "baseline": None}
    xs = [point[0] for point in visible]
    ys = [point[1] for point in visible]
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    return {
        "empty": False,
        "bbox": [left, top, right + 1, bottom + 1],
        "anchor_x": round((left + right) / 2, 3),
        "baseline": bottom,
    }


def _motion_review(
    frames: list[Image.Image],
    *,
    loop: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    geometry = [_frame_geometry(frame) for frame in frames]
    changes = [
        round(_pixel_change_ratio(frames[index - 1], frames[index]), 6)
        for index in range(1, len(frames))
    ]
    warnings: list[dict[str, Any]] = []
    for index, ratio in enumerate(changes, start=1):
        if ratio == 0:
            warnings.append(
                {
                    "code": "duplicate_consecutive_frame",
                    "frame": index,
                    "message": "frame is identical to the previous frame",
                }
            )
        elif ratio < 0.01:
            warnings.append(
                {
                    "code": "low_frame_change",
                    "frame": index,
                    "value": ratio,
                    "message": "very few pixels change from the previous frame",
                }
            )
        elif ratio > 0.8:
            warnings.append(
                {
                    "code": "high_frame_change",
                    "frame": index,
                    "value": ratio,
                    "message": "most pixels change; inspect character identity and continuity",
                }
            )
    reference = geometry[0]
    if not reference["empty"]:
        anchor_tolerance = max(1.0, frames[0].width * 0.25)
        baseline_tolerance = max(1.0, frames[0].height * 0.25)
        for index, item in enumerate(geometry[1:], start=1):
            if item["empty"]:
                continue
            anchor_drift = abs(float(item["anchor_x"]) - float(reference["anchor_x"]))
            baseline_drift = abs(int(item["baseline"]) - int(reference["baseline"]))
            if anchor_drift > anchor_tolerance:
                warnings.append(
                    {
                        "code": "anchor_drift",
                        "frame": index,
                        "value": round(anchor_drift, 3),
                        "message": "visible bounds move far from the idle horizontal anchor",
                    }
                )
            if baseline_drift > baseline_tolerance:
                warnings.append(
                    {
                        "code": "baseline_drift",
                        "frame": index,
                        "value": baseline_drift,
                        "message": "visible bounds move far from the idle baseline",
                    }
                )
    if loop and len(frames) > 1:
        closure = round(_pixel_change_ratio(frames[-1], frames[0]), 6)
        if closure > 0.5:
            warnings.append(
                {
                    "code": "rough_loop_closure",
                    "value": closure,
                    "message": "last-to-first change is large for a loop",
                }
            )
    return geometry, [{"from": index, "to": index + 1, "ratio": ratio} for index, ratio in enumerate(changes)], warnings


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


def render_grid_asset(args: argparse.Namespace) -> int:
    spec_path = Path(args.input)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    spec_copy_path = output_dir / "spec.json"
    native_path = output_dir / "native.png"
    preview_path = output_dir / f"preview-x{args.scale}.png"
    review_path = output_dir / f"review-x{args.scale}.png"
    report_path = output_dir / "report.json"

    payload, native, max_visible_colors = load_grid_spec(spec_path)
    width, height = native.size
    native.save(native_path, format="PNG")
    native.resize(
        (width * args.scale, height * args.scale),
        Image.Resampling.NEAREST,
    ).save(preview_path, format="PNG")
    _checkerboard_review(native, args.scale).save(review_path, format="PNG")
    _write_json(spec_copy_path, payload)

    report = audit_image(
        native_path,
        width=width,
        height=height,
        max_colors=max_visible_colors,
        preview_path=preview_path,
        scale=args.scale,
    )
    report["operation"] = "render-grid"
    report["spec"] = str(spec_path)
    report["grid_spec"] = {
        "format": GRID_FORMAT,
        "version": GRID_VERSION,
        "palette_entries": len(payload["palette"]),
        "row_count": len(payload["rows"]),
    }
    visual_metrics, visual_warnings = _grid_visual_review(native)
    report["visual_metrics"] = visual_metrics
    report["visual_warnings"] = visual_warnings
    report["visual_review"] = "REQUIRED"
    report["outputs"] = {
        "spec": str(spec_copy_path),
        "native": str(native_path),
        "preview": str(preview_path),
        "review": str(review_path),
    }
    _write_json(report_path, report)
    print(json.dumps(report, sort_keys=True))
    return EXIT_PASS if report["status"] == "PASS" else EXIT_CONTRACT


def render_grid_animation_asset(args: argparse.Namespace) -> int:
    spec_path = Path(args.input)
    output_dir = Path(args.output_dir)
    frames_dir = output_dir / "frames"
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    animation = load_grid_animation_spec(spec_path)
    payload = animation["payload"]
    base = animation["base"]
    frames = animation["frames"]
    durations = animation["durations"]
    columns = animation["columns"]
    max_visible_colors = animation["max_visible_colors"]
    width, height = base.size
    rows = (len(frames) + columns - 1) // columns

    spec_copy_path = output_dir / "spec.json"
    base_spec_path = output_dir / "base-spec.json"
    base_path = output_dir / "base.png"
    sheet_path = output_dir / "sheet.png"
    preview_sheet_path = output_dir / f"preview-sheet-x{args.scale}.png"
    review_sheet_path = output_dir / f"review-sheet-x{args.scale}.png"
    preview_gif_path = output_dir / "preview.gif"
    review_gif_path = output_dir / "review.gif"
    report_path = output_dir / "report.json"

    portable_payload = {**payload, "base": base_spec_path.name}
    _write_json(spec_copy_path, portable_payload)
    _write_json(base_spec_path, animation["base_payload"])
    base.save(base_path, format="PNG")
    frame_paths: list[Path] = []
    for index, frame in enumerate(frames):
        frame_path = frames_dir / f"frame-{index:02d}.png"
        frame.save(frame_path, format="PNG")
        frame_paths.append(frame_path)

    sheet = _compose_sheet(
        frames,
        width=width,
        height=height,
        columns=columns,
        rows=rows,
    )
    sheet.save(sheet_path, format="PNG")
    preview_sheet = sheet.resize(
        (sheet.width * args.scale, sheet.height * args.scale),
        Image.Resampling.NEAREST,
    )
    preview_sheet.save(preview_sheet_path, format="PNG")
    _checkerboard_review(sheet, args.scale).save(review_sheet_path, format="PNG")

    preview_frames = [
        frame.resize(
            (width * args.scale, height * args.scale),
            Image.Resampling.NEAREST,
        )
        for frame in frames
    ]
    review_frames = [_checkerboard_review(frame, args.scale) for frame in frames]
    gif_options: dict[str, Any] = {
        "format": "GIF",
        "save_all": True,
        "append_images": preview_frames[1:],
        "duration": durations,
        "disposal": 2,
        "optimize": False,
    }
    review_gif_options = {**gif_options, "append_images": review_frames[1:]}
    if animation["loop"]:
        gif_options["loop"] = 0
        review_gif_options["loop"] = 0
    preview_frames[0].save(preview_gif_path, **gif_options)
    review_frames[0].save(review_gif_path, **review_gif_options)

    sheet_report = audit_image(
        sheet_path,
        width=width * columns,
        height=height * rows,
        max_colors=max_visible_colors,
        preview_path=preview_sheet_path,
        scale=args.scale,
    )
    frame_reports = [
        audit_image(
            path,
            width=width,
            height=height,
            max_colors=max_visible_colors,
        )
        for path in frame_paths
    ]
    reloaded_sheet, _ = _load_rgba(sheet_path)
    frame_cells_match = True
    for index, frame_path in enumerate(frame_paths):
        saved_frame, _ = _load_rgba(frame_path)
        x = (index % columns) * width
        y = (index // columns) * height
        cell = reloaded_sheet.crop((x, y, x + width, y + height))
        if _pixel_data(cell) != _pixel_data(saved_frame):
            frame_cells_match = False
            break
    unused_cells_empty = True
    for index in range(len(frames), columns * rows):
        x = (index % columns) * width
        y = (index // columns) * height
        cell = reloaded_sheet.crop((x, y, x + width, y + height))
        if any(pixel != (0, 0, 0, 0) for pixel in _pixel_data(cell)):
            unused_cells_empty = False
            break

    with Image.open(preview_gif_path) as gif:
        gif_frame_count = int(getattr(gif, "n_frames", 1))
        gif_size = gif.size
    with Image.open(review_gif_path) as gif:
        review_gif_frame_count = int(getattr(gif, "n_frames", 1))
        review_gif_size = gif.size

    checks = [
        {**item, "name": f"sheet_{item['name']}"}
        for item in sheet_report["checks"]
    ]
    checks.extend(
        [
            _check(
                "all_frame_contracts",
                all(report["status"] == "PASS" for report in frame_reports),
                True,
                [report["status"] for report in frame_reports],
            ),
            _check(
                "first_frame_base_lock",
                _pixel_data(frames[0]) == _pixel_data(base),
                True,
                _pixel_data(frames[0]) == _pixel_data(base),
            ),
            _check("frame_files_match_sheet", frame_cells_match, True, frame_cells_match),
            _check("unused_sheet_cells_empty", unused_cells_empty, True, unused_cells_empty),
            _check("gif_frame_count", gif_frame_count == len(frames), len(frames), gif_frame_count),
            _check(
                "gif_dimensions",
                gif_size == (width * args.scale, height * args.scale),
                [width * args.scale, height * args.scale],
                list(gif_size),
            ),
            _check(
                "review_gif_frame_count",
                review_gif_frame_count == len(frames),
                len(frames),
                review_gif_frame_count,
            ),
            _check(
                "review_gif_dimensions",
                review_gif_size == (width * args.scale, height * args.scale),
                [width * args.scale, height * args.scale],
                list(review_gif_size),
            ),
        ]
    )
    if animation["return_to_base"]:
        last_matches_base = _pixel_data(frames[-1]) == _pixel_data(base)
        checks.append(
            _check("last_frame_base_lock", last_matches_base, True, last_matches_base)
        )

    geometry, changes, motion_warnings = _motion_review(
        frames,
        loop=animation["loop"],
    )
    visual_metrics = []
    visual_warnings: list[dict[str, Any]] = []
    for index, frame in enumerate(frames):
        metrics, warnings = _grid_visual_review(frame)
        visual_metrics.append({"frame": index, **metrics})
        visual_warnings.extend({"frame": index, **warning} for warning in warnings)
    passed = all(item["passed"] for item in checks)
    report = {
        "report_version": REPORT_VERSION,
        "operation": "animate-grid",
        "status": "PASS" if passed else "FAIL",
        "spec": str(spec_path),
        "base_spec": str(animation["base_path"]),
        "contract": {
            "frame_width": width,
            "frame_height": height,
            "frame_count": len(frames),
            "columns": columns,
            "rows": rows,
            "max_visible_colors": max_visible_colors,
            "binary_alpha": True,
            "base_lock": True,
            "return_to_base": animation["return_to_base"],
            "loop": animation["loop"],
        },
        "metrics": {
            "durations_ms": durations,
            "frame_names": animation["frame_names"],
            "frames": geometry,
            "frame_changes": changes,
            "gif_frame_count": gif_frame_count,
        },
        "checks": checks,
        "motion_warnings": motion_warnings,
        "visual_metrics": visual_metrics,
        "visual_warnings": visual_warnings,
        "visual_review": "REQUIRED",
        "outputs": {
            "spec": str(spec_copy_path),
            "base_spec": str(base_spec_path),
            "base": str(base_path),
            "frames": [str(path) for path in frame_paths],
            "sheet": str(sheet_path),
            "preview_sheet": str(preview_sheet_path),
            "review_sheet": str(review_sheet_path),
            "preview_gif": str(preview_gif_path),
            "review_gif": str(review_gif_path),
        },
    }
    _write_json(report_path, report)
    print(json.dumps(report, sort_keys=True))
    return EXIT_PASS if report["status"] == "PASS" else EXIT_CONTRACT


def animate_asset(args: argparse.Namespace) -> int:
    if args.colors > 256:
        raise PixelArtError("max colors cannot exceed 256")
    if args.frame_count < 2 or args.frame_count > 12:
        raise PixelArtError("animation frame count must be between 2 and 12")
    if args.frame_count > args.columns * args.rows:
        raise PixelArtError("frame count exceeds the output grid capacity")

    source_path = Path(args.input)
    idle_path = Path(args.idle)
    output_dir = Path(args.output_dir)
    frames_dir = output_dir / "frames"
    output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir.mkdir(parents=True, exist_ok=True)

    idle_report = audit_image(
        idle_path,
        width=args.width,
        height=args.height,
        max_colors=args.colors,
    )
    if idle_report["status"] != "PASS":
        failures = [
            item["name"] for item in idle_report["checks"] if not item["passed"]
        ]
        raise PixelArtError(f"idle frame fails its hard contract: {', '.join(failures)}")

    idle, _ = _load_rgba(idle_path)
    source_sheet, _ = _load_rgba(source_path)
    source_frames = _split_sheet(
        source_sheet,
        columns=args.columns,
        rows=args.rows,
        frame_count=args.frame_count,
    )
    frames, shared_palette = normalize_animation_frames(
        source_frames,
        idle,
        width=args.width,
        height=args.height,
        max_colors=args.colors,
        alpha_threshold=args.alpha_threshold,
        return_to_idle=args.return_to_idle,
    )

    source_sheet.save(output_dir / "source-strip.png", format="PNG")
    idle.save(output_dir / "idle.png", format="PNG")
    frame_paths = []
    for index, frame in enumerate(frames):
        frame_path = frames_dir / f"frame-{index:02d}.png"
        frame.save(frame_path, format="PNG")
        frame_paths.append(frame_path)

    sheet_path = output_dir / "sheet.png"
    preview_sheet_path = output_dir / f"preview-sheet-x{args.scale}.png"
    gif_path = output_dir / "preview.gif"
    report_path = output_dir / "report.json"
    sheet = _compose_sheet(
        frames,
        width=args.width,
        height=args.height,
        columns=args.columns,
        rows=args.rows,
    )
    sheet.save(sheet_path, format="PNG")
    preview_sheet_size = (sheet.width * args.scale, sheet.height * args.scale)
    sheet.resize(preview_sheet_size, Image.Resampling.NEAREST).save(
        preview_sheet_path,
        format="PNG",
    )

    preview_frames = [
        frame.resize(
            (args.width * args.scale, args.height * args.scale),
            Image.Resampling.NEAREST,
        )
        for frame in frames
    ]
    gif_options: dict[str, Any] = {
        "format": "GIF",
        "save_all": True,
        "append_images": preview_frames[1:],
        "duration": max(20, round(1000 / args.fps)),
        "disposal": 2,
        "optimize": False,
    }
    if args.loop:
        gif_options["loop"] = 0
    preview_frames[0].save(gif_path, **gif_options)

    sheet_report = audit_image(
        sheet_path,
        width=args.width * args.columns,
        height=args.height * args.rows,
        max_colors=args.colors,
        preview_path=preview_sheet_path,
        scale=args.scale,
    )
    frame_reports = [
        audit_image(
            path,
            width=args.width,
            height=args.height,
            max_colors=args.colors,
        )
        for path in frame_paths
    ]
    reloaded_idle, _ = _load_rgba(idle_path)
    reloaded_first, _ = _load_rgba(frame_paths[0])
    first_matches_idle = _pixel_data(reloaded_first) == _pixel_data(reloaded_idle)
    last_matches_idle = None
    if args.return_to_idle:
        reloaded_last, _ = _load_rgba(frame_paths[-1])
        last_matches_idle = _pixel_data(reloaded_last) == _pixel_data(reloaded_idle)

    reloaded_sheet, _ = _load_rgba(sheet_path)
    frame_cells_match = True
    for index, frame_path in enumerate(frame_paths):
        saved_frame, _ = _load_rgba(frame_path)
        x = (index % args.columns) * args.width
        y = (index // args.columns) * args.height
        cell = reloaded_sheet.crop((x, y, x + args.width, y + args.height))
        if _pixel_data(cell) != _pixel_data(saved_frame):
            frame_cells_match = False
            break
    unused_cells_empty = True
    for index in range(args.frame_count, args.columns * args.rows):
        x = (index % args.columns) * args.width
        y = (index // args.columns) * args.height
        cell = reloaded_sheet.crop((x, y, x + args.width, y + args.height))
        if any(pixel != (0, 0, 0, 0) for pixel in _pixel_data(cell)):
            unused_cells_empty = False
            break

    with Image.open(gif_path) as gif:
        gif_frame_count = int(getattr(gif, "n_frames", 1))
        gif_size = gif.size

    checks = [
        {
            **item,
            "name": f"sheet_{item['name']}",
        }
        for item in sheet_report["checks"]
    ]
    checks.extend(
        [
            _check(
                "all_frame_contracts",
                all(report["status"] == "PASS" for report in frame_reports),
                True,
                [report["status"] for report in frame_reports],
            ),
            _check("first_frame_idle_lock", first_matches_idle, True, first_matches_idle),
            _check("frame_files_match_sheet", frame_cells_match, True, frame_cells_match),
            _check("unused_sheet_cells_empty", unused_cells_empty, True, unused_cells_empty),
            _check(
                "gif_frame_count",
                gif_frame_count == args.frame_count,
                args.frame_count,
                gif_frame_count,
            ),
            _check(
                "gif_dimensions",
                gif_size == (args.width * args.scale, args.height * args.scale),
                [args.width * args.scale, args.height * args.scale],
                list(gif_size),
            ),
        ]
    )
    if args.return_to_idle:
        checks.append(
            _check("last_frame_idle_lock", bool(last_matches_idle), True, last_matches_idle)
        )

    geometry, changes, warnings = _motion_review(frames, loop=args.loop)
    passed = all(item["passed"] for item in checks)
    report = {
        "report_version": REPORT_VERSION,
        "operation": "animate",
        "status": "PASS" if passed else "FAIL",
        "source": str(source_path),
        "idle": str(idle_path),
        "contract": {
            "frame_width": args.width,
            "frame_height": args.height,
            "frame_count": args.frame_count,
            "columns": args.columns,
            "rows": args.rows,
            "max_visible_colors": args.colors,
            "binary_alpha": True,
            "idle_lock": True,
            "return_to_idle": args.return_to_idle,
            "fps": args.fps,
            "loop": args.loop,
        },
        "metrics": {
            "shared_palette": [list(color) for color in shared_palette],
            "shared_palette_size": len(shared_palette),
            "frames": geometry,
            "frame_changes": changes,
            "gif_frame_count": gif_frame_count,
        },
        "checks": checks,
        "motion_warnings": warnings,
        "visual_review": "REQUIRED",
        "outputs": {
            "frames": [str(path) for path in frame_paths],
            "sheet": str(sheet_path),
            "preview_sheet": str(preview_sheet_path),
            "preview_gif": str(gif_path),
        },
    }
    _write_json(report_path, report)
    print(json.dumps(report, sort_keys=True))
    return EXIT_PASS if passed else EXIT_CONTRACT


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

    render = subparsers.add_parser(
        "render",
        help="render a validated PixelGridSpec without interpolation",
    )
    render.add_argument("input")
    render.add_argument("--scale", type=_positive_int, default=8)
    render.add_argument("--output-dir", required=True)
    render.set_defaults(handler=render_grid_asset)

    animate_grid = subparsers.add_parser(
        "animate-grid",
        help="render independent frame deltas from a PixelGridSpec base",
    )
    animate_grid.add_argument("input")
    animate_grid.add_argument("--scale", type=_positive_int, default=8)
    animate_grid.add_argument("--output-dir", required=True)
    animate_grid.set_defaults(handler=render_grid_animation_asset)

    animate = subparsers.add_parser(
        "animate",
        help="normalize a generated strip with a locked idle frame",
    )
    animate.add_argument("input")
    animate.add_argument("--idle", required=True)
    animate.add_argument("--frame-count", type=_positive_int, required=True)
    animate.add_argument("--columns", type=_positive_int, required=True)
    animate.add_argument("--rows", type=_positive_int, default=1)
    animate.add_argument("--width", type=_positive_int, required=True)
    animate.add_argument("--height", type=_positive_int, required=True)
    animate.add_argument("--colors", type=_positive_int, required=True)
    animate.add_argument("--alpha-threshold", type=_byte_value, default=128)
    animate.add_argument("--scale", type=_positive_int, default=8)
    animate.add_argument("--fps", type=_positive_int, default=8)
    animate.add_argument("--loop", action="store_true")
    animate.add_argument("--return-to-idle", action="store_true")
    animate.add_argument("--output-dir", required=True)
    animate.set_defaults(handler=animate_asset)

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
