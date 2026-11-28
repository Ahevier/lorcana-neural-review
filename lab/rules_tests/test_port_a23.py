"""Unit port-A23 (known issue A23): "Put a card under one of your characters or locations": an item
doesn't count.

Rules references are to references/rules-2026-10.txt. The card text governs (1.2.1: "If the text of a
card contradicts a game rule, the card text supersedes that rule"), and these cards' text names the
cards the card must go under: one of your characters or locations. The Black Cauldron is an item
(THE CAULDRON CALLS: "Put a character card from your discard under this item faceup."), so a card put
under it is under neither. Real catalog cards, compiled from the current compiler.
"""
import unittest

import engine as engine_module
from engine import Engine
from rules_catalog import compile_catalog


class PortA23Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.raven=cls.by['Diablo - Watchful Raven']

    def acts(self,s):
        return self.e.legal_actions(s)

    def settle(self,s,prefer=None):
        for _ in range(60):
            acts=self.acts(s)
            if not (s.selection or s.bag or s.pending or any(a['kind']=='resolve_action' for a in acts)):
                return s
            s=self.e.step(s,(prefer(acts) if prefer else None) or acts[0])
        self.fail('did not settle')

    def deck(self):
        return [[self.filler]*6,[self.filler]*6]

    def with_raven_in_discard(self,s):
        s.players[0].discard=[self.e._physical(s,self.raven)]
        s.initial_counts=self.e.inventory(s)
        s.initial_physical=sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def cauldron_calls(self,s,cauldron):
        """The Black Cauldron's THE CAULDRON CALLS, putting the Raven from the discard under it; the
        state right after the card goes under, before anything it triggered resolves."""
        s=self.e.step(s,{'kind':'activate','source':cauldron,'effect':0})
        s=self.e.step(s,next(a for a in self.acts(s) if a['kind']=='resolve_action'))
        s=self.e.step(s,next(a for a in self.acts(s) if a['kind']=='vm_zone_card'))
        self.assertEqual(len(next(b for b in s.players[0].board if b.uid==cauldron).under),1,'under the Cauldron')
        return s

    def test_whenever_you_put_a_card_under_one_of_your_characters_or_locations_skips_an_item(self):
        """Tamatoa - Seeker of Shine (ANYTHING THAT GLITTERS), Webby's Diary (LATEST ENTRY), Ares - God
        of War (CALL TO BATTLE) and Magica De Spell - Spiteful Sorceress (MYSTICAL MANIPULATION):
        "Whenever you put a card under one of your characters or locations, ...". The text names the
        hosts (1.2.1): a card put under The Black Cauldron, an item, triggers none of them; a Boost on a
        location (Scrooge's Counting House - Ebenezer's Office) or on a character (Tamatoa) triggers
        Tamatoa and the Diary."""
        e,by=self.e,self.by
        s=e.scenario(boards=[[by['Tamatoa - Seeker of Shine'],by['The Black Cauldron'],by["Webby's Diary"],
                              {'card':by['Ares - God of War'],'dry':True,'ready':False,'damage':1},
                              by['Magica De Spell - Spiteful Sorceress']],[self.raven]],decks=self.deck(),ink=(9,0))
        s=self.cauldron_calls(self.with_raven_in_discard(s),2)
        self.assertEqual(s.bag,[],'none of the four abilities triggered')
        self.assertEqual((s.selection,s.pending),(None,[]))
        self.assertEqual((e.stat(s.players[0].board[0],'lore',s),len(s.players[0].hand)),(1,0))

        accept=lambda acts:next((a for a in acts if a.get('accept') is True),None)
        house=by["Scrooge's Counting House - Ebenezer's Office"]
        s=e.scenario(boards=[[by['Tamatoa - Seeker of Shine'],by["Webby's Diary"],house],[]],decks=self.deck(),ink=(9,0))
        s=e.step(s,{'kind':'boost','source':3})
        self.assertEqual(sorted(e.cards[b['card']]['label'] for b in s.bag),['Tamatoa - Seeker of Shine',"Webby's Diary"],
                         'a Boost puts a card under a location')
        s=self.settle(s,accept)
        self.assertEqual((e.stat(s.players[0].board[0],'lore',s),len(s.players[0].hand)),(2,1))

        s=e.scenario(boards=[[by['Tamatoa - Seeker of Shine'],by["Webby's Diary"]],[]],decks=self.deck(),ink=(9,0))
        s=self.settle(e.step(s,{'kind':'boost','source':1}),accept)
        self.assertEqual((e.stat(s.players[0].board[0],'lore',s),len(s.players[0].hand)),(2,1),
                         'a Boost puts a card under a character')

    def test_mulan_counts_only_a_card_put_under_a_character_or_location(self):
        """Mulan - Standing Her Ground, FLOWING BLADE: "During your turn, if you've put a card under one
        of your characters or locations this turn, this character takes no damage from challenges."
        The same host test on this turn's history (1.2.1): a card put under The Black Cauldron (an
        item) doesn't count, so she takes the Diablo - Watchful Raven's 3 damage and is banished (2
        willpower); after a Boost on a character or a location she takes none."""
        e,by=self.e,self.by
        mulan=by['Mulan - Standing Her Ground']
        s=e.scenario(boards=[[mulan,by['The Black Cauldron']],[{'card':self.raven,'ready':False}]],decks=self.deck(),ink=(9,0))
        s=self.settle(self.cauldron_calls(self.with_raven_in_discard(s),2))
        s=self.settle(e.step(s,{'kind':'challenge','source':1,'target':3}))
        self.assertNotIn(1,[b.uid for b in s.players[0].board],'a card under an item: Mulan took the challenge damage')

        for host in ['Tamatoa - Seeker of Shine',"Scrooge's Counting House - Ebenezer's Office"]:
            s=e.scenario(boards=[[mulan,by[host]],[{'card':self.raven,'ready':False}]],decks=self.deck(),ink=(9,0))
            s=self.settle(e.step(s,{'kind':'boost','source':2}))
            s=self.settle(e.step(s,{'kind':'challenge','source':1,'target':3}))
            self.assertEqual([(b.uid,b.damage) for b in s.players[0].board if b.uid==1],[(1,0)],
                             f'a card under {host}: no damage from the challenge')


if __name__=='__main__':
    unittest.main()
