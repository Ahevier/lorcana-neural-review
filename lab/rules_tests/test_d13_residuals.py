"""Unit d13_residuals (known issue D13): the residuals its recognise lists and the tests its status
lists as untested in both engines.

Rules (references/rules-2026-10.txt; card texts are the current ones in data/allCards.json, 1.1.5):
- 1.8.1.4, second clause: "A character or location banished as a result of taking damage from a
  character in a challenge since the last game state check or as a result of taking damage from a
  character's ability since the last game state check is considered banished by that character."
  1.9.3: "A character or location takes damage whenever damage is placed on it, by any means."
  Whether that covers the counters an "enters play with N damage" effect puts on "as the card is
  played but before the card is put into play" (6.7.9; the card is no character yet, 5.3.1), or the
  damage paid as an activated ability's cost before the ability is activated (4.4.3.4, 4.4.4; 6.3.1
  "[Cost] — [Effect]"), the text doesn't decide: an open question (the unit's review). Both engines
  keep main's behaviour there, no credit, and the tests below pin it.
- 4.6.1: "A character declared by a player to challenge is the challenging character." 4.6.2: only
  the two combatants are "in the challenge". 4.6.9: a combatant removed from the challenge ends it;
  Example B (Cheshire Cat - Not All There, "When this character is challenged and banished, banish the
  challenging character"). 7.1.6: a card that leaves play is a new card.
- 6.1.6: "another" refers to a card the ability doesn't originate from.
- 6.7.7: a characteristic of a card that has left play is its last known one.

The Rust side is engine-rs crates/engine/tests/fix_d13_residuals.rs.
"""
import copy
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class D13ResidualChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=compile_catalog()
        by={}
        for cid,c in cls.catalog['definitions'].items():
            by.setdefault(c['label'],cid)
        cls.by=by
        cls.e=Engine(cls.catalog)

    def on_challenges(self,label,k):
        """An engine whose catalog makes triggered ability `k` of `label` trigger as Captain Hook -
        Conniving Pirate's does ("Whenever this character challenges another character": its
        `listen`, copied whole); the ability's own text is unchanged. No Core combatant's ability
        damages the other combatant, or itself, during its own player's challenge, so these synthetic
        triggers are how such a banish is reached (Rust: `on_challenges`)."""
        edited=copy.deepcopy(self.catalog)
        hook=edited['definitions'][self.by['Captain Hook - Conniving Pirate']]['effects'][0]['listen']
        assert hook['events']==['challenges'] and hook['self'], hook
        edited['definitions'][self.by[label]]['effects'][k]['listen']=copy.deepcopy(hook)
        return Engine(edited)

    def settle_accepting(self,e,s):
        """Resolve the bag and choices, accepting every "you may" (the first action not skipping)."""
        for _ in range(60):
            if not (s.selection or s.bag or s.pending):
                return s
            actions=e.legal_actions(s)
            s=e.step(s,next((a for a in actions if not a.get('skip') and a['kind']!='decline'),actions[0]))
        self.fail('did not settle')

    def scenario(self,e,boards,hands=None,ink=(0,0),lore=(0,0),decks=None):
        filler=self.by["Hen Wen's Visions"]
        return e.scenario(hands=hands,boards=boards,decks=decks or [[filler]*8,[filler]*8],ink=ink,lore=lore)

    def challenge(self,e,s,attacker,defender):
        action=next(a for a in e.legal_actions(s) if a['kind']=='challenge' and a['source']==attacker and a['target']==defender)
        return e.step(s,action)

    def uid(self,s,seat,label):
        return next(b.uid for b in s.players[seat].board if self.e.cards[b.card]['label']==label)

    def labels(self,e,s,seat):
        return sorted(e.cards[b.card]['label'] for b in s.players[seat].board)

    def spying(self,e,s,action):
        """Take `action` and settle, recording what each game state check reads (`s.damage_credit`
        as `_check` starts: engine.py empties it there), for damage no reader sees."""
        seen=[]
        original=e._check
        def spy(state):
            seen.append(dict(state.damage_credit))
            return original(state)
        e._check=spy
        try:
            s=self.settle_accepting(e,e.step(s,action))
        finally:
            del e._check
        return s,[row for row in seen if row]

    # ---- (1) "the challenging character" is the challenger, not the banisher ----

    def test_no_touchy_banishes_the_challenging_character_whatever_banished_kuzco(self):
        """Kuzco - Temperamental Emperor, NO TOUCHY!: "When this character is challenged and banished,
        you may banish the challenging character." Robin Hood - Champion of Sherwood challenges Kuzco;
        while Merida - Gifted Archer's FIERCE PROTECTION waits, Kuzco is banished by a cause no
        character is credited with (remove_batch, driven directly). "The challenging character" is
        Robin (4.6.1), whatever banished Kuzco (4.6.9 Example B): NO TOUCHY! banishes Robin. Python
        looked the challenger up through the banisher (`by_uid`, None here) and banished nobody; Rust
        banishes the challenger (`challenge_other`)."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Robin Hood - Champion of Sherwood'],'dry':True}],
                           [{'card':self.by['Kuzco - Temperamental Emperor'],'dry':True,'ready':False},
                            {'card':self.by['Merida - Gifted Archer'],'dry':True,'ready':False}]])
        robin,kuzco=s.players[0].board[0].uid,s.players[1].board[0].uid
        s=self.challenge(e,s,robin,kuzco)
        self.assertTrue(s.bag or s.selection,"FIERCE PROTECTION's \"may\" waits")
        seat,b=e.find(s,kuzco)
        e.remove_batch(s,[(seat,b)],'discard')
        s=self.settle_accepting(e,s)
        self.assertEqual(self.labels(e,s,1),['Merida - Gifted Archer'])
        self.assertEqual(self.labels(e,s,0),[],'NO TOUCHY! banished the challenging character (4.6.1, 4.6.9 Example B)')

    def test_even_the_score_banishes_the_challenging_character_whatever_banished_merida(self):
        """Goofy - Emerald Champion, EVEN THE SCORE: "Whenever one of your other Emerald characters is
        challenged and banished, banish the challenging character." Robin Hood - Champion of Sherwood
        challenges Merida - Gifted Archer (Emerald); while her FIERCE PROTECTION waits she is banished
        by a cause no character is credited with. EVEN THE SCORE banishes Robin."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Robin Hood - Champion of Sherwood'],'dry':True}],
                           [{'card':self.by['Goofy - Emerald Champion'],'dry':True},
                            {'card':self.by['Merida - Gifted Archer'],'dry':True,'ready':False}]])
        robin,merida=s.players[0].board[0].uid,s.players[1].board[1].uid
        s=self.challenge(e,s,robin,merida)
        self.assertTrue(s.bag or s.selection,"FIERCE PROTECTION's \"may\" waits")
        seat,b=e.find(s,merida)
        e.remove_batch(s,[(seat,b)],'discard')
        s=self.settle_accepting(e,s)
        self.assertEqual(self.labels(e,s,1),['Goofy - Emerald Champion'])
        self.assertEqual(self.labels(e,s,0),[],'EVEN THE SCORE banished the challenging character')

    def test_kid_tastrophe_then_no_touchy_banishes_boo(self):
        """The Core path to the same banish: Boo - Energetic Child (Rush), KID-TASTROPHE!: "Whenever
        this character challenges another character with 3 ¤ or less, banish that character. (No
        damage is dealt in that challenge.)" Boo challenges Kuzco - Temperamental Emperor (2 ¤):
        KID-TASTROPHE! banishes him in the challenge, and no character is credited with that banish
        (B23: only damage makes a banisher, 1.8.1.4), so the event's `by_uid` is None. NO TOUCHY!
        banishes Boo, the challenging character (4.6.1). Python main banished nobody, while Rust
        banishes Boo (crates/engine/tests/fix_d13_residuals.rs): the engines disagreed on this Core
        sequence."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Boo - Energetic Child'],'dry':True}],
                           [{'card':self.by['Kuzco - Temperamental Emperor'],'dry':True,'ready':False}]])
        boo,kuzco=s.players[0].board[0].uid,s.players[1].board[0].uid
        s=self.settle_accepting(e,self.challenge(e,s,boo,kuzco))
        self.assertEqual(self.labels(e,s,1),[],'KID-TASTROPHE! banished Kuzco in the challenge')
        rows=[h for h in s.history if h['event']=='banished_in_challenge' and h['uid']==kuzco]
        self.assertEqual([row.get('by_uid') for row in rows],[None],'banished in the challenge, by no character (B23)')
        self.assertEqual(self.labels(e,s,0),[],'NO TOUCHY! banished Boo, the challenging character (4.6.1)')

    def test_kid_tastrophe_then_even_the_score_banishes_boo(self):
        """The same Core path for Goofy - Emerald Champion's EVEN THE SCORE ("Whenever one of your
        other Emerald characters is challenged and banished, banish the challenging character."): Boo
        - Energetic Child challenges Mickey Mouse - Steamboat Pilot (Emerald, 3 ¤, no text) beside
        Goofy; KID-TASTROPHE! banishes Mickey with no credit, and EVEN THE SCORE banishes Boo. Python
        main banished nobody here either."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Boo - Energetic Child'],'dry':True}],
                           [{'card':self.by['Goofy - Emerald Champion'],'dry':True},
                            {'card':self.by['Mickey Mouse - Steamboat Pilot'],'dry':True,'ready':False}]])
        boo,mickey=s.players[0].board[0].uid,s.players[1].board[1].uid
        s=self.settle_accepting(e,self.challenge(e,s,boo,mickey))
        self.assertEqual(self.labels(e,s,1),['Goofy - Emerald Champion'],'KID-TASTROPHE! banished Mickey in the challenge')
        self.assertEqual(self.labels(e,s,0),[],'EVEN THE SCORE banished Boo, the challenging character')

    # ---- (1) a dealer that left play is credited with nothing ----

    def test_a_dealer_that_left_play_is_credited_with_no_banish(self):
        """1.8.1.4 credits the character that dealt the damage; one that has left play is a new card
        (7.1.6) and out of the challenge (4.6.9), though `s.challenge` still names it until the bag
        empties. Robin Hood - Champion of Sherwood challenges Flounder - Voice of Reason; while Merida -
        Gifted Archer's FIERCE PROTECTION waits, Flounder carries lethal damage recorded as Robin's
        ability's (`s.damage_credit`, driven directly) and Robin leaves play. At the next game state
        check Flounder is banished in the challenge (4.6.9 Example B) by nobody: the event names no
        banisher. Python used to name Robin (`dealer in fighting`); Rust drops the credit
        (`game_state_check` checks `occupied[by]` and its seq). Nothing read the difference."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Robin Hood - Champion of Sherwood'],'dry':True}],
                           [{'card':self.by['Flounder - Voice of Reason'],'dry':True,'ready':False},
                            {'card':self.by['Merida - Gifted Archer'],'dry':True,'ready':False}]])
        robin,flounder=s.players[0].board[0].uid,s.players[1].board[0].uid
        s=self.challenge(e,s,robin,flounder)
        self.assertTrue(s.bag or s.selection)
        _,f=e.find(s,flounder)
        f.damage=2
        s.damage_credit[flounder]=robin
        seat,r=e.find(s,robin)
        e.remove_batch(s,[(seat,r)],'discard')
        e._check(s)
        rows=[h for h in s.history if h['event']=='banished_in_challenge' and h['uid']==flounder]
        self.assertEqual(len(rows),1,'Flounder was banished in the challenge (4.6.9 Example B)')
        self.assertIsNone(rows[0].get('by_uid'),'by no character: Robin had left play')
        self.assertEqual(s.damage_credit,{})

    # ---- (9, Python) Touch the Sky's draw from a departed location ----

    def test_touch_the_sky_draws_a_departed_locations_last_known_lore(self):
        """Touch the Sky: "Move a character of yours to a location for free. Then, draw cards equal to
        that location's ◊." 6.7.7: a card that has left play has its last known ◊. Nothing can remove
        the location between the move and the draw, so in a copy of the catalog Battering Ram's
        "Banish chosen location" goes between them (as the Rust test of D13 item 9 does). Agrabah -
        Marketplace (2 ◊) is moved to and banished: two cards are drawn. Python drew 0
        (`event.get('location_lore', 0)`)."""
        edited=copy.deepcopy(self.catalog)
        sky=edited['definitions'][self.by['Touch the Sky']]['effects'][0]
        self.assertEqual([op['op'] for op in sky['operations']],['effect_block','effect_block'])
        self.assertEqual(sky['operations'][1]['operations'],[{'op':'move_draw_location'}])
        ram=[effect['operations'] for effect in edited['definitions'][self.by['Battering Ram']]['effects']
             if [op['op'] for op in effect['operations']]==['banish']]
        self.assertEqual(len(ram),1,'Battering Ram: "Banish chosen location"')
        banish=ram[0]
        self.assertEqual(banish[0]['selector']['type'],'Location')
        sky['operations'].insert(1,{'op':'effect_block','operations':copy.deepcopy(banish)})
        e=Engine(edited)
        s=self.scenario(e,[[{'card':self.by['Headless Manhorse - Manny'],'dry':True},{'card':self.by['Agrabah - Marketplace']}],[]],
                        hands=[[self.by['Touch the Sky']],[]],ink=(2,0))
        hand=len(s.players[0].hand)
        play=next(a for a in e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==self.by['Touch the Sky'])
        s=self.settle_accepting(e,e.step(s,play))
        self.assertEqual(self.labels(e,s,0),['Headless Manhorse - Manny'],'Agrabah was banished before the draw')
        self.assertEqual(len(s.players[0].hand),hand-1+2,"Agrabah - Marketplace's last known 2 ◊")

    def test_touch_the_sky_draws_the_lore_the_location_had_as_it_left(self):
        """6.7.7: "the last known detail for that characteristic from before the card left play".
        In a copy of the catalog two instructions go between Touch the Sky's move and its draw: a
        synthetic "Chosen location of yours gets +2 ◊ this turn." (an 'apply' op; no Core card has
        it), then Battering Ram's "Banish chosen location". Agrabah - Marketplace is moved to with 2
        ◊, has 4 ◊ when it is banished, and Touch the Sky draws 4: the ◊ it had as it left (engine.py
        `_remember_departure` updates 'moved_location_lore'), not the 2 it had when the move ended
        (`_movement_complete`). Rust reads the departure snapshot (`note_departed`) directly."""
        edited=copy.deepcopy(self.catalog)
        sky=edited['definitions'][self.by['Touch the Sky']]['effects'][0]
        banish=[effect['operations'] for effect in edited['definitions'][self.by['Battering Ram']]['effects']
                if [op['op'] for op in effect['operations']]==['banish']][0]
        boost={'op':'apply','selector':{'type':'Location','side':'own','other':False,'state':None},
               'duration':'this_turn','changes':{'lore':2},'keywords':{}}
        sky['operations'][1:1]=[{'op':'effect_block','operations':[boost]},{'op':'effect_block','operations':copy.deepcopy(banish)}]
        e=Engine(edited)
        s=self.scenario(e,[[{'card':self.by['Headless Manhorse - Manny'],'dry':True},{'card':self.by['Agrabah - Marketplace']}],[]],
                        hands=[[self.by['Touch the Sky']],[]],ink=(2,0))
        agrabah=s.players[0].board[1].uid
        hand=len(s.players[0].hand)
        play=next(a for a in e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==self.by['Touch the Sky'])
        s=e.step(s,play)
        lore=[]
        for _ in range(20):
            if not (s.selection or s.bag or s.pending):
                break
            _,location=e.find(s,agrabah)
            if location is not None:
                lore.append(e.stat(location,'lore',s))
            actions=e.legal_actions(s)
            s=e.step(s,next((a for a in actions if not a.get('skip') and a['kind']!='decline'),actions[0]))
        self.assertEqual((lore[0],lore[-1]),(2,4),'2 ◊ when moved to, 4 ◊ before the banish')
        self.assertEqual(self.labels(e,s,0),['Headless Manhorse - Manny'],'Agrabah was banished before the draw')
        self.assertEqual(len(s.players[0].hand),hand-1+4,'the 4 ◊ it had as it left play (6.7.7)')

    # ---- (1) no credit for damage from an "enters play with damage" static, or from a cost: main's
    # behaviour, pinned pending the open question ----

    def test_current_behaviour_harsh_critique_entry_damage_credits_nobody(self):
        """Current behaviour, pinned pending the open question (is entering with damage "taking
        damage", 1.9.3, 6.7.9?): main's behaviour, no credit. Lady Tremaine - Scornful Snob, HARSH
        CRITIQUE: "Opposing characters with Singer enter play with 1 damage." Héctor Rivera - Street
        Musician (Singer 2, 1 Willpower) enters play for player 0 with that damage; no game state
        check reads any credit for it (1.8.1.4), and the check after the play banishes him. No reader
        could see a credit: Héctor is in no challenge (4.6.2)."""
        e=self.e
        hector=self.by['Héctor Rivera - Street Musician']
        s=self.scenario(e,[[],[{'card':self.by['Lady Tremaine - Scornful Snob'],'dry':True}]],hands=[[hector],[]],ink=(1,0))
        play=next(a for a in e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==hector)
        s,seen=self.spying(e,s,play)
        self.assertEqual(self.labels(e,s,1),['Lady Tremaine - Scornful Snob'])
        self.assertEqual(seen,[],"no credit (main's behaviour; open question)")
        self.assertEqual(self.labels(e,s,0),[],'the game state check banished him')

    def test_current_behaviour_battle_wound_credits_nobody(self):
        """Current behaviour, pinned pending the same open question: main's behaviour, no credit.
        Mulan - Injured Soldier, BATTLE WOUND: "This character enters play with 2 damage." No check
        reads any credit for it; "another" (6.1.6) would keep any "banishes another character"
        ability from reading her own credit anyway."""
        e=self.e
        mulan=self.by['Mulan - Injured Soldier']
        s=self.scenario(e,[[],[]],hands=[[mulan],[]],ink=(1,0))
        play=next(a for a in e.legal_actions(s) if a['kind']=='play' and s.players[0].hand[a['index']]==mulan)
        s,seen=self.spying(e,s,play)
        self.assertEqual(s.players[0].board[0].damage,2,'BATTLE WOUND')
        self.assertEqual(seen,[],"no credit (main's behaviour; open question)")

    def test_current_behaviour_wild_rage_cost_damage_credits_nobody(self):
        """Current behaviour, pinned pending the open question (is damage paid as an activated
        ability's cost "from a character's ability", 1.8.1.4? It is paid before the ability is
        activated, 4.4.3.4, 4.4.4; the ability is "[Cost] — [Effect]", 6.3.1): main's behaviour, no
        credit. Shere Khan - Fierce and Furious, WILD RAGE: "1 ⬡, Deal 1 damage to this character —
        Ready this character. He can't quest for the rest of this turn." He takes the damage, and no
        game state check reads any credit for it. No reader could see one: "another" (6.1.6), and no
        activation happens in a challenge (6.3.2)."""
        e=self.e
        s=self.scenario(e,[[{'card':self.by['Shere Khan - Fierce and Furious'],'dry':True,'ready':False}],[]],ink=(1,0))
        khan=s.players[0].board[0].uid
        act=next(a for a in e.legal_actions(s) if a['kind']=='activate' and a['source']==khan)
        s,seen=self.spying(e,s,act)
        self.assertEqual(s.players[0].board[0].damage,1,'the cost')
        self.assertTrue(s.players[0].board[0].ready,'WILD RAGE readied him')
        self.assertEqual(seen,[],"no credit (main's behaviour; open question)")

    # ---- Untested in both engines (D13 status) ----

    def test_moved_damage_credits_the_mover_with_a_banish_in_the_challenge(self):
        """Moved damage is damage taken (1.9.2.4, 1.9.3), so it credits the character whose ability
        moved it (1.8.1.4). Magica De Spell - Spiteful Sorceress's MYSTICAL MANIPULATION ("... you may
        move 1 damage counter from chosen character to chosen opposing character") made to trigger as
        she challenges (`on_challenges`): she challenges Simba - Scrappy Cub (1 Willpower) and moves 1
        counter from her player's Flounder - Voice of Reason to him. He is banished at the game state
        check after the ability, in the challenge, by her: The Sword of Hercules' HAND-TO-HAND ("During
        your turn, whenever one of your characters banishes another character in a challenge, gain 1
        lore.") gains 1. The challenge ends with Simba out of it (4.6.9): Magica takes no damage."""
        e=self.on_challenges('Magica De Spell - Spiteful Sorceress',0)
        s=self.scenario(e,[[{'card':self.by['Magica De Spell - Spiteful Sorceress'],'dry':True},
                            {'card':self.by['Flounder - Voice of Reason'],'dry':True,'damage':1},
                            {'card':self.by['The Sword of Hercules']}],
                           [{'card':self.by['Simba - Scrappy Cub'],'dry':True,'ready':False}]])
        magica,flounder,simba=s.players[0].board[0].uid,s.players[0].board[1].uid,s.players[1].board[0].uid
        s=self.challenge(e,s,magica,simba)
        # Python offers the move as one choice: the origin ('target'), the destination
        # ('to_target') and the amount.
        move=next(a for a in e.legal_actions(s) if a.get('target')==flounder and a.get('to_target')==simba)
        self.assertEqual(move['amount'],1)
        s=self.settle_accepting(e,e.step(s,move))
        self.assertEqual(self.labels(e,s,1),[],'the moved counter banished Simba')
        self.assertEqual([(e.cards[b.card]['label'],b.damage) for b in s.players[0].board if e.cards[b.card]['type']=='Character'],
                         [('Magica De Spell - Spiteful Sorceress',0),('Flounder - Voice of Reason',0)],
                         'it came from Flounder; no Challenge Damage step (4.6.9)')
        self.assertEqual(s.players[0].lore,1,'Magica banished Simba in a challenge (1.8.1.4, 1.9.3, 4.6.2): HAND-TO-HAND')

    def test_a_combatant_banished_by_its_own_ability_banishes_no_other_character(self):
        """"Another" (6.1.6; its Mulan - Imperial Soldier example). Lady Tremaine - Scornful Snob's
        DELICATE SENSIBILITIES ("... you may deal 1 damage to this character. If you do, draw a
        card.") made to trigger as she challenges (`on_challenges`): with 2 damage (3 Willpower) she
        deals herself the third and is banished at the game state check after it, in the challenge, by
        her own ability (1.8.1.4). She banished no other character: HAND-TO-HAND gains nothing."""
        e=self.on_challenges('Lady Tremaine - Scornful Snob',0)
        s=self.scenario(e,[[{'card':self.by['Lady Tremaine - Scornful Snob'],'dry':True,'damage':2},
                            {'card':self.by['The Sword of Hercules']}],
                           [{'card':self.by['Flounder - Voice of Reason'],'dry':True,'ready':False}]])
        tremaine,flounder=s.players[0].board[0].uid,s.players[1].board[0].uid
        hand=len(s.players[0].hand)
        s=self.settle_accepting(e,self.challenge(e,s,tremaine,flounder))
        self.assertEqual(self.labels(e,s,0),['The Sword of Hercules'],'she dealt herself the third damage')
        self.assertEqual(len(s.players[0].hand),hand+1,'"If you do, draw a card"')
        self.assertEqual(self.labels(e,s,1),['Flounder - Voice of Reason'])
        self.assertEqual(s.players[0].lore,0,'she banished no other character (6.1.6): no HAND-TO-HAND')

    def test_eroding_winds_resolves_before_a_set_step_lore_win(self):
        """Remote Inklands - Desert Ruins (1 ◊), ERODING WINDS: "At the start of your turn, put the top
        card of your deck into your discard." A mandatory ability waiting in the bag when the Set step's
        location lore takes player 0 from 19 to 20 (3.2.2.2): no game state check follows the lore
        (1.8.1), so it resolves first (3.2.2.3), and the check after it (6.7.5, 7.7.4.3) finds 20 lore
        (1.8.1.1). The milled card is in the discard; no Draw step (3.2.3). With 17 lore the same card
        is milled and the turn goes on to the Draw step."""
        e=self.e
        def next_turn(lore):
            s=self.scenario(e,[[{'card':self.by['Remote Inklands - Desert Ruins']}],[]],lore=(lore,0))
            s=e.step(s,{'kind':'end'})
            self.assertEqual((s.active,s.phase,s.players[0].lore),(1,'main',lore),"player 1's turn")
            return self.settle_accepting(e,e.step(s,{'kind':'end'}))
        reference=next_turn(17)
        self.assertIsNone(reference.winner)
        self.assertEqual((reference.players[0].lore,len(reference.players[0].discard),len(reference.players[0].hand)),(18,1,1),
                         'ERODING WINDS milled a card; the Draw step')
        s=next_turn(19)
        self.assertEqual(s.players[0].lore,20,"the Set step's location lore (3.2.2.2)")
        self.assertEqual(s.winner,0,'the check after ERODING WINDS resolved (6.7.5, 7.7.4.3)')
        self.assertEqual(len(s.players[0].discard),1,'ERODING WINDS resolved before the win (3.2.2.3)')
        self.assertEqual(len(s.players[0].hand),0,'no Draw step (3.2.3)')


if __name__=='__main__':
    unittest.main()
