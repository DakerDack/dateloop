"""Turn a V1 Label Studio export into review worksheets and two training additions."""

import argparse
import csv
import json
import math
import re
import tempfile
from collections import Counter, defaultdict
from io import BytesIO, StringIO
from pathlib import Path, PurePosixPath
from statistics import median
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image

from build_reviewed_dataset import OCR_FIELDS, package_image, sha256
from check_review_readiness import DETECTION_FIELDS, has_review_provenance, read_csv
from prepare_v1_annotation_intake import IMAGE_SUFFIXES, read_json, require, sha256_file, verify_freeze, write_json
from refresh_ocr_review import active_detection, unique_index
from score_annotation_efficiency_trial import task_index, timestamp
from v1_region_geometry import V1Region


ASSIGNMENT_FIELDS = {'trial_id', 'arm', 'sample_id', 'group_id', 'image_sha256'}
TIME_FIELDS = ('initial_box_sec', 'initial_ocr_sec', 'qa_sec', 'rework_sec')
EFFORT_FIELDS = ('review_id', *TIME_FIELDS, 'timing_source', 'timing_note')
OCR_REVIEW_FIELDS = (*sorted(OCR_FIELDS), 'reviewer', 'reviewed_at')
ATTRIBUTION_FIELDS = ('sample_id', 'group_id', 'title', 'author', 'license', 'license_url', 'source_url',
                      'preview_url', 'preview_width', 'preview_height', 'asset_sha256')


def csv_bytes(fields, rows):
    stream = StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('utf-8-sig')


def write_csv(path, fields, rows):
    path.write_bytes(csv_bytes(fields, rows))


