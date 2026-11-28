"""Unit port-A18 (known issue A18): Mirabel Madrigal - Family Guardian readies the character the damage
was removed from.

Rules references are to references/rules-2026-10.txt. MIRACULOUS PROTECTION's current text (1.1.5):
"Whenever you remove damage from one of your characters, you may ready them. If you do, they can't
quest or challenge for the rest of this turn." "Them" refers back to the one character the trigger
names, the character the damage was removed from (6.1.11: text refers back "to something specific
mentioned earlier in the text"), not to Mirabel. The "may" is the choice of the ready (6.1.4), and the
restriction follows only a ready that happened (6.1.5.1; on main since 9a6b7fb, docs/RULES-DECISIONS.md
section 4). event_patterns.py `_event_body` had no pattern for this body, so the generic compile read
"ready them" as Mirabel herself (`selector` `self: true`); it now compiles `ref: event_subject`.
"""
import unittest

import test_resolution
from event_patterns import compile_event_pattern
from rules_catalog import compile_catalog, compile_effect

TEXT=("Whenever you remove damage from one of your characters, you may ready them. "
      "If you do, they can't quest or challenge for the rest of this turn.")
PROGRAM=[{'op':'ready','ref':'event_subject','no_quest':True,'no_challenge':True,'restriction_conditional':True}]


class PortA18Checks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def ability(self,text,card='hero'):
        effect=compile_event_pattern({'type':'triggered','effect':text})
        self.assertIsNotNone(effect,text)
        self.e.cards[card]['effects']=[effect]

    def settle(self,s,accept=True):
        for _ in range(30):
            if not (s.bag or s.pending or s.selection):
                return s
            acts=self.e.legal_actions(s)
            s=self.e.step(s,next((a for a in acts if (a.get('accept') is not False and not a.get('skip')) == accept),acts[0]))
        self.fail('did not settle')

    def quests(self,s):
        return sorted(self.e.find(s,a['source'])[1].card for a in self.e.legal_actions(s) if a['kind']=='quest')

    def test_mirabel_family_guardian_readies_the_character_damage_was_removed_from(self):
        """Mirabel Madrigal - Family Guardian, MIRACULOUS PROTECTION: "Whenever you remove damage from
        one of your characters, you may ready them. If you do, they can't quest or challenge for the
        rest of this turn." "Them" is the healed character (6.1.11), not Mirabel: it is readied and
        restricted (6.1.4, 6.1.5.1), and Mirabel, here the card 'hero', is left as she was. The program
        readied Mirabel: a ready Mirabel was not readied, so nothing happened, and an exerted Mirabel
        was readied and restricted, while the healed character stayed exerted either way."""
        self.assertEqual(compile_event_pattern({'type':'triggered','effect':TEXT})['operations'],PROGRAM)
        guardian=next(d for d in compile_catalog()['definitions'].values() if d['label']=='Mirabel Madrigal - Family Guardian')
        self.assertEqual([op for effect in guardian['effects'] for op in effect['operations']],PROGRAM,
                         'the catalog compiles the card\'s current text the same way')
        self.ability(TEXT)
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Remove up to 2 damage from chosen character.'})])
        for hero_ready in (True,False):
            s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','ready':hero_ready,'dry':True},
                                                           {'card':'other','ready':False,'dry':True,'damage':3}],[]])
            s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
            s=self.e.step(s,{'kind':'resolve_action','target':2,'amount':2})
            s=self.settle(s)
            hero,other=s.players[0].board
            self.assertEqual((other.damage,other.ready,other.no_quest,other.no_challenge),(1,True,True,True),f'Mirabel ready: {hero_ready}')
            self.assertEqual((hero.ready,hero.no_quest,hero.no_challenge),(hero_ready,False,False),f'Mirabel ready: {hero_ready}')
            self.assertEqual(self.quests(s),['hero'] if hero_ready else [],f'Mirabel ready: {hero_ready}')


if __name__=='__main__':
    unittest.main()
