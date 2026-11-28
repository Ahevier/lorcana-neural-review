"""Live typed auras, Shift-only names, deck permissions and applied rules."""
from copy import deepcopy
import unittest

import test_resolution
from rules_catalog import compile_effect


class StaticExtensionChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def static(self,key,text):
        rule=compile_effect({'type':'static','effect':text})
        self.assertIsNotNone(rule,text)
        self.e.cards[key]['statics']=[rule]

    def action(self,text):
        ability=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(ability,text)
        self.e.cards['action']['effects']=[ability]

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def play(self,s):
        return self.resolve(self.e.step(s,{'kind':'play','index':0,'exerted':False}))

    def test_singer_marker_zero_and_numeric_singing_bonus_are_distinct(self):
        self.action('Chosen character gains Singer and counts as having +2 cost to sing songs this turn.')
        self.e.cards['hero']['cost']=0
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertIn('Singer',self.e.keywords(s,s.players[0].board[0]))
        self.assertEqual(self.e.singing_value(s,s.players[0].board[0]),2)
        self.assertEqual(self.e.cards['hero']['cost'],0)

    def test_applied_singing_bonus_adds_to_existing_singer_and_stacks(self):
        self.e.cards['hero'].update(cost=2,keywords={'Singer':4})
        s=self.e.scenario(boards=[['hero'],[]])
        hero=s.players[0].board[0]
        for _ in range(2):
            self.e.add_timed(s,0,hero,{'keywords':{'Singer':0},'singing_bonus':2})
        self.assertEqual(self.e.singing_value(s,hero),8)
        self.assertEqual(self.e.keywords(s,hero)['Singer'],4)
        self.e.expire_timed(s,'end')
        self.assertEqual(self.e.singing_value(s,hero),4)

    def test_shorter_singer_grant_ceases_but_independent_numeric_bonus_remains(self):
        # Hyperia City notes, Ancestral Guitar FAQ: existing Singer prevents the
        # shorter keyword application, while the +2 singing cost still applies.
        self.static('hero','While you have 2 or more cards in your hand, this character gains Singer 3.')
        s=self.e.scenario(hands=[['item','song'],[]],boards=[['hero'],[]])
        hero=s.players[0].board[0]
        self.e.add_timed(s,0,hero,{'keywords':{'Singer':0},'singing_bonus':2})
        self.e.settle_keywords(s)
        self.assertEqual(self.e.singing_value(s,hero),5)
        self.e._to_discard(s,0,[s.players[0].hand.pop()],'hand')
        self.assertNotIn('Singer',self.e.keywords(s,hero))
        self.assertEqual(self.e.singing_value(s,hero),4)

    def test_ready_villain_permission_keeps_other_challenge_limiters(self):
        self.static('hero','This character can challenge ready Villain characters.')
        self.e.cards['other']['classifications']=['Villain']
        s=self.e.scenario(boards=[['hero'],['other','shift']])
        self.assertIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))
        self.assertNotIn({'kind':'challenge','source':1,'target':3},self.e.legal_actions(s))
        self.e.cards['other']['keywords']={'Evasive':1}
        self.assertNotIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))
        self.e.cards['hero']['keywords']={'Alert':1}
        self.assertIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))

    def test_ready_villain_permission_reads_live_classification(self):
        self.static('hero','This character can challenge ready Villain characters.')
        s=self.e.scenario(boards=[['hero'],['other']])
        self.assertNotIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))
        self.e.add_timed(s,1,s.players[1].board[0],{'classifications':['Villain']})
        self.assertIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))

    def test_ruby_lore_aura_reads_current_strength_and_excludes_source_and_opponent(self):
        self.static('hero','Your other Ruby characters with 7 ¤ or more get +1 ◊.')
        self.e.cards['hero'].update(colors=['Ruby'],strength=8)
        self.e.cards['other'].update(colors=['Ruby'],strength=6)
        s=self.e.scenario(boards=[['hero','other'],['other']])
        source,target=s.players[0].board
        self.assertEqual(self.e.stat(target,'lore',s),1)
        self.e.add_timed(s,0,target,{'changes':{'strength':1}})
        self.assertEqual(self.e.stat(target,'lore',s),2)
        self.assertEqual(self.e.stat(source,'lore',s),1)
        self.e.add_timed(s,1,s.players[1].board[0],{'changes':{'strength':1}})
        self.assertEqual(self.e.stat(s.players[1].board[0],'lore',s),1)
        self.e.expire_timed(s,'end')
        self.assertEqual(self.e.stat(target,'lore',s),1)

    def test_exerted_floodborn_bodyguard_aura_tracks_state_and_live_classification(self):
        self.static('hero','Your other exerted Floodborn characters gain Bodyguard.')
        s=self.e.scenario(boards=[['hero',{'card':'other','ready':False}],[]])
        other=s.players[0].board[1]
        self.assertNotIn('Bodyguard',self.e.keywords(s,other))
        self.e.add_timed(s,0,other,{'classifications':['Floodborn']})
        self.assertIn('Bodyguard',self.e.keywords(s,other))
        other.ready=True
        self.assertNotIn('Bodyguard',self.e.keywords(s,other))

    def test_location_strength_aura_tracks_movement_and_location_departure(self):
        self.static('hero','Your characters at locations get +1 ¤.')
        self.e.cards['item'].update(type='Location',move_cost=0)
        s=self.e.scenario(boards=[['hero','other','item'],[]])
        other=s.players[0].board[1]
        self.assertEqual(self.e.stat(other,'strength',s),2)
        other.location=3
        self.assertEqual(self.e.stat(other,'strength',s),3)
        self.e._remove(s,0,s.players[0].board[2],'discard')
        self.assertEqual(self.e.stat(other,'strength',s),2)

    def test_powerline_rush_requires_own_song_play_this_turn_and_then_expires(self):
        self.static('hero',"If you've played a song this turn, this character gains Rush this turn.")
        s=self.e.scenario(hands=[['song'],[]],boards=[[{'card':'hero','dry':False}],[]],decks=[['item']*3,['item']*3],ink=(2,0))
        self.assertNotIn('Rush',self.e.keywords(s,s.players[0].board[0]))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertIn('Rush',self.e.keywords(s,s.players[0].board[0]))
        s=self.e.step(s,{'kind':'end'})
        self.assertNotIn('Rush',self.e.keywords(s,s.players[0].board[0]))

    def test_shift_alias_changes_only_shift_base_eligibility(self):
        self.static('hero','This character also counts as being named Syndrome for Shift.')
        self.e.cards['shift'].update(base_name='Syndrome',names=['Syndrome'],shift_names=['Syndrome'])
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        self.assertFalse(self.e.card_matches('hero',{'names':['Syndrome']}))
        self.assertIn({'kind':'shift','index':0,'source':1,'exerted':False},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(s.players[0].board[0].card,'shift')

    def test_morph_allows_normal_and_potato_shift_base_without_changing_name(self):
        self.static('hero','You can shift any character on top of this character. (This includes all Shift variants.)')
        self.e.cards['shift'].update(base_name='Unrelated',names=['Unrelated'],shift_names=['Unrelated'])
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        self.assertIn({'kind':'shift','index':0,'source':1,'exerted':False},self.e.legal_actions(s))
        self.e.cards['shift']['keywords']={}
        self.e.cards['shift']['statics']=[{'static':'shift_mode','amount':1,'variant':'potato','base_filter':{'type':'Item','names':['Potato']}}]
        self.assertTrue(any(a['kind']=='shift_variant' and a['source']==1 for a in self.e.legal_actions(s)))
        self.assertFalse(self.e.card_matches('hero',{'names':['Potato']}))

    def test_hunny_deck_ink_exception_requires_permission_card_and_matching_class(self):
        self.static('hero','You can have other Hunny characters in your deck regardless of ink type.')
        self.e.cards['hero']['colors']=['Amber']
        deck=['hero']*4
        for n in range(14):
            key='deck'+str(n)
            self.e.cards[key]=deepcopy(self.e.cards['other'])
            self.e.cards[key].update(id=key,label=key,base_name=key,names=[key],
                colors=['Ruby' if n%2 else 'Sapphire'] if n<7 else ['Amethyst'],classifications=['Hunny'] if n<7 else [])
            deck.extend([key]*4)
        self.assertEqual(self.e.validate_deck(deck),[])
        self.e.cards['hero']['statics']=[]
        self.assertIn('more than two ink colors',self.e.validate_deck(deck))

    def test_timed_opponent_play_prohibition_blocks_paid_free_and_singing_until_start(self):
        self.action("Opponents can't play actions or items until the start of your next turn.")
        s=self.e.scenario(hands=[['action'],['item','song','other']],boards=[[],['hero']],decks=[['other']*3,['other']*3],ink=(2,5))
        s=self.play(s)
        s=self.e.step(s,{'kind':'end'})
        self.assertFalse(self.e.rule_can_play(s,1,'song'))
        self.assertFalse(self.e.rule_can_play(s,1,'item'))
        self.assertTrue(self.e.rule_can_play(s,1,'other'))
        self.assertFalse(any(a['kind']=='sing' for a in self.e.legal_actions(s)))
        self.assertFalse(any(a['kind']=='play' and a['index'] in {0,1} for a in self.e.legal_actions(s)))
        s=self.e.step(s,{'kind':'end'})
        self.assertTrue(self.e.rule_can_play(s,1,'song'))
        self.assertTrue(self.e.rule_can_play(s,1,'item'))

    def test_roz_exposes_only_opponents_current_top_card_while_source_in_play(self):
        self.static('hero','Each opponent plays with the top card of their deck faceup.')
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item'],['song','shift']])
        for viewer in (0,1):
            observation=self.e.observation(s,viewer)
            self.assertIsNone(observation['players'][0]['public_deck_top'])
            self.assertEqual(observation['players'][1]['public_deck_top'],'song')
        self.e._draw(s.players[1],1,s,1)
        self.assertEqual(self.e.observation(s,0)['players'][1]['public_deck_top'],'shift')
        self.e._remove(s,0,s.players[0].board[0],'discard')
        self.assertIsNone(self.e.observation(s,0)['players'][1]['public_deck_top'])

    def test_raksha_optional_discount_is_distinct_from_normal_move_and_once_per_turn(self):
        self.static('hero','Once during your turn, you may pay 1 ⬡ less to move this character to a location.')
        self.e.cards['item'].update(type='Location',move_cost=1)
        self.e.cards['song'].update(type='Location',move_cost=1)
        s=self.e.scenario(boards=[['hero','item','song'],[]],decks=[['other']*3,['other']*3],ink=(1,0))
        ordinary={'kind':'move','source':1,'target':2}
        discounted={'kind':'move','source':1,'target':2,'move_discounts':[0]}
        self.assertIn(ordinary,self.e.legal_actions(s))
        self.assertIn(discounted,self.e.legal_actions(s))
        s=self.e.step(s,ordinary)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertIn({'kind':'move','source':1,'target':3,'move_discounts':[0]},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'move','source':1,'target':3,'move_discounts':[0]})
        self.assertFalse(any(a['kind']=='move' for a in self.e.legal_actions(s)))
        self.assertTrue(s.players[0].board[0].ready)
        s=self.e.step(s,{'kind':'end'});s=self.e.step(s,{'kind':'end'})
        self.assertTrue(any(a['kind']=='move' and a.get('move_discounts')==[0] for a in self.e.legal_actions(s)))

    def test_opposing_singer_entry_damage_is_before_play_event_and_ignores_resist(self):
        self.static('hero','Opposing characters with Singer enter play with 1 damage.')
        self.e.cards['other']['keywords']={'Singer':4,'Resist':2}
        s=self.e.scenario(hands=[['other'],[]],boards=[[],['hero']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.players[0].board[0].damage,1)
        self.assertEqual(s.players[1].board[0].damage,0)
        self.assertFalse(any(r['event']=='damage' for r in s.history))
        own=self.e.scenario(hands=[['other'],[]],boards=[['hero'],[]],ink=(2,0))
        own=self.e.step(own,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(own.players[0].board[-1].damage,0)

    def powhatan(self):
        ability=compile_effect({'type':'activated','costs':['⟳','1 ⬡'],'effect':'The next character you play this turn enters play exerted and gains Bodyguard until the start of your next turn.'})
        self.assertIsNotNone(ability)
        self.e.cards['item']['effects']=[ability]

    def activate_powhatan(self,s):
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate')
        return self.resolve(self.e.step(s,action))

    def test_powhatan_next_character_modifier_ignores_actions_then_grants_exerted_bodyguard(self):
        self.powhatan()
        s=self.e.scenario(hands=[['song','hero'],[]],boards=[['item'],[]],decks=[['other']*3,['other']*3],ink=(5,0))
        s=self.activate_powhatan(s)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertTrue(any(row.get('next_entry') for row in s.timed))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        hero=s.players[0].board[1]
        self.assertFalse(hero.ready)
        self.assertIn('Bodyguard',self.e.keywords(s,hero))
        self.assertFalse(any(row.get('next_entry') for row in s.timed))
        s=self.e.step(s,{'kind':'end'})
        self.assertIn('Bodyguard',self.e.keywords(s,s.players[0].board[1]))
        s=self.e.step(s,{'kind':'end'})
        self.assertNotIn('Bodyguard',self.e.keywords(s,s.players[0].board[1]))

    def test_unconsumed_powhatan_modifier_expires_at_end_of_turn(self):
        self.powhatan()
        s=self.e.scenario(hands=[['hero'],[]],boards=[['item'],[]],decks=[['other']*3,['other']*3],ink=(3,0))
        s=self.activate_powhatan(s)
        s=self.e.step(s,{'kind':'end'});s=self.e.step(s,{'kind':'end'})
        self.assertFalse(any(row.get('next_entry') for row in s.timed))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertTrue(s.players[0].board[-1].ready)
        self.assertNotIn('Bodyguard',self.e.keywords(s,s.players[0].board[-1]))

    def marshmallow(self):
        ability=compile_effect({'type':'triggered','effect':"Whenever this character quests, each opponent can't ready more than 1 of their characters at the start of their next turn."})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]

    def test_marshmallow_affected_player_chooses_one_character_items_and_ink_still_ready(self):
        self.marshmallow()
        s=self.e.scenario(boards=[['hero'],[{'card':'hero','ready':False},{'card':'other','ready':False},{'card':'item','ready':False}]],decks=[['song']*3,['song']*3],ink=(0,2))
        s.players[1].ready_ink=0
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual((s.selection['player'],s.starting_stage,s.players[1].drawn),(1,'ready',0))
        self.assertFalse(s.players[1].board[2].ready)
        self.assertEqual(s.players[1].ready_ink,0)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_applied_ready','target':2},{'kind':'vm_applied_ready','target':3}])
        s=self.e.step(s,{'kind':'vm_applied_ready','target':3})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertTrue(s.players[1].board[1].ready)
        self.assertTrue(s.players[1].board[2].ready)
        self.assertEqual(s.players[1].ready_ink,2)
        self.assertEqual(s.players[1].drawn,1)
        self.assertFalse(any(row.get('ready_cap') for row in s.timed))
        self.assertTrue(self.e._ready(s,1,s.players[1].board[0]))

    def test_marshmallow_does_not_offer_characters_forbidden_to_ready(self):
        self.marshmallow()
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':"This character can't ready at the start of your turn."})]
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False},{'card':'shift','ready':False}]],decks=[['song']*3,['song']*3])
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_applied_ready','target':3}])
        s=self.e.step(s,{'kind':'vm_applied_ready','target':3})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertTrue(s.players[1].board[1].ready)


