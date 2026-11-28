"""Matches between one of our pilots and an outside program (a "guest"), our engine refereeing.

The guest is any executable that speaks the JSON-lines protocol in planner/GUEST_PROTOCOL.md
on its standard input and output. Its code is never read or imported: it is a black box that
receives what a player at the table may see, plus a numbered list of legal moves, and answers
with a number. Our engine deals, enforces the rules and decides every game.

Evaluation only (AGENTS.md, "Guest matches"): these games never train anything and never
choose a pilot, weight, deck or schedule.

  python3 -B -m planner.guest_match --guest "python3 -B planner/guest_random.py" --home random \\
      --max-pairs 2 --seeds 1 --out planner/runs/guest-smoke
  python3 -B -m planner.guest_match --guest /path/to/their-adapter --home v4 --seeds 6 --workers 8 \\
      --out planner/runs/guest-match-1

Each deck pairing is played with both deck assignments and both starting players, from the
held-out seed range used by planner/bench.py, so `--seeds 6` on the 8 evaluation decks gives
the same 672 deals as the earlier held-out benches (mulligans aside). Only the guest
mulligans: our pilots always keep their opening hand.
"""
import argparse
import json
import multiprocessing as mp
import multiprocessing.util
import os
import queue
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

from planner import ROOT
from experiment_core import GameRunner, BudgetExceeded, _sanitize, acting_seat, public_observation
from planner.bench import EVAL_SEED_BASE, pairing_ci
from planner.match import engine_and_cards, make_pilot
from planner.pilot import TurnPlannerPilot
from planner import table_moves as tm

sys.path.insert(0, str(ROOT / 'mobile'))
from server import Table, title  # noqa: E402  (the play page's move labels)
from presentation import action_view  # noqa: E402

PROTOCOL = 'lorcana-guest/1'
TUNED = ROOT / 'planner/runs/tune-20261116-c/champion.json'
HOME = {
    'v4': {'kind': 'planner_value', 'model': str(ROOT / 'planner/runs/night-20261117/v4/model.npz')},
    'fixed': {'kind': 'planner2', 'weights': 'TUNED'},
    'random': {'kind': 'random'},
}
# --sandbox: macOS sandbox for a program whose code we do not read. No network at all, no file
# writes outside its own scratch folder, no starting other programs, no opening apps or URLs.
SANDBOX = '''(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* (literal "/dev/null") (literal "/dev/dtracehelper") (subpath "{tmp}"))
(deny process-exec*)
(allow process-exec* (literal "{exe}") (subpath "{folder}"))
(deny mach-lookup (global-name "com.apple.coreservices.launchservicesd") (global-name "com.apple.coreservices.appleevents"))
'''
RESTRICTION_KEYS = ('quest', 'challenge', 'be_challenged', 'ready', 'move', 'sing')
CHOICE_FIELDS = ('kind', 'player', 'owner', 'source', 'count', 'amount', 'maximum', 'minimum', 'required',
                 'chosen', 'selected', 'visible_cards', 'indices', 'targets', 'offset', 'ordered', 'number',
                 'limit', 'total', 'damage', 'move', 'destination', 'zone', 'zone_owner', 'names',
                 'remaining_count')


class GuestError(RuntimeError):
    """The guest broke the protocol, timed out or exited."""


# --- talking to the guest --------------------------------------------------------------------

class Guest:
    """One guest process. Every message we send gets exactly one reply line."""

    def __init__(self, command, timeout, stderr_path=None, transcript=None, env=None):
        self.command, self.timeout = command, timeout
        self.stderr = open(stderr_path, 'a') if stderr_path else subprocess.DEVNULL
        self.proc = subprocess.Popen(shlex.split(command) if isinstance(command, str) else command,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.stderr,
                                     text=True, encoding='utf-8', bufsize=1, env=env)
        self.lines = queue.Queue()
        self.transcript = open(transcript, 'a') if transcript else None
        threading.Thread(target=self._read, daemon=True).start()
        hello = self.ask({'type': 'hello', 'protocol': PROTOCOL, 'referee': 'lorcana-lab',
                          'decision_timeout_seconds': timeout}, ('hello',))[0]
        if hello.get('protocol') != PROTOCOL:
            raise GuestError(f"guest speaks {hello.get('protocol')!r}, not {PROTOCOL!r}")
        self.name = str(hello.get('name', 'guest'))[:80]
        self.version = str(hello.get('version', ''))[:80]

    def _read(self):
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def _log(self, direction, message):
        if self.transcript:
            self.transcript.write(json.dumps({'dir': direction, 't': round(time.time(), 3), 'message': message},
                                             ensure_ascii=False) + '\n')
            self.transcript.flush()

    def ask(self, message, expect, timeout=None):
        """Send one message; return (reply, seconds). The reply's type must be in `expect`."""
        if self.proc.poll() is not None:
            raise GuestError(f'guest exited with code {self.proc.returncode}')
        self._log('to_guest', message)
        t0 = time.perf_counter()
        try:
            self.proc.stdin.write(json.dumps(message, ensure_ascii=True, separators=(',', ':')) + '\n')
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise GuestError(f'cannot write to guest: {exc}') from None
        limit = self.timeout if timeout is None else timeout
        while True:
            left = limit - (time.perf_counter() - t0)
            try:
                line = self.lines.get(timeout=max(left, 0.001))
            except queue.Empty:
                raise GuestError(f"no reply to {message['type']} within {limit:g} s") from None
            if line is None:
                raise GuestError('guest closed its output')
            if line.strip():
                break
        seconds = time.perf_counter() - t0
        try:
            reply = json.loads(line)
        except ValueError:
            raise GuestError('reply is not JSON: ' + line.strip()[:200]) from None
        self._log('from_guest', reply)
        if not isinstance(reply, dict) or reply.get('type') not in expect:
            raise GuestError(f"expected {'/'.join(expect)} after {message['type']}, got: {str(reply)[:300]}")
        return reply, seconds

    def alive(self):
        return self.proc.poll() is None

    def close(self):
        try:
            if self.alive():
                self.ask({'type': 'bye'}, ('bye',), timeout=5)
        except GuestError:
            pass
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        for f in (self.transcript, self.stderr):
            if f not in (None, subprocess.DEVNULL):
                f.close()


