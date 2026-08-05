from __future__ import annotations

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "harden-pixel-art" / "scripts" / "pixelart.py"
SPEC = importlib.util.spec_from_file_location("pixelart", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
pixelart = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pixelart)


class PixelArtTests(unittest.TestCase):
    def test_animate_grid_applies_independent_deltas_and_locks_base(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base_path = root / "base.json"
            animation_path = root / "animation.json"
            output_dir = root / "output"
            base_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-spec",
                        "version": 1,
                        "width": 4,
                        "height": 4,
                        "max_visible_colors": 2,
                        "palette": ["#00000000", "#203040", "#d09030"],
                        "rows": ["0000", "0110", "0110", "0000"],
                    }
                ),
                encoding="utf-8",
            )
            animation_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-animation-spec",
                        "version": 1,
                        "base": "base.json",
                        "columns": 3,
                        "loop": False,
                        "return_to_base": True,
                        "frames": [
                            {
                                "name": "base",
                                "duration_ms": 100,
                                "clear": [],
                                "set": [],
                            },
                            {
                                "name": "spark",
                                "duration_ms": 140,
                                "clear": [[1, 1]],
                                "set": [[0, 0, "2"]],
                            },
                            {
                                "name": "return",
                                "duration_ms": 100,
                                "clear": [],
                                "set": [],
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            with redirect_stdout(io.StringIO()):
                exit_code = pixelart.main(
                    [
                        "animate-grid",
                        str(animation_path),
                        "--scale",
                        "4",
                        "--output-dir",
                        str(output_dir),
                    ]
                )

            self.assertEqual(exit_code, pixelart.EXIT_PASS)
            with Image.open(output_dir / "frames" / "frame-00.png") as opened:
                first = opened.convert("RGBA")
            with Image.open(output_dir / "frames" / "frame-01.png") as opened:
                changed = opened.convert("RGBA")
            with Image.open(output_dir / "frames" / "frame-02.png") as opened:
                last = opened.convert("RGBA")
            self.assertEqual(pixelart._pixel_data(first), pixelart._pixel_data(last))
            self.assertEqual(changed.getpixel((0, 0)), (208, 144, 48, 255))
            self.assertEqual(changed.getpixel((1, 1)), (0, 0, 0, 0))
            self.assertTrue((output_dir / "preview.gif").is_file())
            self.assertTrue((output_dir / "review.gif").is_file())
            portable = pixelart.load_grid_animation_spec(output_dir / "spec.json")
            self.assertEqual(len(portable["frames"]), 3)
            report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            checks = {item["name"]: item["passed"] for item in report["checks"]}
            self.assertTrue(checks["first_frame_base_lock"])
            self.assertTrue(checks["last_frame_base_lock"])

    def test_grid_animation_rejects_duplicate_patch_coordinate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base_path = root / "base.json"
            animation_path = root / "animation.json"
            base_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-spec",
                        "version": 1,
                        "width": 1,
                        "height": 1,
                        "max_visible_colors": 1,
                        "palette": ["#00000000", "#ffffff"],
                        "rows": ["1"],
                    }
                ),
                encoding="utf-8",
            )
            animation_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-animation-spec",
                        "version": 1,
                        "base": "base.json",
                        "columns": 2,
                        "loop": False,
                        "return_to_base": False,
                        "frames": [
                            {"duration_ms": 100, "clear": [], "set": []},
                            {
                                "duration_ms": 100,
                                "clear": [[0, 0]],
                                "set": [[0, 0, "1"]],
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(pixelart.PixelArtError, "more than once"):
                pixelart.load_grid_animation_spec(animation_path)

    def test_render_grid_command_writes_exact_pixels_and_audited_preview(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            spec_path = root / "sprite.json"
            output_dir = root / "output"
            spec_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-spec",
                        "version": 1,
                        "width": 4,
                        "height": 3,
                        "max_visible_colors": 2,
                        "palette": ["#00000000", "#203040", "#d09030"],
                        "rows": ["0110", "1221", "0110"],
                    }
                ),
                encoding="utf-8",
            )

            with redirect_stdout(io.StringIO()):
                exit_code = pixelart.main(
                    [
                        "render",
                        str(spec_path),
                        "--scale",
                        "4",
                        "--output-dir",
                        str(output_dir),
                    ]
                )

            self.assertEqual(exit_code, pixelart.EXIT_PASS)
            with Image.open(output_dir / "native.png") as opened:
                native = opened.convert("RGBA")
                self.assertEqual(native.size, (4, 3))
                self.assertEqual(native.getpixel((0, 0)), (0, 0, 0, 0))
                self.assertEqual(native.getpixel((1, 1)), (208, 144, 48, 255))
            with Image.open(output_dir / "preview-x4.png") as opened:
                preview = opened.convert("RGBA")
                self.assertEqual(preview.size, (16, 12))
            with Image.open(output_dir / "review-x4.png") as review:
                self.assertEqual(review.size, (16, 12))
            report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["operation"], "render-grid")
            self.assertEqual(report["visual_review"], "REQUIRED")
            self.assertEqual(report["visual_metrics"]["connected_components"], 1)

    def test_grid_visual_review_reports_edge_contact_and_isolated_pixels(self) -> None:
        image = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        image.putpixel((0, 0), (20, 30, 40, 255))
        image.putpixel((3, 3), (50, 60, 70, 255))

        metrics, warnings = pixelart._grid_visual_review(image)

        self.assertEqual(metrics["connected_components"], 2)
        self.assertEqual(metrics["isolated_pixels"], 2)
        self.assertEqual(
            set(metrics["edge_contacts"]),
            {"left", "right", "top", "bottom"},
        )
        warning_codes = {warning["code"] for warning in warnings}
        self.assertIn("canvas_edge_contact", warning_codes)
        self.assertIn("isolated_pixels", warning_codes)

    def test_grid_spec_rejects_invalid_row_length(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            spec_path = Path(directory) / "invalid.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-spec",
                        "version": 1,
                        "width": 3,
                        "height": 1,
                        "max_visible_colors": 1,
                        "palette": ["#00000000", "#ffffff"],
                        "rows": ["01"],
                    }
                ),
                encoding="utf-8",
            )

            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                exit_code = pixelart.main(
                    [
                        "render",
                        str(spec_path),
                        "--output-dir",
                        str(Path(directory) / "output"),
                    ]
                )

            self.assertEqual(exit_code, pixelart.EXIT_ERROR)

    def test_grid_spec_rejects_partial_alpha_palette_entry(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            spec_path = Path(directory) / "invalid-alpha.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "format": "pixel-grid-spec",
                        "version": 1,
                        "width": 1,
                        "height": 1,
                        "max_visible_colors": 1,
                        "palette": ["#ffffff80"],
                        "rows": ["0"],
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(pixelart.PixelArtError, "binary alpha"):
                pixelart.load_grid_spec(spec_path)

    def test_animate_locks_idle_and_writes_shared_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            idle_path = root / "idle.png"
            strip_path = root / "strip.png"
            output_dir = root / "animation"

            idle = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
            for y in range(2, 7):
                for x in range(2, 6):
                    idle.putpixel((x, y), (180, 60, 40, 255))
            idle.putpixel((4, 3), (20, 20, 20, 255))
            idle.save(idle_path)

            strip = Image.new("RGBA", (80, 16), (0, 0, 0, 0))
            colors = [
                (100, 100, 100, 255),
                (200, 100, 20, 255),
                (220, 180, 30, 255),
                (120, 80, 40, 255),
            ]
            for frame, color in enumerate(colors):
                origin = frame * 16
                for y in range(3, 14):
                    for x in range(origin + 3 + frame, origin + 11 + frame):
                        if x < origin + 16:
                            strip.putpixel((x, y), color)
            strip.save(strip_path)

            with redirect_stdout(io.StringIO()):
                exit_code = pixelart.main(
                    [
                        "animate",
                        str(strip_path),
                        "--idle",
                        str(idle_path),
                        "--frame-count",
                        "4",
                        "--columns",
                        "5",
                        "--width",
                        "8",
                        "--height",
                        "8",
                        "--colors",
                        "5",
                        "--scale",
                        "4",
                        "--fps",
                        "10",
                        "--return-to-idle",
                        "--output-dir",
                        str(output_dir),
                    ]
                )

            self.assertEqual(exit_code, pixelart.EXIT_PASS)
            first = Image.open(output_dir / "frames" / "frame-00.png").convert("RGBA")
            last = Image.open(output_dir / "frames" / "frame-03.png").convert("RGBA")
            self.assertEqual(pixelart._pixel_data(first), pixelart._pixel_data(idle))
            self.assertEqual(pixelart._pixel_data(last), pixelart._pixel_data(idle))
            self.assertTrue((output_dir / "sheet.png").is_file())
            self.assertTrue((output_dir / "preview-sheet-x4.png").is_file())
            self.assertTrue((output_dir / "preview.gif").is_file())
            report = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["visual_review"], "REQUIRED")
            checks = {item["name"]: item["passed"] for item in report["checks"]}
            self.assertTrue(checks["unused_sheet_cells_empty"])

    def test_animate_rejects_non_divisible_source_grid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            idle_path = root / "idle.png"
            strip_path = root / "strip.png"
            idle = Image.new("RGBA", (4, 4), (40, 50, 60, 255))
            idle.save(idle_path)
            Image.new("RGBA", (10, 8), (80, 90, 100, 255)).save(strip_path)

            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                exit_code = pixelart.main(
                    [
                        "animate",
                        str(strip_path),
                        "--idle",
                        str(idle_path),
                        "--frame-count",
                        "3",
                        "--columns",
                        "3",
                        "--width",
                        "4",
                        "--height",
                        "4",
                        "--colors",
                        "2",
                        "--output-dir",
                        str(root / "output"),
                    ]
                )

            self.assertEqual(exit_code, pixelart.EXIT_ERROR)

    def test_motion_review_warns_on_duplicate_frames(self) -> None:
        frame = Image.new("RGBA", (4, 4), (10, 20, 30, 255))

        _, changes, warnings = pixelart._motion_review([frame, frame.copy()], loop=True)

        self.assertEqual(changes[0]["ratio"], 0.0)
        codes = {warning["code"] for warning in warnings}
        self.assertIn("duplicate_consecutive_frame", codes)

    def test_animation_palette_stays_capped_when_idle_uses_full_budget(self) -> None:
        idle = Image.new("RGBA", (4, 4))
        idle.putdata(
            [
                (index * 16, index * 8, index * 4, 255)
                for index in range(16)
            ]
        )
        action = Image.new("RGBA", (4, 4), (250, 240, 230, 255))

        frames, shared_palette = pixelart.normalize_animation_frames(
            [idle.copy(), action],
            idle,
            width=4,
            height=4,
            max_colors=16,
            alpha_threshold=128,
            return_to_idle=False,
        )

        self.assertEqual(len(shared_palette), 16)
        self.assertLessEqual(
            len(
                {
                    pixel[:3]
                    for frame in frames
                    for pixel in pixelart._pixel_data(frame)
                    if pixel[3] == 255
                }
            ),
            16,
        )

    def test_build_command_writes_audited_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "generated.png"
            output_dir = root / "output"
            source = Image.new("RGBA", (32, 32), (220, 80, 40, 255))
            source.putpixel((0, 0), (30, 40, 50, 90))
            source.save(source_path)

            with redirect_stdout(io.StringIO()):
                exit_code = pixelart.main(
                    [
                        "build",
                        str(source_path),
                        "--width",
                        "8",
                        "--height",
                        "8",
                        "--colors",
                        "4",
                        "--scale",
                        "3",
                        "--output-dir",
                        str(output_dir),
                    ]
                )

            self.assertEqual(exit_code, pixelart.EXIT_PASS)
            self.assertTrue((output_dir / "source.png").is_file())
            self.assertTrue((output_dir / "native.png").is_file())
            self.assertTrue((output_dir / "preview-x3.png").is_file())
            report = (output_dir / "report.json").read_text(encoding="utf-8")
            self.assertIn('"status": "PASS"', report)

    def test_normalize_enforces_contract(self) -> None:
        source = Image.new("RGBA", (64, 64))
        pixels = []
        for y in range(64):
            for x in range(64):
                alpha = 96 if x < 8 else 255
                pixels.append((x * 4, y * 4, (x + y) * 2, alpha))
        source.putdata(pixels)

        native = pixelart.normalize_image(
            source,
            width=16,
            height=16,
            max_colors=8,
            alpha_threshold=128,
        )

        self.assertEqual(native.size, (16, 16))
        output = pixelart._pixel_data(native)
        self.assertTrue({pixel[3] for pixel in output}.issubset({0, 255}))
        self.assertLessEqual(len({pixel[:3] for pixel in output if pixel[3] == 255}), 8)
        self.assertTrue(all(pixel[:3] == (0, 0, 0) for pixel in output if pixel[3] == 0))

    def test_audit_accepts_exact_nearest_preview(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native_path = root / "native.png"
            preview_path = root / "preview.png"
            native = Image.new("RGBA", (4, 4), (20, 40, 60, 255))
            native.putpixel((0, 0), (0, 0, 0, 0))
            native.save(native_path)
            native.resize((12, 12), Image.Resampling.NEAREST).save(preview_path)

            report = pixelart.audit_image(
                native_path,
                width=4,
                height=4,
                max_colors=2,
                preview_path=preview_path,
                scale=3,
            )

            self.assertEqual(report["status"], "PASS")

    def test_audit_rejects_modified_preview(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            native_path = root / "native.png"
            preview_path = root / "preview.png"
            native = Image.new("RGBA", (2, 2), (255, 255, 255, 255))
            native.save(native_path)
            preview = native.resize((8, 8), Image.Resampling.NEAREST)
            preview.putpixel((1, 1), (0, 0, 0, 255))
            preview.save(preview_path)

            report = pixelart.audit_image(
                native_path,
                width=2,
                height=2,
                max_colors=2,
                preview_path=preview_path,
                scale=4,
            )

            self.assertEqual(report["status"], "FAIL")
            failed = {item["name"] for item in report["checks"] if not item["passed"]}
            self.assertIn("preview_nearest_exact", failed)

    def test_audit_rejects_partial_alpha_and_hidden_rgb(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.png"
            image = Image.new("RGBA", (2, 1))
            image.putdata([(10, 20, 30, 0), (50, 60, 70, 128)])
            image.save(path)

            report = pixelart.audit_image(path, width=2, height=1, max_colors=2)

            self.assertEqual(report["status"], "FAIL")
            failed = {item["name"] for item in report["checks"] if not item["passed"]}
            self.assertIn("binary_alpha", failed)
            self.assertIn("transparent_rgb_zero", failed)

    def test_audit_rejects_excess_visible_colors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "too-many-colors.png"
            image = Image.new("RGBA", (3, 1))
            image.putdata(
                [
                    (255, 0, 0, 255),
                    (0, 255, 0, 255),
                    (0, 0, 255, 255),
                ]
            )
            image.save(path)

            report = pixelart.audit_image(path, width=3, height=1, max_colors=2)

            self.assertEqual(report["status"], "FAIL")
            failed = {item["name"] for item in report["checks"] if not item["passed"]}
            self.assertIn("visible_color_limit", failed)


if __name__ == "__main__":
    unittest.main()
