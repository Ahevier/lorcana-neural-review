"""Unit reveal_otherwise (known issues A11 and A12): a declined "may" on a revealed or looked-at card
takes "Otherwise" (decision 6, docs/RULES-DECISIONS.md section 10 in engine-rs).

Rules references are to references/rules-2026-10.txt. Rule 1.1.4: "For the purposes of gameplay, the
English cards, rules, rulings, and clarifications are the official versions." The official Prophetic
Vision ruling (references/attack-of-the-vine-set-notes.txt lines 1285-1290), on "If it's an action
card, you may play it for free. Otherwise, put it on the bottom of your deck, then each opponent loses
1 lore and you gain 1 lore.": "If the revealed card isn't an action card or you reveal an action card
and choose not to play it, that's when the lore gain and loss occur." So declining the "may" takes the
"Otherwise" branch, and the cards below use the same construction: a declined card goes where
"Otherwise" says. Rule 1.4.3: "That player makes any decisions necessary for the card and its effects
unless otherwise specified."

Root causes: (A11) reveal_rules.py `compile_reveal` compiled the decline of six reveals as
`on_decline: "top"` whatever "Otherwise" says; (A12) Charles Muntz - Obsessive Explorer's look
(`conditional_rest`) ended FIND THAT BIRD! on a declined Kevin, the card left on top with no choice.
Real catalog cards, compiled from the current compiler; the saved catalog is checked as well.
"""
import json
import unittest

import lab
from engine import Engine
from rules_catalog import compile_catalog

ALAN='Alan-a-Dale - Loyal Bard'        # a character card, cost 2, with Singer 4
VISIONS="Hen Wen's Visions"            # an action card that isn't a song
LANTERN='Lantern'                      # an item card that matches none of these filters


