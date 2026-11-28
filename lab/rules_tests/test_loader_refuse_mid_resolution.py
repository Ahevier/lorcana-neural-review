"""Unit loader_refuse_mid_resolution (known issue D10, part 5, first step): a decision in the middle of a resolution
is never checked or loaded silently wrong. The Rust loader (engine-rs crates/guest `rebuild`) refuses such a message,
naming what it can't rebuild (its tests: crates/guest/tests/fix_loader_refuse_mid_resolution.rs), and the self-check
reports every decision it skips, with its reason: the Rust adapter's `checked_mismatches` on stderr, and here
planner/loader_check.py `decisions_for`, which used to drop every decision that offers no free main-phase move without
a word.

The rules make those decisions part of the game state (references/rules-2026-10.txt):
- 1.7.2: "Effects, turn actions (see section 4), and game actions (see 1.7.1) must fully resolve before the next
  effect, turn action, or game action can happen";
- 1.7.4 and 7.7.4.2: triggered abilities wait in the bag, and the active player "choose[s] any one of their
  triggered effects and fully resolve[s] it" (Kuzco - Wanted Llama's OK, WHERE AM I? and Belle - Snowfield
  Strategist's WINTER STOCKPILE, both waiting after Fire the Cannons! banished Kuzco);
- 4.3.3.2 and 6.1.3: an action's effect resolves as it is played, and "All choices for effects are made as the effect
  resolves" (Fire the Cannons!, "Deal 2 damage to chosen character.", waiting for its target; Develop Your Brain,
  "Look at the top 2 cards of your deck. Put one into your hand and the other on the bottom of your deck.", waiting
  for the card to keep);
- 8.12.2: Sing Together adds "the ink costs of one or more of your ready characters together" (A Pirate's Life,
  Sing Together 6, with its singers being chosen);
- 4.6.5: "challenges" triggered abilities resolve from the bag, and "Once all effects in the bag have resolved, the
  challenge moves to the Challenge Damage step" (Queen of Hearts - Sensing Weakness's LET THE GAME BEGIN during a
  challenge).

The scenarios here also make the referee messages the Rust tests load (crates/guest/tests/fixtures/
loader_refuse_mid_resolution.jsonl), built with planner/guest_match.py's `state_view`, `action_list`, `prompt_for` and
`public_move` as GuestPilot builds them. After a change to the protocol's fields, regenerate that file from the lab
root with
  python3 -B -m rules_tests.test_loader_refuse_mid_resolution --write-fixture <engine-rs>/crates/guest/tests/fixtures/loader_refuse_mid_resolution.jsonl

Run from the lab root: python3 -B -m unittest rules_tests.test_loader_refuse_mid_resolution
"""
import json
import sys
import unittest
from unittest import mock

from experiment_core import acting_seat
from planner.guest_match import action_list, prompt_for, public_move, state_view
from planner.match import engine_and_cards

FILLER = 'Abigail & Amelia - Gossiping Geese'      # 2 ink, 2/2, 2 lore, no text

