"""Synthetic, no private data: exercise V1 handoff integrity and rejection paths."""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'model_evolution'))
from verify_v1_offline_handoff import HandoffError, safe_extract, verify


def sha(b):
    return hashlib.sha256(b).hexdigest()


def make_files(scope='smoke_only'):
    photos = [b'img0', b'img1']
    rows = [dict(sample_id=f'id{i}', group_id=f'gid{i}',
                 image_path=f'images/a{i}.jpg', split='pool') for i in range(2)]
    prov = [dict(**r, license='CC0', author='Author', source_url='https://example.org',
                 license_url='https://example.org/license', asset_sha256=sha(photos[i]))
            for i,r in enumerate(rows)]
    files = {f'images/a{i}.jpg': data for i,data in enumerate(photos)}
    files['pool.jsonl'] = ('\n'.join(json.dumps(x) for x in rows)+'\n').encode()
    files['feedback_scores.json'] = json.dumps({'id0':0, 'id1':0}).encode()
    files['blocked_groups.json'] = json.dumps(['old']).encode()
    files['attribution_and_provenance.json'] = json.dumps(prov).encode()
    files['review.json'] = json.dumps({
        'scope':scope, 'formal_pool_frozen':False, 'formal_budget_approved':False,
        'eligible_groups':2, 'images':2,
        'pool_sha256':sha(files['pool.jsonl']),
        'blocked_groups_sha256':sha(files['blocked_groups.json']),
        'feedback_scores_sha256':sha(files['feedback_scores.json']),
    }).encode()
    files['README.txt'] = b'demo'
    return files


def bundle(tmp_path, files=None, scope='smoke_only'):
    if files is None:
        files=make_files(scope)
    archive=tmp_path/'test.zip'
    sums='\n'.join(f'{sha(data)}  {name}' for name,data in files.items())+'\n'
    with zipfile.ZipFile(archive, 'w') as z:
        for name,data in files.items(): z.writestr(name,data)
        z.writestr('SHA256SUMS.txt',sums)
    receipt=tmp_path/'receipt.json'
    receipt.write_text(json.dumps({'archive':'test.zip','scope':scope,
          'sha256':sha(archive.read_bytes()),'bytes':archive.stat().st_size,
          'eligible_groups':2,'formal_pool_frozen':False}))
    return archive,receipt


def test_valid_verified_and_extracted(tmp_path):
    z,r=bundle(tmp_path)
    result=verify(z,r)
    assert result['eligible_images']==2
    assert result['verified_member_files']==len(make_files())
    assert result['formal_pool_frozen'] is False
    dest=tmp_path/'out'
    safe_extract(z,dest)
    assert (dest/'pool.jsonl').exists()
    with pytest.raises(HandoffError,match='exists'):
        safe_extract(z,dest)


def test_receipt_hash_tampering_rejected(tmp_path):
    z,r=bundle(tmp_path)
    data=json.loads(r.read_text())
    data['sha256']='0'*64
    r.write_text(json.dumps(data))
    with pytest.raises(HandoffError,match='SHA'):
        verify(z,r)


def test_nonzero_offline_feedback_rejected(tmp_path):
    files=make_files()
    files['feedback_scores.json']=json.dumps({'id0':0,'id1':1}).encode()
    review=json.loads(files['review.json'])
    review['feedback_scores_sha256']=sha(files['feedback_scores.json'])
    files['review.json']=json.dumps(review).encode()
    z,r=bundle(tmp_path,files)
    with pytest.raises(HandoffError,match='zero'):
        verify(z,r)


def test_cross_arm_group_duplicate_rejected(tmp_path):
    files=make_files()
    rows=[json.loads(x) for x in files['pool.jsonl'].decode().splitlines()]
    rows[1]['group_id']=rows[0]['group_id']
    prov=json.loads(files['attribution_and_provenance.json'])
    prov[1]['group_id']=prov[0]['group_id']
    files['pool.jsonl']=('\n'.join(json.dumps(x) for x in rows)+'\n').encode()
    files['attribution_and_provenance.json']=json.dumps(prov).encode()
    review=json.loads(files['review.json']); review['pool_sha256']=sha(files['pool.jsonl'])
    files['review.json']=json.dumps(review).encode()
    z,r=bundle(tmp_path,files)
    with pytest.raises(HandoffError,match='group'):
        verify(z,r)


def test_zip_path_traversal_rejected(tmp_path):
    files=make_files()
    files['../pwned.txt']=b'bad'
    z,r=bundle(tmp_path,files)
    with pytest.raises(HandoffError,match='unsafe'):
        verify(z,r)


def test_formal_pool_claim_disagrees_rejected(tmp_path):
    files=make_files()
    review=json.loads(files['review.json'])
    review['formal_pool_frozen']=True
    files['review.json']=json.dumps(review).encode()
    z,r=bundle(tmp_path,files)
    with pytest.raises(HandoffError,match='formal pool'):
        verify(z,r)


def test_member_hash_mismatch_rejected(tmp_path):
    z,r=bundle(tmp_path)
    # Corrupt the ZIP payload while preserving the receipt/outer SHA.
    with zipfile.ZipFile(z) as f:
        original={n:f.read(n) for n in f.namelist()}
    original['images/a0.jpg']=b'corrupt'
    with zipfile.ZipFile(z,'w') as f:
        for name,data in original.items():f.writestr(name,data)
    receipt=json.loads(r.read_text());receipt['sha256']=sha(z.read_bytes());receipt['bytes']=z.stat().st_size
    r.write_text(json.dumps(receipt))
    with pytest.raises(HandoffError,match='member SHA'):
        verify(z,r)