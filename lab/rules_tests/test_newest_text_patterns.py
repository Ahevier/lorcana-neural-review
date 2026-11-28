"""Unit newest_text_patterns (known issue A17, its first half): every Core card's newest printing compiles.

Rule 1.1.5: "Card text and rules may be updated. The most current updated information is the
official version for gameplay." Rule 1.1.4: "For the purposes of gameplay, the English cards, rules,
rulings, and clarifications are the official versions." The catalog compiles each card from its
oldest printing (lab.normalize and official_identity.canonicalize_official_cards pick it); the unit
catalog_current_text switches to the newest printing, which needs every Core card's newest text to
compile first. Seven newest printings matched no pattern: Anna - Soothing Sister, Mulan - Elite
Archer, Moana - Of Motunui, Bruno Madrigal - Undetected Uncle, Colors of the Wind, Dig a Little
Deeper and One Last Hope.

Six of them change wording only, so a pattern must give the same program for the old and the new
wording (1.1.7: reminder text "isn't rules text ... and may vary without changing the meaning of the
rules"). Moana's newest text is a real rules change (6.1.5.1). With the oldest printing still
selected, no compiled program may change.

The newest printing of a card is the printing with the highest id in data/allCards.json among the
catalog's printings of that card (its `printing_aliases`). Rules references are to
references/rules-2026-10.txt; the ink-symbol ruling is references/winterspell-set-notes.txt.

Run from the lab root: python3 -B -m unittest rules_tests.test_newest_text_patterns
"""
import json
import re
import unittest
from unittest import mock

import lab
import rules_catalog
from rules_catalog import compile_catalog, compile_effect

# card: (the printing the catalog compiles today, its newest printing), ids in data/allCards.json.
WORDING_ONLY = {
    'Anna - Soothing Sister': (2513, 2690),
    'Mulan - Elite Archer': (805, 3240),
    'Bruno Madrigal - Undetected Uncle': (730, 1936),
    'Colors of the Wind': (2527, 2691),
    'Dig a Little Deeper': (853, 2102),
    'One Last Hope': (888, 2176),
}
MOANA = ('Moana - Of Motunui', 14, 1956)


def _cards():
    return {c['id']: c for c in json.loads((lab.ROOT / 'data/allCards.json').read_text())['cards']}


def _entries(card):
    """The abilities compile_catalog compiles for one printing: its abilities without a song's
    standard singing reminder (the song turn action implements it), then its action effects."""
    entries = [a for a in card.get('abilities', []) if not (
        'Song' in card.get('subtypes', []) and a['type'] == 'static'
        and re.fullmatch(r'A character with cost \d+ or more can ⟳ to sing this song for free\.',
                         lab.clean(a.get('effect', ''))))]
    return entries + [{'type': 'action', 'effect': s, 'fullText': s} for s in card.get('effects', [])]


def _compile_selected(choice):
    """compile_catalog() with the named cards compiled from the given printing ids."""
    normalize = lab.normalize

    def selected(raw, format_name, as_of):
        nodes = normalize(raw, format_name, as_of)
        for node in nodes:
            if node['name'] in choice:
                if choice[node['name']] not in node['source_ids']:
                    raise AssertionError(f"{node['name']}: card {choice[node['name']]} is not one of its printings")
                node['id'] = 'card:%d' % choice[node['name']]
                # Since catalog_current_text (rule 1.1.5) compile_catalog reads a card's text from
                # `current_source_id` (its newest printing): select the printing's text too.
                node['current_source_id'] = choice[node['name']]
        return nodes

    with mock.patch.object(lab, 'normalize', selected):
        return compile_catalog()


def _program(definition):
    """A card's compiled program: what the engines run, without the printing's text and effect ids."""
    return {'statics': definition['statics'], 'keywords': definition['keywords'],
            'shift_names': definition['shift_names'],
            'effects': [{k: v for k, v in e.items() if k not in ('source_text', 'ontology_effect')}
                        for e in definition['effects']]}


