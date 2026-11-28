"""Unit port-A43 (known issue A43): an "if" about the card an ability handled is checked before its "may".

Rule 6.7.2.1: "if the effect includes a secondary “if” condition, make any choices required by the
secondary “if” condition and check if the condition is true or false (see 6.2.4). If that condition
is false, the effect resolves with no effect. Otherwise, proceed to the next step." The "may" (6.1.4)
is a choice of step 6.7.2.3, so a false "if" means the "may" is never offered (6.1.16.2: "While the
checked condition is false, the effect doesn’t apply"; 6.2.4: "If the condition is false, the
ability resolves with no effect"). Rule 6.2.5 makes the second sentence of Widow Tweed and Tiana an
effect of its own, so its "if" is checked after the first sentence's return or discard.

play_rules.py compiles three "If [those cards are X], you may play them" sentences into a play
instruction bound to cards an earlier part handled (`instance_context_field`,
`instances_context_field`, `instances_event_field`), whose filter is the "if". Python offered the
"may" first and then found nothing to play. Real catalog cards, current text (rule 1.1.5); rules
references are to references/rules-2026-10.txt.

Run from the lab root: python3 -B -m unittest rules_tests.test_port_a43
"""
import unittest

from card_identity import physical_cards


class ConditionBeforeMayChecks(unittest.TestCase):
    """Rule 6.7.2.1 on Widow Tweed - Kindly Soul, Tiana - Party Hostess and Sulley & Boo - Scare
    Buddies (the patch r6/patches/condition-checks.patch, ConditionBeforeMayChecks)."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s):
        return self.e.legal_actions(s)

    def scenario(self,hands,boards=([],[]),deck=None,ink=0,discard=()):
        e=self.e
        s=e.scenario(hands=[[self.by[x] for x in hands],[]],boards=list(boards),
                     decks=[[self.by[x] for x in deck] if deck else [self.filler]*6,[self.filler]*6],ink=(ink,0))
        s.players[0].discard=[e._physical(s,self.by[x]) for x in discard]
        s.initial_counts=e.inventory(s)
        s.initial_physical=sorted(c.instance for c in physical_cards(s))
        return s

    def play(self,s,label):
        return self.e.step(s,next(a for a in self.acts(s) if a['kind']=='play'
                                  and self.e.cards[s.players[0].hand[a['index']]]['label']==label))

    def labels(self,cards):
        return sorted(self.e.cards[c]['label'] for c in cards)

    def may_offered(self,s):
        return any(a.get('skip') or a.get('accept') is False for a in self.acts(s))

    def settled(self,s):
        return not (s.selection or s.bag or s.pending)

    def test_widow_tweed_offers_the_may_only_when_the_returned_card_is_named_tod(self):
        """Widow Tweed - Kindly Soul, I'VE GOT YOU: "When you play this character, return a character
        card from your discard to your hand. If that character is named Tod, you may play him for
        free." "That character" is the returned card (6.1.11); returned Abuelita, or nothing, is not
        named Tod, so the effect resolves with no effect and there is no "may" (6.7.2.1)."""
        e=self.e
        tweed='Widow Tweed - Kindly Soul'
        s=self.play(self.scenario([tweed,'Tod - All Alone'],ink=6,discard=['Abuelita - Loving Grandmother']),tweed)
        s=e.step(s,self.acts(s)[0])
        s=e.step(s,{'kind':'vm_recover','index':0})
        self.assertFalse(self.may_offered(s),'Abuelita returned: not named Tod, so no may (6.7.2.1)')
        self.assertTrue(self.settled(s),'Abuelita returned: the ability is over')
        self.assertEqual(self.labels(s.players[0].hand),['Abuelita - Loving Grandmother','Tod - All Alone'])
        # Nothing to return: "that character" is no card, so the "if" is false too.
        s=self.play(self.scenario([tweed,'Tod - All Alone'],ink=6),tweed)
        for _ in range(8):
            if self.settled(s) or self.may_offered(s):
                break
            s=e.step(s,self.acts(s)[0])
        self.assertFalse(self.may_offered(s),'nothing returned: no may (6.7.2.1)')
        self.assertTrue(self.settled(s))
        # Tod - Nimble Fox returned: named Tod, so the may is offered, and only he can be played.
        s=self.play(self.scenario([tweed,'Tod - All Alone'],ink=6,discard=['Tod - Nimble Fox']),tweed)
        s=e.step(s,self.acts(s)[0])
        s=e.step(s,{'kind':'vm_recover','index':0})
        self.assertEqual(self.acts(s),[{'kind':'vm_optional','accept':False},{'kind':'vm_optional','accept':True}])
        s=e.step(s,{'kind':'vm_optional','accept':True})
        self.assertEqual(len(self.acts(s)),1,'only the returned Tod (6.1.11.1)')
        s=e.step(s,self.acts(s)[0])
        self.assertEqual(self.labels([b.card for b in s.players[0].board]),['Tod - Nimble Fox',tweed])
        self.assertEqual(self.labels(s.players[0].hand),['Tod - All Alone'])

    def test_tiana_offers_the_may_only_when_a_location_was_discarded_this_way(self):
        """Tiana - Party Hostess, IDEAL VENUE: "When you play this character, you may draw 2 cards,
        then choose and discard a card. If you discarded a location card this way, you may play it
        from your discard for free." Nothing discarded (the first "may" declined) or a character
        discarded: the "if" is false, no "may" (6.7.2.1). A location discarded: the "may" is offered
        and plays only that location, not the one already in the discard (6.1.11.1)."""
        e=self.e
        tiana='Tiana - Party Hostess'
        s=self.play(self.scenario([tiana],ink=7),tiana)
        s=e.step(s,self.acts(s)[0])
        s=e.step(s,{'kind':'vm_optional','accept':False})
        self.assertFalse(self.may_offered(s),'nothing discarded: no may (6.7.2.1)')
        self.assertTrue(self.settled(s),'nothing discarded: the ability is over')
        for drawn,location in (('Abuelita - Loving Grandmother',False),('Hidden Cove - Tranquil Haven',True)):
            s=self.play(self.scenario([tiana],ink=7,deck=[drawn]+['Dr. Sara Bellum - Head of Research']*5,
                                      discard=['Zootopia - Tundratown']),tiana)
            s=e.step(s,self.acts(s)[0])
            s=e.step(s,{'kind':'vm_optional','accept':True})
            index=next(i for i,c in enumerate(s.players[0].hand) if e.cards[c]['label']==drawn)
            s=e.step(s,{'kind':'discard_choice','indices':[index]})
            self.assertEqual(self.may_offered(s),location,f'{drawn} discarded')
            if location:
                s=e.step(s,{'kind':'vm_optional','accept':True})
                self.assertEqual(len(self.acts(s)),1,'only the discarded location')
                s=e.step(s,self.acts(s)[0])
                self.assertEqual(self.labels([b.card for b in s.players[0].board]),['Hidden Cove - Tranquil Haven',tiana])
                self.assertEqual(self.labels(s.players[0].discard),['Zootopia - Tundratown'])
            else:
                self.assertTrue(self.settled(s),'a character discarded: the ability is over')

    def test_sulley_and_boo_offer_the_may_only_with_a_character_card_under_them(self):
        """Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished,
        if any of the cards that were under them are character cards, you may play those characters
        from your discard for free." (6.2.4: the "if" is checked as it resolves; false: no effect.)
        Nothing under them, or only an action (Dragon Fire): no "may"; Abuelita under them: the
        "may" is offered."""
        e=self.e
        sb=self.by['Sulley & Boo - Scare Buddies']
        for under,offered in (([],False),(['Dragon Fire'],False),(['Abuelita - Loving Grandmother'],True)):
            spec={'card':sb,'dry':True,'under':[{'card':self.by[x]} for x in under]}
            s=self.play(self.scenario(['Dragon Fire'],boards=([spec],[]),ink=5),'Dragon Fire')
            s=e.step(s,next(a for a in self.acts(s) if a.get('target')==s.players[0].board[0].uid))
            self.assertEqual(self.may_offered(s),offered,under)
            if not offered:
                self.assertEqual(self.acts(s),[{'kind':'resolve','index':0,'condition_false':True}])

    def test_sulley_and_boo_keep_their_pile_through_a_board_wipe(self):
        """Sulley & Boo - Scare Buddies: the "if" reads the cards that were under them as the ability
        resolves (6.2.4), however many other piles left play with them: Raging Storm ("Banish all
        characters.") with 4 or 6 other characters that have a card under them still offers the
        "may". (A guard: it passes on main, and must still pass once the "if" is checked.)"""
        e=self.e
        sb,ab=self.by['Sulley & Boo - Scare Buddies'],self.by['Abuelita - Loving Grandmother']
        pile=lambda card:{'card':card,'dry':True,'under':[{'card':ab}]}
        for mine,theirs in ((4,0),(3,3)):
            s=self.scenario(['Raging Storm'],boards=([pile(sb)]+[pile(ab)]*mine,[pile(ab)]*theirs),ink=8)
            s=self.play(s,'Raging Storm')
            # Abuelita - Loving Grandmother has no abilities: the only "may" is theirs.
            offered=False
            for _ in range(60):
                if self.may_offered(s):
                    offered=True
                    break
                if self.settled(s):
                    break
                s=e.step(s,self.acts(s)[0])
            self.assertTrue(offered,(mine,theirs))
            self.assertEqual(s.players[0].board,[])

    def test_a_missing_event_context_reads_as_no_bound_cards(self):
        """Sulley & Boo - Scare Buddies' effect with no event context binds no cards: its "if" is
        false (6.7.2.1), so there is nothing to choose, without error."""
        e=self.e
        sb=self.e.cards[self.by['Sulley & Boo - Scare Buddies']]['effects'][0]
        s=self.scenario([])
        effect=dict(sb,event_context=None)
        self.assertEqual(e._choices(s,effect,0,None),[{'condition_false':True}])
        self.assertFalse(e.bound_play_condition_holds(s,sb['operations'],{'event':None}))

    def test_when_you_need_help_checks_its_condition_first(self):
        """When You Need Help, Just Call: "If an opponent has more characters in play than you, you
        may play a character with cost 4 or less for free." At 2 against 2 there is no choice to make
        (6.7.2.1). (A control: main already checks this top-level "if" first.)"""
        e=self.e
        song='When You Need Help, Just Call'
        for mine,offered in ((2,False),(1,True)):
            boards=([self.by['Abuelita - Loving Grandmother']]+[self.by['Woody - Waiting for a Friend']]*(mine-1),
                    [self.by['Abuelita - Loving Grandmother'],self.by['Woody - Waiting for a Friend']])
            s=self.scenario([song,'Koslov - Imposing Enforcer'],boards=boards)
            s=e.step(s,next(a for a in self.acts(s) if a['kind']=='sing'))
            self.assertEqual(self.may_offered(s),offered,mine)


if __name__=='__main__':
    unittest.main()
