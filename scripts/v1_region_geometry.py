"""Project a Label Studio date rectangle into the two V1 training formats."""

import math

from PIL import Image

if __package__:
    from .refresh_ocr_review import crop_bounds, pixel_edge
else:
    from refresh_ocr_review import crop_bounds, pixel_edge


class V1Region:
    def __init__(self, region, size):
        width, height = size
        value = region['value']
        angle = value.get('rotation', 0)
        if type(angle) not in (int, float) or not math.isfinite(angle):
            raise ValueError('non-finite rectangle rotation')
        angle %= 360
        if angle == 0:
            # Keep the existing padding and pixel coordinates for horizontal crops.
            horizontal = {**region, 'value': {**value, 'rotation': 0}}
            self.crop_geometry = list(crop_bounds(horizontal, size))
            x, y, w, h = (value[key] / 100 for key in ('x', 'y', 'width', 'height'))
            self.yolo_box = [x + w / 2, y + h / 2, w, h]
            self._affine = None
            return

        if (region.get('image_rotation', 0) != 0 or value.get('rectanglelabels') != ['date_region']
                or (region.get('original_width'), region.get('original_height')) != size):
            raise ValueError('unexpected label, image rotation, or original dimensions')
        coords = [value[key] for key in ('x', 'y', 'width', 'height')]
        if not all(type(n) in (int, float) and math.isfinite(n) for n in coords):
            raise ValueError('non-finite rectangle coordinate')
        x, y, w, h = [coord * dim / 100 for coord, dim in zip(coords, (width, height, width, height))]
        if w <= 0 or h <= 0:
            raise ValueError('rectangle with zero area or negative dimensions')

        # Label Studio rotates clockwise in image pixels around the serialized top-left corner.
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        right_x, right_y = w * cos, w * sin
        down_x, down_y = -h * sin, h * cos
        xs = (x, x + right_x, x + down_x, x + right_x + down_x)
        ys = (y, y + right_y, y + down_y, y + right_y + down_y)
        left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
        tolerance = 1e-6
        if left < -tolerance or top < -tolerance or right > width + tolerance or bottom > height + tolerance:
            raise ValueError('rotated rectangle extends outside the original image')
        left, top, right, bottom = max(left, 0), max(top, 0), min(right, width), min(bottom, height)
        self.yolo_box = [(left + right) / (2 * width), (top + bottom) / (2 * height),
                         (right - left) / width, (bottom - top) / height]
        out_width, out_height = max(1, pixel_edge(w, math.ceil)), max(1, pixel_edge(h, math.ceil))
        self.crop_geometry = {
            'method': 'label_studio_rotated_rectangle_v1',
            'source_rect_pct': coords,
            'clockwise_degrees': angle,
            'output_size': [out_width, out_height],
            'resampling': 'bicubic',
        }
        # Map the horizontal crop back onto the original angled region, without adding padding.
        self._affine = (right_x / out_width, down_x / out_height, x,
                        right_y / out_width, down_y / out_height, y)

    def crop(self, image):
        if self._affine is None:
            return image.crop(self.crop_geometry)
        return image.transform(tuple(self.crop_geometry['output_size']), Image.Transform.AFFINE,
                               self._affine, resample=Image.Resampling.BICUBIC)
