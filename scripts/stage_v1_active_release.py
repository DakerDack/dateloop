"""Build a private V1 Active dataset draft from a frozen V0 and reviewed additions."""

import argparse
import json
import math
import re
import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from PIL import Image

if __package__:
    from .generate_platform_ids import DATASET_ID_RE, ulid_suffix
    from .refresh_ocr_review import active_detection, unique_index
    from .score_annotation_efficiency_trial import timestamp
    from .stage_dataset_publication import LOCK_FIELDS, canonical_json, digest, schema_validators, validate
    from .verify_v1_active_release_inputs import add_inputs, bare_hash, read_bound_json, require, verified_additions, verify_parent
    from .v1_region_geometry import V1Region
else:
    from generate_platform_ids import DATASET_ID_RE, ulid_suffix
    from refresh_ocr_review import active_detection, unique_index
    from score_annotation_efficiency_trial import timestamp
    from stage_dataset_publication import LOCK_FIELDS, canonical_json, digest, schema_validators, validate
    from verify_v1_active_release_inputs import add_inputs, bare_hash, read_bound_json, require, verified_additions, verify_parent
    from v1_region_geometry import V1Region


def reviewed_submission(task, row, labeler_id):
    annotation = active_detection(task, row['review_id'])
    operator = annotation['completed_by']
    if isinstance(operator, dict):
        operator = operator['id']
    box = row['box_review']
    result_hash = digest(canonical_json(annotation['result']))
    require(task['data']['trial_id'] == row['review_id'] and task['id'] == row['label_studio_task_id']
            and annotation['id'] == row['label_studio_annotation_id'] and operator == labeler_id
            and not task.get('predictions') and annotation.get('parent_prediction') is None
            and box['review_status'] == 'accepted' and str(annotation['id']) == box['annotation_id']
            and bare_hash(result_hash) == bare_hash(box['result_sha256']),
            'Active annotation does not match the independently reviewed manual submission.')
    timestamp(annotation)
    return annotation


def annotation_document(row, annotation, size, ids, label_config_version, normalize_rule_version):
    regions = unique_index(annotation['result'], lambda region: region['id'])
    crops = unique_index(row['ocr_paths'], lambda crop: crop['region_id'])
    require(crops.keys() == regions.keys(), 'Reviewed OCR must match the annotated regions.')
    width, height = size
    boxes, ocr = [], []
    for index, (region_id, crop) in enumerate(crops.items()):
        region = regions[region_id]
        require(region['type'] == 'rectanglelabels' and region['value']['rectanglelabels'] == ['date_region']
                and (region['original_width'], region['original_height']) == size, 'Invalid source date region.')
        geometry = V1Region(region, size)
        xywh = crop['box_yolo']
        require(len(xywh) == 4 and all(math.isclose(a, b, rel_tol=0, abs_tol=1e-12)
                                       for a, b in zip(xywh, geometry.yolo_box))
                and crop['crop_bounds'] == geometry.crop_geometry, 'Reviewed detection or OCR geometry differs.')
        cx, cy, w, h = xywh
        x1, y1, x2, y2 = (cx - w / 2) * width, (cy - h / 2) * height, (cx + w / 2) * width, (cy + h / 2) * height
        require(-1e-6 <= x1 < x2 <= width + 1e-6 and -1e-6 <= y1 < y2 <= height + 1e-6,
                'Reviewed detection box is outside its image.')
        boxes.append({'x1': max(0.0, x1), 'y1': max(0.0, y1), 'x2': min(float(width), x2),
                      'y2': min(float(height), y2), 'label': 'date_region'})
        ocr.append({'box_index': index, 'raw_text': crop['text'], 'normalize_rule_version': normalize_rule_version})
    content = {'sample_id': ids['sample_id'], 'boxes': boxes, 'ocr': ocr, 'label_config_version': label_config_version}
    return {'schema_version': 'v1', **content, 'annotation_id': ids['annotation_id'], 'annotator_id': ids['annotator_id'],
            'origin': 'manual', 'review_status': 'accepted', 'created_at': annotation['created_at'],
            'annotation_sha256': digest(canonical_json(content))}


def active_ids(row, args):
    source_group = row['group_id']
    require(re.fullmatch(r'commons:[1-9][0-9]{0,54}', source_group), 'Unexpected Commons source group.')
    return {
        'review_id': row['review_id'],
        'candidate_sample_id': row['sample_id'],
        'source_group_id': source_group,
        'group_id': source_group.replace(':', '_', 1),
        'sample_id': 'smp_' + ulid_suffix(args.dataset_id, row['sample_id'], 'sample'),
        'annotation_id': 'ann_' + ulid_suffix(args.dataset_id, row['sample_id'], 'annotation'),
        'annotator_id': args.annotator_id,
        'source': 'public_dataset',
    }