class GainedSingerChecks(unittest.TestCase):
    """Real catalog cards: Singer gained without a number is still the Singer keyword."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}

    def test_speaker_stack_counts_a_singer_gained_from_ancestral_guitar(self):
        """Ancestral Guitar: "Chosen character gains Singer and counts as having +2 cost to sing songs
        this turn." Speaker Stack: "Your characters with Singer get +1 ¤ and +1 ⛉." The chosen
        character has the Singer keyword with no number (`Singer: 0`; rules 8.1.1, 8.11), so the aura
        applies to it, as P.J. Pete - Devoted Fan's "a character with Singer" already counted it.
        The aura's filter (engine.py `_continuous`) read the number 0 as no Singer."""
        e,by=self.e,self.by
        filler=by['Dr. Sara Bellum - Head of Research']
        board=[by['Ancestral Guitar'],by['Goofy - Knows the Band'],by['P.J. Pete - Devoted Fan'],by['Speaker Stack']]
        s=e.scenario(boards=[board,[]],decks=[[filler]*5,[filler]*5],ink=(1,0))
        goofy,pete=s.players[0].board[1],s.players[0].board[2]
        self.assertEqual((e.stat(goofy,'strength',s),e.stat(goofy,'willpower',s),e.stat(pete,'lore',s)),(3,2,2))
        s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='activate'))
        s=e.step(s,next(a for a in e.legal_actions(s) if a.get('target')==goofy.uid))
        while s.selection or s.bag or s.pending:
            s=e.step(s,e.legal_actions(s)[0])
        goofy,pete=s.players[0].board[1],s.players[0].board[2]
        self.assertIn('Singer',e.keywords(s,goofy))
        self.assertEqual(e.singing_value(s,goofy),6,'cost 4 + 2 (8.11.3)')
        self.assertEqual(e.stat(pete,'lore',s),3,'a character with Singer')
        self.assertEqual((e.stat(goofy,'strength',s),e.stat(goofy,'willpower',s)),(4,3),'Speaker Stack applies')


if __name__=='__main__':
    unittest.main()
