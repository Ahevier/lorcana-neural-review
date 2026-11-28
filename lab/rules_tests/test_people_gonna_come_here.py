"""Unit people_gonna_come_here (known issue A32): the singer's free move to the location the song played.

People Gonna Come Here (song, cost 7): "(A character with cost 7 or more can ⟳ to sing this song for free.)
Play a location from your hand or discard for free. If a character sang this song, you may move them to that
location for free."

The Python engine already offers the move (play_rules.py `_offer_singer_move`). What it misses is that the
move chooses: rule 4.7.1: "A player can choose only their characters to move. A player can choose only their
locations to move characters to." Rule 4.7.3.1: "the player chooses one of their characters and one of their
locations and declares that the character is moving to that location." Rule 4.7.4: "the chosen character moves
to the chosen location." docs/RULES-DECISIONS.md section 17: a move chooses its character and location,
whatever the effect's words ("him", "that location" and "them" included), as `record_move_choice`
(movement_rules.py) records for every other move. `resume_play_rule`'s `playrule_singer_move` branch moves the
singer without recording either choice.

Tod - Knows All the Tricks (cost 7, so he can sing it), IMPRESSIVE LEAPS: "Twice during your turn, whenever
this character is chosen for an action or an item's ability, you may ready him." Rules references are to
references/rules-2026-10.txt; card texts are the current ones (1.1.5).
"""
import unittest


class PeopleGonnaComeHereChecks(unittest.TestCase):
    """The real Core catalog (planner.match.engine_and_cards)."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.song=cls.by['People Gonna Come Here']
        cls.falls=cls.by['Paradise Falls - Exotic Destination']
        cls.tod=cls.by['Tod - Knows All the Tricks']

    def chosen_by(self,s):
        return [(row['uid'],row['choosing_source_type']) for row in s.history if row['event']=='chosen']

    def step(self,s,kind,**fields):
        acts=[a for a in self.e.legal_actions(s) if a['kind']==kind and all(a.get(k)==v for k,v in fields.items())]
        self.assertTrue(acts,f'{kind} {fields} not offered: {self.e.legal_actions(s)}')
        return self.e.step(s,acts[0])

    def test_tod_moved_by_the_song_is_chosen_for_an_action_and_may_ready(self):
        # Tod (uid 1) sings People Gonna Come Here (5.4.4.2) and Paradise Falls - Exotic Destination (uid 2) is
        # played from the hand. Yes to "you may move them to that location": the move chooses Tod and Paradise
        # Falls, for an action (4.7.1, 4.7.3.1; RULES-DECISIONS section 17), so IMPRESSIVE LEAPS triggers and
        # Tod, exerted from singing, may ready. No: nothing is chosen and he stays exerted. Main moves him but
        # records nothing, so IMPRESSIVE LEAPS never triggers.
        s=self.e.scenario(decks=[[self.filler]*3,[self.filler]*3],hands=[[self.song,self.falls],[]],
                          boards=[[self.tod],[]],ink=(4,0))
        s=self.step(s,'sing',index=0,source=1)
        s=self.step(s,'resolve_action')
        s=self.step(s,'vm_playrule',zone='hand',index=0)
        self.assertEqual(s.selection['kind'],'playrule_singer_move','the move is offered (main does this already)')

        yes=self.step(s,'vm_playrule',move=True)
        tod=yes.players[0].board[0]
        self.assertEqual(tod.location,2,'Tod moved to Paradise Falls')
        self.assertEqual(yes.players[0].ready_ink,4,'for free (4.7.3.2): no ink spent')
        self.assertCountEqual(self.chosen_by(yes),[(1,'Action'),(2,'Action')],
                              'the move chooses Tod and Paradise Falls, for an action (4.7.1, 4.7.3.1)')
        self.assertFalse(tod.ready,'still exerted from singing until IMPRESSIVE LEAPS resolves')
        self.assertEqual(len(yes.bag),1,'IMPRESSIVE LEAPS triggers: Tod was chosen for an action')
        self.assertIn('IMPRESSIVE LEAPS',yes.bag[0]['effect']['source_text'])
        yes=self.e.step(yes,next(a for a in self.e.legal_actions(yes) if a['kind']=='resolve' and not a.get('skip')))
        self.assertTrue(yes.players[0].board[0].ready,'"you may ready him": yes, and he readies')

        no=self.step(s,'vm_playrule',move=False)
        self.assertIsNone(no.players[0].board[0].location,'no: Tod stays at no location')
        self.assertEqual(self.chosen_by(no),[],'no move, nothing chosen')
        self.assertEqual(no.bag,[],'no: IMPRESSIVE LEAPS doesn\'t trigger')
        self.assertFalse(no.players[0].board[0].ready,'no: Tod stays exerted')


if __name__=='__main__':
    unittest.main()
