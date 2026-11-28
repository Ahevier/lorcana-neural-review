#!/usr/bin/env python3
"""Focused helper contracts plus native-smoke CNR validation, no inference."""
from collections import Counter
import argparse,json,os,re,sys
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,atomic,sha

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,300,category='preparation')
    try:
        job.check();os.chdir(R/'jobs')
        job.run([sys.executable,'-m','unittest','-q','test_aggregate_expert','test_fit_expert'],'helper-tests')
        found=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'helper-tests.log').read_text(errors='replace'));assert found and int(found[-1][0])==14
        import aggregate_expert as A
        decoder=A.parser_module();native=R/'outputs/smoke-001';summary=A.load(native/'summary.json');games={g['game']:g for g in A.rows(native/'games-00.jsonl')};counts=Counter();seen=set()
        for f in summary['record_files']:
            path=A.checked(f)
            for raw in A.cnr_payloads(path):
                r=decoder.decode_record(raw);key=(r['game'],r['ply']);assert key not in seen;seen.add(key);counts[A.validate_record(raw,r,games[r['game']])]+=1
        assert len(seen)==194 and counts=={'searched':160,'forced_single':31,'proof':3}
        inputs=[Path(A.__file__),R/'jobs/fit_expert.py',A.PARSER,native/'run.json',native/'summary.json',native/'games-00.jsonl',native/'obs-00.cnr']
        job.check();atomic(a.out/'result.json',dict(complete=True,passed=True,tests=14,actual_smoke_records_validated=len(seen),actual_smoke_kinds=dict(counts),source_files=[dict(path=str(p),sha256=sha(p))for p in inputs],model_execution=False,new_games=0,training_updates=0,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
