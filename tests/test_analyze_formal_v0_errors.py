import importlib.util
import json
import hashlib
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / 'scripts/model_evolution/analyze_formal_v0_errors.py'
spec = importlib.util.spec_from_file_location('analyze_formal_v0_errors', MODULE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def fixture_reports(tmp_path):
    stage = {
        'schema_version': 'b-real-e2e-val-v1', 'status': 'detector_completed',
        'eval_split': 'val', 'dataset_id': 'ds_test', 'manifest_sha256': 'sha256:m',
        'pipeline_version': 'pipeline-v1', 'yolo_weights_sha256': 'sha256:y',
        'val_images': 3, 'gt_regions': 4, 'predicted_regions': 4,
        'matched_regions': 3, 'iou_threshold': 0.5,
        'locked_test_object_reads': 0,
        'rows': [
            {'sample_id': 'a', 'gt_count': 2, 'predictions': [
                {'box_index': 0, 'gt_box_index': 0, 'gt_text': '2026', 'iou': 0.9,
                 'det_confidence': 0.8, 'crop_xyxy': [0, 0, 20, 20]},
                {'box_index': 1, 'gt_box_index': 1, 'gt_text': '2027', 'iou': 0.65,
                 'det_confidence': 0.81, 'crop_xyxy': [20, 0, 40, 20]},
            ]},
            {'sample_id': 'b', 'gt_count': 1, 'predictions': [
                {'box_index': 0, 'gt_box_index': None, 'gt_text': None, 'iou': None,
                 'det_confidence': 0.6, 'crop_xyxy': [0, 0, 15, 15]},
            ]},
            {'sample_id': 'c', 'gt_count': 1, 'predictions': [
                {'box_index': 0, 'gt_box_index': 0, 'gt_text': '2030', 'iou': 0.99,
                 'det_confidence': 0.9, 'crop_xyxy': [0, 0, 15, 15]},
            ]},
        ],
    }
    stage_path = tmp_path / 'detector_stage.json'
    stage_path.write_text(json.dumps(stage), encoding='utf-8')
    digest = hashlib.sha256(stage_path.read_bytes()).hexdigest()
    report = {
        'schema_version': 'b-real-e2e-val-report-v1', 'status': 'completed',
        'eval_split': 'val', 'dataset_id': 'ds_test', 'manifest_sha256': 'sha256:m',
        'pipeline_version': 'pipeline-v1', 'yolo_weights_sha256': 'sha256:y',
        'ocr_weights_sha256': 'sha256:o',
        'detector_stage_sha256': 'sha256:' + digest, 'val_images': 3,
        'gt_regions': 4, 'predicted_regions': 4, 'matched_regions': 3,
        'raw_exact_matched_regions': 2, 'iou_threshold': 0.5,
        'fully_correct_images': 1, 'detection_box_recall_at_iou50': 3 / 4,
        'e2e_raw_text_exact_recall_at_iou50': 2 / 4,
        'fully_correct_image_rate': 1 / 3, 'locked_test_object_reads': 0,
        'rows': [
            {'sample_id': 'a', 'exact': False, 'predictions': [
                {'box_index': 0, 'gt_box_index': 0, 'gt_text': '2026',
                 'raw_text': '2026', 'exact': True},
                {'box_index': 1, 'gt_box_index': 1, 'gt_text': '2027',
                 'raw_text': '202X', 'exact': False},
            ]},
            {'sample_id': 'b', 'exact': False, 'predictions': [
                {'box_index': 0, 'gt_box_index': None, 'gt_text': None,
                 'raw_text': 'bad', 'exact': False},
            ]},
            {'sample_id': 'c', 'exact': True, 'predictions': [
                {'box_index': 0, 'gt_box_index': 0, 'gt_text': '2030',
                 'raw_text': '2030', 'exact': True},
            ]},
        ],
    }
    return stage, report, digest


def test_analysis_separates_gt_predictions_images(tmp_path):
    stage, report, digest = fixture_reports(tmp_path)
    summary, cases = mod.analyze(stage, report, stage_sha256=digest)
    assert summary['gt_regions'] == 4
    assert summary['matched_gt_and_text_correct'] == 2
    assert summary['matched_gt_but_text_mismatch'] == 1
    assert summary['unmatched_gt_at_iou_threshold'] == 1
    assert summary['extra_unmatched_predictions'] == 1
    assert summary['fully_correct_images'] == 1
    assert summary['images_with_any_error'] == 2
    assert summary['matched_pred_crop_cer'] == 1 / 12
    assert len(cases) == 2 and cases[0]['sample_id'] == 'a'
    assert summary['mismatch_edit_distance_histogram'] == {'1': 1}
    assert summary['image_error_type_overlaps'] == {
        'matched_text_mismatch': 1, 'extra_prediction+unmatched_gt': 1
    }
    svg = mod.svg_chart(summary)
    assert '<svg' in svg and '2027' not in svg and 'sample_id' not in svg


def test_refuse_stage_tamper(tmp_path):
    stage, report, digest = fixture_reports(tmp_path)
    with pytest.raises(mod.AnalysisError, match='SHA'):
        mod.analyze(stage, report, stage_sha256='0' * 64)


def test_refuse_double_matched_gt(tmp_path):
    stage, report, digest = fixture_reports(tmp_path)
    stage['rows'][0]['predictions'][1]['gt_box_index'] = 0
    report['rows'][0]['predictions'][1]['gt_box_index'] = 0
    with pytest.raises(mod.AnalysisError, match='duplicate'):
        mod.analyze(stage, report, stage_sha256=digest)


def test_refuse_locked_test(tmp_path):
    stage, report, digest = fixture_reports(tmp_path)
    report['locked_test_object_reads'] = 1
    with pytest.raises(mod.AnalysisError, match='locked_test'):
        mod.analyze(stage, report, stage_sha256=digest)


def test_refuse_made_up_ocr_exact(tmp_path):
    stage, report, digest = fixture_reports(tmp_path)
    report['rows'][0]['predictions'][1]['exact'] = True
    with pytest.raises(mod.AnalysisError, match='OCR exact'):
        mod.analyze(stage, report, stage_sha256=digest)


def test_reject_wrong_gt_crop_provenance(tmp_path):
    stage, report, digest = fixture_reports(tmp_path)
    cer = {'schema_version': 'b-formal-ocr-val-cer-v1', 'status': 'completed',
           'eval_split': 'val', 'dataset_id': 'wrong',
           'manifest_sha256': 'sha256:m', 'ocr_weights_sha256': 'sha256:o',
           'locked_test_object_reads': 0}
    with pytest.raises(mod.AnalysisError, match='provenance'):
        mod.analyze(stage, report, stage_sha256=digest, cer=cer)


def test_cli_private_root_and_never_overwrite(tmp_path):
    root = tmp_path / 'private_dateloop'
    base = root / 'evaluations' / 'experiment'
    base.mkdir(parents=True)
    stage, report, digest = fixture_reports(base)
    e2e = base / 'e2e_val_report.json'
    e2e.write_text(json.dumps(report), encoding='utf-8')
    out = root / 'evaluations' / 'analysis-r01'
    args = type('Args', (), {'private_root': root, 'e2e': e2e,
                              'out': out, 'cer': None})()
    mod.run(args)
    assert (out / 'error_analysis_summary.json').exists()
    assert (out / 'error_cases_PRIVATE.json').exists()
    assert (out / 'error_counts.csv').exists()
    assert (out / 'gt_region_error_breakdown.svg').exists()
    with pytest.raises(mod.AnalysisError, match='NEW path'):
        mod.run(args)