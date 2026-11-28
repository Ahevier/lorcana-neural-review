"""Applied grants retain identity, their duration, and already bagged programs."""
from copy import deepcopy
import unittest

from applied_rules import AppliedMixin,compile_applied
from engine import Engine
from rules_catalog import compile_effect


if hasattr(Engine,'start_applied'):
    Adapter=Engine
else:
    class Adapter(AppliedMixin,Engine):
        def _run_program(self,s,operations,owner,source,context,initial_choice=None):
            if operations and operations[0]['op']=='source_bound_apply':
                if self.start_applied(s,operations[0],operations[1:],owner,source,context):
                    return
                return super()._run_program(s,operations[1:],owner,source,context)
            return super()._run_program(s,operations,owner,source,context,initial_choice)
        def vm_choices(self,s):
            return self.applied_choices(s) if s.selection['kind'].startswith('applied_') else super().vm_choices(s)
        def resume_vm(self,s,action):
            if s.selection['kind'].startswith('applied_'):
                q=s.selection;s.selection=None
                return self.resume_applied(s,action,q)
            return super().resume_vm(s,action)
        def _remember_departure(self,s,b):
            super()._remember_departure(s,b)
            self.end_source_durations(s,b.uid,b.card.instance)


class AppliedChecks(unittest.TestCase):
    def setUp(self):
        definitions={}
        for key,kind in [('hero','Character'),('other','Character'),('item','Item'),('song','Action'),('action','Action'),('shift','Character'),('location','Location')]:
            definitions[key]={'id':key,'label':key,'type':kind,'cost':2,'strength':2,'willpower':5,'lore':1,
                'base_name':key,'names':[key],'keywords':{},'effects':[],'statics':[],'song':key=='song',
                'classifications':['Song'] if key=='song' else ['Hero'] if key=='hero' else [],
                'colors':['Amber'],'inkable':True,'move_cost':0}
        definitions['shift'].update(base_name='hero',names=['hero'],keywords={'Shift':1},shift_names=['hero'])
        self.e=Adapter({'definitions':definitions,'catalog_sha256':'applied-fixture'})

    def compile(self,text):
        effect=compile_applied({'type':'action','effect':text})
        self.assertIsNotNone(effect,text)
        return effect

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def item_ability(self,text):
        effect=self.compile(text)
        effect.update(trigger='event',listen={'events':['played'],'side':'own','self':True})
        self.e.cards['item']['effects']=[effect]

    def play_item(self,s,target):
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        return self.e.step(s,{'kind':'vm_applied_target','target':target})

    def test_source_bound_restrictions_end_immediately_on_source_departure(self):
        self.item_ability("Choose a character. They can't challenge or quest while this item is in play.")
        s=self.e.scenario(hands=[['item'],[]],boards=[[],['other']],ink=(2,0))
        s=self.play_item(s,1)
        b=s.players[1].board[0]
        self.assertTrue(self.e.restricted(s,b,'quest'))
        self.assertTrue(self.e.restricted(s,b,'challenge'))
        self.e._remove(s,0,s.players[0].board[0],'hand')
        self.assertFalse(self.e.restricted(s,b,'quest'))
        self.assertFalse(self.e.restricted(s,b,'challenge'))
        self.assertFalse(s.timed)

    def test_source_bound_keyword_targets_only_friendly_character(self):
        self.item_ability('Choose a character of yours. While this item is in play, that character gains Evasive.')
        s=self.e.scenario(hands=[['item'],[]],boards=[['hero','location'],['other']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False});s=self.resolve(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_applied_target','target':1}])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[1]))

    def test_location_grant_and_exact_source_instance(self):
        self.item_ability('Choose a location of yours. While this item is in play, that location gains Evasive.')
        s=self.e.scenario(hands=[['item'],[]],boards=[['location','item'],[]],ink=(2,0))
        s=self.play_item(s,1)
        original=s.players[0].board[-1]
        same_name=s.players[0].board[1]
        self.assertNotEqual(original.card.instance,same_name.card.instance)
        self.e._remove(s,0,original,'discard')
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))

    def test_source_covered_then_restored_does_not_reactivate_old_grant(self):
        self.item_ability('Choose a character of yours. While this item is in play, that character gains Evasive.')
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'potato','amount':0,
            'base_filter':{'type':'Item','names':['item']},'temporary':True}])
        s=self.e.scenario(hands=[['item','shift'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.play_item(s,1)
        giver=s.players[0].board[1];original_instance=giver.card.instance
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant')
        s=self.e.step(s,action)
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        giver=s.players[0].board[1]
        self.e.resolve_temporary_return(s,0,giver.uid,{'source_instance':giver.card.instance},{})
        self.assertEqual(giver.card.instance,original_instance)
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        self.assertFalse(s.timed)

    def test_queued_play_trigger_cannot_bind_card_covering_original_source(self):
        self.item_ability('Choose a character of yours. While this item is in play, that character gains Evasive.')
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'potato','amount':0,
            'base_filter':{'type':'Item','names':['item']}}])
        s=self.e.scenario(hands=[['item','shift'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        self.e.perform_variant_shift(s,{'kind':'shift_variant','index':0,'source':2,'mode':0,'exerted':False})
        s=self.resolve(s);s=self.e.step(s,{'kind':'vm_applied_target','target':1})
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        self.assertFalse(s.timed)

    def test_source_removed_before_target_choice_still_chooses_but_adds_no_effect(self):
        self.item_ability("Choose a character. They can't challenge or quest while this item is in play.")
        s=self.e.scenario(hands=[['item'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.e._remove(s,0,s.players[0].board[1],'hand')
        s=self.resolve(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_applied_target','target':1}])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertFalse(self.e.restricted(s,s.players[0].board[0],'quest'))

    def test_quoted_challenge_trigger_and_stat_modifier_share_target_and_duration(self):
        self.e.cards['action']['effects']=[self.compile('Chosen character gets +2 ¤ and gains “Whenever this character challenges another character, draw a card” this turn.')]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[{'card':'other','ready':False}]],decks=[['song'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False});s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),4)
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['song'])
        self.e.expire_timed(s,'end')
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),2)
        self.assertEqual(self.e.abilities(s,s.players[0].board[0]),[])

    def test_group_activated_grant_snapshots_recipients_and_ignores_ward(self):
        self.e.cards['other']['keywords']={'Ward':1}
        grant=self.compile('Your other characters gain “⟳ — Draw a card” this turn.')
        s=self.e.scenario(boards=[['hero','other'],[]],hands=[['shift'],[]],decks=[['song','item'],[]])
        self.e._execute(s,grant,0,1,{})
        self.assertEqual(self.e.abilities(s,s.players[0].board[0]),[])
        self.assertEqual(len(self.e.abilities(s,s.players[0].board[1])),1)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['shift','song'])
        self.e.enter_played(s,0,s.players[0].hand.pop(0))
        self.assertEqual(self.e.abilities(s,s.players[0].board[-1]),[])

    def test_granted_static_permission_can_challenge_ready_character(self):
        grant=self.compile('Your other characters gain “This character can challenge ready characters” this turn.')
        s=self.e.scenario(boards=[['hero','other'],['hero']])
        self.e._execute(s,grant,0,1,{})
        self.assertIn({'kind':'challenge','source':2,'target':3},self.e.legal_actions(s))
        self.assertNotIn({'kind':'challenge','source':1,'target':3},self.e.legal_actions(s))

    def test_two_identical_applied_once_abilities_have_independent_limit_keys(self):
        grant=self.compile('Chosen character gains “Once per turn, when this character quests, gain 1 lore” this turn.')
        s=self.e.scenario(boards=[['hero'],[]])
        for _ in range(2):
            self.e._execute(s,grant,0,None,{'target':1})
        identities=[p['ontology_effect'] for p in self.e.abilities(s,s.players[0].board[0])]
        self.assertEqual(len(set(identities)),2)
        for expected in (2,2):
            self.e._emit(s,'quested',0,s.players[0].board[0])
            self.assertEqual(len(s.bag),2)
            s=self.resolve(s);s=self.resolve(s)
            self.assertEqual(s.players[0].lore,expected)

    def test_applied_once_ability_survives_receiving_target_shift_without_reset(self):
        grant=self.compile('Chosen character gains “Once per turn, when this character quests, gain 1 lore” this turn.')
        s=self.e.scenario(boards=[['hero'],[]],hands=[['shift'],[]],ink=(1,0))
        self.e._execute(s,grant,0,None,{'target':1})
        identity=self.e.abilities(s,s.players[0].board[0])[0]['ontology_effect']
        self.e._emit(s,'quested',0,s.players[0].board[0]);s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(self.e.abilities(s,s.players[0].board[0])[0]['ontology_effect'],identity)
        self.e._emit(s,'quested',0,s.players[0].board[0]);s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_already_bagged_trigger_survives_giver_leave_and_grant_expiration(self):
        grant=self.compile('Chosen character gains “When this character quests, draw a card” this turn.')
        s=self.e.scenario(boards=[['hero','item'],[]],decks=[['song'],[]])
        b,giver=s.players[0].board
        self.e.add_timed(s,0,b,{**grant['operations'][0],'duration':'while_source','source_uid':giver.uid,'source_instance':giver.card.instance})
        self.e._emit(s,'quested',0,b)
        self.e._remove(s,0,giver,'discard')
        self.assertEqual(self.e.abilities(s,b),[])
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['song'])

    def test_applied_ability_does_not_mutate_compiled_definition(self):
        grant=self.compile('Chosen character gains “⟳ — Draw a card” this turn.')
        before=deepcopy(grant)
        s=self.e.scenario(boards=[['hero'],[]])
        self.e._execute(s,grant,0,None,{'target':1})
        self.e.abilities(s,s.players[0].board[0])
        self.assertEqual(grant,before)

    def test_equally_indefinite_source_grants_do_not_erase_each_other(self):
        s=self.e.scenario(boards=[['hero','item','item'],[]])
        target,first,second=s.players[0].board
        for giver in (first,second):
            self.e.add_timed(s,0,target,{'duration':'while_source','source_uid':giver.uid,
                'source_instance':giver.card.instance,'keywords':{'Evasive':1}})
        self.e.settle_keywords(s)
        self.assertEqual(self.e.keywords(s,target)['Evasive'],1)
        self.e._remove(s,0,first,'discard')
        self.assertEqual(self.e.keywords(s,target)['Evasive'],1)
        self.e._remove(s,0,second,'discard')
        self.assertNotIn('Evasive',self.e.keywords(s,target))

    def test_indefinite_aura_does_not_erase_equal_source_bound_grant(self):
        self.e.cards['other']['statics']=[{'static':'continuous','scope':'friendly','type':'Character',
            'keywords':{'Evasive':1},'changes':{}}]
        s=self.e.scenario(boards=[['hero','item','other'],[]])
        target,giver,aura=s.players[0].board
        self.e.add_timed(s,0,target,{'duration':'while_source','source_uid':giver.uid,
            'source_instance':giver.card.instance,'keywords':{'Evasive':1}})
        self.e.settle_keywords(s)
        self.e._remove(s,0,aura,'discard')
        self.assertIn('Evasive',self.e.keywords(s,target))
        self.e._remove(s,0,giver,'discard')
        self.assertNotIn('Evasive',self.e.keywords(s,target))

    def test_unknown_quoted_clause_or_unparsed_tail_rejects_whole_effect(self):
        for text in ['Chosen character gains “Destroy the moon” this turn.',
                     'Chosen character gets +2 ¤ and gains “Draw a card” this turn.',
                     'Chosen character gains “⟳ — Draw a card” this turn. Destroy the moon.',
                     'Choose a character. While this item is in play, that character gains Evasive and steals lunch.']:
            self.assertIsNone(compile_applied({'type':'action','effect':text}),text)



