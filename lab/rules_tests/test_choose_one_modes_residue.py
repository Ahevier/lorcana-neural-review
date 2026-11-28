"""Fix unit choose_one_modes_residue (known issue A09, the part port-A09 left open): "Choose one".

Rule 6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] as part of
the resolving effect. If [A] can't be chosen, then [B] has to be chosen, and vice versa." A mode
can't be chosen only when it can't be done at all (docs/RULES-DECISIONS.md section 8, decision 4); a
mode that can be done in part can be chosen. Three more kinds of mode can't be done at all, because
each does nothing whatever the player does:
- a mode whose "if" is false: "While the checked condition is false, the effect doesn't apply"
  (6.1.16.2); "If that condition is false, the effect resolves with no effect" (6.7.2.1);
- an "each"/"all" instruction, a draw or a mill, over no card: it resolved with no effect, so it
  didn't happen (6.1.1; decision 2, RULES-DECISIONS section 6; glossary "draw": "A player can draw
  only from their deck");
- a "you may" mode with no legal card to act on: "If no legal choices exist, then the effect
  resolves with no effect" (1.7.7).
With no mode open the effect resolves with no effect (1.7.7). Real catalog cards unless a test says
otherwise; rules references are to references/rules-2026-10.txt. The Rust side is
engine-rs/crates/engine/tests/fix_choose_one_modes_residue.rs.
"""
import unittest