class RevealOtherwise(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)

    def acts(self,s):
        return self.e.legal_actions(s)

    def labels(self,cards):
        return [self.e.cards[c]['label'] for c in cards]

    def deck_with(self,top):
        """Player 0's deck, top card first: `top` and then five Lanterns, so top and bottom differ."""
        return [self.by[top]]+[self.by[LANTERN]]*5

    def open_state(self,s):
        return bool(s.selection or s.bag or s.pending or any(a['kind']=='resolve_action' for a in self.acts(s)))

    def to_choice(self,s):
        """Resolve until a revealed card's take-or-decline choice, or until nothing is left; a "you may
        reveal" is accepted (declining it is unit declined_reveal's question, not this one)."""
        for _ in range(40):
            acts=self.acts(s)
            if any(a['kind']=='vm_reveal_decline' for a in acts) or not self.open_state(s):
                return s
            s=self.e.step(s,next(a for a in acts if not a.get('skip')))
        self.fail('never reached the choice')

    def finish(self,s):
        for _ in range(40):
            if not self.open_state(s):
                return s
            acts=self.acts(s)
            self.assertNotIn('vm_reveal_decline',[a['kind'] for a in acts],'an unexpected take-or-decline choice')
            s=self.e.step(s,acts[0])
        self.fail('did not settle')

    def check_otherwise(self,start,hit,miss,took):
        """The three outcomes of one "If it's [kind], you may [take or play] it. Otherwise, put it on
        the bottom of your deck." `start(top)` puts `top` on player 0's deck and triggers the ability."""
        s=start(hit)
        self.assertEqual(s.selection['kind'],'reveal_top_choice')
        self.assertEqual(s.selection['player'],0)
        self.assertIn('vm_reveal_decline',[a['kind'] for a in self.acts(s)],'"you may" (6.1.4): the take can be declined')
        declined=self.finish(self.e.step(s,{'kind':'vm_reveal_decline'}))
        self.assertEqual(self.labels(declined.players[0].deck),[LANTERN]*5+[hit],
                         'decision 6: the declined card takes "Otherwise", the bottom of the deck')
        taken=self.finish(self.e.step(s,next(a for a in self.acts(s) if a['kind']!='vm_reveal_decline')))
        took(taken)
        self.assertEqual(self.labels(taken.players[0].deck),[LANTERN]*5)
        s=start(miss)
        self.assertNotIn('vm_reveal_decline',[a['kind'] for a in self.acts(s)],'no take is offered for another kind of card')
        s=self.finish(s)
        self.assertEqual(self.labels(s.players[0].deck),[LANTERN]*5+[miss],'"Otherwise": the bottom of the deck')

    def in_hand(self,name):
        return lambda s:self.assertEqual(self.labels(s.players[0].hand),[name])

    def play_card(self,s):
        return self.e.step(s,next(a for a in self.acts(s) if a['kind']=='play'))

    def test_abby_park_intense_fan_declined_singer_goes_to_the_bottom(self):
        """Abby Park - Intense Fan, DREAM COME TRUE: "When you play this character, reveal the top card of
        your deck. If it's a character card with Singer or a song card, you may put it into your hand.
        Otherwise, put it on the bottom of your deck." Decision 6 (1.1.4, the Prophetic Vision ruling)."""
        def start(top):
            s=self.e.scenario(hands=[[self.by['Abby Park - Intense Fan']],[]],decks=[self.deck_with(top),[self.by[LANTERN]]*5],ink=(4,0))
            return self.to_choice(self.play_card(s))
        self.check_otherwise(start,ALAN,VISIONS,self.in_hand(ALAN))

    def test_belle_reflective_writer_declined_action_goes_to_the_bottom(self):
        """Belle - Reflective Writer, CITY ADVENTURES: "When you play this character, reveal the top card
        of your deck. If it's an item card named Belle's City Guide or an action card, you may put it into
        your hand. Otherwise, put it on the bottom of your deck." Decision 6 (1.1.4)."""
        def start(top):
            s=self.e.scenario(hands=[[self.by['Belle - Reflective Writer']],[]],decks=[self.deck_with(top),[self.by[LANTERN]]*5],ink=(2,0))
            return self.to_choice(self.play_card(s))
        self.check_otherwise(start,VISIONS,ALAN,self.in_hand(VISIONS))

    def test_john_smiths_compass_declined_character_goes_to_the_bottom(self):
        """John Smith's Compass, YOUR PATH: "At the end of your turn, if none of your characters challenged
        this turn, reveal the top card of your deck. If it's a character card with cost 3 or less or named
        Pocahontas, you may put it into your hand. Otherwise, put it on the bottom of your deck." Decision 6
        (1.1.4)."""
        def start(top):
            s=self.e.scenario(boards=[[self.by["John Smith's Compass"]],[]],decks=[self.deck_with(top),[self.by[LANTERN]]*5])
            return self.to_choice(self.e.step(s,{'kind':'end'}))
        self.check_otherwise(start,ALAN,VISIONS,self.in_hand(ALAN))

    def test_monterey_jack_watchful_ranger_declined_character_goes_to_the_bottom(self):
        """Monterey Jack - Watchful Ranger, BIRD'S-EYE VIEW: "When you play this character, you may reveal
        the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put
        it on the bottom of your deck." The reveal accepted, the take declined: decision 6 (1.1.4)."""
        def start(top):
            s=self.e.scenario(hands=[[self.by['Monterey Jack - Watchful Ranger']],[]],decks=[self.deck_with(top),[self.by[LANTERN]]*5],ink=(3,0))
            return self.to_choice(self.play_card(s))
        self.check_otherwise(start,ALAN,VISIONS,self.in_hand(ALAN))

    def test_simba_king_in_the_making_declined_free_play_goes_to_the_bottom(self):
        """Simba - King in the Making, TIMELY ALLIANCE: "Whenever you put a card under this character, you
        may reveal the top card of your deck. If it's a character card, you may play that character for
        free and they enter play exerted. Otherwise, put it on the bottom of your deck." Boost puts the top
        card under him; the reveal accepted, the play declined: decision 6 (1.1.4)."""
        def start(top):
            deck=[self.by[LANTERN]]+self.deck_with(top)           # Boost takes the first Lantern
            s=self.e.scenario(boards=[[self.by['Simba - King in the Making']],[]],decks=[deck,[self.by[LANTERN]]*5],ink=(3,0))
            return self.to_choice(self.e.step(s,{'kind':'boost','source':1}))

        def played(s):
            alan=[b for b in s.players[0].board if self.e.cards[b.card]['label']==ALAN]
            self.assertEqual(len(alan),1,'played for free')
            self.assertFalse(alan[0].ready,'"they enter play exerted"')
        self.check_otherwise(start,ALAN,VISIONS,played)

    def test_mike_wazowski_heroic_climber_each_declined_character_goes_to_its_players_bottom(self):
        """Mike Wazowski - Heroic Climber, FIND A FRIEND: "When you play this character and whenever he
        quests, each player reveals the top card of their deck. If it's a character card, they may put it
        into their hand. Otherwise, put it on the bottom of their deck." Each player decides for their own
        card ("they may", 1.4.3); a declined one takes "Otherwise": decision 6 (1.1.4)."""
        e=self.e

        def start(top0,top1):
            s=e.scenario(hands=[[self.by['Mike Wazowski - Heroic Climber']],[]],
                         decks=[self.deck_with(top0),self.deck_with(top1)],ink=(2,0))
            return self.to_choice(self.play_card(s))

        for take0,take1 in [(False,False),(True,False),(False,True)]:
            with self.subTest(take0=take0,take1=take1):
                s=start(ALAN,ALAN)
                for player,take in ((0,take0),(1,take1)):
                    self.assertEqual((s.selection['kind'],s.selection['player']),('reveal_top_choice',player))
                    s=self.to_choice(e.step(s,{'kind':'vm_reveal_take','index':0} if take else {'kind':'vm_reveal_decline'}))
                s=self.finish(s)
                for player,take in ((0,take0),(1,take1)):
                    p=s.players[player]
                    self.assertEqual(self.labels(p.hand),[ALAN] if take else [])
                    self.assertEqual(self.labels(p.deck),[LANTERN]*5+([] if take else [ALAN]),
                                     f'player {player}: a declined character goes to the bottom of their deck')
        s=self.finish(start(VISIONS,VISIONS))
        for p in s.players:
            self.assertEqual(self.labels(p.deck),[LANTERN]*5+[VISIONS])

    def test_charles_muntz_declined_kevin_goes_on_either_the_top_or_the_bottom(self):
        """Charles Muntz - Obsessive Explorer, FIND THAT BIRD!: "Whenever this character quests, look at
        the top card of your deck. If it's a character card named Kevin, you may reveal it and put it into
        your hand to gain 3 lore. Otherwise, put it on either the top or the bottom of your deck." A declined
        Kevin takes "Otherwise" (decision 6, 1.1.4): his player chooses the top or the bottom (1.4.3), and
        no 3 lore is gained."""
        e=self.e
        kevin='Kevin - Flightless Bird'
        s=e.scenario(boards=[[self.by['Charles Muntz - Obsessive Explorer']],[]],decks=[self.deck_with(kevin),[self.by[LANTERN]]*5])
        s=self.to_choice(e.step(s,{'kind':'quest','source':1}))
        quested=s.players[0].lore
        self.assertEqual(sorted(a['kind'] for a in self.acts(s)),['vm_reveal_decline','vm_reveal_take'])
        taken=self.finish(e.step(s,{'kind':'vm_reveal_take','index':0}))
        self.assertEqual((self.labels(taken.players[0].hand),taken.players[0].lore),([kevin],quested+3))
        s=e.step(s,{'kind':'vm_reveal_decline'})
        self.assertEqual(s.selection['player'],0)
        self.assertEqual(self.acts(s),[{'kind':'vm_reveal_place','destination':'top'},{'kind':'vm_reveal_place','destination':'bottom'}],
                         'decision 6: the declined Kevin goes on either the top or the bottom')
        bottom=self.finish(e.step(s,{'kind':'vm_reveal_place','destination':'bottom'}))
        self.assertEqual(self.labels(bottom.players[0].deck),[LANTERN]*5+[kevin])
        self.assertEqual((bottom.players[0].hand,bottom.players[0].lore),([],quested),'no 3 lore: Kevin was not taken')
        top=self.finish(e.step(s,{'kind':'vm_reveal_place','destination':'top'}))
        self.assertEqual(self.labels(top.players[0].deck),[kevin]+[LANTERN]*5)

    def test_compiled_decline_goes_where_otherwise_says(self):
        """Every compiled reveal whose take can be declined sends a declined card where its "Otherwise"
        sends a card of another kind (`on_decline` = `on_miss`; decision 6), in the compiler and in the
        saved catalog the play page and the Rust export read; no look keeps a declined card back from
        its "Otherwise" placement (`conditional_rest`)."""
        saved=json.loads((lab.ROOT/'output/core/executable.json').read_text())['definitions']
        compiled=self.e.cards
        for source,cards in (('compiled',compiled),('saved',saved)):
            rows=[]

            def walk(x,label):
                if isinstance(x,dict):
                    if 'on_decline' in x or 'conditional_rest' in x:
                        rows.append((label,x.get('on_miss'),x.get('on_decline'),'conditional_rest' in x))
                    for v in x.values():
                        walk(v,label)
                elif isinstance(x,list):
                    for v in x:
                        walk(v,label)
            for card in cards.values():
                walk(card.get('effects',[]),card['label'])
            with self.subTest(source=source):
                labels={row[0] for row in rows}
                for name in ('Abby Park - Intense Fan','Belle - Reflective Writer',"John Smith's Compass",
                             'Mike Wazowski - Heroic Climber','Monterey Jack - Watchful Ranger','Simba - King in the Making'):
                    self.assertIn(name,labels)
                self.assertEqual([row for row in rows if row[1]!=row[2] or row[3]],[])


if __name__=='__main__':
    unittest.main()
