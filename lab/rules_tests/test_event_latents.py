"""Fix unit event_latents (known issue D23, parts (b), (c) and (d)): the event's card ("them",
"that character") is the same card everywhere the Python engine looks for it.

Rules references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).
"Them" / "that character" is the event's card (6.1.11), and it stays that card only while it stays in
its stack, on top or covered by a Shift since (8.10.5). A card that leaves the stack is a new card
(7.1.6), so the part of an effect looking for it in play finds nothing (6.1.11.1), even when its
stack keeps the same uid (a Temporary Shift return: 8.10.8.5 "return only that card") or the same
physical card comes back. None of these paths is reached by a Core sequence (D23); each test drives
its path directly on real catalog cards.

(b) damage_rules.py's `damage_barrier` (Rapunzel - Ready for Adventure, ACT OF KINDNESS: "the next
time they would be dealt damage they take no damage instead") and `exclude_event_subject` (Wasabi -
Called into Battle, Mulan - Elite Archer: "other chosen characters") took the event's uid alone,
while resolution.py's `ref: event_subject` (and Rust's `event_subject`, behind `ref_subject` and
`dg_pool`) also checks the card itself. Now all three read resolution.py `event_subject_uid`.

(c) The Python engine tells the event's card by instance and discard stay, so it can't tell a card
that left its stack for the hand and was shifted back from the hand. That Shift now stops loudly
(shift_rules.py `refuse_event_card_back`) instead of taking the new card as "them".

(d) floating.py `emit_floating` gave a floating ability's event the new event's card instance but
kept the creating ability's `event_stay`; now the stay is the new event card's, as events.py `_emit`
records it.
"""
import unittest

from card_identity import discard_stay


