"""Unit d13_set_step_win (known issue D13, item 2): a player who reaches 20 lore from their locations
in the Set step doesn't win before that step's triggered abilities start resolving.

Rules references are to references/rules-2026-10.txt (definitions first). Glossary, "game state
check": "This check occurs at the end of each step, after each action or ability is finished
resolving, and after each effect in the bag is finished resolving (see 1.8, 'Game State Check')."
1.8.1: "The game checks for the listed conditions at the end of every step of the Start-of-Turn
Phase, after the Challenge Declaration and Challenge Damage steps (see 4.6.4 through 4.6.6), after
every turn action is completed (see 4.1.5), after all effects from an action or ability resolve, and
when the turn ends." 1.8.1.1: "If a player has 20 or more lore, that player wins the game." 1.8.5:
"Conditions are met only when the game state check occurs." 3.2.2.2: "The active player gains lore
from locations they have in play with a ◊ characteristic. This isn't a triggered ability and doesn't
use the bag." 3.2.2.3: "The active player resolves any triggered abilities in the bag that were added
during the Set step or the Ready step." 6.7.5: "A game state check occurs after all effects of an
action or ability resolve (see 1.8.1)." 7.7.4.2: the active player "choose[s] any one of their
triggered effects and fully resolve[s] it"; 7.7.4.3: "After the effect has resolved and the game
state check has completed, the bag checks to see if there are any other triggered abilities remaining
in the bag".

So the location lore of 3.2.2.2 is none of 1.8.1's occasions and no check follows it; 3.2.2.3 is
still the Set step; the first check after the lore is the one after the first triggered ability
resolves (6.7.5, 7.7.4.3), or the one at the end of the Set step when the bag holds none. At that
check 1.8.1.1 applies: the active player wins and the bag's other abilities never resolve.

Python used to make that check too early in two places: `finish_ready_step` called `_check` right
after adding the location lore, and when a capped readying's last choice ('vm_applied_ready') ended the
Ready step, `step` made its own check after `finish_ready_step` had added the lore. Either way the win
came with the Set step's abilities still in the bag. Rust had the same gap (engine-rs
crates/engine/tests/fix_d13_set_step_win.rs).

Cards (current text, data/allCards.json): Camilo Madrigal - Prankster, MANY FORMS: "At the start of
your turn, you may choose one: • This character gets +1 ◊ this turn. • This character gains
Challenger +2 this turn." Agrabah - Marketplace: a location with 2 ◊ and no text. Marshmallow - Cranky
Climber, ICY BLAST: "Whenever this character quests, each opponent can't ready more than 1 of their
characters at the start of their next turn." Abigail & Amelia - Gossiping Geese: a character with no
text. Hen Wen's Visions only fills the decks. Real catalog cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class SetStepWinChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.camilo=cls.by['Camilo Madrigal - Prankster']
        cls.agrabah=cls.by['Agrabah - Marketplace']
        cls.marshmallow=cls.by['Marshmallow - Cranky Climber']
        cls.geese=cls.by['Abigail & Amelia - Gossiping Geese']
        cls.filler=cls.by["Hen Wen's Visions"]

    def settle(self,s):
        """Resolve pending choices and the bag by taking the first legal action each time."""
        for _ in range(40):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def at_set_step(self,cards,lore):
        """Player 0 has `cards` and Agrabah - Marketplace (2 ◊) in play and `lore` lore. Player 0 ends
        their turn, player 1 ends theirs, and player 0's next turn starts: the Ready step, then the Set
        step gains Agrabah's 2 lore (3.2.2.2). Returns at the first decision of that turn, or wherever
        the engine stopped (a win, the Main Phase)."""
        e=self.e
        board=[{'card':c,'dry':True} for c in cards]+[{'card':self.agrabah,'dry':True}]
        s=e.scenario(boards=[board,[]],decks=[[self.filler]*8,[self.filler]*8],lore=(lore,0))
        s=e.step(s,{'kind':'end'})
        self.assertEqual((s.active,s.phase,s.players[0].lore),(1,'main',lore),"player 1's turn")
        return e.step(s,{'kind':'end'})

    def camilo_lore(self,s,player=0):
        """Camilo Madrigal - Prankster's lore value per copy `player` has in play, sorted."""
        return sorted(self.e.stat(b,'lore',s) for b in s.players[player].board if b.card==self.camilo)

    def test_many_forms_is_asked_before_a_set_step_lore_win(self):
        """3.2.2.2 then 3.2.2.3, with 1.8.1's check only after the ability resolves (6.7.5, 7.7.4.3).
        Camilo Madrigal - Prankster's MANY FORMS waits in the bag when Agrabah - Marketplace's 2 lore
        take player 0 from 18 to 20 in the Set step. The game isn't won yet: player 0 is asked MANY
        FORMS' "you may choose one" exactly as when no win is in reach (16 lore). They choose "+1 ◊
        this turn"; once the ability has resolved, the check finds 20 lore and player 0 wins (1.8.1.1),
        before the Draw step (3.2.3). Python used to declare the win right after the lore, with MANY
        FORMS left in the bag."""
        e=self.e
        reference=self.at_set_step([self.camilo],16)
        s=self.at_set_step([self.camilo],18)
        self.assertIsNone(reference.winner)
        self.assertEqual(s.players[0].lore,20,"Agrabah - Marketplace's 2 lore were gained in the Set step (3.2.2.2)")
        self.assertIsNone(s.winner,'no game state check follows the location lore (1.8.1): MANY FORMS resolves first (3.2.2.3)')
        self.assertEqual(e.legal_actions(s),e.legal_actions(reference),
                         "the decision is MANY FORMS' 'you may choose one', as with no win in reach")
        # "You may": yes; then the first bullet, "This character gets +1 ◊ this turn."
        accept={'kind':'resolve','index':0,'target':None}
        plus_lore={'kind':'vm_branch','index':0}
        self.assertIn(accept,e.legal_actions(s))
        reference=e.step(e.step(reference,accept),plus_lore)
        s=e.step(s,accept)
        self.assertIn(plus_lore,e.legal_actions(s),'choose one of the two bullets')
        s=e.step(s,plus_lore)
        self.assertEqual((reference.winner,reference.phase,len(reference.players[0].hand)),(None,'main',1),
                         'with 18 lore the turn goes on to the Draw step: the actions above were all of MANY FORMS')
        self.assertEqual(s.winner,0,'the game state check after the ability resolved (6.7.5, 7.7.4.3) finds 20 lore (1.8.1.1)')
        self.assertEqual(self.camilo_lore(s),[2],'MANY FORMS resolved (+1 ◊ this turn) before the win')
        self.assertEqual(len(s.players[0].hand),0,'the game ended in the Set step: no Draw step (3.2.3)')

    def test_the_win_comes_after_the_first_set_step_ability_resolves(self):
        """The check comes after the FIRST of the Set step's triggered abilities, not before them and
        not after all of them: 7.7.4.2, the active player chooses one of their triggered abilities and
        fully resolves it; 7.7.4.3, "After the effect has resolved and the game state check has
        completed, the bag checks to see if there are any other triggered abilities remaining"; 1.8.1.1
        ends the game at that check. Two Camilo Madrigal - Prankster, so two MANY FORMS wait in the bag
        when Agrabah - Marketplace's lore takes player 0 to 20: player 0 chooses which resolves first
        (as with no win in reach) and answers its "you may choose one"; once it has resolved, player 0
        wins and the other MANY FORMS never resolves. Python used to declare the win before either was
        chosen."""
        e=self.e
        two=[self.camilo,self.camilo]
        reference=self.at_set_step(two,16)
        s=self.at_set_step(two,18)
        self.assertEqual(s.players[0].lore,20,"Agrabah - Marketplace's 2 lore were gained in the Set step (3.2.2.2)")
        self.assertIsNone(s.winner,'no game state check before the bag resolves (1.8.1, 3.2.2.3)')
        self.assertEqual(e.legal_actions(s),e.legal_actions(reference),
                         'player 0 chooses which MANY FORMS resolves first (7.7.4.2), as with no win in reach')
        self.assertEqual({a['index'] for a in e.legal_actions(s)},{0,1},'two abilities to order')
        # The first in the bag; "you may": yes; "+1 ◊ this turn".
        first={'kind':'resolve','index':0,'target':None}
        plus_lore={'kind':'vm_branch','index':0}
        reference=e.step(e.step(reference,first),plus_lore)
        s=e.step(e.step(s,first),plus_lore)
        self.assertIsNone(reference.winner)
        self.assertIn({'kind':'resolve','index':0,'skip':True},e.legal_actions(reference),
                      'with 18 lore the other MANY FORMS is asked next: the actions above were all of the first one')
        self.assertEqual(self.camilo_lore(reference),[1,2])
        self.assertEqual(s.winner,0,'the game state check after the first ability resolved (6.7.5, 7.7.4.3) finds 20 lore (1.8.1.1)')
        self.assertEqual(self.camilo_lore(s),[1,2],'only the first MANY FORMS resolved')
        self.assertEqual(len(s.players[0].hand),0,'the game ended in the Set step: no Draw step (3.2.3)')

    def test_with_nothing_in_the_bag_a_set_step_lore_win_comes_at_once(self):
        """Control: with nothing in the bag, the check at the end of the Set step (1.8.1: "at the end of
        every step of the Start-of-Turn Phase") finds the 20 lore Agrabah - Marketplace gave player 0
        (3.2.2.2), and player 0 wins at once (1.8.1.1), before the Draw step (3.2.3). It passes before
        and after the fix."""
        s=self.at_set_step([],18)
        self.assertEqual(s.players[0].lore,20)
        self.assertEqual(s.winner,0,'the check at the end of the Set step (1.8.1, 1.8.1.1)')
        self.assertEqual(len(s.players[0].hand),0,'no Draw step (3.2.3)')

    def test_after_a_capped_readying_many_forms_is_asked_before_the_win(self):
        """The same when the Ready step ends with a capped readying's last choice. Marshmallow - Cranky
        Climber, ICY BLAST: "Whenever this character quests, each opponent can't ready more than 1 of
        their characters at the start of their next turn." Player 1 has Camilo Madrigal - Prankster,
        Agrabah - Marketplace and two exerted Abigail & Amelia - Gossiping Geese, and chooses which goose
        readies (3.2.1.1). Choosing is part of the readying, none of 1.8.1's occasions: the check at the
        end of the Ready step finds 18 lore; then the Set step's lore takes player 1 to 20 (3.2.2.2), and
        MANY FORMS is asked (3.2.2.3), as with no win in reach (16 lore). Once it has resolved, the check
        finds 20 lore and player 1 wins (6.7.5, 7.7.4.3, 1.8.1.1), before the Draw step (3.2.3). Python
        used to make `step`'s own check after that last choice, once `finish_ready_step` had added the
        lore, and declare the win with MANY FORMS in the bag."""
        e=self.e
        def start(lore):
            board=[{'card':self.camilo,'dry':True},{'card':self.agrabah,'dry':True},
                   {'card':self.geese,'dry':True,'ready':False},{'card':self.geese,'dry':True,'ready':False}]
            s=e.scenario(boards=[[{'card':self.marshmallow,'dry':True}],board],
                         decks=[[self.filler]*8,[self.filler]*8],lore=(0,lore))
            goose,other=s.players[1].board[2:]
            s=self.settle(e.step(s,{'kind':'quest','source':s.players[0].board[0].uid}))
            s=e.step(s,{'kind':'end'})
            self.assertEqual((s.active,s.starting_stage,s.players[1].lore),(1,'ready',lore),'player 1 chooses which goose readies')
            self.assertEqual(sorted(a['target'] for a in e.legal_actions(s)),sorted([goose.uid,other.uid]),"ICY BLAST's cap")
            return e.step(s,{'kind':'vm_applied_ready','target':goose.uid})
        reference=start(16)
        s=start(18)
        self.assertIsNone(reference.winner)
        self.assertEqual(s.players[1].lore,20,"Agrabah - Marketplace's 2 lore were gained in the Set step (3.2.2.2)")
        self.assertIsNone(s.winner,'no game state check follows the location lore (1.8.1): MANY FORMS resolves first (3.2.2.3)')
        self.assertEqual(e.legal_actions(s),e.legal_actions(reference),
                         "the decision is MANY FORMS' 'you may choose one', as with no win in reach")
        # "You may": yes; then the first bullet, "This character gets +1 ◊ this turn."
        accept={'kind':'resolve','index':0,'target':None}
        plus_lore={'kind':'vm_branch','index':0}
        self.assertIn(accept,e.legal_actions(s))
        reference=e.step(e.step(reference,accept),plus_lore)
        s=e.step(s,accept)
        self.assertIn(plus_lore,e.legal_actions(s),'choose one of the two bullets')
        s=e.step(s,plus_lore)
        self.assertEqual((reference.winner,reference.phase,len(reference.players[1].hand)),(None,'main',1),
                         'with 18 lore the turn goes on to the Draw step: the actions above were all of MANY FORMS')
        self.assertEqual(s.winner,1,'the game state check after the ability resolved (6.7.5, 7.7.4.3) finds 20 lore (1.8.1.1)')
        self.assertEqual(self.camilo_lore(s,1),[2],'MANY FORMS resolved (+1 ◊ this turn) before the win')
        self.assertEqual(len(s.players[1].hand),0,'the game ended in the Set step: no Draw step (3.2.3)')


if __name__=='__main__':
    unittest.main()