class ChooseOneModesResidue(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by["Hen Wen's Visions"]
        cls.fred=cls.by['Donald Duck - Nephew Fred']

    def acts(self,s):
        return self.e.legal_actions(s)

    def modes(self,s):
        return [a['index'] for a in self.acts(s) if a['kind'] in {'vm_branch','vm_choice_mode'}]

    def deck(self,n=5):
        return [self.filler]*n

    def start(self,hands,boards=None,decks=None,discards=None,ink=0):
        """A scenario; `discards` are put into the discard piles before the game starts, so they
        aren't cards put into a discard this turn."""
        import engine as engine_module
        e=self.e
        s=e.scenario(hands=hands,boards=boards or [[],[]],decks=decks if decks is not None else [self.deck(),self.deck()],
                     ink=(ink,0))
        if discards:
            for seat,cards in enumerate(discards):
                s.players[seat].discard=[e._physical(s,c) for c in cards]
            s.initial_counts=e.inventory(s)
            s.initial_physical=sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def play(self,s,card):
        """Play `card` from the active player's hand and start resolving it, up to its first choice."""
        e=self.e
        hand=s.players[s.active].hand
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='play' and hand[a['index']]==card))
        return e.step(s,self.acts(s)[0])

    def drain(self,s):
        for _ in range(64):
            if not s.selection and not s.bag:
                return s
            s=self.e.step(s,self.acts(s)[0])
        self.fail('did not settle')

    def test_firefly_swarm_a_false_if_mode_cannot_be_chosen(self):
        """Firefly Swarm: "Choose one: • Banish chosen character with 2 ¤ or less. • If 2 or more
        other cards were put into your discard this turn, banish chosen character." With fewer than
        2 other cards put into its player's discard this turn the second mode's condition is false,
        so its effect doesn't apply (6.1.16.2) and resolves with no effect (6.7.2.1): it can't be
        done at all, and the first mode has to be chosen (6.1.5.2). With 2 other cards (two
        Startles) both modes are open."""
        swarm,startle=self.by['Firefly Swarm'],self.by['Startle']
        s=self.play(self.start([[swarm],[]],boards=[[],[self.fred]],ink=3),swarm)
        self.assertEqual(self.modes(s),[0],'no other card put into the discard this turn: only the first mode')
        s=self.drain(self.e.step(s,{'kind':'vm_branch','index':0}))
        self.assertEqual(s.players[1].board,[],'the first mode banished the 2-¤ character')
        s=self.start([[startle,startle,swarm],[]],boards=[[],[self.fred]],ink=5)
        s=self.drain(self.play(self.drain(self.play(s,startle)),startle))
        self.assertEqual(len(s.players[0].discard),2,'two Startles put into the discard this turn')
        self.assertEqual(self.modes(self.play(s,swarm)),[0,1],'2 other cards: both modes can be chosen')

    def test_rivera_family_photo_a_false_if_or_an_empty_deck_closes_a_mode(self):
        """Rivera Family Photo, HONOR THE PAST: "⟳, 1 ⬡ — Choose one: • Put the top 2 cards of your
        deck into your discard. • If you have 10 or more cards in your discard, gain 1 lore." With 9
        cards in the discard the lore mode's "if" is false (6.1.16.2, 6.7.2.1), so only the mill can
        be chosen. With an empty deck the mill moves no card (6.1.1), so only the lore mode can be
        chosen. With 1 card in the deck the mill can be done in part, so it can be chosen and mills
        that card (decision 4; 1.2.3). With an empty deck and 9 cards in the discard neither mode can
        be done: the ability resolves with no effect (1.7.7), its cost paid."""
        e=self.e
        photo=self.by['Rivera Family Photo']

        def honor(deck,discard):
            s=self.start([[],[]],boards=[[photo],[]],decks=[deck,self.deck()],discards=[[self.filler]*discard,[]],ink=1)
            s=e.step(s,next(a for a in self.acts(s) if a['kind']=='activate'))
            return e.step(s,self.acts(s)[0])
        self.assertEqual(self.modes(honor(self.deck(),9)),[0],'9 cards in the discard: the lore mode can\'t be chosen')
        s=honor([],10)
        self.assertEqual(self.modes(s),[1],'an empty deck: the mill can\'t be chosen')
        self.assertEqual(self.drain(e.step(s,{'kind':'vm_branch','index':1})).players[0].lore,1)
        s=honor([self.filler],9)
        self.assertEqual(self.modes(s),[0],'1 card in the deck: the mill can be done in part')
        s=self.drain(e.step(s,{'kind':'vm_branch','index':0}))
        self.assertEqual((len(s.players[0].deck),len(s.players[0].discard)),(0,10),'the one card was milled')
        s=honor([],9)
        self.assertIsNone(s.selection,'neither mode can be done: no effect')
        p=s.players[0]
        self.assertEqual((p.board[0].ready,p.ready_ink,p.lore,len(p.discard)),(False,0,0,9),'the cost was paid, nothing else')
        self.assertEqual(self.modes(honor(self.deck(),10)),[0,1],'both can be done: the player chooses')

    def test_trust_in_me_each_opposing_character_over_none_cannot_be_chosen(self):
        """Trust In Me: "Choose one: • Each opposing character gets -1 ◊ until the start of your next
        turn. • Each opponent chooses and discards 2 cards." With no opposing character "each
        opposing character" is over no card: the mode resolves with no effect, so it didn't happen
        (6.1.1; decision 2) and can't be chosen; the discard has to be (6.1.5.2). With the
        opponent's hand empty only the -1 ◊ mode is open (the Megara example, port-A09). With
        neither, no effect (1.7.7)."""
        trust=self.by['Trust In Me']

        def sing(foe_hand,foe):
            return self.play(self.start([[trust],foe_hand],boards=[[],[self.fred] if foe else []],ink=6),trust)
        s=sing([self.filler,self.filler],False)
        self.assertEqual(self.modes(s),[1],'no opposing character: the discard has to be chosen')
        s=self.drain(self.e.step(s,{'kind':'vm_branch','index':1}))
        self.assertEqual((len(s.players[1].hand),len(s.players[1].discard)),(0,2),'the opponent discarded 2 cards')
        self.assertEqual(self.modes(sing([],True)),[0],"the opponent's hand empty: the -1 ◊ mode")
        s=sing([],False)
        self.assertIsNone(s.selection,'neither mode can be done: no effect')
        self.assertEqual(self.e.cards[s.players[0].discard[0]]['label'],'Trust In Me','it resolved and went to the discard')

    def test_baloo_each_player_draws_from_two_empty_decks_cannot_be_chosen(self):
        """Baloo - Carefree Bear, ROLL WITH IT: "When you play this character, choose one: • Each
        player draws a card. • Each player chooses and discards a card." With both decks empty no
        player can draw ("A player can draw only from their deck", glossary "draw"): the draw mode
        moves no card (6.1.1) and can't be chosen, so the discard has to be (6.1.5.2). With one deck
        empty the draw is done in part and can be chosen (decision 4). With both decks and both
        hands empty, no effect (1.7.7)."""
        baloo=self.by['Baloo - Carefree Bear']

        def roll(decks,cards):
            hands=[[baloo,self.filler],[self.filler]] if cards else [[baloo],[]]
            return self.play(self.start(hands,decks=decks,ink=5),baloo)
        s=roll([[],[]],True)
        self.assertEqual(self.modes(s),[1],'both decks empty: the discard has to be chosen')
        s=self.drain(self.e.step(s,{'kind':'vm_branch','index':1}))
        self.assertEqual([len(p.discard) for p in s.players],[1,1],'each player discarded a card')
        self.assertEqual(self.modes(roll([[],self.deck()],True)),[0,1],'one deck empty: done in part')
        self.assertIsNone(roll([[],[]],False).selection,'both decks and both hands empty: no effect')

    def test_buzz_and_woody_a_may_mode_with_no_card_to_act_on_cannot_be_chosen(self):
        """Buzz Lightyear - Providing Cover, ACTION FIGURE: "When you play this character, choose one
        of the following. If you have another Toy character in play, choose both instead: • You may
        return an action card with cost 2 or less from your discard to your hand. • You may play an
        action with cost 2 or less for free." With no other Toy it is a "choose one". A "may" with no
        legal card to act on resolves with no effect (1.7.7), so that mode can't be done at all and
        the other has to be chosen (6.1.5.2): with only Smash (cost 3) in the discard and Hen Wen's
        Visions (cost 1) in hand, only the play mode; with Fire the Cannons! (cost 1) in the discard
        and no action in hand, only the return mode; with neither, no effect. Woody - Helping a
        Friend, HANG ON!, is the same for characters: with no character card in the discard, only
        "You may play a character with cost 2 or less for free"."""
        by=self.by
        buzz,woody=by['Buzz Lightyear - Providing Cover'],by['Woody - Helping a Friend']
        visions,smash,cannons=self.filler,by['Smash'],by['Fire the Cannons!']
        deck=[by['Mickey Mouse - True Friend']]*5

        def cover(who,hand,discard):
            return self.play(self.start([[who]+hand,[]],decks=[deck,list(deck)],discards=[discard,[]],ink=4),who)
        s=cover(buzz,[visions],[smash])
        self.assertEqual(self.modes(s),[1],'no action with cost 2 or less in the discard: the play mode')
        self.drain(self.e.step(s,{'kind':'vm_branch','index':1}))
        self.assertEqual(self.modes(cover(buzz,[],[cannons])),[0],'no action in hand: the return mode')
        s=cover(buzz,[],[smash])
        self.assertIsNone(s.selection,'neither mode has a card to act on: no effect')
        self.assertEqual(self.modes(cover(buzz,[visions],[cannons])),[0,1])
        self.assertEqual(self.modes(cover(woody,[self.fred],[])),[1],'Woody: no character card in the discard')

    def test_a_may_on_a_chosen_target_with_none_cannot_be_chosen(self):
        """The same rule for a "may" written on a targeted instruction ("You may banish chosen
        opposing character", `optional` on the instruction): the player may decline it as it
        resolves (6.1.4), but with no legal target it resolves with no effect (1.7.7), so the mode
        can't be done at all. No catalog "choose one" has such a mode, so this is a synthetic
        program asked of `open_modes` directly; Rust `lab_target_open` reads `F_OPTIONAL` the same
        way."""
        e=self.e
        branches=[[{'op':'banish','optional':True,
                    'selector':{'type':'Character','side':'opponent','other':False,'state':None}}],
                  [{'op':'lore','amount':1}]]
        s=self.start([[],[]])
        self.assertEqual(e.open_modes(s,branches,0,None,{}),[1],'no opposing character: only the lore mode')
        s=self.start([[],[]],boards=[[],[self.fred]])
        self.assertEqual(e.open_modes(s,branches,0,None,{}),[0,1])


if __name__=='__main__':
    unittest.main()
