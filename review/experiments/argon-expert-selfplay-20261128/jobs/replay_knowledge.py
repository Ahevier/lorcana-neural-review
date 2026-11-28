"""Validate a hash-bound saved-game knowledge audit; never runs/replays games.

The caller also validates the complete R5 source/core binding through
fit_validation.runtime_core_binding. This helper binds its declared auditor and
frozen game runtime to exact saved inputs, per-game audit coverage and the same
supervised process group that produced those games.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-expert-selfplay-20261128'
AUDIT_BIN=R/'bin/chain_eval_knowledge'
BINDING=R/'inputs/core-runtime-binding.json'
ZERO_FIELDS=('knowledge_failures','games_with_knowledge_failures','replay_failures','missing','extra','duplicates','errors')


def require(ok, why):
    if not ok:raise ValueError(why)


def sha(p):
    with Path(p).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def load(p):return json.loads(Path(p).read_text())


def artifact(path):
    path=Path(path)
    require(path.is_absolute() and path.is_file() and not path.is_symlink(),'missing/symbolic audit evidence: '+str(path))
    return {'path':str(path.resolve()),'sha256':sha(path)}


def checked(item):
    require(isinstance(item,dict) and item.get('path') and item.get('sha256'),'audit artifact identity missing')
    current=artifact(item['path']);require(current==item,'audit source evidence changed: '+str(item.get('path')))
    return Path(current['path'])


def validate_knowledge_audit(audit_dir,task_path,native_dir,expected_games):
    audit_dir,task_path,native_dir=map(lambda p:Path(p).resolve(),(audit_dir,task_path,native_dir))
    require(type(expected_games)is int and expected_games>0,'positive exact audit game budget required')
    report_path=audit_dir/'result.json';result=load(report_path)
    require(result.get('format')=='lorcana-eval-knowledge-audit/1'
        and result.get('complete') is True and result.get('valid') is True and result.get('finished') is True
        and all(type(result.get(k))is int and result[k]==expected_games for k in ('expected_games','games','verified_games'))
        and all(type(result.get(k))is int and result[k]==0 for k in ZERO_FIELDS),
        'incomplete or nonzero-failure replay-knowledge audit')
    require(all(result.get(k) is False for k in ('model_loading','search','training','deck_mutations','promotion')),
            'knowledge artifact is not a replay-only audit')
    require(Path(result.get('evaluation_directory','')).resolve()==native_dir
        and result.get('tasks')==artifact(task_path),'audit task/native directory identity differs')
    source=[task_path,native_dir/'run.json',native_dir/'summary.json',native_dir/'EVAL_ONLY',*sorted(native_dir.glob('eval-*.jsonl'))]
    require(len(source)>4 and len(set(source))==len(source),'audit saved-game source set incomplete/duplicated')
    expected_sources={str(p):sha(p) for p in source}
    supplied=result.get('source_files')
    require(isinstance(supplied,list) and len(supplied)==len(expected_sources)
        and len({x.get('path') for x in supplied})==len(supplied)
        and {x.get('path'):x.get('sha256') for x in supplied}==expected_sources,
        'audit does not bind the exact complete saved-game source files')
    for item in supplied:checked(item)
    binding=load(BINDING)
    require(binding.get('format')=='lorcana-expert-core-runtime-binding/1'
        and binding.get('complete') is True and binding.get('valid') is True,'reviewed R5 source/core binding unavailable')
    base_path=checked(binding['base_binding']);base=load(base_path);game_runtime=base['game_runtime']
    require(checked({'path':game_runtime['path'],'sha256':game_runtime['sha256']}).name=='eval_games',
        'frozen evaluated binary identity differs')
    auditor=binding['auditor'];binary=checked(auditor['executable'])
    require(binary==AUDIT_BIN.resolve() and result.get('auditor_binary')==auditor['executable']
        and result.get('auditor_engine')==auditor['engine'],'actual auditor binary/engine differs from reviewed binding')
    native_run=load(native_dir/'run.json')
    require(result.get('evaluated_engine')==native_run.get('engine')==game_runtime['engine'],
            'actual saved-game engine differs from frozen runtime')
    audit_inputs=[BINDING,base_path,binary,Path(game_runtime['path'])]
    for name in ('source_manifest','build_result','control'):audit_inputs.append(checked(auditor[name]))
    command=list(map(str,[binary,'--tasks',task_path,'--eval-dir',native_dir,'--out',audit_dir]))
    require(result.get('command')==command,'auditor command differs from fixed replay-only invocation')
    provenance_path=audit_dir.parent/'knowledge-command.json';provenance=load(provenance_path)
    games_command_path=native_dir.parent/'games-command.json';games_command=load(games_command_path)
    require(provenance.get('argv')==command and provenance.get('native_inherits_supervisor_group') is True
        and provenance.get('process_group')==provenance.get('wrapper_pid')
        and provenance.get('service_id') and provenance.get('job_id')
        and all(provenance.get(k)==games_command.get(k) for k in ('process_group','wrapper_pid','service_id','job_id')),
        'auditor did not run in the same supervised group as its saved games')
    task_rows=[json.loads(s) for s in task_path.read_text().splitlines() if s.strip()]
    expected={(t['game'],seat) for t in task_rows for seat in (0,1)}
    require(len(expected)==expected_games,'audit task coverage differs from expected exact budget')
    game_rows={}
    for path in sorted(native_dir.glob('eval-*.jsonl')):
        for line,text in enumerate(path.read_text().splitlines(),1):
            if not text.strip():continue
            row=json.loads(text);key=(row.get('task_game'),row.get('a_seat'))
            require(key in expected and key not in game_rows and row.get('game')==2*key[0]+key[1],
                    'saved evaluation game coverage is duplicated/unknown')
            game_rows[key]=(path,line,row)
    require(set(game_rows)==expected,'saved evaluation rows are missing expected games')
    rows=result.get('rows');require(isinstance(rows,list) and len(rows)==expected_games,'per-game audit evidence missing')
    seen=set()
    for row in rows:
        key=(row.get('task_game'),row.get('a_seat'))
        require(key in expected and key not in seen,'duplicate/unknown per-game knowledge audit')
        seen.add(key);path,line,saved=game_rows[key]
        require(row.get('valid') is True and row.get('game')==saved['game']
            and row.get('final_checked') is True
            and all(type(row.get(k))is int and row[k]==0 for k in ('final_know_errors','knowledge_failures','replay_failures'))
            and row.get('failing_states')==[] and row.get('replay_error') is None
            and row.get('state_checks')==saved.get('plies',-1)+1
            and row.get('source_file')==str(path) and row.get('source_line')==line,
            'per-game initial/each-ply/final knowledge or source coverage failed')
    evidence=[artifact(p) for p in sorted(set(source+audit_inputs+[report_path,provenance_path,games_command_path,Path(__file__).resolve()]))]
    return {'knowledge_validation':{'complete':True,'knowledge_failures':0,'replay_failures':0,
                                   'audits':[artifact(report_path)]},
            'auditor_runtime':{'binary':auditor['executable'],'engine':auditor['engine']},
            'evaluated_runtime':{'binary':{'path':game_runtime['path'],'sha256':game_runtime['sha256']},'engine':game_runtime['engine']},
            'evidence':evidence,'input_paths':[x['path'] for x in evidence]}
