"""Unit grab_your_bow_together (known issue A41; F04 is its lockstep footprint): the characters one
effect banishes leave play together, and each one's "whenever ... is banished" ability sees the others.

Rules references are to references/rules-2026-10.txt; the cards' current text governs (1.1.5).
- 7.4.3: "Whenever 1 or more cards would leave play, they first check whether any abilities would
  trigger from them and/or others leaving play with them. The triggered abilities "see" the other
  cards leaving the Play zone along with the source card of the triggered ability." Its example: Lyle
  Tiberius Rourke - Cunning Mercenary, banished by Be Prepared, triggers once for each character
  banished along with him.
- 6.7.2.3: the player performs the effect's instructions "in full and in the order written". "Banish
  up to 2 chosen characters" is one instruction, performed on both chosen characters at once.

Grab Your Bow: "Banish up to 2 chosen characters with 2 ¤ or less." The engine chose them in
ascending uid order and then banished them one at a time, so a listener on the first one had left play
before the second was banished and never saw it. Each listener test runs in both uid orders: the order
where the listener's card has the lower uid failed before the fix, the other passed by the accident of
the order. Real catalog cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class GrabYourBowTogether(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.bow=cls.by['Grab Your Bow']
        cls.cruella=cls.by['Cruella De Vil - Style Icon']        # 2 ¤, cost 3
        cls.babyhead=cls.by["Babyhead - Leader of Sid's Toys"]    # 3 ¤, cost 4
        cls.woody=cls.by['Woody - Waiting for a Friend']          # 2 ¤, cost 1, no abilities
        cls.startle=cls.by['Startle']                             # "Chosen character gets -3 ¤ this turn."
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s):
        return self.e.legal_actions(s)

    def drive(self,s,script):
        """Resolve pending choices: each scripted action (a dict of the fields it must have) when one
        matches, in order; otherwise the first legal action. Every scripted action must be used."""
        k=0
        for _ in range(80):
            acts=self.acts(s)
            if not (s.selection or s.bag or s.pending or s.singing or any(a['kind']=='resolve_action' for a in acts)):
                break
            pick=None
            if k<len(script):
                pick=next((a for a in acts if all(a.get(f)==v for f,v in script[k].items())),None)
            if pick is not None:
                k+=1
            s=self.e.step(s,pick or acts[0])
        self.assertFalse(s.selection or s.bag or s.pending,'did not settle')
        self.assertEqual(k,len(script),'a scripted choice was never offered')
        return s

    def labels(self,cards):
        return sorted(self.e.cards[c]['label'] for c in cards)

    def uid(self,s,label):
        return next(b.uid for p in s.players for b in p.board if self.e.cards[b.card]['label']==label)

    def deck(self):
        return [[self.filler]*6,[self.filler]*6]

    def cast_bow(self,s,choose):
        """The active player casts Grab Your Bow (paid) and chooses the characters labelled `choose`,
        in ascending uid order (the canonical order of `required_group_choices`)."""
        p=s.players[s.active]
        index=next(i for i,c in enumerate(p.hand) if c==self.bow)
        s=self.e.step(s,{'kind':'play','index':index,'exerted':False})
        uids=sorted(self.uid(s,label) for label in choose)
        script=[{'kind':'vm_choose','target':uid} for uid in uids]
        if len(uids)<2:
            script.append({'kind':'vm_choose_finish'})
        return self.drive(s,script)

    def test_cruella_style_icon_out_of_season_sees_the_character_banished_with_her(self):
        """Cruella De Vil - Style Icon, OUT OF SEASON: "Once during your turn, whenever a character with
        cost 2 or less is banished, put the top card of your deck into your inkwell facedown and
        exerted." Grab Your Bow, cast on her player's turn, chooses Cruella (2 ¤) and an opposing Woody -
        Waiting for a Friend (cost 1; 1 ¤ under INSULTING REMARK). They leave play together (7.4.3,
        6.7.2.3), so OUT OF SEASON sees Woody leave and puts 1 card into her player's inkwell, exerted.
        Cruella herself costs 3: her own banishment doesn't trigger it, and nothing else does (its
        "once" leaves one ink card at most). With Cruella at the lower uid, Python banished her first and
        alone (corpus-r2/c00190) and the inkwell stayed at 5."""
        e=self.e
        for cruella_first in (True,False):
            with self.subTest(cruella_lower_uid=cruella_first):
                me=0 if cruella_first else 1
                boards=[[self.cruella],[self.woody]] if cruella_first else [[self.woody],[self.cruella]]
                hands=[[self.bow],[]] if cruella_first else [[],[self.bow]]
                s=e.scenario(hands=hands,boards=boards,decks=self.deck(),ink=(5,0) if cruella_first else (0,5))
                s.active=me
                self.assertEqual(self.uid(s,'Cruella De Vil - Style Icon')<self.uid(s,'Woody - Waiting for a Friend'),cruella_first)
                s=self.cast_bow(s,['Cruella De Vil - Style Icon','Woody - Waiting for a Friend'])
                self.assertEqual(self.labels(s.players[me].discard),['Cruella De Vil - Style Icon','Grab Your Bow'])
                self.assertEqual(self.labels(s.players[1-me].discard),['Woody - Waiting for a Friend'])
                self.assertEqual(len(s.players[me].inkwell),6,'OUT OF SEASON saw Woody banished with Cruella (7.4.3)')
                self.assertEqual(s.players[me].ready_ink,0,'the ink card is exerted; the 5 paid for Grab Your Bow too')
                self.assertEqual(len(s.players[me].deck),5,'one card from the top of her deck')

    def test_cruella_style_icon_out_of_season_once_with_two_banished_together(self):
        """OUT OF SEASON's "once" (6.1.13.2: "The ability checks to see if it has fully resolved
        previously. If it has, it resolves with no effect"): with Cruella De Vil - Style Icon staying in
        play while Grab Your Bow banishes two cost-1 characters together, it triggers for each and
        still puts only one card into the inkwell."""
        e=self.e
        s=e.scenario(hands=[[self.bow],[]],boards=[[self.cruella,self.woody],[self.woody]],decks=self.deck(),ink=(5,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        woodies=sorted(b.uid for p in s.players for b in p.board if b.card==self.woody)
        s=self.drive(s,[{'kind':'vm_choose','target':uid} for uid in woodies])
        self.assertEqual(self.labels(s.players[0].discard),['Grab Your Bow','Woody - Waiting for a Friend'])
        self.assertEqual(self.labels(s.players[1].discard),['Woody - Waiting for a Friend'])
        self.assertEqual((len(s.players[0].inkwell),len(s.players[0].deck)),(6,5),'once: one ink card')

    def test_babyhead_replacement_parts_draws_for_the_character_banished_with_him(self):
        """Babyhead - Leader of Sid's Toys, REPLACEMENT PARTS: "During your turn, whenever one of your
        other characters is banished, draw a card." Startle ("Chosen character gets -3 ¤ this turn") cuts
        his 3 ¤ to 0 (TIGHTEN THE BOLTS, which Startle's 1 ⬡ triggers, gives the opposing character its
        +2 ¤), so Grab Your Bow can choose him with his player's Woody - Waiting for a Friend. They leave
        play together (7.4.3, 6.7.2.3): REPLACEMENT PARTS sees Woody leave and draws 1 card. With
        Babyhead at the lower uid, Python banished him first and alone, and drew nothing."""
        e=self.e
        for babyhead_first in (True,False):
            with self.subTest(babyhead_lower_uid=babyhead_first):
                mine=[self.babyhead,self.woody] if babyhead_first else [self.woody,self.babyhead]
                s=e.scenario(hands=[[self.startle,self.bow],[]],boards=[mine,[self.filler]],decks=self.deck(),ink=(6,0))
                baby,woody,foe=self.uid(s,"Babyhead - Leader of Sid's Toys"),self.uid(s,'Woody - Waiting for a Friend'),self.uid(s,'Dr. Sara Bellum - Head of Research')
                self.assertEqual(baby<woody,babyhead_first)
                s=e.step(s,{'kind':'play','index':0,'exerted':False})
                s=self.drive(s,[{'target':baby},{'target':foe}])
                self.assertEqual(e.stat(e.find(s,baby)[1],'strength',s),0,'Startle: 3 - 3')
                s=self.cast_bow(s,["Babyhead - Leader of Sid's Toys",'Woody - Waiting for a Friend'])
                self.assertEqual(self.labels(s.players[0].discard),
                                 ["Babyhead - Leader of Sid's Toys",'Grab Your Bow','Startle','Woody - Waiting for a Friend'])
                self.assertEqual(len(s.players[0].hand),1,'REPLACEMENT PARTS saw Woody banished with Babyhead (7.4.3)')
                self.assertEqual(len(s.players[0].deck),5)

    def test_characters_with_no_listener_are_banished_as_before(self):
        """Control: Grab Your Bow choosing two characters with no banish listener banishes both; choosing
        one banishes it; choosing none ("up to", 6.1.3) banishes nothing."""
        e=self.e
        for chosen in (2,1,0):
            with self.subTest(chosen=chosen):
                s=e.scenario(hands=[[self.bow],[]],boards=[[self.woody],[self.woody,self.cruella]],decks=self.deck(),ink=(5,0))
                woodies=sorted(b.uid for p in s.players for b in p.board if b.card==self.woody)
                s=e.step(s,{'kind':'play','index':0,'exerted':False})
                script=[{'kind':'vm_choose','target':uid} for uid in woodies[:chosen]]
                if chosen<2:
                    script.append({'kind':'vm_choose_finish'})
                s=self.drive(s,script)
                self.assertEqual([e.find(s,uid)[1] is None for uid in woodies],[k<chosen for k in range(len(woodies))])
                self.assertEqual(len(s.players[0].discard)+len(s.players[1].discard),chosen+1,'the chosen Woodies and Grab Your Bow')
                self.assertIsNotNone(e.find(s,self.uid(s,'Cruella De Vil - Style Icon'))[1],'Cruella was not chosen')
                self.assertEqual(len(s.players[1].inkwell),0,"OUT OF SEASON: not her player's turn")


if __name__=='__main__':
    unittest.main()
