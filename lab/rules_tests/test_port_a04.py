"""Unit port-A04 (known issue A04): Bruno Madrigal - Undetected Uncle names a name, not a version.

Rules references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).
Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT: "⟳ — Name a card, then reveal the top card
of your deck. If it's the named card, put it into your hand and gain 3 lore. Otherwise, put it on the
top of your deck." (The catalog compiles the set 4 wording, "put that card into your hand", which says
the same; the fixture below uses it because it is the wording compile_reveal reads.)

- 5.2.6: "An effect that looks for a card with a specified name looks only at this line and ignores the
  version (see 5.3.6.1). The whole character or location name must be the same as the specified name to
  be a match." Its Example B: naming Lucky doesn't match Lucky Dime.
- 5.2.6.1: a character with an ampersand (or something treated as one, 5.2.6.3) between two names has
  each singular name too, and "the specified name must exactly match one of the names on the card".
- 5.2.6.2 Example B is this ability: naming "Flotsam" matches Flotsam & Jetsam; naming "Flotsam &
  Jetsam" doesn't match Flotsam.
- 5.2.6.3: "One character, Chip 'n' Dale – Recovery Rangers, doesn't have the ampersand (&) in the
  card's name line but is treated as if it did."

Before this unit, main (lab aab9d7d) had three faults, one test class or test each:
- reveal_rules.py `reveal_choices` offers full names only (OFFICIAL_NAMES are allCards' fullNames, plus
  the catalog's labels), so "Boo" or "Flotsam" can't be named. The tests check that the name is offered
  before naming it, so before the fix they fail on that check rather than on IllegalAction.
- reveal_rules.py `resume_reveal` matches the full name (`label == name`):
  `test_5_2_6_the_revealed_card_is_the_named_card_when_the_name_is_one_of_its_names` names past the
  option list (check_legal=False) to show it.
- cost_patterns.py `printed_names` splits names only on " & " (no 5.2.6.3).

The tests come from the test_reveal_rules.py hunk of r6/patches/card-names.patch (audit-card-names), with
the offered-name check added, the 5.2.6 match and 5.2.6.3 shown on their own, and the real catalog loaded
from output/core rather than through planner.match.
"""
from copy import deepcopy
import unittest

import lab
import test_resolution
from cost_patterns import printed_names
from engine import Engine
from reveal_rules import compile_reveal
from rules_catalog import load_catalog


NAME_A_CARD="Name a card, then reveal the top card of your deck. If it's the named card, put that card into your hand and gain 3 lore. Otherwise, put it on the top of your deck."


