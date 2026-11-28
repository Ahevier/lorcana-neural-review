"""Unit morph_shift_variants (known issue A35): Morph - Little Imitator takes every Shift variant and is
one base of a Duo Shift or of Combo Shift's two-base option.

Rules references are to references/rules-2026-10.txt; the cards' current text governs (1.1.5), and the
official rulings in references/ are the official versions (1.1.4). Morph - Little Imitator, ADVANCED
MIMICRY: "You can shift any character on top of this character. (This includes all Shift variants.)"
The card's text supersedes the Shift rules (1.2.1), and the six variants "are Shift abilities and
follow all rules for the Shift keyword" (8.10.8). The Attack of the Vine release notes
(references/attack-of-the-vine-set-notes.txt): "regardless of what Shift variant it is, Morph is a
legal choice for them to shift on top of"; Posey - Vampire Potato may shift onto him "even though his
name isn't the same and he isn't an item"; and a Duo Shift can't go onto only one Morph, because "Morph
himself still only counts as one character".

The bug was Rust's alone (game.rs `legal_shifts` and `duo_match`; the Rust tests are
engine-rs/crates/engine/tests/fix_morph_shift_variants.rs). Python's static_rules.py
`shift_base_matches` already lets a `shift_any` base take every variant, and shift_rules.py
`variant_shift_bases` asks it name by name for the two bases. These tests pin that reading beside the
Rust fix, two Morphs as the two bases of a Duo Shift included: each Morph is a legal choice by his own
ability and each counts as one character. They pass on main; Python needed no change.
Real catalog cards from output/core/executable-graph.jsonld (this unit changes no program).
"""
import unittest

import lab
from engine import Engine
from rules_catalog import load_catalog


class MorphShiftVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(load_catalog(lab.ROOT/'output/core/executable-graph.jsonld'))
        cls.ids={}
        for cid,c in cls.e.cards.items():
            cls.ids.setdefault(c['label'],cid)
        cls.morph=cls.c('Morph - Little Imitator')
        cls.pair=cls.c('Mickey Mouse & Minnie Mouse - Adventuring Duo')    # Duo Shift 0
        cls.buddies=cls.c('Sulley & Boo - Scare Buddies')                  # Combo Shift 4
        cls.minnie=cls.c('Minnie Mouse - Curious Adventurer')              # no text
        cls.neither=cls.c('Li Shang - Seasoned Strategist')                # no text
        cls.filler=cls.c("Hen Wen's Visions")

    @classmethod
    def c(cls,label):
        return cls.ids[label]

    def scen(self,hand,mine,theirs=(),ink=9):
        board=lambda cards:[{'card':c,'dry':True} for c in cards]
        return self.e.scenario(hands=[list(hand),[]],boards=[board(mine),board(theirs)],
                               decks=[[self.filler]*6,[self.filler]*6],ink=(ink,0))

    def shifts(self,s):
        """Every Shift action of the hand: (kind, the bases' uids in stack order)."""
        return [(a['kind'],tuple(a.get('sources',[a['source']]))) for a in self.e.legal_actions(s)
                if a['kind'] in {'shift','shift_variant'}]

    def settle(self,s):
        for _ in range(40):
            if not (s.pending or s.bag or s.selection):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def test_morph_takes_classification_temporary_and_potato_shifts(self):
        """The Madrigal Family - Every Generation ("Madrigal Shift 3"), The Vine - Towering Stalk
        ("Floodborn Shift 7"), Sun Yee - Red Panda Spirit ("Temporary Red Panda Shift 2") and Posey -
        Vampire Potato ("Potato Shift 5") each shift onto Morph, who is no Madrigal, Floodborn or Red
        Panda and no item named Potato (1.2.1, 8.10.8.1, 8.10.8.5, 8.10.8.6; the release notes' Morph
        and Posey questions), at the variant's Shift cost (8.10.1). Only your own Morph is a base."""
        for label,cost in (('The Madrigal Family - Every Generation',3),('The Vine - Towering Stalk',7),
                           ('Sun Yee - Red Panda Spirit',2),('Posey - Vampire Potato',5)):
            card=self.c(label)
            s=self.scen([card],[self.morph])
            found=self.shifts(s)
            self.assertEqual({bases for _,bases in found},{(1,)},label)
            action=next(a for a in self.e.legal_actions(s) if a['kind'] in {'shift','shift_variant'})
            s=self.settle(self.e.step(s,action))
            top=s.players[0].board[0]
            self.assertEqual((top.card,[u['card'] for u in top.under]),(card,[self.morph]),label)
            self.assertEqual(s.players[0].ready_ink,9-cost,label)
            self.assertEqual(self.shifts(self.scen([card],[],[self.morph])),[],f'{label}: an opposing Morph is no base')

    def test_morph_is_one_of_the_two_characters_of_a_duo_shift(self):
        """Mickey Mouse & Minnie Mouse - Adventuring Duo, "Duo Shift 0" (8.10.8.3): Morph and a Minnie
        Mouse take it (Morph for Mickey Mouse), in either stack order. One Morph alone is one character
        ("Can I shift a character with Duo Shift onto only one Morph? A: No."), and Li Shang - Seasoned
        Strategist has neither name: no Duo Shift. An opposing Morph is no base ("two of your
        characters")."""
        s=self.scen([self.pair],[self.morph,self.minnie])
        self.assertEqual(sorted(self.shifts(s)),[('shift_variant',(1,2)),('shift_variant',(2,1))])
        self.assertEqual(self.shifts(self.scen([self.pair],[self.morph])),[],'one Morph is one character')
        self.assertEqual(self.shifts(self.scen([self.pair],[self.morph,self.neither])),[],'Li Shang has neither name')
        self.assertEqual(self.shifts(self.scen([self.pair],[self.minnie],[self.morph])),[],'an opposing Morph is no base')

    def test_two_morphs_are_the_two_bases_of_a_duo_and_a_combo_shift(self):
        """Two Morphs are two characters, each a legal choice for either name by his own ADVANCED
        MIMICRY; the release notes' limit, "Morph himself still only counts as one character", is met.
        Mickey Mouse & Minnie Mouse - Adventuring Duo's Duo Shift (8.10.8.3) goes onto both, the stack
        holding both Morphs, for 0; Sulley & Boo - Scare Buddies' Combo Shift (8.10.8.4) goes onto
        either Morph or onto both."""
        s=self.scen([self.pair],[self.morph,self.morph])
        self.assertEqual(sorted(self.shifts(s)),[('shift_variant',(1,2)),('shift_variant',(2,1))])
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant')
        s=self.settle(self.e.step(s,action))
        self.assertEqual(len(s.players[0].board),1)
        top=s.players[0].board[0]
        self.assertEqual((top.card,sorted(u['card'] for u in top.under)),(self.pair,[self.morph,self.morph]))
        self.assertEqual(s.players[0].ready_ink,9,'Duo Shift 0')
        s=self.scen([self.buddies],[self.morph,self.morph])
        self.assertEqual(sorted(self.shifts(s)),[('shift_variant',(1,)),('shift_variant',(1,2)),
                                                 ('shift_variant',(2,)),('shift_variant',(2,1))])


if __name__=='__main__':
    unittest.main()
