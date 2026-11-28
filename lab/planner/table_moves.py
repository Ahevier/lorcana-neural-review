"""What each move did, in a form the play page can caption and animate.

After every action the play server records one "move": the action, a public
caption, the engine's own history events for that action (who challenged whom,
damage amounts, banishes, quests, draws), lore and ink totals, and both boards
afterwards. The page renders each move's board in turn, so a whole bot turn can
be replayed step by step.

Privacy: a move never carries a hidden card. For the bot (seat 1), cards drawn, cards
looked at, cards an ability puts into its inkwell, and its hand stay unnamed; only cards
that are public by the rules are named: on the board, played, sung, discarded, revealed,
and the card it inks as its turn action, which rule 4.2.1.1 reveals to all players.
Board rows name only faceup cards under a permanent, and a deck's top card only while a
rule makes it public (Roz - Always Watching).
"""
import re

BOT = 1
# Still read by planner/guest_match.py; the play server's labels no longer use it.
PUBLIC_LABEL_KINDS = {'play', 'shift', 'sing', 'begin_singing', 'quest', 'challenge', 'activate', 'boost',
                      'move', 'end', 'resolve', 'resolve_action', 'vm_target', 'vm_branch', 'choose_singer',
                      'finish_singing', 'discard_choice', 'vm_play_free', 'vm_heal_amount'}
# Moves that put a card into play. Their card is the one this move's own public 'played' event
# names: their index can point into the discard, the deck or under a card, not the hand.
PLAYED_KINDS = {'play', 'shift', 'sing', 'vm_play_free', 'vm_playrule', 'vm_reveal_play', 'play_rule',
                'shift_variant'}
# History events kept for the page. Unlisted kinds are dropped.
EVENT_KINDS = {'played', 'exerted', 'readied', 'quested', 'challenges', 'challenged', 'damage', 'healed',
               'banished', 'banished_in_challenge', 'leaves', 'draw', 'moved', 'discarded', 'inked',
               'discard_entered', 'sung', 'sings', 'chosen', 'returned', 'gain_lore', 'lore_gained'}
# Events whose card is public even without a board uid.
PUBLIC_ZONE_EVENTS = {'discard_entered', 'discarded', 'played', 'sung', 'sings'}
KEEP_FIELDS = ('event', 'player', 'uid', 'card', 'amount', 'by_uid', 'other_uid', 'location', 'destination',
               'origin', 'victim_uid')
SMALL_WORDS = {'a', 'an', 'and', 'as', 'at', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'with'}


def ability_name(text):
    """'STROKE OF LUCK Once during your turn...' -> 'Stroke of Luck'; keyword reminders give None."""
    words = []
    for w in (text or '').split():
        letters = [c for c in w if c.isalpha()]
        if letters and all(c.isupper() for c in letters):
            words.append(w)
        else:
            break
    if sum(c.isalpha() for w in words for c in w) < 3:
        return None
    out = []
    for i, w in enumerate(words):
        low = w.lower()
        if i and low in SMALL_WORDS:
            out.append(low)
            continue
        j = next((k for k, c in enumerate(low) if c.isalpha()), None)
        out.append(low if j is None else low[:j] + low[j].upper() + low[j + 1:])
    return ' '.join(out).strip(' —-') or None


KEYWORD_REMINDER = re.compile(r"([A-Z][a-z]+(?: [A-Z][a-z]+)*)(?: \+?\d+)? \(")


def trigger_name(text):
    """What a triggered ability is called: its printed name ('Stroke of Luck'), or, for a keyword that triggers,
    the keyword itself ('Support (Whenever this character quests, ...)' -> 'Support', Vanish)."""
    text = ' '.join((text or '').split())
    name = ability_name(text)
    if name:
        return name
    m = KEYWORD_REMINDER.match(text)
    return m.group(1) if m else None


def effect_text(E, effect, card):
    """(text, name) of a bag or pending effect, its text flattened. The engine queues a Support trigger with no
    printed text: it is named by its keyword, and its text is the keyword's reminder on the card."""
    text = ' '.join(((effect or {}).get('source_text') or '').split())
    if text:
        return text, trigger_name(text)
    ops = (effect or {}).get('operations') or []
    first = ops[0] if ops else {}
    if first.get('op') == 'modify' and first.get('source_strength'):
        full = ' '.join((E.cards.get(str(card), {}).get('source_text') or '').split())
        m = re.search(r'Support \([^()]*\)', full)
        return (m.group(0) if m else 'Support'), 'Support'
    return '', None


def name_of(E, cid):
    return E.cards.get(str(cid), {}).get('label', 'a card')


def short_name(E, cid):
    return name_of(E, cid).split(' - ')[0]