class NamingChecks(unittest.TestCase):
    """Official 5.2.6 to 5.2.6.3 for "Name a card" (Bruno Madrigal - Undetected Uncle's text on an
    action): the player names a card name, never a version, and the revealed card is the named card
    only when one of its names is exactly that name. 5.2.6.2 Example B is this ability. The rules'
    own example cards (not Core cards) are made from the test engine's template."""

    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        template=self.e.cards['hero']
        for key,label,base,kind in [('fj','Flotsam & Jetsam - Entangling Eels','Flotsam & Jetsam','Character'),
                                    ('flotsam',"Flotsam - Ursula's Spy",'Flotsam','Character'),
                                    ('dime','Lucky Dime','Lucky Dime','Item'),
                                    ('chipdale',"Chip 'n' Dale - Recovery Rangers","Chip 'n' Dale",'Character')]:
            self.e.cards[key]={**deepcopy(template),'id':key,'label':label,'base_name':base,'type':kind,
                               'names':[base],'printed_name_aliases':[]}
        compiled=compile_reveal({'type':'action','effect':NAME_A_CARD})
        self.assertIsNotNone(compiled)
        self.e.cards['action']['effects']=[compiled]

    def reveal(self,deck):
        """Play the action with `deck` (top first): the state when the name is asked for."""
        s=self.e.scenario(hands=[['action'],[]],decks=[deck,[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def offered(self,deck):
        """The names offered for "Name a card" with `deck` (top first)."""
        return [a['name'] for a in self.e.legal_actions(self.reveal(deck))]

    def name(self,deck,name):
        """Play the action with `deck` (top first) and name `name`, which must be offered (5.2.6: the
        player names a name): the names offered and the state."""
        s=self.reveal(deck)
        offered=[a['name'] for a in self.e.legal_actions(s)]
        self.assertTrue(name in offered,f'5.2.6: {name!r} can be named ({len(offered)} options, e.g. {offered[:3]})')
        return offered,self.e.step(s,{'kind':'vm_reveal_name','name':name})

    def test_5_2_6_2_example_b_flotsam_matches_flotsam_and_jetsam(self):
        for name in ('Flotsam','Jetsam','Flotsam & Jetsam'):
            _,s=self.name(['fj','item'],name)
            self.assertEqual(s.players[0].hand,['fj'],name)
            self.assertEqual(s.players[0].lore,3,name)
        _,s=self.name(['flotsam','item'],'Flotsam & Jetsam')
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(s.players[0].lore,0)
        self.assertEqual(s.players[0].deck,['flotsam','item'],'Flotsam stays on top')

    def test_5_2_6_example_b_the_whole_name_must_match(self):
        _,s=self.name(['dime','item'],'Lucky')
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(s.players[0].lore,0)
        self.assertEqual(s.players[0].deck,['dime','item'])

    def test_5_2_6_3_chip_n_dale_has_both_names(self):
        for name in ('Chip','Dale',"Chip 'n' Dale"):
            _,s=self.name(['chipdale','item'],name)
            self.assertEqual(s.players[0].hand,['chipdale'],name)
            self.assertEqual(s.players[0].lore,3,name)

    def test_names_not_versions_whatever_the_deck_holds(self):
        offered=self.offered(['fj','item'])
        self.assertEqual(offered.count('Flotsam'),1,'5.2.6: Flotsam is named once, whatever its versions')
        self.assertIn('Flotsam & Jetsam',offered)
        self.assertNotIn('Flotsam & Jetsam - Entangling Eels',offered,'5.2.6: a name, never a version')
        self.assertNotIn("Flotsam - Ursula's Spy",offered,'5.2.6: a name, never a version')
        self.assertEqual(offered,sorted(offered))
        self.assertEqual(len({n.casefold() for n in offered}),len(offered),'each name once')
        self.assertEqual(self.offered(['item','hero']),offered,'the names offered say nothing about the deck')

    def test_5_2_6_the_revealed_card_is_the_named_card_when_the_name_is_one_of_its_names(self):
        """resume_reveal on its own: the name is given past the option list (check_legal=False), so
        this shows the match whatever reveal_choices offers. 5.2.6.1: "the specified name must exactly
        match one of the names on the card"; 5.2.6.2 Example B."""
        def named(deck,name):
            return self.e.step(self.reveal(deck),{'kind':'vm_reveal_name','name':name},check_legal=False)
        s=named(['fj','item'],'Flotsam')
        self.assertEqual((s.players[0].hand,s.players[0].lore),(['fj'],3),'naming Flotsam matches Flotsam & Jetsam')
        s=named(['flotsam','item'],'Flotsam & Jetsam')
        self.assertEqual((s.players[0].hand,s.players[0].lore,s.players[0].deck),([],0,['flotsam','item']),
                         "naming Flotsam & Jetsam doesn't match Flotsam")

    def test_5_2_6_3_printed_names_treats_chip_n_dale_as_having_the_ampersand(self):
        """cost_patterns.py printed_names (every name check reads it): Chip 'n' Dale - Recovery Rangers
        is named Chip, Dale and Chip 'n' Dale (5.2.6.3, 5.2.6.1); Flotsam & Jetsam keeps its three."""
        self.assertEqual(printed_names(self.e.cards['chipdale']),frozenset({"Chip 'n' Dale",'Chip','Dale'}))
        self.assertEqual(printed_names(self.e.cards['fj']),frozenset({'Flotsam & Jetsam','Flotsam','Jetsam'}))


class NamingRealCards(unittest.TestCase):
    """Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT, with real catalog cards: naming
    Boo matches Boo - In Disguise (official 5.2.6); the engine offered only full names, so the only way
    to name Boo was a version, which never matched another version. Sulley & Boo - Scare Buddies is a
    character named Sulley, one named Boo and one named Sulley & Boo (5.2.6.1, 5.2.6.2 Example A)."""

    @classmethod
    def setUpClass(cls):
        cls.e=Engine(load_catalog(lab.ROOT/'output/core/executable-graph.jsonld'))
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}

    def use(self,top,name):
        e,by=self.e,self.by
        filler=by['Dr. Sara Bellum - Head of Research']
        s=e.scenario(boards=[[by['Bruno Madrigal - Undetected Uncle']],[]],decks=[[top]+[filler]*3,[filler]*3])
        s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='activate' and a['source']==1))
        s=e.step(s,{'kind':'resolve_action','target':None})
        offered=[a['name'] for a in e.legal_actions(s)]
        self.assertTrue(name in offered,f'5.2.6: {name!r} can be named ({len(offered)} options, e.g. {offered[:3]})')
        return offered,e.step(s,{'kind':'vm_reveal_name','name':name})

    def test_bruno_names_boo_not_a_version(self):
        disguise=self.by['Boo - In Disguise']
        offered,s=self.use(disguise,'Boo')
        self.assertEqual(offered.count('Boo'),1)
        self.assertFalse([n for n in offered if ' - ' in n],'no versions')
        self.assertEqual(s.players[0].hand,[disguise])
        self.assertEqual(s.players[0].lore,3)
        pair=self.by['Sulley & Boo - Scare Buddies']
        for name in ('Boo','Sulley','Sulley & Boo'):
            _,s=self.use(pair,name)
            self.assertEqual((s.players[0].hand,s.players[0].lore),([pair],3),name)
        _,s=self.use(disguise,'Sulley & Boo')
        self.assertEqual((s.players[0].hand,s.players[0].lore,s.players[0].deck[0]),([],0,disguise))


if __name__=='__main__':
    unittest.main()
