"""Port unit A09 (known issues A09 and A10): "Choose one".

Rule 6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] as part of
the resolving effect. If [A] can't be chosen, then [B] has to be chosen, and vice versa." Its
example: "If the player doesn't or can't choose and discard a card, they must banish Megara." A mode
whose required choice has no legal option (6.7.3, 6.1.3.1; Ward 8.15.1) can't be chosen; with no
mode open the effect resolves with no effect (1.7.7). A mode that can be done in part can be chosen
(docs/RULES-DECISIONS.md section 8, decision 4). "Chosen opponent chooses one" is the opponent's
choice (1.2.1; 1.4.3, "unless otherwise specified"). Real catalog cards; rules references are to
references/rules-2026-10.txt.
"""
import unittest


class ChooseOneChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.big=cls.by['Abigail Callaghan - Seasoned Test Pilot']

    def acts(self,s):
        return self.e.legal_actions(s)

    def decks(self):
        return [[self.filler]*5,[self.filler]*5]

    def modes(self,s):
        return [a['index'] for a in self.acts(s) if a['kind'] in {'vm_branch','vm_choice_mode'}]

    def little_john(self,boards):
        """Play Little John - Sir Reginald and resolve WHAT A BEAUTIFUL BRAWL! from the bag."""
        e=self.e
        s=e.scenario(hands=[[self.by['Little John - Sir Reginald']],[]],boards=boards,decks=self.decks(),ink=(2,0))
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play'))
        return e.step(s,self.acts(s)[0])

    def cast(self,card,ink,hands=None,boards=None):
        """Play the action or character `card` from hand and resolve it up to its first choice."""
        e=self.e
        own,foe=hands or ([],[])
        s=e.scenario(hands=[[card]+own,foe],boards=boards or [[],[]],decks=self.decks(),ink=(ink,0))
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play' and a.get('index')==0))
        return e.step(s,self.acts(s)[0])

    def drain(self,s):
        for _ in range(64):
            if not s.selection and not s.bag:
                return s
            s=self.e.step(s,self.acts(s)[0])
        self.fail('did not settle')

    def test_little_john_sir_reginald_mode_with_no_legal_choice_cannot_be_chosen(self):
        """Little John - Sir Reginald, WHAT A BEAUTIFUL BRAWL!: "choose one: • Chosen Hero character
        gains Resist +2 this turn. • Deal 2 damage to chosen Villain character." Rule 6.1.5.2: with no
        Hero in play only the Villain mode is open, so his own Black Heron - Real Bad Egg takes the 2
        damage; with no Villain only the Hero mode; with neither the ability resolves with no effect
        (1.7.7)."""
        e=self.e
        heron,tod=self.by['Black Heron - Real Bad Egg'],self.by['Tod - Playful Kit']
        s=self.little_john([[heron],[]])
        self.assertEqual(self.modes(s),[1],'no Hero: the Villain mode has to be chosen')
        s=e.step(s,{'kind':'vm_branch','index':1})
        s=e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(s.players[0].board[0].damage,2)
        s=self.little_john([[],[tod]])
        self.assertEqual(self.modes(s),[0],'no Villain: the Hero mode has to be chosen')
        s=e.step(s,{'kind':'vm_branch','index':0})
        s=e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(e.keywords(s,s.players[1].board[0]).get('Resist'),2)
        s=self.little_john([[heron],[tod]])
        self.assertEqual(self.modes(s),[0,1],'both modes open: the player chooses')
        s=self.little_john([[],[]])
        self.assertIsNone(s.selection,'neither mode can be chosen: no effect')
        self.assertEqual([len(p.board) for p in s.players],[1,0])

    def test_a_mode_whose_only_candidates_have_ward_cannot_be_chosen(self):
        """Ward (8.15.1): "Your opponents can't choose this card when resolving an effect." Hades -
        Meticulous Schemer is an opposing Villain with Ward, so Little John - Sir Reginald's Villain
        mode has no legal choice and only the Hero mode is open (6.1.5.2); the same Hades on his own
        side can be chosen."""
        hades,tod=self.by['Hades - Meticulous Schemer'],self.by['Tod - Playful Kit']
        self.assertEqual(self.modes(self.little_john([[tod],[hades]])),[0])
        self.assertEqual(self.modes(self.little_john([[tod,hades],[]])),[0,1])
        s=self.little_john([[],[hades]])
        self.assertIsNone(s.selection,'no Hero and only a Ward Villain: no effect')
        self.assertEqual(s.players[1].board[0].damage,0)

    def test_hidden_trap_with_no_item_must_give_minus_2_strength(self):
        """Hidden Trap, SNAP!: "⟳, Banish this item — Choose one: • Banish chosen item. • Chosen
        opposing character gets -2 ¤ this turn." The trap is banished to pay the cost (6.3.3), so
        with no other item the first mode can't be chosen (6.1.5.2). With only Ward opposing
        characters neither mode can be: the effect resolves with no effect (1.7.7, 8.15.1)."""
        e=self.e
        trap,potato,ali=self.by['Hidden Trap'],self.by['Potato'],self.by['Aladdin - Prince Ali']

        def snap(boards):
            s=e.scenario(boards=boards,decks=self.decks())
            s=e.step(s,next(a for a in self.acts(s) if a['kind']=='activate'))
            return e.step(s,self.acts(s)[0])
        s=snap([[trap],[self.big]])
        self.assertEqual(self.modes(s),[1])
        s=e.step(e.step(s,{'kind':'vm_branch','index':1}),{'kind':'vm_target','target':2})
        self.assertEqual(e.stat(s.players[1].board[0],'strength',s),5)
        self.assertEqual(self.modes(snap([[trap,potato],[self.big]])),[0,1])
        self.assertEqual(self.modes(snap([[trap,potato],[ali]])),[0],'Ward: no opposing character to choose')
        s=snap([[trap],[ali]])
        self.assertIsNone(s.selection)
        self.assertEqual((self.e.stat(s.players[1].board[0],'strength',s),[len(p.board) for p in s.players]),(2,[0,1]))

    def test_baloo_discard_mode_needs_a_card_in_hand(self):
        """Baloo - Carefree Bear, ROLL WITH IT: "choose one: • Each player draws a card. • Each player
        chooses and discards a card." With both hands empty the discard mode is the Megara case of
        6.1.5.2 and can't be chosen; with a card in both hands it can. (One hand empty is a mode that
        can be done in part: `test_a_partly_performable_mode_can_be_chosen`.)"""
        e=self.e
        baloo=self.by['Baloo - Carefree Bear']
        for own,foe,modes in (([baloo],[],[0]),([baloo,self.filler],[self.filler],[0,1])):
            s=e.scenario(hands=[own,foe],decks=self.decks(),ink=(5,0))
            s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play'))
            s=e.step(s,self.acts(s)[0])
            self.assertEqual(self.modes(s),modes)

    def test_the_decided_edges_in_real_games(self):
        """Rule 6.1.5.2 in real games. Trust In Me ("• Each opposing character gets -1 ◊ until the
        start of your next turn. • Each opponent chooses and discards 2 cards.") with the opponent's
        hand empty: the discard can't be chosen (the Megara example). Tramp - Quick on His Feet ("•
        Exert chosen character with 1 ¤ or less. • This character gains Rush this turn.") with no
        character of 1 ¤ or less: Rush has to be chosen. Make the Potion ("• Banish chosen item. •
        Deal 2 damage to chosen damaged character.") with no item and no damaged character: no
        effect (1.7.7)."""
        by=self.by
        fred=by['Donald Duck - Nephew Fred']
        self.assertEqual(self.modes(self.cast(by['Trust In Me'],6,boards=[[],[fred]])),[0])
        s=self.cast(by['Tramp - Quick on His Feet'],2)
        self.assertEqual(self.modes(s),[1])
        s=self.cast(by['Make the Potion'],2)
        self.assertIsNone(s.selection,'no item and no damaged character: no effect')
        self.assertEqual(len(s.players[0].discard),1)

    def test_this_is_business_the_opponent_chooses_and_you_pick_the_discard(self):
        """This Is Business: "Chosen opponent chooses one: • They reveal their hand and discard a card
        of your choice. They get 2 ink drops. • You draw a card and get 2 ink drops." The opponent
        makes the "[A] or [B]" choice (1.2.1, 1.4.3), both modes are open, and after the first the
        card's player picks the card to discard ("a card of your choice")."""
        e=self.e
        fred=self.by['Donald Duck - Nephew Fred']
        s=self.cast(self.by['This Is Business'],3,hands=([],[self.filler,fred]))
        self.assertEqual((s.selection['player'],self.modes(s)),(1,[0,1]))
        s=e.step(s,{'kind':'vm_choice_mode','index':0})
        self.assertEqual(s.selection['player'],0,"the card's player picks the card to discard")
        s=self.drain(s)
        self.assertEqual((len(s.players[1].hand),s.players[1].ink_drops,s.players[0].ink_drops),(1,2,0))

    def test_both_engines_classify_every_mode_part_alike(self):
        """Guard for the mode check (`_mode_target_open` here, Rust `lab_target_open`). Both engines
        ask a part for one chosen target from its `selector`. A part whose target comes from
        `target_filter` or `target_selector` is handled inside a Python rule family, with no target
        step, while Rust's `ensure_target` asks it for a target: the two checks could disagree on
        it. No "choose one" mode in the catalog has such a part; a new one must be classified in
        both engines first."""
        def parts(ops):
            for op in ops:
                yield op
                for key in ('operations','then','else'):
                    if isinstance(op.get(key),list):
                        yield from parts(op[key])
                if isinstance(op.get('operation'),dict):
                    yield from parts([op['operation']])
                for mode in op.get('branches') or []:
                    yield from parts(mode)
        labels,unaligned=set(),[]
        for c in self.e.cards.values():
            for effect in c.get('effects',[]):
                for op in parts(effect['operations']):
                    if op['op'] in {'branch','choice_mode'}:
                        labels.add(c['label'])
                        unaligned+=[(c['label'],p['op']) for mode in op['branches'] for p in parts(mode)
                                    if 'target_filter' in p or 'target_selector' in p]
        self.assertEqual(len(labels),17,'the 15 `branch` and 2 `choice_mode` programs')
        self.assertEqual(unaligned,[])

    def test_a_partly_performable_mode_can_be_chosen(self):
        """A mode that can be done in part can be chosen, and it is done as far as possible
        (docs/RULES-DECISIONS.md section 8, decision 4): rule 6.1.5.2 makes a mode unavailable only
        when it "can't be chosen", with no "completely" (unlike 6.1.5.1), and an effect is done as
        much as possible (1.2.3, 6.1.2). Baloo - Carefree Bear ("Each player chooses and discards a
        card") with only his player holding a card; Trust In Me ("Each opponent chooses and discards
        2 cards") with 1 card in the opponent's hand; This Is Business with the opponent's hand
        empty (they still get 2 ink drops); Education or Elimination ("Draw a card. Chosen character
        of yours gets +1 ◊ and gains Evasive …") with no character of yours: the draw happens (no
        damaged character, so the banish mode can't be chosen). An opposing character is in play
        throughout, so Trust In Me's "each opposing character" has one to act on."""
        e=self.e
        by=self.by
        fred=by['Donald Duck - Nephew Fred']
        foe=[[],[fred]]
        self.assertEqual(self.modes(self.cast(by['Baloo - Carefree Bear'],5,hands=([self.filler],[]),boards=foe)),[0,1])
        self.assertEqual(self.modes(self.cast(by['Trust In Me'],6,hands=([],[self.filler]),boards=foe)),[0,1])
        s=self.cast(by['This Is Business'],3,boards=foe)
        self.assertEqual((s.selection['player'],self.modes(s)),(1,[0,1]))
        s=self.cast(by['Education or Elimination'],4,boards=foe)
        self.assertEqual(self.modes(s),[0])
        s=self.drain(e.step(s,{'kind':'vm_branch','index':0}))
        self.assertEqual(len(s.players[0].hand),1,'the draw happens')

    def test_snowman_opponent_with_no_character_must_say_yes(self):
        """Do You Want to Build A Snowman?: "Chosen opponent chooses YES! or NO!: • YES! You gain 3
        lore. • NO! They choose a character of theirs and put that card on the bottom of their deck."
        The opponent chooses (1.2.1, 1.4.3; choice_rules.py); with no character of theirs NO can't be
        chosen (6.1.5.2)."""
        e=self.e
        snowman=self.by['Do You Want to Build A Snowman?']
        for board,modes in (([],[0]),([self.big],[0,1])):
            s=e.scenario(hands=[[snowman],[]],boards=[[],board],decks=self.decks(),ink=(3,0))
            s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play'))
            s=e.step(s,self.acts(s)[0])
            self.assertEqual((s.selection['player'],self.modes(s)),(1,modes))
        s=e.step(e.step(e.scenario(hands=[[snowman],[]],decks=self.decks(),ink=(3,0)),{'kind':'play','index':0,'exerted':False}),{'kind':'resolve_action','target':None})
        s=e.step(s,{'kind':'vm_choice_mode','index':0})
        self.assertEqual([p.lore for p in s.players],[3,0])


if __name__=='__main__':
    unittest.main()
