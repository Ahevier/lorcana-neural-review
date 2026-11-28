#!/usr/bin/env python3
"""Queue the complete predeclared finite development set after a valid R4 fit."""
from pathlib import Path
import importlib.util,json,subprocess,sys,time
from prepare_learning_command import R,R1,R3,L,ENC,sha,load

def atomic(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,indent=2,sort_keys=True)+'\n')

def main():
    spec=importlib.util.spec_from_file_location('r4_validation',R/'jobs/fit_validation.py')
    V=importlib.util.module_from_spec(spec);spec.loader.exec_module(V)
    fit_path=R/'outputs/fit-001/result.json';fw=R/'outputs/fit-001-check'
    cases=R1/'inputs/development-cases.jsonl'
    manifest=load(str(cases)+'.manifest.json')
    V.assert_gate_unopened(R)
    checked=V.read_fit(fit_path,fw,cases,manifest,ENC,R,R/'jobs/select_games_candidate.py',R/'SELECTION.md')
    fit=checked['fit']
    assert fit['optimizer_steps']==1024
    assert [x['step'] for x in fit['admissible_snapshots']]==[32,64,128,256,512,1024]
    fitwrap=load(fw/'result.json');fitcmd=load(fitwrap['command'])
    pins=dict(fitcmd['input_hashes'])
    for p in [fit_path,fw/'result.json',Path(fitwrap['command']),Path(__file__),R/'prepared-requests/r4-007-bounded-value-head-fit/request.json']:
        pins[str(p.resolve())]=sha(p)
    models=[('parent',Path(checked['initial']['net_file']),None)]
    for a in fit['admissible_snapshots']:
        p=Path(a['path']);h=load(p)
        pins[str(p.resolve())]=sha(p);pins[str(p.with_name(h['bin']).resolve())]=sha(p.with_name(h['bin']))
        models.append(('step{:04}'.format(a['step']),p,a['step']))
    queued=[]
    number=8
    for tag,net,step in models:
        if step is not None:
            name='r4-{:03}-probe-{}'.format(number,tag);number+=1
            native=R/'outputs'/('probe-'+tag+'-00');wrapper=R/'outputs'/('probe-'+tag+'-00-check')
            subprocess.run([sys.executable,str(R/'jobs/prepare_learning_command.py'),'probe','--id',name,'--net',str(net),'--fit-result',str(fit_path),'--native-out',str(native),'--wrapper-out',str(wrapper)],check=True,stdout=subprocess.DEVNULL)
            bundle=R/'prepared-requests'/name;cp=bundle/'command.json';rp=bundle/'request.json'
            c=load(cp);c['input_hashes'].update(pins);c['input_hashes']=dict(sorted(c['input_hashes'].items()));atomic(cp,c)
            req=load(rp);req['source_manifest']=str(R/'inputs/runtime-source-manifest.json');req['immutable_paths']=sorted(set(req['immutable_paths'])|set(c['input_hashes']))
            atomic(rp,req)
            prep=load(bundle/'PREPARED.json');prep.update(request_sha256=sha(rp),command_sha256=sha(cp),source_manifest=req['source_manifest']);atomic(bundle/'PREPARED.json',prep)
            subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',str(rp)],check=True)
            queued.append(dict(id=name,kind='probe',step=step,output=str(wrapper)))
        name='r4-{:03}-development-{}'.format(number,tag);number+=1
        bundle=R/'prepared-requests'/name;bundle.mkdir(parents=True,exist_ok=False)
        out=R/'outputs'/('development-'+tag)
        assert not out.exists()
        req={'id':name,'kind':'evaluation','argv':[sys.executable,str(R/'jobs/development_eval.py'),'eval','--candidate',str(net),'--fit-result',str(fit_path),'--out',str(out)],'cwd':str(R/'jobs'),'timeout_seconds':1800,'immutable_paths':sorted(pins),'source_manifest':str(R/'inputs/runtime-source-manifest.json'),'deck_mutations':False,'deck_search':False,'promote':False,'automatic_long_run':False}
        rp=bundle/'request.json';atomic(rp,req)
        atomic(bundle/'PREPARED.json',dict(prepared=True,launched=False,request=str(rp),request_sha256=sha(rp),kind='fixed-development-games',games=384,clusters=96,step=step,net=str(net),deck_mutations=False,promotion=False))
        subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',str(rp)],check=True)
        queued.append(dict(id=name,kind='development-games',step=step,output=str(out)))
    atomic(R/'inputs/development-job-plan.json',dict(format='lorcana-value-head-development-job-plan/1',complete=True,queued=queued,models=7,games=2688,candidate_probe_sets=6,reused_self_controls=2,deck_mutations=False,promotion=False))
    status=load(R/'status.json');status.update(observed_epoch=time.time(),stage='fixed-development-comparisons',fit_status='complete; all finite archives queued for unchanged selection protocol',training_updates=fit['optimizer_steps'],weights_updated=fit['optimizer_steps'],models_planned=7,development_games_planned=2688,candidate_probes_planned=6,accepted_checkpoint='G8',deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    atomic(R/'status.json',status)
    print(json.dumps(dict(queued=len(queued),models=7,games=2688,candidate_probes=6,fit_updates=fit['optimizer_steps'],freeze_and_policy_parity=True)))

if __name__=='__main__':main()