# name: (seat 0's board, seat 1's board, seat 0's hand, the guest's scripted moves, the last decision's action kinds,
#        the reason `loader_check.skip_reason` gives each decision after the first, settled one)
SCENARIOS = {
    # Fire the Cannons! is played and waits for its target (pending), then banishes the active player's own Kuzco -
    # Wanted Llama (2 willpower): its OK, WHERE AM I? and Belle - Snowfield Strategist's WINTER STOCKPILE both wait in
    # the bag (7.7.4.2).
    'two_banish_triggers': (
        [{'card': 'Kuzco - Wanted Llama'}, {'card': 'Belle - Snowfield Strategist'}], [{'card': FILLER}],
        ['Fire the Cannons!'],
        [{'kind': 'play'}, {'kind': 'resolve_action', 'target': 1}], {'resolve'},
        ['pending', 'bag']),
    # Fire the Cannons! waits for its target (6.1.3): every character in play but the opposing Ward one (8.15.1).
    'fire_the_cannons_target': (
        [{'card': 'Mickey Mouse - True Friend'}, {'card': 'Aurora - Tranquil Princess'}],
        [{'card': 'Mickey Mouse - Steamboat Pilot'}, {'card': 'Big Mama - Clever and Calming'}],
        ['Fire the Cannons!'],
        [{'kind': 'play'}], {'resolve_action'},
        ['pending']),
    # Develop Your Brain resolves and its player chooses the card to put into their hand (1.7.3, 6.1.3).
    'develop_your_brain_choice': (
        [{'card': FILLER}], [{'card': FILLER}],
        ['Develop Your Brain'],
        [{'kind': 'play'}, {'kind': 'resolve_action'}], {'vm_reveal_take'},
        ['pending', 'choice']),
    # A Pirate's Life (Sing Together 6) and four 2-cost characters: singing begins, and the first singer is chosen
    # (8.12.2).
    'sing_together_partway': (
        [{'card': FILLER}, {'card': FILLER}, {'card': FILLER}, {'card': FILLER}], [{'card': FILLER}],
        ["A Pirate's Life"],
        [{'kind': 'begin_singing'}, {'kind': 'choose_singer', 'source': 1}], {'choose_singer'},
        ['singing', 'singing']),
    # The Geese challenge an exerted Olaf - Friendly Snowman (1/3); Queen of Hearts - Sensing Weakness's LET THE
    # GAME BEGIN waits in the bag before the Challenge Damage step (4.6.5).
    'challenge_with_trigger': (
        [{'card': 'Queen of Hearts - Sensing Weakness'}, {'card': FILLER}],
        [{'card': 'Olaf - Friendly Snowman', 'ready': False}],
        [],
        [{'kind': 'challenge', 'source': 2, 'target': 3}], {'resolve'},
        ['bag, in a challenge']),
}

_E = None


def engine():
    global _E
    if _E is None:
        _E, _ = engine_and_cards()
    return _E


def _pick(acts, want):
    for a in acts:
        if all(a.get(k) == v for k, v in want.items()):
            return a
    raise AssertionError(f'no action {want}')


def transcript(name):
    """The referee's messages to the guest (seat 0) in scenario `name`, as planner/guest_match.py's GuestPilot builds
    them: `game_start` (with `cards` left empty; the adapter reads only the decklists), then a `decide` at every
    decision of the guest from the settled start up to the scenario's last decision, in the middle of a resolution.
    Also returns the states of those decisions, in order."""
    E = engine()
    by = {}
    for cid, c in E.cards.items():
        by.setdefault(c['label'], cid)
    mine, theirs, hand, script, last_kinds, _ = SCENARIOS[name]
    boards = [[dict(b, card=by[b['card']], dry=b.get('dry', True)) for b in side] for side in (mine, theirs)]
    s = E.scenario(hands=[[by[n] for n in hand], []], boards=boards, ink=(9, 9),
                   decks=[[by[FILLER]] * 10, [by[FILLER]] * 10])
    names = sorted(({b['card'] for b in mine + theirs} | set(hand)) - {FILLER})
    deck = [{'name': FILLER, 'count': 30}] + [{'name': n, 'count': 2} for n in names]
    messages = [{'type': 'game_start', 'game': name, 'you': 0, 'first_player': 0, 'decks': [deck, deck], 'cards': {}}]
    states, moves, n = [], [], 0
    for decision, want in enumerate(script + [None], 1):
        acts = E.legal_actions(s)
        assert acting_seat(s) == 0, (name, decision)
        states.append(s)
        messages.append({'type': 'decide', 'game': name, 'decision': decision, 'you': 0, 'turn': s.turn,
                         'prompt': prompt_for(s), 'moves': moves, 'state': state_view(E, s, 0, 0),
                         'actions': action_list(E, s, acts, 0)})
        moves = []
        if want is None:
            kinds = {a['kind'] for a in acts}
            assert kinds == last_kinds, (name, kinds)
            return messages, states
        action = _pick(acts, want)
        after = E.step(s, action)
        n += 1
        moves.append(public_move(E, s, after, action, 0, 0, n))
        s = after


