"""Unit replacement_occasion_spent (known issue B01): when two different damage replacements can both
replace one damage event, that event uses up both, whichever one the affected player applies.

Rules references are to references/rules-2026-10.txt; the cards' current text governs (1.1.5).
Lilo - Bundled Up, EXTRA LAYERS: "During each opponent's turn, the first time this character would
take damage, she takes no damage instead." Rapunzel - Ready for Adventure, ACT OF KINDNESS: "Whenever
one of your characters is chosen for Support, until the start of your next turn, the next time they
would be dealt damage they take no damage instead." When both can apply to the same event, Lilo's
player chooses one (6.5.7, 6.5.7.2). Each text names one occasion (1.2.1), and this event is that
occasion for both: the first time she would take damage this opponent's turn, and the next time she
would be dealt damage after the barrier was made. Replacement effects "wait for the stated condition
to occur" (6.5.1), and it occurred, whichever was applied. The official Winterspell Q&A on Lilo -
Bundled Up (1.1.4; references/winterspell-set-notes.txt): "It applies only the first time that she
would take damage during each opponent's turn. It doesn't apply to damage she would take after that."
6.5.7.3 only asks whether the other also applies to the modified event (it can't: no damage is dealt
now); it gives the other no later occasion. damage_rules.py `_apply_damage_replacement` used up only
the chosen one, so the other replaced her next damage that turn. These tests use real catalog cards.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class ReplacementOccasionSpentChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.lilo=cls.by['Lilo - Bundled Up']
        cls.rapunzel=cls.by['Rapunzel - Ready for Adventure']
        cls.abigail=cls.by['Abigail Callaghan - Seasoned Test Pilot']
        cls.big_nose=cls.by['Big Nose - Lovesick Poet']
        cls.piercing=cls.by['Piercing Attack']
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s):
        return self.e.legal_actions(s)

    def settle(self,s,prefer=None):
        for _ in range(60):
            acts=self.acts(s)
            if not (s.selection or s.bag or s.pending or any(a['kind']=='resolve_action' for a in acts)):
                return s
            s=self.e.step(s,(prefer(acts) if prefer else None) or acts[0])
        self.fail('did not settle')

    def lilo_dmg(self,s):
        seat,lilo=self.e.find(s,3)
        self.assertEqual((seat,self.e.cards[lilo.card]['label']),(1,'Lilo - Bundled Up'))
        return lilo.damage

    def support_lilo(self,s,lilo_quests):
        """Lilo's player's turn: Rapunzel quests and Lilo is chosen for Support (her barrier)."""
        e=self.e
        if lilo_quests:
            s=e.step(s,{'kind':'quest','source':3})
        s=e.step(s,{'kind':'quest','source':4})
        s=self.settle(s,lambda acts:next((a for a in acts if a.get('target')==3),None))
        self.assertEqual([(r.get('target'),r.get('damage_replacement')) for r in s.timed],[(3,'next_dealt_prevention')],
                         'ACT OF KINDNESS: Lilo was chosen for Support')
        return s

    def board(self,hand=(),ink=0):
        """Uids: 1 Abigail Callaghan - Seasoned Test Pilot, 2 Big Nose - Lovesick Poet (the
        opponent's), 3 Lilo - Bundled Up, 4 Rapunzel - Ready for Adventure; Lilo's player's turn."""
        s=self.e.scenario(hands=[[],list(hand)],
                          boards=[[{'card':self.abigail,'dry':True},{'card':self.big_nose,'dry':True}],
                                  [{'card':self.lilo,'dry':True},{'card':self.rapunzel,'dry':True}]],
                          decks=[[self.filler]*6,[self.filler]*6],ink=(0,ink))
        s.active=1
        return s

    def challenged_with_both(self):
        """Lilo quests, Rapunzel chooses her for Support; in the opponent's turn Abigail challenges
        her: both EXTRA LAYERS and the barrier can replace that damage, and her player chooses
        (6.5.7.2)."""
        e=self.e
        s=self.support_lilo(self.board(),lilo_quests=True)
        s=self.settle(e.step(s,{'kind':'end'}))
        self.assertEqual(s.active,0)
        s=e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual((s.selection['kind'],s.selection['player']),('damage_replacement',1),"Lilo's player chooses")
        self.assertEqual(sorted(o['replacement'] for o in s.selection['options']),
                         ['first_damage_prevention','next_dealt_prevention'])
        return s

    def choose(self,s,name):
        index=next(i for i,o in enumerate(s.selection['options']) if o['replacement']==name)
        return self.settle(self.e.step(s,{'kind':'vm_damage_replacement','index':index}))

    def test_choosing_the_barrier_uses_up_extra_layers_too(self):
        """Lilo - Bundled Up's EXTRA LAYERS and Rapunzel - Ready for Adventure's barrier on the first
        challenge of the opponent's turn: her player applies the barrier and she takes no damage. That
        was the first time she would take damage this turn (6.5.1; the Winterspell Q&A on Lilo -
        Bundled Up), so Big Nose - Lovesick Poet's challenge later that turn deals her its 1 damage."""
        s=self.choose(self.challenged_with_both(),'next_dealt_prevention')
        self.assertEqual(self.lilo_dmg(s),0,'the barrier replaced the first damage')
        s=self.settle(self.e.step(s,{'kind':'challenge','source':2,'target':3}))
        self.assertIsNone(s.selection)
        self.assertEqual(self.lilo_dmg(s),1,'EXTRA LAYERS was used up by the first event: "It doesn\'t apply to damage she would take after that"')

    def test_choosing_extra_layers_uses_up_the_barrier_too(self):
        """The same, with EXTRA LAYERS applied: the first challenge was also "the next time they would
        be dealt damage" for Rapunzel - Ready for Adventure's barrier (6.5.1, 1.2.1), so Big Nose -
        Lovesick Poet's challenge later that turn deals Lilo - Bundled Up its 1 damage."""
        s=self.choose(self.challenged_with_both(),'first_damage_prevention')
        self.assertEqual(self.lilo_dmg(s),0,'EXTRA LAYERS replaced the first damage')
        self.assertFalse(s.timed,'the barrier is used up')
        s=self.settle(self.e.step(s,{'kind':'challenge','source':2,'target':3}))
        self.assertIsNone(s.selection)
        self.assertEqual(self.lilo_dmg(s),1,'the barrier was used up by the first event')

    def test_the_barrier_alone_applies_once_in_lilos_own_turn(self):
        """Control: in Lilo - Bundled Up's own turn EXTRA LAYERS can't apply ("During each opponent's
        turn"), so only Rapunzel - Ready for Adventure's barrier replaces the first Piercing Attack,
        with no choice (6.5.7 needs several replacements). It is used up: the second banishes her."""
        e=self.e
        s=self.support_lilo(self.board(hand=(self.piercing,self.piercing),ink=4),lilo_quests=False)
        on_lilo=lambda acts:next((a for a in acts if a.get('target')==3),None)
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(s,on_lilo)
        self.assertEqual(self.lilo_dmg(s),0,'the barrier replaced the damage')
        self.assertFalse(s.timed,'the barrier is used up')
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(s,on_lilo)
        self.assertIn(self.lilo,s.players[1].discard,'the second Piercing Attack banishes her (2 damage, 2 willpower)')


if __name__=='__main__':
    unittest.main()
