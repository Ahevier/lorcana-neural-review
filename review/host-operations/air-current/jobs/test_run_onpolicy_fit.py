"""Synthetic fit-supervisor checks, prepared for execution on the Air only."""
import copy
import unittest
import run_onpolicy_fit as F


def result(exported=True):
    snapshots=[]
    for step in (64,128):
        ok=step==64
        snapshots.append({'step':step,'admissible':ok,'gain_over_g8_raw':.1,
            'validation':{'protected_anchor':{'records':100,'row_max_agreement':1. if ok else .98,'kl_from_frozen_g8':.001},
                          'correction':{'records':20,'row_max_agreement':.3 if exported else .2,
                                        'g8_raw_baseline_agreement':.2,'gain_over_g8_raw':.1 if exported else 0.}}})
    selected=copy.deepcopy(snapshots[0]) if exported else None
    if selected:selected['gain_over_g8_raw']=.1
    return {'format':'lorcana-onpolicy-preserved-actor-fit/1','complete':True,'exported':exported,'promotion':False,
            'frozen_value_head_unchanged':True,'split_rule':F.SPLIT_RULE,
            'recipe':{'seed':F.SEED,'threads':2,'steps_maximum':2048,'batch':128,'learning_rate':.0001,
                      'checkpoints':[64,128,256,512,1024,2048],
                      'protected_validation_rule':{'minimum_tie_aware_g8_row_max_agreement':.99,
                          'maximum_mean_kl_from_g8':.005,'stop_at_first_breach':True},
                      'sampling':'uniform over ALL training-state records with replacement; no correction oversampling'},
            'snapshots':snapshots,'selected_snapshot':selected,'checkpoint':{'step':64} if exported else None,
            'stop_reason':'first_preservation_breach'}


class FitSupervisorTests(unittest.TestCase):
    def test_no_candidate_is_a_truthful_completed_result(self):
        self.assertIsNone(F.validate_recipe(result(False)))

    def test_prior_good_candidate_can_survive_a_later_breach(self):
        self.assertEqual(F.validate_recipe(result(True))['step'],64)

    def test_recipe_cannot_change_sampling_budget_or_split(self):
        for field,value in [('steps_maximum',4096),('threads',4),('batch',512),('seed',1),
                            ('sampling','oversample corrections')]:
            r=result();r['recipe'][field]=value
            with self.assertRaises(ValueError):F.validate_recipe(r)
        r=result();r['split_rule']='game % 5'
        with self.assertRaises(ValueError):F.validate_recipe(r)

    def test_independent_teacher_confirmation_requires_ordinary_95_lower_bound(self):
        s={'format':'lorcana-G8-depth-teacher-confirmation/1','valid':True,'games':1152,'clusters':288,
           'cluster_sizes':[4],'score':.56,'lower':.501,'promotion_lower':.52,'qualifies_for_collection':True,
           'previous_diagnostic_games':384,'previous_diagnostic_not_pooled':True}
        F.validate_teacher(s)
        for field,value in [('lower',.49),('score',.519),('games',384),('clusters',96),('valid',False),
                            ('qualifies_for_collection',False),('previous_diagnostic_not_pooled',False)]:
            wrong=dict(s);wrong[field]=value
            with self.assertRaises(ValueError):F.validate_teacher(wrong)

    def test_native_versus_aggregate_formats_stay_distinct(self):
        run={'format':'lorcana-cardnet-onpolicy-teacher-data-aggregate/1','training_data':True,'policy_updates':0,
             'deck_mutations':False,'deck_search':False,'verify':True,'games':288,
             'checkpoint':{'same':1},'behavior':{'same':2},'teacher':{'same':3}}
        summary={'format':'lorcana-cardnet-onpolicy-teacher-summary-aggregate/1','valid':True,
                 **{k:288 for k in ('games','expected_games','completed','verified_games')},
                 **{k:0 for k in ('errors','unfinished','missing_games','verify_failed')},
                 'checkpoint':run['checkpoint'],'behavior':run['behavior'],'teacher':run['teacher']}
        F.validate_counts(run,summary,288,aggregate=True)
        with self.assertRaises(ValueError):F.validate_counts(run,summary,288,aggregate=False)
        summary['verified_games']=287
        with self.assertRaises(ValueError):F.validate_counts(run,summary,288,aggregate=True)

    def test_no_export_with_an_eligible_candidate_is_inconsistent(self):
        r=result(True);r['exported']=False;r['selected_snapshot']=None;r['checkpoint']=None
        with self.assertRaisesRegex(ValueError,'eligible snapshot was not exported'):
            F.validate_recipe(r)


if __name__=='__main__':unittest.main()
