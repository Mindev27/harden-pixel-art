from __future__ import annotations

import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "harden-pixel-art" / "scripts" / "pixelart.py"
SPEC = importlib.util.spec_from_file_location("pixelart", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
pixelart = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pixelart)


class PixelArtTests(unittest.TestCase):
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
