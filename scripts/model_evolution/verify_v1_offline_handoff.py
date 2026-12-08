#!/usr/bin/env python3
"""Verify A's private V1 offline handoff ZIP and optionally extract it safely.

Read-only by default. No network, GPU, model inference, or locked-test access.
This validates integrity and a subset of source metadata, NOT attribution truth.
"""
import argparse
import hashlib
import json
import re
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_ZIP_BYTES = 128 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 256 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024
SHA_LINE = re.compile(r"([a-f0-9]{64})  ([^\r\n]+)")


class HandoffError(ValueError):
    pass


def require(cond, message):
    if not cond:
        raise HandoffError(message)


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def valid_member_path(name):
    p = PurePosixPath(name)
    return bool(name and not p.is_absolute() and p.as_posix() == name
                and all(part not in ("", ".", "..") for part in name.split("/"))
                and not name.endswith("/") and "\\" not in name and ":" not in name)


def verify(zip_path, receipt_path):
    require(zip_path.is_file() and receipt_path.is_file(), 'missing ZIP or receipt')
    require(zip_path.stat().st_size <= MAX_ZIP_BYTES, 'ZIP exceeds limit')
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    require(receipt.get('archive') == zip_path.name, 'receipt archive name mismatch')
    require(receipt.get('bytes') == zip_path.stat().st_size, 'receipt archive byte mismatch')
    require(sha_bytes(zip_path.read_bytes()) == receipt.get('sha256'), 'receipt archive SHA mismatch')
    with zipfile.ZipFile(zip_path) as z:
        infos = z.infolist()
        names = [i.filename for i in infos]
        require(len(names) == len(set(names)), 'duplicate ZIP member paths')
        require(all(valid_member_path(n) for n in names), 'unsafe ZIP member path')
        require(all(not stat.S_ISLNK((i.external_attr >> 16) & 0o177777) for i in infos),
                'ZIP symlinks not permitted')
        require(sum(i.file_size for i in infos) <= MAX_TOTAL_UNCOMPRESSED,
                'uncompressed ZIP too large')
        require(all(i.file_size <= MAX_FILE_BYTES for i in infos), 'ZIP member too large')
        require('SHA256SUMS.txt' in names, 'missing member SHA manifest')
        hashes = {}
        for line in z.read('SHA256SUMS.txt').decode('utf-8').splitlines():
            m = SHA_LINE.fullmatch(line)
            require(m is not None, 'malformed SHA256SUMS line')
            filename = m.group(2)
            require(filename not in hashes, 'duplicate hash path')
            hashes[filename] = m.group(1)
        require(set(hashes) == set(names) - {'SHA256SUMS.txt'},
                'SHA256SUMS does not enumerate precisely all members')
        for name, expected in hashes.items():
            require(sha_bytes(z.read(name)) == expected, f'member SHA mismatch: {name}')
        mandatory = {'pool.jsonl', 'feedback_scores.json', 'blocked_groups.json',
                     'attribution_and_provenance.json', 'review.json'}
        require(mandatory <= set(names), 'mandatory file missing')
        pool = [json.loads(line) for line in z.read('pool.jsonl').decode('utf-8').splitlines()
                if line.strip()]
        feedback = json.loads(z.read('feedback_scores.json'))
        blocked = json.loads(z.read('blocked_groups.json'))
        provenance = json.loads(z.read('attribution_and_provenance.json'))
        review = json.loads(z.read('review.json'))
        require(type(blocked) is list and len(blocked) == len(set(blocked)),
                'blocked groups invalid')
        require(type(pool) is list and len(pool) > 0 and type(provenance) is list,
                'invalid pool/provenance')
        group_ids = [r['group_id'] for r in pool]
        sample_ids = [r['sample_id'] for r in pool]
        require(len(group_ids) == len(set(group_ids)), 'one image per independent group required')
        require(len(sample_ids) == len(set(sample_ids)), 'duplicate sample ID')
        require(not set(group_ids).intersection(blocked), 'blocked group present')
        require(all(r.get('split') == 'pool' for r in pool), 'non-pool split in handoff')
        require(type(feedback) is dict and set(feedback) == set(sample_ids),
                'feedback keys mismatch')
        require(all(type(v) in (float, int) and v == 0 for v in feedback.values()),
                'offline feedback score is not uniformly zero')
        prov_by_id = {r['sample_id']: r for r in provenance}
        require(len(provenance) == len(pool) and set(prov_by_id) == set(sample_ids),
                'provenance count/IDs mismatch')
        for row in pool:
            require(row['image_path'] in hashes and row['image_path'].startswith('images/'),
                    'pool image missing from ZIP')
            p = prov_by_id[row['sample_id']]
            require(p['image_path'] == row['image_path'] and p['group_id'] == row['group_id'],
                    'provenance image/group mismatch')
            require(p['asset_sha256'] == hashes[row['image_path']],
                    'provenance image SHA mismatch')
            require(all(p.get(k) for k in ('license', 'author', 'source_url', 'license_url')),
                    'provenance attribution fields missing')
        require(len(pool) == receipt.get('eligible_groups') == review.get('eligible_groups')
                == review.get('images'), 'count mismatch')
        require(receipt.get('scope') == review.get('scope'), 'scope mismatch')
        require(receipt.get('formal_pool_frozen') is False
                and review.get('formal_pool_frozen') is False,
                'unexpected formal pool state; examine separately')
        require(review.get('formal_budget_approved') is False,
                'unexpected budget status; examine separately')
        require(review['pool_sha256'] == hashes['pool.jsonl'], 'pool SHA mismatch in review')
        require(review['blocked_groups_sha256'] == hashes['blocked_groups.json'],
                'blocked SHA mismatch in review')
        require(review['feedback_scores_sha256'] == hashes['feedback_scores.json'],
                'feedback SHA mismatch in review')
        return {
            'schema_version': 'b-v1-offline-handoff-preflight-v1',
            'status': 'verified_for_scope_only',
            'archive': zip_path.name,
            'archive_sha256': receipt['sha256'],
            'archive_bytes': receipt['bytes'],
            'scope': receipt['scope'],
            'eligible_images': len(pool),
            'eligible_independent_groups': len(group_ids),
            'verified_member_files': len(hashes),
            'excluded_v0_groups_declared': len(blocked),
            'blocked_group_intersection': 0,
            'offline_zero_feedback': True,
            'provenance_metadata_complete': True,
            'formal_pool_frozen': False,
            'formal_budget_approved': False,
            'locked_test_object_reads': 0,
            'limits': ['V0 de-dup distances and license claims are supplied by A, not independently rechecked here',
                       'No GPU feature extraction, real annotation, or model retraining performed',
                       'Upload to B Cloud Studio is separate from receipt in ChatGPT'],
        }


def safe_extract(zip_path, dest):
    require(not dest.exists(), 'extract destination exists: refusing to overwrite')
    dest.mkdir(parents=True, exist_ok=False)
    try:
        with zipfile.ZipFile(zip_path) as z:
            for info in z.infolist():
                target = dest.joinpath(*PurePosixPath(info.filename).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, target.open('xb') as out:
                    shutil.copyfileobj(src, out, length=1024 * 1024)
        return dest
    except Exception:
        shutil.rmtree(dest)
        raise


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--archive', type=Path, required=True)
    ap.add_argument('--receipt', type=Path, required=True)
    ap.add_argument('--extract-dir', type=Path)
    args = ap.parse_args()
    result = verify(args.archive, args.receipt)
    if args.extract_dir:
        require(result['scope'] == 'smoke_only',
                'only smoke-only archive may be auto-extracted by this tool')
        safe_extract(args.archive, args.extract_dir)
        result['extracted_to'] = str(args.extract_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print('B V1 HANDOFF PREFLIGHT: PASS')


if __name__ == '__main__':
    main()