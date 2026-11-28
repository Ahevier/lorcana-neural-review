"""Unit port-A31 (known issue A31): a card does not see its own play.

A card is "played" once its total cost is paid, and only then enters play (rule 4.3.3); abilities
normally apply only when their source is in play (1.6.1). The one exception for the card's own play
is a triggered ability that reads "When [The Player] play(s) this [Card Type]" (4.3.4.1), and the
card's own text when it names its play ("Whenever you play this or another ...", 1.2.1). A card a
Shift covers is in play and still sees the play of the card put on it (4.3.4.2). What counts as paid
for "Whenever you pay 2 ⬡ or less to play a card" is decision 8 (engine-rs/docs/RULES-DECISIONS.md
§12, the Wilds Unknown release notes ruling, rule 1.1.4): the total ink paid, 0 for a sung song or a
free play. Rules references are to references/rules-2026-10.txt.

Run from the lab root: python3 -B -m unittest rules_tests.test_port_a31
"""
import unittest

import test_resolution
from rules_catalog import compile_effect


class OwnPlayRuleChecks(unittest.TestCase):
    """The rule on test cards (the fixtures of test_resolution.ResolutionChecks)."""

    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def play(self,s):
        return self.e.step(s,{'kind':'play','index':0,'exerted':False})

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_own_play_whenever_you_play_a_hero_misses_its_own_play(self):
        # 1.6.1, 4.3.3: "Whenever you play a Hero character" on a Hero is not in play when it is played.
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a Hero character, gain 1 lore.'})]
        self.e.cards['other']['classifications']=['Hero']
        s=self.e.scenario(hands=[['hero','other'],[]],ink=(4,0))
        s=self.play(s)
        self.assertEqual(s.bag,[],'not in play when it was played')
        s=self.play(s)
        self.assertEqual(len(s.bag),1,'another Hero played')
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_own_play_this_or_another_sees_its_own_play(self):
        # 4.3.4.1, 1.2.1: "this or another" names the card's own play (Hera - Created by the Vine's form).
        ability=compile_effect({'type':'triggered','effect':'Whenever you play this or another Hero character, gain 1 lore.'})
        self.assertTrue(ability['listen'].get('this_or_another'))
        self.assertNotIn('this_or_another',compile_effect({'type':'triggered','effect':'Whenever you play a Hero character, gain 1 lore.'})['listen'])
        self.e.cards['hero']['effects']=[ability]
        s=self.e.scenario(hands=[['hero'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(len(s.bag),1,'"this" is its own play')
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_own_play_shift_card_misses_its_own_play_and_covered_card_sees_it(self):
        # 4.3.4.2: the covered card's ability sees the Shift; the shifting card's "a Hero" does not (1.6.1, 4.3.3).
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a Hero character, gain 1 lore.'})]
        self.e.cards['shift']['classifications']=['Hero']
        self.e.cards['shift']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a Hero character, gain 2 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual([r['card'] for r in s.bag],['hero'])
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        # "this or another" on the shifting card: its own Shift counts.
        self.e.cards['hero']['effects']=[]
        self.e.cards['shift']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play this or another Hero character, gain 2 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual([r['card'] for r in s.bag],['shift'])
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)


class OwnPlayCatalogChecks(unittest.TestCase):
    """Real catalog cards whose "Whenever you pay 2 ⬡ or less to play a card" fired on their own
    play (rules 1.6.1, 4.3.3, 4.3.4.1), and the "this or another" cards that keep seeing it."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Baloo - Laid-Back Bear']
        cls.foe=cls.by['Abigail Callaghan - Seasoned Test Pilot']

    def acts(self,s,kind,**match):
        return [a for a in self.e.legal_actions(s) if a['kind']==kind and all(a.get(k)==v for k,v in match.items())]

    def settle(self,s):
        while s.selection or s.bag or s.pending:
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip') and a.get('accept') is not False))
        return s

    def labels(self,s):
        return [self.e.cards[str(r['card'])]['label'] for r in s.bag]

    def test_babyhead_tighten_the_bolts_misses_his_own_play_for_2_and_for_free(self):
        # Babyhead - Leader of Sid's Toys, TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a card,
        # chosen character gets +2 ¤ this turn." Not in play when he is played (1.6.1, 4.3.3).
        babyhead=self.by["Babyhead - Leader of Sid's Toys"]
        decks=[[self.filler]*5,[self.filler]*5]
        # Akood et Emuti: "You pay 2 ⬡ less for the next character you play this turn."
        s=self.e.scenario(hands=[[self.by['Akood et Emuti'],babyhead,self.filler],[]],boards=[[],[self.foe]],decks=decks,ink=(7,0))
        s=self.settle(self.e.step(s,self.acts(s,'play',index=0)[0]))
        s=self.e.step(s,self.acts(s,'play',index=0)[0])
        self.assertEqual(s.players[0].ready_ink,2,'Babyhead was paid 2')
        self.assertEqual(s.bag,[])
        s=self.e.step(s,self.acts(s,'play',index=0)[0])
        self.assertEqual(self.labels(s),["Babyhead - Leader of Sid's Toys"],'Baloo paid 2 triggers it')
        # Played for free (play_free, paid 0): not his own play either.
        s=self.e.scenario(hands=[[],[]],boards=[[],[self.foe]],decks=decks)
        s.players[0].hand.append(self.e._physical(s,babyhead))
        self.e.play_free(s,0,s.players[0].hand.pop())
        self.assertEqual(s.bag,[])

    def test_jessie_yodel_misses_her_own_play_for_2(self):
        # Jessie - Lively Cowgirl, YODEL-AY-HEE-HOO!: "Whenever you pay 2 ⬡ or less to play a card, chosen
        # opposing character gets -1 ¤ until the start of your next turn." (1.6.1, 4.3.3)
        jessie=self.by['Jessie - Lively Cowgirl']
        # Lantern: "⟳ — You pay 1 ⬡ less for the next character you play this turn."
        s=self.e.scenario(hands=[[jessie,self.filler],[]],boards=[[self.by['Lantern']],[self.foe]],
                          decks=[[self.filler]*5,[self.filler]*5],ink=(4,0))
        s=self.settle(self.e.step(s,self.acts(s,'activate',source=1)[0]))
        s=self.e.step(s,self.acts(s,'play',index=0)[0])
        self.assertEqual(s.players[0].ready_ink,2,'Jessie was paid 2')
        self.assertEqual(s.bag,[])
        s=self.e.step(s,self.acts(s,'play',index=0)[0])
        self.assertEqual(self.labels(s),['Jessie - Lively Cowgirl'],'Baloo paid 2 triggers it')

    def test_this_or_another_cards_see_their_own_play(self):
        # "Whenever you play this or another ..." names the card's own play (4.3.4.1, 1.2.1).
        for label in ['Hera - Created by the Vine','Mulan - Created by the Vine','Fred - Awesome Boss',
                      'Violet Parr - Super Resilient','Spyglass Hat']:
            card=self.e.cards[self.by[label]]
            self.assertTrue(any(e.get('listen',{}).get('this_or_another') for e in card['effects']),label)
        s=self.e.scenario(hands=[[self.by['Hera - Created by the Vine']],[]],decks=[[self.filler]*5,[self.filler]*5],ink=(5,0))
        s=self.settle(self.e.step(s,self.acts(s,'play',index=0)[0]))
        self.assertEqual(s.players[0].lore,1,'MYSTICAL BOON for her own play')

    def test_babyhead_sees_another_babyhead_played_for_free_and_a_sung_song_but_not_his_own_play(self):
        # Decision 8 (RULES-DECISIONS §12; 1.5.5.1, 1.5.5.3): a sung song and a card played for free are paid
        # 0 ⬡, so the Babyhead - Leader of Sid's Toys in play sees them; the Babyhead played doesn't see his
        # own play (1.6.1, 4.3.3).
        babyhead=self.by["Babyhead - Leader of Sid's Toys"]
        decks=[[self.filler]*5,[self.filler]*5]
        s=self.e.scenario(hands=[[],[]],boards=[[babyhead],[self.foe]],decks=decks)
        first=s.players[0].board[0].uid
        s.players[0].hand.append(self.e._physical(s,babyhead))
        self.e.play_free(s,0,s.players[0].hand.pop())
        self.assertEqual([(self.e.cards[str(r['card'])]['label'],r['source']) for r in s.bag],
                         [("Babyhead - Leader of Sid's Toys",first)],'only the Babyhead already in play')
        # Akood et Emuti sung by Babyhead (cost 4: "A character with cost 3 or more can ⟳ to sing this song").
        s=self.e.scenario(hands=[[self.by['Akood et Emuti']],[]],boards=[[babyhead],[self.foe]],decks=decks)
        s=self.e.step(s,self.acts(s,'sing',index=0,source=s.players[0].board[0].uid)[0])
        self.assertEqual(self.labels(s),["Babyhead - Leader of Sid's Toys"],'the sung song was paid 0')


if __name__=='__main__':
    unittest.main()