class DuringStaticChecks(unittest.TestCase):
    """Rule 8.1.2 with 6.1.13.1 and 6.1.13.3 (engine-rs RULES-CHECK B34), real catalog cards.

    A static that applies "during your turn" has a duration (6.1.13.1; 6.4.1 sets statics that
    specify a duration apart from those lasting as long as their card is in play), so a grant
    "until the start of your next turn" is the longer one and applies (8.1.2)."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def settle(self,s):
        while s.selection or s.bag or s.pending:
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip') and a.get('accept') is not False))
        return s

    def end_turn(self,s):
        return self.settle(self.e.step(s,{'kind':'end'}))

    def test_during_your_turn_static_does_not_end_a_longer_grant(self):
        """Robin Hood - Unrivaled Archer ("During your turn, this character gains Evasive") and
        Stand Out ("… gains Evasive until the start of your next turn"): Robin keeps Evasive on
        the opponent's turn, so a character without Evasive can't challenge him."""
        e=self.e
        robin=self.by['Robin Hood - Unrivaled Archer']
        big=self.by['Abigail Callaghan - Seasoned Test Pilot']
        s=e.scenario(hands=[[self.by['Stand Out']],[]],boards=[[{'card':robin,'dry':True,'ready':False}],[big]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(3,0))
        r=s.players[0].board[0]
        self.assertIn('Evasive',e.keywords(s,r),'GOOD SHOT on its own turn')
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(e.step(s,{'kind':'resolve_action','target':r.uid}))
        s=self.end_turn(s)
        self.assertEqual(s.active,1)
        r=s.players[0].board[0]
        self.assertIn('Evasive',e.keywords(s,r),"Stand Out's Evasive lasts through the opponent's turn")
        self.assertNotIn({'kind':'challenge','source':2,'target':r.uid},e.legal_actions(s))
        s=self.end_turn(s)
        r=s.players[0].board[0]
        self.assertIn('Evasive',e.keywords(s,r))
        s=self.settle(e.step(s,{'kind':'quest','source':r.uid}))
        s=self.end_turn(s)
        r=s.players[0].board[0]
        self.assertNotIn('Evasive',e.keywords(s,r),'Stand Out ended at the start of the next turn')
        self.assertIn({'kind':'challenge','source':2,'target':r.uid},e.legal_actions(s))


if __name__=='__main__':
    unittest.main()
