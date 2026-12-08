"""Verify that the V1 Active training files match the accepted child annotations."""

import hashlib
import json
import math
import re
from pathlib import Path, PurePosixPath

from PIL import Image

if __package__:
    from .verify_published_dataset import sha256_file
    from .verify_v1_active_release_inputs import bare_hash, require, unique_index
else:
    from verify_published_dataset import sha256_file
    from verify_v1_active_release_inputs import bare_hash, require, unique_index


YOLO_TOLERANCE = 1e-10


def child_file(root, key):
    relative = PurePosixPath(key)
    require(not relative.is_absolute() and '..' not in relative.parts and relative.as_posix() == key,
            'Invalid V1 child artifact path.')
    file = root / relative
    require(file.resolve() == root / relative and file.is_file(), 'Missing or redirected V1 child artifact.')
    return file


def expected_yolo_box(box, size):
    width, height = size
    x1, y1, x2, y2 = (box[key] for key in ('x1', 'y1', 'x2', 'y2'))
    require(box['label'] == 'date_region' and all(type(value) in (int, float) and math.isfinite(value)
            for value in (x1, y1, x2, y2)) and 0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height,
            'Accepted date region has invalid pixel geometry.')
    return ((x1 + x2) / (2 * width), (y1 + y2) / (2 * height), (x2 - x1) / width, (y2 - y1) / height)


def verify_yolo(file, boxes, image_size):
    lines = file.read_text(encoding='ascii').splitlines()
    require(len(lines) == len(boxes), 'YOLO row count differs from accepted date regions.')
    for line, box in zip(lines, boxes):
        fields = line.split()
        require(len(fields) == 5 and fields[0] == '0', 'Expected a class 0 YOLO row with four coordinates.')
        coordinates = [float(value) for value in fields[1:]]
        expected = expected_yolo_box(box, image_size)
        require(all(math.isfinite(value) and 0 <= value <= 1
                    and math.isclose(value, target, rel_tol=0, abs_tol=YOLO_TOLERANCE)
                    for value, target in zip(coordinates, expected)) and min(coordinates[2:]) > 0,
                'YOLO geometry differs from the accepted date region.')


def expected_ocr(root, review_id, crops, annotation):
    boxes = annotation['boxes']
    by_box = unique_index(annotation['ocr'], lambda row: row['box_index'])
    require(boxes and len(crops) == len(boxes) and all(type(index) is int for index in by_box)
            and set(by_box) == set(range(len(boxes))), 'Accepted OCR must cover each date box exactly once.')
    rows = {}
    # Staging writes provenance crops and accepted annotation boxes in the same order.
    for index, crop in enumerate(crops):
        region_key = hashlib.sha256(crop['region_id'].encode('utf-8')).hexdigest()[:24]
        path = f'images/{review_id}_{region_key}.png'
        text = by_box[index]['raw_text']
        require(crop['path'] == f'ocr/{path}' and path not in rows, 'OCR crop path differs from its date region.')
        require(isinstance(text, str) and text and not any(char in text for char in '\t\r\n'),
                'Accepted OCR contains invalid raw text.')
        digest = sha256_file(child_file(root, f'train-additions/{crop["path"]}'))
        require(bare_hash(digest) == bare_hash(crop['sha256']), 'OCR crop SHA-256 differs from provenance.')
        rows[path] = text
    return rows


def verify_training_semantics(objects_dir, additions, provenance, prefix):
    """Check only the eight child-image training pairs and nine OCR crops."""
    try:
        root = Path(objects_dir).resolve(strict=True)
        by_sample = unique_index(provenance, lambda row: row['sample_id'])
        require(by_sample.keys() == additions.keys() and len(additions) == 8,
                'Private provenance must cover the eight V1 Active child samples.')
        expected = {}
        for sample_id, row in additions.items():
            source = by_sample[sample_id]
            review_id, annotation_id = source['review_id'], row['annotation_id']
            image_path = source['image_path']
            label_path = f'yolo/labels/train/{review_id}.txt'
            annotation_key = f'annotations/{annotation_id}.json'
            require(row['split'] == 'train' and re.fullmatch(r'v1-[0-9]{3,}', review_id)
                    and re.fullmatch(r'ann_[0-9A-HJKMNP-TV-Z]{26}', annotation_id)
                    and re.fullmatch(rf'yolo/images/train/{review_id}\.(?:jpg|jpeg|png)', image_path)
                    and source['yolo_label_path'] == label_path and row['annotation_uri'] == f'{prefix}/{annotation_key}'
                    and row['image_uri'] == f'{prefix}/train-additions/{image_path}',
                    'Expected only declared V1 Active child training paths.')
            annotation = json.loads(child_file(root, annotation_key).read_bytes())
            require(annotation['sample_id'] == sample_id and annotation['annotation_id'] == annotation_id,
                    'Child training annotation identity does not match the manifest.')
            with Image.open(child_file(root, f'train-additions/{image_path}')) as image:
                verify_yolo(child_file(root, f'train-additions/{label_path}'), annotation['boxes'], image.size)
            crops = expected_ocr(root, review_id, source['ocr_crops'], annotation)
            require(not expected.keys() & crops.keys(), 'Duplicate OCR crop path across V1 Active samples.')
            expected.update(crops)

        lines = child_file(root, 'train-additions/ocr/train.txt').read_text(encoding='utf-8').removesuffix('\n').split('\n')
        observed = {}
        for line in lines:
            path, separator, text = line.partition('\t')
            require(separator and '\t' not in text and path not in observed, 'Malformed or duplicate OCR training row.')
            observed[path] = text
        require(len(expected) == 9 and observed == expected, 'OCR training paths or raw text differ from the nine accepted crops.')
    except (OSError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('Unable to verify V1 Active training files.') from exc
