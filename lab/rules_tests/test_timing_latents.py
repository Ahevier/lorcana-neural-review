"""Unit timing_latents (known issues D15 and D22): latent duration paths no Core card reaches, made to
follow the rules, each driven directly with the engine's own helpers (`add_timed`, `settle_keywords`).

Rules references are to references/rules-2026-10.txt:
- 6.1.13.1: "During – An ability with this duration applies only at the specified moment or within a
  specific period listed after the word 'during.' If the current moment or specific period doesn't
  match the one listed after 'during' in the ability or effect, then that ability or effect doesn't
  apply." 3.2.1.2: "Effects that apply 'during your turn' start applying."
- 8.1.2: "A keyword ability that doesn't have a +[N] doesn't stack with other effects that provide that
  keyword. If a card with a keyword that doesn't stack would get that same keyword from an ability or
  action, the resolving effect that generates the keyword with the longer duration applies, and the
  other one ceases to exist." 6.1.13: "this challenge" ends with the challenge, before the turn ends.
- B03 (open question, both engines on reading (A)): "can't gain" is checked when the keyword is gained,
  not for as long as the grant lasts. Reading (A) is kept here; only the moment of the check of a grant
  "during their next turn" moves, to the start of that turn, when the card gains the keyword (6.1.13.1).

D15: `add_timed` checked "can't gain" for a `target_next_turn` row when the effect resolved, a turn
before the card gains the keyword: a "can't gain" rule gone by then still took the keyword away, and
one that arrived since didn't. `start_waiting_rows` (called by `finish_ready_step`) now checks it as the
row starts. No Core card reaches it: Core's next-turn grants give Reckless or Adventurous, and its
"can't gain" rules cover Evasive (Buzz Lightyear - Grounded) and Rush (Flash - Efficient Clerk).

D22: `settle_keywords`'s `expiry()` knew only the start, ready and end moments, so a "this challenge"
row granting a keyword without +N next to another grant of it raised KeyError. Core's "this challenge"
effects (Beast - Snowfield Troublemaker, Rafiki - Mystical Fighter) grant no keyword.

Cards (current text): Flash - Efficient Clerk, TAKE...YOUR...TIME: "All characters lose Rush and can't
gain Rush." Robin Hood - Unrivaled Archer, GOOD SHOT: "During your turn, this character gains Evasive."
Abigail & Amelia - Gossiping Geese has no text; Hen Wen's Visions only fills the decks. Real catalog
cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class TimingLatentChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.geese=cls.by['Abigail & Amelia - Gossiping Geese']
        cls.filler=cls.by["Hen Wen's Visions"]
        cls.flash=cls.by['Flash - Efficient Clerk']
        cls.robin=cls.by['Robin Hood - Unrivaled Archer']

    def settle(self,s):
        """Resolve pending choices and the bag by taking the first legal action each time."""
        for _ in range(40):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def end_turn(self,s):
        return self.settle(self.e.step(s,{'kind':'end'}))

    def scenario(self,boards,hands=None,ink=(0,0)):
        return self.e.scenario(hands=hands,boards=boards,decks=[[self.filler]*8,[self.filler]*8],ink=ink)

    def perm(self,s,seat,uid):
        return next(b for b in s.players[seat].board if b.uid==uid)

    def has_rush(self,s,seat,uid):
        return 'Rush' in self.e.keywords(s,self.perm(s,seat,uid))

    def banish(self,s,seat,uid):
        self.e.remove_batch(s,[(seat,self.perm(s,seat,uid))],'discard')
        return self.settle(s)

    def test_d15_a_next_turn_grant_is_checked_for_cant_gain_when_its_turn_starts(self):
        """6.1.13.1 with B03 reading (A). A grant of Rush "during their next turn" on an opposing Abigail &
        Amelia - Gossiping Geese is checked against Flash - Efficient Clerk's "can't gain Rush" as that turn
        starts. Flash in play only while the effect resolves: the Geese gain Rush in their turn (the row
        used to lose Rush at once)."""
        e=self.e
        s=self.scenario([[{'card':self.flash,'dry':True}],[{'card':self.geese,'dry':False}]])
        flash_uid,geese_uid=s.players[0].board[0].uid,s.players[1].board[0].uid
        e.add_timed(s,0,self.perm(s,1,geese_uid),{'duration':'target_next_turn','keywords':{'Rush':1}})
        s=self.banish(s,0,flash_uid)
        self.assertFalse(self.has_rush(s,1,geese_uid),'6.1.13.1: nothing during the granting turn')
        s=self.end_turn(s)
        self.assertEqual((s.turn,s.active,s.phase),(2,1,'main'))
        self.assertTrue(self.has_rush(s,1,geese_uid),"no 'can't gain Rush' as their turn starts: they gain Rush then")

    def test_d15_a_next_turn_grant_barred_as_its_turn_starts_gives_nothing_that_turn(self):
        """The other direction of the test above: Flash - Efficient Clerk is played after the grant
        resolved and is in play as the Geese's turn starts, so they can't gain Rush then; Flash leaving
        play later that turn gives them nothing (the row used to keep Rush, which came back once Flash
        left)."""
        e=self.e
        s=self.scenario([[],[{'card':self.geese,'dry':False}]],hands=[[self.flash],[]],ink=(2,0))
        geese_uid=s.players[1].board[0].uid
        e.add_timed(s,0,self.perm(s,1,geese_uid),{'duration':'target_next_turn','keywords':{'Rush':1}})
        s=self.settle(e.step(s,{'kind':'play','index':0,'exerted':False}))
        self.assertEqual(len(s.players[0].board),1,'Flash is in play')
        flash_uid=s.players[0].board[0].uid
        s=self.end_turn(s)
        self.assertEqual((s.turn,s.active),(2,1))
        self.assertFalse(self.has_rush(s,1,geese_uid),"Flash: they can't gain Rush as their turn starts")
        s=self.banish(s,0,flash_uid)
        self.assertFalse(self.has_rush(s,1,geese_uid),"the grant gave them nothing then, so Flash leaving gives them nothing (B03 (A))")

    def test_d22_a_this_challenge_keyword_settles_by_8_1_2(self):
        """8.1.2 and 6.1.13: a "this challenge" grant of a keyword without +N next to a longer grant of it
        ceases to exist; `expiry()` raised KeyError on it. Evasive "this turn" and Evasive "this challenge"
        on Abigail & Amelia - Gossiping Geese, in either order: the challenge row loses Evasive, the turn row
        keeps it. Next to Robin Hood - Unrivaled Archer's GOOD SHOT ("During your turn, this character gains
        Evasive", a static that lasts until this turn ends, 6.1.13.1), a "this challenge" Evasive ends sooner,
        so it ceases to exist too."""
        e=self.e
        for first,second in (('this_turn','this_challenge'),('this_challenge','this_turn')):
            s=self.scenario([[{'card':self.geese,'dry':True}],[]])
            geese=s.players[0].board[0]
            e.add_timed(s,0,geese,{'duration':first,'keywords':{'Evasive':1}})
            e.add_timed(s,0,geese,{'duration':second,'keywords':{'Evasive':1}})
            e.settle_keywords(s)
            rows={r['expires_phase']:r for r in s.timed if r['target']==geese.uid}
            self.assertNotIn('Evasive',rows['challenge']['keywords'],f'{first} then {second}: the shorter grant ceases to exist')
            self.assertIn('Evasive',rows['end']['keywords'],f'{first} then {second}: the longer one applies')
            self.assertIn('Evasive',e.keywords(s,geese))

        s=self.scenario([[{'card':self.robin,'dry':True}],[]])
        robin=s.players[0].board[0]
        e.add_timed(s,0,robin,{'duration':'this_challenge','keywords':{'Evasive':1}})
        e.settle_keywords(s)
        row=next(r for r in s.timed if r['target']==robin.uid)
        self.assertNotIn('Evasive',row['keywords'],'it ends before GOOD SHOT does (this turn)')
        self.assertIn('Evasive',e.keywords(s,robin),'GOOD SHOT still gives Evasive')


if __name__=='__main__':
    unittest.main()