# --- what the guest sees -----------------------------------------------------------------------

def named(E, value):
    """Every engine card id becomes the card's full name ("Elsa - Snow Queen")."""
    if isinstance(value, str):
        return E.cards[value]['label'] if value in E.cards else value
    if isinstance(value, list):
        return [named(E, v) for v in value]
    if isinstance(value, dict):
        return {k: named(E, v) for k, v in value.items()}
    return value


def card_definition(E, cid):
    c = E.cards[cid]
    return {'name': c['label'], 'type': c['type'], 'cost': c.get('cost'), 'inkable': c.get('inkable'),
            'colors': c.get('colors') or [], 'strength': c.get('strength'), 'willpower': c.get('willpower'),
            'lore': c.get('lore'), 'move_cost': c.get('move_cost'), 'song': bool(c.get('song')),
            'keywords': c.get('keywords') or {}, 'classifications': c.get('classifications') or [],
            'text': c.get('source_text') or '',
            'printings': [p['source_identifier'] for p in c.get('printing_aliases') or [] if p.get('source_identifier')]}


def deck_list(E, deck):
    counts = Counter(E.cards[c]['label'] for c in deck)
    return [{'name': n, 'count': k} for n, k in sorted(counts.items())]


class _ObsCache:
    """The engine, with observation() remembered per state and seat while labelling one decision."""

    def __init__(self, engine):
        self._engine, self._memo = engine, {}

    def observation(self, s, seat):
        key = (id(s), seat)
        if key not in self._memo:
            self._memo[key] = (s, self._engine.observation(s, seat))   # keep s alive so id() stays unique
        return self._memo[key][1]

    def __getattr__(self, name):
        return getattr(self._engine, name)


def _queued(entry):
    effect = entry.get('effect') or {}
    return {'card': entry.get('card'), 'controller': entry.get('controller'), 'source': entry.get('source'),
            'text': (effect.get('source_text') or '') if isinstance(effect, dict) else ''}


def _until(row):
    if row.get('expires_phase') == 'source':
        return {'while_in_play': row.get('source_uid')}
    return {'turn': row.get('expires_turn'), 'phase': row.get('expires_phase')}


def _nested(value):
    """The operation lists inside one field of an operation: blocks, branches, alternatives."""
    if isinstance(value, list):
        if value and all(isinstance(v, dict) and 'op' in v for v in value):
            yield value
        else:
            for v in value:
                yield from _nested(v)
    elif isinstance(value, dict):
        if 'op' in value:
            yield [value]
        else:
            for v in value.values():
                yield from _nested(v)


def _program_ops(ops):
    """Every operation of a compiled program, each followed by the operations nested in it. An ability
    an operation creates (`spawn_trigger`'s `effect`, an `apply`'s `effects`) is another ability, not
    part of this one."""
    for op in ops or []:
        if not isinstance(op, dict):
            continue
        yield op
        for key, value in op.items():
            if key not in ('effect', 'effects'):
                for inner in _nested(value):
                    yield from _program_ops(inner)


_SOURCE_ABILITIES = {}


def _source_ability(E, kind, accepts, key, prefer=()):
    """The ability whose effect made a timed row or a floating ability, as {"card": name, "index": i}:
    `index` is the ability's position in the card's compiled program (as `used_this_turn` gives it).
    It is the first ability, the cards in `prefer` first, whose program holds an operation `kind` that
    `accepts`; None when no card's does. A loader rebuilds the row from that ability's operation. `key`
    (the row's identifying content) caches the answer: the catalog doesn't change during a game."""
    cached = _SOURCE_ABILITIES.get((kind, key))
    if cached is not None and cached[0] is E.cards:
        return cached[1]
    found = None
    order = [str(c) for c in prefer if c is not None and str(c) in E.cards] + sorted(E.cards)
    for cid in order:
        card = E.cards[cid]
        for index, effect in enumerate(card.get('effects') or []):
            if isinstance(effect, dict) and any(op.get('op') == kind and accepts(op)
                                                for op in _program_ops(effect.get('operations'))):
                found = {'card': card['label'], 'index': index}
                break
        if found:
            break
    _SOURCE_ABILITIES[(kind, key)] = (E.cards, found)
    return found


def _key(value):
    return json.dumps(value, sort_keys=True, default=str)


def _granting_ability(E, r):
    """The ability that gave a timed row's triggered abilities (durations.py `add_timed` with `effects`:
    Mulan - Martial Arts Master's WAY OF THE HERO, Hero Work): its `apply` holds those `effects`."""
    effects = r.get('effects')
    return _source_ability(E, 'apply', lambda op: op.get('effects') == effects, _key(effects))


def _spawned(program):
    """A floating ability's program as its `spawn_trigger` wrote it, before floating.py `spawn_trigger`
    tied it to a character (`fixed_uid` for "this character") or to the chosen one (`ref_uid`)."""
    program = deepcopy(program or {})
    listen = program.get('listen')
    if isinstance(listen, dict):
        listen.pop('fixed_uid', None)
        listen.pop('self', None)
    for op in _program_ops(program.get('operations')):
        if 'ref_uid' in op:
            op.pop('ref_uid')
            op['ref'] = 'last_target'
    return _key(program)


