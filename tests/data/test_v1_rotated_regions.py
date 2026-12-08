"""Independent pixel and lineage checks for rotated V1 Label Studio boxes."""

import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.build_reviewed_dataset import approved_crop
from scripts.refresh_ocr_review import crop_bounds
from scripts.v1_region_geometry import V1Region


SIZE = (240, 120)


def region(x, y, width, height, rotation):
    """Build an LS rectangle from pixel coordinates, on a non-square image."""
    return {
        "id": "date-region",
        "type": "rectanglelabels",
        "original_width": SIZE[0],
        "original_height": SIZE[1],
        "image_rotation": 0,
        "value": {
            "x": x / SIZE[0] * 100,
            "y": y / SIZE[1] * 100,
            "width": width / SIZE[0] * 100,
            "height": height / SIZE[1] * 100,
            "rotation": rotation,
            "rectanglelabels": ["date_region"],
        },
    }


def coordinate_image():
    """The red and green channels reveal the original pixel coordinates."""
    image = Image.new("RGB", SIZE)
    image.putdata([(x, y, 64) for y in range(SIZE[1]) for x in range(SIZE[0])])
    return image


class V1RotatedRegionTest(unittest.TestCase):
    def assert_yolo(self, actual, expected):
        self.assertEqual(len(actual), 4)
        for value, target in zip(actual, expected):
            self.assertAlmostEqual(value, target, places=10)

    def test_clockwise_right_angle_uses_top_left_anchor_and_enclosing_yolo(self):
        # The serialized top-left (120,20) remains fixed. A 40x20 box
        # rotates down and left, so its enclosing XYXY is (100,20,120,60).
        projected = V1Region(region(120, 20, 40, 20, 90), SIZE)
        self.assert_yolo(projected.yolo_box, [110 / 240, 40 / 120, 20 / 240, 40 / 120])
        self.assertIsInstance(projected.crop_geometry, dict)
        self.assertEqual(json.loads(json.dumps(projected.crop_geometry)), projected.crop_geometry)
        crop = projected.crop(coordinate_image())
        self.assertEqual(crop.size, (40, 20))
        # Pixel-center inverse mapping for clockwise 90 degrees is
        # output(u,v) -> source(119-v,20+u), without a mirrored date line.
        for u, v in ((0, 0), (7, 4), (22, 13), (39, 19)):
            pixel = crop.getpixel((u, v))
            self.assertLessEqual(abs(pixel[0] - (119 - v)), 1)
            self.assertLessEqual(abs(pixel[1] - (20 + u)), 1)
            self.assertEqual(pixel[2], 64)

    def test_negative_right_angle_preserves_reading_direction(self):
        # (80,80) is the anchor; the rotated area spans x=80..100,y=40..80.
        projected = V1Region(region(80, 80, 40, 20, -90), SIZE)
        self.assert_yolo(projected.yolo_box, [90 / 240, 60 / 120, 20 / 240, 40 / 120])
        crop = projected.crop(coordinate_image())
        self.assertEqual(crop.size, (40, 20))
        for u, v in ((0, 0), (8, 6), (29, 14), (39, 19)):
            pixel = crop.getpixel((u, v))
            self.assertLessEqual(abs(pixel[0] - (80 + v)), 1)
            self.assertLessEqual(abs(pixel[1] - (79 - u)), 1)
            self.assertEqual(pixel[2], 64)

    def test_oblique_positive_and_negative_angles_rotate_in_pixels_not_percentages(self):
        cos, sin = math.sqrt(3) / 2, 0.5
        for angle, anchor in ((30, (120, 30)), (-30, (80, 70))):
            with self.subTest(angle=angle):
                x, y = anchor
                projected = V1Region(region(x, y, 60, 20, angle), SIZE)
                if angle > 0:
                    # Explicit corner extents: (x-h*sin,y) to
                    # (x+w*cos,y+w*sin+h*cos), in original image pixels.
                    left, top, right, bottom = x - 20 * sin, y, x + 60 * cos, y + 60 * sin + 20 * cos
                else:
                    left, top, right, bottom = x, y - 60 * sin, x + 60 * cos + 20 * sin, y + 20 * cos
                self.assert_yolo(projected.yolo_box, [
                    (left + right) / 480, (top + bottom) / 240,
                    (right - left) / 240, (bottom - top) / 120,
                ])
                crop = projected.crop(coordinate_image())
                self.assertEqual(crop.size, (60, 20))
                signed_sin = sin if angle > 0 else -sin
                # Affine sampling uses image pixel centers. These independent
                # coordinate ramps catch rotation about the center, mirrored
                # crops and rotation performed before percent-to-pixel scaling.
                for u, v in ((10, 4), (30, 10), (49, 16)):
                    expected_x = x + cos * (u + 0.5) - signed_sin * (v + 0.5) - 0.5
                    expected_y = y + signed_sin * (u + 0.5) + cos * (v + 0.5) - 0.5
                    pixel = crop.getpixel((u, v))
                    self.assertLessEqual(abs(pixel[0] - expected_x), 1.5)
                    self.assertLessEqual(abs(pixel[1] - expected_y), 1.5)
                    self.assertEqual(pixel[2], 64)

    def test_rotated_box_may_touch_image_edges_but_may_not_cross_them(self):
        projected = V1Region(region(20, 0, 60, 20, 90), SIZE)
        self.assert_yolo(projected.yolo_box, [10 / 240, 30 / 120, 20 / 240, 60 / 120])
        self.assertEqual(projected.crop(coordinate_image()).size, (60, 20))
        # The serialized unrotated rectangle is in-bounds, but the actual
        # rotated rectangle crosses the left edge and must not be clipped.
        with self.assertRaises(ValueError):
            V1Region(region(10, 0, 60, 20, 90), SIZE)

    def test_horizontal_and_full_turn_remain_byte_identical_to_legacy_crop(self):
        image = coordinate_image()
        original = region(24, 18, 72, 24, 0)
        bounds = crop_bounds(original, SIZE)
        legacy = image.crop(bounds)
        for angle in (0, 360, -360):
            with self.subTest(angle=angle):
                current = copy.deepcopy(original)
                current["value"]["rotation"] = angle
                projected = V1Region(current, SIZE)
                self.assertEqual(list(projected.crop_geometry), list(bounds))
                self.assert_yolo(projected.yolo_box, [60 / 240, 30 / 120, 72 / 240, 24 / 120])
                crop = projected.crop(image)
                self.assertEqual(crop.size, legacy.size)
                self.assertEqual(crop.tobytes(), legacy.tobytes())

    def test_rotated_geometry_rejects_invalid_size_rotation_and_zero_area(self):
        valid = region(120, 30, 60, 20, 30)
        cases = []
        for angle in (float("nan"), float("inf"), "30"):
            candidate = copy.deepcopy(valid)
            candidate["value"]["rotation"] = angle
            cases.append(candidate)
        for field, value in (("width", 0), ("height", -1), ("x", float("nan"))):
            candidate = copy.deepcopy(valid)
            candidate["value"][field] = value
            cases.append(candidate)
        image_rotation = copy.deepcopy(valid)
        image_rotation["image_rotation"] = 90
        cases.append(image_rotation)
        for candidate in cases:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                V1Region(candidate, SIZE)
        with self.assertRaises(ValueError):
            V1Region(valid, (SIZE[0], SIZE[1] + 1))

    def test_approved_crop_binds_rotated_pixels_and_full_geometry(self):
        image = coordinate_image()
        projected = V1Region(region(120, 30, 60, 20, 30), SIZE)
        expected = projected.crop(image)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "ocr_crops").mkdir()
            path = root / "ocr_crops" / "reviewed.png"
            expected.save(path)
            row = {
                "annotation_id": "123",
                "confirmed_transcription": "29NOV2021",
                "review_status": "accepted",
                "crop_path": "ocr_crops/reviewed.png",
                "crop_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "crop_bounds": json.dumps(projected.crop_geometry),
            }
            text, data, digest = approved_crop(row, 123, expected, projected.crop_geometry, root)
            self.assertEqual(text, row["confirmed_transcription"])
            self.assertEqual(data, path.read_bytes())
            self.assertEqual(digest, row["crop_sha256"])
            other = V1Region(region(120, 30, 60, 20, 31), SIZE)
            with self.assertRaisesRegex(ValueError, "different annotation coordinates"):
                approved_crop(row, 123, other.crop(image), other.crop_geometry, root)
            # Updating only the declared digest cannot turn unrelated pixels
            # into an approved crop from the reviewed angled region.
            Image.new("RGB", expected.size, "white").save(path)
            row["crop_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "pixels do not match"):
                approved_crop(row, 123, expected, projected.crop_geometry, root)


if __name__ == "__main__":
    unittest.main()