def merge_manifest(parent, additions, version):
    rows = [*parent['rows'], *additions]
    for key in ('sample_id', 'annotation_id'):
        unique_index(rows, lambda row: row[key])
    train_groups = {row['group_id'] for row in additions}
    require(len(train_groups) == len(additions) and all(row['split'] == 'train' for row in additions)
            and not train_groups.intersection(row['group_id'] for row in parent['rows']),
            'New training groups must be unique and separate from the parent.')
    return {**version, 'rows': sorted(rows, key=lambda row: row['sample_id'])}


def store_member(archive, relative, expected, stage, objects):
    data = archive.read(f'active/{relative}')
    require(digest(data) == 'sha256:' + expected, 'Active ZIP changed during staging.')
    target = f'train-additions/{relative}'
    require(target not in objects, 'Duplicate Active object path.')
    write_object(stage, target, data, objects)
    return data


def write_object(stage, name, data, objects):
    path = stage / 'objects' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(data)
    objects[name] = digest(data)


def stage_active(stage, args, archive, sums, active, handoff, version, prefix, validators, objects):
    export = read_bound_json(args.label_studio_export, handoff['label_studio_export_sha256'])
    tasks = unique_index(export, lambda task: task['id'])
    rows, crosswalk = [], []
    for row in active.values():
        ids = active_ids(row, args)
        attribution = row['attribution']
        require(attribution['group_id'] == row['group_id'] and attribution['sample_id'] == row['sample_id']
                and bare_hash(attribution['asset_sha256']) == bare_hash(row['image_sha256']),
                'Active image does not match its source attribution.')
        submission = reviewed_submission(tasks[row['label_studio_task_id']], row, args.labeler_id)
        image_path, label_path = row['image_path'], row['yolo_label_path']
        image = store_member(archive, image_path, sums['active/' + image_path], stage, objects)
        labels = store_member(archive, label_path, sums['active/' + label_path], stage, objects)
        expected_labels = ''.join('0 ' + ' '.join(format(coord, '.12g') for coord in crop['box_yolo']) + '\n'
                                  for crop in row['ocr_paths'])
        require(labels.decode('ascii').splitlines() == expected_labels.splitlines(), 'YOLO labels differ from reviewed geometry.')
        for crop in row['ocr_paths']:
            store_member(archive, crop['path'], sums['active/' + crop['path']], stage, objects)
        with Image.open(BytesIO(image)) as source:
            require(source.getexif().get(274, 1) == 1, 'Unresolved EXIF rotation in Active image.')
            document = annotation_document(row, submission, source.size, ids, version['label_config_version'],
                                           args.normalize_rule_version)
        validate(validators['annotation'], document, 'Active annotation')
        annotation_path = f"annotations/{ids['annotation_id']}.json"
        write_object(stage, annotation_path, canonical_json(document), objects)
        rows.append({**{key: document[key] for key in ('sample_id', 'annotation_id', 'annotation_sha256')},
                     'split': 'train', 'group_id': ids['group_id'], 'image_uri': f'{prefix}/train-additions/{image_path}',
                     'image_sha256': objects[f'train-additions/{image_path}'], 'annotation_uri': f'{prefix}/{annotation_path}'})
        crosswalk.append({**ids, 'label_studio_task_id': row['label_studio_task_id'],
                          'label_studio_annotation_id': row['label_studio_annotation_id'],
                          'reviewed_annotation_sha256': row['annotation_sha256'], 'detection_review': row['box_review'],
                          'ocr_reviews': row['ocr_reviews'], 'attribution': attribution,
                          'image_path': image_path, 'yolo_label_path': label_path,
                          'ocr_crops': [{key: crop[key] for key in ('path', 'sha256', 'region_id', 'crop_bounds')}
                                        for crop in row['ocr_paths']]})
    store_member(archive, 'ocr/train.txt', sums['active/ocr/train.txt'], stage, objects)
    return rows, crosswalk


