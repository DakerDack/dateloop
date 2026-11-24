import unittest

from scripts.stage_v1_active_release import annotation_document, merge_manifest
from scripts.v1_region_geometry import V1Region


class StageV1ActiveReleaseTests(unittest.TestCase):
    def test_rotated_annotation_uses_reviewed_bounds_and_keeps_raw_ocr(self):
        region = {
            'id': 'region1',
            'type': 'rectanglelabels',
            'image_rotation': 0,
            'original_width': 200,
            'original_height': 100,
            'value': {'x': 25, 'y': 20, 'width': 40, 'height': 10, 'rotation': 30,
                      'rectanglelabels': ['date_region']},
        }
        geometry = V1Region(region, (200, 100))
        row = {'ocr_paths': [{'region_id': 'region1', 'box_yolo': geometry.yolo_box,
                              'crop_bounds': geometry.crop_geometry, 'text': '2026 / 11 / 24'}]}
        annotation = {'result': [region], 'created_at': '2026-11-24T08:00:00Z'}
        ids = {'sample_id': 'sample-new', 'annotation_id': 'annotation-new', 'annotator_id': 'anon_test'}
        result = annotation_document(row, annotation, (200, 100), ids, 'label-v1', 'date-v0')
        box = result['boxes'][0]
        self.assertAlmostEqual(box['x1'], 45)
        self.assertAlmostEqual(box['y1'], 20)
        self.assertAlmostEqual(box['x2'], 50 + 80 * 3 ** 0.5 / 2)
        self.assertAlmostEqual(box['y2'], 60 + 10 * 3 ** 0.5 / 2)
        self.assertEqual(result['ocr'], [{'box_index': 0, 'raw_text': '2026 / 11 / 24',
                                          'normalize_rule_version': 'date-v0'}])
        row['ocr_paths'][0]['crop_bounds'] = [0, 0, 10, 10]
        with self.assertRaisesRegex(ValueError, 'geometry differs'):
            annotation_document(row, annotation, (200, 100), ids, 'label-v1', 'date-v0')

    def test_merge_keeps_parent_rows_unchanged(self):
        parent = {'rows': [{'sample_id': 'sample-old', 'annotation_id': 'ann-old',
                            'split': 'locked_test', 'group_id': 'locked-group',
                            'image_uri': 's3://parent-bucket/image',
                            'annotation_uri': 's3://parent-bucket/annotation',
                            'image_sha256': 'old-image-hash', 'annotation_sha256': 'old-core-hash'}]}
        addition = {'sample_id': 'sample-new', 'annotation_id': 'ann-new', 'split': 'train', 'group_id': 'commons_1'}
        merged = merge_manifest(parent, [addition], {'dataset_id': 'child'})
        self.assertEqual(merged['rows'], [addition, parent['rows'][0]])

    def test_merge_rejects_parent_group_collision_and_non_train_additions(self):
        parent = {'rows': [{'sample_id': 'sample-old', 'annotation_id': 'ann-old',
                            'split': 'val', 'group_id': 'existing'}]}
        addition = {'sample_id': 'sample-new', 'annotation_id': 'ann-new', 'split': 'train', 'group_id': 'other'}
        for change in ({'group_id': 'existing'}, {'split': 'val'}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'training groups'):
                merge_manifest(parent, [{**addition, **change}], {'dataset_id': 'child'})