def _floating(E, s):
    """Floating triggered abilities (rule 6.2.7.1; floating.py `spawn_trigger`): they exist outside the
    bag until their duration ends ("Whenever they challenge another character this turn": Medallion
    Weights). `source_ability` names the ability that created each, `source` the card it came from while
    that card is in play, `bound` the character it is tied to ("they", "that character"), `once` whether
    it ends after triggering once ("The next time …"), `until` when it ends (None: when it triggers)."""
    out = []
    for r in s.floating:
        effect = r.get('effect') or {}
        bound = (effect.get('listen') or {}).get('fixed_uid')
        source = r.get('source')
        if source is not None:
            source = E.resolve_uid(s, source)
            if E.find(s, source)[1] is None:
                source = None
        once = bool(r.get('once'))
        shape = _spawned(effect)
        ability = _source_ability(E, 'spawn_trigger',
                                  lambda op: bool(op.get('once')) == once and _spawned(op.get('effect')) == shape,
                                  _key([shape, once]), prefer=[r.get('card')])
        out.append({'controller': r.get('owner'), 'source': source, 'source_ability': ability,
                    'bound': E.resolve_uid(s, bound) if bound is not None else None, 'once': once,
                    'until': _until(r) if r.get('expires_phase') else None})
    return out


def _lasting(E, s, perm):
    """Timed effects on one card in play (all public: they come from abilities everyone saw),
    including ones that start on a later turn, such as "can't challenge during their next turn"."""
    active = {id(r) for r in E.timed_for(s, perm)}
    out = []
    for r in s.timed:
        if r.get('payment_modifier') or r.get('target') is None or E.resolve_uid(s, r['target']) != perm.uid:
            continue
        row = {'changes': dict(r.get('changes') or {}), 'keywords': dict(r.get('keywords') or {}),
               'restrictions': sorted(k for k, v in (r.get('restrictions') or {}).items() if v),
               'permissions': sorted(k for k, v in (r.get('permissions') or {}).items() if v),
               'abilities': [e.get('source_text', '') for e in r.get('effects') or [] if isinstance(e, dict)],
               'applied_by': r.get('owner'), 'active_now': id(r) in active,
               'from_turn': r.get('active_turn'), 'until': _until(r)}
        # Added Nov 17 (night), additive: what else the row carries (durations.py `add_timed`,
        # damage_rules.py `damage_barrier`).
        if r.get('active_phase'):
            row['from_phase'] = r['active_phase']
        if r.get('classifications'):
            row['classifications'] = list(r['classifications'])
        if r.get('singing_bonus'):
            row['singing_bonus'] = r['singing_bonus']
        if r.get('damage_replacement'):
            row['damage_barrier'] = True
        # Added Nov 18, additive: the ability that gave the card triggered abilities (`abilities`), so
        # a loader can rebuild them from it (rule 6.1.13.4): compiled granted abilities have no text.
        if r.get('effects'):
            row['source_ability'] = _granting_ability(E, r)
        out.append(row)
    return out


def _used(E, s, perm):
    """What this card has used this turn that is limited per turn (engine.py `resolved_counts`, which
    `_finish_end` empties): an ability with a limit such as "once during your turn", a limited discount,
    a limited move discount, the first-damage prevention. `index` is the ability's position in the card's
    compiled program (abilities, or statics for the other kinds); `text` names it for any other reader."""
    out = []
    effects = E.cards[perm.card].get('effects') or []
    statics = E.cards[perm.card].get('statics') or []
    instance = str(getattr(perm.card, 'instance', ''))
    for key, uses in sorted(s.resolved_counts.items()):
        parts = str(key).split(':')
        if not uses or len(parts) < 3:
            continue
        if parts[0] in ('payment', 'move', 'prevent_damage'):
            if not parts[1].isdigit() or E.resolve_uid(s, int(parts[1])) != perm.uid or parts[2] != instance:
                continue
            if len(parts) < 4 or not parts[3].isdigit():
                continue
            if parts[0] == 'prevent_damage' and parts[4:5] != [str(s.turn)]:
                continue
            index = int(parts[3])
            rule = statics[index] if index < len(statics) else {}
            out.append({'kind': {'payment': 'payment', 'move': 'move_discount',
                                 'prevent_damage': 'damage_prevention'}[parts[0]],
                        'index': index, 'uses': uses, 'text': rule.get('ability_name') or ''})
            continue
        if not parts[0].isdigit() or E.resolve_uid(s, int(parts[0])) != perm.uid:
            continue
        ontology = ':'.join(parts[2:])
        index = next((i for i, e in enumerate(effects)
                      if e.get('ontology_effect', f'native:{i}') == ontology and parts[1] == instance), None)
        if index is not None:
            out.append({'kind': 'ability', 'index': index, 'uses': uses,
                        'text': effects[index].get('source_text') or ''})
            continue
        granted = next((e for e in E.abilities(s, perm) if e.get('ontology_effect') == ontology), None)
        if granted is not None:                    # an ability another card or an effect gives it
            out.append({'kind': 'ability', 'index': None, 'uses': uses, 'text': granted.get('source_text') or ''})
    return out


