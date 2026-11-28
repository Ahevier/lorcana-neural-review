"""The covered card's play triggers are preserved by official rule 4.3.4.2."""
import unittest

import test_resolution
from rules_catalog import compile_effect


class ShiftObserverChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def test_base_observes_other_card_shifted_onto_it(self):
        ability=compile_effect({'type':'triggered','effect':'Whenever you play another Hero character, gain 1 lore.'})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]
        self.e.cards['shift']['classifications']=['Hero']
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        original=s.players[0].board[0].card.instance
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.bag[0]['card'],'hero')
        self.assertEqual(s.bag[0]['effect']['event_context']['source_instance'],original)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.players[0].lore,1)

    def test_old_self_play_does_not_fire_again_and_new_self_play_does(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, gain 1 lore.'})]
        self.e.cards['shift']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, gain 2 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.bag[0]['card'],'shift')
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.players[0].lore,2)

    def test_new_own_other_play_trigger_is_not_its_covered_card_trigger(self):
        self.e.cards['shift']['classifications']=['Hero']
        self.e.cards['shift']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play another Hero character, gain 1 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(s.bag,[])


if __name__=='__main__':
    unittest.main()
