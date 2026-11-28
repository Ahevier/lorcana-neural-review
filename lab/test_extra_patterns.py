"""Behavioral checks for exact additional grammar, based on pinned official rules."""
from copy import deepcopy
import unittest

from extra_patterns import compile_extra
import test_resolution


class ExtraPatternChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def compile(self,text,kind='action',**fields):
        effect=compile_extra({'type':kind,'effect':text,**fields})
        self.assertIsNotNone(effect,text)
        return effect

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def action(self,text):
        self.e.cards['action']['effects']=[self.compile(text)]

    def play(self,s):
        return self.e.step(s,{'kind':'play','index':0,'exerted':False})

    def test_6_4_each_opposing_modifier_affects_ward_but_not_own(self):
        self.action('Each opposing character gets -2 ¤ this turn.')
        self.e.cards['other']['keywords']={'Ward':1}
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],['other']],ink=(2,0))
        s=self.resolve(self.play(s))
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),2)
        self.assertEqual(self.e.stat(s.players[1].board[0],'strength',s),0)

    def test_8_16_next_turn_obligation_is_inactive_now_and_expires(self):
        self.action("Chosen opposing character can't challenge and must quest during their next turn if able.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['other']],decks=[['hero']*3,['item']*3],ink=(2,0))
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':1})
        self.assertNotIn('Adventurous',self.e.keywords(s,s.players[1].board[0]))
        s=self.e.step(s,{'kind':'end'})
        self.assertIn('Adventurous',self.e.keywords(s,s.players[1].board[0]))
        self.assertNotIn({'kind':'end'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.e.step(s,{'kind':'end'})
        self.assertNotIn('Adventurous',self.e.keywords(s,s.players[1].board[0]))

    def test_6_1_3_up_to_group_can_choose_zero_without_suppressing_draw(self):
        self.action("Up to 2 chosen characters can't quest until the start of your next turn.")
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        s=self.e.step(s,{'kind':'vm_choose_finish'})
        self.assertEqual(s.timed,[])
        self.assertIn({'kind':'quest','source':1},self.e.legal_actions(s))

    def test_6_4_applied_group_tracks_keyword_at_resolution_only(self):
        self.action('Your characters with Evasive get +1 ◊ this turn.')
        self.e.cards['hero']['keywords']={'Evasive':1}
        s=self.e.scenario(hands=[['action','hero'],[]],boards=[['hero','other'],[]],ink=(4,0))
        s=self.resolve(self.play(s))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual([self.e.stat(b,'lore',s) for b in s.players[0].board],[2,1,1])

    def test_6_4_permission_and_keyword_granted_to_same_existing_group(self):
        self.action('Your Floodborn characters gain Resist +2 and can challenge ready characters this turn.')
        self.e.cards['hero']['classifications']=['Floodborn']
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],['other']],ink=(2,0))
        s=self.resolve(self.play(s))
        b=s.players[0].board[0]
        self.assertEqual(self.e.keywords(s,b)['Resist'],2)
        self.assertIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))

    def test_6_4_discard_count_threshold_updates_continuously(self):
        self.e.cards['hero']['statics']=[self.compile('While you have 10 or more cards in your discard, this character gets +2 ◊.','static')]
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item']*10,[]])
        self.assertEqual(self.e.stat(s.players[0].board[0],'lore',s),1)
        s.players[0].discard=s.players[0].deck; s.players[0].deck=[]
        self.assertEqual(self.e.stat(s.players[0].board[0],'lore',s),3)

    def test_6_4_unique_item_name_count_does_not_count_duplicate_copies(self):
        self.e.cards['hero']['statics']=[self.compile('For each item with a different name you have in play, this character gets +1 ◊.','static')]
        s=self.e.scenario(boards=[['hero','item','item'],[]])
        self.assertEqual(self.e.stat(s.players[0].board[0],'lore',s),2)

    def test_6_4_sole_resident_receives_location_bonus(self):
        self.e.cards['item'].update(type='Location',move_cost=0,statics=[self.compile('While you have only 1 character here, they get +2 ⛉ and +1 ◊.','static')])
        s=self.e.scenario(boards=[[{'card':'hero','location':2},'item','other'],[]])
        self.assertEqual(self.e.stat(s.players[0].board[0],'willpower',s),7)
        self.assertEqual(self.e.stat(s.players[0].board[1],'willpower',s),5)
        s.players[0].board[2].location=2
        self.assertEqual(self.e.stat(s.players[0].board[0],'willpower',s),5)

    def test_6_1_8_exerted_count_discount_counts_both_boards(self):
        self.e.cards['hero']['statics']=[self.compile('For each exerted character in play, you pay 1 ⬡ less to play this character.','static')]
        s=self.e.scenario(hands=[['hero'],[]],boards=[[{'card':'other','ready':False}],[{'card':'other','ready':False}]])
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),0)

    def test_6_2_alternative_triggers_queue_one_effect_per_matching_event(self):
        self.e.cards['hero']['effects']=[self.compile('Whenever this character quests or challenges, draw a card for each card under them.','triggered')]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False}]}],[]],decks=[['other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['other'])

    def test_6_2_secondary_history_condition_checks_at_resolution(self):
        self.e.cards['hero']['effects']=[self.compile('Whenever this character quests, if you played a character this turn, draw a card.','triggered')]
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,0)

    def test_6_7_all_healing_has_no_partial_choice(self):
        self.action('Remove all damage from chosen character.')
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','damage':3}],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':1,'amount':3}])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[0].board[0].damage,0)

    def test_6_7_group_healing_selects_each_actual_amount(self):
        self.action('Remove up to 2 damage from each of your characters.')
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','damage':2},{'card':'other','damage':2}],[]],ink=(2,0))
        s=self.resolve(self.play(s))
        self.assertEqual(s.selection['kind'],'heal_amount')
        actions=self.e.legal_actions(s)
        s=self.e.step(s,next(a for a in actions if a.get('amount')==0))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('amount')==1))
        self.assertEqual([b.damage for b in s.players[0].board],[2,1])

    def test_6_7_damage_quantity_uses_board_count(self):
        self.action('Deal damage to chosen character equal to the number of characters you have in play.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','hero'],['other']],ink=(2,0))
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':3})
        self.assertEqual(s.players[1].board[0].damage,2)

    def test_unknown_tail_never_becomes_a_successful_partial_parse(self):
        self.assertIsNone(compile_extra({'type':'action','effect':"Chosen character can't challenge this turn. Destroy the moon."}))
        self.assertIsNone(compile_extra({'type':'static','effect':'While you have 10 or more cards in your discard, this character phases out.'}))


if __name__=='__main__':
    unittest.main()