def _turn_history(E, s, seat):
    """This turn's events (engine.py `s.history`, which `_finish_end` empties), as `seat` may know them:
    the same names and fields as `moves[].events`, and a card that left a hidden zone of the other player
    stays unnamed. Conditions such as "if you got an ink drop this turn" (Baloo - Delivery Pilot) or "each
    turn, only one character can challenge" (Prince Charming - Protector of the Realm) read these.
    `by_owner` is who did it when the engine records that apart from the event's player: a `healed`
    event belongs to the healed character's player and `by_owner` is the player who removed the
    damage ("if you removed 1 or more damage from one of your characters this turn": Isabela Madrigal -
    Such a Lovely Voice)."""
    out = []
    for r in s.history:
        if r.get('turn') not in (None, s.turn):
            continue
        ev = {'event': r['event'], 'player': r.get('player')}
        if r.get('by_owner') is not None:
            ev['by_owner'] = r['by_owner']
        if r.get('uid') is not None:
            ev['uid'] = E.resolve_uid(s, r['uid'])
        if r.get('card') is not None:
            hidden_zone = r.get('uid') is None and r['event'] not in tm.PUBLIC_ZONE_EVENTS
            if not hidden_zone or r.get('player') == seat:
                ev['card'] = str(r['card'])
        out.append(ev)
    return out


PLAYER_EFFECT_KINDS = ('payment_modifier', 'play_forbidden', 'play_permission', 'ink_allowance', 'next_entry',
                       'ready_cap')


def _filter_cards(E, s, rule, minimum_cost=0):
    """The cards of both decklists (public in these matches) a player effect's filter takes, as names."""
    return sorted({E.cards[str(c)]['label'] for c in s.initial_counts if str(c) in E.cards
                   and E.card_matches(c, rule or {}) and (E.cards[str(c)].get('cost') or 0) >= minimum_cost})


def _player_effects(E, s):
    """Timed effects on a player rather than a card (applied_rules.py, cost_patterns.py, ink_rules.py,
    play_rules.py, resolution.py): a discount on the next card played, "can't play actions until …",
    a permission to play from the discard this turn, an extra ink this turn, a next-entry modifier,
    a cap on how many characters ready. Global restrictions stay in `global_effects`."""
    out = []
    for r in s.timed:
        if r.get('target') is not None:
            continue
        kind = next((k for k in PLAYER_EFFECT_KINDS if r.get(k)), None)
        if kind is None:
            continue
        row = {'kind': kind, 'player': r.get('player', r.get('owner')), 'applied_by': r.get('owner'),
               'until': _until(r)}
        if kind == 'payment_modifier':
            row.update(amount=r.get('amount', 0), filter=r.get('filter') or {}, shift_only=bool(r.get('shift_only')),
                       cards=_filter_cards(E, s, r.get('filter')))
        elif kind == 'play_forbidden':               # binds every player other than `applied_by`
            row.update(filter=r.get('filter') or {}, minimum_cost=r.get('minimum_cost', 0),
                       cards=_filter_cards(E, s, r.get('filter'), r.get('minimum_cost', 0)))
        elif kind == 'play_permission':
            row.update(zone=r.get('zone'), filter=r.get('filter') or {}, forced_exerted=bool(r.get('forced_exerted')),
                       name_lock=bool(r.get('name_lock')), used_names=list(r.get('used_names') or []),
                       source=r.get('source'))
            # Added Nov 18, additive: the ability that gave the permission (Remember Me, The Black
            # Cauldron's RISE AND JOIN ME!), so a loader can make it as that ability does.
            source = E.find(s, r['source'])[1] if r.get('source') is not None else None
            shape = [r.get('zone'), r.get('filter') or {}, bool(r.get('forced_exerted')), bool(r.get('name_lock'))]
            row['source_ability'] = _source_ability(
                E, 'playrule_permission',
                lambda op: [op.get('zone'), op.get('filter') or {}, bool(op.get('forced_exerted')),
                            bool(op.get('name_lock'))] == shape,
                _key(shape), prefer=[source.card if source is not None else None])
        elif kind == 'ink_allowance':
            row.update(additional=r.get('additional', 0))
        elif kind == 'next_entry':
            row.update(filter=r.get('filter') or {}, exerted=bool(r.get('exerted')),
                       keywords=dict(r.get('entry_keywords') or {}), grant_duration=r.get('grant_duration'))
            # Added Nov 18, additive: the ability that made the row (Powhatan's Staff's STEP FORWARD).
            shape = [r.get('filter') or {}, bool(r.get('exerted')), r.get('entry_keywords') or {}, r.get('grant_duration')]
            row['source_ability'] = _source_ability(
                E, 'next_entry_modifier',
                lambda op: [op.get('filter') or {}, bool(op.get('exerted')), op.get('keywords') or {},
                            op.get('grant_duration')] == shape,
                _key(shape))
        elif kind == 'ready_cap':
            row.update(maximum=r.get('maximum'))
        out.append(row)
    return out


