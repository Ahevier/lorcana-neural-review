"""Port unit A44 (known issue A44): which picks are "chosen", and a move chooses its characters and location.

A card picked while an effect resolves is recorded as "chosen" (the event Tod - Knows All the Tricks and
Flynn Rider - High-Climbing Rogue listen to) only when the pick is a choice:
- A pick the text doesn't call a choice is a selection (docs/RULES-DECISIONS.md section 17). The glossary's
  "requirement": "A choice or selection that must be made in the card's instructions. For example, 'Banish
  up to 2 chosen characters' includes the requirement of 'up to 2 chosen characters,' while 'play a
  character' include the requirement of 'a character.'" Rule 6.1.3.1 Example A: "'Banish chosen character'
  is an effect with a choice requirement (chosen character)." Rule 6.7.3: "a choice or selection". Rule
  8.15.2: "Effects that don't require the player to choose still affect a character with Ward." Rule 1.7.3
  says when choices are made ("as the effect resolves"), not which picks are choices.
- A move chooses its characters and its location whatever the effect's words. Rule 4.7.1: "A player can
  choose only their characters to move. A player can choose only their locations to move characters to."
  Rule 4.7.3.1: "the player chooses one of their characters and one of their locations". Rule 4.7.4: "the
  chosen character moves to the chosen location". So "him" and a location the effect names ("that
  location") are chosen too.
Tod - Knows All the Tricks, IMPRESSIVE LEAPS: "Twice during your turn, whenever this character is chosen for
an action or an item's ability, you may ready him." Rules references are to references/rules-2026-10.txt;
card texts are the current ones (1.1.5).
"""
import re
import unittest

from engine import Engine
from chosen_rules import compile_chosen
from rules_catalog import compile_effect


class ChosenFixtureChecks(unittest.TestCase):
    """The fixture engine of test_chosen_rules.ChosenChecks, with each program carrying its text, as the
    catalog's programs do (`source_text`), so the text can say whether its picks are choices."""

    def setUp(self):
        definitions={}
        for key,kind in [('hero','Character'),('other','Character'),('item','Item'),('song','Action'),('action','Action'),('shift','Character'),('location','Location')]:
            definitions[key]={'id':key,'label':key,'type':kind,'cost':2,'strength':2,'willpower':5,'lore':1,
                'base_name':key,'names':[key],'keywords':{},'effects':[],'statics':[],'song':key=='song',
                'classifications':['Song'] if key=='song' else ['Hero'] if key=='hero' else [],
                'colors':['Amber'],'inkable':True,'move_cost':0}
        definitions['action']['cost']=0
        definitions['shift'].update(base_name='hero',names=['hero'],keywords={'Shift':1},shift_names=['hero'])
        self.e=Engine({'definitions':definitions,'catalog_sha256':'chosen-fixture'})

    def tod(self):
        ability=compile_chosen({'type':'triggered','effect':"Twice during your turn, whenever this character is chosen for an action or an item's ability, you may ready him."})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]

    def program(self,s,text,source=None,source_type='Action',choice=None):
        program=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(program,text)
        # As in the catalog, the program carries its text, which says whether its picks are choices.
        program['source_text']=text
        program['event_context']={'source_type':source_type,'source_card':'action'}
        if source is not None:
            _,b=self.e.find(s,source)
            program['event_context'].update(self.e.source_snapshot(s,b))
        self.e._execute(s,program,0,source,choice or {})
        return s

    def chosen(self,s):
        return [row for row in s.history if row['event']=='chosen']

    def test_moving_a_character_of_yours_chooses_it_and_the_location(self):
        # "Move a character of yours to a location" (Hyperia City Express, Touch the Sky) never says
        # "chosen", but a move chooses its character and its location whatever the effect's words (4.7.1:
        # "A player can choose only their characters to move"; 4.7.3.1, 4.7.4). Main passes: a guard that
        # the text check never reaches a move's picks.
        self.tod()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'location'],[]])
        self.program(s,'Move a character of yours to a location for free.')
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        s=self.e.step(s,{'kind':'vm_move_location','target':2})
        self.assertEqual(s.players[0].board[0].location,2)
        self.assertEqual([row['uid'] for row in self.chosen(s)],[1,2])
        self.assertEqual(len(s.bag),1,'chosen for an action: IMPRESSIVE LEAPS triggers')

    def test_zone_under_recipient_one_of_yours_is_not_chosen(self):
        # Minnie Mouse - Mrs. Cratchit: "under one of your characters or locations with Boost" selects the
        # recipient without choosing it (the glossary's "a character"; 6.1.3.1; RULES-DECISIONS section 17).
        # Main records it as chosen and Tod's trigger goes to the bag (test_chosen_rules.py
        # `test_zone_selected_under_recipient_records_once` pins main's behaviour and must change).
        self.tod()
        self.e.cards['hero']['keywords']={'Boost':1}
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],[]],decks=[['song','item'],[]])
        self.program(s,'Put the top card of your deck facedown under one of your characters or locations with Boost. If you do, draw a card.')
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':1})
        self.assertEqual(len(s.players[0].board[0].under),1)
        self.assertEqual(self.chosen(s),[])
        self.assertEqual(s.bag,[])


