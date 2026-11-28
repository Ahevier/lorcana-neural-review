"""Unit catalog_current_text (known issue A17): each Core card plays by its current printing.

Rules references are to references/rules-2026-10.txt. Rule 1.1.5: "Card text and rules may be updated.
The most current updated information is the official version for gameplay." Rule 1.1.4: "For the
purposes of gameplay, the English cards, rules, rulings, and clarifications are the official versions."
The catalog compiled every card from its oldest printing (lab.py `normalize`, official_identity.py
`canonicalize_official_cards`, rules_catalog.py `compile_catalog`), so a card whose text was updated
played by its superseded text. The current text is the card's most recently added printing in
data/allCards.json (the highest id among the printings of the card's deck_building_id; the file numbers
printings in the order they were added). For three Core cards that printing is a promo carrying an older
set code: Belle - Accomplished Mystic 2462 (P3, set 4) against 1976 and 2144 (set 9), Dragon Fire 2459 (C2,
set 1) against 2322 (set 10), and Mickey Mouse - True Friend 3595 (P2, set 1) against 1949 (set 9). Their
texts say the same as the set printings' (Belle's "Shift 3" with its reminder for "Shift 3 ⬡"; the other two
are identical), so no program depends on which one is taken. The card's identity (canonical id, label,
deck_building_id, aliases) stays as it is, so card indices, labels and the Rust card order don't move.
Printed characteristics come from the current printing too: the only one that differs is Winnie the Pooh -
Hunny Wizard's Hunny classification. The clarifications (1.1.4) are those of the newest printing that
carries any: an Enchanted, Epic or promo variant, or a reprint, without clarifications doesn't withdraw
them. Real catalog cards, compiled by the current compiler (`compile_catalog`). The Rust half is
engine-rs/crates/engine/tests/fix_catalog_current_text.rs.

Run from the lab root: python3 -B -m unittest rules_tests.test_catalog_current_text
"""
import json
import unittest

import engine as engine_module
import lab
from engine import Engine
from rules_catalog import compile_catalog

A17_CARDS = (('Moana - Of Motunui', 'card:14', 1956), ('Raya - Headstrong', 'card:338', 2063),
             ('Robin Hood - Unrivaled Archer', 'card:157', 2098), ("Bruno's Return", 'card:717', 1965),
             ('Pluto - Rescue Dog', 'card:711', 1952), ('HeiHei - Persistent Presence', 'card:259', 2521),
             ('Tuk Tuk - Lively Partner', 'card:818', 2065), ('Judy Hopps - Optimistic Officer', 'card:368', 2093))


