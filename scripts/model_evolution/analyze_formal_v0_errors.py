#!/usr/bin/env python3
"""Read-only VAL error attribution for B's frozen V0 detector/E2E reports.

This does not run inference, read locked_test data, or infer causes from mismatches.
Aggregate output has no per-sample text/IDs; case index is PRIVATE.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path


class AnalysisError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise AnalysisError(message)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def distance(left, right):
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1,
                               previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def safe_int(value):
    return type(value) is int and value >= 0


def analyze(stage, report, *, stage_sha256, cer=None):
    require(stage.get('schema_version') == 'b-real-e2e-val-v1' and
            stage.get('status') == 'detector_completed', 'invalid detector stage')
    require(report.get('schema_version') == 'b-real-e2e-val-report-v1' and
            report.get('status') == 'completed' and report.get('eval_split') == 'val',
            'invalid E2E VAL report')
    for key in ('dataset_id', 'manifest_sha256', 'pipeline_version',
                'yolo_weights_sha256', 'val_images', 'gt_regions',
                'predicted_regions', 'matched_regions', 'iou_threshold'):
        require(stage.get(key) == report.get(key), f'provenance/total mismatch: {key}')
    require(stage.get('locked_test_object_reads') == 0 and
            report.get('locked_test_object_reads') == 0, 'locked_test access reported')
    require(report.get('detector_stage_sha256') == 'sha256:' + stage_sha256,
            'detector stage SHA mismatch')
    threshold = stage['iou_threshold']
    require(type(threshold) in (float, int) and 0 < threshold <= 1,
            'invalid IoU threshold')
    arows, brows = stage.get('rows'), report.get('rows')
    require(isinstance(arows, list) and isinstance(brows, list) and
            len(arows) == len(brows) == stage['val_images'] and len(arows) > 0,
            'VAL image rows mismatch')
    require(len({r.get('sample_id') for r in arows}) == len(arows),
            'duplicate sample_id')

    totals = Counter()
    image_failure_types = Counter()
    mismatch_by_iou = Counter()
    mismatch_edit_dist = Counter()
    private_cases = []
    for a, b in zip(arows, brows):
        require(a.get('sample_id') == b.get('sample_id'), 'sample_id/order mismatch')
        gt_count = a.get('gt_count')
        apreds, bpreds = a.get('predictions'), b.get('predictions')
        require(safe_int(gt_count) and isinstance(apreds, list) and
                isinstance(bpreds, list) and len(apreds) == len(bpreds),
                'invalid per-image GT/pred count')
        matched_indexes = set()
        failed = set()
        cases = []
        for j, (pa, pb) in enumerate(zip(apreds, bpreds)):
            require(pa.get('box_index') == pb.get('box_index') == j,
                    'prediction ordering/index mismatch')
            idx = pa.get('gt_box_index')
            require(idx == pb.get('gt_box_index'), 'GT assignment mismatch')
            require(isinstance(pb.get('raw_text'), str), 'raw OCR text unavailable')
            if idx is None:
                require(pa.get('gt_text') is None and pb.get('gt_text') is None and
                        pb.get('exact') is False and pa.get('iou') is None,
                        'unmatched prediction inconsistent')
                totals['extra_predictions'] += 1
                failed.add('extra_prediction')
                cases.append({'type': 'extra_prediction', 'box_index': j,
                              'raw_text': pb['raw_text'],
                              'det_confidence': pa.get('det_confidence'),
                              'crop_xyxy': pa.get('crop_xyxy')})
                continue
            require(safe_int(idx) and idx < gt_count and idx not in matched_indexes,
                    'invalid/duplicate matched GT index')
            matched_indexes.add(idx)
            iou = pa.get('iou')
            require(type(iou) in (int, float) and threshold <= iou <= 1,
                    'matched prediction below IoU threshold')
            gt = pa.get('gt_text')
            pred = pb['raw_text']
            require(isinstance(gt, str) and pb.get('gt_text') == gt and
                    type(pb.get('exact')) is bool and pb['exact'] == (gt == pred),
                    'OCR exact or GT text mismatch')
            totals['matched_predictions'] += 1
            if gt == pred:
                totals['matched_text_exact'] += 1
            else:
                totals['matched_text_mismatch'] += 1
                failed.add('matched_text_mismatch')
                edits = distance(gt, pred)
                mismatch_edit_dist[str(edits)] += 1
                mismatch_by_iou['0.50-0.75' if iou < 0.75 else '0.75-1.00'] += 1
                totals['matched_text_error_edits'] += edits
                cases.append({'type': 'matched_text_mismatch', 'box_index': j,
                              'gt_box_index': idx, 'iou': iou, 'gt_text': gt,
                              'raw_text': pred, 'edit_distance': edits,
                              'det_confidence': pa.get('det_confidence'),
                              'ocr_confidence': pb.get('ocr_confidence'),
                              'crop_xyxy': pa.get('crop_xyxy')})
            totals['matched_gt_characters'] += len(gt)
        missed = sorted(set(range(gt_count)) - matched_indexes)
        if missed:
            failed.add('unmatched_gt')
            totals['unmatched_gt'] += len(missed)
            cases.extend({'type': 'unmatched_gt', 'gt_box_index': idx}
                         for idx in missed)
        exact_image = not failed
        require(type(b.get('exact')) is bool and b['exact'] == exact_image,
                'fully correct image flag mismatch')
        totals['fully_correct_images'] += exact_image
        if failed:
            image_failure_types['+'.join(sorted(failed))] += 1
            for tag in failed:
                totals['images_with_' + tag] += 1
            private_cases.append({'sample_id': a['sample_id'],
                                  'failure_types': sorted(failed), 'cases': cases})
        totals['val_images'] += 1
        totals['gt_regions'] += gt_count
        totals['predicted_regions'] += len(apreds)

    expected = {
        'val_images': 'val_images', 'gt_regions': 'gt_regions',
        'predicted_regions': 'predicted_regions',
        'matched_predictions': 'matched_regions',
        'matched_text_exact': 'raw_exact_matched_regions',
        'fully_correct_images': 'fully_correct_images',
    }
    for own, key in expected.items():
        require(totals[own] == report.get(key), f'aggregate mismatch: {key}')
    require(totals['matched_predictions'] + totals['extra_predictions'] ==
            totals['predicted_regions'], 'prediction partition failure')
    require(totals['matched_predictions'] + totals['unmatched_gt'] ==
            totals['gt_regions'], 'GT partition failure')
    require(totals['matched_text_exact'] + totals['matched_text_mismatch'] ==
            totals['matched_predictions'], 'matched partition failure')
    for key, expected_rate in (
        ('detection_box_recall_at_iou50', totals['matched_predictions'] / totals['gt_regions']),
        ('e2e_raw_text_exact_recall_at_iou50', totals['matched_text_exact'] / totals['gt_regions']),
        ('fully_correct_image_rate', totals['fully_correct_images'] / totals['val_images']),
    ):
        require(abs(report.get(key, -1) - expected_rate) < 1e-10,
                f'reported rate mismatch: {key}')

    summary = {
        'schema_version': 'b-v0-val-error-analysis-v1', 'status': 'completed',
        'eval_split': 'val', 'dataset_id': report['dataset_id'],
        'manifest_sha256': report['manifest_sha256'],
        'pipeline_version': report['pipeline_version'],
        'e2e_detector_stage_sha256': report['detector_stage_sha256'],
        'yolo_weights_sha256': report['yolo_weights_sha256'],
        'ocr_weights_sha256': report['ocr_weights_sha256'],
        'locked_test_object_reads': 0,
        'val_images': totals['val_images'], 'gt_regions': totals['gt_regions'],
        'predicted_regions': totals['predicted_regions'],
        'matched_gt_and_text_correct': totals['matched_text_exact'],
        'matched_gt_but_text_mismatch': totals['matched_text_mismatch'],
        'unmatched_gt_at_iou_threshold': totals['unmatched_gt'],
        'extra_unmatched_predictions': totals['extra_predictions'],
        'fully_correct_images': totals['fully_correct_images'],
        'images_with_any_error': totals['val_images'] - totals['fully_correct_images'],
        'image_error_type_overlaps': dict(sorted(image_failure_types.items())),
        'images_with_each_failure_type': {
            k: totals['images_with_' + k] for k in
            ('unmatched_gt', 'matched_text_mismatch', 'extra_prediction')
        },
        'matched_pred_crop_edit_distance_sum': totals['matched_text_error_edits'],
        'matched_pred_crop_gt_characters': totals['matched_gt_characters'],
        'matched_pred_crop_cer': (totals['matched_text_error_edits'] /
                                  totals['matched_gt_characters']
                                  if totals['matched_gt_characters'] else None),
        'mismatch_edit_distance_histogram': dict(sorted(mismatch_edit_dist.items(),
                                                       key=lambda x: int(x[0]))),
        'mismatch_iou_bands': dict(sorted(mismatch_by_iou.items())),
        'interpretation': (
            'These are observable VAL error categories, not root-cause labels. '
            'Unmatched GT may reflect a missed box or insufficient IoU; '
            'matched text mismatch may reflect crop geometry, image quality, '
            'or recognizer error. Extra predictions can be unmatched at IoU>=threshold. '
            'GT-crop CER is a DIFFERENT evaluation unit from predicted-crop CER.'
        ),
    }
    if cer is not None:
        require(cer.get('schema_version') == 'b-formal-ocr-val-cer-v1' and
                cer.get('status') == 'completed' and cer.get('eval_split') == 'val' and
                cer.get('dataset_id') == report['dataset_id'] and
                cer.get('manifest_sha256') == report['manifest_sha256'] and
                cer.get('ocr_weights_sha256') == report['ocr_weights_sha256'] and
                cer.get('locked_test_object_reads') == 0,
                'GT-crop CER provenance mismatch')
        n = cer.get('ocr_val_crops')
        require(safe_int(n) and n > 0 and
                safe_int(cer.get('exact_matched_crops')) and
                cer['exact_matched_crops'] <= n and
                safe_int(cer.get('total_gt_characters')) and
                cer['total_gt_characters'] > 0 and
                safe_int(cer.get('total_levenshtein_distance')) and
                type(cer.get('ocr_cer')) in (int, float) and
                type(cer.get('raw_exact_accuracy')) in (int, float) and
                abs(cer['raw_exact_accuracy'] - cer['exact_matched_crops'] / n) < 1e-10 and
                abs(cer['ocr_cer'] - cer['total_levenshtein_distance'] /
                    cer['total_gt_characters']) < 1e-10, 'GT-crop CER metrics invalid')
        summary['independent_gt_crop_ocr'] = {
            'crop_count': n, 'exact_matched_crops': cer['exact_matched_crops'],
            'raw_exact_accuracy': cer['raw_exact_accuracy'],
            'cer': cer['ocr_cer'], 'evaluation_unit': 'GT OCR crops',
        }
    return summary, private_cases


def svg_chart(summary):
    # Only fixed labels and validated integer counts reach the SVG.
    values = [
        ('Matched + exact', summary['matched_gt_and_text_correct'], '#357f76'),
        ('Matched + text mismatch', summary['matched_gt_but_text_mismatch'], '#bd8538'),
        ('Unmatched GT', summary['unmatched_gt_at_iou_threshold'], '#b24f4b'),
    ]
    maximum = summary['gt_regions']
    rects = []
    for i, (label, n, color) in enumerate(values):
        y = 62 + i * 72
        width = round(480 * n / maximum, 2)
        rects.append(f'<text x="25" y="{y}" font-size="14">{label}</text>'
                     f'<rect x="25" y="{y+10}" width="{width}" height="20" '
                     f'fill="{color}" rx="3"/>'
                     f'<text x="{35+width}" y="{y+26}" font-size="13">'
                     f'{n}/{maximum} ({100*n/maximum:.1f}%)</text>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="720" height="310" '
            'viewBox="0 0 720 310"><rect width="720" height="310" fill="white"/>'
            '<text x="25" y="30" font-size="20" font-weight="bold">'
            'V0 VAL GT-region outcomes (IoU &gt;= 0.50)</text>'
            + ''.join(rects) + '<text x="25" y="288" font-size="12">'
            'Extra unmatched predictions are counted separately, not GT-region failures.'
            '</text></svg>')


def run(args):
    root = args.private_root.resolve(strict=True)
    require(root.is_dir(), 'private root must be a directory')
    e2e = args.e2e.resolve(strict=True)
    stage = e2e.parent / 'detector_stage.json'
    require(e2e.is_file() and stage.is_file() and
            e2e.is_relative_to(root) and stage.resolve(strict=True).is_relative_to(root),
            'private E2E/stage inputs not available')
    out = args.out.resolve()
    require(out.is_relative_to(root) and not out.exists(),
            'output must be a NEW path inside private root')
    cer = None
    if args.cer:
        cer_path = args.cer.resolve(strict=True)
        require(cer_path.is_file() and cer_path.is_relative_to(root),
                'CER input must be a private file')
        cer = json.loads(cer_path.read_text(encoding='utf-8'))
    a = json.loads(stage.read_text(encoding='utf-8'))
    b = json.loads(e2e.read_text(encoding='utf-8'))
    summary, cases = analyze(a, b, stage_sha256=sha256(stage), cer=cer)
    summary['e2e_report_sha256'] = 'sha256:' + sha256(e2e)
    out.mkdir(parents=True)
    (out / 'error_analysis_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (out / 'error_cases_PRIVATE.json').write_text(
        json.dumps({'status': 'private', 'eval_split': 'val', 'rows': cases},
                   ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with (out / 'error_counts.csv').open('x', newline='', encoding='utf-8') as fh:
        writer = csv.writer(fh)
        writer.writerow(['category', 'count', 'denominator', 'unit'])
        for field in ('matched_gt_and_text_correct', 'matched_gt_but_text_mismatch',
                      'unmatched_gt_at_iou_threshold'):
            writer.writerow([field, summary[field], summary['gt_regions'], 'GT regions'])
        writer.writerow(['extra_unmatched_predictions', summary['extra_unmatched_predictions'],
                         summary['predicted_regions'], 'predictions'])
        writer.writerow(['fully_correct_images', summary['fully_correct_images'],
                         summary['val_images'], 'original images'])
        writer.writerow(['images_with_any_error', summary['images_with_any_error'],
                         summary['val_images'], 'original images'])
    (out / 'gt_region_error_breakdown.svg').write_text(svg_chart(summary), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ('manifest_sha256', 'dataset_id', 'yolo_weights_sha256',
                                   'ocr_weights_sha256', 'pipeline_version',
                                   'e2e_detector_stage_sha256', 'e2e_report_sha256')},
                     ensure_ascii=False, indent=2))
    print('FORMAL V0 VAL ERROR ANALYSIS: PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private-root', type=Path, default=Path('/workspace/private_dateloop'))
    parser.add_argument('--e2e', type=Path, required=True)
    parser.add_argument('--cer', type=Path, help='Optional independent GT-crop OCR report')
    parser.add_argument('--out', type=Path, required=True)
    run(parser.parse_args())


if __name__ == '__main__':
    main()