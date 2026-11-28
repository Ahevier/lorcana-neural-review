#!/usr/bin/env python3
"""Record a review package's byte hashes; never touches model weights or runs."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    target=ROOT/'review/package-manifest.json'
    provenance=ROOT/'review/source-provenance.json'
    original=json.loads(provenance.read_text())
    differences=[]
    for entry in original['base_files']+original['additional_files']:
        p=ROOT/entry['path']
        if not p.is_file():raise ValueError('Snapshot source was removed: '+entry['path'])
        current=sha(p)
        if current!=entry['sha256']:
            differences.append({'path':entry['path'],'original_sha256':entry['sha256'],'packaged_sha256':current})
    original['packaging_differences']=differences
    provenance.write_text(json.dumps(original,indent=2)+'\n')
    files=[]
    for p in sorted(ROOT.rglob('*')):
        relative=p.relative_to(ROOT)
        if not p.is_file() or p==target or relative.parts[0] in {'.git','target','runs'} or '__pycache__' in relative.parts:
            continue
        files.append({'path':str(relative),'bytes':p.stat().st_size,'sha256':sha(p)})
    target.write_text(json.dumps({'format':'lorcana-review-package-manifest/1','files':files},indent=2)+'\n')
    print(json.dumps({'files':len(files),'bytes':sum(x['bytes']for x in files),'packaging_differences':differences}))

if __name__=='__main__':main()