class CatalogCurrentText(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = compile_catalog()
        cls.e = Engine(cls.catalog)
        cls.by = {}
        for cid, c in cls.e.cards.items():
            cls.by.setdefault(c['label'], cid)
        raw = json.loads((lab.ROOT / 'data/allCards.json').read_text())
        cls.printing = {c['id']: c for c in raw['cards']}
        cls.geese = cls.by['Abigail & Amelia - Gossiping Geese']  # vanilla 2/2

    # ---- helpers ---------------------------------------------------------------------------------
    def label(self, cid):
        return self.e.cards[cid]['label']

    def labels(self, cards):
        return sorted(self.label(c) for c in cards)

    def scenario(self, hands=None, boards=None, ink=(0, 0), decks=None, discards=None, active=0):
        filler = [self.geese] * 6
        s = self.e.scenario(hands=hands, boards=boards, decks=decks or [filler, filler], ink=ink)
        if discards:
            for seat, cards in enumerate(discards):
                s.players[seat].discard = [self.e._physical(s, c) for c in cards]
            s.initial_counts = self.e.inventory(s)
            s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        s.active = active
        return s

    def acts(self, s):
        return self.e.legal_actions(s)

    def pending(self, s):
        return bool(s.bag or s.pending or s.selection or getattr(s, 'singing', None))

    def take(self, s, pred, what):
        options = [a for a in self.acts(s) if pred(a)]
        self.assertTrue(options, f'{what}: not offered; legal: {self.acts(s)}')
        return self.e.step(s, options[0])

    def settle(self, s, pick=None):
        for _ in range(80):
            if not self.pending(s):
                return s
            options = self.acts(s)
            s = self.e.step(s, (pick(options) if pick else None) or options[0])
        self.fail('did not settle')

    @staticmethod
    def accept(options):
        return next((a for a in options if a.get('accept') is True), None) or \
            next((a for a in options if a['kind'] == 'resolve' and not a.get('skip')), None)

    @staticmethod
    def is_decline(a):
        return a.get('accept') is False or bool(a.get('skip'))

    def until_may(self, s):
        """First moves until a "may" (a decline) is offered; the state, and whether one was."""
        for _ in range(20):
            if not self.pending(s):
                return s, False
            if any(self.is_decline(a) for a in self.acts(s)):
                return s, True
            s = self.e.step(s, self.acts(s)[0])
        self.fail('did not settle')

    def play(self, s, label):
        hand = s.players[s.active].hand
        return self.take(s, lambda a: a['kind'] == 'play' and self.label(hand[a['index']]) == label
                         and not a.get('exerted'), f'play {label}')

    def permanent(self, s, seat, label):
        return next(b for b in s.players[seat].board if self.label(b.card) == label)

    def can_quest(self, s, uid):
        return any(a['kind'] == 'quest' and a['source'] == uid for a in self.acts(s))

    def stat(self, s, seat, label, name):
        return self.e.stat(self.permanent(s, seat, label), name, s)

    # ---- the catalog -----------------------------------------------------------------------------
    def test_every_core_card_is_compiled_from_its_newest_printing(self):
        """Rule 1.1.5: each definition's `source_text` is its newest printing's text, and each compiled
        effect's `source_text` is one of that printing's abilities or action effects. On main 173
        definitions keep an older printing's text (most differ only in line breaks or dropped reminder
        text), among them Moana - Of Motunui, Raya - Headstrong, Robin Hood - Unrivaled Archer, Bruno's
        Return, Pluto - Rescue Dog, HeiHei - Persistent Presence, Tuk Tuk - Lively Partner and Judy Hopps -
        Optimistic Officer."""
        for label, _, newest_id in A17_CARDS:
            with self.subTest(card=label):
                self.assertEqual(self.e.cards[self.by[label]]['source_text'], self.printing[newest_id]['fullText'])
        stale, stale_effects = [], []
        for d in self.catalog['definitions'].values():
            newest = self.printing[max(p['source_id'] for p in d['printing_aliases'])]
            if d['source_text'] != newest['fullText']:
                stale.append(d['label'])
            texts = {a.get('fullText') for a in newest.get('abilities', [])} | set(newest.get('effects', []))
            if any(e['source_text'] not in texts for e in d['effects']):
                stale_effects.append(d['label'])
        self.assertEqual(stale, [], f'{len(stale)} definitions keep a superseded printing\'s text')
        self.assertEqual(stale_effects, [], f'{len(stale_effects)} definitions compile a superseded ability')

    def test_every_core_cards_identity_is_unchanged(self):
        """A guard (passes on main): only the text changes. Every definition keeps the identity main gives
        it, from the printing `normalize` and `canonicalize_official_cards` choose (the lowest id among its
        printings, printings without a baseId first): its id, label, base name, names, deck_building_id and
        aliases. So card indices, labels and the Rust card order don't move; Can't Hold It Back Anymore keeps
        its label although its newest printing (id 2417) spells "it"."""
        for label, cid, _ in A17_CARDS + (("Can't Hold It Back Anymore", 'card:2251', 2417),):
            self.assertEqual(self.by.get(label), cid, label)
        for cid, d in sorted(self.catalog['definitions'].items()):
            ids = sorted(p['source_id'] for p in d['printing_aliases'])
            canonical = min(ids, key=lambda i: (bool(self.printing[i].get('baseId')), i))
            c = self.printing[canonical]
            aliases = sorted({self.printing[i]['name'] for i in ids} - {c['name']})
            names = list(dict.fromkeys(n for printed in [c['name']] + aliases for n in [printed] + printed.split(' & ')))
            self.assertEqual((cid, d['id'], d['label'], d['base_name']), (f'card:{canonical}',) * 2 + (c['fullName'], c['name']))
            self.assertEqual(d['printed_name_aliases'], aliases, cid)
            self.assertEqual(d['names'], names, cid)
            self.assertEqual([p['source_id'] for p in d['printing_aliases']], ids, cid)
            self.assertEqual({p['deck_building_id'] for p in d['printing_aliases']}, {d['deck_building_id']}, cid)
        self.assertEqual(self.catalog['definitions']['card:2251']['label'], "Can't Hold It Back Anymore")

    def test_every_core_card_keeps_its_newest_clarifications(self):
        """Rule 1.1.4: "For the purposes of gameplay, the English cards, rules, rulings, and clarifications
        are the official versions." Each definition carries the clarifications of its newest printing that
        has any (1.1.5: the most current information). A newer printing without clarifications (Pongo -
        Determined Father's Enchanted 2141, Mickey Mouse - Detective's set 10 reprint 2349) doesn't withdraw
        them, and a reprint's updated rulings replace the older ones (Moana - Of Motunui's set 9 Q&A on
        1956). Main kept the canonical (oldest) printing's: 19 definitions differ, LeFou - Instigator had
        none."""
        mismatched = []
        for cid, d in sorted(self.catalog['definitions'].items()):
            clarified = [p['source_id'] for p in d['printing_aliases'] if self.printing[p['source_id']].get('clarifications')]
            expected = self.printing[max(clarified)]['clarifications'] if clarified else []
            if d['clarifications'] != expected:
                mismatched.append(d['label'])
        self.assertEqual(mismatched, [], f'{len(mismatched)} definitions keep older or no clarifications')
        for label, newest in (('Pongo - Determined Father', 1938), ('Mickey Mouse - Detective', 154),
                              ('Moana - Of Motunui', 1956), ('LeFou - Instigator', None)):
            d = self.catalog['definitions'][self.by[label]]
            self.assertTrue(d['clarifications'], label)
            if newest:
                self.assertEqual(d['clarifications'], self.printing[newest]['clarifications'], label)

    # ---- the cards -------------------------------------------------------------------------------
    def test_moana_of_motunui_readies_and_restricts_only_her_other_exerted_princesses(self):
        """Moana - Of Motunui, WE CAN FIX IT (current text, id 1956): "Whenever this character quests, you
        may ready your other exerted Princess characters. If you do, they can't quest for the rest of this
        turn." Rules 1.1.5 and 6.1.5.1 ("If [A] can't be completely performed, the effect can't continue in
        sequence"). Accepted: the exerted Princess (Moana - Undeterred Voyager) is readied and can't quest;
        the ready one (Aurora - Regal Princess, dry) is untouched and can quest. With no other exerted
        Princess nobody is restricted (the set 9 Q&A on id 1956: "If you don't use We Can Fix It, your
        other Princess characters can quest as normal"). Main compiles the oldest text (id 14: "ready your
        other Princess characters. They can't quest ..."), which restricts the ready Princess too."""
        moana, aurora = self.by['Moana - Of Motunui'], self.by['Aurora - Regal Princess']
        voyager = self.by['Moana - Undeterred Voyager']
        s = self.scenario(boards=[[{'card': moana, 'dry': True}, {'card': voyager, 'dry': True, 'ready': False},
                                   {'card': aurora, 'dry': True}], []])
        s = self.take(s, lambda a: a['kind'] == 'quest' and a['source'] == 1, 'Moana quests')
        s = self.settle(s, self.accept)
        exerted, ready = self.permanent(s, 0, 'Moana - Undeterred Voyager'), self.permanent(s, 0, 'Aurora - Regal Princess')
        self.assertTrue(exerted.ready, 'the exerted Princess is readied')
        self.assertFalse(self.can_quest(s, exerted.uid), 'the Princess she readied can\'t quest')
        self.assertTrue(self.can_quest(s, ready.uid), 'the Princess that was already ready can still quest')
        # No other exerted Princess: nothing is readied, so nobody is restricted.
        s = self.scenario(boards=[[{'card': moana, 'dry': True}, {'card': aurora, 'dry': True}], []])
        s = self.take(s, lambda a: a['kind'] == 'quest' and a['source'] == 1, 'Moana quests')
        s = self.settle(s, self.accept)
        self.assertTrue(self.can_quest(s, self.permanent(s, 0, 'Aurora - Regal Princess').uid),
                        'no exerted Princess: Aurora can still quest')

    def test_raya_headstrong_already_ready_is_not_restricted(self):
        """Raya - Headstrong, NOTE TO SELF, DON'T DIE (current text, id 2063): "During your turn, whenever
        this character banishes another character in a challenge, you may ready this character. If you do,
        she can't quest for the rest of this turn." Rules 1.1.5, 6.1.5.1 and RULES-DECISIONS section 4
        (readying a ready character readies nothing, so "If you do" fails). Raya banishes an exerted Abigail
        & Amelia - Gossiping Geese in a challenge; before the ability resolves the test readies her
        (standing for anything that readies her first). Accepted, she may still quest. Main compiles the
        oldest text (id 338: "She can't quest ..." as its own sentence): restricted. Exerted (the ordinary
        case), she is readied and can't quest."""
        raya = self.by['Raya - Headstrong']
        for already_ready in (True, False):
            with self.subTest(already_ready=already_ready):
                s = self.scenario(boards=[[{'card': raya, 'dry': True}], [{'card': self.geese, 'dry': True, 'ready': False}]])
                s = self.take(s, lambda a: a['kind'] == 'challenge' and a['source'] == 1 and a['target'] == 2, 'challenge')
                self.assertEqual(len(s.bag), 1, 'NOTE TO SELF, DON\'T DIE waits in the bag')
                self.assertFalse(s.players[0].board[0].ready, 'setup: the challenge exerted Raya')
                if already_ready:
                    s.players[0].board[0].ready = True
                s = self.settle(s, self.accept)
                r = self.permanent(s, 0, 'Raya - Headstrong')
                self.assertTrue(r.ready)
                self.assertEqual(self.can_quest(s, r.uid), already_ready,
                                 'already ready: nothing readied, no restriction' if already_ready
                                 else 'readied: she can\'t quest')

    def test_robin_hood_unrivaled_archer_feed_the_poor_is_a_may(self):
        """Robin Hood - Unrivaled Archer, FEED THE POOR (current text, id 2098): "When you play this
        character, if an opponent has more cards in their hand than you, you may draw a card." Rule 6.1.4:
        "If an effect contains the word 'may,' the player whose ability generated the effect can choose
        whether they want it to happen as the effect resolves." Declined: the hand and deck are unchanged;
        accepted: the card is drawn. Main compiles the oldest text (ids 157 and 664: "draw a card"): no
        choice, the card is drawn."""
        robin, abuelita = self.by['Robin Hood - Unrivaled Archer'], self.by['Abuelita - Loving Grandmother']
        s = self.scenario(hands=[[robin], [self.geese, self.geese]], ink=(6, 0), decks=[[abuelita], [self.geese]])
        s, may = self.until_may(self.play(s, 'Robin Hood - Unrivaled Archer'))
        self.assertTrue(may, f'FEED THE POOR offers no "may" (6.1.4); hand {self.labels(s.players[0].hand)}')
        declined = self.settle(self.take(s, self.is_decline, 'decline'))
        self.assertEqual((declined.players[0].hand, self.labels(declined.players[0].deck)),
                         ([], ['Abuelita - Loving Grandmother']), 'declined: nothing drawn')
        accepted = self.settle(s, self.accept)
        self.assertEqual((self.labels(accepted.players[0].hand), accepted.players[0].deck),
                         (['Abuelita - Loving Grandmother'], []), 'accepted: the card is drawn')

    def test_brunos_return_removal_is_a_may(self):
        """Bruno's Return (current text, id 1965): "Return a character card from your discard to your hand.
        You may remove up to 2 damage from chosen character." Rule 6.1.4: declined, no character is chosen.
        The only character to choose is an opposing Flynn Rider - High-Climbing Rogue (WE CAN WORK THIS OUT:
        "Whenever an opponent chooses this character for an action or ability, they choose and discard a
        card"): declining keeps Bruno's player from discarding. Accepted, Flynn is chosen, his damage is
        removed, and Bruno's player discards a card. Main compiles the oldest text (id 717: "Then remove up
        to 2 damage from chosen character"): Flynn must be chosen and the player discards."""
        bruno, flynn = self.by["Bruno's Return"], self.by['Flynn Rider - High-Climbing Rogue']
        abuelita = self.by['Abuelita - Loving Grandmother']
        s = self.scenario(hands=[[bruno, self.geese], []], boards=[[], [{'card': flynn, 'dry': True, 'damage': 1}]],
                          ink=(2, 0), discards=[[abuelita], []])
        s = self.play(s, "Bruno's Return")
        for _ in range(10):
            options = self.acts(s)
            recover = [a for a in options if a['kind'] == 'vm_recover']
            if recover:
                s = self.e.step(s, recover[0])
                break
            s = self.e.step(s, options[0])
        s, may = self.until_may(s)
        hand = self.labels(s.players[0].hand)
        self.assertTrue(may, f'the removal offers no "may" (6.1.4); hand {hand}')
        self.assertEqual(hand, ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'],
                         'the character card returned first')
        declined = self.settle(self.take(s, self.is_decline, 'decline'))
        self.assertEqual([h for h in declined.history if h.get('event') == 'chosen'], [], 'no character chosen')
        self.assertEqual(self.labels(declined.players[0].hand), ['Abigail & Amelia - Gossiping Geese', 'Abuelita - Loving Grandmother'],
                         'Flynn wasn\'t chosen: nothing discarded')
        self.assertEqual(declined.players[1].board[0].damage, 1)
        uid = self.permanent(s, 1, 'Flynn Rider - High-Climbing Rogue').uid
        accepted = self.take(s, lambda a: a.get('accept') is True, 'accept')
        accepted = self.settle(self.take(accepted, lambda a: a['kind'] == 'vm_target' and a['target'] == uid and a['amount'] == 1,
                                         'remove 1 from Flynn'))
        self.assertEqual([h['uid'] for h in accepted.history if h.get('event') == 'chosen'], [uid], 'Flynn is chosen')
        self.assertEqual(accepted.players[1].board[0].damage, 0, 'his damage is removed')
        self.assertEqual(len(accepted.players[0].hand), 1, 'WE CAN WORK THIS OUT: Bruno\'s player discards a card')

    def test_pluto_rescue_dog_chooses_the_character_it_heals(self):
        """Pluto - Rescue Dog, TO THE RESCUE (current text, id 1952): "When you play this character, you may
        remove up to 3 damage from chosen character of yours." "Chosen character of yours" is a choice (rule
        6.1.3.1 Example A: "'Banish chosen character' is an effect with a choice requirement (chosen
        character)"), so the character the damage is removed from is recorded as chosen (the 'chosen' event
        Tod - Knows All the Tricks and Flynn Rider - High-Climbing Rogue listen to; chosen_rules.text_chooses
        reads it from the ability's text, A44). Declined (6.1.4): nothing chosen, nothing removed. Main
        compiles the oldest text (id 711: "from one of your characters"), a selection, not a choice
        (RULES-DECISIONS section 17): nothing chosen."""
        pluto, sara = self.by['Pluto - Rescue Dog'], self.by['Dr. Sara Bellum - Head of Research']
        for accepted in (True, False):
            with self.subTest(accepted=accepted):
                s = self.scenario(hands=[[pluto], []], boards=[[{'card': sara, 'damage': 2, 'dry': True}], []], ink=(5, 0))
                s, may = self.until_may(self.play(s, 'Pluto - Rescue Dog'))
                self.assertTrue(may, 'TO THE RESCUE is a "may" (6.1.4)')
                uid = self.permanent(s, 0, 'Dr. Sara Bellum - Head of Research').uid
                if accepted:
                    s = self.take(s, lambda a: a['kind'] == 'resolve' and a.get('target') == uid and a.get('amount') == 2,
                                  'remove 2 from Dr. Sara Bellum')
                else:
                    s = self.take(s, self.is_decline, 'decline')
                s = self.settle(s)
                self.assertEqual(self.permanent(s, 0, 'Dr. Sara Bellum - Head of Research').damage, 0 if accepted else 2)
                self.assertEqual([h['uid'] for h in s.history if h.get('event') == 'chosen'], [uid] if accepted else [],
                                 '"chosen character of yours" is chosen' if accepted else 'declined: nothing chosen')

    def test_heihei_persistent_presence_returns_only_from_the_discard(self):
        """HeiHei - Persistent Presence, HE'S BACK! (current text, id 2521): "When this character is
        banished in a challenge, return this card from your discard to your hand." Rule 6.1.11.1: "If card
        text references a specific zone where 'that' card is put or located, only that zone is checked."
        Duke Weaselton - Surly Crook (damaged 1) challenges an exerted HeiHei; both are banished; Duke's
        APPREHENDED ("you may play a character with cost 2 or less for free"), the active player's, resolves
        first (7.7.4.2) and plays Aurora - Regal Princess. HE'S BACK! then returns HeiHei from the discard,
        and Aurora stays in play. A guard (passes on main): `zone_source_return` already does this here,
        because Python permanents never reuse a uid (and Rust's `lab_source_return` now checks the slot's
        card); the current text compiles to a `zone_transform` from the discard, which must do the same."""
        heihei, duke = self.by['HeiHei - Persistent Presence'], self.by['Duke Weaselton - Surly Crook']
        aurora = self.by['Aurora - Regal Princess']
        s = self.scenario(hands=[[], [aurora]], boards=[[{'card': heihei, 'dry': True, 'ready': False}],
                                                        [{'card': duke, 'dry': True, 'damage': 1}]], active=1)
        s = self.take(s, lambda a: a['kind'] == 'challenge' and a['source'] == 2 and a['target'] == 1, 'Duke challenges')
        s = self.settle(s, lambda options: next((a for a in options if a['kind'] == 'vm_play_free'), None) or self.accept(options))
        self.assertEqual(self.labels(s.players[0].hand), ['HeiHei - Persistent Presence'], 'HeiHei returned from the discard')
        self.assertEqual(s.players[0].discard, [])
        self.assertEqual([self.label(b.card) for b in s.players[1].board], ['Aurora - Regal Princess'], 'Aurora stays in play')
        self.assertEqual(s.players[1].hand, [])
        # Attacking: banished in the challenge, back to the hand.
        s = self.scenario(boards=[[{'card': heihei, 'dry': True}], [{'card': self.geese, 'dry': True, 'ready': False}]])
        s = self.settle(self.take(s, lambda a: a['kind'] == 'challenge' and a['source'] == 1, 'HeiHei challenges'), self.accept)
        self.assertEqual((self.labels(s.players[0].hand), s.players[0].discard), (['HeiHei - Persistent Presence'], []))

    def test_tuk_tuk_lively_partner_bonus_only_if_both_moved(self):
        """Tuk Tuk - Lively Partner, ON A ROLL (current text, id 2065): "When you play this character, you
        may move him and one of your other characters to the same location for free. If you do, the other
        character gets +2 ¤ this turn." Rules 6.1.5.1 and 4.7.2 ("If a player chooses to move a character to
        a location and that character is already at that location, the move doesn't happen"). Big Nose -
        Lovesick Poet (1 ¤) is already at Zootopia - Tundratown: his move doesn't happen, so no +2 ¤. Main
        compiles the oldest text (id 818: "The other character gets +2 ¤ this turn." as its own sentence):
        +2 ¤. When both move, +2 ¤."""
        tuk, zoo, poet = self.by['Tuk Tuk - Lively Partner'], self.by['Zootopia - Tundratown'], self.by['Big Nose - Lovesick Poet']
        for already_there in (True, False):
            with self.subTest(already_there=already_there):
                at = {'location': 1} if already_there else {}
                s = self.scenario(hands=[[tuk], []], boards=[[{'card': zoo, 'dry': True}, {'card': poet, 'dry': True, **at}], []],
                                  ink=(3, 0))
                s = self.settle(self.play(s, 'Tuk Tuk - Lively Partner'), self.accept)
                self.assertEqual(self.permanent(s, 0, 'Tuk Tuk - Lively Partner').location, 1, 'Tuk Tuk moved')
                self.assertEqual(self.permanent(s, 0, 'Big Nose - Lovesick Poet').location, 1)
                self.assertEqual(self.stat(s, 0, 'Big Nose - Lovesick Poet', 'strength'), 1 if already_there else 3,
                                 'his move didn\'t happen: no +2 ¤' if already_there else 'both moved: +2 ¤')

    def test_winnie_the_pooh_hunny_wizard_is_a_hunny_character(self):
        """Winnie the Pooh - Hunny Wizard: its current printings (ids 1977 and 2145; the official gallery
        record for culture_invariant_id 1977 lists subtypes Dreamborn, Hero, Sorcerer, Hunny) carry the
        Hunny classification that its first printing (id 275) lacks. Rule 1.1.5 makes the current
        information official, so Winnie is a Hunny character: Roo - Hunny Rogue's ELUSIVE EXPERTISE ("While
        you have another Hunny character in play, this character gains Evasive") applies with Winnie in
        play, and not with a character that isn't a Hunny. Main took the classifications from the oldest
        printing: Roo had no Evasive. (Rust reads classifications from engine-rs/data/cards.json, changed
        to the current printing's in the same unit.)"""
        roo, winnie = self.by['Roo - Hunny Rogue'], self.by['Winnie the Pooh - Hunny Wizard']
        for with_winnie in (True, False):
            with self.subTest(with_winnie=with_winnie):
                other = winnie if with_winnie else self.geese
                s = self.scenario(boards=[[{'card': roo, 'dry': True}, {'card': other, 'dry': True}], []])
                self.assertEqual('Evasive' in self.e.keywords(s, self.permanent(s, 0, 'Roo - Hunny Rogue')), with_winnie,
                                 'Winnie is another Hunny character' if with_winnie else 'the Geese are not a Hunny character')
        self.assertEqual(self.e.cards[winnie]['classifications'], self.printing[2145]['subtypes'])

    def test_judy_hopps_optimistic_officer_draws_only_if_she_banished(self):
        """Judy Hopps - Optimistic Officer, DON'T CALL ME CUTE (current text, id 2093): "When you play this
        character, you may banish chosen item. If you do, its player draws a card." Rule 6.1.5.1 Example C
        quotes this printing: "If the player chooses not to banish a chosen item, they don't draw a card."
        A guard (passes on main: main already draws nothing when declined); the current text compiles to a
        new program shape (`optional [banish, effect_block {linked_player draw, requires_previous}]`) that
        must do the same, and draw for the item's player when accepted."""
        judy, jukebox = self.by['Judy Hopps - Optimistic Officer'], self.by['Jukebox']
        for accepted in (False, True):
            with self.subTest(accepted=accepted):
                s = self.scenario(hands=[[judy], []], boards=[[], [jukebox]], ink=(3, 0))
                s = self.play(s, 'Judy Hopps - Optimistic Officer')
                s = self.settle(s, (lambda o: self.accept(o) or next((a for a in o if a.get('target') == 1), None))
                                if accepted else (lambda o: next((a for a in o if self.is_decline(a)), None)))
                self.assertEqual((len(s.players[0].hand), len(s.players[1].hand)), (0, 1 if accepted else 0))
                self.assertEqual(self.labels(s.players[1].discard), ['Jukebox'] if accepted else [])


if __name__ == '__main__':
    unittest.main()
