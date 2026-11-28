"""Contextual 'other' references from official 6.1.2/6.1.6 and card text.

These are rules-derived interpretations, not card-specific FAQ assertions.
The tests distinguish original challenge victims and damaged Shift sources.
"""
import unittest

import test_resolution
from engine import IllegalAction
from rules_catalog import compile_catalog,compile_effect
from target_rules import compile_target_rule


MULAN='During your turn, whenever this character deals damage to another character in a challenge, deal the same amount of damage to up to 2 other chosen characters.'
WASABI="During your turn, whenever this character deals damage to another character in a challenge, deal damage equal to this character's ¤ to another chosen character."
MORGANA='When you play this character, you may choose an opposing character and move 1 damage from each other character to them.'


class OtherReferentChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.cards['hero']['willpower']=20
        self.e.cards['other']['willpower']=20
        self.e.cards['shift']['willpower']=20

    def ability(self,text,card='hero'):
        result=compile_effect({'type':'triggered','effect':text})
        self.assertIsNotNone(result)
        self.e.cards[card]['effects']=[result]
        return result

    def resolve_bag(self,s,**choice):
        return self.e.step(s,{'kind':'resolve','index':0,**({} if choice.get('skip') else {'target':None}),**choice})

    def mulan(self):
        self.ability(MULAN)
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False},'other']])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual(len(s.bag),1)
        return self.resolve_bag(s)

    def test_mulan_excludes_source_and_surviving_original_victim(self):
        s=self.mulan()
        self.assertEqual([a['target'] for a in self.e.legal_actions(s) if 'target' in a],[2,4])
        for uid in [1,3]:
            with self.assertRaises(IllegalAction):
                self.e.step(s,{'kind':'vm_damage_choose','target':uid})
        s=self.e.step(s,{'kind':'vm_damage_choose','target':4})
        s=self.e.step(s,{'kind':'vm_damage_finish'})
        self.assertEqual([b.damage for b in s.players[1].board],[2,2])

    def test_mulan_up_to_zero_remains_a_legal_choice(self):
        s=self.mulan()
        self.assertIn({'kind':'vm_damage_finish'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_damage_finish'})
        self.assertEqual([b.damage for b in s.players[1].board],[2,0])

    def test_mulan_selects_both_extra_targets_before_placing_damage(self):
        s=self.mulan()
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual(self.e.find(s,2)[1].damage,0)
        self.assertEqual(self.e.find(s,4)[1].damage,0)
        s=self.e.step(s,{'kind':'vm_damage_choose','target':4})
        self.assertEqual(self.e.find(s,2)[1].damage,2)
        self.assertEqual(self.e.find(s,4)[1].damage,2)

    def test_mulan_uses_damage_dealt_even_when_original_victim_takes_zero(self):
        # 1.9.5: her damage reduced to 0 by Resist +3 is still dealt, so TRIPLE SHOT triggers; the
        # amount she dealt is the total after Resist (4.6.6.1-4.6.6.2, 1.9.4.3, 8.8.1): 0.
        self.ability(MULAN)
        self.e.cards['other']['keywords']={'Resist':3}
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual(self.e.find(s,3)[1].damage,0)
        s=self.resolve_bag(s)
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual(self.e.find(s,2)[1].damage,0)
        self.assertEqual([r['amount'] for r in s.history if r['event']=='damage_dealt' and r.get('origin')=='challenge' and r['uid']==3],[0])

    def test_challenge_victim_john_does_not_force_an_ineligible_repeat_target(self):
        self.ability(MULAN)
        self.e.cards['other']['statics']=[compile_target_rule({'type':'static','effect':'Opponents must choose this character for actions and abilities if able.'})]
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        s=self.resolve_bag(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_finish'},{'kind':'vm_damage_choose','target':2}])

    def test_original_victim_stays_excluded_after_second_base_uid_is_merged(self):
        self.ability(MULAN)
        s=self.e.scenario(boards=[['hero','shift'],['other',{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':4})
        # Fixture for a previously resolved two-base merge: the second base's
        # physical card is under the surviving logical character, and references
        # to either former base follow that character (variant tests cover play).
        survivor,victim=s.players[1].board
        survivor.under.append({'card':victim.card,'faceup':True})
        s.players[1].board.remove(victim)
        s.uid_aliases[victim.uid]=survivor.uid
        s=self.resolve_bag(s)
        self.assertNotIn({'kind':'vm_damage_choose','target':3},self.e.legal_actions(s))
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_finish'},{'kind':'vm_damage_choose','target':2}])

    def test_mulan_cannot_choose_opposing_ward_as_extra_target(self):
        self.ability(MULAN)
        self.e.cards['other']['keywords']={'Ward':1}
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False},'other']])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        s=self.resolve_bag(s)
        self.assertEqual([a.get('target') for a in self.e.legal_actions(s)],[None,2])

    def test_wasabi_requires_one_extra_target_and_cannot_repeat_original_victim(self):
        self.ability(WASABI)
        self.e.cards['hero']['strength']=4
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        s=self.resolve_bag(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_choose','target':2}])
        with self.assertRaises(IllegalAction):
            self.e.step(s,{'kind':'vm_damage_finish'})
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual(self.e.find(s,2)[1].damage,4)

    def test_wasabi_uses_live_strength_at_resolution(self):
        self.ability(WASABI)
        self.e.cards['hero']['strength']=4
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.e.find(s,1)[1].modifiers['strength']=3
        s=self.resolve_bag(s)
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual(self.e.find(s,2)[1].damage,7)

    def test_wasabi_uses_last_known_strength_if_source_was_banished(self):
        self.ability(WASABI)
        self.e.cards['hero'].update(strength=4,willpower=5)
        self.e.cards['other']['strength']=8
        s=self.e.scenario(boards=[['hero','shift'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertIsNone(self.e.find(s,1)[1])
        s=self.resolve_bag(s)
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual(self.e.find(s,2)[1].damage,4)

    def test_wasabi_with_no_other_eligible_target_resolves_without_repeating_victim(self):
        self.ability(WASABI)
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.resolve_bag(s)
        self.assertIsNone(s.selection)
        self.assertEqual(self.e.find(s,2)[1].damage,2)
        self.assertEqual(s.bag,[])

    def shifted_morgana(self,recipient_rule=None):
        self.ability(MORGANA,'shift')
        self.e.cards['shift']['willpower']=6
        if recipient_rule:
            self.e.cards['other']['statics']=[recipient_rule]
        s=self.e.scenario(boards=[[{'card':'hero','damage':3},{'card':'other','damage':2}],
                                  [{'card':'other','damage':4},{'card':'hero','damage':1}]],
                          hands=[['shift'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        return s

    def test_shift_damaged_morgana_contributes_and_recipient_does_not_donate(self):
        s=self.shifted_morgana()
        s=self.resolve_bag(s)
        s=self.e.step(s,{'kind':'vm_damage_move_target','target':3})
        self.assertEqual([b.damage for p in s.players for b in p.board],[2,1,7,0])
        incoming=[r for r in s.history if r['event']=='damage' and r['uid']==3]
        self.assertEqual([r['amount'] for r in incoming],[3])
        self.assertFalse(any(r['event']=='damage_dealt' for r in s.history))

    def test_morgana_may_decline_without_removing_damage(self):
        s=self.shifted_morgana()
        s=self.resolve_bag(s,skip=True)
        self.assertEqual([b.damage for p in s.players for b in p.board],[3,2,4,1])

    def test_morgana_unchosen_ward_donors_and_items_are_distinguished(self):
        self.ability(MORGANA)
        self.e.cards['hero']['cost']=0
        self.e.cards['shift']['keywords']={'Ward':1}
        self.e.cards['item'].update(type='Location',move_cost=0)
        s=self.e.scenario(boards=[[{'card':'item','damage':2}],
                                  [{'card':'other','damage':1},{'card':'shift','damage':2}]],hands=[['hero'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve_bag(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_move_target','target':2}])
        s=self.e.step(s,{'kind':'vm_damage_move_target','target':2})
        self.assertEqual(self.e.find(s,1)[1].damage,2)
        self.assertEqual(self.e.find(s,2)[1].damage,2)
        self.assertEqual(self.e.find(s,3)[1].damage,1)

    def test_morgana_aggregates_all_donors_before_first_would_take_prevention(self):
        rule=compile_effect({'type':'triggered','effect':"During each opponent's turn, the first time this character would take damage, she takes no damage instead."})
        s=self.shifted_morgana(rule)
        s=self.resolve_bag(s)
        s=self.e.step(s,{'kind':'vm_damage_move_target','target':3})
        self.assertEqual([b.damage for p in s.players for b in p.board],[2,1,4,0])
        self.assertEqual(len([k for k in s.resolved_counts if k.startswith('prevent_damage:')]),1)
        self.assertFalse(any(r['event']=='damage' and r['uid']==3 for r in s.history))

    def test_complete_catalog_admits_all_three_reviewed_cards(self):
        definitions=compile_catalog()['definitions']
        for cid in ['card:805','card:3390','card:2510']:
            self.assertIn(cid,definitions)


if __name__=='__main__':
    unittest.main()
