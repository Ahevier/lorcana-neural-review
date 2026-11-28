#!/usr/bin/env python3
"""Read-only task coverage and historical-manifest range checks; no games."""
from collections import Counter,defaultdict
import hashlib,itertools,json
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-expert-selfplay-20261128'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    path=R/'tasks/production/all.jsonl';manifest=path.with_name('manifest.json');m=json.loads(manifest.read_text());tasks=[json.loads(s)for s in path.read_text().splitlines()if s.strip()]
    assert len(tasks)==768 and m['sha256']==sha(path)
    expected={(p,s)for p in range(98230000000,98230000384)for s in (0,1)};assert {(t['pair'],t['start'])for t in tasks}==expected
    assert len({t['game']for t in tasks})==768 and all(t['game']==2*t['pair']+t['start'] and t['deal']['role']=='training'for t in tasks)
    colors=Counter(x for t in tasks for x in t['deal']['ink_pairs']);assert len(colors)==12 and set(colors.values())=={128}
    held={'Amber/Sapphire','Amethyst/Emerald','Ruby/Steel'};assert not held.intersection(colors)
    once=[t for t in tasks if t['start']==0];nonmirror=Counter(tuple(sorted(t['deal']['ink_pairs']))for t in once if len(set(t['deal']['ink_pairs']))==2)
    assert sum(nonmirror.values())==336 and len(nonmirror)==66 and set(nonmirror)==set(itertools.combinations(sorted(colors),2)) and sum(len(set(t['deal']['ink_pairs']))==1 for t in once)==48
    names=sorted((L/'planner/runs').rglob('manifest.json'));checked=[];malformed=[];overlap=[]
    for p in names:
        if p.resolve()==manifest.resolve():continue
        try:v=json.loads(p.read_text())
        except (ValueError,OSError)as e:malformed.append(dict(path=str(p),reason=str(e)));continue
        span=v.get('seed_range')if isinstance(v,dict)else None
        if isinstance(span,list)and len(span)==2 and all(type(x)is int for x in span):
            item=dict(path=str(p),sha256=sha(p),seed_range=span);checked.append(item)
            if max(span[0],98230000000)<=min(span[1],98230000383):overlap.append(item)
    report=dict(complete=not malformed and not overlap,manifest_files_examined=len(names)-1,declared_seed_ranges_checked=len(checked),historical_ranges=checked,overlaps=overlap,unreadable_manifests=malformed,production_tasks=dict(path=str(path),sha256=sha(path)),production_manifest=dict(path=str(manifest),sha256=sha(manifest)),tasks=768,deals=384,nonmirror_deals=336,mirror_deals=48,nonmirror_matchups=66,player_game_appearances=dict(sorted(colors.items())),scope='all historical manifest.json files under planner/runs with explicit integer seed_range; no prior game positions or outcomes read',games_run=0)
    out=R/'inputs/production-overlap-check.json';assert not out.exists();out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');assert report['complete'],report
    print(json.dumps({k:v for k,v in report.items()if k!='historical_ranges'},indent=2))

if __name__=='__main__':main()
