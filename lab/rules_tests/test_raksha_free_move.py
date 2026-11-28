"""Unit raksha_free_move (known issue A28, measured as B15): Raksha - Fearless Mother's discount on a
move that already costs 0 takes nothing off, so it doesn't use up ON PATROL.

Rules references are to references/rules-2026-10.txt; the decision is engine-rs
docs/RULES-DECISIONS.md section 16. ON PATROL reads: "Once during your turn, you may pay 1 ⬡ less to
move this character to a location." That is a payment modifier: "A cost can't be changed; however, the
total amount paid can be affected. [...] payment modifiers [...] affect only the amount paid" (1.5.4),
and "The total move cost is the chosen location's move cost or alternate cost plus any payment
modifiers" (4.7.3.3). On a move whose total is already 0 the discount lowers nothing: it would resolve
with no effect, so the ability isn't fully resolved (6.1.1) and its once is still open (6.1.13.2: it
"checks to see if it has fully resolved previously"). A move that is free by an alternate cost never
reaches the payment modifiers at all (4.7.3.2: the player "ignores all other costs").

static_rules.py `move_payment_options` used to offer the free move twice, the second time with
`move_discounts`, which spent ON PATROL (`consume_move_discounts`), so a later move that turn cost
1 ⬡ more. Real catalog cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class RakshaFreeMoveChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.raksha=cls.by['Raksha - Fearless Mother']
        cls.agrabah=cls.by['Agrabah - Marketplace']
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def moves(self,s,target):
        return [a for a in self.e.legal_actions(s) if a['kind']=='move' and a['target']==target]

    def settle(self,s):
        """Resolve what the move set off (Ring of Stones - Place of Legends' PART THE VEIL) by taking
        the first legal action each time."""
        for _ in range(20):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def free_move_then_agrabah(self,free,ready):
        """Raksha - Fearless Mother with 1 ready ink moves to `free` (a move that costs 0), then on to
        Agrabah - Marketplace (move cost 1) the same turn. `ready`: Raksha starts ready."""
        e=self.e
        self.assertEqual(e.cards[self.agrabah]['move_cost'],1)
        s=e.scenario(boards=[[{'card':self.raksha,'dry':True,'ready':ready},free,self.agrabah],[]],
                     decks=[[self.filler]*3,[self.filler]*3],ink=(1,0))
        raksha,place,agrabah=s.players[0].board
        label=e.cards[free]['label']
        self.assertEqual(e.move_cost(s,0,raksha,place),0,label)
        self.assertEqual(self.moves(s,place.uid),[{'kind':'move','source':raksha.uid,'target':place.uid}],
                         f'{label}: the move costs 0 with ON PATROL or without, so it is offered once, with no discount')
        s=self.settle(e.step(s,{'kind':'move','source':raksha.uid,'target':place.uid}))
        raksha=s.players[0].board[0]
        self.assertEqual(raksha.location,place.uid,label)
        self.assertEqual(s.players[0].ready_ink,1,f'{label}: for 0 ⬡')
        self.assertTrue(e.optional_move_discounts(s,0,raksha),f'{label}: ON PATROL is still open (6.1.13.2)')
        discounted={'kind':'move','source':raksha.uid,'target':agrabah.uid,'move_discounts':[0]}
        self.assertEqual(self.moves(s,agrabah.uid),[{'kind':'move','source':raksha.uid,'target':agrabah.uid},discounted],
                         f'{label}: 1 ⬡, or 0 with ON PATROL')
        s=self.settle(e.step(s,discounted))
        self.assertEqual(s.players[0].board[0].location,agrabah.uid,label)
        self.assertEqual(s.players[0].ready_ink,1,f'{label}: ON PATROL took the 1 ⬡ off')

    def test_raksha_on_patrol_is_not_spent_on_a_move_that_already_costs_0(self):
        """Raksha - Fearless Mother, ON PATROL (1.5.4, 4.7.3.3, 6.1.1, 6.1.13.2; RULES-DECISIONS section
        16): on a move to Carl's House - Flying High (printed move cost 0) the discount lowers nothing, so
        it isn't offered and ON PATROL stays open for the move on to Agrabah - Marketplace, which then
        costs 0. The same for a move that is free by its alternate cost, Ring of Stones - Place of
        Legends' "Your exerted characters can move here for free" (4.7.3.2)."""
        self.free_move_then_agrabah(self.by["Carl's House - Flying High"],True)
        self.free_move_then_agrabah(self.by['Ring of Stones - Place of Legends'],False)

    def test_raksha_on_patrol_is_offered_and_spent_on_a_move_it_lowers(self):
        """Control: Raksha - Fearless Mother, ON PATROL, on a move to Beast's Castle - Overrun by the Vine
        (move cost 2): the discount lowers the amount paid from 2 to 1 (1.5.4, 4.7.3.3), so it is
        offered, and taking it spends ON PATROL for the turn (6.1.13.2): the move on to Agrabah -
        Marketplace costs its full 1 ⬡."""
        e=self.e
        castle=self.by["Beast's Castle - Overrun by the Vine"]
        self.assertEqual(e.cards[castle]['move_cost'],2)
        s=e.scenario(boards=[[self.raksha,castle,self.agrabah],[]],decks=[[self.filler]*3,[self.filler]*3],ink=(2,0))
        raksha,place,agrabah=s.players[0].board
        discounted={'kind':'move','source':raksha.uid,'target':place.uid,'move_discounts':[0]}
        self.assertEqual(self.moves(s,place.uid),[{'kind':'move','source':raksha.uid,'target':place.uid},discounted],
                         '2 ⬡, or 1 with ON PATROL')
        s=e.step(s,discounted)
        self.assertEqual(s.players[0].ready_ink,1,'paid 2 - 1')
        self.assertEqual(self.moves(s,agrabah.uid),[{'kind':'move','source':raksha.uid,'target':agrabah.uid}],
                         'ON PATROL is spent for this turn')
        s=e.step(s,{'kind':'move','source':raksha.uid,'target':agrabah.uid})
        self.assertEqual(s.players[0].board[0].location,agrabah.uid)
        self.assertEqual(s.players[0].ready_ink,0,'the full 1 ⬡')


if __name__=='__main__':
    unittest.main()
