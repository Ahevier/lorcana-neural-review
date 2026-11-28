#!/usr/bin/env python3
"""Freeze the complete prospective 768 expert tasks; never launch games."""
from collections import Counter
import hashlib,importlib.util,itertools,json,random,subprocess
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-expert-selfplay-20261128'
PFILE=L/'planner/runs/argon-repair-20261128/jobs/prepare_fixed_tasks.py'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);assert not p.exists();p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')

def main():
    spec=importlib.util.spec_from_file_location('fixed_deals',PFILE);P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
    bank=L/'planner/runs/meta-learning-repair-20261127/data/bank-train.json';groups=P.read_bank(bank);pairs=sorted(groups)
    ring=pairs.copy();rounds=[]
    for _ in range(11):
        rounds.append([(ring[i],ring[-i-1])for i in range(6)])
        ring=[ring[0],ring[-1],*ring[1:-1]]
    schedule=[p for _ in range(5)for rnd in rounds for p in rnd]+rounds[0]+[(p,p)for _ in range(4)for p in pairs]
    assert len(schedule)==384
    nonmirror=Counter(tuple(sorted(p))for p in schedule if p[0]!=p[1]);assert set(nonmirror)==set(itertools.combinations(pairs,2)) and sorted(nonmirror.values())==[5]*60+[6]*6
    appearances=Counter(x for pair in schedule for x in pair);assert set(appearances.values())=={64}
    bank_entries={pair:sorted([d for family in groups[pair].values()for d in family],key=lambda d:(d['name'],d['family'],d['cards']))for pair in pairs}
    rng=random.Random('argon-expert-selfplay:train-001');tasks=[]
    for i,(pa,pb) in enumerate(schedule):
        da,db=rng.choice(bank_entries[pa]),rng.choice(bank_entries[pb]);cards=[da['cards'],db['cards']];seed=98230000000+i;shuffled=[x.copy()for x in cards];er=P.EngineRng(P.mix64(2*seed))
        for d in shuffled:er.shuffle(d)
        for start in (0,1):
            tasks.append(dict(format='lorcana-rust-selfplay-tasks/1',pair=seed,game=2*seed+start,seed=seed,start=start,opening='mulligan',decks=cards,deck_kinds=[f"fixed-meta:{pa}:{da['name']}",f"fixed-meta:{pb}:{db['name']}"],setup=dict(decks_top_first=[x[7:]for x in shuffled],hands=[x[:7]for x in shuffled],starting=start,rng_seed=P.mix64(2*seed+1)),deal=dict(index=i,role='training',decks=[da['name'],db['name']],ink_pairs=[pa,pb],families=[da['family'],db['family']]),made_by='argon-expert-selfplay-20261128; fixed prospective circle schedule; unchanged supplied source lists'))
    path=R/'tasks/production/all.jsonl';path.parent.mkdir(parents=True,exist_ok=True);assert not path.exists();path.write_text(''.join(json.dumps(t,ensure_ascii=False,separators=(',',':'))+'\n'for t in tasks))
    manifest=dict(format='lorcana-expert-selfplay-fixed-tasks/1',role='training',file=str(path),sha256=sha(path),deals=384,tasks=768,selfplay_games=768,seed_range=[98230000000,98230000383],sample_seed='argon-expert-selfplay:train-001',ink_pairs=pairs,nonmirror_deals=336,mirror_deals=48,unordered_nonmirror_matchups=66,deck_seat_appearances=dict(sorted(appearances.items())),player_game_appearances={p:2*n for p,n in sorted(appearances.items())},source_bank=dict(path=str(bank),sha256=sha(bank)),generator=dict(path=str(Path(__file__).resolve()),sha256=sha(__file__)),source_deal_generator=dict(path=str(PFILE),sha256=sha(PFILE)),deck_mutations=False,deck_search=False,training_started=False,collection_started=False,shards=24,games_per_shard=32,shard_assignment='original task ordinal modulo24',all768_required_before_fit=True)
    write(path.with_name('manifest.json'),manifest)
    # Inspect every existing historical task manifest carrying an explicit seed
    # interval. No previous game position or outcome is read.
    names=subprocess.run(['rg','--files','--hidden','-g','manifest.json',str(L/'planner/runs')],capture_output=True,text=True,check=True).stdout.splitlines()
    checked=[];malformed=[];overlap=[]
    for name in sorted(names):
        p=Path(name)
        if p.resolve()==path.with_name('manifest.json').resolve():continue
        try:v=json.loads(p.read_text())
        except (ValueError,OSError)as e:malformed.append(dict(path=str(p),reason=str(e)));continue
        span=v.get('seed_range')if isinstance(v,dict)else None
        if isinstance(span,list)and len(span)==2 and all(type(x)is int for x in span):
            item=dict(path=str(p),sha256=sha(p),seed_range=span);checked.append(item)
            if max(span[0],98230000000)<=min(span[1],98230000383):overlap.append(item)
    report=dict(complete=not malformed and not overlap,manifest_files_examined=len(names)-1,declared_seed_ranges_checked=len(checked),historical_ranges=checked,overlaps=overlap,unreadable_manifests=malformed,production_tasks=dict(path=str(path),sha256=sha(path)),production_manifest=dict(path=str(path.with_name('manifest.json')),sha256=sha(path.with_name('manifest.json'))),scope='all discoverable historical manifest.json files under planner/runs with explicit integer seed_range; no game positions/outcomes read',games_run=0)
    write(R/'inputs/production-overlap-check.json',report)
    if malformed or overlap:raise RuntimeError('historical manifest/seed overlap needs root review')
    print(json.dumps(dict(manifest=manifest,historical_manifest_files=report['manifest_files_examined'],declared_seed_ranges_checked=len(checked),overlaps=0),indent=2,sort_keys=True))

if __name__=='__main__':main()