def _labels(catalog):
    return {d['label']: d for d in catalog['definitions'].values()}


class NewestPrintingsCompile(unittest.TestCase):
    """Rule 1.1.5: the newest printing of every Core card compiles."""

    @classmethod
    def setUpClass(cls):
        cls.cards = _cards()
        cls.main = json.loads((lab.ROOT / 'output/core/executable.json').read_text())
        cls.old = _compile_selected({name: ids[0] for name, ids in WORDING_ONLY.items()})
        cls.new = _compile_selected({name: ids[1] for name, ids in WORDING_ONLY.items()})

    def test_every_core_cards_newest_printing_compiles(self):
        """Rule 1.1.5: for every card of the Core catalog, each ability of its newest printing compiles
        (rules_catalog.compile_effect, which takes keyword lines through _compile_native). Main
        returned None for seven: Anna - Soothing Sister, Mulan - Elite Archer, Moana - Of Motunui,
        Bruno Madrigal - Undetected Uncle, Colors of the Wind, Dig a Little Deeper, One Last Hope."""
        failures = []
        for definition in self.main['definitions'].values():
            newest = self.cards[max(p['source_id'] for p in definition['printing_aliases'])]
            for a in _entries(newest):
                result = compile_effect(a)
                programs = result.get('multiple_effects', [result]) if result else [None]
                if any(p is None for p in programs):
                    failures.append(f"{definition['label']} (card {newest['id']}): {lab.clean(a['fullText'])}")
        self.assertEqual(sorted(failures), [], '\n'.join(['newest printings that do not compile:'] + sorted(failures)))

    def assertSameProgram(self, name):
        old_id, new_id = WORDING_ONLY[name]
        excluded = {e['name']: e['reasons'] for e in self.new['excluded']}
        if name in excluded:
            self.fail(f'{name}: its newest printing (card {new_id}) does not compile: {excluded[name]}')
        old, new = _labels(self.old)[name], _labels(self.new)[name]
        self.assertEqual((old['id'], new['id']), (f'card:{old_id}', f'card:{new_id}'))
        self.assertEqual(_program(new), _program(old), f'{name}: the newest wording must give the same program')

    def test_anna_soothing_sister_shift_names_come_from_her_name(self):
        """Anna - Soothing Sister, UNUSUAL TRANSFORMATION, newest printing: "If a card left a player's
        discard this turn, this character gains Shift 0 ⬡." The old printing adds the reminder "(You
        may pay 0 ⬡ to play this on top of one of your characters named Anna.)". Reminder text isn't
        rules text (1.1.7); Shift means "put this card on top of another character you have in play
        with the same name" (8.10.1). So the static is the same shift_option onto Anna, its names
        taken from the card's own name, as compile_catalog does for a keyword "Shift N ⬡" with no
        reminder (default_names)."""
        self.assertSameProgram('Anna - Soothing Sister')

    def test_mulan_elite_archer_shift_5_without_its_reminder(self):
        """Mulan - Elite Archer, newest printing (card 3240): the keyword line is "Shift 5" (no ⬡ and no
        reminder; the older printings say "Shift 5 (You may pay 5 ⬡ to play this on top of one of
        your characters named Mulan.)"). The keyword's value is 5 and Shift goes onto a character with
        the same name (8.10.1; reminder text isn't rules text, 1.1.7): Shift 5 onto Mulan, as now."""
        self.assertSameProgram('Mulan - Elite Archer')
        mulan = _labels(self.new)['Mulan - Elite Archer']
        self.assertEqual((mulan['keywords'].get('Shift'), mulan['shift_names']), (5, ['Mulan']))

    def test_bruno_madrigal_undetected_uncle_put_it_into_your_hand(self):
        """Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT, newest printing: "If it's the
        named card, put it into your hand and gain 3 lore." (old: "put that card into your hand").
        "It" is the revealed card (1.1.5): the same reveal_name program with lore 3."""
        self.assertSameProgram('Bruno Madrigal - Undetected Uncle')

    def test_colors_of_the_wind_counts_ink_symbols(self):
        """Colors of the Wind, newest printing: "Draw a card for each different ink symbol on cards
        revealed this way." (old: "each different ink type of cards revealed this way"). The
        Winterspell Q&A (1.1.4) counts "the number of unique ink type symbols" either way: the same
        reveal_both program with draw_colors."""
        self.assertSameProgram('Colors of the Wind')

    def test_dig_a_little_deeper_one_sentence(self):
        """Dig a Little Deeper, newest printing: "Look at the top 7 cards of your deck. Put 2 into your
        hand and the rest on the bottom of your deck in any order." (old: "Put 2 into your hand. Put
        the rest on the bottom of your deck in any order."). The same instruction (1.1.5): the same
        reveal_look program (count 7, take 2, rest bottom)."""
        self.assertSameProgram('Dig a Little Deeper')

    def test_one_last_hope_hero_can_also_challenge_ready_characters(self):
        """One Last Hope, newest printing: "If a Hero character is chosen, they can also challenge ready
        characters this turn." (old: "they may also challenge"). A permission either way, not a
        choice made as the effect resolves (1.1.5): the same linked_apply_if with challenge_ready."""
        self.assertSameProgram('One Last Hope')

    def test_moana_of_motunui_readies_only_exerted_princesses_and_restricts_those_readied(self):
        """Moana - Of Motunui, WE CAN FIX IT, newest printing (card 1956): "Whenever this character
        quests, you may ready your other exerted Princess characters. If you do, they can't quest for
        the rest of this turn." The newest text governs (1.1.5). It is a rules change from "ready your
        other Princess characters. They can't quest for the rest of this turn.": only the other
        exerted Princesses are readied, and "[A]. If you do, [B]" restricts only those readied
        (6.1.5.1: "If [A] can't be completely performed, the effect can't continue in sequence")."""
        name, old_id, new_id = MOANA
        ability = self.cards[new_id]['abilities'][0]
        self.assertEqual(ability.get('name'), 'WE CAN FIX IT')
        result = compile_effect(ability)
        self.assertIsNotNone(result, f'{name} (card {new_id}): WE CAN FIX IT does not compile')
        today = _labels(self.main)[name]['effects'][0]
        self.assertEqual((result['trigger'], result['listen']), (today['trigger'], today['listen']))
        self.assertIs(result['optional'], True)
        self.assertEqual([o['op'] for o in result['operations']], ['group'], result['operations'])
        group = result['operations'][0]
        set_fields = lambda d: {k: v for k, v in d.items() if v not in (None, False)}
        self.assertEqual(set_fields(group['selector']),
                         {'type': 'Character', 'side': 'own', 'other': True, 'classification': 'Princess', 'state': 'exerted'})
        self.assertEqual([set_fields(o) for o in group['operations']],
                         [{'op': 'ready', 'no_quest': True, 'restriction_conditional': True}])

    def test_the_compiled_catalog_is_unchanged(self):
        """Guard (passes on main, must still pass): with the oldest printing still selected, no compiled
        program changes. compile_catalog() equals the tracked output/core/executable.json. (Since
        catalog_current_text the catalog compiles each card's newest printing, rule 1.1.5, and the
        tracked file was regenerated with it: the guard still checks that the two agree.)"""
        catalog = compile_catalog()
        changed = sorted(d['label'] for cid, d in catalog['definitions'].items()
                         if self.main['definitions'].get(cid) != d)
        changed += sorted(d['label'] for cid, d in self.main['definitions'].items() if cid not in catalog['definitions'])
        self.assertEqual(changed, [])
        self.assertEqual(catalog['catalog_sha256'], self.main['catalog_sha256'])


if __name__ == '__main__':
    unittest.main()
