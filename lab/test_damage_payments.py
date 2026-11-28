"""Damage modifiers are prepared before sequential ink/banish payments (6.7.2.2)."""
import unittest

import test_resolution
from rules_catalog import compile_effect


class DamagePaymentChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.cards['item']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a character, you may pay 1 ⬡ and banish this item to deal 2 damage to chosen character.'})]
        self.assertIsNotNone(self.e.cards['item']['effects'][0])
        self.e.cards['hero']['cost']=0

    def trigger(self,s):
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,{'kind':'resolve','index':0,'target':None})

    def test_damage_is_prepared_before_drop_payment_removes_resist(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'While you have an ink drop, this character gains Resist +1.'})]
        s=self.e.scenario(boards=[['item'],[]],hands=[['hero'],[]]);s.players[0].ink_drops=1
        s=self.trigger(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_pay','target':2,'drops':1}])
        s=self.e.step(s,{'kind':'vm_damage_pay','target':2,'drops':1})
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertEqual(s.players[0].discard,['item'])
        self.assertEqual(s.players[0].board[0].card,'hero')
        self.assertEqual(s.players[0].board[0].damage,1)
        self.assertNotIn('Resist',self.e.keywords(s,s.players[0].board[0]))
        dealt=next(r for r in s.history if r['event']=='damage_dealt')
        # The amount dealt is the total after the Resist it had when prepared (1.9.4.3, 6.7.2.2).
        self.assertEqual((dealt['amount'],dealt['taken_amount'],dealt['damage_source_type']),(1,1,'Item'))

    def test_payment_uses_either_ink_or_drop_and_blocks_other_turn_actions(self):
        s=self.e.scenario(boards=[['item'],[]],hands=[['hero'],[]],ink=(1,0));s.players[0].ink_drops=1
        s=self.trigger(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_pay','target':2},{'kind':'vm_damage_pay','target':2,'drops':1}])
        ink=self.e.step(s,{'kind':'vm_damage_pay','target':2})
        self.assertEqual((ink.players[0].ready_ink,ink.players[0].ink_drops),(0,1))
        drops=self.e.step(s,{'kind':'vm_damage_pay','target':2,'drops':1})
        self.assertEqual((drops.players[0].ready_ink,drops.players[0].ink_drops),(1,0))

    def test_unaffordable_or_departed_source_cannot_pay_partial_sequence(self):
        s=self.e.scenario(boards=[['item'],[]],hands=[['hero'],[]])
        s=self.trigger(s)
        self.assertIsNone(s.selection)
        self.assertEqual([b.card for b in s.players[0].board],['item','hero'])
        self.assertEqual(s.players[0].discard,[])
        s=self.e.scenario(boards=[['item'],[]],hands=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.e._remove(s,0,s.players[0].board[0],'hand')
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].ready_ink,1)
        self.assertEqual(s.players[0].board[0].damage,0)

    def test_optional_whole_sequence_may_be_declined_without_any_payment(self):
        s=self.e.scenario(boards=[['item'],[]],hands=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'skip':True})
        self.assertEqual(s.players[0].ready_ink,1)
        self.assertEqual([b.card for b in s.players[0].board],['item','hero'])
        self.assertEqual(s.players[0].discard,[])


if __name__=='__main__':
    unittest.main()
