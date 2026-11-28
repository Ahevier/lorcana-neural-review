"""Unit ready_step_order (OQ-6; RULES-CHECK B36; known issue B07): the Ready step readies the active
player's cards first, and only then do effects that apply "during your turn" start applying, while a
restriction that already applies ("can't ready at the start of their next turn") holds while the
cards ready.

Rules references are to references/rules-2026-10.txt, the numbered procedure of the Ready step:
3.2.1.1 "The active player readies all their cards in play and in their inkwell." 3.2.1.2 "Effects
that apply 'during your turn' start applying." 3.2.1.3 "Effects that end at 'the start of your turn'
or at 'the start of your next turn' end." 3.2.1.4 "Triggered abilities that happen 'at the start of
your turn' or that occur at any time during the Ready step are added to the bag but don't yet
resolve." The glossary's "Ready step" lists the same activities without setting another order. The
order is rules-derived from the numbered procedure (OQ-6, answer A), not a publisher ruling.

The Python engine already follows it: `_finish_end` readies in the 'ready' stage, where
`turn_effects_active` is false, so neither "during your turn" conditions (`during_turn`) nor rows
waiting for "their next turn" (`timed_for`, `target_next_turn`) apply; `finish_ready_step` then
starts them ('ready_complete'), ends the "start of your next turn" rows and the 'ready' rows
(`target_next_ready`, which applied only in the 'ready' stage), and adds the start-of-turn triggers.
These tests pin that; they pass on main. Rust needed the fix (engine-rs
crates/engine/tests/fix_ready_step_order.rs). No Core card makes a "during their next turn" effect
that stops readying, so those rows are built with `add_timed`; Marshmallow - Cranky Climber's capped
readying makes the order visible with Core cards alone. Real catalog cards, compiled from the current
compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class ReadyStepOrderChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.geese=cls.by['Abigail & Amelia - Gossiping Geese']
        cls.filler=cls.by["Hen Wen's Visions"]
        cls.marshmallow=cls.by['Marshmallow - Cranky Climber']
        cls.robin=cls.by['Robin Hood - Unrivaled Archer']
        cls.stuck=cls.by["I'm Stuck!"]

    def settle(self,s):
        """Resolve pending choices and the bag by taking the first legal action each time."""
        for _ in range(40):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def end_turn(self,s):
        return self.settle(self.e.step(s,{'kind':'end'}))

    def quests(self,s,uid):
        return any(a['kind']=='quest' and a['source']==uid for a in self.e.legal_actions(s))

    def scenario(self,boards,hands=None,ink=(0,0)):
        return self.e.scenario(hands=hands,boards=boards,decks=[[self.filler]*8,[self.filler]*8],ink=ink)

    def perm(self,s,seat,uid):
        return next(b for b in s.players[seat].board if b.uid==uid)

    def test_a_during_their_next_turn_ready_restriction_starts_after_the_readying(self):
        """3.2.1.1 before 3.2.1.2. A "during their next turn" effect (`target_next_turn`) that would stop
        readying starts only after the readying: Abigail & Amelia - Gossiping Geese, exerted, readies in
        her player's Ready step; then the effect applies for the rest of that turn (it also forbids
        questing) and ends with it."""
        e=self.e
        s=self.scenario([[{'card':self.geese,'dry':True,'ready':False}],[]])
        geese=s.players[0].board[0]
        e.add_timed(s,1,geese,{'duration':'target_next_turn','restrictions':{'ready':True,'quest':True}})
        s=self.end_turn(s)
        self.assertFalse(self.perm(s,0,geese.uid).ready,'the effect waits for her player\'s turn')
        s=self.end_turn(s)
        self.assertEqual((s.turn,s.active,s.phase),(3,0,'main'))
        self.assertTrue(self.perm(s,0,geese.uid).ready,'she readied before the effect started applying (3.2.1.1, then 3.2.1.2)')
        self.assertFalse(self.quests(s,geese.uid),'the effect applies for the rest of that turn')
        s=self.end_turn(self.end_turn(s))
        self.assertTrue(self.quests(s,geese.uid),'it ended with that turn')

    def test_im_stuck_holds_through_the_readying(self):
        """I'm Stuck!: "Chosen exerted character can't ready at the start of their next turn." This is
        not an effect that starts applying "during your turn" (3.2.1.2): by its own text it is about the
        readying at the start of that turn, so it holds while the cards ready (3.2.1.1). The opposing
        exerted character stays exerted in its player's Ready step, and the next Ready step readies it."""
        e=self.e
        s=self.scenario([[],[{'card':self.geese,'dry':True,'ready':False}]],hands=[[self.stuck],[]],ink=(1,0))
        target=s.players[1].board[0]
        play=next(a for a in e.legal_actions(s) if a['kind']=='play' and a['index']==0)
        s=e.step(s,play)
        choice=next(a for a in e.legal_actions(s) if a.get('target')==target.uid)
        s=self.settle(e.step(s,choice))
        s=self.end_turn(s)
        self.assertEqual((s.turn,s.active,s.phase),(2,1,'main'))
        self.assertFalse(self.perm(s,1,target.uid).ready,"it can't ready at the start of its player's next turn")
        s=self.end_turn(self.end_turn(s))
        self.assertTrue(self.perm(s,1,target.uid).ready,'the restriction ended with that Ready step')

    def test_a_capped_readying_offers_a_character_whose_next_turn_effect_has_not_started(self):
        """Choosing which character readies under Marshmallow - Cranky Climber's cap is part of the
        readying (3.2.1.1), so a "during their next turn" effect that would stop readying hasn't started
        (3.2.1.2): the character it names is offered with the other one, readies once chosen, and then
        the effect applies (no quest)."""
        e=self.e
        s=self.e.scenario(boards=[[{'card':self.marshmallow,'dry':True}],
                                  [{'card':self.geese,'dry':True,'ready':False},{'card':self.geese,'dry':True,'ready':False}]],
                          decks=[[self.filler]*8,[self.filler]*8])
        a,b=s.players[1].board
        e.add_timed(s,0,a,{'duration':'target_next_turn','restrictions':{'ready':True,'quest':True}})
        s=self.settle(e.step(s,{'kind':'quest','source':s.players[0].board[0].uid}))
        s=e.step(s,{'kind':'end'})
        self.assertEqual(s.starting_stage,'ready','still readying')
        self.assertEqual(sorted(x['target'] for x in e.legal_actions(s)),sorted([a.uid,b.uid]),'both may ready')
        s=self.settle(e.step(s,{'kind':'vm_applied_ready','target':a.uid}))
        self.assertTrue(self.perm(s,1,a.uid).ready,'the chosen one readies')
        self.assertFalse(self.perm(s,1,b.uid).ready,'only one readies')
        self.assertFalse(self.quests(s,a.uid),'then the effect applies')

    def test_during_your_turn_statics_start_after_the_readying(self):
        """Robin Hood - Unrivaled Archer, GOOD SHOT: "During your turn, this character gains Evasive."
        An effect that applies "during your turn" starts applying after the readying (3.2.1.2): while
        Marshmallow - Cranky Climber's capped readying waits for its player's choice (3.2.1.1) Robin
        Hood doesn't have Evasive, and once the readying is done he has it (6.1.13.1)."""
        e=self.e
        s=self.e.scenario(boards=[[{'card':self.marshmallow,'dry':True}],
                                  [{'card':self.robin,'dry':True,'ready':False},{'card':self.geese,'dry':True,'ready':False}]],
                          decks=[[self.filler]*8,[self.filler]*8])
        robin,other=s.players[1].board
        self.assertNotIn('Evasive',e.keywords(s,robin),"not his player's turn")
        s=self.settle(e.step(s,{'kind':'quest','source':s.players[0].board[0].uid}))
        s=e.step(s,{'kind':'end'})
        self.assertEqual((s.active,s.starting_stage),(1,'ready'),'his player chooses which character readies')
        self.assertNotIn('Evasive',e.keywords(s,self.perm(s,1,robin.uid)),
                         "the readying isn't done, so GOOD SHOT doesn't apply yet (3.2.1.1, then 3.2.1.2)")
        s=self.settle(e.step(s,{'kind':'vm_applied_ready','target':other.uid}))
        self.assertFalse(self.perm(s,1,robin.uid).ready,'only the chosen one readied')
        self.assertIn('Evasive',e.keywords(s,self.perm(s,1,robin.uid)),"after the readying, during his player's turn")


if __name__=='__main__':
    unittest.main()
