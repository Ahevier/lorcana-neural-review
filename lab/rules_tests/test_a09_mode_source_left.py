"""Unit a09_mode_source_left (known issue A09, its one residual): a "choose one" mode on "this
character" after this character has left play.

The only catalog "choose one" programs with a mode on the ability's own card (`self_op`), found by
walking every `branch` and `choice_mode` program: Tramp - Quick on His Feet, GIVE CHASE ("When you
play this character, choose one: • Exert chosen character with 1 ¤ or less. • This character gains
Rush this turn."), Camilo Madrigal - Prankster, MANY FORMS ("At the start of your turn, you may
choose one: • This character gets +1 ◊ this turn. • This character gains Challenger +2 this turn.")
and Mrs. Incredible - Super Stretchy, FLEXIBLE THINKING ("At the start of your turn, you may choose
one: • This character gains Evasive until the start of your next turn. • This character gets +1 ◊
this turn.").

Rules (references/rules-2026-10.txt): abilities that trigger together wait in the bag and the
active player chooses which resolves first (7.7.3.1, 7.7.4.2), so The Robot Queen's MAJOR
MALFUNCTION ("Whenever you play a character, you may pay 1 ⬡ and banish this item to deal 2 damage
to chosen character") can banish Tramp (2 ⛉) before GIVE CHASE resolves. A card that leaves play
becomes a new card (7.1.6), so an instruction on "this character" then has no card and doesn't
happen (6.1.1, 6.1.11.1): the VM's `self_op` finds no card by uid. 6.1.5.2: "If [A] can't be chosen,
then [B] has to be chosen, and vice versa"; a mode can't be chosen only when it can't be done at all
(docs/RULES-DECISIONS.md section 8, decision 4), and with no mode open the effect resolves with no
effect (1.7.7). `open_modes` used to count every `self_op` mode open. Whether a "you may" whose
instruction can't be done is still offered is open question B28: MANY FORMS' "you may" stays
offered. Real catalog cards unless a test says otherwise. The Rust side is
engine-rs/crates/engine/tests/fix_a09_mode_source_left.rs.
"""
import unittest

TRAMP='Tramp - Quick on His Feet'
QUEEN='The Robot Queen'
BASKET='Coconut Basket'
NOSE='Big Nose - Lovesick Poet'
MINNIE='Minnie Mouse - Curious Adventurer'
CAMILO='Camilo Madrigal - Prankster'
HELEN='Mrs. Incredible - Super Stretchy'


