"""Unit source_bound_grant_vs_timed (known issue B06; engine-rs RULES-CHECK B34 (c); Alex's review OQ-5):
rule 8.1.2 between a grant that lasts while its source stays in play and a timed grant of the same keyword.

Rules references are to references/rules-2026-10.txt; card text is the cards' current text. Rule 8.1.2: "A
keyword ability that doesn't have a +[N] doesn't stack with other effects that provide that keyword. If a
card with a keyword that doesn't stack would get that same keyword from an ability or action, the
resolving effect that generates the keyword with the longer duration applies, and the other one ceases to
exist." The Magic Feather, NOW YOU CAN FLY!: "When you play this item, choose a character of yours. While
this item is in play, that character gains Evasive." GROUNDED: "3 ⬡ — Return this item to your hand."
Stand Out: "Chosen character gets +3 ¤ and gains Evasive until the start of your next turn."

The text doesn't decide which of the two durations is longer: 6.1.13.5 makes "while" a duration whose end
isn't known when the grant resolves, while 6.4.1 calls "for as long as the card generating the effect is
in play" the period of a static that specifies no duration (8.1.2's example: "indefinite"). Provisional,
for engine consistency; not a publisher ruling (Alex's review OQ-5): the source-bound grant is the longer
one (durations.py `settle_keywords` gives a "source" row the unending expiry), so Stand Out's Evasive
ceases to exist in either order and doesn't come back when the Feather leaves play; its +3 ¤ stays. This
pins Python's behaviour, which Rust's `settle_keywords` now follows (it used to keep both grants).
Real catalog cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class SourceBoundGrantVsTimedChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.feather=cls.by['The Magic Feather']
        cls.stand=cls.by['Stand Out']
        # No text: the character that gets both grants.
        cls.geese=cls.by['Abigail & Amelia - Gossiping Geese']
        # No text and no Evasive: 8.2's limiter keeps her from challenging an Evasive character.
        cls.pilot=cls.by['Abigail Callaghan - Seasoned Test Pilot']
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def settle(self,s):
        for _ in range(40):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip') and a.get('accept') is not False))
        self.fail('did not settle')

    def mine(self,s):
        return next(b for b in s.players[0].board if b.card==self.geese)

    def play_feather(self,s):
        """Play The Magic Feather and choose the Geese for NOW YOU CAN FLY!."""
        e=self.e
        index=[e.cards[c]['label'] for c in s.players[0].hand].index('The Magic Feather')
        s=e.step(s,{'kind':'play','index':index,'exerted':False})
        s=e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertIn({'kind':'vm_applied_target','target':self.mine(s).uid},e.legal_actions(s))
        return self.settle(e.step(s,{'kind':'vm_applied_target','target':self.mine(s).uid}))

    def play_stand_out(self,s):
        """Play Stand Out (paid with ink) on the Geese."""
        e=self.e
        index=[e.cards[c]['label'] for c in s.players[0].hand].index('Stand Out')
        s=e.step(s,{'kind':'play','index':index,'exerted':False})
        return self.settle(e.step(s,{'kind':'resolve_action','target':self.mine(s).uid}))

    def start(self):
        # The Magic Feather 2, Stand Out 3, GROUNDED 3.
        return self.e.scenario(hands=[[self.feather,self.stand],[]],boards=[[self.geese],[self.pilot]],
                               decks=[[self.filler]*5,[self.filler]*5],ink=(8,0))

    def feather_leaves_and_the_timed_evasive_stays_gone(self,s,order):
        """Both grants are on the Geese. 8.1.2 has already settled them: Stand Out's row keeps its +3 ¤ but
        not Evasive. GROUNDED returns the Feather this turn, the Geese quests (exerted) and the turn passes:
        no Evasive, so the Test Pilot (no Evasive) may challenge her on p1's turn, though Stand Out's "until
        the start of your next turn" hasn't ended."""
        e=self.e
        geese=self.mine(s)
        self.assertIn('Evasive',e.keywords(s,geese),order)
        self.assertEqual(e.stat(geese,'strength',s),2+3,f"{order}: Stand Out's +3 ¤")
        stand_rows=[r for r in e.timed_for(s,geese) if r['expires_phase']=='start']
        self.assertEqual(len(stand_rows),1,order)
        self.assertNotIn('Evasive',stand_rows[0]['keywords'],f"{order}: Stand Out's Evasive ceased to exist (8.1.2)")
        self.assertEqual(stand_rows[0]['changes'],{'strength':3},order)
        grounded=[a for a in e.legal_actions(s) if a['kind']=='activate']
        self.assertEqual(len(grounded),1,order)
        s=self.settle(e.step(s,grounded[0]))
        self.assertEqual([e.cards[c]['label'] for c in s.players[0].hand],['The Magic Feather'],f'{order}: GROUNDED')
        geese=self.mine(s)
        self.assertNotIn('Evasive',e.keywords(s,geese),f"{order}: Stand Out's Evasive doesn't come back")
        self.assertEqual(e.stat(geese,'strength',s),2+3,f'{order}: the +3 ¤ is a separate effect and stays')
        s=self.settle(e.step(s,{'kind':'quest','source':geese.uid}))
        s=self.settle(e.step(s,{'kind':'end'}))
        self.assertEqual(s.active,1,order)
        geese=self.mine(s)
        pilot=s.players[1].board[0]
        self.assertNotIn('Evasive',e.keywords(s,geese),order)
        self.assertIn({'kind':'challenge','source':pilot.uid,'target':geese.uid},e.legal_actions(s),
                      f'{order}: the Test Pilot can challenge her (8.2 no longer limits him)')

    def test_magic_feather_then_stand_out_the_timed_evasive_ceases_to_exist(self):
        """The Magic Feather first, then Stand Out on the same character (8.1.2; B06, OQ-5)."""
        s=self.play_feather(self.start())
        self.assertIn('Evasive',self.e.keywords(s,self.mine(s)),'NOW YOU CAN FLY!')
        s=self.play_stand_out(s)
        self.feather_leaves_and_the_timed_evasive_stays_gone(s,'Feather first')

    def test_stand_out_then_magic_feather_the_timed_evasive_ceases_to_exist(self):
        """Stand Out first, then The Magic Feather: the same comparison whichever grant resolves second
        (8.1.2; B06, OQ-5)."""
        s=self.play_stand_out(self.start())
        self.assertIn('Evasive',self.e.keywords(s,self.mine(s)),"Stand Out's Evasive")
        s=self.play_feather(s)
        self.feather_leaves_and_the_timed_evasive_stays_gone(s,'Stand Out first')


if __name__=='__main__':
    unittest.main()
