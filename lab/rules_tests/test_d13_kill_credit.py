"""Unit d13_kill_credit (issue D13, item 1 of its nine): kill credit for ability damage.

Rule 1.8.1.4 (references/rules-2026-10.txt): "If a character or location has damage equal to or
greater than its Willpower, that character or location is banished. A character or location banished
as a result of taking damage from a character in a challenge since the last game state check or as a
result of taking damage from a character's ability since the last game state check is considered
banished by that character." The engine credited only challenge damage (`damage_pending`). Now
damage_rules.py `_continue_damage_batch` records the character whose ability put damage on a card
(`State.damage_credit`), engine.py `_check` reads it once per check and batch_rules.py `remove_batch`
credits it.

"Whenever this character banishes another character in a challenge" (and "one of your characters"):
rule 4.6.2, "If an ability or effect refers to a character 'in a challenge,' it's referring only to
one of the characters in the current challenge"; the glossary (challenging/challenged character):
both "are considered 'in a challenge' for the duration of the challenge"; rule 4.6.9, example B: a
combatant an ability banishes while the challenge goes on is banished in a challenge. So a combatant
banished by the other combatant's ability's damage was banished by that character in a challenge.
Rule 6.1.6's example (Mulan - Imperial Soldier must banish "a character other than herself because of
'another'") reads the same way: only an ability could make her banish herself in a challenge.

No Core card reaches the new credit: every Core "banishes another character in a challenge" ability
reads "During your turn", and no Core character's ability damages the other combatant during its own
player's challenge (Merida - Gifted Archer's FIERCE PROTECTION damages the challenger in the
opponent's turn). So the credit is pinned with a synthetic listener: The Sword of Hercules'
HAND-TO-HAND without its "During your turn", in a copy of the compiled catalog. No Core card reads a
banish credited outside a challenge, so no new event is added. Card texts are the current ones in
data/allCards.json (1.1.5). The Rust side is engine-rs crates/engine/tests/fix_d13_kill_credit.rs.
"""
import copy
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class KillCreditChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog=compile_catalog()
        by={}
        for cid,c in catalog['definitions'].items():
            by.setdefault(c['label'],cid)
        cls.by=by
        cls.e=Engine(catalog)
        # The synthetic listener: HAND-TO-HAND ("During your turn, whenever one of your characters
        # banishes another character in a challenge, gain 1 lore.") with no "During your turn".
        edited=copy.deepcopy(catalog)
        listeners=[effect['listen'] for effect in edited['definitions'][by['The Sword of Hercules']]['effects']
                   if 'banish_in_challenge' in effect.get('listen',{}).get('events',[])]
        assert len(listeners)==1 and listeners[0].get('during')=='own', listeners
        del listeners[0]['during']
        cls.any_turn=Engine(edited)

    def settle_accepting(self,e,s):
        """Resolve the bag and choices, accepting every "you may" (the first action not skipping)."""
        for _ in range(40):
            if not (s.selection or s.bag or s.pending):
                return s
            actions=e.legal_actions(s)
            s=e.step(s,next((a for a in actions if not a.get('skip') and a['kind']!='decline'),actions[0]))
        self.fail('did not settle')

    def scenario(self,e,boards,hands=None,ink=(0,0)):
        filler=self.by["Hen Wen's Visions"]
        return e.scenario(hands=hands,boards=boards,decks=[[filler]*8,[filler]*8],ink=ink)

    def challenge(self,e,s,attacker,defender):
        action=next(a for a in e.legal_actions(s) if a['kind']=='challenge' and a['source']==attacker and a['target']==defender)
        return self.settle_accepting(e,e.step(s,action))

    def labels(self,e,s,seat):
        return sorted(e.cards[b.card]['label'] for b in s.players[seat].board)

    def test_merida_banishes_the_challenger_with_her_ability_in_the_challenge(self):
        """1.8.1.4, second clause, in a challenge. Simba - Scrappy Cub (1 Willpower, no abilities)
        challenges Merida - Gifted Archer, FIERCE PROTECTION: "While this character is exerted, whenever
        an opposing character challenges, you may deal 1 damage to the challenging character." Simba is
        banished at the game state check after it resolves, while both are in the challenge (4.6.5,
        4.6.2): Merida banished him in a challenge, and the synthetic HAND-TO-HAND of her player gains
        1 lore. Before the fix nobody was credited. The challenge ends with Simba out of it (4.6.9)."""
        e=self.any_turn
        s=self.scenario(e,[[{'card':self.by['Simba - Scrappy Cub'],'dry':True}],
                           [{'card':self.by['Merida - Gifted Archer'],'dry':True,'ready':False},{'card':self.by['The Sword of Hercules']}]])
        simba,merida=s.players[0].board[0].uid,s.players[1].board[0].uid
        s=self.challenge(e,s,simba,merida)
        self.assertEqual(self.labels(e,s,0),[],'FIERCE PROTECTION banished Simba')
        self.assertEqual([b.damage for b in s.players[1].board if b.uid==merida],[0],'no Challenge Damage step (4.6.9)')
        self.assertEqual([p.lore for p in s.players],[0,1],'Merida banished Simba in a challenge: HAND-TO-HAND')
        self.assertEqual(s.damage_credit,{},'the check read and emptied the record')

    def test_current_behaviour_a_banisher_outside_the_challenge_is_not_credited_in_it(self):
        """The open question kept as the engines had it (current behaviour, not a rules result): the
        text doesn't say whether "banishes another character in a challenge" needs the banisher in the
        challenge. Merida - Gifted Archer is exerted but not challenged; Simba - Scrappy Cub challenges
        Flounder - Voice of Reason, and FIERCE PROTECTION banishes Simba. HAND-TO-HAND doesn't trigger."""
        e=self.any_turn
        s=self.scenario(e,[[{'card':self.by['Simba - Scrappy Cub'],'dry':True}],
                           [{'card':self.by['Merida - Gifted Archer'],'dry':True,'ready':False},
                            {'card':self.by['Flounder - Voice of Reason'],'dry':True,'ready':False},
                            {'card':self.by['The Sword of Hercules']}]])
        simba,flounder=s.players[0].board[0].uid,s.players[1].board[1].uid
        s=self.challenge(e,s,simba,flounder)
        self.assertEqual(self.labels(e,s,0),[],'FIERCE PROTECTION banished Simba')
        self.assertEqual([p.lore for p in s.players],[0,0],'Merida was not in the challenge (current behaviour)')

    def test_control_challenge_damage_still_credits_the_other_combatant(self):
        """Control, 1.8.1.4's first clause unchanged: Robin Hood - Champion of Sherwood (3 Strength),
        SKILLED COMBATANT: "During your turn, whenever this character banishes another character in a
        challenge, gain 2 lore." His challenge damage banishes Flounder - Voice of Reason (2 Willpower)."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Robin Hood - Champion of Sherwood'],'dry':True}],
                           [{'card':self.by['Flounder - Voice of Reason'],'dry':True,'ready':False}]])
        s=self.challenge(e,s,s.players[0].board[0].uid,s.players[1].board[0].uid)
        self.assertEqual(self.labels(e,s,1),[])
        self.assertEqual(s.players[0].lore,2,'SKILLED COMBATANT')

    def test_control_tinker_bell_banishing_outside_a_challenge_is_not_in_a_challenge(self):
        """Control, 4.6.2: Tinker Bell - Giant Fairy, ROCK THE BOAT: "When you play this character, deal
        1 damage to each opposing character." It banishes Simba - Scrappy Cub, so Tinker Bell banished
        him (1.8.1.4), but no challenge is in progress: PUNY PIRATE! ("During your turn, whenever this
        character banishes another character in a challenge, you may deal 2 damage to chosen opposing
        character.") doesn't trigger, and Flounder - Voice of Reason keeps his 1 damage."""
        e=self.e
        tink=self.by['Tinker Bell - Giant Fairy']
        s=self.scenario(e,[[],[{'card':self.by['Simba - Scrappy Cub'],'dry':True},{'card':self.by['Flounder - Voice of Reason'],'dry':True}]],
                        hands=[[tink],[]],ink=(6,0))
        play=next(a for a in e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==tink)
        s=self.settle_accepting(e,e.step(s,play))
        self.assertEqual(self.labels(e,s,0),['Tinker Bell - Giant Fairy'])
        self.assertEqual([(e.cards[b.card]['label'],b.damage) for b in s.players[1].board],[('Flounder - Voice of Reason',1)],
                         'ROCK THE BOAT banished Simba; PUNY PIRATE! did not trigger')


if __name__=='__main__':
    unittest.main()