def build(args):
    require(not args.output.exists(), 'Choose a new output directory.')
    parent, groups, counts = verify_parent(args)
    parent_version = json.loads(args.parent_version.read_bytes())
    validators = schema_validators(args.contracts_dir, require_preannotation_source=False)
    validate(validators['dataset_version'], parent_version, 'Parent DatasetVersion')
    validate(validators['manifest'], parent, 'Parent manifest')
    parent_id = parent['dataset_id']
    require(DATASET_ID_RE.fullmatch(args.dataset_id) and args.dataset_id != parent_id, 'Expected a fresh child dataset ID.')
    require(args.labeler_id > 0 and args.normalize_rule_version.strip(), 'Expected the frozen annotator and normalization rule.')
    match = re.fullmatch(r's3://([A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9_./-]+)/' + parent_id + r'/manifest\.json',
                         parent_version['manifest_uri'])
    require(match and all(p not in ('', '.', '..') for p in match[1].split('/')), 'Unexpected parent dataset URI.')
    prefix = f's3://{match[1]}/{args.dataset_id}'
    version = {'schema_version': 'v1', 'dataset_id': args.dataset_id, 'parent_dataset_id': parent_id,
               'created_at': args.created_at, 'split_policy_version': parent['split_policy_version'],
               'label_config_version': parent['label_config_version']}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with verified_additions(args, parent, groups) as (archive, sums, active, handoff), \
            tempfile.TemporaryDirectory(dir=args.output.parent, prefix='.v1-active-draft-') as temp:
        stage = Path(temp) / 'draft'
        objects = {}
        additions, crosswalk = stage_active(stage, args, archive, sums, active, handoff, version, prefix, validators, objects)
        manifest = merge_manifest(parent, additions, version)
        validate(validators['manifest'], manifest, 'V1 Active manifest')
        write_object(stage, 'manifest.json', canonical_json(manifest), objects)
        locked = [{key: row[key] for key in LOCK_FIELDS} for row in manifest['rows'] if row['split'] == 'locked_test']
        prior_lock = read_bound_json(args.parent_lock_list, args.expected_parent_lock_sha256)
        require(prior_lock['rows'] == locked, 'Parent locked test members, groups or hashes changed.')
        write_object(stage, 'locked_test_list.json', canonical_json({'dataset_id': args.dataset_id, 'rows': locked}), objects)
        composition = parent_version['source_composition'].copy()
        require(sum(composition.values()) == sum(counts.values()), 'Parent source composition does not match its total.')
        composition['public_dataset'] += len(additions)
        candidate = {**version, 'dataset_alias': args.dataset_alias, 'frozen': False, 'created_by': args.created_by,
                     'manifest_uri': prefix + '/manifest.json', 'manifest_sha256': objects['manifest.json'],
                     'counts': {**counts, 'train': counts['train'] + len(additions),
                                'total': sum(counts.values()) + len(additions), 'candidate_pool': 0},
                     'source_composition': composition}
        validate(validators['dataset_version'], candidate, 'V1 Active DatasetVersion draft')
        receipt = {'schema_version': 'dateloop-v1-active-draft-v1', 'status': 'private_draft',
                   'dataset_id': args.dataset_id, 'parent_dataset_id': parent_id,
                   'parent_manifest_sha256': 'sha256:' + bare_hash(args.expected_parent_manifest_sha256),
                   'parent_lock_sha256': 'sha256:' + bare_hash(args.expected_parent_lock_sha256),
                   'active_source_manifest_sha256': 'sha256:' + sums['active/manifest.json'],
                   'label_studio_export_sha256': 'sha256:' + bare_hash(handoff['label_studio_export_sha256']),
                   'parent_rows_inherited': len(parent['rows']), 'active_added_images': len(additions),
                   'active_added_ocr': sum(len(row['ocr_crops']) for row in crosswalk),
                   'proposed_counts': candidate['counts'], 's3_prefix': prefix, 'objects': objects,
                   'locked_sample_objects_read': 0, 'uploaded': False, 'frozen': False}
        for name, document in (('dataset_version_draft.json', candidate), ('private_provenance.json', crosswalk),
                               ('increment_inventory_draft.json', receipt)):
            (stage / name).write_bytes(canonical_json(document))
        stage.rename(args.output)
    return {'status': receipt['status'], 'inherited': receipt['parent_rows_inherited'],
            'images': receipt['active_added_images'], 'ocr': receipt['active_added_ocr'], 'objects': len(objects)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_inputs(parser)
    for option in ('label-studio-export', 'contracts-dir', 'output'):
        parser.add_argument(f'--{option}', required=True, type=Path)
    for option in ('dataset-id', 'dataset-alias', 'created-at', 'created-by', 'annotator-id', 'normalize-rule-version'):
        parser.add_argument(f'--{option}', required=True)
    parser.add_argument('--labeler-id', required=True, type=int, help='The original Label Studio account ID.')
    args = parser.parse_args()
    try:
        print(json.dumps(build(args)))
    except (BadZipFile, OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'V1 Active draft failed: {exc}\n')


if __name__ == '__main__':
    main()