def state_view(E, s, seat, first_player):
    """The table as `seat` sees it. Built on experiment_core.public_observation, which hides the
    opponent's hand, both decks' order and face-down cards."""
    obs = public_observation(E, s, seat)
    players = []
    for i, p in enumerate(obs['players']):
        board = []
        for b in p.get('board', []):
            stats = b.get('current_stats') or {}
            entry = {'uid': b['uid'], 'card': b['card'], 'type': E.cards.get(str(b['card']), {}).get('type'),
                     'ready': b.get('ready'), 'dry': b.get('dry'), 'damage': b.get('damage', 0),
                     'strength': stats.get('strength'), 'willpower': stats.get('willpower'),
                     'lore': stats.get('lore'), 'keywords': b.get('current_keywords') or {},
                     'location': b.get('location'), 'under': b.get('under', []),
                     'no_quest': bool(b.get('no_quest')), 'no_challenge': bool(b.get('no_challenge')),
                     'boosted': bool(b.get('boosted')), 'played_shift': bool(b.get('played_shift')),
                     'modifiers': b.get('modifiers') or {}, 'granted': b.get('granted') or {}}
            # Added Nov 17: what the referee's rules forbid this card right now (card text and timed
            # effects alike), and every timed effect on it, including those that start later.
            _, perm = E.find(s, b['uid'])
            if perm is not None:
                entry['restricted'] = [k for k in RESTRICTION_KEYS if E.restricted(s, perm, k)]
                entry['lasting_effects'] = _lasting(E, s, perm)
                # Added Nov 17 (night), additive: turn state a position needs to play on exactly.
                entry['used_this_turn'] = _used(E, s, perm)
                entry['played_with_drop'] = bool(perm.played_with_drop)
            board.append(entry)
        players.append({'seat': i, 'lore': p.get('lore', 0), 'ink': p.get('ink_size', 0),
                        'ready_ink': p.get('ready_ink', 0), 'ink_drops': p.get('ink_drops', 0),
                        'inked_this_turn': p.get('inked_count', 0), 'hand_size': p.get('hand_size', 0),
                        'hand': p.get('hand') if i == seat else None, 'deck_size': p.get('deck_size', 0),
                        'public_deck_top': p.get('public_deck_top'), 'discard': p.get('discard') or [],
                        'board': board})
    choice = None
    if obs.get('selection'):
        choice = {k: v for k, v in obs['selection'].items() if k in CHOICE_FIELDS}
        source_card = (obs.get('decision_context') or {}).get('source_card')
        if source_card:
            choice['source_card'] = source_card
    view = {'turn': obs.get('turn'), 'active': obs.get('active'), 'first_player': first_player, 'you': seat,
            'players': players, 'bag': [_queued(e) for e in obs.get('bag') or []],
            'pending': [_queued(e) for e in obs.get('pending') or []], 'choice': choice,
            'singing': obs.get('singing'),
            'global_effects': [{'restriction': r['global_restriction'], 'applied_by': r.get('owner'),
                                'until': _until(r)} for r in s.timed if r.get('global_restriction')],
            # Added Nov 17 (night), additive: this turn's events and the timed effects on players.
            'turn_history': _turn_history(E, s, seat),
            'player_effects': _player_effects(E, s),
            # Added Nov 18, additive: the floating triggered abilities (rule 6.2.7.1).
            'floating': _floating(E, s)}
    return named(E, view)


def prompt_for(s):
    """The same one-line context the play page shows above its buttons."""
    if s.selection:
        text = 'Make a choice to finish resolving this effect.'
    elif s.pending or s.bag:
        text = 'Resolve the next card or triggered ability.'
    else:
        text = 'Your move.'
    who = acting_seat(s)
    context = s.pending[0] if s.pending else next((r for r in s.bag if r['controller'] == who), None)
    if context:
        text += ' ' + ((context.get('effect') or {}).get('source_text') or '')[:500]
    return text.strip()


def action_list(E, s, actions, seat):
    cached = _ObsCache(E)
    proxy = SimpleNamespace(engine=cached, state=s)
    obs = cached.observation(s, seat)
    out = []
    for i, a in enumerate(actions):
        v = action_view(a, i, Table.label(proxy, a, seat), obs)
        v.pop('family', None)
        card = tm.hand_card(s, a, seat)
        if card:
            v['card'] = card
        payment = Table.payment_view(proxy, a, obs)      # added Nov 17: the real cost, after every discount
        if payment is not None:
            v['payment'] = payment
        out.append(v)
    return named(E, out)


def observer_events(rows, observer):
    """table_moves.public_events, for any observer: a card leaving a hidden zone of the other
    player (a draw, an ability ink, a look) stays unnamed."""
    out = []
    for r in rows:
        kind = r.get('event')
        if kind not in tm.EVENT_KINDS:
            continue
        ev = {k: r[k] for k in tm.KEEP_FIELDS if r.get(k) is not None}
        if 'card' in ev:
            ev['card'] = str(ev['card'])
            hidden_zone = r.get('uid') is None and kind not in tm.PUBLIC_ZONE_EVENTS
            if hidden_zone and r.get('player') != observer:
                del ev['card']
        out.append(ev)
    return out


def public_move(E, before, after, action, seat, observer, n):
    """One move as `observer` may know it. The other player's private choices keep only their kind."""
    kind = action['kind']
    if seat == observer or kind == 'ink' or kind in tm.PUBLIC_LABEL_KINDS:
        text = Table.label(SimpleNamespace(engine=_ObsCache(E), state=before), action, seat)
    else:
        text = title(kind)
    revealed = []
    if after.public_events[:len(before.public_events)] == before.public_events:
        revealed = _sanitize(after.public_events[len(before.public_events):])
    move = {'n': n, 'turn': before.turn, 'seat': seat, 'kind': kind, 'text': text,
            'card': tm.hand_card(before, action, seat),
            'events': observer_events(tm.new_history(before, after), observer),
            'public_events': revealed, 'lore': [p.lore for p in after.players]}
    return named(E, move)


# --- the referee ---------------------------------------------------------------------------------

