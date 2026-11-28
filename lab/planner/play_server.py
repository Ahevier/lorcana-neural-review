"""Play the turn planner yourself, on this Mac.

A separate process on its own port (default 8770), listening on 127.0.0.1 only.
It reuses the phone app's server code by import; nothing in mobile/ is changed,
and the existing phone server, checkpoint server and tunnel are untouched.

Pages:
  /          the new table (planner/web/): tabletop and lab modes, animated moves
  /classic   the phone app's interface, with this server's opponents

Opponents:
  az_random       the pinned T7-same Rust AZ pilot, independent random deck, both lists public
  az_discovery    T7-same on a selected saved evolved deck; prior rankings used older pilots
  az_mirror       T7-same playing a copy of YOUR deck
  planner_mirror  the fixed planner playing a copy of YOUR deck (no deck edge either way)
  planner_random  the fixed planner on a random two-color deck
  learned_mirror  the planner with the learned board score (v4) playing a copy of YOUR deck
  learned_random  the same learned planner on a random two-color deck
  practice        the old practice bot on a random deck, for comparison

Every move is recorded (planner/table_moves.py) so the page can caption and
animate it. "Flag a move" saves the game up to that move to planner/runs/flags/
so the position can be replayed later. Human games are never used for training.

  python3 -B -m planner.play_server          # then open http://localhost:8770
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import time
from collections import Counter
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from planner import ROOT

sys.path.insert(0, str(ROOT / 'mobile'))
import server as mobile_server  # noqa: E402
from server import App, Table, COLORS, actor, title  # noqa: E402
from checkpoint_server import CheckpointApp, CheckpointHandler, CheckpointTable, MOBILE  # noqa: E402
from presentation import action_view  # noqa: E402
from cost_patterns import printed_names  # noqa: E402
from experiment_core import _public_decision_context  # noqa: E402
from search import choose_action  # noqa: E402

from planner import art, table_moves as tm  # noqa: E402
from planner.evaluation import weights_from_spec  # noqa: E402
from planner.pilot2 import FixedPlannerPilot  # noqa: E402
from planner.pilot3 import ValuePlannerPilot  # noqa: E402
from planner.az_play_pilot import AzPlayPilot, AZ_LABELS, discovery_choices, DISCOVERY_NOTE  # noqa: E402

LABELS = {**AZ_LABELS,
          'planner_mirror': 'Planner (mirror: your deck)', 'planner_random': 'Planner (random deck)',
          'learned_mirror': 'Learned planner (mirror: your deck)', 'learned_random': 'Learned planner (random deck)',
          'practice': 'Practice bot'}
SHORT = {'az_mirror': 'T7-same', 'az_random': 'T7-same', 'az_discovery': 'T7-same',
         'planner_mirror': 'Planner', 'planner_random': 'Planner', 'learned_mirror': 'Learned planner',
         'learned_random': 'Learned planner', 'practice': 'Practice bot'}
TUNED = ROOT / 'planner/runs/tune-20261116-c/champion.json'
# The planner with the learned board score (planner/pilot3.py). Since November 17 the score is v4,
# the champion of the overnight run (planner/runs/night-20261117/RESULTS.md). On 672 held-out games
# it beat the tuned planner 62.8%, the heuristic bot 73.7% and valuenet-1, this page's previous
# learned score, 65.5%. valuenet-1 had beaten the tuned planner 56.1% on the same deals.
LEARNED = ROOT / 'planner/runs/night-20261117/v4/model.npz'
LEARNED_GAMES = 30000         # self-play games in v4's training data (rounds 1-3 of that run)
RUNTIME = ROOT / 'planner/.runtime/play'
WEB = ROOT / 'planner/web'
FLAGS = ROOT / 'planner/runs/flags'
WEB_FILES = {'/table.js': ('table.js', 'text/javascript'), '/table.css': ('table.css', 'text/css')}
CARD_FIELDS = ['label', 'type', 'cost', 'strength', 'willpower', 'lore', 'source_text', 'colors', 'inkable',
               'classifications']

# --- labels and choice data (planner/web/table.js reads them; see the field notes in snapshot()) -------
# Turn actions. The card a turn action plays or inks comes from the acting seat's own hand and becomes
# public by that action. Every other label is written from the human's observation (seat 0) only, so
# the bot's private choices name 'a card' and never a card from its hand, deck or inkwell.
MAIN_KINDS = {'ink', 'play', 'shift', 'sing', 'begin_singing', 'quest', 'challenge', 'move', 'boost',
              'activate', 'end', 'shift_variant'}
KEEP = object()        # chosen_card(): "use presentation.action_view's choice_card"
HAND_PICKS = {'vm_discard_payment', 'vm_choice_discard', 'vm_zone_bottom', 'vm_put_under'}
ORDER_PICKS = {'vm_order', 'vm_zone_stack_order', 'vm_zone_mass_order'}
TURN_CARD_KINDS = {'ink', 'play', 'shift', 'sing', 'begin_singing', 'shift_variant', 'play_rule'}
CHOOSE_KINDS = {'vm_choose', 'vm_damage_choose', 'vm_applied_target', 'vm_zone_permanent',
                'vm_zone_return_character', 'vm_reveal_character', 'vm_choice_target', 'vm_linked_family'}
DONE_KINDS = {'vm_choose_finish', 'vm_damage_finish', 'vm_zone_finish', 'vm_move_finish', 'vm_linked_finish'}
PLAYER_KINDS = {'vm_zone_player', 'vm_reveal_player', 'vm_choice_player'}
AMOUNT_KINDS = {'resolve', 'resolve_action', 'vm_target', 'vm_heal_amount', 'vm_linked_heal'}
# Bot moves renamed after the fact from their own public events (the card played, the cards discarded).
BOT_PLAY_KINDS = {'vm_play_free', 'vm_playrule', 'vm_reveal_play', 'shift_variant', 'play_rule'}
BOT_DISCARD_KINDS = {'vm_discard_payment', 'vm_choice_discard', 'vm_reveal_hand_discard'}
LOOK_BOTTOM = ('Put the cards on the bottom in any order: each pick goes under the one before, '
               'so your last pick ends up at the bottom.')
GROUP_PICKS = {'zone_permanent_pick', 'zone_conditional_return', 'choose_group', 'player_choose', 'damage_group',
               'damage_banish_group'}


def flat(text):
    """Card text wraps mid-sentence; rejoin it."""
    return ' '.join((text or '').split())


def has_op(value, name):
    """Whether a compiled effect (nested dicts and lists) contains an operation `name` anywhere."""
    if isinstance(value, dict):
        return value.get('op') == name or any(has_op(x, name) for x in value.values())
    if isinstance(value, list):
        return any(has_op(x, name) for x in value)
    return False


def drop_words(n):
    return f" · uses {n} ink drop{'s' if n > 1 else ''}" if n else ''


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def and_join(names):
    names = [n for n in names if n]
    if len(names) <= 1:
        return ''.join(names)
    return ', '.join(names[:-1]) + ' and ' + names[-1]


def perm_name(E, s, uid, bot_name='Planner'):
    """Full label of the permanent `uid`. Twins (another permanent with the same card id on either board)
    get a tag: '(yours)' / "(Planner's)" when the owners differ, '(copy k)' among one owner's copies in
    board order (left to right on the page); both combine: 'Hercules - True Hero (yours, copy 2)'."""
    owner, b = E.find(s, uid) if uid is not None else (None, None)
    if b is None:
        return 'a character'
    cid = str(b.card)
    label = E.cards.get(cid, {}).get('label', 'a card')
    twins = [(seat, x.uid) for seat, p in enumerate(s.players) for x in p.board if str(x.card) == cid]
    if len(twins) < 2:
        return label
    tags = []
    if len({seat for seat, _ in twins}) > 1:
        tags.append('yours' if owner == 0 else f"{bot_name}'s")
    mine = [u for seat, u in twins if seat == owner]
    if len(mine) > 1:
        tags.append(f'copy {mine.index(b.uid) + 1}')
    return f"{label} ({', '.join(tags)})"


def first_step(operations):
    """The operation an effect starts with, looking inside effect blocks (as the engine's first_operation)."""
    first = (operations or [{}])[0] or {}
    while first.get('op') == 'effect_block':
        first = (first.get('operations') or [{}])[0] or {}
    return first


def first_op(operations):
    return first_step(operations).get('op')


def cost_words(pay):
    """{'ready_ink': 2, 'ink_drops': 1} -> '2 ink + 1 ink drop'; nothing to pay -> 'free'."""
    parts = []
    if pay.get('ready_ink'):
        parts.append(f"{pay['ready_ink']} ink")
    if pay.get('ink_drops'):
        parts.append(plural(pay['ink_drops'], 'ink drop'))
    return ' + '.join(parts) or 'free'


def variant_words(E, s, action, card, bot_name='Planner'):
    """What else a two-character or alternate shift chooses: the location the new stack sits at, and the
    shift mode (Baymax - Amped Up's ink-drop shift, the Adventuring Duo's Duo Shift)."""
    words = ''
    if 'location' in action:
        loc = action['location']
        words += f" at {perm_name(E, s, loc, bot_name)}" if loc is not None else ' (not at a location)'
    mode = action.get('mode')
    statics = (card or {}).get('statics') or []
    if isinstance(mode, int) and 0 <= mode < len(statics):
        row = statics[mode]
        if row.get('variant') == 'drop':
            words += f" by removing {plural(row.get('required_drops', 0), 'ink drop')}"
        elif row.get('variant') == 'duo':
            words += ' (Duo Shift)'
    return words


def bottom_count(card, action):
    """How many discard cards FOOLS!-style shifts put on the bottom (the card's own play_rule row)."""
    index = action.get('shift_rule_index')
    if index is None and (action.get('permission') or {}).get('type') == 'self':
        index = action['permission'].get('rule')
    statics = (card or {}).get('statics') or []
    if isinstance(index, int) and 0 <= index < len(statics):
        return statics[index].get('count')
    return None


def mode_bullets(text):
    """'Choose one: • A. • B. NEXT ABILITY ...' -> ['A.', 'B.']: the bullets of a modal ability. A text that
    carries the whole card can run on into the next ability after the last bullet; cut it there."""
    parts = [flat(p) for p in (text or '').split('•')[1:]]
    if parts:
        last = parts[-1]
        for i, ch in enumerate(last):
            if ch in '.!?' and i + 1 < len(last) and last[i + 1] == ' ' and tm.ability_name(last[i + 2:]):
                parts[-1] = last[:i + 1]
                break
    return parts


def sentence(text):
    """End a heading with a full stop unless it already ends a sentence ("... Now You Can Fly!")."""
    return text if text.endswith(('.', '!', '?')) else text + '.'


def drop_reminders(text):
    """'Get 1 ink drop. (You may remove an ink drop to pay 1 ⬡.)' -> 'Get 1 ink drop.': a keyword's reminder
    text explains the rule; a button only needs what the choice does."""
    return flat(re.sub(r'\s*\([^()]*\)', '', text or '')) or flat(text)


def first_sentence(text, limit=85):
    """The start of an unnamed ability's text for a button: its first sentence, or as many whole words as fit."""
    text = flat(text)
    m = re.match(r'(.+?[.!?])(?:\s|$)', text)
    if m and len(m.group(1)) <= limit:
        return m.group(1)
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(' ', 1)[0].rstrip(',;:') + '…'


# --- the bot's card in the human's words (F08) -------------------------------------------------------------------
# On the bot's card "you" is the bot and "they" / "their" (the chosen opponent) is the human. A mode button the
# human reads (This Is Business: "You draw a card and get 2 ink drops.") is reworded from the human's side:
# "Planner draws a card and gets 2 ink drops." Every modal bullet of the catalog was checked by hand.
MODALS = {'may', 'can', 'must', 'will', 'shall', 'should', 'could', 'would', 'might', "can't", 'cannot'}
IRREGULAR = {'have': 'has', 'do': 'does', 'are': 'is', 'go': 'goes', "don't": "doesn't", "aren't": "isn't",
             "haven't": "hasn't"}
VERBS = {'draw', 'get', 'gain', 'lose', 'put', 'play', 'return', 'reveal', 'discard', 'choose', 'deal', 'banish',
         'ready', 'exert', 'remove', 'move', 'look', 'have', 'do', 'pay', 'search', 'shuffle', 'give', 'take', 'sing',
         'quest', 'challenge', 'name', 'ink', 'are', "don't", 'add', 'win'}
WORD = re.compile(r"[A-Za-z']+|[^A-Za-z']+")


def third_person(verb):
    """'draw' -> 'draws', 'have' -> 'has', 'may' -> 'may' (keeps a leading capital)."""
    low = verb.lower()
    if low in MODALS:
        return verb
    if low in IRREGULAR:
        out = IRREGULAR[low]
    elif re.search(r'(s|sh|ch|x|z|o)$', low):
        out = low + 'es'
    elif re.search(r'[^aeiou]y$', low):
        out = low[:-1] + 'ies'
    else:
        out = low + 's'
    return out[0].upper() + out[1:] if verb[:1].isupper() else out


def base_form(verb):
    """'chooses' -> 'choose', 'has' -> 'have' (the inverse of third_person)."""
    low = verb.lower()
    inverse = {v: k for k, v in IRREGULAR.items()}
    if low in inverse:
        out = inverse[low]
    elif low.endswith('ies'):
        out = low[:-3] + 'y'
    elif re.search(r'(ss|sh|ch|x|z|o)es$', low):
        out = low[:-2]
    elif low.endswith('s') and not low.endswith('ss'):
        out = low[:-1]
    else:
        out = low
    return out[0].upper() + out[1:] if verb[:1].isupper() else out


def owner_voice(text, bot):
    """Text written on the bot's card, reworded for the human reading the page: the card's "you" / "your" is
    the bot (named once, then "it" / "its"), its "they" / "their" and "opposing" are the human. Reminder text in
    parentheses is dropped."""
    tokens = WORD.findall(drop_reminders(text))
    out = []
    named = False            # the bot has been named once: later it is "it" / "its"
    bot_subject = False      # the clause's subject is the bot: "and get" -> "and gets"
    start = True             # at the start of a sentence

    def word_at(i):
        return i is not None and i < len(tokens) and re.match(r"[A-Za-z']", tokens[i])

    def next_word(i):
        j = i + 1
        while j < len(tokens) and not word_at(j):
            j += 1
        return j if j < len(tokens) else None

    def cap(word, like):
        return word[:1].upper() + word[1:] if (like[:1].isupper() or start) else word

    verb_at = None
    for i, tok in enumerate(tokens):
        if not word_at(i):
            out.append(tok)
            if re.search(r'[.!?;:]', tok):
                start, bot_subject = True, False
            elif ',' in tok:
                bot_subject = False
            continue
        low = tok.lower()
        if i == verb_at:
            out.append(third_person(tok))
            verb_at = None
        elif low == 'you':
            j = next_word(i)
            out.append(bot if not named else cap('it', tok))
            named = True
            if j is not None and tokens[j].lower() in VERBS | MODALS:
                verb_at, bot_subject = j, True
        elif low == 'your':
            out.append(f"{bot}'s" if not named else cap('its', tok))
            named = True
        elif low == 'yours':
            out.append(f"{bot}'s")
            named = True
        elif low == 'yourself':
            out.append(cap('itself', tok))
        elif low in ('they', 'them', 'their', 'theirs', 'themselves'):
            out.append(cap({'they': 'you', 'them': 'you', 'their': 'your', 'theirs': 'yours',
                            'themselves': 'yourself'}[low], tok))
        elif low == 'and' and bot_subject:
            out.append(tok)
            j = next_word(i)
            if j is not None and tokens[j].lower() in VERBS:
                verb_at = j
        else:
            out.append(tok)
        start = False
    # The bot's opponents are the human (these phrases carry no pronoun, so the pass above left them alone).
    text = ''.join(out)
    text = re.sub(r'\b([Cc])hosen opposing character\b', r'\1hosen character of yours', text)
    text = re.sub(r'\b([Ee])ach opposing character\b', r'\1ach of your characters', text)
    return re.sub(r"\b[Ee]ach opponent ([a-z]+)(?: and ([a-z]+))?\b",
                  lambda m: 'You ' + base_form(m.group(1)) + (' and ' + base_form(m.group(2)) if m.group(2) else ''),
                  text)


# --- which trigger is which (F06) ----------------------------------------------------------------------------------
# Two bag entries of one ability of one permanent resolve the same way unless the effect reads the event that
# triggered it ('that card', the challenged character, an amount or condition taken from the event) or the context
# saved with it (a source that has left play). Such pairs fold into one choice; the others are told apart by
# their (public) event card.
EVENT_WORDS = {'banished': 'banished', 'banished_in_challenge': 'banished', 'played': 'played', 'quested': 'quested'}


def effect_blob(effect):
    return json.dumps({k: (effect or {}).get(k) for k in ('operations', 'condition', 'alternative', 'cost')}, default=str)


def reads_event(effect):
    blob = effect_blob(effect)
    return 'event' in blob or '"context"' in blob or re.search(r'"kind": "(pr_|source_)', blob) is not None


def reads_source(effect):
    """Whether an effect refers to its own permanent ('this character', 'another', its strength, 'here')."""
    return re.search(r'self|source|other|here|under_count', effect_blob(effect)) is not None


class _Live:
    """What the planner reads as `runner._state`: the table's current position."""
    def __init__(self, table):
        self.table = table

    @property
    def _state(self):
        return self.table.state


class PlannerTable(CheckpointTable):
    def __init__(self, engine, images, colors, mode, deck_text='', first=0, decks=None,
                 bot_deck=None, deck_origin=None):
        Table.__init__(self, engine, images, colors, deck_text)
        if decks:
            self.decks = [list(d) for d in decks]
        elif mode.endswith('_mirror'):
            self.decks[1] = list(self.decks[0])
        if bot_deck is not None:
            self.decks[1] = list(bot_deck)
        self.mode, self.first = mode, first
        self.deck_origin = deck_origin
        if mode == 'az_discovery' and not deck_origin:
            raise ValueError('Choose a saved discovery deck before starting this match.')
        self.state = engine.new_game(self.decks, self.seed, starting_player=first)
        seed = secrets.randbelow(2 ** 31)
        self.bot_mulligan = []
        if mode == 'practice':
            self.pilot = None
        elif mode in AZ_LABELS:
            self.pilot = AzPlayPilot(engine, self.decks, first,
                                     open_decklists=True, mode=mode).attach(_Live(self))
            self.bot_mulligan = self.pilot.mulligan(self.state)
        elif mode.startswith('learned'):
            self.pilot = ValuePlannerPilot(engine, self.decks[1], seed, model=LEARNED).attach(_Live(self))
        else:
            weights = weights_from_spec(json.loads(TUNED.read_text()))
            self.pilot = FixedPlannerPilot(engine, self.decks[1], seed, weights).attach(_Live(self))
        learned = mode.startswith('learned')
        self.opponent_info = {'track': mode, 'label': LABELS[mode],
                              'checkpoint_id': 'turn planner, learned board score v4' if learned
                              else 'turn planner, search fixes',
                              'training_games': LEARNED_GAMES if learned else 59544, 'loaded_at_unix': time.time(),
                              'frozen_for_game': True, 'human_games_train_model': False}
        if mode in AZ_LABELS:
            self.opponent_info = dict(self.pilot.info)
            self.opponent_info.update(track=mode, label=LABELS[mode], deck_origin=deck_origin or {
                'kind': 'mirror' if mode == 'az_mirror' else 'random',
                'note': 'Copy of your declared deck.' if mode == 'az_mirror' else
                        'Independently generated legal random deck; no strength ranking.'})
        self.bot_history = []
        self.moves = []
        self.played = []          # (seat, action) in order, so a flagged position can be replayed
        self.mulligan = []
        self.names = ['You', SHORT[mode]]
        # What opened the choice in progress: the trigger, activated ability, card or challenge whose
        # effect the current selection belongs to ({card, owner, text}; all public). See apply().
        self.opener = None
        self._memo_state, self._memo = None, {}

    def finish_opening(self, indices):
        """Apply both independently chosen mulligans in one referee setup."""
        self.state = self.engine.new_game(self.decks, self.seed, starting_player=self.first,
                                         mulligans=[indices, self.bot_mulligan])
        self.mulligan = list(indices)
        self.opening = False
        self.revision += 1
        self._forget()

    def close(self):
        if self.mode in AZ_LABELS:
            self.pilot.close()

    # --- per-position caches --------------------------------------------------------------------------
    def _cached(self, key, make):
        """One value per position (compared by identity). Bruno Madrigal's 2,789 name labels would
        otherwise build 2,789 observations."""
        if getattr(self, '_memo_state', None) is not self.state:
            self._memo_state, self._memo = self.state, {}
        if key not in self._memo:
            self._memo[key] = make()
        return self._memo[key]

    def _forget(self):
        # Callers (tests, harnesses) may edit a position in place between requests.
        self._memo_state, self._memo = None, {}

    def obs0(self):
        """The human's observation of the current position: everything the page may already see."""
        return self._cached('obs0', lambda: self.engine.observation(self.state, 0))

    def effect_context(self):
        return self._cached('context', self._effect_context)

    # --- small helpers ----------------------------------------------------------------------------------
    def card_name(self, cid):
        c = self.engine.cards.get(str(cid)) if cid is not None else None
        return c['label'] if c else 'a card'

    def perm_name(self, uid):
        return perm_name(self.engine, self.state, uid, self.names[1])

    def whose(self, p, actor_seat):
        if p == 0:
            return 'your'
        if p == 1 and actor_seat == 1:
            return 'its'
        return f"{self.names[1]}'s"

    def who(self, p, actor_seat):
        if p == 0 and actor_seat == 0:
            return 'yourself'
        if p == 1 and actor_seat == 1:
            return 'itself'
        if p == 0:
            return 'you'
        return self.names[1]

    def doer(self, p, actor_seat, verb):
        """Sentence subject plus verb: 'you draw', 'Planner draws', 'it draws' (the bot, in its own move)."""
        if p == 0:
            return f'you {verb}'
        if p == 1 and actor_seat == 1:
            return f'it {verb}s'
        return f'{self.names[1]} {verb}s'

    def board_row(self, uid):
        """A permanent as the human's observation shows it (its under list names only faceup cards)."""
        for p in self.obs0()['players']:
            for b in p['board']:
                if b['uid'] == uid:
                    return b
        return None

    def hand_name(self, action, seat):
        zone = getattr(self.state.players[seat], 'discard' if action.get('zone') == 'discard' else 'hand')
        i = action.get('index')
        return self.card_name(zone[i]) if isinstance(i, int) and 0 <= i < len(zone) else 'a card'

    def revealed_top(self, q, obs):
        """playrule_top: the deck top the engine just revealed to everyone (its newest 'reveal' event)."""
        owner = q.get('play_owner', q.get('owner'))
        return next((e['card'] for e in reversed(obs.get('public_events') or [])
                     if e.get('event') == 'reveal' and e.get('player') == owner and isinstance(e.get('card'), str)),
                    None)

    # --- labels -----------------------------------------------------------------------------------------
    def label(self, action, seat):
        """Plain-English labels for both seats. The bot's labels are written from the human's observation,
        so its private choices (its hand, its deck, a look) name 'a card'.

        The turn-action ink is public: official rule 4.2.1.1 has the player reveal the card and
        everyone verify its inkwell symbol before it goes in face down. Cards put into an inkwell
        by an ability are not revealed (the Fishbone Quill example), and those never appear here."""
        k = action['kind']
        if k == 'play_rule' and action.get('zone') in ('hand', 'discard', 'under'):
            return self.play_rule_label(action, seat)
        if k in MAIN_KINDS:
            return self.main_label(action, seat)
        if seat == 1 and k == 'discard_choice':
            return Table.label(self, action, 1)          # discarded cards are public
        return self.describe(action, seat)

    def play_rule_label(self, action, seat):
        """A card played by a permission ("you may play characters from your discard", The Horned
        King - Merciless Master; The Black Cauldron's RISE AND JOIN ME!; Hand-in-the-Box; FOOLS!).
        Playing a card shows it to everyone, the discard is face up (rule 5.1.1.9), and only faceup cards
        under a permanent are offered, so the card is named for either seat. Needs only engine and state."""
        E, s = self.engine, self.state
        bot = getattr(self, 'names', ['You', 'Planner'])[1]
        i = action.get('index')
        if action.get('zone') == 'under':
            _, parent = E.find(s, action.get('source_under'))
            cards = [u['card'] for u in parent.under] if parent is not None else []
            where = 'from under ' + perm_name(E, s, action.get('source_under'), bot)
        else:
            cards = getattr(s.players[seat], action['zone'])
            where = f"from the {action['zone']}"
        cid = cards[i] if isinstance(i, int) and 0 <= i < len(cards) else None
        card = E.cards.get(str(cid)) if cid is not None else None
        name = card['label'] if card else 'a card'
        method = action.get('method')
        bases = action.get('sources') or ([action['source']] if action.get('source') is not None else [])
        onto = and_join([perm_name(E, s, u, bot) for u in bases])
        if method == 'shift':
            text = f"Shift {name} {where} onto {onto}"
        elif method == 'shift_variant':
            text = f"Shift {name} {where} onto {onto}" + variant_words(E, s, action, card, bot)
        elif method == 'shift_bottom_cost':
            text = f"Shift {name} {where} onto {onto}"
            if action.get('shift_method') == 'shift_variant':
                text += variant_words(E, s, action, card, bot)
            count = bottom_count(card, action)
            text += (f" for free by putting {count} character cards" if count else ' for free by putting character cards')
            text += ' from the discard on the bottom of the deck'
        elif method == 'free':
            text = f"Play {name} {where} for free"
            j = action.get('bottom_cost_index')
            if isinstance(j, int):
                discard = s.players[seat].discard
                paid = E.cards[str(discard[j])]['label'] if 0 <= j < len(discard) else 'a card'
                text += f", putting {paid} from the discard on the bottom of the deck"
        else:
            text = f"Play {name} {where}"
        if action.get('exerted'):
            text += ', exerted'
        return text + drop_words(action.get('drops', 0))

    def main_label(self, action, seat):
        """Turn actions. The card played or inked comes from the acting seat's hand; it becomes public by
        the action itself. Permanents get their full name with a twin tag (perm_name)."""
        k = action['kind']
        if k == 'ink' and action.get('zone') == 'discard':
            # Moana - Curious Explorer: one card can be inked from the hand and from the discard.
            return Table.label(self, action, seat) + f" from {self.whose(seat, seat)} discard"
        if k in ('ink', 'play', 'begin_singing', 'end'):
            return Table.label(self, action, seat)
        P = self.perm_name
        source = action.get('source')
        if k == 'shift':
            text = f"Shift {self.hand_name(action, seat)} onto {P(source)}"
            if action.get('exerted'):
                text += ' · enter exerted'
            return text + drop_words(action.get('drops', 0))
        if k == 'sing':
            return f"Sing {self.hand_name(action, seat)} with {P(source)}"
        if k == 'quest':
            return f"Quest with {P(source)}" + self.payment_words(action)
        if k == 'challenge':
            return f"{P(source)} challenges {P(action.get('target'))}" + self.payment_words(action)
        if k == 'move':
            return (f"Move {P(source)} to {P(action.get('target'))}" + self.payment_words(action)
                    + drop_words(action.get('drops', 0)))
        if k == 'boost':
            return f"Boost {P(source)}" + drop_words(action.get('drops', 0))
        if k == 'activate':
            return self.activate_label(action, seat)
        return self.variant_label(action, seat)            # shift_variant

    def activate_label(self, action, seat):
        E, s = self.engine, self.state
        P = self.perm_name
        text = 'Use ' + P(action.get('source'))
        _, b = E.find(s, action.get('source'))
        try:
            ability = E.abilities(s, b)[action['effect']] if b is not None else {}
        except (IndexError, KeyError, TypeError):
            ability = {}
        if ability.get('source_text'):
            text += ' · ' + ability['source_text'].split('\n')[0][:100]
        hand = s.players[seat].hand
        name = lambda i: self.card_name(hand[i]) if isinstance(i, int) and 0 <= i < len(hand) else 'a card'
        for cost in action.get('extra_costs', []):
            values = cost.get('values') or []
            if cost['kind'] == 'discard':
                text += ' · discard ' + ', '.join(name(i) for i in values)
            elif cost['kind'] == 'reveal_name_pair':
                # Revealed to everyone by the cost (Merlin's Wand), so either seat may name them.
                text += ' · reveal ' + and_join([name(i) for i in values])
                # Two cards that share several names (two Mickey Mouse & Minnie Mouse - Adventuring Duo):
                # the name chosen with them decides which card gets cheaper. It is public with the reveal.
                pair = [hand[i] for i in values if isinstance(i, int) and 0 <= i < len(hand)]
                shared = set.intersection(*(set(printed_names(E.cards[str(c)])) for c in pair)) if len(pair) == 2 else set()
                if len(shared) > 1 and cost.get('name'):
                    text += f" (name “{cost['name']}”)"
            else:
                text += f" · {cost['kind']} " + ', '.join(P(uid) for uid in values)
        return text + drop_words(action.get('drops', 0))

    def variant_label(self, action, seat):
        hand = self.state.players[seat].hand
        i = action.get('index')
        cid = hand[i] if isinstance(i, int) and 0 <= i < len(hand) else None
        card = self.engine.cards.get(str(cid)) if cid is not None else None
        bases = action.get('sources') or [action.get('source')]
        text = (f"Shift {self.card_name(cid)} onto " + and_join([self.perm_name(u) for u in bases])
                + variant_words(self.engine, self.state, action, card, self.names[1]))
        if action.get('exerted'):
            text += ' · enter exerted'
        return text + drop_words(action.get('drops', 0))

    def payment_words(self, action):
        """How a quest or challenge pays an ink tax (RC - Remote-Controlled Car's LOW BATTERIES), and which
        once-per-turn discount a move uses (Raksha - Fearless Mother's ON PATROL)."""
        E, s = self.engine, self.state
        k = action['kind']
        if k in ('quest', 'challenge'):
            _, b = E.find(s, action.get('source'))
            tax = E.turn_action_tax(s, b, k) if b is not None else 0
            if not tax:
                return ''
            d = action.get('drops', 0)
            return f" · pays the {tax}-ink tax" + (f" with {plural(d, 'ink drop')}" if d else '')
        if k == 'move' and action.get('move_discounts'):
            _, b = E.find(s, action.get('source'))
            statics = E.cards[str(b.card)].get('statics', []) if b is not None else []
            names = [(statics[i].get('ability_name') if 0 <= i < len(statics) else None) or 'a discount'
                     for i in action['move_discounts']]
            return ' · using ' + ', '.join(names)
        return ''

    def turn_payment(self, action):
        """What a quest, challenge (ink tax), move (after its chosen discounts), boost or ink-cost activation
        costs, split into ready ink and ink drops. None when there is nothing to pay."""
        E, s = self.engine, self.state
        k = action['kind']
        if k not in ('quest', 'challenge', 'move', 'boost', 'activate') or action.get('source') is None:
            return None
        owner, b = E.find(s, action['source'])
        if b is None:
            return None
        try:
            if k in ('quest', 'challenge'):
                cost = E.turn_action_tax(s, b, k)
                if not cost:
                    return None
            elif k == 'move':
                _, place = E.find(s, action.get('target'))
                if place is None:
                    return None
                want = sorted(action.get('move_discounts', []))
                cost = next((amount for amount, d in E.move_payment_options(s, owner, b, place)
                             if sorted(d.get('move_discounts', [])) == want), None)
                if cost is None:
                    return None
            elif k == 'boost':
                cost = E.cards[str(b.card)]['keywords']['Boost']
            else:
                cost = E.abilities(s, b)[action['effect']]['cost'].get('ink', 0)
                if not cost:
                    return None
        except (IndexError, KeyError, TypeError):
            return None
        drops = action.get('drops', 0)
        return {'ready_ink': max(0, cost - drops), 'ink_drops': drops}

    def payment_view(self, action, obs):
        """mobile/server.py's payment_view reads the hand for a revealed deck top (Kristoff's Lute): it priced the
        hand card at that index, and raised when that card can't Shift onto the base. snapshot() prices those rows
        from the revealed card (play_payment), so the inherited view is skipped for them."""
        if action.get('kind') == 'vm_playrule' and (obs.get('selection') or {}).get('kind') == 'playrule_top':
            return None
        return super().payment_view(action, obs)

    def play_payment(self, action, cid):
        """mobile/server.py Table.payment_view's cost formula for a given card. payment_view itself reads
        the hand for a revealed deck top (Kristoff's Lute), so it priced the wrong card."""
        E, s = self.engine, self.state
        if cid is None or str(cid) not in E.cards:
            return None
        card = E.cards[str(cid)]
        k = action['kind']
        op = (self.obs0().get('selection') or {}).get('operation') or {}
        method = action.get('method') or {'play': 'paid', 'shift': 'shift', 'shift_variant': 'shift_variant'}.get(k)
        free = k == 'vm_playrule' and op.get('free', False)
        required = 0
        try:
            if method == 'paid':
                cost = E.play_cost(s, card)
            elif method == 'shift':
                cost = 0 if free else E.play_cost(s, card, True, action['source'])
            elif method == 'shift_variant':
                mode = card['statics'][action['mode']]
                cost = 0 if free else E.variant_shift_cost(s, card, mode, action.get('sources', [action['source']]))
                required = 0 if free else mode.get('required_drops', 0)
            elif method in ('free', 'sing', 'shift_bottom_cost'):
                cost = 0
            else:
                return None
        except (IndexError, KeyError, TypeError):
            return None
        drops = 0 if free or method in ('free', 'sing', 'shift_bottom_cost') else action.get('drops', 0)
        return {'ready_ink': max(0, cost - drops), 'ink_drops': drops + required}

    # --- the card a choice picks ---------------------------------------------------------------------------
    def chosen_card(self, a):
        """The card an indexed choice really picks, from the human's observation only: a card id, None
        (facedown, or hidden from the human), or KEEP (presentation.action_view already finds it).
        Look and reveal orderings index the deck from the selection's offset; FOOLS! and Bob Cratchit index
        the discard; hand picks index the chooser's hand; limbo orderings rank within their group."""
        obs = self.obs0()
        q = obs.get('selection') or {}
        op = q.get('operation') or {}
        players = obs['players']
        k, i = a['kind'], a.get('index')

        def zone(p, name):
            return (players[p] or {}).get(name) if p in (0, 1) else None

        def pick(pool, j):
            if isinstance(pool, list) and isinstance(j, int) and 0 <= j < len(pool) and isinstance(pool[j], str):
                return pool[j]
            return None

        def under_card(uid, j):
            under = (self.board_row(uid) or {}).get('under') or []
            if isinstance(j, int) and 0 <= j < len(under) and under[j].get('faceup'):
                return under[j]['card'] if isinstance(under[j].get('card'), str) else None
            return None

        if k == 'discard_choice':
            indices = a.get('indices') or []
            return pick(zone(q.get('player', 0), 'hand'), indices[0]) if len(indices) == 1 else KEEP
        if k == 'play_rule':
            return under_card(a.get('source_under'), i) if a.get('zone') == 'under' else KEEP
        if not k.startswith('vm_'):
            return KEEP
        if k in ('vm_look_order', 'vm_reveal_order'):
            return pick(q.get('visible_cards'), i - q.get('offset', 0) if isinstance(i, int) else None)
        if k == 'vm_zone_under_order' or (k == 'vm_playrule' and q.get('kind') == 'playrule_shift_bottom_cost'):
            return pick(zone(q.get('zone_owner', q.get('owner')), 'discard'), i)
        if k in HAND_PICKS:
            owner = q.get('zone_owner', q.get('player')) if k == 'vm_zone_bottom' else q.get('player')
            return pick(zone(owner, 'hand'), i)
        if k in ORDER_PICKS:
            if not isinstance(i, int):
                return None
            # The rank among the group's limbo entries: structure only, no card is read from limbo.
            rank = sum(1 for e in self.state.limbo[:i] if e.get('group') == q.get('group'))
            return pick(q.get('visible_cards'), rank)
        if k == 'vm_playrule':
            if q.get('kind') == 'playrule_top':
                return self.revealed_top(q, obs) if isinstance(i, int) and not a.get('decline') else None
            place = a.get('zone') or op.get('zone')
            if isinstance(i, int) and place in ('hand', 'discard'):
                return pick(zone(q.get('play_owner', q.get('player')), place), i)
            return KEEP
        if k == 'vm_play_free' and isinstance(i, int) and q.get('zone') in ('hand', 'discard'):
            return pick(zone(q.get('player'), q['zone']), i)
        if k == 'vm_reveal_play' and not isinstance(i, int):
            return pick(q.get('visible_cards'), 0)
        if k == 'vm_zone_under_ink':
            return under_card(a.get('target'), i)
        return KEEP

    def card_of(self, a):
        c = self.chosen_card(a)
        if c is KEEP:
            try:
                c = action_view(a, 0, '', self.obs0())['choice_card']
            except (KeyError, IndexError, TypeError):
                c = None
        return c if isinstance(c, str) and c in self.engine.cards else None

    def turn_card(self, a):
        """The human's own hand or discard card a turn action uses (for folding copies, not shown)."""
        if a['kind'] not in TURN_CARD_KINDS:
            return None
        zone = a.get('zone') or 'hand'
        if zone not in ('hand', 'discard'):
            return None
        cards = (self.obs0()['players'][0] or {}).get(zone) or []
        i = a.get('index')
        return cards[i] if isinstance(i, int) and 0 <= i < len(cards) and isinstance(cards[i], str) else None

    # --- resolution labels (both seats, human's observation only) -------------------------------------------
    def describe(self, a, seat):
        E, s = self.engine, self.state
        k = a['kind']
        if k in ('resolve', 'resolve_action'):
            return self.resolve_label(a, seat)
        obs = self.obs0()
        q = obs.get('selection') or {}
        op = q.get('operation') or {}
        P = self.perm_name

        def W(p):
            return self.whose(p, seat)

        i = a.get('index')
        cid = self.card_of(a)
        card = self.card_name(cid) if cid else 'a card'
        zo = q.get('zone_owner', q.get('player', seat))
        target = a.get('target')
        if k == 'discard_choice':
            hand = (obs['players'][0] or {}).get('hand') or []
            names = [self.card_name(hand[j]) for j in a.get('indices') or [] if 0 <= j < len(hand)]
            return 'Discard ' + (', '.join(names) or 'no cards')
        if k == 'choose_singer':
            _, b = E.find(s, a.get('source'))
            return f"Add {P(a.get('source'))} as a singer (counts {E.singing_value(s, b) if b is not None else 0})"
        if k == 'finish_singing':
            return f"Finish: sing {self.card_name((s.singing or {}).get('card'))}"
        if not k.startswith('vm_'):
            return self.fallback_label(a, seat, cid)
        if k == 'vm_target':
            if a.get('no_target'):
                return 'Continue · no eligible target'
            first = first_op(q.get('remaining'))
            if 'amount' in a and a.get('to_target') is not None and first == 'move_damage':
                return f"Move {a['amount']} damage from {P(target)} to {P(a['to_target'])}"
            if 'amount' in a and first == 'heal':
                return f"Remove {a['amount']} damage from {P(target)}"
            text = f"Choose {P(target)}"
            if 'amount' in a:
                text += f" · {a['amount']}"
            if a.get('to_target') is not None:
                text += f" → {P(a['to_target'])}"
            return text
        if k in CHOOSE_KINDS:
            return f"Choose {P(target)}"
        if k in DONE_KINDS:
            return 'Done choosing'
        if k == 'vm_damage_pay':
            return f"Choose {P(target)}" + drop_words(a.get('drops', 0))
        if k == 'vm_damage_move_target':
            return f"Move the damage to {P(target)}"
        if k == 'vm_damage_replacement':
            options = q.get('options') or []
            option = options[i] if isinstance(i, int) and 0 <= i < len(options) else {}
            who = P(option.get('target'))
            if option.get('replacement') == 'first_damage_prevention':
                _, b = E.find(s, option.get('target'))
                statics = E.cards[str(b.card)].get('statics', []) if b is not None else []
                r = option.get('rule_index')
                name = statics[r].get('ability_name') if isinstance(r, int) and 0 <= r < len(statics) else None
                return f"Prevent it with {name or 'its damage prevention'} ({who})"
            if option.get('replacement') == 'next_dealt_prevention':
                return f"Prevent it with the next-damage shield on {who}"
            return self.fallback_label(a, seat, cid)
        if k == 'vm_heal_amount':
            ref = first_step(q.get('remaining')).get('ref_uid')
            return f"Remove {a.get('amount')} damage from {P(ref)}"
        if k == 'vm_linked_heal':
            return f"Remove {a.get('amount')} damage from {P(target)}"
        if k == 'vm_linked_destination':
            owner, _ = E.find(s, target)
            n = len(q.get('mapping') or {})
            if n == 0:
                return f"Return {P(target)} to {W(owner)} hand"
            if n == 1:
                return f"Put {P(target)} on the bottom of {W(owner)} deck"
            return f"Put {P(target)} on top of {W(owner)} deck"
        if k == 'vm_applied_ready':
            return f"Ready {P(target)}"
        if k == 'vm_move_character':
            return f"Move {P(target)}"
        if k == 'vm_move_location':
            return f"Move to {P(target)}"
        if k == 'vm_move_skip_other':
            return "Don't move another character"
        if k in ('vm_zone_under_recipient', 'vm_zone_source_under'):
            return f"Put it under {P(target)}"
        if k == 'vm_zone_target':
            return f"Put the cards under {P(target)}"
        if k == 'vm_zone_under_position':
            n = len((self.board_row(q.get('target')) or {}).get('under') or [])
            stack = P(q.get('target'))
            if i == 0:
                return f"Put it first in the stack under {stack}"
            if i == n:
                return f"Put it last in the stack under {stack}"
            return f"Put it after card {i} of the stack under {stack}"
        if k == 'vm_zone_under_ink':
            # The bot's pick among facedown cards stays unnamed, position included: which facedown card sits
            # where can be known from public moves (Roo's 'first in the stack'), so a position names a card.
            name = card if cid else 'a facedown card' if seat == 1 else f"facedown card {(i or 0) + 1}"
            return f"Put {name} from under {P(target)} into {W(q.get('zone_owner', q.get('owner', seat)))} inkwell"
        if k == 'vm_zone_owner':
            return f"Choose {W(a.get('player'))} {op.get('zone') or 'discard'}"
        if k in PLAYER_KINDS:
            return f"Choose {self.who(a.get('player'), seat)}"
        if k == 'vm_reveal_hand_player':
            p = a.get('player')
            if p == seat:
                return f"Reveal {W(seat)} own hand"
            if p == 0:
                return 'You reveal your hand'
            return f"{self.names[1]} reveals its hand"
        if k in ('vm_zone_card', 'vm_zone_pick'):
            owner = q.get('zone_owner', q.get('owner', seat))
            return self.dest_sentence(op.get('destination'), card, f"from {W(owner)} {op.get('zone') or 'discard'}",
                                      W(owner), q)
        if k == 'vm_zone_bottom':
            return f"Put {card} on the bottom of {W(q.get('zone_owner', q.get('player', seat)))} deck"
        if k == 'vm_zone_under_order':
            return (f"Put {card} from {W(q.get('zone_owner', q.get('owner', seat)))} discard under "
                    f"{P(q.get('target'))}")
        if k in ORDER_PICKS:
            rank = sum(1 for e in s.limbo[:i] if e.get('group') == q.get('group')) if isinstance(i, int) else 0
            name = card if cid else 'a facedown card' if seat == 1 else f"facedown card {rank + 1}"
            owner = q.get('zone_owner')
            deck = f"{W(owner)} deck" if owner in (0, 1) else 'the deck'
            if (q.get('destination') or op.get('destination')) == 'top':
                return f"Put {name} on top of {deck}"
            return f"Put {name} on the bottom of {deck}"
        if k == 'vm_look_take':
            return f"Put {card} into {W(q.get('player', seat))} hand" + (' (revealed)' if q.get('reveal') else '')
        if k == 'vm_look_finish':
            return 'Done taking cards' if q.get('stage') == 'take' and q.get('take') else 'Continue'
        if k == 'vm_look_either':
            seen = q.get('visible_cards') or []
            top = self.card_name(seen[0]) if seen and isinstance(seen[0], str) and not q.get('offset') else 'it'
            if a.get('bottom'):
                return f"Put {top} on the bottom of {W(q.get('player', seat))} deck"
            return f"Keep {top} on top of {W(q.get('player', seat))} deck"
        if k == 'vm_look_top':
            return f"Keep {card} on top (the rest go to the bottom)"
        if k == 'vm_look_order':
            if q.get('rest') == 'top':
                return f"Put {card} back on top"
            return f"Put {card} on the bottom of {W(q.get('player', seat))} deck"
        if k == 'vm_reveal_take':
            return {'hand': f"Put {card} into {W(zo)} hand", 'deck_top': f"Put {card} on top of {W(zo)} deck",
                    'inkwell': f"Put {card} into {W(zo)} inkwell",
                    'discard': f"Put {card} into {W(zo)} discard"}.get(op.get('destination'), f"Take {card}")
        if k == 'vm_reveal_decline':
            if op.get('destination') == 'play':
                seen = [c for c in (q.get('visible_cards') or []) if isinstance(c, str)]
                return f"Don't play {self.card_name(seen[0])}" if len(seen) == 1 else "Don't play a card"
            return 'Take nothing'
        if k in ('vm_reveal_play', 'vm_play_free'):
            return f"Play {card} for free" + (', exerted' if a.get('exerted') else '')
        if k == 'vm_reveal_deck_either':
            if a.get('destination') == 'top':
                return f"Put {card} on top of {W(zo)} deck"
            return f"Put {card} on the bottom of {W(zo)} deck"
        if k == 'vm_reveal_order':
            if op.get('rest') == 'inkwell':
                return f"Put {card} into {W(zo)} inkwell, facedown and exerted"
            if op.get('rest') == 'discard':
                return f"Put {card} into {W(zo)} discard"
            return f"Put {card} on the bottom of {W(zo)} deck"
        if k == 'vm_reveal_place':
            seen = q.get('visible_cards') or []
            top = self.card_name(seen[0]) if seen and isinstance(seen[0], str) and not q.get('offset') else 'it'
            place = a.get('destination')
            if place == 'top':
                return f"Put {top} back on top of {W(zo)} deck"
            if place == 'bottom':
                return f"Put {top} on the bottom of {W(zo)} deck"
            return f"Put {top} into {W(zo)} discard"
        if k == 'vm_reveal_partition':
            if q.get('kind') == 'reveal_partition_ink':
                return f"Put {card} into {W(zo)} inkwell, facedown and exerted"
            return f"Keep {card} on top (the other goes to the bottom)"
        if k == 'vm_reveal_name':
            return f"Name “{a.get('name')}”"
        if k == 'vm_reveal_name_pair':
            return f"Reveal {card} from {W(zo)} hand"
        if k == 'vm_reveal_name_pair_fail':
            return "Don't reveal a card"
        if k == 'vm_reveal_inkwell_look':
            return f"Look at {W(zo)} inkwell" if a.get('accept') else "Don't look"
        if k == 'vm_reveal_inkwell_take':
            if not cid and seat == 1:
                # Its turn-action inks were revealed in order, so 'inkwell card 2' would name one of them.
                return f"Put a card from {W(zo)} inkwell into {W(zo)} hand"
            name = card if cid else f"inkwell card {(i or 0) + 1}"
            return f"Put {name} into {W(zo)} hand"
        if k in ('vm_reveal_inkwell_finish',):
            return 'Take nothing'
        if k == 'vm_reveal_search_take':
            return f"Put {card} into {W(zo)} hand"
        if k == 'vm_reveal_search_fail':
            return 'Find nothing'
        if k == 'vm_reveal_hand_discard':
            return f"Discard {card} from {W(zo)} hand"
        if k == 'vm_reveal_done':
            return 'Done'
        if k == 'vm_recover':
            owner = q.get('zone_owner', seat)
            place = q.get('destination') or 'hand'
            if place == 'hand':
                return f"Return {card} to {W(owner)} hand"
            return f"Put {card} into {W(owner)} {place}"
        if k == 'vm_playrule':
            return self.playrule_label(a, seat, cid, card, q, op)
        if k in ('vm_branch', 'vm_choice_mode'):
            branches = q.get('branches') or op.get('branches') or []
            ctx = self.effect_context() or {}
            bullets = mode_bullets(ctx.get('text'))
            if isinstance(i, int) and len(bullets) == len(branches) and 0 <= i < len(bullets):
                # On the bot's card "you" is the bot and "they" is the human (This Is Business): reword it.
                mode = owner_voice(bullets[i], self.names[1]) if ctx.get('owner') == 1 else drop_reminders(bullets[i])
                return f"Choose: {mode}"
            return f"Option {(i or 0) + 1}"
        if k == 'vm_optional':
            if not a.get('accept'):
                return "Don't use it"
            ctx = self.effect_context() or {}
            return f"Use {self.ctx_who(ctx)}'s {tm.trigger_name(ctx.get('text') or '') or 'effect'}"
        if k == 'vm_choice_optional':
            return f"Yes: {self.ops_words(op.get('operations'), q, seat)}" if a.get('accept') else 'No'
        if k == 'vm_pay':
            return (f"Pay {q.get('amount')} ink" + drop_words(a.get('drops', 0))) if a.get('accept') else "Don't pay"
        if k == 'vm_choice_pay':
            return (f"Pay {op.get('amount')} ink" + drop_words(a.get('drops', 0))) if a.get('pay') else "Don't pay"
        if k == 'vm_player_draw':
            subject = 'You' if a.get('player') == 0 else self.names[1]
            if a.get('accept'):
                verb = 'draw' if a.get('player') == 0 else 'draws'
                return f"{subject} {verb} {plural(op.get('amount', 1), 'card')}"
            return f"{subject} {'don' if a.get('player') == 0 else 'doesn'}'t draw"
        if k == 'vm_choice_bottom':
            uid = q.get('target')
            owner, _ = E.find(s, uid)
            if a.get('accept'):
                return f"Put {P(uid)} on the bottom of {W(owner)} deck"
            return f"Keep {P(uid)} ({self.doer(q.get('owner'), seat, 'draw')} {op.get('amount')})"
        if k in ('vm_choice_discard', 'vm_discard_payment'):
            return f"Discard {card}"
        if k == 'vm_choice_refuse':
            ops = op.get('operations')
            return f"Don't discard ({self.ops_words(ops, q, seat)})" if ops else "Don't discard"
        if k == 'vm_choice_banish':
            return f"Banish {P(q.get('source'))} instead"
        if k == 'vm_ink_drop_replacement':
            if a.get('skip'):
                return 'Get the ink drop'
            _, b = E.find(s, a.get('source'))
            rows = E.cards[str(b.card)].get('statics', []) if b is not None else []
            name = next((r.get('ability_name') for r in rows if r.get('static') == 'ink_drop_replacement'), None)
            return (f"Use {P(a.get('source'))}'s {name or 'ability'}: ink the top card of "
                    f"{W(q.get('recipient', seat))} deck instead")
        if k == 'vm_put_under':
            return f"Put {card} under {P(q.get('source'))}"
        return self.fallback_label(a, seat, cid)

    def playrule_label(self, a, seat, cid, card, q, op):
        P = self.perm_name

        def W(p):
            return self.whose(p, seat)

        owner = q.get('play_owner', q.get('owner', seat))
        if 'reveal' in a:
            return f"Reveal the top card of {W(owner)} deck" if a['reveal'] else "Don't reveal it"
        if a.get('decline'):
            top = self.revealed_top(q, self.obs0())
            text = f"Don't play {self.card_name(top)}" if top else "Don't play the revealed card"
            if op.get('decline_destination') == 'bottom':
                return text + f" (it goes on the bottom of {W(owner)} deck)"
            return text + f" (it goes to {W(owner)} discard)"
        if a.get('decline_play'):
            return "Don't play a card"
        if 'move' in a:
            return f"Move the singers to {P(q.get('location'))}" if a['move'] else "Don't move them"
        if q.get('kind') == 'playrule_shift_bottom_cost':
            owner = q.get('zone_owner', q.get('owner', seat))
            return (f"Put {card} from {W(owner)} discard on the bottom of {W(owner)} deck "
                    f"(pays for {self.card_name(q.get('announced_card'))})")
        method = a.get('method')
        where = f" from {W(owner)} {a['zone']}" if a.get('zone') else ''
        pay = self.play_payment(a, cid) if cid else None
        cost = f" for {cost_words(pay)}" if pay else ''
        bases = a.get('sources') or ([a['source']] if a.get('source') is not None else [])
        onto = and_join([P(u) for u in bases])
        info = self.engine.cards.get(cid) if cid else None
        if method == 'paid':
            text = f"Play {card}{where}{cost}"
        elif method == 'free':
            text = f"Play {card}{where} for free"
            j = a.get('bottom_cost_index')
            if isinstance(j, int):
                discard = (self.obs0()['players'][owner] or {}).get('discard') if owner in (0, 1) else None
                paid = discard[j] if isinstance(discard, list) and 0 <= j < len(discard) else None
                text += f", putting {self.card_name(paid)} from {W(owner)} discard on the bottom of {W(owner)} deck"
        elif method == 'shift':
            text = f"Shift {card}{where} onto {onto}{cost}"
        elif method == 'shift_variant':
            text = f"Shift {card}{where} onto {onto}" + variant_words(self.engine, self.state, a, info, self.names[1]) + cost
        elif method == 'shift_bottom_cost':
            text = f"Shift {card}{where} onto {onto}"
            if a.get('shift_method') == 'shift_variant':
                text += variant_words(self.engine, self.state, a, info, self.names[1])
            count = bottom_count(info, a)
            text += (f" for free by putting {count} character cards" if count else ' for free by putting character cards')
            text += f" from {W(owner)} discard on the bottom of {W(owner)} deck"
        elif method == 'sing':
            singers = and_join([P(u) for u in a.get('singers') or []])
            text = f"Sing {card}{where}" + (f" with {singers}" if singers else '')
        else:
            text = f"Play {card}{where}"
        if a.get('exerted'):
            text += ', exerted'
        return text

    # --- triggers waiting in the bag (all public: the bag is in every observation) ---------------------------
    def offered_bag(self):
        """Indices of the bag entries the player to act may resolve now."""
        s = self.state
        if s.pending or not s.bag:
            return []
        owner = s.bag_owner if s.bag_owner is not None else s.active
        return [i for i, e in enumerate(s.bag) if e['controller'] == owner]

    def public_bag(self):
        return self.obs0().get('bag') or []

    def bag_key(self, index):
        """What decides how a bag entry resolves: its controller, permanent and ability, plus the event that
        triggered it when the effect reads that event (reads_event) or its permanent has left play. Entries with
        equal keys resolve the same way (two Maid Marian INKFLOW triggers, two Mrs. Incredible REGROUPs)."""
        bag = self.public_bag()
        if not (isinstance(index, int) and 0 <= index < len(bag)):
            return None
        E, s = self.engine, self.state
        e = bag[index]
        effect = e.get('effect') or {}
        source = e.get('source')
        # An effect that never refers to its own permanent resolves the same from any copy that reads the same:
        # Maid Marian's INKFLOW from the Maid Marian that was just banished and from the one still in play.
        who = self.perm_name(source) if source is not None and E.find(s, source)[1] is not None else self.card_name(e.get('card'))
        key = {'controller': e.get('controller'), 'source': source if reads_source(effect) else who, 'card': e.get('card'),
               'effect': {k: v for k, v in effect.items() if k not in ('event_context', 'limit_key')}}
        if reads_event(effect) or (reads_source(effect) and (source is None or E.find(s, source)[1] is None)):
            ctx = {k: v for k, v in (effect.get('event_context') or {}).items()
                   if not k.endswith(('_instance', '_instances')) and k != 'source_generation'}
            uid = ctx.get('event_uid')
            if uid is None or E.find(s, uid)[1] is None:
                ctx.pop('event_uid', None)      # which physical card left play is not visible; its card id is
            key['event'] = ctx
        return key

    def bag_key_text(self, index):
        return json.dumps(self.bag_key(index), sort_keys=True, default=str)

    def offered_groups(self):
        """Offered bag entries grouped by bag_key, in bag order: one group per different result."""
        def make():
            groups = {}
            for i in self.offered_bag():
                groups.setdefault(self.bag_key_text(i), []).append(i)
            return list(groups.values())
        return self._cached('offered_groups', make)

    def public_cards(self, seat):
        """Card ids every player can see now: both boards (faceup under-cards too), both discards, revealed
        cards; plus the human's own hand when the label is the human's."""
        def make():
            out = set()
            obs = self.obs0()
            for p in obs['players']:
                out |= {c for c in p.get('discard') or [] if isinstance(c, str)}
                for b in p.get('board') or []:
                    out.add(str(b['card']))
                    out |= {u['card'] for u in b.get('under') or [] if u.get('faceup') and isinstance(u.get('card'), str)}
            out |= {e['card'] for e in obs.get('public_events') or [] if isinstance(e.get('card'), str)}
            return out
        cards = self._cached('public_cards', make)
        if seat == 0:
            cards = cards | {c for c in (self.obs0()['players'][0] or {}).get('hand') or [] if isinstance(c, str)}
        return cards

    def event_tag(self, index, seat):
        """' (Hercules - True Hero banished)': which of two triggers of one ability a choice belongs to, when they
        resolve differently (Belle - Snowfield Strategist's WINTER STOCKPILE inks 'that card'). Only a public
        event card is named."""
        bag = self.public_bag()
        if not (isinstance(index, int) and 0 <= index < len(bag)):
            return ''

        E, s = self.engine, self.state

        def on_board(i):
            return bag[i].get('source') is not None and E.find(s, bag[i]['source'])[1] is not None

        def ability(i):
            # What the choice reads as: whose ability (as the label names the permanent) and which one.
            e = bag[i]
            who = self.perm_name(e['source']) if on_board(i) else self.card_name(e.get('card'))
            return e.get('controller'), who, flat((e.get('effect') or {}).get('source_text'))

        def event(i):
            ctx = (bag[i].get('effect') or {}).get('event_context') or {}
            cid, uid = ctx.get('event_card'), ctx.get('event_uid')
            if uid is not None and E.find(s, uid)[1] is not None:
                name = self.perm_name(uid)
            elif isinstance(cid, str) and cid in self.public_cards(seat):
                name = self.card_name(cid)
            else:
                return ''
            word = EVENT_WORDS.get(ctx.get('event'))
            return f" ({name} {word})" if word else f" (for {name})"
        mine = self.bag_key_text(index)
        twins = [i for i in self.offered_bag() if i != index and i < len(bag) and ability(i) == ability(index)
                 and self.bag_key_text(i) != mine]
        if not twins:
            return ''
        tag = event(index)
        if tag and all(event(i) != tag for i in twins):
            return tag
        # Same event, or one nobody can see: the copy whose permanent has left play.
        if not on_board(index) and all(on_board(i) for i in twins):
            return ' (left play)'
        return tag

    def resolve_parts(self, a, seat):
        """(effect, its text, the ability's name, who it belongs to, the event tag) of a resolve choice."""
        E, s = self.engine, self.state
        k = a['kind']
        try:
            entry = s.bag[a['index']] if k == 'resolve' else s.pending[0]
        except (IndexError, KeyError, TypeError):
            entry = {}
        effect = entry.get('effect') or {}
        text, ability = tm.effect_text(E, effect, entry.get('card'))     # Support has no printed text of its own
        source = entry.get('source')
        if source is not None and E.find(s, source)[1] is not None:
            who = self.perm_name(source)
        elif entry.get('card') is not None:
            who = self.card_name(entry['card'])
        else:
            who = None                       # a floating trigger: name its ability instead
        tag = self.event_tag(a.get('index'), seat) if k == 'resolve' else ''
        return effect, text, ability, who, tag

    def trigger_phrase(self, a, seat):
        """'Gurgi - Apple Lover's Happy Day', "Taran - Pig Keeper's Support": the trigger a resolve choice is about."""
        _, _, ability, who, tag = self.resolve_parts(a, seat)
        return (f"{who}'s {ability or 'effect'}" if who else ability or 'this effect') + tag

    def resolve_label(self, a, seat):
        """A bag trigger or a pending card: name it (the bag and pending entries are in every
        observation), and say what each choice does."""
        P = self.perm_name
        effect, text, ability, who, tag = self.resolve_parts(a, seat)
        if a.get('skip'):
            return 'Decline ' + self.trigger_phrase(a, seat)
        if a.get('alternative'):
            return f"Banish {who or 'it'} instead"
        first = first_op(effect.get('operations'))
        name = (who or ability or 'this effect') + tag
        # "Resolve Pluto - Steel Champion · Make Way"; an Action has no ability name: "Resolve Petrify".
        head = (f"Resolve {who}" + (f" · {ability}" if ability else '') if who else f"Resolve {ability or 'this effect'}") + tag
        if 'amount' in a:
            if a.get('to_target') is not None and first == 'move_damage':
                return f"{name}: move {a['amount']} damage from {P(a.get('target'))} to {P(a['to_target'])}"
            if first == 'heal':
                return f"{name}: remove {a['amount']} damage from {P(a.get('target'))}"
            return f"{head} → {P(a.get('target'))} · {a['amount']}"
        if a.get('target') is not None:
            label = f"{head} → {P(a['target'])}"
            if a.get('to_target') is not None:
                label += f" → {P(a['to_target'])}"
            return label
        if a.get('no_target'):
            # Name the trigger: two waiting triggers with nothing to target must not read the same.
            return f"Continue · {self.trigger_phrase(a, seat)} has no eligible target"
        if ability:
            # A lone trigger you may decline: "Use Cinderella - Gracious Princess's Bespoke Design".
            lone = a['kind'] == 'resolve_action' or len(self.offered_groups()) == 1
            if lone and effect.get('optional') and who:
                return f"Use {who}'s {ability}{tag}"
            return head
        line = first_sentence(text)
        if who is None:
            return 'Resolve this effect' + (f" · {line}" if line else '')
        return f"Resolve {who}" + (f" · {line}" if line else '') + tag

    def fallback_label(self, a, seat, cid):
        """Any other kind: its title plus whatever the action names. Never 'option N' when a card is known."""
        text = title(a['kind'])
        if cid:
            text += ' ' + self.card_name(cid)
        if a.get('target') is not None:
            text += f" → {self.perm_name(a['target'])}"
        if 'amount' in a:
            text += f" · {a['amount']}"
        if a.get('to_target') is not None:
            text += f" → {self.perm_name(a['to_target'])}"
        if a.get('exerted'):
            text += ', exerted'
        if isinstance(a.get('player'), int):
            text += f" · {self.who(a['player'], seat)}"
        if a.get('destination'):
            text += f" · {a['destination']}"
        if 'accept' in a:
            text += ' · yes' if a['accept'] else ' · no'
        if text == title(a['kind']) and isinstance(a.get('index'), int) and seat == 0:
            text += f" · option {a['index'] + 1}"     # never for the bot: a position can name a hidden card
        return text

    def dest_sentence(self, dest, card, origin, w, q):
        """'Put Hercules - True Hero from your discard on top of your deck' and the like."""
        if dest == 'top':
            return f"Put {card} {origin} on top of {w} deck"
        if dest == 'bottom':
            return f"Put {card} {origin} on the bottom of {w} deck"
        if dest in ('hand', 'inkwell', 'discard'):
            return f"Put {card} {origin} into {w} {dest}"
        if dest == 'play':
            return f"Play {card} {origin}"
        if dest == 'under':
            return f"Put {card} {origin} under {self.perm_name(q.get('source'))}"
        if dest == 'deck':
            # Without a shuffle the engine puts it on the bottom (Broken Pod, Anna - Little Sister).
            if (q.get('operation') or {}).get('shuffle'):
                return f"Shuffle {card} {origin} into {w} deck"
            return f"Put {card} {origin} on the bottom of {w} deck"
        return f"Choose {card} {origin}"

    def dest_phrase(self, dest, w, q):
        """The same, without the card: 'Put on top of your deck' (choice_text)."""
        if dest == 'top':
            return f"Put on top of {w} deck"
        if dest == 'bottom':
            return f"Put on the bottom of {w} deck"
        if dest in ('hand', 'inkwell', 'discard'):
            return f"Put into {w} {dest}"
        if dest == 'play':
            return 'Play it'
        if dest == 'under':
            return f"Put under {self.perm_name(q.get('source'))}"
        if dest == 'deck':
            if (q.get('operation') or {}).get('shuffle'):
                return f"Shuffle into {w} deck"
            return f"Put on the bottom of {w} deck"
        return 'Choose it'

    def ops_words(self, ops, q, seat):
        """What an optional or refused instruction does: 'draw 1', 'Planner gets 1 ink drop'."""
        words = []
        for op in ops or []:
            name, n = op.get('op'), op.get('amount')
            if name == 'ramp_top':
                w = self.whose(q.get('player', seat), seat)
                words.append(f"put the top card of {w} deck into {w} inkwell, facedown and exerted")
            elif name in ('draw', 'player_draw'):
                words.append(f"draw {n}")
            elif name in ('lore', 'choice_lore'):
                words.append(f"gain {n} lore")
            elif name in ('discard', 'discard_player'):
                words.append(f"discard {n}")
            elif name == 'gain_drops':
                owner = q.get('owner', seat)
                recipient = owner if op.get('side', 'own') == 'own' else 1 - owner
                words.append(f"{self.doer(recipient, seat, 'get')} {plural(n, 'ink drop')}")
            else:
                words.append('do it')
        return ' and '.join(words) or 'do it'

    def ctx_who(self, ctx):
        source = ctx.get('source')
        if source is not None and self.engine.find(self.state, source)[1] is not None:
            return self.perm_name(source)
        if ctx.get('card'):
            return self.card_name(ctx['card'])
        return tm.trigger_name(ctx.get('text') or '') or 'this effect'

    # --- per-action view fields ----------------------------------------------------------------------------
    def hand_index(self, a):
        """Index into the human's own hand when a resolution picks or plays a card from it."""
        q = self.obs0().get('selection') or {}
        op = q.get('operation') or {}
        k, i = a['kind'], a.get('index')
        if k == 'discard_choice':
            indices = a.get('indices') or []
            return indices[0] if len(indices) == 1 else None
        if not isinstance(i, int):
            return None
        if k in HAND_PICKS and q.get('player') == 0:
            if k == 'vm_zone_bottom' and q.get('zone_owner', 0) != 0:
                return None
            return i
        if k in ('vm_reveal_name_pair', 'vm_reveal_hand_discard') and q.get('zone_owner') == 0 and q.get('zone') == 'hand':
            return i
        if k == 'vm_play_free' and q.get('zone') == 'hand' and q.get('player') == 0:
            return i
        if (k == 'vm_playrule' and (a.get('zone') or op.get('zone')) == 'hand' and q.get('play_owner') == 0
                and q.get('kind') == 'playrule_instruction'):
            return i
        if k in ('vm_zone_card', 'vm_zone_pick') and op.get('zone') == 'hand' and q.get('zone_owner') == 0:
            return i
        return None

    def subject_uid(self, a):
        """The permanent a choice concerns when the action itself has no target (for highlighting)."""
        q = self.obs0().get('selection') or {}
        k, i = a['kind'], a.get('index')
        if k == 'vm_heal_amount':
            return first_step(q.get('remaining')).get('ref_uid')
        if k == 'vm_choice_bottom':
            return q.get('target')
        if k == 'vm_damage_replacement':
            options = q.get('options') or []
            return (options[i] or {}).get('target') if isinstance(i, int) and 0 <= i < len(options) else None
        if k in ('vm_zone_under_position', 'vm_zone_under_order'):
            return q.get('target')
        return None

    def choice_text(self, a, cid):
        """What picking this card does, without the card's name (the tile shows it)."""
        q = self.obs0().get('selection') or {}
        op = q.get('operation') or {}
        k = a['kind']
        P = self.perm_name

        def W(p):
            return self.whose(p, 0)

        zo = q.get('zone_owner', q.get('player', 0))
        if 'amount' in a and k in AMOUNT_KINDS:
            n = a['amount']
            if k in ('vm_heal_amount', 'vm_linked_heal'):
                return f"Remove {n} damage"
            if k == 'vm_target':
                first = first_op(q.get('remaining'))
            else:
                try:
                    entry = self.state.bag[a['index']] if k == 'resolve' else self.state.pending[0]
                except (IndexError, KeyError, TypeError):
                    entry = {}
                first = first_op((entry.get('effect') or {}).get('operations'))
            if first == 'move_damage':
                return f"Move {n} damage"
            if first == 'heal':
                return f"Remove {n} damage"
            return str(n)
        if not cid:
            return None
        if k == 'vm_look_take':
            return 'Put into your hand' + (', revealed' if q.get('reveal') else '')
        if k == 'vm_look_top':
            return 'Keep on top'
        if k == 'vm_look_order':
            return 'Put on top' if q.get('rest') == 'top' else 'Put on the bottom'
        if k in ORDER_PICKS:
            return 'Put on top' if (q.get('destination') or op.get('destination')) == 'top' else 'Put on the bottom'
        if k == 'vm_reveal_take':
            return {'hand': f"Put into {W(zo)} hand", 'deck_top': f"Put on top of {W(zo)} deck",
                    'inkwell': f"Put into {W(zo)} inkwell", 'discard': f"Put into {W(zo)} discard"}.get(
                        op.get('destination'), 'Take it')
        if k == 'vm_reveal_order':
            if op.get('rest') == 'inkwell':
                return f"Put into {W(zo)} inkwell"
            if op.get('rest') == 'discard':
                return f"Put into {W(zo)} discard"
            return 'Put on the bottom'
        if k == 'vm_reveal_partition':
            return f"Put into {W(zo)} inkwell" if q.get('kind') == 'reveal_partition_ink' else 'Keep on top'
        if k == 'vm_reveal_deck_either':
            return f"Put on top of {W(zo)} deck" if a.get('destination') == 'top' else f"Put on the bottom of {W(zo)} deck"
        if k in ('vm_reveal_play', 'vm_play_free'):
            return 'Play for free, exerted' if a.get('exerted') else 'Play for free'
        if k in ('vm_reveal_search_take', 'vm_reveal_inkwell_take'):
            return f"Put into {W(zo)} hand"
        if k == 'vm_recover':
            owner = q.get('zone_owner', 0)
            place = q.get('destination') or 'hand'
            return f"Return to {W(owner)} hand" if place == 'hand' else f"Put into {W(owner)} {place}"
        if k in ('vm_zone_card', 'vm_zone_pick'):
            return self.dest_phrase(op.get('destination'), W(q.get('zone_owner', q.get('owner', 0))), q)
        if k == 'vm_zone_bottom':
            return f"Put on the bottom of {W(q.get('zone_owner', q.get('player', 0)))} deck"
        if k == 'vm_zone_under_order':
            return f"Put under {P(q.get('target'))}"
        if k == 'vm_zone_under_ink':
            return f"Put into {W(q.get('zone_owner', q.get('owner', 0)))} inkwell"
        if k in ('vm_discard_payment', 'vm_choice_discard', 'vm_reveal_hand_discard', 'discard_choice'):
            return 'Discard'
        if k == 'vm_reveal_name_pair':
            return 'Reveal'
        if k == 'vm_put_under':
            return f"Put under {P(q.get('source'))}"
        if k == 'vm_playrule':
            return self.playrule_choice_text(a, cid, q, op)
        if k == 'play_rule' and a.get('zone') == 'under':
            method = a.get('method')
            text = f"Play from under {P(a.get('source_under'))}"
            if method in ('shift', 'shift_variant'):
                bases = a.get('sources') or ([a['source']] if a.get('source') is not None else [])
                text = f"Shift from under {P(a.get('source_under'))} onto " + and_join([P(u) for u in bases])
            elif method == 'free':
                text += ' for free'
            if a.get('exerted'):
                text += ', exerted'
            return text + drop_words(a.get('drops', 0))
        return None

    def playrule_choice_text(self, a, cid, q, op):
        P = self.perm_name
        owner = q.get('play_owner', q.get('owner', 0))
        w = self.whose(owner, 0)
        if q.get('kind') == 'playrule_shift_bottom_cost':
            return f"Put on the bottom (pays for {self.card_name(q.get('announced_card'))})"
        method = a.get('method')
        pay = self.play_payment(a, cid)
        cost = cost_words(pay) if pay else 'its cost'
        bases = a.get('sources') or ([a['source']] if a.get('source') is not None else [])
        onto = and_join([P(u) for u in bases])
        info = self.engine.cards.get(cid)
        if method == 'paid':
            text = 'Play for free' if cost == 'free' else f"Play for {cost}"
        elif method == 'free':
            text = 'Play for free'
            if isinstance(a.get('bottom_cost_index'), int):
                discard = (self.obs0()['players'][owner] or {}).get('discard') if owner in (0, 1) else None
                j = a['bottom_cost_index']
                paid = discard[j] if isinstance(discard, list) and 0 <= j < len(discard) else None
                text += f", putting {self.card_name(paid)} on the bottom"
        elif method == 'shift':
            text = f"Shift onto {onto} for {cost}"
        elif method == 'shift_variant':
            text = f"Shift onto {onto}" + variant_words(self.engine, self.state, a, info, self.names[1]) + f" for {cost}"
        elif method == 'shift_bottom_cost':
            text = f"Shift onto {onto}"
            if a.get('shift_method') == 'shift_variant':
                text += variant_words(self.engine, self.state, a, info, self.names[1])
            text += ', paid with discard cards'
        elif method == 'sing':
            text = 'Sing it with ' + (and_join([P(u) for u in a.get('singers') or []]) or 'your characters')
        else:
            text = 'Play it'
        if a.get('zone'):
            text += f" from {w} {a['zone']}"
        if a.get('exerted'):
            text += ', exerted'
        return text

    def same_key(self, a, v):
        """Equal keys = identical results for the player (copies of one card); the client may fold them."""
        key = {k: x for k, x in a.items() if k not in ('index', 'indices')}
        if a.get('extra_costs'):
            # A cost that discards or reveals hand cards: copies of one card give the same result.
            hand = (self.obs0()['players'][0] or {}).get('hand') or []
            costs = []
            for cost in a['extra_costs']:
                values = cost.get('values') or []
                if cost.get('kind') in ('discard', 'reveal_name_pair') and all(
                        isinstance(j, int) and 0 <= j < len(hand) for j in values):
                    cost = {**cost, 'values': sorted(str(hand[j]) for j in values)}
                costs.append(cost)
            key['extra_costs'] = costs
        if isinstance(a.get('bottom_cost_index'), int):
            # Hand-in-the-Box: which copy of a card goes from the discard to the bottom makes no difference.
            q = self.obs0().get('selection') or {}
            owner = q.get('play_owner', q.get('owner', 0)) if a['kind'] == 'vm_playrule' else 0
            discard = (self.obs0()['players'][owner if owner in (0, 1) else 0] or {}).get('discard') or []
            j = key.pop('bottom_cost_index')
            key['bottom_cost_card'] = discard[j] if 0 <= j < len(discard) else j
        card = v.get('choice_card') or self.turn_card(a)
        if card:
            key['card'] = card
        elif a['kind'] == 'resolve' and self.bag_key(a.get('index')) is not None:
            key['entry'] = self.bag_key(a['index'])     # two triggers that resolve the same way: one result
        elif 'index' in a:
            key['index'] = a['index']
        if 'indices' in a:
            hand = (self.obs0()['players'][0] or {}).get('hand') or []
            indices = a['indices'] or []
            if all(isinstance(j, int) and 0 <= j < len(hand) for j in indices):
                key['cards'] = sorted(str(hand[j]) for j in indices)
            else:
                key['indices'] = indices
        return hashlib.sha1(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:16]

    @staticmethod
    def dedupe(views):
        """Two different choices never share a label (or a tile line for one card): number them."""
        def number(groups, field):
            for members in groups.values():
                order = []
                for v in members:
                    if v['same'] not in order:
                        order.append(v['same'])
                if len(order) > 1:
                    for v in members:
                        v[field] = f"{v[field]} (option {order.index(v['same']) + 1})"
        # Two triggers that resolve differently but read the same (an event card nobody can see): number them.
        phrases = {}
        for v in views:
            key = v.pop('_trigger_key', None)
            if v.get('trigger'):
                phrases.setdefault(v['trigger'], {}).setdefault(key, []).append(v)
        for by_key in phrases.values():
            if len(by_key) > 1:
                for k, members in enumerate(by_key.values(), 1):
                    for v in members:
                        v['trigger'] += f" (option {k})"
        labels = {}
        for v in views:
            labels.setdefault(v['label'], []).append(v)
        number(labels, 'label')
        texts = {}
        for v in views:
            if not v.get('choice_text'):
                continue
            if v.get('choice_card'):
                group = ('card', v['choice_card'])
            elif v.get('amount') is not None:
                # Amounts of different triggers are chosen apart, trigger first (Coconut Basket and Gurgi).
                group = ('amount', v.get('trigger'), v.get('target') if v.get('target') is not None else v.get('subject'),
                         v.get('to_target'))
            else:
                continue
            texts.setdefault((group, v['choice_text']), []).append(v)
        number(texts, 'choice_text')

    # --- what the human is deciding ----------------------------------------------------------------------------
    def _effect_context(self):
        """{card, owner, text, source} of the effect being decided, from public data only: the song being
        sung, the selection's source card (experiment_core._public_decision_context: the permanent, the
        resolving Action, or the pending/bag entry with the same source), the opener, the pending entry,
        or the one bag entry offered. Never another bag entry while a selection is open."""
        E, s = self.engine, self.state
        if s.singing:
            song = str(s.singing['card'])
            return {'card': song, 'owner': s.active, 'text': flat(E.cards.get(song, {}).get('source_text')),
                    'source': None}
        if s.selection:
            q = s.selection
            opener = getattr(self, 'opener', None) or {}
            if q.get('kind') == 'playrule_shift_bottom_cost' and q.get('announced_card') is not None:
                card = str(q['announced_card'])
            else:
                try:
                    card = (_public_decision_context(E, s, q) or {}).get('source_card')
                except Exception:          # noqa: BLE001  a missing context must not break the page
                    card = None
            if card is None:
                card = opener.get('card')
            if card is None:
                named = self._unsourced_context(q)
                if named is not None:
                    return named
            if card and opener.get('card') == card and opener.get('text'):
                text = opener['text']
            elif card in E.cards:
                text = flat(E.cards[card].get('source_text'))
            else:
                text = opener.get('text') or ''
            return {'card': card, 'owner': q.get('owner', q.get('player')), 'text': text, 'source': q.get('source')}
        entry = None
        if s.pending:
            entry = s.pending[0]
        elif s.bag:
            owner = s.bag_owner if s.bag_owner is not None else s.active
            groups = self.offered_groups()       # triggers that resolve the same way count once (bag_key)
            if len(groups) > 1:
                return {'card': None, 'owner': owner, 'text': '', 'source': None, 'several': True}
            if groups:
                entry = s.bag[groups[0][0]]
        if entry is None:
            return None
        card = str(entry['card']) if entry.get('card') is not None else None
        return {'card': card, 'owner': entry.get('controller'), 'text': tm.effect_text(E, entry.get('effect'), card)[0],
                'source': entry.get('source')}

    def _unsourced_context(self, q):
        """The effect behind a choice that has no source card and no opener (F05), from public state only: a
        challenge's damage-replacement choice belongs to the challenge, and a ready cap to the public card that
        set it (next_ready_cap, so far only Marshmallow - Cranky Climber's ICY BLAST) when exactly one such card
        is on its owner's board or in their discard."""
        E, s = self.engine, self.state
        if q.get('kind') == 'damage_replacement' and q.get('source') is None and s.challenge:
            att, dfn = s.challenge.get('attacker'), s.challenge.get('defender')
            seat, b = E.find(s, att)
            if b is not None:
                names = [perm_name(E, s, u, self.names[1]) for u in (att, dfn)]
                return {'card': str(b.card), 'owner': seat, 'text': f'{names[0]} challenges {names[1]}', 'source': None}
        if q.get('kind') == 'applied_ready_cap':
            owners = {r.get('owner') for r in s.timed if r.get('ready_cap') and r.get('player') == q.get('owner')}
            found = {}
            for p in sorted(o for o in owners if o in (0, 1)):
                for cid in [str(b.card) for b in s.players[p].board] + [str(x) for x in s.players[p].discard]:
                    eff = next((e for e in E.cards[cid].get('effects') or [] if has_op(e, 'next_ready_cap')), None)
                    if eff is not None:
                        found.setdefault(cid, (p, eff))
            if len(found) == 1:
                cid, (p, eff) = next(iter(found.items()))
                return {'card': cid, 'owner': p, 'text': flat(eff.get('source_text')), 'source': None}
        return None

    def decision_context(self):
        s = self.state
        if self.opening or s.winner is not None or actor(s) != 0:
            return None
        if not (s.singing or s.selection or s.pending or s.bag):
            return None
        ctx = self.effect_context() or {}
        text = (ctx.get('text') or '')[:500]
        card = ctx.get('card') if ctx.get('card') in self.engine.cards else None
        owner = ctx.get('owner') if ctx.get('owner') in (0, 1) else 0
        # The quoted text of the bot's card says "you" for the bot; the step above it speaks to the human.
        note = None
        if owner == 1 and re.search(r"\byou(r|rs|rself)?\b", text, re.I):
            note = f"On {self.names[1]}'s card, “you” means {self.names[1]}."
        return {'card': card, 'owner': owner, 'ability': tm.trigger_name(text), 'text': text, 'note': note,
                'step': self.step_text(), 'chosen': self.chosen_uids()}

    def chosen_uids(self):
        s = self.state
        if s.singing:
            raw = s.singing.get('selected') or []
        else:
            q = self.obs0().get('selection') or {}
            if q.get('kind') == 'linked_family' and q.get('stage') != 'choose':
                raw = list((q.get('mapping') or {}).keys())
            elif q.get('kind') == 'linked_heal_spread':
                raw = list((q.get('allocations') or {}).keys())
            else:
                raw = q.get('chosen') or q.get('chosen_uids') or []
        out = []
        for u in raw:
            try:
                out.append(int(u))          # the observation's JSON turns mapping keys into strings
            except (TypeError, ValueError):
                pass
        return out

    def step_text(self):
        """One sentence saying what the current choice does (the panel heading)."""
        E, s = self.engine, self.state
        if s.singing:
            q = s.singing
            total = sum(E.singing_value(s, b) for b in (E.find(s, u)[1] for u in q.get('selected') or [])
                        if b is not None)
            return (f"Sing Together {q['required']}: choose singers totalling at least {q['required']} "
                    f"(now {total}).")
        q = self.obs0().get('selection')
        if q:
            # Written to the human, whoever's card it is (the "you means" note goes with the quoted card text).
            return self.selection_step(q)
        if s.pending or s.bag:
            if (self.effect_context() or {}).get('several'):
                return 'Choose which triggered ability to resolve first.'
            acts = [a for a in self.actions if a['kind'] in ('resolve', 'resolve_action')]
            if any(a.get('target') is not None for a in acts):
                return 'Choose a target.'
            decline = next((a for a in acts if a.get('skip')), None)
            if decline is not None:
                return sentence(f"You may use {self.trigger_phrase(decline, 0)}")
            instead = next((a for a in acts if a.get('alternative')), None)
            if instead is not None:              # Mamá Imelda - No-Nonsense Ancestor's LET ME THROUGH
                who = self.resolve_parts(instead, 0)[3]
                return f"Resolve {self.trigger_phrase(instead, 0)}, or banish {who or 'it'} instead."
            if acts and all(not a.get('no_target') for a in acts):
                return sentence(f"Resolve {self.trigger_phrase(acts[0], 0)}")     # two copies of one forced trigger
        return None

    def selection_step(self, q):
        P = self.perm_name

        def W(p):
            return self.whose(p, 0)

        kind = q.get('kind') or ''
        op = q.get('operation') or {}
        zo = q.get('zone_owner', q.get('player', 0))
        chosen = q.get('chosen') or q.get('chosen_uids') or []
        if kind == 'look':
            if q.get('stage') == 'take':
                if q.get('take'):
                    return f"Choose a card to put into your hand ({q['take']} more allowed)."
                return 'Look at the cards, then continue.'
            rest = q.get('rest')
            if rest == 'top':
                return 'Put the cards back on top in any order: your first pick becomes the top card.'
            if rest == 'choose_top':
                return 'Choose the card to keep on top; the rest go to the bottom.'
            if rest == 'either':
                return 'Keep the top card on top, or put it on the bottom.'
            return LOOK_BOTTOM
        if kind == 'reveal_take':
            dest = op.get('destination')
            if dest == 'deck_either':
                return 'Choose a card and whether it goes on the top or the bottom of your deck.'
            return {'hand': 'Choose a card to put into your hand.', 'deck_top': 'Choose a card to put on top of your deck.',
                    'play': 'Choose a card to play for free.', 'inkwell': 'Choose a card to put into your inkwell.',
                    'discard': 'Choose a card to put into your discard.'}.get(dest, 'Choose a card.')
        if kind == 'reveal_top_choice':
            if op.get('destination') == 'play':
                return 'You may play the revealed card for free.'
            return 'You may put the revealed card into your hand.'
        if kind == 'reveal_order':
            if op.get('rest') == 'inkwell':
                return 'Put the rest into your inkwell, one at a time.'
            if op.get('rest') == 'discard':
                return 'Put the rest into your discard.'
            return LOOK_BOTTOM
        if kind == 'reveal_partition_ink':
            return 'Choose the card to put into your inkwell, facedown and exerted.'
        if kind == 'reveal_partition_top':
            return 'Choose the card to keep on top; the other goes to the bottom.'
        if kind == 'reveal_place':
            if op.get('rest') == 'top_or_discard':
                return 'Put the revealed card back on top or into the discard.'
            return 'Put the revealed card back on top or on the bottom.'
        if kind == 'reveal_search':
            return 'Choose a matching card to put into your hand, or find nothing.'
        if kind in ('reveal_hand_player', 'reveal_player', 'zone_player', 'choice_player', 'choose_zone_owner'):
            return 'Choose a player.'
        if kind == 'reveal_hand_choice':
            if op.get('discard'):
                return f"Choose a card from {W(zo)} revealed hand to discard."
            return f"Look at {W(zo)} revealed hand."
        if kind == 'reveal_inkwell_look':
            return 'You may look at the cards in your inkwell.'
        if kind == 'reveal_inkwell_take':
            return 'You may return one card from your inkwell to your hand.'
        if kind == 'reveal_name':
            return 'Name a card.'
        if kind == 'reveal_name_pair_character':
            return 'Choose a character.'
        if kind == 'reveal_name_pair_hand':
            return 'Choose a card in your hand to reveal.'
        if kind in ('zone_card', 'zone_transform'):
            owner = q.get('zone_owner', q.get('owner', 0))
            phrase = self.dest_phrase(op.get('destination'), W(owner), q)
            phrase = phrase[0].lower() + phrase[1:]
            text = f"Choose a card from {W(owner)} {op.get('zone') or 'discard'} to {phrase}"
            if kind == 'zone_transform':
                text += f" ({q.get('selected_count', 0)} of {q.get('maximum')} chosen)"
            return text + '.'
        if kind in GROUP_PICKS:
            if q.get('maximum') is None:
                return f"Choose characters ({len(chosen)} chosen)."
            return f"Choose up to {plural(q['maximum'], 'character')} ({len(chosen)} chosen)."
        if kind == 'zone_hand_bottom':
            return 'Choose cards from your hand to put on the bottom of your deck.'
        if kind == 'zone_under_target':
            return 'Choose where the cards go.'
        if kind == 'zone_under_order':
            return f"Put the cards from your discard under {P(q.get('target'))}, one at a time."
        if kind in ('zone_stack_order', 'zone_mass_order', 'order_limbo'):
            if (q.get('destination') or op.get('destination')) == 'top':
                return 'Put them on top in any order: your first pick becomes the top card.'
            return LOOK_BOTTOM
        if kind in ('zone_source_under_target', 'zone_put_under_target', 'zone_put_under_order'):
            return 'Choose the character or location to put it under.'
        if kind == 'zone_source_under_position':
            return f"Choose where in the stack under {P(q.get('target'))} it goes."
        if kind == 'zone_under_to_ink':
            return ('Choose cards from under your characters and locations to put into your inkwell '
                    f"({q.get('selected_count', 0)} chosen).")
        if kind == 'target':
            return 'Choose a target.'
        if kind == 'damage_payment':
            return 'Choose a character to deal damage to.'
        if kind == 'damage_move_each':
            return 'Choose the character that gets the moved damage.'
        if kind == 'damage_replacement':
            options = q.get('options') or [{}]
            return f"{P((options[0] or {}).get('target'))} would take damage: choose which prevention to use."
        if kind == 'heal_amount':
            ref = first_step(q.get('remaining')).get('ref_uid')
            return f"Choose how much damage to remove from {P(ref)} (up to {q.get('maximum')})."
        if kind == 'linked_family':
            if q.get('stage') == 'choose':
                return f"Choose {q.get('maximum')} of your characters ({len(q.get('chosen') or [])} chosen)."
            n = len(q.get('mapping') or {})
            steps = ['Choose the character to return to your hand.', 'Choose the character to put on the bottom of your deck.',
                     'Choose the character to put on top of your deck.']
            return steps[min(n, 2)][:-1] + f" (pick {n + 1} of {len(q.get('chosen') or [])})."
        if kind == 'linked_heal_spread':
            return f"Remove up to {q.get('budget')} more damage, split among your characters."
        if kind == 'optional':
            return 'You may use this effect.'
        if kind == 'pay':
            return f"You may pay {q.get('amount')} ink."
        if kind in ('branch', 'choice_mode'):
            return 'Choose one.'
        if kind == 'choice_optional':
            return f"You may {self.ops_words(op.get('operations'), q, 0)}."
        if kind == 'choice_pay':
            return f"Pay {op.get('amount')} ink, or not."
        if kind == 'choice_discard_or_banish':
            return f"Choose a card to discard, or banish {P(q.get('source'))} instead."
        if kind == 'choice_opponent_discard':
            return 'Choose a card to discard, or refuse.'
        if kind == 'choice_bottom':
            return (f"Put {P(q.get('target'))} on the bottom of your deck, or keep it and let "
                    f"{self.who(q.get('owner'), 0)} draw {op.get('amount')}.")
        if kind == 'choice_refusal_target':
            return 'Choose a character.'
        if kind == 'playrule_reveal_optional':
            return 'You may reveal the top card of your deck.'
        if kind == 'playrule_top':
            if op.get('decline_destination') == 'bottom':
                return 'You may play the revealed card; otherwise it goes to the bottom of your deck.'
            return 'You may play the revealed card; otherwise it goes to your discard.'
        if kind == 'playrule_instruction':
            zones = op.get('zones') or [op.get('zone') or 'hand']
            return f"Choose a card to play from your {' or '.join(zones)}."
        if kind == 'playrule_shift_bottom_cost':
            left = (q.get('count') or 0) - len(q.get('bottom_cards') or [])
            return (f"Put {left} more character card{'s' if left != 1 else ''} from your discard on the bottom of "
                    f"your deck to pay for {self.card_name(q.get('announced_card'))}.")
        if kind == 'playrule_singer_move':
            return f"You may move the singers to {P(q.get('location'))}."
        if kind == 'applied_target':
            return 'Choose a character.'
        if kind == 'applied_ready_cap':
            return (f"You can ready only {q.get('maximum')} of your characters: choose which "
                    f"({len(q.get('chosen') or [])} chosen).")
        if kind in ('move_location', 'move_group_location', 'move_many_location'):
            return 'Choose a location to move to.'
        if kind.startswith('move_'):
            return 'Choose a character to move.'
        if kind == 'ink_drop_replacement':
            return 'You would get an ink drop: you may put the top card of your deck into your inkwell instead.'
        if kind == 'discard':
            return f"Choose {plural(q.get('amount'), 'card')} to discard."
        if kind == 'discard_payment':
            return 'Choose a card to discard.'
        if kind == 'player_draw':
            if op.get('side') == 'any':
                return f"Choose a player to draw {plural(op.get('amount', 1), 'card')}."
            return f"Choose whether to draw {plural(op.get('amount', 1), 'card')}."
        if kind == 'recover':
            place = q.get('destination') or 'hand'
            return f"Choose a card from {W(zo)} discard to put into {W(zo)} {place}."
        if kind == 'play_free':
            return f"Choose a card from your {q.get('zone') or 'hand'} to play for free."
        if kind == 'put_hand_under':
            return f"Choose a card from your hand to put under {P(q.get('source'))}."
        return None

    def end_blocked(self, result):
        """Why End turn is missing: a Reckless character must challenge, an Adventurous one must quest."""
        E, s = self.engine, self.state
        if (self.opening or s.winner is not None or actor(s) != 0 or result['interaction']['mode'] != 'main'
                or any(a['kind'] == 'end' for a in self.actions)):
            return None
        reckless, adventurous = [], []
        for a in self.actions:
            uid = a.get('source')
            _, b = E.find(s, uid) if uid is not None else (None, None)
            if b is None:
                continue
            if a['kind'] == 'challenge' and 'Reckless' in E.keywords(s, b) and uid not in reckless:
                reckless.append(uid)
            if a['kind'] == 'quest' and 'Adventurous' in E.keywords(s, b) and uid not in adventurous:
                adventurous.append(uid)
        parts = []
        if reckless:
            verb = 'is' if len(reckless) == 1 else 'are'
            parts.append(f"{and_join([self.perm_name(u) for u in reckless])} {verb} Reckless and must challenge while able")
        if adventurous:
            verb = 'is' if len(adventurous) == 1 else 'are'
            parts.append(f"{and_join([self.perm_name(u) for u in adventurous])} {verb} Adventurous and must quest while able")
        text = "You can't end your turn yet: " + '; '.join(parts) + '.' if parts else "You can't end your turn yet."
        return {'text': text, 'uids': sorted(set(reckless + adventurous))}

    def hand_costs(self, result):
        """What each card in the human's hand costs right now (discounts included), for the 'needs N ink' hint."""
        E, s = self.engine, self.state
        if self.opening or s.winner is not None or actor(s) != 0 or s.active != 0 or result['interaction']['mode'] != 'main':
            return None
        return [E.play_cost(s, E.cards[str(cid)]) for cid in s.players[0].hand]

    # --- moves -------------------------------------------------------------------------------------------------
    def bot_action(self, actions):
        if self.pilot is None:
            return choose_action(self.engine.cards, self.engine.observation(self.state, 1), actions, self.rng)
        try:
            return super().bot_action(actions)
        except ValueError as exc:
            if self.mode in AZ_LABELS:
                self.error = str(exc)
            raise

    def starting_effect(self, before, action, seat):
        """What a move starts resolving, read before the step: a bag trigger, the pending card, an
        activated ability or a challenge. All public (the bag and pending are in every observation)."""
        E = self.engine
        k = action['kind']
        try:
            if k == 'resolve':
                entry = before.bag[action['index']]
            elif k == 'resolve_action':
                entry = before.pending[0]
            elif k == 'activate':
                _, b = E.find(before, action['source'])
                effect = E.abilities(before, b)[action['effect']]
                return {'card': str(b.card), 'owner': seat, 'text': flat(effect.get('source_text'))}
            elif k == 'challenge':
                _, b = E.find(before, action['source'])
                names = [perm_name(E, before, action.get(x), self.names[1]) for x in ('source', 'target')]
                return {'card': str(b.card), 'owner': seat, 'text': f"{names[0]} challenges {names[1]}"}
            else:
                return None
        except (IndexError, KeyError, TypeError, AttributeError):
            return None
        card = str(entry['card']) if entry.get('card') is not None else None
        src = entry.get('source')
        return {'card': card, 'owner': entry.get('controller', seat),
                'text': tm.effect_text(E, entry.get('effect'), card)[0],
                # The selection_origin of a choice this entry's own effect opens (its source permanent, else its
                # controller): apply() compares it with the choice that actually opened (F05).
                'origin': ('source', src) if src is not None else ('chooser', entry.get('controller', seat))}

    def rename_bot_move(self, move, action, before):
        """The bot's resolution plays and discards, named from the move's own public events (the label was
        written before the card was public: 'Play a card for free')."""
        E, k = self.engine, action['kind']
        if k in BOT_PLAY_KINDS and move.get('card') in E.cards:
            label = E.cards[move['card']]['label']
            if label not in move['text']:
                bases = action.get('sources') or ([action['source']] if action.get('source') is not None else [])
                shifted = (k == 'shift_variant' or action.get('method') in ('shift', 'shift_variant', 'shift_bottom_cost')
                           or action.get('shift_method'))
                if bases and shifted:
                    move['text'] = f"Shift {label} onto " + and_join([perm_name(E, before, u, self.names[1]) for u in bases])
                else:
                    move['text'] = f"Play {label}"
                if action.get('exerted'):
                    move['text'] += ', exerted'
        if k in BOT_DISCARD_KINDS:
            gone = [ev for ev in move['events'] if ev['event'] == 'discarded' and ev.get('card')]
            if gone:
                move['text'] = 'Discard ' + ', '.join(tm.name_of(E, ev['card']) for ev in gone)
                if any(ev.get('player') == 0 for ev in gone):
                    move['text'] += ' from your hand'

    def apply(self, action, seat):
        self._forget()
        before = self.state
        label = self.label(action, seat)
        start = self.starting_effect(before, action, seat)
        CheckpointTable.apply(self, action, seat)
        if self.mode in AZ_LABELS:
            self.pilot.record(before, self.state, action, seat)
            if self.state.winner is not None:
                self.pilot.close()
        self.played.append([seat, action])
        move = tm.record(self.engine, before, self.state, action, seat, label, len(self.moves) + 1, self.names)
        if seat == 1:
            self.rename_bot_move(move, action, before)
        self.moves.append(move)
        if not (self.state.selection or self.state.singing):
            self.opener = None
        elif not (before.selection or before.singing):
            q = self.state.selection
            if start and start.get('origin') and q and self.selection_origin(q) != start['origin']:
                # The move finished its own trigger and the engine moved on to a different choice in the same step
                # (your ready cap as the bot's last end-of-turn trigger resolves or is declined, a challenge's
                # damage choice after its trigger): that choice is not the trigger's (F05).
                self.opener = None
            else:
                self.opener = start or {'card': move['card'], 'owner': seat, 'text': ''}
        elif (before.selection and self.state.selection
              and self.selection_origin(before.selection) != self.selection_origin(self.state.selection)):
            # One effect's choice handed straight to another's (the bot's Piglet heal, then your start-of-turn
            # ready cap): drop the old effect rather than quote it over the new choice (F05).
            self.opener = start

    @staticmethod
    def selection_origin(q):
        """Which effect an open selection belongs to, as far as public data shows: its source permanent,
        or, for a selection with no source permanent, who makes the choice."""
        if q.get('source') is not None:
            return ('source', q['source'])
        return ('chooser', q.get('owner', q.get('player')))

    def card_def(self, cid):
        return {k: self.engine.cards[cid].get(k) for k in CARD_FIELDS} | {'image': self.images.get(cid)}

    def add_move_cards(self, cards, moves):
        def add(cid):
            if isinstance(cid, str) and cid in self.engine.cards and cid not in cards:
                cards[cid] = self.card_def(cid)
        for m in moves:
            add(m.get('card'))
            add((m.get('ability') or {}).get('card'))
            for ev in m['events']:
                add(ev.get('card'))
            self.add_view_cards(add, m['after'])
        return add

    @staticmethod
    def add_view_cards(add, view):
        for side in view['sides']:
            add(side['discard_top'])
            add(side.get('deck_top'))
            for b in side['board']:
                add(b['card'])
                for u in b.get('under_cards') or []:
                    add(u)

    def snapshot(self):
        """The table for the page. Beyond mobile/server.py's snapshot (planner/web/table.js reads these;
        every field is computed from the human's observation or public state):

        context      the effect being decided: {card, owner, ability, text, step, chosen} or None
        prompt       "<Your|Planner's> <card>: <text>" while a context is open
        end_blocked  {text, uids} when End turn is withheld (Reckless / Adventurous), else None
        hand_costs   the current cost of each card in the human's hand (main mode), else None
        actions[i]   label (unique per `same`), choice_card (the card it really picks), choice_text,
                     same (16 hex: equal = identical result), hand_index, subject, payment, move_discounts
        view/moves   board rows carry under_cards (faceup ids, None facedown); sides carry ink_drops and
                     deck_top (only while public); moves name reveals, named cards and the played card
        """
        self._forget()
        result = super().snapshot()
        E, s = self.engine, self.state
        # The current and previous two turns; older moves come from /api/moves.
        result['moves'] = [m for m in self.moves[-120:] if m['turn'] >= s.turn - 2]
        result['move_count'] = len(self.moves)
        result['first_player'] = self.first
        result['names'] = self.names
        result['mode'] = self.mode
        result['view'] = tm.view(E, s)
        add = self.add_move_cards(result['cards'], result['moves'])
        live = bool(self.actions) and not self.opening and actor(s) == 0
        q = (self.obs0().get('selection') or {}) if live else {}
        if live:
            for v, a in zip(result['actions'], self.actions):
                if a['kind'] == 'challenge':
                    preview = tm.challenge_preview(E, s, a)
                    if preview:
                        v['preview'] = preview
                c = self.chosen_card(a)
                if c is KEEP:
                    c = v.get('choice_card')            # presentation.action_view's card
                v['choice_card'] = c if isinstance(c, str) and c in E.cards else None
                pay = self.turn_payment(a)
                if pay is not None:
                    v['payment'] = pay
                elif a['kind'] == 'vm_playrule' and q.get('kind') == 'playrule_top':
                    pay = self.play_payment(a, v.get('choice_card')) if v.get('choice_card') else None
                    if pay is not None:
                        v['payment'] = pay
                    else:
                        v.pop('payment', None)       # payment_view priced the hand card at this index
                if 'move_discounts' in a:
                    v['move_discounts'] = list(a['move_discounts'])
                v['hand_index'] = self.hand_index(a)
                v['subject'] = self.subject_uid(a)
                v['choice_text'] = self.choice_text(a, v.get('choice_card'))
                v['same'] = self.same_key(a, v)
                if a['kind'] in ('resolve', 'resolve_action'):
                    # Which trigger the choice belongs to ("Gurgi - Apple Lover's Happy Day"): the page picks the
                    # trigger first when the amounts of several triggers are offered together.
                    v['trigger'] = self.trigger_phrase(a, 0)
                    v['_trigger_key'] = self.bag_key_text(a.get('index')) if a['kind'] == 'resolve' else 'pending'
                add(v.get('choice_card'))
            self.dedupe(result['actions'])
        self.add_view_cards(add, result['view'])
        if s.winner is not None:
            result['reveal'] = [[str(c) for c in p.hand] for p in s.players]
            for hand in result['reveal']:
                for cid in hand:
                    add(cid)
        context = self.decision_context()
        result['context'] = context
        if context:
            add(context['card'])
            if context['card']:
                whose = 'Your' if context['owner'] == 0 else f"{self.names[1]}'s"
                result['prompt'] = f"{whose} {self.card_name(context['card'])}" + (
                    f": {context['text']}" if context['text'] else '')
            elif context['text']:
                result['prompt'] = context['text']
            elif s.selection:
                result['prompt'] = 'Make a choice to finish resolving this effect.'
            elif s.singing:
                result['prompt'] = 'Choose the characters who sing together.'
            else:
                result['prompt'] = 'Resolve the next card or triggered ability.'
        result['end_blocked'] = self.end_blocked(result)
        result['hand_costs'] = self.hand_costs(result)
        if live and q.get('kind') == 'playrule_top' and q.get('player') == 0:
            top = self.revealed_top(q, self.obs0())
            if top and isinstance(result['observation'].get('selection'), dict):
                result['observation']['selection']['visible_cards'] = [top]
                add(top)
        if self.mode in AZ_LABELS:
            result['public_open_decklists'] = [
                {'seat': seat, 'label': 'Your deck' if seat == 0 else 'T7-same deck',
                 'cards': [{'id': c, 'count': n} for c, n in sorted(Counter(self.decks[seat]).items())]}
                for seat in (0, 1)]
            for deck in result['public_open_decklists']:
                for card in deck['cards']:
                    result['cards'].setdefault(card['id'], self.card_def(card['id']))
        return result


class PlannerApp(CheckpointApp):
    def __init__(self):
        App.__init__(self)          # no checkpoint library: this server never reads training state
        # Pictures downloaded by `python3 -B -m planner.art` are served from this Mac.
        self.images = {cid: art.local(url) for cid, url in self.images.items()}

    def create(self, payload):
        old = self.games.get(payload.get('rematch_of')) if payload.get('rematch_of') else None
        mode = old.mode if isinstance(old, PlannerTable) else payload.get('opponent', 'az_random')
        if mode not in LABELS:
            raise ValueError('Choose an available opponent.')
        colors = payload.get('colors', ['Amber', 'Amethyst'])
        text = '' if old else payload.get('deck', '')
        if (not isinstance(colors, list) or len(colors) != 2 or len(set(colors)) != 2
                or any(color not in COLORS for color in colors)):
            raise ValueError('Choose two different ink colors.')
        if not isinstance(text, str):
            raise ValueError('Paste a deck list as text.')
        first = payload.get('first', 'you')
        first = {'you': 0, 'bot': 1}.get(first, secrets.randbelow(2) if first == 'random' else 0)
        decks = old.decks if isinstance(old, PlannerTable) else None
        bot_deck, origin = None, getattr(old, 'deck_origin', None)
        if mode == 'az_discovery' and not old:
            choices = discovery_choices(self.engine)
            did = payload.get('discovery_deck')
            chosen = next((d for d in choices if d['id'] == did), None)
            if chosen is None:
                raise ValueError('Choose one of the saved discovery decks.')
            bot_deck = [c['id'] for c in chosen['cards'] for _ in range(c['count'])]
            origin = {'kind': 'discovery', 'deck_id': chosen['id'], 'label': chosen['label'],
                      **chosen['origin']}
        table = PlannerTable(self.engine, self.images, colors, mode, text, first, decks, bot_deck, origin)
        with self.lock:
            for gid, stale in list(self.games.items()):
                if time.time() - stale.touched > 86400:
                    if isinstance(stale, PlannerTable):
                        stale.close()
                    del self.games[gid]
            if len(self.games) >= 32:
                table.close()
                raise ValueError('Too many open tables. Finish an existing game first.')
            gid = secrets.token_urlsafe(20)
            self.games[gid] = table
        return gid, table


class PlannerHandler(CheckpointHandler):
    def _file(self, path, ctype):
        data = path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', ctype + ('; charset=utf-8' if ctype.startswith('text') else ''))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path
        if path == '/' and self.authorized():
            self._file(WEB / 'index.html', 'text/html')
            return
        if path in WEB_FILES or path == '/classic' or path.startswith('/art/') or path in ('/api/opponents', '/api/moves', '/api/discovery-decks'):
            if not self.authorized():
                self.respond(403, {'error': 'Open your private play link.'})
                return
        if path in WEB_FILES:
            name, ctype = WEB_FILES[path]
            self._file(WEB / name, ctype)
            return
        if path == '/classic':
            self._file(RUNTIME / 'assets' / 'classic.html', 'text/html')
            return
        if path.startswith('/art/'):
            name = path[len('/art/'):]
            file = art.ART / name
            if not art.NAME.match(name) or not file.is_file():
                self.respond(404, {'error': 'Not found'})
                return
            data = file.read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', art.TYPES[name.rsplit('.', 1)[1].lower()])
            self.send_header('Cache-Control', 'private, max-age=604800')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == '/api/opponents':
            self.respond(200, {'opponents': [{'id': k, 'label': v} for k, v in LABELS.items()]})
            return
        if path == '/api/discovery-decks':
            try:
                self.respond(200, {'decks': discovery_choices(self.server.app.engine), 'note': DISCOVERY_NOTE})
            except ValueError as exc:
                self.respond(200, {'decks': [], 'note': DISCOVERY_NOTE, 'error': str(exc)})
            return
        if path == '/api/moves':
            q = parse_qs(url.query)
            table = self.server.app.games.get(q.get('id', [''])[0])
            if not isinstance(table, PlannerTable):
                self.respond(404, {'error': 'This table is no longer available.'})
                return
            try:
                since = int(q.get('since', ['0'])[0])
            except ValueError:
                since = 0
            with table.lock:
                moves = [m for m in table.moves if m['n'] > since]
                cards = {}
                table.add_move_cards(cards, moves)
            self.respond(200, {'moves': moves, 'cards': cards})
            return
        super().do_GET()

    def do_POST(self):
        route = urlsplit(self.path).path
        if route not in ('/api/mulligan', '/api/flag'):
            super().do_POST()
            return
        if not self.authorized():
            self.respond(403, {'error': 'Reopen your private play link.'})
            return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host') and not self.allowed_origin(origin):
            self.respond(403, {'error': 'Origin mismatch.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 24000:
                raise ValueError('Request is too large or empty.')
            payload = json.loads(self.rfile.read(size))
            table = self.server.app.games.get(payload.get('id'))
            if table is None:
                self.respond(404, {'error': 'Table expired. Start a new game.'})
                return
            with table.lock:
                table.touched = time.time()
                if route == '/api/mulligan':
                    if payload.get('revision') != table.revision or not table.opening:
                        self.respond(409, {'error': 'The table changed. Refresh before choosing again.'})
                        return
                    indices = payload.get('indices', [])
                    if not isinstance(indices, list) or any(type(i) is not int for i in indices):
                        raise ValueError('Invalid opening selection.')
                    table.finish_opening(indices)
                    self.respond(200, table.snapshot())
                    return
                n = payload.get('n')
                if not isinstance(table, PlannerTable) or type(n) is not int or not 1 <= n <= len(table.moves):
                    raise ValueError('Choose a move to flag.')
                note = str(payload.get('note', ''))[:500]
                FLAGS.mkdir(parents=True, exist_ok=True)
                row = {'saved_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'mode': table.mode, 'seed': table.seed,
                       'first_player': table.first, 'decks': table.decks, 'mulligan': table.mulligan,
                       'mulligans': [table.mulligan, table.bot_mulligan], 'opponent': table.opponent_info,
                       'actions': table.played[:n], 'move': table.moves[n - 1], 'note': note,
                       'catalog': table.engine.catalog['catalog_sha256'][:12]}
                with open(FLAGS / 'flags.jsonl', 'a') as f:
                    f.write(json.dumps(row, default=str) + '\n')
                self.respond(200, {'saved': True, 'count': sum(1 for _ in open(FLAGS / 'flags.jsonl'))})
        except (ValueError, KeyError, TypeError) as exc:
            self.respond(400, {'error': str(exc)})


def prepare_assets(destination):
    """The phone client (served at /classic), with the opponent picker relabelled for this server."""
    import build
    destination.mkdir(parents=True, exist_ok=True)
    for name in ['style.css', 'icon.svg', 'manifest.webmanifest', 'interaction.js']:
        (destination / name).write_bytes((MOBILE / name).read_bytes())
    (destination / 'classic.html').write_bytes((MOBILE / 'index.html').read_bytes())
    (destination / 'index.html').write_bytes((MOBILE / 'index.html').read_bytes())
    picker = (MOBILE / 'checkpoint_ui.js').read_text()
    old = ("[['neural','Neural · latest checkpoint'],['pps','Program search · latest checkpoint'],"
           "['voyager','Voyager · latest checkpoint'],['practice','Practice bot']]")
    if old not in picker:
        raise RuntimeError('The phone client changed; update planner/play_server.py.')
    picker = picker.replace(old, json.dumps([[k, v] for k, v in LABELS.items() if k not in ('az_random', 'az_discovery')]).replace('"', "'"))
    picker = picker.replace('Each new game loads the latest checkpoint. Your current opponent stays fixed for the match.',
                            'T7-same uses Rust search and a copy of your deck in this classic view. This web preview may forget earlier reveals. Your opponent stays fixed for the match.')
    picker = picker.replace("$('start').before(label,select,hint);",
                            "const tableLink=document.createElement('a');tableLink.href='/';tableLink.textContent='Open the table with random or evolved opponents';$('start').before(label,select,hint,tableLink);")
    # Some pinned models have no comparable lifetime training-game count.
    picker = picker.replace('${table.opponent.training_games.toLocaleString()} training games · ',
                            '${Number.isFinite(table.opponent.training_games) ? table.opponent.training_games.toLocaleString() + " training games · " : ""}')
    public = build.public_catalog()
    for card in public['cards']:
        card['image'] = art.local(card.get('image'))
    catalog = 'window.PlayCatalog=' + json.dumps(public, ensure_ascii=False, separators=(',', ':')) + ';\n'
    bundle = 'window.PlaytestBackend=null;\nwindow.PlaytestAgents=null;\n' + catalog
    bundle += '\n'.join((MOBILE / name).read_text() for name in
                        ['effects.js', 'interaction.js', 'decks.js', 'playtable.js', 'builder.js', 'agents.js'])
    (destination / 'app.js').write_text(bundle + '\n' + picker)
    # The new table loads the card catalog (names, costs, art links) from here.
    (destination / 'catalog.js').write_text(catalog)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port', type=int, default=8770)
    a = ap.parse_args()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    os.chmod(RUNTIME, 0o700)
    private = RUNTIME / 'private.json'
    if not private.exists():
        private.write_text(json.dumps({'key': secrets.token_urlsafe(24)}))
        os.chmod(private, 0o600)
    prepare_assets(RUNTIME / 'assets')
    WEB_FILES['/catalog.js'] = (str(RUNTIME / 'assets' / 'catalog.js'), 'text/javascript')
    app = PlannerApp()
    app.key = json.loads(private.read_text())['key']
    mobile_server.ROOT = RUNTIME / 'assets'      # this process only
    httpd = ThreadingHTTPServer(('127.0.0.1', a.port), PlannerHandler)
    httpd.app = app
    httpd.allowed_origins = set()
    print(f'Planner play ready: http://localhost:{a.port}/  (on this Mac)', flush=True)
    httpd.serve_forever()


if __name__ == '__main__':
    main()