def write_fixture(path):
    lines = []
    for name in SCENARIOS:
        messages, _ = transcript(name)
        lines += [json.dumps({'test': name, 'message': m}, ensure_ascii=True, separators=(',', ':')) for m in messages]
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def recorded(states):
    """A recorded game whose replay is `states` (the scenario's decisions and one move after the last), for
    `decisions_for`, which replays `t` with planner.guest_judge.replay."""
    E = engine()
    last = states[-1]
    replayed = states + [E.step(last, E.legal_actions(last)[0])]
    return {'game': 'scenario', 'start': 0, 'moves': [[acting_seat(s), 0] for s in states]}, replayed


class LoaderCheckReportsSkippedDecisions(unittest.TestCase):
    def test_each_decision_inside_a_resolution_is_reported_with_its_reason(self):
        """`decisions_for` sends the settled main-phase decision of each scenario and reports every later one, the
        decisions inside a resolution, with what it is in the middle of: an effect resolving (Fire the Cannons!,
        Develop Your Brain; 4.3.3.2, 6.1.3), a choice made as an effect resolves (Develop Your Brain; 1.7.3, 6.1.3),
        a song sung together with its singers being chosen (A Pirate's Life; 8.12.2), triggered abilities in the bag
        (Kuzco - Wanted Llama and Belle - Snowfield Strategist; 1.7.4, 7.7.4.2), and in the bag during a challenge
        (Queen of Hearts - Sensing Weakness's LET THE GAME BEGIN; 4.6.5)."""
        from planner import loader_check
        for name, scenario in SCENARIOS.items():
            with self.subTest(name):
                _, states = transcript(name)
                t, replayed = recorded(states)
                with mock.patch('planner.guest_judge.replay', return_value=replayed):
                    result = loader_check.decisions_for(engine(), t)
                self.assertTrue(isinstance(result, tuple), f'{name}: decisions_for skips the decisions inside a '
                                                           f'resolution silently (it reports none of them)')
                out, skipped = result
                self.assertEqual([s for s, _ in out[0]], states[:1], f'{name}: the settled decision is sent')
                self.assertEqual(out[1], [])
                want = [{'seat': 0, 'move': i, 'turn': states[i].turn, 'reason': reason}
                        for i, reason in enumerate(scenario[5], 1)]
                self.assertEqual(skipped, want, f'{name}: every decision inside a resolution is reported, with what '
                                                f'it is in the middle of')

    def test_decisions_beyond_the_cap_are_reported(self):
        """--decisions caps the decisions sent per seat; the ones it leaves out are reported too. Three Gossiping
        Geese quest one after another: three main-phase decisions, one sent."""
        from planner import loader_check
        E = engine()
        geese = next(cid for cid, c in E.cards.items() if c['label'] == FILLER)
        s = E.scenario(hands=[[], []], boards=[[geese] * 3, [geese]], ink=(9, 9), decks=[[geese] * 10, [geese] * 10])
        states = [s]
        for _ in range(2):
            s = E.step(s, next(a for a in E.legal_actions(s) if a['kind'] == 'quest'))
            states.append(s)
        t, replayed = recorded(states)
        with mock.patch('planner.guest_judge.replay', return_value=replayed):
            result = loader_check.decisions_for(E, t, max_per_seat=1)
        self.assertTrue(isinstance(result, tuple), 'decisions_for drops the decisions beyond the cap silently')
        out, skipped = result
        self.assertEqual(len(out[0]), 1)
        sent = [i for i, s in enumerate(states) if any(s is x for x, _ in out[0])]
        self.assertEqual([r['move'] for r in skipped], sorted(set(range(3)) - set(sent)))
        self.assertEqual({r['reason'] for r in skipped}, {loader_check.CAPPED})


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--write-fixture':
        write_fixture(sys.argv[2])
    else:
        unittest.main()