class RefereeRunner(GameRunner):
    """GameRunner with the guest's mulligan applied at setup and a hook after every move."""

    def __init__(self, *args, mulligans=None, on_step=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_step = on_step
        if mulligans is not None and self._state is not None and not self._error and not self._stop:
            try:
                self._state = self._bounded('setup', lambda: self._engine.new_game(
                    self._decks, self._seed, self._starting_player, mulligans))
            except BudgetExceeded as exc:
                self._stop = exc.reason
            except Exception as exc:
                self._fail('setup_error', exc)

    def advance(self):
        before, count = self._state, len(self._actions)
        moved = super().advance()
        if moved and self.on_step and len(self._actions) > count:
            row = self._actions[-1]
            self.on_step(before, self._state, row['action'], row['seat'])
        return moved


class GuestPilot:
    """Seat the guest at the table: each decision becomes one `decide` message."""

    def __init__(self, guest, E, seat, game_id, first_player):
        self.guest, self.E, self.seat, self.game_id, self.first = guest, E, seat, game_id, first_player
        self.moves, self.n_moves, self.decision = [], 0, 0
        self.seconds, self.max_seconds, self.disagreements = 0.0, 0.0, []
        self.runner = None

    def attach(self, runner):
        self.runner = runner
        return self

    def record(self, before, after, action, seat):
        self.n_moves += 1
        self.moves.append(public_move(self.E, before, after, action, seat, self.seat, self.n_moves))

    def choose(self, view):
        s = self.runner._state
        actions = self.E.legal_actions(s)
        if _sanitize(actions) != view['legal_actions']:
            raise RuntimeError('referee bug: legal actions changed between the runner and the guest view')
        self.decision += 1
        listed = action_list(self.E, s, actions, self.seat)
        message = {'type': 'decide', 'game': self.game_id, 'decision': self.decision, 'you': self.seat,
                   'turn': s.turn, 'prompt': prompt_for(s), 'moves': self.moves,
                   'state': state_view(self.E, s, self.seat, self.first), 'actions': listed}
        self.moves = []
        reply, seconds = self.guest.ask(message, ('choose',))
        self.seconds += seconds
        self.max_seconds = max(self.max_seconds, seconds)
        if reply.get('decision') != self.decision:
            raise GuestError(f"answered decision {reply.get('decision')!r}, expected {self.decision}")
        index = reply.get('action')
        if type(index) is not int or not 0 <= index < len(actions):
            raise GuestError(f'action {index!r} is not an id from the list of {len(actions)}')
        if reply.get('disagreement'):
            self.disagreements.append({'decision': self.decision, 'turn': s.turn, 'chosen': listed[index]['label'],
                                       'note': json.dumps(reply['disagreement'], ensure_ascii=False)[:600]})
        return index


def sandboxed(command, out):
    """The guest command wrapped in sandbox-exec, plus an environment whose TMPDIR it may write."""
    parts = shlex.split(command) if isinstance(command, str) else list(command)
    exe = Path(shutil.which(parts[0]) or parts[0]).resolve()
    if not exe.is_file():
        raise SystemExit(f'--sandbox: cannot find the guest program {parts[0]!r}')
    tmp = (Path(out) / 'guest-tmp').resolve()
    tmp.mkdir(parents=True, exist_ok=True)
    for path in (exe, tmp):
        if '"' in str(path) or '\\' in str(path):
            raise SystemExit(f'--sandbox: unsupported character in path {path}')
    profile = (Path(out) / 'guest-sandbox.sb').resolve()
    profile.write_text(SANDBOX.format(exe=exe, folder=exe.parent, tmp=tmp))
    return ['sandbox-exec', '-f', str(profile), str(exe), *parts[1:]], dict(os.environ, TMPDIR=str(tmp))


def home_spec(name):
    if name in HOME:
        spec = dict(HOME[name])
        if spec.get('weights') == 'TUNED':
            spec['weights'] = json.loads(TUNED.read_text())
        return spec
    return json.loads(name)


def play_one(guest, job, home, timeout):
    """One game. Returns a result row; raises nothing for guest failures."""
    E, cards = engine_and_cards()
    gid, decks, gseat, start, seed = job['game'], job['decks'], job['guest_seat'], job['start'], job['seed']
    row = {k: job[k] for k in ('game', 'pair', 'guest_deck', 'home_deck', 'guest_seat', 'start', 'seed')}
    row.update(status=None, winner=None, guest_won=None, turns=0, actions=0, guest_decisions=0,
               guest_seconds=0.0, guest_max_seconds=0.0, game_seconds=0.0, put_back=0, disagreements=[], error=None)
    t0 = time.perf_counter()
    try:
        reply, _ = guest.ask({'type': 'game_start', 'game': gid, 'you': gseat, 'first_player': start,
                              'decks': [deck_list(E, d) for d in decks],
                              'cards': {E.cards[c]['label']: card_definition(E, c)
                                        for c in sorted(set(decks[0]) | set(decks[1]))}},
                             ('ready', 'unsupported'))
        if reply['type'] == 'unsupported':
            row.update(status='skipped', error={'unknown_cards': reply.get('unknown_cards', [])[:60],
                                                'message': str(reply.get('message', ''))[:300]})
            return row
        opening = E.new_game(decks, seed, start)
        hand = [E.cards[str(c)]['label'] for c in opening.players[gseat].hand]
        reply, _ = guest.ask({'type': 'mulligan', 'game': gid, 'you': gseat, 'first_player': start, 'hand': hand},
                             ('mulligan',))
        put_back = reply.get('put_back', [])
        if (not isinstance(put_back, list) or any(type(i) is not int or not 0 <= i < len(hand) for i in put_back)
                or len(set(put_back)) != len(put_back)):
            raise GuestError(f'put_back must be distinct hand positions 0-{len(hand) - 1}, got {put_back!r}')
        row['put_back'] = len(put_back)
        mulligans = [[], []]
        mulligans[gseat] = sorted(put_back)
        pilot = GuestPilot(guest, E, gseat, gid, start)
        mine = make_pilot(home, E, cards, decks[1 - gseat], seed * 10 + (1 - gseat))
        pilots = [pilot, mine] if gseat == 0 else [mine, pilot]
        runner = RefereeRunner(E, decks, pilots, seed, starting_player=start, max_actions=3000, max_turns=240,
                               max_wall_seconds=4 * 3600, max_cpu_seconds=3600,
                               decision_wall_seconds=timeout + 60, mulligans=mulligans, on_step=pilot.record)
        pilot.attach(runner)
        if isinstance(mine, TurnPlannerPilot):
            mine.attach(runner)
        r = runner.run()
        # Enough to replay the game exactly: deal (seed, start, mulligans) plus every move as (seat, list index).
        row['_trace'] = {'decks': decks, 'mulligans': mulligans, 'replay_sha256': r['replay_sha256'],
                         'moves': [[m['seat'], m['index']] for m in r['action_trace']]}
        row.update(status=r['status'], winner=r['winner'], turns=r['turns'], actions=r['actions'],
                   guest_decisions=pilot.decision, guest_seconds=round(pilot.seconds, 3),
                   guest_max_seconds=round(pilot.max_seconds, 3), disagreements=pilot.disagreements)
        if r['status'] == 'completed':
            row['guest_won'] = int(r['winner'] == gseat)
        if r['error']:
            guest_fault = r['error'].get('seat') == gseat and r['error']['code'].startswith('pilot')
            row['status'] = 'guest_error' if guest_fault else 'referee_error'
            row['error'] = r['error']
        elif r['status'] == 'unresolved':
            row['error'] = {'stop_reason': r['budget']['stop_reason']}
        final = state_view(E, runner._state, gseat, start)
        guest.ask({'type': 'game_over', 'game': gid, 'you': gseat, 'status': row['status'], 'winner': r['winner'],
                   'turns': r['turns'], 'moves': pilot.moves, 'state': final}, ('ok',))
    except GuestError as exc:
        if row['status'] in (None, 'completed', 'unresolved'):
            row['status'] = 'guest_error'
        row['error'] = row['error'] or {'message': str(exc)[:500]}
    finally:
        row['game_seconds'] = round(time.perf_counter() - t0, 2)
    return row


# --- the match -------------------------------------------------------------------------------------

def make_jobs(decks, seeds, seed_offset, max_pairs, skip=()):
    pairs = [(p, q) for p, q in combinations(range(len(decks)), 2) if p not in skip and q not in skip]
    if max_pairs:
        import random
        random.Random(7).shuffle(pairs)
        pairs = pairs[:max_pairs]
    jobs = []
    for p, q in pairs:
        for gi, hi in ((p, q), (q, p)):
            gseat = 0 if gi == p else 1
            for s in range(seeds):
                seed = EVAL_SEED_BASE + seed_offset + 1000 * p + 10 * q + s
                for first in ('guest', 'home'):
                    start = gseat if first == 'guest' else 1 - gseat
                    pair_decks = [None, None]
                    pair_decks[gseat], pair_decks[1 - gseat] = decks[gi], decks[hi]
                    jobs.append({'game': f'g{len(jobs) + 1:04d}', 'pair': [p, q], 'guest_deck': gi, 'home_deck': hi,
                                 'guest_seat': gseat, 'start': start, 'seed': seed, 'decks': pair_decks})
    return jobs


_WORKER = {}


def _worker_init(command, timeout, home, out, enable_fast, transcript, env=None):
    if enable_fast:
        from planner import fastsim
        fastsim.enable()
    _WORKER.update(command=command, timeout=timeout, home=home, out=out, transcript=transcript, guest=None,
                   restarts=0, env=env)
    mp.util.Finalize(None, _worker_close, exitpriority=10)


def _worker_close():
    if _WORKER.get('guest') is not None:
        _WORKER['guest'].close()
        _WORKER['guest'] = None


def _worker_game(job):
    w = _WORKER
    if w['guest'] is None or not w['guest'].alive():
        if w['guest'] is not None:
            w['guest'].close()
            w['restarts'] += 1
        try:
            w['guest'] = Guest(w['command'], w['timeout'], Path(w['out']) / f'guest-stderr-{mp.current_process().pid}.log',
                               w['transcript'], w.get('env'))
        except (GuestError, OSError) as exc:
            w['guest'] = None
            row = {k: job[k] for k in ('game', 'pair', 'guest_deck', 'home_deck', 'guest_seat', 'start', 'seed')}
            return row | {'status': 'guest_error', 'error': {'message': 'could not start guest: ' + str(exc)[:400]}}
    row = play_one(w['guest'], job, w['home'], w['timeout'])
    if row['status'] == 'guest_error':     # its state may be out of step with ours: start it fresh
        w['guest'].close()
        w['guest'] = None
    row['guest_name'] = getattr(w['guest'], 'name', None)
    return row


def summarize(rows):
    done = [r for r in rows if r['status'] == 'completed']
    wins = sum(r['guest_won'] for r in done)
    decisions = sum(r.get('guest_decisions', 0) for r in rows)
    return {'games_scheduled': len(rows), 'completed': len(done), 'guest_wins': wins, 'home_wins': len(done) - wins,
            'guest_win_rate': round(wins / len(done), 4) if done else None,
            'guest_win_rate_95': pairing_ci([{'i': r['pair'][0], 'j': r['pair'][1], 'win': r['guest_won']}
                                             for r in done]) if done else None,
            'by_status': dict(Counter(r['status'] for r in rows)),
            'mulligans': sum(1 for r in done if r.get('put_back')),
            'disagreements': sum(len(r.get('disagreements') or []) for r in rows),
            'guest_decisions': decisions,
            'guest_seconds_per_decision': round(sum(r.get('guest_seconds', 0) for r in rows) / decisions, 4)
            if decisions else None,
            'guest_slowest_decision_seconds': max((r.get('guest_max_seconds', 0) for r in rows), default=0),
            'seconds_per_game': round(sum(r.get('game_seconds', 0) for r in rows) / max(1, len(rows)), 2)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--guest', required=True, help='command that starts the guest program')
    ap.add_argument('--home', default='v4', help='our pilot: v4, fixed, random, or a JSON pilot spec')
    ap.add_argument('--decks', default=str(ROOT / 'planner/data/eval-decks-8.json'))
    ap.add_argument('--seeds', type=int, default=1)
    ap.add_argument('--seed-offset', type=int, default=0)
    ap.add_argument('--max-pairs', type=int, default=None, help='limit deck pairings (smoke tests)')
    ap.add_argument('--max-games', type=int, default=None, help='play only the first N scheduled games')
    ap.add_argument('--only', default='', help='comma list of game ids from the full schedule, e.g. g0013,g0020')
    ap.add_argument('--skip-decks', default='', help='comma list of deck indices to leave out of every pairing')
    ap.add_argument('--traces', action='store_true',
                    help='also write traces.jsonl: every move as (seat, list index), to replay games (planner.guest_judge)')
    ap.add_argument('--timeout', type=float, default=30.0, help='seconds the guest may take per message')
    ap.add_argument('--workers', type=int, default=1, help='games at once; each worker runs its own guest')
    ap.add_argument('--max-guest-errors', type=int, default=10, help='stop the match after this many')
    ap.add_argument('--transcript', action='store_true', help='log every message (one worker only)')
    ap.add_argument('--no-fast', action='store_true', help='skip planner.fastsim (it is used in every bench)')
    ap.add_argument('--sandbox', action='store_true',
                    help='run the guest under a macOS sandbox: no network, no writes outside its scratch folder')
    ap.add_argument('--no-keep-awake', action='store_true',
                    help='skip the idle-sleep assertion (caffeinate -i, tied to this process; the display may still sleep)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.transcript and a.workers != 1:
        ap.error('--transcript needs --workers 1')
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if not a.no_keep_awake and shutil.which('caffeinate'):
        # Nov 17: an unattended match slept for 50 minutes mid-run. Same rule as the overnight runs:
        # keep the system awake while this process lives, and let the display sleep.
        subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    raw = json.loads(Path(a.decks).read_text())
    decks = [d['deck'] if isinstance(d, dict) else d for d in raw]
    skip = {int(x) for x in a.skip_decks.split(',') if x.strip()}
    jobs = make_jobs(decks, a.seeds, a.seed_offset, a.max_pairs, skip)[:a.max_games]
    if a.only:
        wanted = {g.strip() for g in a.only.split(',') if g.strip()}
        jobs = [j for j in jobs if j['game'] in wanted]
    home = home_spec(a.home)
    command, env = sandboxed(a.guest, out) if a.sandbox else (a.guest, None)
    config = {'protocol': PROTOCOL, 'guest_command': a.guest, 'sandbox': a.sandbox, 'home': a.home,
              'home_spec': home, 'decks': a.decks,
              'seeds': a.seeds, 'seed_offset': a.seed_offset, 'seed_base': EVAL_SEED_BASE + a.seed_offset,
              'max_pairs': a.max_pairs, 'skip_decks': sorted(skip), 'timeout': a.timeout, 'workers': a.workers,
              'games': len(jobs),
              'fastsim': not a.no_fast, 'evaluation_only': True, 'started': time.strftime('%Y-%m-%dT%H:%M:%S')}
    (out / 'config.json').write_text(json.dumps(config, indent=1))
    transcript = str(out / 'transcript.jsonl') if a.transcript else None
    rows, errors = [], 0
    print(f'{len(jobs)} games: guest ({a.guest}) against {a.home}', flush=True)
    t0 = time.time()
    init = (command, a.timeout, home, str(out), not a.no_fast, transcript, env)
    traces = open(out / 'traces.jsonl', 'w') if a.traces else None
    with open(out / 'games.jsonl', 'w') as f:
        if a.workers == 1:
            _worker_init(*init)
            results = map(_worker_game, jobs)
            pool = None
        else:
            pool = mp.Pool(a.workers, initializer=_worker_init, initargs=init)
            results = pool.imap_unordered(_worker_game, jobs)
        try:
            for row in results:
                trace = row.pop('_trace', None)
                if traces is not None and trace is not None:
                    traces.write(json.dumps({'game': row['game'], **{k: row[k] for k in ('guest_seat', 'start', 'seed')},
                                             **trace}) + '\n')
                    traces.flush()
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                f.flush()
                errors += row['status'] == 'guest_error'
                if len(rows) % 10 == 0 or len(rows) == len(jobs):
                    s = summarize(rows)
                    print(f"{len(rows)}/{len(jobs)} games, guest won {s['guest_wins']}/{s['completed']}, "
                          f"{s['by_status']}, {(time.time() - t0) / 60:.1f} min", flush=True)
                if errors >= a.max_guest_errors:
                    print(f'stopping: {errors} guest errors', flush=True)
                    break
        finally:
            if pool is not None:
                pool.terminate()
                pool.join()
            else:
                _worker_close()
            if traces is not None:
                traces.close()
    summary = summarize(rows) | {'config': config, 'minutes': round((time.time() - t0) / 60, 1)}
    (out / 'summary.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != 'config'}, indent=1))


if __name__ == '__main__':
    main()
