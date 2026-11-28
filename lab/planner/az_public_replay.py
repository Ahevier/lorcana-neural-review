"""Observation-only anchors for replaying completed public human actions.

These are reconstruction evidence, never a request for the bot to choose the
human's move. Unsupported private choices invalidate the anchor. The native
bridge must verify the resulting observed position before using its policy.
"""
from copy import deepcopy

from planner.guest_match import state_view, public_move

# These fields identify public permanents, never positions in a private hand.
_UID_FIELDS = ('source', 'target', 'to_target', 'subject', 'location', 'to')
_KINDS = frozenset({'play', 'ink', 'quest', 'challenge', 'move', 'end',
                    'resolve', 'resolve_action', 'vm_choice_target',
                    'vm_player_draw', 'vm_choice_pay', 'vm_optional'})
_PUBLIC_FLAGS = ('accept', 'pay', 'skip', 'player', 'exerted')


def _settled(s):
    return (s.active == 0 and s.phase == 'main' and not s.selection
            and not s.pending and not s.bag and not s.resolving_card
            and not s.action_queue and not s.entry_queue and not getattr(s, 'singing', None))


def _public_uids(view):
    return {b['uid'] for p in view['players'] for b in p.get('board', [])}


def _descriptor(E, before, after, action, first):
    kind = action.get('kind')
    if kind not in _KINDS:
        return None
    bview, aview = state_view(E, before, 1, first), state_view(E, after, 1, first)
    public_uids = _public_uids(bview) | _public_uids(aview)
    result = {'kind': kind}
    if kind in ('play', 'ink'):
        # In these two actions the chosen card has actually become public.
        # public_move returns a named card only for the turn action's source.
        card = public_move(E, before, after, action, 0, 1, 0).get('card')
        if not isinstance(card, str) or not card:
            return None
        result['card'] = card
    for key in _UID_FIELDS:
        value = action.get(key)
        if value is None:
            continue
        if type(value) is not int or value not in public_uids:
            return None
        result[key] = value
    for key in _PUBLIC_FLAGS:
        if key in action:
            value = action[key]
            if key == 'player':
                if type(value) is not int or value not in (0, 1):
                    return None
            elif key == 'pay':
                if type(value) not in (int, bool) or value < 0:
                    return None
            elif type(value) is not bool:
                return None
            result[key] = value
    if kind in ('resolve', 'resolve_action'):
        # The announced source is public. Its ordinal is not a hand index and
        # is deliberately replaced with explicit source identity.
        entries = before.pending if before.pending else before.bag
        index = action.get('index')
        if type(index) is not int or not 0 <= index < len(entries):
            return None
        source = (bview['pending'] if before.pending else bview['bag'])[index]
        result.setdefault('skip', bool(action.get('skip', False)))
        result.setdefault('accept', not result['skip'])
        result['resolving_source'] = {'uid': source.get('source'), 'card': source.get('card'),
                                      'text': source.get('text', ''),
                                      'controller': source.get('controller')}
    if kind == 'vm_choice_target' and 'target' not in result:
        return None
    if kind == 'vm_player_draw' and ('accept' not in result or 'player' not in result):
        return None
    return result, bview, aview


class PublicReplay:
    """Keep a small, redacted, verified-by-the-consumer public replay candidate."""
    def __init__(self, engine, first_player, max_steps=16):
        self.engine, self.first, self.max_steps = engine, first_player, max_steps
        self.clear()

    def clear(self):
        self.anchor, self.steps = None, []

    def record(self, before, after, action, seat):
        if seat != 0:
            self.clear()
            return
        settled = _settled(before)
        described = _descriptor(self.engine, before, after, action, self.first)
        if described is None:
            self.clear()
            return
        descriptor, bview, aview = described
        if settled:
            self.anchor, self.steps = {'state': bview}, []
        step = {'seat': 0, 'action': descriptor, 'after': aview}
        if self.anchor is not None:
            self.steps.append(step)
            if len(self.steps) > self.max_steps:
                self.clear()
        return deepcopy(step)

    def snapshot(self):
        return deepcopy({'anchor': self.anchor, 'steps': self.steps}) if self.anchor and self.steps else None