class ChosenTextChecks(unittest.TestCase):
    """The real Core catalog (planner.match.engine_and_cards)."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.tod=cls.by['Tod - Knows All the Tricks']
        cls.cove=cls.by['Hidden Cove - Tranquil Haven']
        cls.boost=cls.by['Beast - Aggressive Lord']

    def chosen(self,s):
        return [row['uid'] for row in s.history if row['event']=='chosen']

    def chosen_by(self,s):
        return [(row['uid'],row['choosing_source_type']) for row in s.history if row['event']=='chosen']

    def scenario(self,**kwargs):
        return self.e.scenario(decks=[[self.filler]*3,[self.filler]*3],**kwargs)

    def step(self,s,kind,**fields):
        acts=[a for a in self.e.legal_actions(s) if a['kind']==kind and all(a.get(k)==v for k,v in fields.items())]
        self.assertTrue(acts,f'{kind} {fields} not offered: {self.e.legal_actions(s)}')
        return self.e.step(s,acts[0])

    def accept_leaps(self,s):
        # IMPRESSIVE LEAPS is in the bag: "you may ready him" (yes).
        self.assertEqual(len(s.bag),1)
        self.assertIn('IMPRESSIVE LEAPS',s.bag[0]['effect']['source_text'])
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='resolve' and not a.get('skip')))

    # ---- Not a choice: the text never says "choose" or "chosen" ----

    def test_im_never_not_by_your_side_does_not_choose_the_characters_it_heals(self):
        # I'm Never Not by Your Side: "Remove up to 4 damage total from any number of your characters. You
        # gain 1 lore for each 1 damage removed this way." "Any number of your characters" is a selection,
        # not a choice (RULES-DECISIONS section 17), so Tod, given an amount (0 included), is not chosen and
        # IMPRESSIVE LEAPS doesn't trigger: he stays exerted. Main records each `vm_linked_heal` pick as
        # chosen (linked_rules.py `resume_linked` -> `record_chosen`), so he readied.
        song=self.by["I'm Never Not by Your Side"]
        for damage,amount in ((2,2),(0,0)):
            s=self.scenario(hands=[[song],[]],boards=[[{'card':self.tod,'ready':False,'damage':damage,'dry':True}],[]],ink=(5,0))
            s=self.step(s,'play',index=0)
            s=self.step(s,'resolve_action')
            s=self.step(s,'vm_linked_heal',target=1,amount=amount)
            s=self.step(s,'vm_linked_finish')
            tod=s.players[0].board[0]
            self.assertEqual((tod.damage,s.players[0].lore),(damage-amount,amount),'the damage removed and 1 lore for each')
            self.assertEqual(self.chosen(s),[],f'given {amount}: "any number of your characters" chooses nothing')
            self.assertEqual(s.bag,[],f'given {amount}: IMPRESSIVE LEAPS doesn\'t trigger')
            self.assertFalse(tod.ready,'Tod stays exerted')

    def test_one_of_your_characters_or_locations_with_boost_is_not_chosen(self):
        # Recovered Page, WHISPERED POWER, and Lonely Grave, HAUNTING PRESENCE: "Put the top card of your
        # deck facedown under one of your characters or locations with Boost." Lonely Grave's cost, "Banish
        # chosen character of yours", is chosen; its effect chooses nothing.
        s=self.scenario(boards=[[self.by['Recovered Page'],self.boost],[]],ink=(1,0))
        s=self.step(s,'activate',source=1)
        s=self.step(s,'resolve_action',target=2)
        self.assertEqual(len(s.players[0].board[0].under),1)
        self.assertEqual(self.chosen(s),[])
        s=self.scenario(boards=[[self.by['Lonely Grave'],self.filler,self.boost],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['extra_costs'][0]['values']==[2]))
        s=self.step(s,'resolve_action',target=3)
        self.assertEqual(len(s.players[0].board[-1].under),1)
        self.assertEqual(self.chosen(s),[2],'only the banished cost character')

    def test_roo_goes_under_one_of_your_characters_without_choosing_it(self):
        # Roo - Little Helper, HOPPING IN: "⟳ — Put this character facedown under one of your characters or
        # locations with Boost." The recipient is selected, not chosen. Main records it.
        s=self.scenario(boards=[[{'card':self.by['Roo - Little Helper'],'dry':True},{'card':self.boost,'dry':True}],[]])
        s=self.step(s,'activate',source=1)
        s=self.step(s,'resolve_action')
        s=self.step(s,'vm_zone_source_under',target=2)
        self.assertEqual([(b.uid,len(b.under)) for b in s.players[0].board],[(2,1)],'Roo went under Beast')
        self.assertEqual(self.chosen(s),[])

    def test_remove_damage_from_chosen_character_of_yours_is_chosen(self):
        # Pluto - Rescue Dog, TO THE RESCUE, by its current printing (id 1952; rule 1.1.5: "The most current
        # updated information is the official version for gameplay"): "you may remove up to 3 damage from
        # chosen character of yours". That is a choice (6.1.3.1 Example A): the character is chosen. Its
        # superseded printing (id 711) said "from one of your characters", which chose nothing; A44's point
        # for "one of your characters" stays with Recovered Page and Roo - Little Helper above.
        s=self.scenario(hands=[[self.by['Pluto - Rescue Dog']],[]],boards=[[{'card':self.filler,'damage':2}],[]],ink=(5,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve',target=1,amount=2)
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertEqual(self.chosen(s),[1])

    def test_moving_damage_to_this_character_chooses_only_the_origin(self):
        # Luisa Madrigal - No Pressure, SHOULDER THE BURDEN: "move up to 3 damage from chosen character to
        # this character": "this character" is not a choice; Mim's Malice's "to chosen opposing character"
        # is. Moving damage is no move of a character (4.7).
        s=self.scenario(boards=[[{'card':self.by['Luisa Madrigal - No Pressure'],'dry':True},{'card':self.filler,'damage':2,'dry':True}],[]])
        s=self.step(s,'quest',source=1)
        s=self.step(s,'resolve',target=2,to_target=1,amount=2)
        self.assertEqual([b.damage for b in s.players[0].board],[2,0])
        self.assertEqual(self.chosen(s),[2])
        s=self.scenario(hands=[[self.by["Mim's Malice"]],[]],boards=[[{'card':self.filler,'damage':2}],[self.filler]],ink=(2,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve_action',target=1,to_target=2,amount=2)
        self.assertEqual(self.chosen(s),[1,2])

    # ---- A move chooses its characters and its location (4.7.1, 4.7.3.1, 4.7.4) ----

    def test_hyperia_city_express_moving_an_exerted_tod_readies_him(self):
        # EASY COMMUTE: "⟳ — Move a character of yours to a location for free." An item's ability: the
        # move chooses Tod and Hidden Cove, so he is chosen for an item's ability and IMPRESSIVE LEAPS
        # readies him. Main passes: a guard.
        s=self.scenario(boards=[[{'card':self.tod,'ready':False},self.by['Hyperia City Express'],self.cove],[]])
        s=self.step(s,'activate',source=2)
        s=self.step(s,'resolve_action')
        s=self.step(s,'vm_move_character',target=1)
        s=self.step(s,'vm_move_location',target=3)
        tod=s.players[0].board[0]
        self.assertEqual(tod.location,3,'Tod moved to Hidden Cove')
        self.assertEqual(self.chosen_by(s),[(1,'Item'),(3,'Item')])
        self.assertFalse(tod.ready)
        s=self.accept_leaps(s)
        self.assertTrue(s.players[0].board[0].ready,'chosen for an item\'s ability: he readies')

    def test_touch_the_sky_and_the_games_afoot_choose_the_characters_they_move(self):
        # Touch the Sky: "Move a character of yours to a location for free. Then, draw cards equal to that
        # location's ◊." The Game's Afoot!: "Move up to 2 of your characters to the same location for free."
        # Actions: each character moved and the location are chosen. Main passes: a guard.
        s=self.scenario(hands=[[self.by['Touch the Sky']],[]],boards=[[{'card':self.tod,'ready':False},self.cove],[]],ink=(9,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve_action')
        s=self.step(s,'vm_move_character',target=1)
        s=self.step(s,'vm_move_location',target=2)
        self.assertEqual(s.players[0].board[0].location,2)
        self.assertEqual(self.chosen_by(s),[(1,'Action'),(2,'Action')])
        s=self.accept_leaps(s)
        self.assertTrue(s.players[0].board[0].ready,'chosen for an action: he readies')
        s=self.scenario(hands=[[self.by["The Game's Afoot!"]],[]],boards=[[{'card':self.tod,'ready':False},self.filler,self.cove],[]],ink=(2,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve_action')
        s=self.step(s,'vm_move_character',target=1)
        s=self.step(s,'vm_move_character',target=2)
        s=self.step(s,'vm_move_location',target=3)
        self.assertEqual([b.location for b in s.players[0].board[:2]],[3,3])
        self.assertEqual(self.chosen_by(s),[(1,'Action'),(2,'Action'),(3,'Action')])
        s=self.accept_leaps(s)
        self.assertTrue(s.players[0].board[0].ready,'chosen for an action: he readies')

    def test_tuk_tuk_chooses_him_the_other_character_and_the_location(self):
        # ON A ROLL: "you may move him and one of your other characters to the same location for free."
        # Tuk Tuk, Tod and Hidden Cove are chosen, for a character's ability: IMPRESSIVE LEAPS ("for an
        # action or an item's ability") doesn't trigger. Main doesn't record "him".
        s=self.scenario(hands=[[self.by['Tuk Tuk - Lively Partner']],[]],boards=[[{'card':self.tod,'ready':False},self.cove],[]],ink=(3,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve')
        s=self.step(s,'vm_move_character',target=1)
        s=self.step(s,'vm_move_location',target=2)
        tuk=next(b for b in s.players[0].board if b.card==self.by['Tuk Tuk - Lively Partner'])
        self.assertEqual([b.location for b in s.players[0].board if b.uid in (1,tuk.uid)],[2,2])
        self.assertEqual(self.chosen_by(s),[(tuk.uid,'Character'),(1,'Character'),(2,'Character')])
        self.assertEqual(s.bag,[])
        self.assertFalse(s.players[0].board[0].ready)

    def test_moving_him_chooses_him_and_the_location(self):
        # Colonel Hathi - On the March, HUP, TWO, THREE, FOUR: "Whenever this character quests, you may move
        # him to one of your locations for free." The effect names the character, and the move still
        # chooses him and the location (4.7.3.1, 4.7.4). Main records the location only.
        s=self.scenario(boards=[[{'card':self.by['Colonel Hathi - On the March'],'dry':True},self.cove],[]])
        s=self.step(s,'quest',source=1)
        s=self.step(s,'resolve')
        s=self.step(s,'vm_move_location',target=2)
        self.assertEqual(s.players[0].board[0].location,2)
        self.assertEqual(self.chosen_by(s),[(1,'Character'),(2,'Character')])

    def test_moving_partner_chooses_him_the_other_character_and_that_location(self):
        # Carl Fredricksen - On the Move, MOVING PARTNER: "Whenever you play a location, you may move this
        # character and up to 1 of your other characters to that location for free." The move chooses
        # Carl, the other character and the location (4.7.3.1, 4.7.4), "that location" included: the effect
        # naming it doesn't stop the move choosing it, as "him" doesn't. Main records the other only.
        carl=self.by['Carl Fredricksen - On the Move']
        s=self.scenario(hands=[[self.cove],[]],boards=[[{'card':carl,'dry':True},{'card':self.filler,'dry':True}],[]],ink=(9,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve')
        s=self.step(s,'vm_move_character',target=2)
        self.assertEqual([(b.uid,b.location) for b in s.players[0].board],[(1,3),(2,3),(3,None)],'both moved to Hidden Cove')
        self.assertEqual(self.chosen_by(s),[(1,'Character'),(2,'Character'),(3,'Character')])
        # No other character: Carl and that location.
        s=self.scenario(hands=[[self.cove],[]],boards=[[{'card':carl,'dry':True}],[]],ink=(9,0))
        s=self.step(s,'play',index=0)
        s=self.step(s,'resolve')
        self.assertEqual([(b.uid,b.location) for b in s.players[0].board],[(1,2),(2,None)],'Carl moved to Hidden Cove')
        self.assertEqual(self.chosen_by(s),[(1,'Character'),(2,'Character')])

    def test_family_vacation_chooses_the_other_character_and_that_location(self):
        # Goofy - Set for Adventure, FAMILY VACATION: "Once during your turn, whenever this character moves
        # to a location, you may move one of your other characters to that location for free. If you do,
        # draw a card." The move chooses the other character and "that location" (4.7.3.1, 4.7.4). Main
        # records the character only. Goofy's own move is a turn action; only the records after it count.
        s=self.scenario(boards=[[{'card':self.by['Goofy - Set for Adventure'],'dry':True},{'card':self.filler,'dry':True},self.cove],[]],ink=(9,0))
        s=self.step(s,'move',source=1,target=3)
        before=len(self.chosen_by(s))
        s=self.step(s,'resolve')
        s=self.step(s,'vm_move_character',target=2)
        self.assertEqual([(b.uid,b.location) for b in s.players[0].board],[(1,3),(2,3),(3,None)],'both at Hidden Cove')
        self.assertEqual(self.chosen_by(s)[before:],[(2,'Character'),(3,'Character')])

    def test_carls_house_chooses_the_character_and_the_location(self):
        # MOVING DAY: "you may move chosen character from here to another location for free". Main passes:
        # a guard (a location's ability: IMPRESSIVE LEAPS doesn't apply).
        s=self.scenario(boards=[[{'card':self.tod,'ready':False,'location':2},self.by["Carl's House - Flying High"],self.cove],[]])
        s=self.step(s,'activate',source=2)
        s=self.step(s,'resolve_action')
        s=self.step(s,'vm_move_character',target=1)
        s=self.step(s,'vm_move_location',target=3)
        self.assertEqual(s.players[0].board[0].location,3)
        self.assertEqual(self.chosen_by(s),[(1,'Location'),(3,'Location')])
        self.assertEqual(s.bag,[])
        self.assertFalse(s.players[0].board[0].ready,"a location's ability: IMPRESSIVE LEAPS doesn't apply")

    # ---- Which texts choose (chosen_rules.text_chooses, new) ----

    def test_which_core_abilities_choose_the_cards_they_pick(self):
        import chosen_rules
        text_chooses=getattr(chosen_rules,'text_chooses',None)
        self.assertIsNotNone(text_chooses,'chosen_rules.text_chooses(text, activated): whether an ability\'s text chooses the cards it picks')
        # (text, activated): whether the text chooses the cards it picks. An activated ability's cost,
        # before its "—" (6.3.1), is left out; any other ability keeps its whole text. A move's picks are
        # choices whatever this says (4.7.1; `record_move_choice`).
        chooses={
            ("EASY COMMUTE ⟳ — Move a character of yours to a location for free.",True):False,
            # Pluto - Rescue Dog's superseded printing (id 711) and its current one (id 1952; rule 1.1.5).
            ("TO THE RESCUE When you play this character, you may remove up to 3 damage from one of your characters.",False):False,
            ("TO THE RESCUE When you play this character, you may remove up to 3 damage from chosen character of yours.",False):True,
            ("EVIL VANQUISHED During your turn, whenever an opposing Villain character is banished, you may ready a character here. If you do, they can't quest for the rest of this turn.",False):False,
            ("HAUNTING PRESENCE ⟳, Banish chosen character of yours — Put the top card of your deck facedown under one of your characters or locations with Boost.",True):False,
            ("Remove up to 4 damage total from any number of your characters. You gain 1 lore for each 1 damage removed this way.",False):False,
            ("HE HAS BEEN CHOSEN During your turn, when this character is banished, return another character card named Alien from your discard to your hand.",False):False,
            ("Banish all locations. Draw 2 cards, then choose and discard a card.",False):False,
            ("MOVING DAY Once during your turn, you may move chosen character from here to another location for free. If you do, gain 1 lore.",False):True,
            ("THE CLAW CHOOSES ⟳, 2 ⬡, Banish one of your characters — Return chosen opposing character to their player's hand.",True):True,
            ("GOOD AIM Once during your turn, you may choose and discard a card to deal 2 damage to chosen character.",False):True,
            ("Chosen opponent chooses 3 of their characters and returns one of those cards to their hand, puts one on the bottom of their deck, and puts one on the top of their deck.",False):True,
            ("Each player chooses 2 of their characters and puts them into their inkwell facedown and exerted.",False):True,
            ("Deal 3 damage to up to 3 chosen characters and/or locations.",False):True,
            ("FLOAT AWAY When you play this item, choose a location of yours. While this item is in play, that location gains Evasive. (Only characters with Evasive can challenge it.)",False):True,
            # A triggered ability granting a quoted activated ability: its "—" ends no cost of its own, so
            # the choice before it counts (not in Core).
            ('When you play this character, chosen character of yours gains "⟳ — Draw a card" this turn.',False):True,
            ('When you play this character, chosen character of yours gains "⟳ — Draw a card" this turn.',True):False,
        }
        for (text,activated),expected in chooses.items():
            self.assertEqual(text_chooses(text,activated),expected,text)
        # In Core every ability with a "—" outside its reminder text is an activated one.
        for c in self.e.cards.values():
            for e in c['effects']:
                text=re.sub(r'\([^()]*\)','',e.get('source_text') or '')
                if '—' in text:
                    self.assertEqual(e.get('trigger'),'activate',c['label'])
        # Programs without their own text (Support, entry rewards such as Lord MacGuffin - Clever
        # Swordsman's "to deal 3 damage to chosen damaged character") keep the default, "chooses": every one
        # in Core that picks a card belongs to a card whose text chooses it.
        def picks(ops):
            for op in ops or []:
                selector=op.get('selector')
                if isinstance(selector,(dict,str)) and not (isinstance(selector,dict) and selector.get('self')):
                    return True
                if any(picks(op.get(k)) for k in ('operations','then','else')):
                    return True
            return False
        nested=[(c['label'],e) for c in self.e.cards.values()
                for e in [e for st in c.get('statics',[]) for e in st.get('effects',[])]+
                         [op['effect'] for e in c['effects'] for op in e['operations'] if isinstance(op.get('effect'),dict)]]
        picking=[label for label,e in nested if not e.get('source_text') and picks(e['operations'])]
        self.assertTrue(picking)
        for label in picking:
            self.assertTrue(text_chooses(self.e.cards[self.by[label]]['source_text']),label)


if __name__=='__main__':
    unittest.main()