def board_view(E, s, seat):
    out = []
    for b in s.players[seat].board:
        c = E.cards[str(b.card)]
        row = {'uid': b.uid, 'card': str(b.card), 'ready': b.ready, 'dry': b.dry, 'damage': b.damage,
               'location': b.location, 'under': len(b.under),
               # One entry per card under it, in engine order: faceup cards are named, facedown ones are None.
               'under_cards': [str(u['card']) if u['faceup'] else None for u in b.under], 'type': c['type']}
        if c['type'] in ('Character', 'Location'):
            row.update(strength=E.stat(b, 'strength', s), willpower=E.stat(b, 'willpower', s),
                       lore=E.stat(b, 'lore', s), keywords=sorted(E.keywords(s, b)))
        out.append(row)
    return out


def side_view(E, s, seat):
    p = s.players[seat]
    return {'lore': p.lore, 'ink': len(p.inkwell), 'ready_ink': p.ready_ink, 'ink_drops': p.ink_drops,
            'hand': len(p.hand), 'deck': len(p.deck),
            # Public only while a rule turns the top card face up (Roz - Always Watching).
            'deck_top': str(p.deck[0]) if p.deck and E.public_deck_top(s, seat) else None,
            'discard': len(p.discard),
            'discard_top': str(p.discard[-1]) if p.discard else None, 'board': board_view(E, s, seat)}


def view(E, s):
    return {'turn': s.turn, 'active': s.active, 'winner': s.winner,
            'sides': [side_view(E, s, 0), side_view(E, s, 1)]}


def new_history(before, after):
    if after.turn == before.turn and len(after.history) >= len(before.history):
        return after.history[len(before.history):]
    return list(after.history)          # the turn passed: start-of-turn events of the new turn


def public_events(rows):
    out = []
    for r in rows:
        kind = r.get('event')
        if kind not in EVENT_KINDS:
            continue
        ev = {k: r[k] for k in KEEP_FIELDS if r.get(k) is not None}
        if 'card' in ev:
            ev['card'] = str(ev['card'])
            hidden_zone = r.get('uid') is None and kind not in PUBLIC_ZONE_EVENTS
            if hidden_zone and r.get('player') == BOT:
                del ev['card']
        out.append(ev)
    return out


def hand_card(s, action, seat):
    """The card a turn action takes from the mover's hand (or discard: Moana - Curious Explorer's ink).

    record() uses it only for 'ink' and 'begin_singing' (both reveal the card); every play kind takes
    its card from its own 'played' event (PLAYED_KINDS). planner/guest_match.py still calls it for
    plays, so a play-for-free reads the zone its selection names: its index is not a hand index when
    the card comes from the discard."""
    i = action.get('index')
    k = action['kind']
    if k in ('ink', 'play', 'shift', 'sing', 'begin_singing', 'vm_play_free') and isinstance(i, int):
        if k == 'vm_play_free':
            name = (s.selection or {}).get('zone') or 'hand'
        else:
            name = 'discard' if action.get('zone') == 'discard' else 'hand'
        if name not in ('hand', 'discard'):
            return None
        zone = getattr(s.players[seat], name)
        if 0 <= i < len(zone):
            return str(zone[i])
    return None


def revealed_events(before, after, action, seat, own=None):
    """Public reveals and named cards of this move, from the engine's public event log (append-only;
    the engine logs a 'reveal' only when every player sees the card). Copper - Hound Pup's revealed
    hand, a deck top shown by an ability, the bot's revealed take: all public. The mover's reveal of the
    move's own card (`own`: the card a turn-action ink, a Sing Together or a play names) is left out: the move
    already names and animates that card."""
    old, new = before.public_events, after.public_events
    if len(new) < len(old):
        return []
    if own is None and action['kind'] == 'ink':
        own = hand_card(before, action, seat)
    out = []
    for e in new[len(old):]:
        kind = e.get('event')
        if kind == 'reveal' and e.get('card') is not None and e.get('player') in (0, 1):
            card = str(e['card'])
            if own is not None and e['player'] == seat and card == own and (
                    action['kind'] in PLAYED_KINDS or action['kind'] in ('ink', 'begin_singing')):
                continue
            out.append({'event': 'reveal', 'player': e['player'], 'card': card})
        elif kind == 'name_card' and e.get('name') and e.get('player') in (0, 1):
            out.append({'event': 'named', 'player': e['player'], 'name': str(e['name'])})
    return out


def ability_info(E, s, action):
    k = action['kind']
    try:
        if k == 'resolve':
            entry = s.bag[action['index']]
        elif k == 'resolve_action' and s.pending:
            entry = s.pending[0]
        elif k == 'activate':
            _, b = E.find(s, action['source'])
            eff = E.abilities(s, b)[action['effect']]
            entry = {'card': b.card, 'effect': eff}
        else:
            return None
    except (IndexError, KeyError, TypeError):
        return None
    card = str(entry.get('card')) if entry.get('card') is not None else None
    flat, name = effect_text(E, entry.get('effect'), card)       # card text wraps mid-sentence; rejoined
    return {'card': card, 'name': name, 'text': flat[:240]}