class EventLatentChecks(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.guardian=cls.by['Mirabel Madrigal - Family Guardian']  # MIRACULOUS PROTECTION
        cls.vocalist=cls.by['Meilin Lee - Lead Vocalist']          # cost 1, Red Panda
        cls.popular=cls.by['Meilin Lee - Popular Red Panda']       # Temporary Shift 3
        cls.sun_yee=cls.by['Sun Yee - Red Panda Spirit']           # Temporary Red Panda Shift 2
        cls.rapunzel=cls.by['Rapunzel - Ready for Adventure']      # ACT OF KINDNESS
        cls.wasabi=cls.by['Wasabi - Called into Battle']           # exclude_event_subject
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s,kind=None):
        return [a for a in self.e.legal_actions(s) if kind is None or a['kind']==kind]

    def settle(self,s):
        for _ in range(60):
            if not (s.selection or s.bag or s.pending):
                return s
            acts=self.acts(s)
            s=self.e.step(s,next(a for a in acts if a.get('accept') is not False and not a.get('skip')))
        self.fail('did not settle')

    def stack(self,s,uid):
        return self.e.find(s,uid)[1]

    def popular_on_vocalist(self,extra=(),spare=False):
        """Meilin Lee - Popular Red Panda Temporary-shifted onto Meilin Lee - Lead Vocalist (player 0),
        with `extra` cards in play. With `spare`, Sun Yee - Red Panda Spirit is Temporary-shifted onto a
        second Lead Vocalist, so its return keeps the end-of-turn bag open after Popular Red Panda's.
        Returns the state, the stack's uid and Popular Red Panda's physical card."""
        board=[{'card':self.vocalist,'dry':True}]+([{'card':self.vocalist,'dry':True}] if spare else [])
        board+=[{'card':c,'dry':True} for c in extra]
        hand=[self.popular]+([self.sun_yee] if spare else [])
        s=self.e.scenario(hands=[hand,[]],boards=[board,[]],decks=[[self.filler]*6,[self.filler]*6],ink=(5,0))
        uid=s.players[0].board[0].uid
        for card,onto in [(self.popular,uid)]+([(self.sun_yee,s.players[0].board[1].uid)] if spare else []):
            hand_now=s.players[0].hand
            action=next(a for a in self.acts(s,'shift_variant') if hand_now[a['index']]==card and a.get('source')==onto and not a.get('exerted'))
            s=self.settle(self.e.step(s,action))
        b=self.stack(s,uid)
        self.assertEqual((b.card,[u['card'] for u in b.under]),(self.popular,[self.vocalist]))
        return s,uid,b.card

    def event_on(self,s,uid,card):
        """An event context naming the card `card` of the stack `uid`, as events.py `_emit` records it
        while that card is in play (the context resolution.py hands an ability's operations)."""
        return {'event':{'event':'support_chosen','event_player':0,'event_uid':uid,
                         'event_instance':card.instance,'event_stay':discard_stay(s,card)}}

    def return_popular(self,s,uid,card):
        """Popular Red Panda's Temporary return (8.10.8.5): only that card goes to the hand, and Lead
        Vocalist is on top of the same stack again, under the same uid."""
        self.e.resolve_temporary_return(s,0,uid,{'source_instance':card.instance},{})
        b=self.stack(s,uid)
        self.assertEqual((b.card,b.under),(self.vocalist,[]),'Lead Vocalist is the top card again, same uid')
        self.assertEqual([c.instance for c in s.players[0].hand],[card.instance])

    def barriers_on(self,s,uid):
        return [r for r in s.timed if r.get('damage_replacement')=='next_dealt_prevention' and self.e.resolve_uid(s,r['target'])==uid]

    def test_b_no_barrier_for_the_card_a_temporary_return_uncovered(self):
        """ACT OF KINDNESS ("until the start of your next turn, the next time they would be dealt damage
        they take no damage instead") resolves after the character chosen for Support, Popular Red
        Panda, has returned to the hand (8.10.8.5). "They" is a new card in the hand (7.1.6), and Lead
        Vocalist, now on top under the same uid, was never chosen (5.1.1.5, 5.1.1.8): no barrier is made
        (6.1.11.1), and the operation fails. Python gave the barrier to Lead Vocalist."""
        s,uid,card=self.popular_on_vocalist(extra=[self.rapunzel])
        source=s.players[0].board[1].uid
        context=self.event_on(s,uid,card)
        self.return_popular(s,uid,card)
        op={'op':'damage_barrier','ref':'event_subject','duration':'next_start'}
        self.e.start_damage(s,op,[],0,source,context)
        self.assertEqual(self.barriers_on(s,uid),[],'no barrier for the card the return uncovered')
        self.assertFalse(context['success'])

    def test_b_control_the_barrier_goes_to_them_while_they_stay(self):
        """Control: with Popular Red Panda still on top, ACT OF KINDNESS gives the stack its barrier."""
        s,uid,card=self.popular_on_vocalist(extra=[self.rapunzel])
        source=s.players[0].board[1].uid
        context=self.event_on(s,uid,card)
        self.e.start_damage(s,{'op':'damage_barrier','ref':'event_subject','duration':'next_start'},[],0,source,context)
        self.assertEqual(len(self.barriers_on(s,uid)),1)
        self.assertTrue(context['success'])

    def damage_group_pool(self,returned):
        """Wasabi - Called into Battle's `damage_choose_group` ("deal damage ... to another chosen
        character", the event's card excluded) with Popular Red Panda as the event's card; with
        `returned`, it has gone back to the hand first. A second Lead Vocalist keeps the pool from
        being empty either way. Returns the offered pool and the stack's uid."""
        s,uid,card=self.popular_on_vocalist(extra=[self.wasabi,self.vocalist])
        source=s.players[0].board[1].uid
        context=self.event_on(s,uid,card)
        if returned:
            self.return_popular(s,uid,card)
        op={'op':'damage_choose_group','target_filter':{'type':'Character','side':'any','other':True,'state':None},
            'minimum':1,'maximum':1,'amount':1,'exclude_event_subject':True}
        self.assertTrue(self.e.start_damage(s,op,[],0,source,context))
        return s.selection['pool'],uid

    def test_b_the_card_a_temporary_return_uncovered_is_one_of_the_other_characters(self):
        """The character the event named (Popular Red Panda) has left its stack for the hand, so it is
        not in play to be left out; Lead Vocalist, on top under the same uid, was never that character
        and can be chosen (6.1.11.1, 7.1.6, 5.1.1.5). Python left out whatever card held the uid."""
        pool,uid=self.damage_group_pool(returned=True)
        self.assertIn(uid,pool)

    def test_b_control_the_event_card_itself_is_left_out(self):
        """Control: with Popular Red Panda still on top it is the event's card, and it is left out."""
        pool,uid=self.damage_group_pool(returned=False)
        self.assertNotIn(uid,pool)

    def protection_waits_for_the_returned_card(self):
        """Mirabel Madrigal - Family Guardian in play; Popular Red Panda (2 damage) Temporary-shifted onto
        an exerted Lead Vocalist, Sun Yee's spare stack keeping the end-of-turn bag open. At the end of
        the turn Popular Red Panda's return removes its damage (MIRACULOUS PROTECTION triggers on it:
        "ready them") and sends it to the hand. Returns the state, the stack's uid and the card in hand."""
        board=[{'card':self.guardian,'dry':True},{'card':self.vocalist,'dry':True,'ready':False},{'card':self.vocalist,'dry':True}]
        s=self.e.scenario(hands=[[self.popular,self.sun_yee],[]],boards=[board,[]],
                          decks=[[self.filler]*6,[self.filler]*6],ink=(5,0))
        uid,spare=s.players[0].board[1].uid,s.players[0].board[2].uid
        for card,onto in ((self.popular,uid),(self.sun_yee,spare)):
            hand=s.players[0].hand
            action=next(a for a in self.acts(s,'shift_variant') if hand[a['index']]==card and a.get('source')==onto and not a.get('exerted'))
            s=self.settle(self.e.step(s,action))
        instance=self.stack(s,uid).card.instance
        self.stack(s,uid).damage=2
        s=self.e.step(s,{'kind':'end'})
        ret=next(a for a in self.acts(s,'resolve') if s.bag[a['index']]['effect']['operations'][0].get('op')=='temporary_return'
                 and s.bag[a['index']]['effect']['operations'][0].get('source_instance')==instance)
        s=self.e.step(s,ret)
        self.assertEqual(self.stack(s,uid).card,self.vocalist)
        waiting=[i for i in s.bag if i['effect'].get('source_text','').startswith('MIRACULOUS PROTECTION')]
        self.assertEqual(len(waiting),1,'MIRACULOUS PROTECTION waits, naming the returned card')
        self.assertEqual(waiting[0]['effect']['event_context']['event_instance'],instance)
        card=next(c for c in s.players[0].hand if c.instance==instance)
        return s,uid,card

    def test_c_shifting_them_back_from_the_hand_stops_loudly(self):
        """While MIRACULOUS PROTECTION waits for the Popular Red Panda that returned to the hand, a Shift
        of that card from the hand back onto the same stack (no Core card offers one in the end-of-turn
        bag) would make it a new card (7.1.6), which "ready them" must not find (6.1.11.1). The Python
        engine can't tell it from the card that left (same instance, same discard stay), so the Shift
        is refused, naming the limit."""
        s,uid,card=self.protection_waits_for_the_returned_card()
        s.players[0].hand.remove(card)
        with self.assertRaisesRegex(RuntimeError,r'D23 \(c\)'):
            self.e.cover_shift_bases(s,0,card,[self.stack(s,uid)])

    def test_c_control_the_card_back_through_a_discard_is_told_apart(self):
        """Control: the same card after a trip through the discard (BOTTOMLESS PIT then FRESH START in
        test_a46_temporary_return_subject) has a new discard stay, which `event_subject_uid` tells apart,
        so its Shift back is allowed and "them" isn't found."""
        s,uid,card=self.protection_waits_for_the_returned_card()
        s.players[0].hand.remove(card)
        self.e._to_discard(s,0,[card],'hand')
        s.players[0].discard.remove(card)
        b,_,_=self.e.cover_shift_bases(s,0,card,[self.stack(s,uid)])
        self.assertEqual(b.card.instance,card.instance)
        waiting=next(i for i in s.bag if i['effect'].get('source_text','').startswith('MIRACULOUS PROTECTION'))
        self.assertIsNone(self.e.event_subject_uid(s,{'event':waiting['effect']['event_context']}),'not "them": a new card')

    def test_d_a_floating_abilitys_event_names_its_own_cards_stay(self):
        """A floating ability triggered by a later event (6.2.7.1) gets that event's card, with that card's
        own stay: Lead Vocalist's instance and stay, not the stay recorded for the card the creating
        ability's event named (Popular Red Panda, in the hand now). The row's recorded stay is set to
        one Lead Vocalist doesn't have, so the two can be told apart (both cards are on their first
        stay here). Python kept the row's stay beside the new instance."""
        s,uid,card=self.popular_on_vocalist()
        created=self.event_on(s,uid,card)['event']
        self.return_popular(s,uid,card)
        effect={'trigger':'event','listen':{'events':['quested'],'side':'own'},'operations':[{'op':'draw','amount':1}]}
        s.floating.append({'id':s.next_floating,'owner':0,'source':uid,'card':None,'effect':effect,
                           'context':{**created,'event_stay':created['event_stay']+7},'once':True})
        s.next_floating+=1
        b=self.stack(s,uid)
        before=len(s.bag)
        self.e.emit_floating(s,'quested',0,b,self.e.cards[b.card],{})
        self.assertEqual(len(s.bag),before+1,'the floating ability triggered')
        facts=s.bag[-1]['effect']['event_context']
        self.assertEqual((facts['event_instance'],facts['event_stay']),(b.card.instance,discard_stay(s,b.card)))


if __name__=='__main__':
    unittest.main()
