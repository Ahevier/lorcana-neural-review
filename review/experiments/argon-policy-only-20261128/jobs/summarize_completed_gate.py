#!/usr/bin/env python3
"""Summarize existing, fully scored games only; no engine/model execution."""
from pathlib import Path
from collections import defaultdict
import importlib.util,json,hashlib
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128';C=L/'planner/runs/air-learning-chain-20261127/service'
def load(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.file_digest(Path(p).open('rb'),'sha256').hexdigest()
def artifact(p):return dict(path=str(p),sha256=sha(p))
scorepath=R/'analysis/gate-score.json';score=load(scorepath);assert score['complete'] is True and score['valid'] is True and score['games']==4032 and score['deal_clusters']==1008
outer=load(C/'jobs/r7-gate-score-v2/execution.json');assert outer['outcome']=='complete' and outer['returncode']==0 and outer.get('finished_epoch') is not None
source={x['path']:x['sha256'] for x in score['source_files']};tasks={}
for line in (R/'tasks/gate/all.jsonl').read_text().splitlines():
 t=json.loads(line);assert t['game'] not in tasks;tasks[t['game']]=t
counts=defaultdict(lambda:dict(wins=0,draws=0,losses=0,games=0));ids=set()
def add(name,value):
 r=counts[name];r['wins']+=value==1;r['draws']+=value==.5;r['losses']+=value==0;r['games']+=1
for i in range(12):
 folder=R/'outputs'/('gate-%02d'%i)
 for p in (folder/'native').glob('eval-*.jsonl'):
  assert source.get(str(p))==sha(p),'changed already scored games'
  for line in p.open():
   row=json.loads(line);assert row['game'] not in ids;ids.add(row['game']);value=.5 if row['status']=='draw' else float(row['winner_side']=='a');task=tasks[row['task_game']]
   add('all',value);add('color:'+task['deal']['ink_pairs'][row['a_seat']],value);add('first' if row['a_seat']==row['starting_player'] else 'second',value)
assert len(ids)==4032 and counts['all']['games']==4032
for item in counts.values():item['score']=(item['wins']+.5*item['draws'])/item['games']
assert abs(counts['all']['score']-score['score'])<1e-12
by_color={k[6:]:v for k,v in counts.items() if k.startswith('color:')};assert len(by_color)==12 and all(x['games']==336 for x in by_color.values())
report=dict(format='lorcana-r7-completed-gate-breakdown/1',complete=True,valid=True,source_score=artifact(scorepath),outcome=counts['all'],first=counts['first'],second=counts['second'],by_color=by_color,scope='Candidate-relative score against G8 on fixed source decks; not intrinsic color strength; reporting only.',new_games=0,training=False,promotion=False)
for p,v in [(R/'analysis/gate-breakdown.json',report)]:
 assert not p.exists();p.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
s=importlib.util.spec_from_file_location('r7_completed_actual_budget',R/'jobs/resource_budget.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B);budget=B.resource_snapshot();p=R/'analysis/resource-after-gate.json';assert not p.exists();p.write_text(json.dumps(budget,indent=2,sort_keys=True)+chr(10))
print(json.dumps(dict(score_sha256=sha(scorepath),score={k:score.get(k) for k in ['complete','valid','phase','games','deal_clusters','score','lower95','upper95','one_sided95_lower','passed','errors','unfinished','missing','replay_failures','knowledge_failures','critic_mode','runtime_sha256','selection_sha256']},candidate=score['candidate'],baseline=score['baseline'],knowledge_validation=score['knowledge_validation'],outcomes=report,budget={k:budget[k] for k in ['remaining_global_seconds','remaining_category_seconds','active_jobs']}),indent=2))