def box_identity(annotation):
    result = json.dumps(annotation['result'], sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    return str(annotation['id']), sha256(result.encode('utf-8'))


def load_submissions(args, freeze, *, export_path=None):
    count, seed = verify_freeze(freeze)
    intake = args.intake
    receipt = read_json(intake / 'intake_receipt.json')
    require(receipt['status'] == 'prepared_pending_real_annotation' and receipt['images_per_arm'] == count
            and receipt['selection_seed'] == seed and receipt['group_overlap'] == 0,
            'Intake receipt differs from the frozen protocol.')
    for path, key in ((args.freeze_record, 'freeze_record_sha256'), (intake / 'tasks.json', 'task_file_sha256'),
                      (intake / 'assignments_private.csv', 'assignments_sha256')):
        require(sha256_file(path) == receipt[key], f'Intake binding changed: {path.name}')
    assignments = unique_index(read_csv(intake / 'assignments_private.csv', ASSIGNMENT_FIELDS), lambda r: r['trial_id'])
    require(Counter(r['arm'] for r in assignments.values()) == {'active': count, 'random': count}
            and len(assignments) == receipt['tasks'], 'Assignments differ from the frozen budget.')
    for key in ('sample_id', 'group_id', 'image_sha256'):
        values = {row[key] for row in assignments.values()}
        require('' not in values and len(values) == len(assignments), f'Incomplete or duplicate assignment {key}.')

    tasks = task_index(read_json(intake / 'tasks.json'))
    submissions = task_index(read_json(export_path or args.label_studio_export))
    require(submissions.keys() == tasks.keys() == assignments.keys(), 'Export must cover all assigned tasks exactly once.')
    examples = {}
    task_ids, annotation_ids = set(), set()
    for rid, assignment in assignments.items():
        require(re.fullmatch(r'v1-[0-9]{3,}', rid), f'Unexpected task identifier: {rid}')
        task = submissions[rid]
        expected_url = tasks[rid]['data']['image']
        require(task['data']['image'] == expected_url and not task.get('predictions'), f'Unexpected image or predictions: {rid}')
        filename = PurePosixPath(unquote(urlsplit(expected_url).query.removeprefix('d='))).name
        image_name = PurePosixPath(filename)
        require(image_name.stem == rid and image_name.suffix in IMAGE_SUFFIXES, f'Unexpected image name: {rid}')
        path = intake / 'images' / filename
        require(sha256_file(path) == assignment['image_sha256'], f'Intake image bytes changed: {rid}')

        annotation = active_detection(task, rid)
        operator = annotation['completed_by']
        if isinstance(operator, dict):
            operator = operator.get('id')
        require(type(operator) is int and operator == args.labeler_id and args.labeler_id > 0
                and type(task['id']) is int and task['id'] > 0 and task['id'] not in task_ids
                and annotation['id'] not in annotation_ids,
                f'Unexpected annotator or duplicate task/annotation ID: {rid}')
        timestamp(annotation)
        task_ids.add(task['id'])
        annotation_ids.add(annotation['id'])
        result = annotation['result']
        require(result and all(r['type'] == 'rectanglelabels' and r['id'] for r in result), f'No reviewed date regions: {rid}')
        regions = unique_index(result, lambda region: region['id'])
        examples[rid] = (assignment, path, task['id'], annotation, regions)
    return examples, receipt


def prepare_review(stage, examples):
    boxes, ocr, effort = [], [], []
    (stage / 'ocr_crops').mkdir(parents=True)
    for rid, (_, path, _, annotation, regions) in examples.items():
        annotation_id, result_sha = box_identity(annotation)
        boxes.append({'review_id': rid, 'annotation_id': annotation_id, 'result_sha256': result_sha})
        effort.append({'review_id': rid})
        with Image.open(path) as source:
            require(source.getexif().get(274, 1) == 1, f'Image has unresolved EXIF rotation: {rid}')
            image = source.convert('RGB')
            for region_id, region in regions.items():
                geometry = V1Region(region, image.size)
                relative = f'ocr_crops/{rid}_{sha256(region_id.encode("utf-8"))[:24]}.png'
                crop_path = stage / relative
                geometry.crop(image).save(crop_path)
                ocr.append({'review_id': rid, 'annotation_id': annotation_id, 'annotation_region_id': region_id,
                            'crop_path': relative, 'crop_bounds': json.dumps(geometry.crop_geometry),
                            'crop_sha256': sha256_file(crop_path)})
    write_csv(stage / 'box_review.csv', DETECTION_FIELDS, boxes)
    write_csv(stage / 'ocr_review.csv', OCR_REVIEW_FIELDS, ocr)
    write_csv(stage / 'effort.csv', EFFORT_FIELDS, effort)
    return {'images': len(boxes), 'crops': len(ocr)}


def approved(row, label, reviewer, annotated_at):
    require(row['review_status'] == 'accepted' and has_review_provenance(row)
            and row['reviewer'].strip().casefold() == reviewer
            and timestamp({'created_at': row['reviewed_at']}) >= annotated_at,
            f'Missing or invalid independent review: {label}')


def review_tables(review, examples):
    boxes = unique_index(read_csv(review / 'box_review.csv', set(DETECTION_FIELDS)), lambda r: r['review_id'])
    ocr = unique_index(read_csv(review / 'ocr_review.csv', set(OCR_REVIEW_FIELDS)),
                       lambda r: (r['review_id'], r['annotation_region_id']))
    effort = unique_index(read_csv(review / 'effort.csv', set(EFFORT_FIELDS)), lambda r: r['review_id'])
    expected_regions = {(rid, region) for rid, (_, _, _, _, regions) in examples.items() for region in regions}
    require(boxes.keys() == effort.keys() == examples.keys() and ocr.keys() == expected_regions,
            'Review and effort must cover the exact assignments and date regions.')
    return boxes, ocr, effort


def reviewer_submission(data, task_id, annotation, operator_id):
    projected = {key: annotation[key] for key in ('id', 'created_at', 'was_cancelled', 'result')}
    projected['completed_by'] = operator_id
    if annotation.get('updated_at'):
        projected['updated_at'] = annotation['updated_at']
    return {'data': data, 'id': task_id, 'annotations': [projected]}


def review_handoff(stage, args, freeze, examples, receipt):
    boxes, ocr, effort = review_tables(args.review_dir, examples)
    first_examples, _ = load_submissions(args, freeze, export_path=args.first_label_studio_export)
    task_rows, first_submissions, submissions, files = [], [], [], {}
    for rid, (assignment, path, task_id, annotation, regions) in examples.items():
        _, _, first_task_id, first_annotation, _ = first_examples[rid]
        require(first_task_id == task_id and timestamp(first_annotation) <= timestamp(annotation),
                f'First annotation does not match task or precede current annotation: {rid}')
        box = boxes[rid]
        require((box['annotation_id'], box['result_sha256']) == box_identity(annotation),
                f'Detection changed after review worksheet generation: {rid}')
        image_path = f'images/{path.name}'
        image_bytes = path.read_bytes()
        require(sha256(image_bytes) == assignment['image_sha256'], f'Intake image bytes changed: {rid}')
        files[image_path] = image_bytes
        data = {'trial_id': rid, 'image': image_path}
        task_rows.append({'data': data, 'id': task_id})
        first_submissions.append(reviewer_submission(data, task_id, first_annotation, args.labeler_id))
        submissions.append(reviewer_submission(data, task_id, annotation, args.labeler_id))
        with Image.open(BytesIO(image_bytes)) as source:
            for region_id, region in regions.items():
                row = ocr[rid, region_id]
                relative = f'ocr_crops/{rid}_{sha256(region_id.encode("utf-8"))[:24]}.png'
                require(row['crop_path'] == relative and row['annotation_id'] == box['annotation_id']
                        and json.loads(row['crop_bounds']) == V1Region(region, source.size).crop_geometry,
                        f'OCR worksheet refers to a different region: {rid}/{region_id}')
                crop_bytes = (args.review_dir / relative).read_bytes()
                require(sha256(crop_bytes) == row['crop_sha256'], f'OCR crop bytes changed: {rid}/{region_id}')
                files[relative] = crop_bytes

    for name, payload in (('tasks.json', task_rows), ('first_annotations.json', first_submissions),
                          ('review_annotations.json', submissions), ('intake_receipt.json', receipt)):
        files[name] = (json.dumps(payload, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    for name, columns, rows in (('box_review.csv', DETECTION_FIELDS, boxes), ('ocr_review.csv', OCR_REVIEW_FIELDS, ocr),
                                ('effort.csv', EFFORT_FIELDS, effort)):
        files[name] = csv_bytes(columns, ({key: row[key] for key in columns} for row in rows.values()))
    summary = {'status': 'prepared_for_independent_review', 'images': len(task_rows), 'crops': len(ocr),
               'files_sha256': {name: sha256(data) for name, data in files.items()},
               'first_export_sha256': sha256_file(args.first_label_studio_export),
               'current_export_sha256': sha256_file(args.label_studio_export),
               'freeze_record_sha256': receipt['freeze_record_sha256']}
    archive = stage / 'reviewer_handoff.zip'
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
        bundle.writestr('review_handoff_receipt.json', json.dumps(summary, indent=2) + '\n')
    return {'images': len(task_rows), 'crops': len(ocr), 'bundle': archive.name, 'sha256': sha256_file(archive)}


def validate_effort(entries):
    for rid, row in entries.items():
        for key in TIME_FIELDS:
            value = row[key].strip()
            if value:
                seconds = float(value)
                require(math.isfinite(seconds) and seconds >= 0 and row['timing_source'].strip(),
                        f'Invalid or unsourced time: {rid}/{key}')
                row[key] = seconds
            else:
                require(row['timing_note'].strip(), f'Missing time requires a reason: {rid}/{key}')
                row[key] = None


def arm_package(path, rows):
    labels = [f"{crop['path'].removeprefix('ocr/')}\t{crop['text']}" for row in rows for crop in row['ocr_paths']]
    (path / 'ocr/train.txt').write_text('\n'.join(labels) + '\n', encoding='utf-8')
    totals = {}
    for key in TIME_FIELDS:
        values = [r['effort'][key] for r in rows if r['effort'][key] is not None]
        totals[key] = {'valid': len(values), 'sum': sum(values) if values else None,
                       'median': median(values) if values else None}
    counts = {'images': len(rows), 'groups': len(rows), 'regions': len(labels)}
    write_json(path / 'manifest.json', {'split': 'train', 'counts': counts, 'effort_totals': totals, 'rows': rows})
    return counts


def build_additions(stage, args, freeze, examples, receipt):
    review = args.review_dir
    reviewer = freeze['A_independent_reviewer'].strip().casefold()
    boxes, indexed_ocr, effort = review_tables(review, examples)
    validate_effort(effort)

    require(sha256_file(args.source_audit) == freeze['source_and_v0_exclusion_audit_sha256'], 'Source audit differs from the freeze.')
    sources = unique_index(read_json(args.source_audit)['records'], lambda row: row['sample_id'])
    arms = defaultdict(list)
    for arm in ('active', 'random'):
        for directory in ('yolo/images/train', 'yolo/labels/train', 'ocr/images', 'annotations'):
            (stage / arm / directory).mkdir(parents=True)
    for rid, (assignment, path, task_id, annotation, regions) in examples.items():
        annotated_at = timestamp(annotation)
        box = boxes[rid]
        approved(box, rid, reviewer, annotated_at)
        require((box['annotation_id'], box['result_sha256']) == box_identity(annotation), f'Detection changed after review: {rid}')
        ocr = {region: indexed_ocr[rid, region] for region in regions}
        for region, row in ocr.items():
            approved(row, f'{rid}/{region}', reviewer, annotated_at)
        arm = assignment['arm']
        source = sources[assignment['sample_id']]
        require((source['group_id'], source['asset_sha256']) == (assignment['group_id'], assignment['image_sha256']),
                f'Source attribution differs from the assignment: {rid}')
        row = package_image(stage / arm, {**assignment, 'review_id': rid, 'split': 'train'}, annotation,
                            args.intake, ocr, review, image_name=path.name, region_geometry=V1Region)
        ocr_reviews = [{key: review_row[key] for key in ('annotation_region_id', 'reviewer', 'reviewed_at')}
                       for review_row in ocr.values()]
        arms[arm].append({**row, 'sample_id': assignment['sample_id'], 'label_studio_task_id': task_id,
                          'label_studio_annotation_id': annotation['id'], 'annotator': freeze['A_labeler'],
                          'box_review': box, 'ocr_reviews': ocr_reviews, 'effort': effort[rid],
                          'attribution': {field: source[field] for field in ATTRIBUTION_FIELDS}})
    counts = {arm: arm_package(stage / arm, rows) for arm, rows in arms.items()}
    write_json(stage / 'handoff_receipt.json', {
        'status': 'independently_reviewed_training_additions', 'counts': counts, 'group_overlap': 0,
        'v0_manifest_sha256': freeze['v0_manifest_sha256'], 'selection_sha256': receipt['selection_sha256'],
        'intake_receipt_sha256': sha256_file(args.intake / 'intake_receipt.json'),
        'label_studio_export_sha256': sha256_file(args.label_studio_export),
        'arm_manifest_sha256': {arm: sha256_file(stage / arm / 'manifest.json') for arm in arms},
    })
    return counts


def run(args):
    require(not args.output.exists(), 'Choose a new output directory.')
    freeze = read_json(args.freeze_record)
    examples, receipt = load_submissions(args, freeze)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix='.v1-review-') as temp:
        stage = Path(temp) / 'result'
        stage.mkdir()
        if args.mode == 'prepare-review':
            result = prepare_review(stage, examples)
        elif args.mode == 'review-handoff':
            result = review_handoff(stage, args, freeze, examples, receipt)
        else:
            result = build_additions(stage, args, freeze, examples, receipt)
        stage.rename(args.output)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode in ('prepare-review', 'review-handoff', 'package'):
        command = modes.add_parser(mode)
        for name in ('intake', 'freeze-record', 'label-studio-export', 'output'):
            command.add_argument('--' + name, type=Path, required=True)
        command.add_argument('--labeler-id', type=int, required=True, help='Label Studio account ID of the frozen annotator.')
        if mode != 'prepare-review':
            command.add_argument('--review-dir', type=Path, required=True)
        if mode == 'review-handoff':
            command.add_argument('--first-label-studio-export', type=Path, required=True,
                                 help='Original Label Studio export saved immediately after initial annotation.')
        if mode == 'package':
            command.add_argument('--source-audit', type=Path, required=True)
    try:
        result = run(parser.parse_args())
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f'V1 annotation return failed: {exc}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
