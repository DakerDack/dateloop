import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.v1_increment_training_semantics import verify_training_semantics


class V1IncrementTrainingSemanticsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.prefix = 's3://fixtures/datasets/child'
        self.additions, self.provenance, ocr_rows = {}, [], []
        for number in range(1, 9):
            review_id = f'v1-{number:03d}'
            sample_id = f'smp_{number:026d}'
            annotation_id = f'ann_{number:026d}'
            image_path = f'yolo/images/train/{review_id}.png'
            label_path = f'yolo/labels/train/{review_id}.txt'
            annotation_key = f'annotations/{annotation_id}.json'
            Image.new('RGB', (200, 100)).save(self.path(f'train-additions/{image_path}'))
            boxes = [{'x1': 10, 'x2': 60, 'y1': 20, 'y2': 40, 'label': 'date_region'}]
            yolo = ['0 0.175 0.3 0.25 0.2']
            if number == 1:
                boxes.append({'x1': 90.123456789, 'x2': 130, 'y1': 50, 'y2': 75, 'label': 'date_region'})
                yolo.append('0 0.550308641972 0.625 0.199382716055 0.25')
            crops, ocr = [], []
            for index in range(len(boxes)):
                region_id = f'region-{index}'
                suffix = hashlib.sha256(region_id.encode()).hexdigest()[:24]
                crop = f'ocr/images/{review_id}_{suffix}.png'
                asset = self.path(f'train-additions/{crop}')
                Image.new('RGB', (30, 12), (number, index, 0)).save(asset)
                crops.append({'path': crop, 'region_id': region_id, 'sha256': hashlib.sha256(asset.read_bytes()).hexdigest()})
                text = f' AUG {number} / {index} '
                ocr.append({'box_index': index, 'raw_text': text})
                ocr_rows.append(f'{crop.removeprefix("ocr/")}\t{text}\n')
            self.path(f'train-additions/{label_path}').write_text('\n'.join(yolo) + '\n', encoding='ascii')
            self.path(annotation_key).write_text(json.dumps({'sample_id': sample_id, 'annotation_id': annotation_id,
                'boxes': boxes, 'ocr': ocr[::-1]}), encoding='utf-8')
            self.additions[sample_id] = {'sample_id': sample_id, 'annotation_id': annotation_id, 'split': 'train',
                'image_uri': f'{self.prefix}/train-additions/{image_path}', 'annotation_uri': f'{self.prefix}/{annotation_key}'}
            self.provenance.append({'sample_id': sample_id, 'review_id': review_id, 'image_path': image_path,
                'yolo_label_path': label_path, 'ocr_crops': crops})
        self.train = self.path('train-additions/ocr/train.txt')
        self.train.write_text(''.join(ocr_rows), encoding='utf-8')

    def path(self, key):
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def check(self):
        verify_training_semantics(self.root, self.additions, self.provenance, self.prefix)

    def test_checks_eight_images_and_preserves_raw_ocr_text_by_box_index(self):
        self.check()

    def test_rejects_normalized_duplicate_missing_and_swapped_ocr_rows(self):
        lines = self.train.read_text(encoding='utf-8').splitlines(keepends=True)
        for mutated in (
            [lines[0].replace(' AUG', 'AUG'), *lines[1:]],
            [lines[0], lines[0], *lines[2:]],
            lines[:-1],
            [lines[0].replace(' / 0 ', ' / 1 '), lines[1].replace(' / 1 ', ' / 0 '), *lines[2:]],
        ):
            with self.subTest(mutated=mutated[0]):
                self.train.write_text(''.join(mutated), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'OCR training row|OCR training paths'):
                    self.check()

    def test_rejects_ocr_crop_hash_mismatch(self):
        crop = self.provenance[0]['ocr_crops'][0]['path']
        self.path(f'train-additions/{crop}').write_bytes(b'changed crop')
        with self.assertRaisesRegex(ValueError, 'OCR crop SHA-256'):
            self.check()

    def test_rejects_wrong_category_nonfinite_geometry_and_missing_yolo_row(self):
        label = self.path('train-additions/yolo/labels/train/v1-001.txt')
        first, second = label.read_text(encoding='ascii').splitlines()
        for mutated in (f'1{first[1:]}\n{second}\n', f'0 nan 0.3 0.25 0.2\n{second}\n',
                        f'0 0.1751 0.3 0.25 0.2\n{second}\n', f'{first}\n', f'{second}\n{first}\n'):
            with self.subTest(mutated=mutated):
                label.write_text(mutated, encoding='ascii')
                with self.assertRaisesRegex(ValueError, 'YOLO'):
                    self.check()

    def test_rejects_non_train_rows_before_opening_their_objects(self):
        next(iter(self.additions.values()))['split'] = 'locked_test'
        with self.assertRaisesRegex(ValueError, 'only declared V1 Active child training paths'):
            self.check()