class ModeSourceLeft(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by["Hen Wen's Visions"]

    def acts(self,s):
        return self.e.legal_actions(s)

    def step(self,s,action):
        self.assertIn(action,self.acts(s))
        return self.e.step(s,action)

    def modes(self,s):
        return [a['index'] for a in self.acts(s) if a['kind'] in {'vm_branch','vm_choice_mode'}]

    def uid_of(self,s,seat,label):
        return next(b.uid for b in s.players[seat].board if self.e.cards[b.card]['label']==label)

    def deck(self):
        return [self.filler]*5

    def play(self,s,label):
        card=self.by[label]
        return self.step(s,next(a for a in self.acts(s) if a['kind']=='play' and s.players[s.active].hand[a['index']]==card))

    def remove(self,s,uid):
        """Constructed: the card leaves play (into its owner's discard) while its ability waits."""
        seat,b=self.e.find(s,uid)
        self.e._remove(s,seat,b,'discard')

    def enter(self,s,seat,label):
        """Constructed: a card from the hand enters play as a new permanent (a fresh uid)."""
        from engine import Permanent
        hand=s.players[seat].hand
        card=hand.pop(next(i for i,c in enumerate(hand) if c==self.by[label]))
        b=Permanent(s.next_uid,card)
        s.next_uid+=1
        s.players[seat].board.append(b)
        return b.uid

    def give_chase_after_the_robot_queen(self,foe):
        """Tramp (2 ⬡) played with The Robot Queen in play and 1 ⬡ left: GIVE CHASE and MAJOR
        MALFUNCTION wait in the bag; MAJOR MALFUNCTION resolves first, banishes the Queen and deals 2
        damage to Tramp, who is banished. Returns the game as GIVE CHASE resolves."""
        e=self.e
        s=e.scenario(hands=[[self.by[TRAMP]],[]],boards=[[self.by[QUEEN]],[self.by[foe]] if foe else []],
                     decks=[self.deck(),self.deck()],ink=(3,0))
        s=self.play(s,TRAMP)
        t,q=self.uid_of(s,0,TRAMP),self.uid_of(s,0,QUEEN)
        self.assertEqual(len(s.bag),2,'GIVE CHASE and MAJOR MALFUNCTION wait in the bag')
        k=next(i for i,item in enumerate(s.bag) if item['source']==q)
        s=self.step(s,{'kind':'resolve','index':k,'target':None})
        s=self.step(s,{'kind':'vm_damage_pay','target':t})
        self.assertIsNone(e.find(s,t)[1],'2 damage banished Tramp (2 ⛉)')
        self.assertIsNone(e.find(s,q)[1],'The Robot Queen banished itself')
        self.assertEqual([item['source'] for item in s.bag],[t],'GIVE CHASE still waits')
        return self.step(s,{'kind':'resolve','index':0,'target':None})

    def test_give_chase_after_the_robot_queen_banished_tramp_has_to_exert(self):
        """GIVE CHASE after The Robot Queen banished Tramp, Big Nose - Lovesick Poet (1 ¤) in play:
        "This character gains Rush this turn" can't be done at all (7.1.6, 6.1.1), so the exert has
        to be chosen (6.1.5.2; decision 4) and Big Nose is exerted. Both modes used to be offered,
        and the Rush mode did nothing, sparing Big Nose. A legal sequence of a real game."""
        s=self.give_chase_after_the_robot_queen(NOSE)
        self.assertEqual(self.modes(s),[0],'GIVE CHASE (Tramp - Quick on His Feet) after The Robot Queen banished '
                         'him: the Rush mode is on "this character", who has left play (7.1.6), so only the exert '
                         'can be chosen (6.1.5.2)')
        s=self.step(s,{'kind':'vm_branch','index':0})
        n=self.uid_of(s,1,NOSE)
        s=self.step(s,{'kind':'vm_target','target':n})
        self.assertFalse(s.selection or s.bag)
        self.assertFalse(self.e.find(s,n)[1].ready,'Big Nose - Lovesick Poet was exerted')

    def test_give_chase_with_tramp_gone_and_nothing_to_exert_resolves_with_no_effect(self):
        """The same with no character of 1 ¤ or less: neither mode can be done at all, so GIVE
        CHASE resolves with no effect (1.7.7). The Rush mode used to be offered alone."""
        s=self.give_chase_after_the_robot_queen(None)
        self.assertIsNone(s.selection,'no mode can be chosen: GIVE CHASE resolves with no effect (1.7.7)')
        self.assertEqual(s.bag,[])

    def test_give_chase_a_card_that_entered_play_since_is_not_this_character(self):
        """Constructed: Tramp is played with Coconut Basket in play (GIVE CHASE and CONSIDER THE
        COCONUT wait in the bag), leaves play while they wait, and Minnie Mouse - Curious Adventurer
        enters play: she is another card (7.1.6; a fresh uid), so the Rush mode still can't be done
        at all and only the exert is offered."""
        e=self.e
        s=e.scenario(hands=[[self.by[TRAMP],self.by[MINNIE]],[]],boards=[[self.by[BASKET]],[self.by[NOSE]]],
                     decks=[self.deck(),self.deck()],ink=(2,0))
        s=self.play(s,TRAMP)
        t=self.uid_of(s,0,TRAMP)
        self.assertEqual(len(s.bag),2,'GIVE CHASE and CONSIDER THE COCONUT wait in the bag')
        self.remove(s,t)
        m=self.enter(s,0,MINNIE)
        k=next(i for i,item in enumerate(s.bag) if item['source']==t)
        s=self.step(s,{'kind':'resolve','index':k,'target':None})
        self.assertEqual(self.modes(s),[0],'the card that entered play isn\'t "this character": only the exert')
        s=self.step(s,{'kind':'vm_branch','index':0})
        n=self.uid_of(s,1,NOSE)
        s=self.step(s,{'kind':'vm_target','target':n})
        self.assertFalse(e.find(s,n)[1].ready,'Big Nose - Lovesick Poet was exerted')
        self.assertTrue(e.find(s,m)[1].ready,'Minnie (2 ¤) is untouched')

    def at_turn_start(self,labels,hand=()):
        """Player 0 has `labels` in play; both players end a turn and player 0's next turn starts.
        Returns the game at the first decision of that turn."""
        e=self.e
        s=e.scenario(hands=[[self.by[h] for h in hand],[]],boards=[[self.by[l] for l in labels],[]],
                     decks=[self.deck(),self.deck()])
        s=self.step(s,{'kind':'end'})
        while s.selection or s.bag:
            s=e.step(s,self.acts(s)[0])
        self.assertEqual(s.active,1)
        return self.step(s,{'kind':'end'})

    def resolve_both_with_no_mode(self,s,accept):
        """Resolve MANY FORMS and FLEXIBLE THINKING, answering each "you may" with `accept`. Each
        "you may" is offered (B28, unchanged); accepting offers no mode, because every mode is on
        "this character" and the card has left play (7.1.6; 6.1.5.2, 1.7.7)."""
        for k in range(2):
            yes={'kind':'resolve','index':0,'target':None}
            no={'kind':'resolve','index':0,'skip':True}
            self.assertIn(yes,self.acts(s),f'ability {k}: its "you may" is offered')
            self.assertIn(no,self.acts(s))
            s=self.e.step(s,yes if accept else no)
            self.assertNotEqual((s.selection or {}).get('kind'),'branch',
                                f'ability {k} accepted after its card left play: no mode is offered')
        self.assertFalse(s.selection or s.bag)
        return s

    def outcome(self,s):
        p=s.players[0]
        return (p.lore,sorted(self.e.cards[c]['label'] for c in p.hand),sorted(self.e.cards[c]['label'] for c in p.discard),
                [(self.e.cards[b.card]['label'],b.ready,b.damage) for b in p.board],len(s.timed))

    def test_many_forms_and_flexible_thinking_offer_no_mode_once_their_cards_left_play(self):
        """Camilo Madrigal - Prankster and Mrs. Incredible - Super Stretchy leave play while MANY FORMS
        and FLEXIBLE THINKING wait in the bag (constructed). Each "you may" is still offered, but
        accepting offers no mode and ends exactly as declining does. Both modes of each used to be
        offered, and did nothing."""
        s=self.at_turn_start([CAMILO,HELEN])
        self.assertEqual(len(s.bag),2,'MANY FORMS and FLEXIBLE THINKING wait in the bag')
        for item in list(s.bag):
            self.remove(s,item['source'])
        from copy import deepcopy
        accepted=self.resolve_both_with_no_mode(deepcopy(s),True)
        declined=self.resolve_both_with_no_mode(s,False)
        self.assertEqual(self.outcome(accepted),self.outcome(declined),'accepting ends exactly as declining does')

    def test_many_forms_and_flexible_thinking_ignore_cards_that_entered_play_since(self):
        """The same with two Minnie Mouse - Curious Adventurer entering play after the two cards left:
        they aren't "this character" (7.1.6), so no mode is offered and neither gets +1 ◊,
        Challenger or Evasive."""
        e=self.e
        s=self.at_turn_start([CAMILO,HELEN],hand=(MINNIE,MINNIE))
        for item in list(s.bag):
            self.remove(s,item['source'])
        minnies=[self.enter(s,0,MINNIE) for _ in range(2)]
        s=self.resolve_both_with_no_mode(s,True)
        for uid in minnies:
            b=e.find(s,uid)[1]
            self.assertEqual(e.stat(b,'lore',s),1,'no +1 ◊ for a card that entered play since')
            self.assertFalse({'Evasive','Challenger'}&set(e.keywords(s,b)),'no Evasive or Challenger')

    def test_control_every_mode_is_offered_while_the_card_is_in_play(self):
        """Control (passes before and after the fix): with the cards in play, MANY FORMS and
        FLEXIBLE THINKING offer both modes once accepted, and GIVE CHASE offers both modes with Big
        Nose in play."""
        e=self.e
        s=self.at_turn_start([CAMILO,HELEN])
        s=self.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(self.modes(s),[0,1],'accepted with its card in play: both modes')
        s=self.step(s,{'kind':'vm_branch','index':0})
        s=self.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(self.modes(s),[0,1],'the other ability, its card in play: both modes')
        s=e.scenario(hands=[[self.by[TRAMP]],[]],boards=[[],[self.by[NOSE]]],decks=[self.deck(),self.deck()],ink=(2,0))
        s=self.play(s,TRAMP)
        if not s.selection:
            s=self.step(s,self.acts(s)[0])
        self.assertEqual(self.modes(s),[0,1],'GIVE CHASE with Tramp in play: both modes')

    def test_latent_a_this_character_selector_mode_is_closed_once_its_card_has_left_play(self):
        """Latent path (no catalog "choose one" reaches it): a mode on "this character" written as a
        `self` selector rather than a `self_op` (here Lenny - Toy Binoculars' "ready this character"
        instruction), asked of `open_modes` directly. The VM's target step offers only the source,
        so once it has left play (7.1.6) the mode can't be done at all; in play both modes are open.
        Rust `lab_target_open` reads `self_only` the same way."""
        e=self.e
        branches=[[{'op':'lore','amount':1}],
                  [{'op':'ready','selector':{'type':'Character','side':'own','self':True}}]]
        s=e.scenario(boards=[[self.by[TRAMP]],[]],decks=[self.deck(),self.deck()])
        t=self.uid_of(s,0,TRAMP)
        self.assertEqual(e.open_modes(s,branches,0,t,{}),[0,1],'its card in play: both modes')
        self.remove(s,t)
        self.assertEqual(e.open_modes(s,branches,0,t,{}),[0],'its card gone: only the lore mode')


if __name__=='__main__':
    unittest.main()