def summarize(E, events, uid_names, lore_delta, seat_names):
    bits = []
    # What was named and revealed comes first: "You name “Hercules - True Hero”", "Planner reveals A, B, C".
    revealed = {}
    for ev in events:
        if ev['event'] == 'named':
            p = ev.get('player', 0)
            bits.append(f"{seat_names[p]} name{'s' if p else ''} “{ev.get('name', '')}”")
        elif ev['event'] == 'reveal' and ev.get('card'):
            revealed.setdefault(ev.get('player', 0), []).append(name_of(E, ev['card']))
    for p, names in revealed.items():
        bits.append(f"{seat_names[p]} reveal{'s' if p else ''} {', '.join(names)}")
    damage, banished = {}, []
    for ev in events:
        if ev['event'] == 'damage' and ev.get('uid') is not None:
            damage[ev['uid']] = damage.get(ev['uid'], 0) + ev.get('amount', 0)
        elif ev['event'] == 'banished' and ev.get('uid') is not None:
            banished.append(ev['uid'])
        elif ev['event'] == 'healed' and ev.get('uid') is not None:
            bits.append(f"{uid_names.get(ev['uid'], 'a character')} heals {ev.get('amount', 0)}")
        elif ev['event'] == 'draw':
            seat = ev.get('player', 0)
            bits.append(f"{seat_names[seat]} {'draw' if seat == 0 else 'draws'} a card")
    for uid, amount in damage.items():
        if amount:
            bits.append(f"{uid_names.get(uid, 'a character')} takes {amount}")
    for uid in banished:
        bits.append(f"{uid_names.get(uid, 'a character')} is banished")
    for seat, d in enumerate(lore_delta):
        if d:
            verb = ('gain' if d > 0 else 'lose') + ('' if seat == 0 else 's')
            bits.append(f"{seat_names[seat]} {verb} {abs(d)} lore")
    # Collapse repeated draws ("draws, draws") into one line per player.
    seen, out = set(), []
    for b in bits:
        if b not in seen:
            seen.add(b)
            out.append(b)
    return ' · '.join(out)


def record(E, before, after, action, seat, label, n, seat_names):
    """One move: what was done (public caption) and what it changed."""
    events = public_events(new_history(before, after))
    uid_names = {}
    for st in (before, after):
        for p in st.players:
            for b in p.board:
                uid_names[b.uid] = short_name(E, b.card)
    if action['kind'] in PLAYED_KINDS:
        # The card this move put into play, from its own public 'played' event. Never a card that only
        # sat in a hidden zone: a play from the discard used to name the bot's hand card at that index.
        card = next((ev['card'] for ev in events
                     if ev['event'] == 'played' and ev.get('player') == seat and ev.get('card')), None)
    else:
        # A turn-action ink is revealed to everyone (official rule 4.2.1.1), so it is named for both
        # players. Ability-driven inks are not revealed; their 'inked' events stay unnamed for the bot.
        card = hand_card(before, action, seat)
    events += revealed_events(before, after, action, seat, own=card)
    lore_delta = [a.lore - b.lore for a, b in zip(after.players, before.players)]
    move = {'n': n, 'turn': before.turn, 'seat': seat, 'kind': action['kind'], 'text': label,
            'source': action.get('source'), 'target': action.get('target'), 'card': card,
            'events': events, 'lore_delta': lore_delta,
            'summary': summarize(E, events, uid_names, lore_delta, seat_names),
            'after': view(E, after)}
    ability = ability_info(E, before, action)
    if ability and (ability['name'] or ability['text']):
        move['ability'] = ability
    if action['kind'] == 'sing':
        move['singer'] = action.get('source')
    return move


def challenge_preview(E, s, action):
    """Exact result of a challenge's damage step, from the rules engine on a copy."""
    try:
        after = E.step(s, action, check_legal=False)      # step() returns a new state; s is untouched
    except Exception:
        return None
    rows = new_history(s, after)
    dealt = {}
    gone = set()
    for r in rows:
        if r.get('event') == 'damage' and r.get('uid') is not None:
            dealt[r['uid']] = dealt.get(r['uid'], 0) + r.get('amount', 0)
        elif r.get('event') == 'banished' and r.get('uid') is not None:
            gone.add(r['uid'])
    a, t = action.get('source'), action.get('target')
    if a not in dealt and t not in dealt and not gone:
        return None                 # damage waits on a choice; say nothing rather than guess
    return {'target_damage': dealt.get(t, 0), 'attacker_damage': dealt.get(a, 0),
            'target_banished': t in gone, 'attacker_banished': a in gone}
