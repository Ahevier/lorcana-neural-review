"""Synthetic checks prepared for Air execution; no builds, games or fitting."""
import copy
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import run_onpolicy_gate as G


def snapshot(step,gain=.1,protected=1.,kl=.001):
    return {'step':step,'admissible':protected>=.99 and kl<=.005,
            'validation':{'protected_anchor':{'records':400,'row_max_agreement':protected,'kl_from_frozen_g8':kl},
                          'correction':{'records':100,'row_max_agreement':.2+gain,
                                        'g8_raw_baseline_agreement':.2,'gain_over_g8_raw':gain}}}


def report():
    snaps=[snapshot(step,.1) for step in G.CHECKPOINTS]
    selected=dict(copy.deepcopy(snaps[0]),gain_over_g8_raw=.1)
    return {'format':'lorcana-onpolicy-preserved-actor-fit/1','complete':True,'exported':True,
            'promotion':False,'frozen_value_head_unchanged':True,'snapshots':snaps,
            'selected_snapshot':selected,'checkpoint':{'step':64},'stop_reason':'maximum_steps'}


class FitSelectionTests(unittest.TestCase):
    def test_earliest_best_admissible_snapshot(self):
        self.assertEqual(G.validate_fit_report(report())['step'],64)
        r=report();r['selected_snapshot']=dict(copy.deepcopy(r['snapshots'][1]),gain_over_g8_raw=.1)
        r['checkpoint']['step']=128
        with self.assertRaisesRegex(ValueError,'earliest highest-agreement'):
            G.validate_fit_report(r)

    def test_prior_candidate_survives_a_later_protection_breach(self):
        r=report();r['snapshots']=[snapshot(64,.1),snapshot(128,.4,.985)]
        r['stop_reason']='first_preservation_breach'
        self.assertEqual(G.validate_fit_report(r)['step'],64)

    def test_no_export_without_positive_improved_protected_snapshot(self):
        for field,value in [('exported',False),('frozen_value_head_unchanged',False),('complete',False)]:
            r=report();r[field]=value
            with self.assertRaises(ValueError):G.validate_fit_report(r)
        r=report();r['snapshots']=[snapshot(s,0) for s in G.CHECKPOINTS]
        with self.assertRaisesRegex(ValueError,'no improved admissible'):G.validate_fit_report(r)

    def test_stops_at_first_breach_and_has_no_extra_checkpoints(self):
        r=report();r['snapshots'][1]=snapshot(128,.2,1.,.006)
        with self.assertRaisesRegex(ValueError,'stop at first protection breach'):G.validate_fit_report(r)
        r=report();r['snapshots'][1]['step']=192
        with self.assertRaisesRegex(ValueError,'fixed schedule'):G.validate_fit_report(r)

    def test_flags_cannot_override_actual_retention_metrics(self):
        r=report();r['snapshots'][0]['validation']['protected_anchor']['row_max_agreement']=.98
        with self.assertRaisesRegex(ValueError,'protection flag disagrees'):G.validate_fit_report(r)

    def test_empty_or_changed_development_cohort_refused(self):
        r=report();r['snapshots'][0]['validation']['correction']['records']=0
        with self.assertRaisesRegex(ValueError,'empty development'):G.validate_fit_report(r)
        r=report();r['snapshots'][2]['validation']['correction']['records']=99
        with self.assertRaisesRegex(ValueError,'cohort changed'):G.validate_fit_report(r)

    def test_fitter_selected_gain_must_match_metrics(self):
        r=report();r['selected_snapshot']['gain_over_g8_raw']=.4
        with self.assertRaisesRegex(ValueError,'selected-snapshot gain differs'):G.validate_fit_report(r)

    def test_frozen_value_array_comparison_uses_actual_float_bits(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            def model(name,values):
                blob=struct.pack('<4f',*values);binary=root/(name+'.bin');binary.write_bytes(blob)
                header=root/(name+'.json');header.write_text(json.dumps({'bin':binary.name,
                    'bin_sha256':hashlib.sha256(blob).hexdigest(),'arrays':{'wv':[1,2],'bv':[3,1]}}))
                return header
            base=model('base',[1.,2.,3.,4.]);actor=model('actor',[9.,2.,3.,4.])
            self.assertEqual(G.value_head_bytes(base),G.value_head_bytes(actor))
            changed=model('changed',[9.,2.,3.,-0.])
            self.assertNotEqual(G.value_head_bytes(base),G.value_head_bytes(changed))


class GateTests(unittest.TestCase):
    def test_requires_floor_and_fresh_paired_lower_bound(self):
        s={'valid':True,'games':4032,'clusters':1008,'cluster_sizes':[4],'score':.52,'promotion_lower':.5001}
        self.assertTrue(G.gate_passes(s))
        for field,value in [('score',.5199),('promotion_lower',.5),('games',4031),('valid',False),
                            ('clusters',1007),('cluster_sizes',[2,4]),('score',float('nan'))]:
            bad=dict(s);bad[field]=value;self.assertFalse(G.gate_passes(bad))

    def test_command_has_frozen_critic_openers_and_no_router(self):
        cmd=list(map(str,G.command('/native','/tasks','/newout','/candidate','/G8','/encoder')))
        for flag in ('--a-value-net','--b-value-net','--a-mulligan-net','--b-mulligan-net','--b-net'):
            self.assertEqual(cmd[cmd.index(flag)+1],'/G8')
        self.assertEqual(cmd[cmd.index('--a-net')+1],'/candidate')
        self.assertNotIn('--a-policy-routes',cmd)
        self.assertNotIn('--no-verify',cmd)
        self.assertNotIn('--no-immediate-win-guard',cmd)


if __name__=='__main__':unittest.main()
