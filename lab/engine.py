"""Deterministic two-player execution of the supported ontology programs.

All choices are explicit legal actions. Unknown card programs are rejected before
play. The engine has no named-card logic and never substitutes an unknown effect.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass, field
import hashlib
import json
import random
from itertools import combinations
from resolution import ResolutionMixin, VM_OPERATORS, _RESOLUTION_CONTEXT
from events import EventMixin, EVENT_TYPES
from durations import DurationMixin
from expressions import ExpressionMixin
from card_identity import CardRef,physical_cards
from official_identity import canonical_card_id as canonical_printing_id
from costs import CostMixin
from batch_rules import BatchMixin
from movement_rules import MovementMixin
from static_rules import RuleModifierMixin,RULE_MODIFIER_KINDS
from zone_rules import ZoneMixin
from shift_rules import ShiftMixin
from play_rules import PlayMixin
from damage_rules import DamageMixin,DAMAGE_STATIC_RULES
from linked_rules import LinkedMixin
from choice_rules import ChoiceMixin,CHOICE_STATIC_RULES
from cost_patterns import CostPatternMixin,COST_STATIC_KINDS,COST_ATOM_KINDS
from floating import FloatingMixin
from reveal_rules import RevealMixin
from predicate_rules import PredicateMixin,PREDICATE_KINDS
from classification_rules import ClassificationMixin
from ink_rules import InkMixin,INK_STATIC_KINDS
from target_rules import TargetMixin,TARGET_STATIC_RULES
from applied_rules import AppliedMixin


class IllegalAction(ValueError):
    pass


class UnsupportedCard(ValueError):
    pass


OPERATORS={'draw','lore','return_hand','banish','ready','damage','damage_all','banish_all',
           'discard_hands','draw_both','discard','discard_own_hand','opponent_loses_lore',
           'heal','exert','modify','banish_source','grant','gain_drops','ramp_top','to_ink'}
OPERATORS.add('apply')
OPERATORS |= VM_OPERATORS
TRIGGERS={'action','activate','played','leaves','played_or_leaves','quests','event'}
PREDICATES={'source_played_with_drop','source_has_under','source_undamaged','source_damaged',
            'your_turn','opponent_turn','opponent_hand_larger','discard_song','board_count',
            'opponent_character'}
PREDICATES |= {'compare','history','and','or','source_exerted','source_challenging','source_challenged','source_at_location','has_drop','ink_exerted'}
PREDICATES |= {'player_compare','source_shifted'}
PREDICATES.add('not')
PREDICATES |= PREDICATE_KINDS
KEYWORD_CAPABILITIES={'Rush','Evasive','Ward','Challenger','Resist','Reckless','Alert',
                      'Bodyguard','Singer','Shift','Boost','Support','Adventurous'}
KEYWORD_CAPABILITIES.add('Sing Together')


def validate_programs(definitions):
    """Reject unknown semantics at load time, before any match can be scored."""
    def validate_selector(value):
        if isinstance(value,str):
            if value not in {'character','friendly','another_friendly','another_character','opposing'}:
                raise UnsupportedCard('Unknown selector: '+value)
        elif isinstance(value,dict):
            for child in value.get('alternatives',[]):
                validate_selector(child)
            if value.get('type') not in {'Character','Item','Location'} or value.get('side') not in {'own','opponent','any'}:
                raise UnsupportedCard('Unknown typed selector.')
            if value.get('state') not in {None,'ready','exerted','damaged'}:
                raise UnsupportedCard('Unknown selector state.')
            if set(value.get('types',[]))-{'Character','Item','Location'}:
                raise UnsupportedCard('Unknown selector types.')
            test=value.get('filter')
            if test and (test.get('stat') not in {'cost','strength','willpower','lore'} or test.get('comparison') not in {'less','more','equal'}):
                raise UnsupportedCard('Unknown selector comparison.')
        else:
            raise UnsupportedCard('Malformed selector.')

    def validate_condition(value):
        if value and value.get('kind') not in PREDICATES:
            raise UnsupportedCard('Unknown condition predicate.')
        if value and value.get('kind') in {'and','or'}:
            for child in value['values']:
                validate_condition(child)
        if value and value.get('kind')=='not':
            validate_condition(value['value'])

    for card in definitions.values():
        if card['type'] not in {'Character','Item','Action','Location'}:
            raise UnsupportedCard('Unknown card type.')
        if set(card['keywords'])-KEYWORD_CAPABILITIES:
            raise UnsupportedCard('Unknown keyword capability.')
        for rule in card.get('statics',[]):
            if rule['static'] not in ({'cannot_ready_hand_at_least','underdog_discount','continuous','payment_modifier','entry','shift_discount','move_payment','shift_option','banish_replacement','rule_modifier','shift_mode','play_rule'} | DAMAGE_STATIC_RULES | INK_STATIC_KINDS | CHOICE_STATIC_RULES | COST_STATIC_KINDS | TARGET_STATIC_RULES):
                raise UnsupportedCard('Unknown static capability.')
            if rule['static']=='rule_modifier' and rule.get('rule') not in RULE_MODIFIER_KINDS:
                raise UnsupportedCard('Unknown rule modifier.')
            if rule['static']=='ink_permission' and (rule.get('zone') not in {None,'discard'} or type(rule.get('additional',0)) is not int or rule.get('additional',0)<0):
                raise UnsupportedCard('Unknown inking permission.')
            if rule['static']=='ink_entry' and (rule.get('side') not in {'own','opponent'} or rule.get('exerted') is not True):
                raise UnsupportedCard('Unknown inkwell-entry modifier.')
            if rule['static']=='ink_drop_replacement':
                if rule.get('replacement')!='top_deck_for_one_drop':
                    raise UnsupportedCard('Unknown ink-drop replacement.')
                validate_condition(rule.get('condition'))
            if rule['static']=='continuous':
                if rule.get('scope') not in {'self','friendly','here','opposing','same_location'}:
                    raise UnsupportedCard('Unknown continuous-effect scope.')
                validate_condition(rule.get('condition'))
                if set(rule.get('changes',{}))-{'strength','willpower','lore'} or set(rule.get('keywords',{}))-KEYWORD_CAPABILITIES:
                    raise UnsupportedCard('Unknown continuous modifier.')
        effects=list(card['effects'])+[e for r in card.get('statics',[]) for e in r.get('effects',[])]
        while effects:
            effect=effects.pop()
            if effect['trigger'] not in TRIGGERS:
                raise UnsupportedCard('Unknown trigger capability.')
            validate_condition(effect.get('condition'))
            if effect.get('listen') and set(effect['listen']['events'])-EVENT_TYPES:
                raise UnsupportedCard('Unknown event subscription.')
            if set(effect['cost'])-{'ink','exert','extra'}:
                raise UnsupportedCard('Unknown cost capability.')
            if any(a.get('kind') not in ({'discard','banish','exert','damage'} | COST_ATOM_KINDS) for a in effect['cost'].get('extra',[])):
                raise UnsupportedCard('Unknown additional cost.')
            if effect['alternative'] not in {None,'banish_source'}:
                raise UnsupportedCard('Unknown alternative resolution.')
            queue=list(effect['operations'])
            while queue:
                op=queue.pop()
                effects.extend(op.get('effects',[]))
                if op.get('effect'):
                    effects.append(op['effect'])
                validate_condition(op.get('condition'))
                if op['op']=='if':
                    validate_condition(op.get('predicate'))
                queue.extend(op.get('operations',[])); queue.extend(op.get('then',[])); queue.extend(op.get('else',[]))
                for branch in op.get('branches',[]):
                    queue.extend(branch)
                for branch in op.get('branches_by_type',{}).values():
                    queue.extend(branch)
                if op.get('operation'):
                    queue.append(op['operation'])
                if op['op'] not in OPERATORS:
                    raise UnsupportedCard('Unknown operation: '+op['op'])
                if 'selector' in op:
                    validate_selector(op['selector'])
                if op['op']=='modify' and op.get('stat') not in {'strength','willpower','lore'}:
                    raise UnsupportedCard('Unknown stat modifier.')
                if op['op']=='grant' and set(op['keywords'])-KEYWORD_CAPABILITIES:
                    raise UnsupportedCard('Unknown granted keyword.')


@dataclass
class Permanent:
    uid: int
    card: str
    ready: bool = True
    dry: bool = False
    damage: int = 0
    no_quest: bool = False
    no_challenge: bool = False
    under: list = field(default_factory=list)
    location: int | None = None
    boosted: bool = False
    modifiers: dict = field(default_factory=dict)
    granted: dict = field(default_factory=dict)
    played_with_drop: bool = False
    played_shift: bool = False
    generation: int = 0


@dataclass
class Player:
    deck: list = field(default_factory=list)
    hand: list = field(default_factory=list)
    board: list = field(default_factory=list)
    discard: list = field(default_factory=list)
    inkwell: list = field(default_factory=list)
    ready_ink: int = 0
    ink_drops: int = 0
    lore: int = 0
    drawn: int = 0
    inked: bool = False
    inked_count: int = 0
    failed_draw: bool = False


@dataclass
class State:
    players: list = field(default_factory=lambda: [Player(), Player()])
    active: int = 0
    starting_player: int = 0
    turn: int = 1
    phase: str = 'main'
    next_uid: int = 1
    floating: list = field(default_factory=list)
    next_floating: int = 1
    bag: list = field(default_factory=list)
    pending: list = field(default_factory=list)
    selection: dict | None = None
    resolving_card: tuple | None = None
    action_queue: list = field(default_factory=list)
    entry_queue: list = field(default_factory=list)
    bag_owner: int | None = None
    winner: int | None = None
    trace: list = field(default_factory=list)
    initial_counts: dict = field(default_factory=dict)
    limbo: list = field(default_factory=list)
    next_group: int = 1
    random_seed: int = 0
    shuffle_counter: int = 0
    public_events: list = field(default_factory=list)
    history: list = field(default_factory=list)
    # Rule 6.1.10 (loops): this turn's free moves, each as [base, at, character uid, location uid], with
    # the position it was made from as `loop_parts` gives it. They decide which free moves are still
    # offered (`free_move_refused`; engine-rs game.rs `free_moves`).
    free_moves: list = field(default_factory=list)
    resolved_counts: dict = field(default_factory=dict)
    ending_stage: str | None = None
    challenge: dict | None = None
    singing: dict | None = None
    timed: list = field(default_factory=list)
    starting_stage: str | None = None
    next_physical: int = 1
    initial_physical: list = field(default_factory=list)
    uid_aliases: dict = field(default_factory=dict)
    # Rule 1.8.1.4, second clause: the damaged card's uid -> the uid of the character whose ability
    # put damage on it since the last game state check (damage_rules.py `damage_dealer`, recorded by
    # `_continue_damage_batch` and `credit_damage`); `_check` reads and empties it.
    damage_credit: dict = field(default_factory=dict)

    def key(self):
        return json.dumps(self._key_fields(), sort_keys=True, separators=(',', ':'))

    def loop_parts(self):
        # Rule 6.1.10 (loops): the position a free move is made from, for `free_moves`, as (base, at):
        # the position without where the characters are, as a short hash, and where they are, a sorted
        # list of [uid, location] (engine-rs game.rs `loop_parts`). It is `key` less what no Core
        # program reads once a move is over: this turn's 'moved' and 'chosen' history rows (read only
        # as each happens, by triggered abilities; of the rows read later, a move adds only 'moved',
        # read by Vine Entrance - Ominous Passageway's first-time ordinal, and its move cost is 1, so
        # no free move goes there), `free_moves`, and which hidden card is where: hands, decks,
        # inkwells and facedown cards under permanents count only by number, and the random seed is
        # no part of it. A search copy re-deals those cards and draws a new seed (planner/pilot.py
        # `determinize`; engine-rs view.rs `determinize` and the planner's `search_redeal_with`) and
        # must offer the moves the game offers; in Core no move or move trigger changes hidden cards
        # without a change everyone sees (a draw changes a hand's size, a discard the discard pile).
        d = self._key_fields()
        d['history'] = [row for row in d['history'] if row.get('event') not in ('moved','chosen')]
        d.pop('free_moves')
        at = []
        for p in d['players']:
            for zone in ('deck','hand','inkwell'):
                p[zone]=len(p[zone])
            for b in p['board']:
                b['under']=[u if u.get('faceup') else {'faceup':False} for u in b['under']]
                at.append([b['uid'],b['location']])
                b['location']=None
        for k in ('random_seed','shuffle_counter','_physical_layout','_discard_stays'):
            d.pop(k)
        text = json.dumps(d, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(text.encode()).hexdigest()[:32], sorted(at, key=lambda r: r[0])

    def _key_fields(self):
        d = asdict(self)
        d.pop('trace')
        cards=physical_cards(self)
        d['_physical_layout']=[getattr(c,'instance',None) for c in cards]
        # A card back in a discard is a new card there (7.1.6): positions that differ only in it differ.
        d['_discard_stays']=[getattr(c,'stay',0) for c in cards]
        return d


class Engine(ClassificationMixin,ResolutionMixin,EventMixin,DurationMixin,ExpressionMixin,CostMixin,FloatingMixin,RevealMixin,PredicateMixin,BatchMixin,MovementMixin,RuleModifierMixin,ZoneMixin,ShiftMixin,InkMixin,PlayMixin,DamageMixin,LinkedMixin,ChoiceMixin,CostPatternMixin,AppliedMixin,TargetMixin):
    def __init__(self, catalog):
        self.catalog = catalog
        self.cards = catalog['definitions']
        validate_programs(self.cards)

    def _physical(self,s,cid):
        card=CardRef(self.canonical_card_id(cid),s.next_physical)
        s.next_physical+=1
        return card

    def canonical_card_id(self,cid):
        return canonical_printing_id(self.catalog,cid)

    def validate_deck(self, deck):
        deck=[self.canonical_card_id(cid) for cid in deck]
        counts = Counter(deck)
        errors = []
        if len(deck) < 60:
            errors.append('deck has fewer than 60 cards')
        if any(n > 4 for n in counts.values()):
            errors.append('more than four copies of a full card name')
        unknown = sorted(set(deck) - self.cards.keys())
        if unknown:
            errors.append('unsupported or illegal cards: ' + ', '.join(unknown))
        if not unknown and len(self.deck_ink_colors(deck)) > 2:
            errors.append('more than two ink colors')
        return errors

    def new_game(self, decks, seed=0, starting_player=0, mulligans=None):
        if starting_player not in (0, 1) or len(decks) != 2:
            raise ValueError('Need two decks and starting_player 0 or 1.')
        s = State(active=starting_player, starting_player=starting_player, random_seed=seed)
        for seat, deck in enumerate(decks):
            errors = self.validate_deck(deck)
            if errors:
                raise UnsupportedCard('; '.join(errors))
            p = s.players[seat]
            p.deck = [self._physical(s,c) for c in deck]
            rng = random.Random((seed << 1) + seat)
            rng.shuffle(p.deck)
            self._draw(p, 7)
            indices = sorted((mulligans or [[], []])[seat], reverse=True)
            if len(set(indices)) != len(indices) or any(i < 0 or i >= 7 for i in indices):
                raise ValueError('Invalid mulligan indices.')
            bottom = [p.hand.pop(i) for i in indices]
            # Replacements are drawn before rejected cards are shuffled back in.
            self._draw(p, len(bottom))
            p.deck.extend(bottom)
            rng.shuffle(p.deck)
        s.initial_counts = self.inventory(s)
        s.initial_physical=sorted(c.instance for c in physical_cards(s))
        s.trace = [{'event': 'setup', 'seed': seed, 'starting_player': starting_player,
                    'catalog_sha256': self.catalog['catalog_sha256']}]
        self.assert_invariants(s)
        return s

    def scenario(self, hands=None, boards=None, decks=None, ink=(0, 0), lore=(0, 0)):
        """Explicit full-information fixture, never counted as a constructed match."""
        s = State()
        for seat, p in enumerate(s.players):
            p.hand = [self._physical(s,c) for c in (hands or [[], []])[seat]]
            p.deck = [self._physical(s,c) for c in (decks or [[], []])[seat]]
            p.lore = lore[seat]
            p.inkwell = [self._physical(s,'fixture:ink') for _ in range(ink[seat])]
            p.ready_ink = ink[seat]
            for spec in (boards or [[], []])[seat]:
                if isinstance(spec, str):
                    spec = {'card': spec, 'dry': True}
                spec=deepcopy(spec)
                spec['card']=self._physical(s,spec['card'])
                spec['under']=[{**u,'card':self._physical(s,u['card'])} for u in spec.get('under',[])]
                p.board.append(Permanent(uid=s.next_uid, **spec))
                s.next_uid += 1
            all_ids = p.hand + p.deck + [b.card for b in p.board]
            if any(c not in self.cards for c in all_ids):
                raise UnsupportedCard('Scenario includes an unsupported card.')
        s.initial_counts = self.inventory(s)
        s.initial_physical=sorted(c.instance for c in physical_cards(s))
        return s

    def resolve_uid(self,s,uid):
        """Follow a character's identity through an explicitly merged stack.

        Physical card identities and historical event records remain unchanged.
        Aliases cannot reconnect a later play: fresh permanents get fresh UIDs.
        """
        seen=set()
        while uid in s.uid_aliases:
            if uid in seen:
                raise RuntimeError('Cyclic permanent identity aliases.')
            seen.add(uid)
            uid=s.uid_aliases[uid]
        return uid

    def canonical_limit_key(self,s,key):
        parts=str(key).split(':')
        position=1 if parts[0] in {'payment','move','prevent_damage'} else 0
        if len(parts)>position and parts[position].isdigit():
            parts[position]=str(self.resolve_uid(s,int(parts[position])))
        return ':'.join(parts)

    def ability_limit_key(self,s,effect,source,context=None,instance=None):
        if effect.get('limit_key'):
            return self.canonical_limit_key(s,effect['limit_key'])
        if instance is None:
            facts=context if context is not None else effect.get('event_context',{})
            _,origin=self.find(s,source)
            instance=facts.get('source_instance',origin.card.instance if origin else None)
        identity=effect.get('limit_identity',instance)
        return f'{self.resolve_uid(s,source)}:{identity}:{effect.get("ontology_effect","effect")}'

    def find(self, s, uid):
        uid=self.resolve_uid(s,uid)
        for seat, p in enumerate(s.players):
            for b in p.board:
                if b.uid == uid:
                    return seat, b
        return None, None

    def _continuous(self,s,b,stat=None,keyword=None):
        for row in self.timed_for(s,b):
            if stat is None or stat in row.get('changes',{}):
                yield row
        owner,_=self.find(s,b.uid)
        if owner is None:
            return
        for source_owner,player in enumerate(s.players):
          for source in player.board:
            for rule_index,rule in enumerate(self.cards[source.card].get('statics',[])):
                if rule['static']!='continuous':
                    continue
                if stat and stat not in rule.get('changes',{}):
                    continue
                if keyword and (not rule.get('keywords') if keyword=='*' else keyword not in rule.get('keywords',{})):
                    continue
                scope=rule['scope']
                if scope=='self' and source.uid!=b.uid:
                    continue
                if scope=='friendly' and source_owner!=owner or scope=='opposing' and source_owner==owner:
                    continue
                if scope in {'friendly','opposing','here','same_location'}:
                    if self.cards[b.card]['type']!=rule.get('type','Character') or (rule.get('other') and source.uid==b.uid):
                        continue
                    if rule.get('classification') and rule['classification'] not in self.classifications(s,b):
                        continue
                    if rule.get('names') and not self.card_matches(b.card,{'names':rule['names']}):
                        continue
                if scope=='here' and b.location!=source.uid:
                    continue
                if scope=='same_location' and (source.location is None or b.location!=source.location):
                    continue
                match=rule.get('filter',{})
                # Having the keyword is what counts, as `_pr_definition_matches` and selectors test it:
                # Singer gained without a number (Ancestral Guitar: "gains Singer") is `Singer: 0` and
                # still Singer (8.1.1, 8.11.1), so "your characters with Singer" (Speaker Stack) includes it.
                if match.get('keyword') and match['keyword'] not in self.keywords(s,b,only=match['keyword']):
                    continue
                if not self._pr_definition_matches(b.card,{k:v for k,v in match.items() if k!='keyword'},b,s):
                    continue
                if rule.get('state')=='exerted' and b.ready or rule.get('state')=='damaged' and not b.damage:
                    continue
                if rule.get('target_not_challenged') and s.challenge and s.challenge['defender']==b.uid:
                    continue
                if rule.get('condition') and not self.condition_holds(s,rule['condition'],source_owner,source.uid):
                    continue
                yield {**rule,'_owner':source_owner,'_source':source.uid,'_rule_index':rule_index,'_source_generation':source.generation}

    def stat(self, b, name, s=None):
        bonus=sum(self.quantity(s,r.get('changes',{}).get(name,0),r.get('_owner',0),r.get('_source',b.uid)) for r in self._continuous(s,b,stat=name)) if s else 0
        value=self.cards[b.card].get(name, 0) + b.modifiers.get(name, 0) + bonus
        if s and name=='strength' and s.challenge and s.challenge['attacker']==b.uid:
            value+=self.keywords(s,b,only='Challenger').get('Challenger',0)
        value=self.rule_stat(s,b,name,value) if s else value
        return max(0,value) if name in {'strength','lore'} else value

    def keywords(self,s,b,only=None):
        result=dict(self.cards[b.card]['keywords'])
        for key,value in b.granted.items():
            result[key]=result.get(key,0)+value if key in {'Challenger','Resist'} else max(result.get(key,0),value)
        for rule in self._continuous(s,b,keyword=only or '*'):
            for key,value in rule.get('keywords',{}).items():
                value=self.quantity(s,value,rule.get('_owner',0),rule.get('_source',b.uid))
                result[key]=result.get(key,0)+value if key in {'Challenger','Resist'} else max(result.get(key,0),value)
        result=self.rule_keywords(s,b,result)
        return {k:v for k,v in result.items() if k==only} if only else result

    def abilities(self,s,b):
        effects=[{**effect,'ontology_effect':effect.get('ontology_effect',f'native:{index}')}
                 for index,effect in enumerate(self.cards[b.card]['effects'])]
        for rule in self._continuous(s,b):
            for index,effect in enumerate(rule.get('effects',[])):
                program=deepcopy(effect)
                if 'grant_id' in rule:
                    program['ontology_effect']=f"applied:{rule['grant_id']}:{index}"
                    program['limit_identity']=f"applied:{rule['grant_id']}:{index}"
                else:
                    digest=hashlib.sha256(json.dumps(effect,sort_keys=True).encode()).hexdigest()[:16]
                    program['ontology_effect']=f"grant:{rule.get('_source')}:{rule.get('_source_generation')}:{rule.get('_rule_index')}:{index}:{digest}"
                effects.append(program)
        return effects

    def play_cost(self, s, card, shifted=False,onto=None):
        cost = self.shift_option(s,card)[0] if shifted else card['cost']
        if shifted and onto is not None:
            for uid in onto if isinstance(onto,(list,tuple)) else [onto]:
                _,base=self.find(s,uid)
                cost-=sum(r['amount'] for r in self.cards[base.card].get('statics',[]) if r['static']=='shift_discount')
        for rule in card.get('statics', []):
            if rule['static']=='underdog_discount' and s.turn==2 and s.active!=s.starting_player:
                cost -= rule['amount']
            if rule['static']=='payment_modifier' and rule['scope']=='self' and (shifted or not rule.get('shift_only')):
                if not rule.get('condition') or self.condition_holds(s,rule['condition'],s.active,None):
                    cost-=self.quantity(s,rule['amount'],s.active,None)
        for source in s.players[s.active].board:
            for rule_index,rule in enumerate(self.cards[source.card].get('statics',[])):
                if rule['static']!='payment_modifier' or rule['scope']!='friendly':
                    continue
                limit_key=f'payment:{source.uid}:{source.card.instance}:{rule_index}'
                if rule.get('limit') and s.resolved_counts.get(limit_key,0)>=rule['limit']:
                    continue
                if not self.card_matches(card['id'],rule['filter']):
                    continue
                if rule.get('condition') and not self.condition_holds(s,rule['condition'],s.active,source.uid):
                    continue
                cost-=self.quantity(s,rule['amount'],s.active,source.uid)
        for row in self.payment_modifiers(s,card,shifted):
            cost-=row['amount']
        return max(0,cost)

    def move_cost(self,s,owner,b,location):
        cost=self.cards[location.card]['move_cost']
        for source in s.players[owner].board:
            for rule in self.cards[source.card].get('statics',[]):
                if rule['static']!='move_payment' or not rule.get('global') and source.uid!=location.uid:
                    continue
                if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,source.uid):
                    continue
                if rule.get('state')=='exerted' and b.ready or not self._pr_definition_matches(b.card,rule.get('filter',{}),b,s):
                    continue
                if rule.get('free'):
                    return 0
                cost-=rule['amount']
        return max(0,cost)

    def payment_modifiers(self,s,card,shifted=False,owner=None):
        return [r for r in s.timed if r.get('payment_modifier') and r['owner']==(s.active if owner is None else owner)
                and (shifted or not r.get('shift_only')) and self.card_matches(card['id'],r['filter'])]

    def shift_rule(self,s,card):
        options=[{'amount':card['keywords']['Shift'],'filter':{'type':'Character','names':card.get('shift_names',[])}}] if 'Shift' in card['keywords'] else []
        for rule in card.get('statics',[]):
            if rule['static']=='shift_option' and (not rule.get('condition') or self.condition_holds(s,rule['condition'],s.active,None)):
                options.append({**rule,'filter':rule.get('filter',{'type':'Character','names':rule['names']})})
        return min(options,key=lambda x:x['amount']) if options else None

    def shift_option(self,s,card):
        rule=self.shift_rule(s,card)
        return (rule['amount'],rule['filter'].get('names',[])) if rule else (None,[])

    def consume_static_payments(self,s,owner,card):
        for source in s.players[owner].board:
            for index,rule in enumerate(self.cards[source.card].get('statics',[])):
                if rule['static']=='payment_modifier' and rule.get('limit') and self.card_matches(card['id'],rule['filter']):
                    if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,source.uid):
                        continue
                    key=f'payment:{source.uid}:{source.card.instance}:{index}'
                    s.resolved_counts[key]=s.resolved_counts.get(key,0)+1

    def prepare_free_play(self,s,owner,cid):
        """Consume next-play modifiers while the announced card is in origin."""
        card=self.cards[cid]
        consumed=self.payment_modifiers(s,card,owner=owner)
        self.consume_static_payments(s,owner,card)
        s.timed=[r for r in s.timed if r not in consumed]

    def play_free(self,s,owner,cid,exerted=False):
        """Resolve an explicit play instruction; alternate costs aren't chosen (6.1.7)."""
        card=self.cards[cid]
        self.prepare_free_play(s,owner,cid)
        self.enter_played(s,owner,cid,exerted=exerted,deferred=True)

    def enter_played(self,s,owner,cid,paid=0,spent_drops=0,exerted=False,deferred=False,entry_choice=None):
        """Put an already paid/removed card into Play (4.3.3, 6.7.8).

        The caller consumes payment modifiers. This helper charges no costs and
        does not let a free-play instruction select an alternate Shift cost.
        """
        card=self.cards[cid]
        if card['type']=='Action':
            source_context={'source_instance':cid.instance,'source_card':str(cid),'source_type':'Action',
                            'played_with_drop':bool(spent_drops),'sang_this_song':False,'song_singers':[]}
            if deferred:
                s.action_queue.append({'owner':owner,'card':cid,'source_context':source_context})
            self._emit(s,'played',owner,card=cid,paid=paid)
            if not deferred:
                effects=[e for e in card['effects'] if e['trigger']=='action']
                s.pending.extend({'controller':owner,'source':None,'card':cid,
                                  'effect':{**e,'event_context':dict(source_context)}} for e in effects)
                if effects:
                    s.resolving_card=(owner,cid)
                else:
                    self._to_discard(s,owner,[cid],'play')
        else:
            b=Permanent(s.next_uid,cid,ready=not exerted)
            b.played_with_drop=bool(spent_drops)
            s.next_uid+=1
            s.players[owner].board.append(b)
            self.apply_entry(s,b)
            self._queue(s,owner,b,'played')
            self._emit(s,'played',owner,b,paid=paid)
            self.queue_entry_reward(s,owner,b,exerted if entry_choice is None else entry_choice,deferred=deferred)

    def perform_standard_shift(self,s,action,zone='hand',forced_exerted=False,source_under=None,free=False,owner=None,deferred=False,prepared=False):
        """Numeric Shift from an explicitly permitted source zone (4.3)."""
        owner=s.active if owner is None else owner;p=s.players[owner]
        rows=self.find(s,source_under)[1].under if zone=='under' else getattr(p,zone)
        cid=rows[action['index']]['card'] if zone=='under' else rows[action['index']]
        card=self.cards[cid];_,b=self.find(s,action['source'])
        amount=0 if free else self.play_cost(s,card,True,b.uid)
        if not prepared:
            consumed=self.payment_modifiers(s,card,True,owner)
            self.consume_static_payments(s,owner,card)
            s.timed=[r for r in s.timed if r not in consumed]
        if not free:
            self._spend(s,owner,amount,action)
        rows.pop(action['index'])
        if zone=='discard':
            self._emit(s,'discard_left',owner,card=cid)
        b,old,covered=self.cover_shift_bases(s,owner,cid,[b],
            exerted=bool(forced_exerted or action.get('exerted')),spent_drops=0 if free else action.get('drops',0))
        self.apply_entry(s,b)
        self._queue(s,owner,b,'played')
        self._emit(s,'played',owner,b,paid=amount,extra_observers=old,shifted=True,covered=covered)
        self.queue_entry_reward(s,owner,b,bool(action.get('exerted')),deferred=deferred)
        return b

    def entry_options(self,card):
        return [False,True] if 'Bodyguard' in card['keywords'] or any(r['static']=='entry' and r.get('optional') for r in card.get('statics',[])) else [False]

    def apply_entry(self,s,b):
        # The counters go on as the card is played, before it is put into play (6.7.9), when it is
        # no character yet (5.3.1): no 'damage' event (Marie - Caught in the Act doesn't count it)
        # and no kill credit (1.8.1.4, `s.damage_credit`). Whether entering with damage is "taking
        # damage" (1.9.3) is an open question the text doesn't decide (D13 residuals review); Rust
        # game.rs `apply_entry` is the same.
        for rule in self.cards[b.card].get('statics',[]):
            if rule['static']=='entry' and not rule.get('optional') and not rule.get('scope'):
                b.damage+=rule['damage']
                if rule['exerted']:
                    b.ready=False
        target_owner,_=self.find(s,b.uid)
        for owner,player in enumerate(s.players):
            for source in player.board:
                for rule in self.cards[source.card].get('statics',[]):
                    if rule['static']!='entry' or rule.get('scope')!='opposing' or owner==target_owner:
                        continue
                    if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,source.uid):
                        continue
                    if self._pr_definition_matches(b.card,rule.get('filter',{}),b,s):
                        b.damage+=rule['damage']
        for row in list(s.timed):
            if not row.get('next_entry') or row['owner']!=target_owner or not self.card_matches(b.card,row['filter']):
                continue
            s.timed.remove(row)
            if row['exerted']:
                b.ready=False
            self.add_timed(s,target_owner,b,{'duration':row['grant_duration'],'keywords':row['entry_keywords']})

    def advance_action_queue(self,s):
        if s.selection or s.pending or s.winner is not None:
            return
        if s.action_queue:
            entry=s.action_queue.pop(0)
            if entry.get('entry_effect'):
                operations=self.freeze_counts(s,entry['operations'],entry['owner'],entry['source'],entry['context']['event'])
                self._run_program(s,operations,entry['owner'],entry['source'],entry['context'])
                if not s.selection and not s.pending:
                    self._check(s)
                    self.advance_action_queue(s)
                return
            owner,cid=entry['owner'],entry['card']
            effects=[e for e in self.cards[cid]['effects'] if e['trigger']=='action']
            source_context=entry.get('source_context',{'played_with_drop':False,'source_instance':cid.instance})
            s.pending.extend({'controller':owner,'source':None,'card':cid,'effect':{**e,'event_context':dict(source_context)}} for e in effects)
            if effects:
                s.resolving_card=(owner,cid)
            else:
                self._to_discard(s,owner,[cid],'play')
                self.advance_action_queue(s)

    def payments(self,p,cost):
        return [({'drops':n} if n else {}) for n in range(min(cost,p.ink_drops)+1)
                if cost-n<=p.ready_ink]

    def _pay(self,p,cost,action):
        drops=action.get('drops',0)
        p.ink_drops-=drops
        p.ready_ink-=cost-drops

    def can_ready(self,s,owner,b):
        if self.restricted(s,b,'ready'):
            return False
        if any(rule['static']=='cannot_ready_hand_at_least' and not self.named_ability_lost(s,b,rule.get('ability_name')) and len(s.players[owner].hand)>=rule['amount']
               for rule in self.cards[b.card].get('statics', [])):
            return False
        return True

    def ready_batch(self,s,owner,cards,inkwell=False):
        changed=[b for b in cards if not b.ready and self.can_ready(s,owner,b)]
        for b in changed:
            b.ready=True
        if inkwell:
            s.players[owner].ready_ink=len(s.players[owner].inkwell)
        for b in changed:
            self._emit(s,'readied',owner,b)

    def _ready(self, s, owner, b):
        if not self.can_ready(s,owner,b):
            return False
        changed=not b.ready
        b.ready = True
        if changed:
            self._emit(s,'readied',owner,b)
        return True

    def condition_holds(self, s, predicate, owner, source, context=None):
        context=context or {}
        own, other = s.players[owner], s.players[1-owner]
        kind = predicate['kind']
        if kind in PREDICATE_KINDS:
            return self.extra_condition(s,predicate,owner,source,context)
        if kind=='not':
            return not self.condition_holds(s,predicate['value'],owner,source,context)
        origin=self.live_source(s,source,context)
        if kind=='player_compare':
            a,b=getattr(other,predicate['field']),getattr(own,predicate['field'])
            a,b=(len(a),len(b)) if isinstance(a,list) else (a,b)
            return a>b
        if kind=='source_shifted':
            card=self.own_card(s,source,context)
            return bool(context.get('played_shift',card and card.played_shift))
        if kind=='source_at_location':
            card=self.own_card(s,source,context)
            return card.location is not None if card else self.departed_state(context).get('source_location') is not None
        if kind=='has_drop':
            return own.ink_drops>0
        if kind=='ink_exerted':
            return own.ready_ink==0
        if kind in {'and','or'}:
            values=[self.condition_holds(s,p,owner,source,context) for p in predicate['values']]
            return all(values) if kind=='and' else any(values)
        if kind=='source_exerted':
            # "If this character is exerted": its stack after a card is shifted onto it (B29's
            # interim reading, `own_card`); once it has left play the state read is false (section 2).
            card=self.own_card(s,source,context)
            return not card.ready if card else self.departed_state(context).get('source_ready') is False
        if kind in {'source_challenging','source_challenged'}:
            card=self.own_card(s,source,context)
            return bool(card and s.challenge and s.challenge['attacker' if kind=='source_challenging' else 'defender']==card.uid)
        if kind=='compare':
            a=self.quantity(s,predicate['left'],owner,source,context)
            b=self.quantity(s,predicate['right'],owner,source,context)
            return {'ge':a>=b,'le':a<=b,'gt':a>b,'lt':a<b,'eq':a==b}[predicate['comparison']]
        if kind=='history':
            # The source's own rows and its stack's (`history_source_rows`, D05 part (3)); a source with
            # no stack in play reads as before.
            found=self.history_source_rows(s,source,origin,context) if predicate.get('source') or predicate.get('other') else None
            this_rows,own_rows=found if found else (None,None)
            events=[r for i,r in enumerate(s.history) if r['event']==predicate['event']
                    and (predicate.get('side','own')=='any' or r['player']==(owner if predicate.get('side','own')=='own' else 1-owner))
                    and (not predicate.get('source') or (i in this_rows if this_rows is not None else self.resolve_uid(s,r['uid'])==self.resolve_uid(s,source)))
                    and (not predicate.get('other') or (i not in own_rows if own_rows is not None else
                         r['uid']!=source or r.get('card_instance')!=(origin.card.instance if origin else context.get('source_instance'))))
                    and (not predicate.get('filter') or r.get('card') and self.classified_card_matches(r['card'],predicate['filter'],r.get('card_classifications')))]
            return bool(events)
        if kind=='source_played_with_drop':
            card=self.own_card(s,source,context)
            return bool(context['played_with_drop'] if 'played_with_drop' in context else card and card.played_with_drop)
        if kind=='source_has_under':
            card=self.own_card(s,source,context)
            return bool(card.under if card else self.departed_state(context).get('under_count'))
        if kind in {'source_undamaged','source_damaged'}:
            card=self.own_card(s,source,context)
            damage=card.damage if card else self.departed_state(context).get('damage')
            return damage is not None and (damage==0 if kind=='source_undamaged' else damage>0)
        if kind=='your_turn':
            return self.during_turn(s,owner)
        if kind=='opponent_turn':
            return self.turn_effects_active(s) and s.active!=owner
        if kind=='opponent_hand_larger':
            return len(other.hand)>len(own.hand)
        if kind=='discard_song':
            return any(self.cards[c]['song'] for c in own.discard)
        if kind=='opponent_character':
            return any(self.cards[b.card]['type']=='Character' and (not b.ready if predicate['state']=='exerted' else b.damage>0) for b in other.board)
        if kind=='board_count':
            # "Other": not the ability's own card (`own_card`, B29).
            card=self.own_card(s,source,context) if predicate.get('other') else None
            matching=[b for b in own.board if self.cards[b.card]['type']==predicate['type']
                      and (not predicate.get('color') or predicate['color'] in self.cards[b.card]['colors'])
                      and (not predicate.get('other') or card is None or b.uid!=card.uid)
                      and (not predicate.get('classification') or predicate['classification'] in self.classifications(s,b))
                      and (not predicate.get('name') or predicate['name']==self.cards[b.card].get('base_name'))
                      and (not predicate.get('names') or set(predicate['names']) & set(self.cards[b.card].get('names',[])))]
            return len(matching)>=predicate['minimum']
        raise UnsupportedCard('Unknown condition: '+kind)

    def _draw(self, p, n, s=None, owner=None):
        for _ in range(n):
            if p.deck:
                p.hand.append(p.deck.pop(0))
                p.drawn += 1
                if s is not None:
                    self._emit(s,'draw',owner)
            else:
                p.failed_draw = True

    def _shuffle(self,s,owner):
        s.shuffle_counter+=1
        random.Random(f'{s.random_seed}:{s.shuffle_counter}:{owner}').shuffle(s.players[owner].deck)

    def _queue(self, s, seat, b, event):
        card = self.cards[b.card]
        for effect in self.abilities(s,b):
            triggers = {'played', 'leaves'} if effect['trigger'] == 'played_or_leaves' else {effect['trigger']}
            if event in triggers:
                program=deepcopy(effect)
                program['event_context']=self.source_snapshot(s,b)
                program['event_context'].update(location=b.location,location_lore=program['event_context']['source_location_lore'])
                s.bag.append({'controller': seat, 'source': b.uid, 'card': b.card, 'effect': program})
        if event == 'quests':
          for _ in range(self.keywords(s,b).get('Support',0)):
            s.bag.append({'controller': seat, 'source': b.uid, 'card': b.card,
                          'effect': {'optional': True, 'alternative': None, 'cost': {},
                                     'event_context':self.source_snapshot(s,b),
                                     'operations': [{'op': 'modify', 'selector': 'another_character',
                                                     'stat': 'strength', 'source_strength': True,
                                                     'fallback': self.stat(b, 'strength',s)}]}})

    def _to_discard(self,s,owner,cards,origin_zone):
        cards=[cid for cid in cards if not self.route_play_cleanup(s,owner,cid,origin_zone)]
        for cid in cards:
            # Each entry is a new stay: a card that left a discard and came back is a new card,
            # not "that card" of an earlier reference (7.1.6, 6.1.11.1; card_identity.same_stay).
            if isinstance(cid,CardRef):
                cid.stay+=1
        s.players[owner].discard.extend(cards)
        for cid in cards:
            self._emit(s,'discard_entered',owner,card=cid,origin_zone=origin_zone)
        if cards:
            self._emit(s,'cards_discard_entered',owner,origin_zone=origin_zone,amount=len(cards))

    def discard_hand_cards(self,s,owner,indices):
        """Detach the whole chosen batch before any discard trigger observes it."""
        hand=s.players[owner].hand
        cards=[hand[index] for index in sorted(indices)]
        for index in sorted(indices,reverse=True):
            hand.pop(index)
        self._to_discard(s,owner,cards,'hand')
        for cid in cards:
            self._emit(s,'discarded',owner,card=cid)
        return cards

    def _remove(self, s, seat, b, destination,**kwargs):
        self.remove_batch(s,[(seat,b)],destination,**kwargs)

    def _remember_departure(self,s,b,expire_source=True):
        snapshot=self.source_snapshot(s,b)
        if self.cards[b.card]['type']=='Location':
            linked=[q['effect'].setdefault('event_context',{}) for q in s.bag+s.pending]
            linked.extend(row['context'] for row in s.floating)
            if s.selection and s.selection.get('context'):
                linked.append(s.selection['context'].setdefault('event',{}))
            for context in linked:
                if context.get('location')==b.uid:
                    context['location_lore']=snapshot['source_lore']
            # The same for a move's "that location" (Touch the Sky's draw, movement_rules.py
            # `start_movement`): the resolving ability's 'moved_location_lore' becomes the ◊ the
            # location had as it left play (6.7.7), like Rust's `note_departed` snapshot.
            active=_RESOLUTION_CONTEXT.get()
            resolving=[active[2]] if active and active[0] is self else []
            if s.selection and isinstance(s.selection.get('context'),dict):
                resolving.append(s.selection['context'])
            for context in resolving:
                if context.get('moved_location')==b.uid:
                    context['moved_location_lore']=snapshot['source_lore']
        contexts=[]
        contexts.extend(row['context']['event'] for row in s.entry_queue if self.resolve_uid(s,row['source'])==b.uid)
        contexts.extend(row['context']['event'] for row in s.action_queue if row.get('entry_effect') and self.resolve_uid(s,row['source'])==b.uid)
        for queued in s.bag+s.pending:
            if self.resolve_uid(s,queued['source'])==b.uid:
                context=queued['effect'].setdefault('event_context',{})
                if self.live_source(s,b.uid,context) is None:
                    continue
                contexts.append(context)
                for op in queued['effect']['operations']:
                    if op.get('source_strength'):
                        op['fallback']=self.stat(b,'strength',s)
        contexts.extend(row['context'] for row in s.floating if self.resolve_uid(s,row['source'])==b.uid)
        if s.selection and self.resolve_uid(s,s.selection.get('source'))==b.uid and s.selection.get('context'):
            contexts.append(s.selection['context'].setdefault('event',{}))
        for context in contexts:
            if self.live_source(s,b.uid,context) is not None:
                context.update(snapshot)
        if expire_source:
            self.end_source_durations(s,b.uid,b.card.instance)

    def _check(self, s):
        self.settle_keywords(s)
        # Capture all simultaneous leaves triggers before removing any lethal cards.
        attribution=s.challenge.pop('damage_pending',{}) if s.challenge else {}
        # Rule 1.8.1.4: a card banished "as a result of taking damage from a character's ability
        # since the last game state check is considered banished by that character". Like the
        # challenge's, the record is read once: a card banished by a later check of this one (1.8.3)
        # took no damage since the check before it. Only that character, while it is still the
        # card that dealt the damage, is credited (7.1.6: a card that left play is a new card, and
        # uids are never reused), as Rust game.rs `game_state_check` checks `occupied[by]` and its
        # seq: one that left play is out of any challenge too (4.6.9), so it banishes nobody "in a
        # challenge" even while `s.challenge` still names it (batch_rules.py `remove_batch`).
        credit={uid:dealer for uid,dealer in s.damage_credit.items() if self.find(s,dealer)[1] is not None}
        s.damage_credit={}
        while True:
            lethal = [(seat, b) for seat, p in enumerate(s.players) for b in p.board
                      if self.cards[b.card]['type'] in {'Character', 'Location'} and b.damage >= self.stat(b, 'willpower',s)]
            if not lethal:
                break
            self.remove_batch(s,lethal,'discard',attribution=attribution,credit=credit)
            attribution={};credit={}
        for seat in (s.active, 1 - s.active):
            if s.players[seat].lore >= 20:
                s.winner = seat
                return
        if s.bag:
            if s.bag_owner is None or not any(e['controller'] == s.bag_owner for e in s.bag):
                s.bag_owner = s.active if any(e['controller'] == s.active for e in s.bag) else 1 - s.active
        else:
            s.bag_owner = None

    def targets(self, s, selector, controller, source,chosen=True,required=True,context=None):
        context=self.current_resolution_context(s,source) if context is None else context
        facts=context['event'] if isinstance(context.get('event'),dict) else context
        _,origin=self.find(s,source)
        source=self.resolve_uid(s,source)
        selected_targets={self.resolve_uid(s,uid) for uid in context.get('selected_targets',[])}
        # "This character" and "other" are the ability's own card (`own_card`): its stack, also after
        # a card is shifted onto it while SHIFTED_ONTO_SOURCE_IS_STACK holds (B29), but not a stack it
        # has left. "Other" leaves it out (6.1.6).
        this_card=self.own_card(s,source,facts)
        excluded_source=source if not origin or this_card is not None else None
        if isinstance(selector,dict) and selector.get('alternatives'):
            pool={uid for child in selector['alternatives'] for uid in self.targets(s,child,controller,source,chosen=chosen,required=False,context=context)}
            ordered=[b.uid for p in s.players for b in p.board if b.uid in pool]
            return self.filter_required_targets(s,ordered,controller) if chosen and required else ordered
        targets = []
        for seat, p in enumerate(s.players):
            for b in p.board:
                if isinstance(selector, dict):
                    c=self.cards[b.card]
                    if selector.get('not_names') and self.card_matches(b.card,{'names':selector['not_names']}):
                        continue
                    if c['type'] not in selector.get('types',[selector['type']]) or (selector['side']=='own' and seat!=controller) or (selector['side']=='opponent' and seat==controller):
                        continue
                    if selector.get('other') and (b.uid==excluded_source or b.uid in selected_targets):
                        continue
                    if selector.get('self') and (this_card is None or b.uid!=this_card.uid):
                        continue
                    if selector.get('under') and not b.under:
                        continue
                    if selector.get('at_location') and b.location is None:
                        continue
                    if selector.get('at_source') and b.location!=source:
                        continue
                    if selector.get('classification') and selector['classification'] not in self.classifications(s,b):
                        continue
                    if selector.get('keyword') and selector['keyword'] not in self.keywords(s,b):
                        continue
                    state=selector.get('state')
                    if (state=='damaged' and b.damage==0) or (state=='ready' and not b.ready) or (state=='exerted' and b.ready):
                        continue
                    test=selector.get('filter')
                    if test:
                        value=c['cost'] if test['stat']=='cost' else self.stat(b,test['stat'],s)
                        if (test['comparison']=='less' and value>test['value']) or (test['comparison']=='more' and value<test['value']) or (test['comparison']=='equal' and value!=test['value']):
                            continue
                    if chosen and seat!=controller and 'Ward' in self.keywords(s,b):
                        continue
                    targets.append(b.uid)
                    continue
                if self.cards[b.card]['type'] != 'Character':
                    continue
                if selector in {'friendly', 'another_friendly'} and seat != controller:
                    continue
                if selector in {'another_friendly', 'another_character'} and (b.uid == excluded_source or b.uid in selected_targets):
                    continue
                if selector == 'opposing' and seat == controller:
                    continue
                if chosen and seat != controller and 'Ward' in self.keywords(s,b):
                    continue
                targets.append(b.uid)
        # A "this character" reference names its source; it is not a choice
        # that another card's mandatory targeting can redirect.
        fixed=isinstance(selector,dict) and selector.get('self')
        return self.filter_required_targets(s,targets,controller) if chosen and required and not fixed else targets

    def _choices(self, s, effect, owner, source):
        if effect.get('limit') and s.resolved_counts.get(self.ability_limit_key(s,effect,source),0)>=effect['limit']:
            # 6.1.13.2: it has already fully resolved as often as its limit allows, so it resolves
            # with no effect: nothing to choose (`_execute` checks the same).
            return [{'limit_reached': True}]
        if effect.get('condition') and not self.condition_holds(s,effect['condition'],owner,source,effect.get('event_context')):
            return [{'condition_false': True}]
        # 6.7.2.1: an "if" on the cards a play instruction is bound to is checked before its "may".
        if not self.bound_play_condition_holds(s,effect['operations'],{'event':effect.get('event_context') or {}}):
            return [{'condition_false': True}]
        first=self.first_operation(effect['operations'])
        # Effects on every match ("exert all …", "deal N damage to each …") choose nothing (6.1.3,
        # 8.15.2): they get no target step.
        selector=first.get('selector') if first.get('op') not in {'group','choose_group','player_choose','batch_damage','batch_banish','batch_exert'} and 'ref_uid' not in first else None
        targets = self.targets(s, selector, owner, source,required=first.get('op')!='move_damage',context=effect.get('event_context')) if selector else [None]
        choices = [{'target': t} for t in targets]
        heal=first if first.get('op')=='heal' else None
        if heal and heal.get('all'):
            choices=[{'target':t,'amount':self.find(s,t)[1].damage} for t in targets]
        elif heal:
            choices=[{'target':t,'amount':n} for t in targets
                     for n in range(min(self.healing_maximum(heal,self.find(s,t)[1]),self.find(s,t)[1].damage)+1)]
        if first.get('op')=='move_damage':
            destinations=self.targets(s,first['destination'],owner,source,required=False,context=effect.get('event_context'))
            maximum=self.quantity(s,first['amount'],owner,source,effect.get('event_context',{}))
            # 1.9.2.4 forbids moving counters back to the same card. Test whether
            # the first choice is able before applying its mandatory requirement,
            # then test the second choice against each first choice separately.
            origins=[t for t in targets if any(d!=t for d in destinations)]
            if not (isinstance(selector,dict) and selector.get('self')):
                origins=self.filter_required_targets(s,origins,owner)
            choices=[]
            for t in origins:
                pool=[uid for uid in destinations if uid!=t]
                if not (isinstance(first['destination'],dict) and first['destination'].get('self')):
                    pool=self.filter_required_targets(s,pool,owner)
                # "Move all damage from X" moves every counter on X, the chosen origin (1.9.2.4).
                cap=self.find(s,t)[1].damage if first.get('all') else min(maximum,self.find(s,t)[1].damage)
                choices.extend({'target':t,'to_target':d,'amount':n} for d in pool
                               for n in ([cap] if first.get('exact') else range(cap+1)))
        if effect['optional']:
            choices.append({'skip': True})
        if effect['alternative'] == 'banish_source':
            # "[A] or banish her" (Mamá Imelda - No-Nonsense Ancestor's LET ME THROUGH) is "[A] or
            # [B]": "If [A] can't be chosen, then [B] has to be chosen, and vice versa" (6.1.5.2). A
            # mode can't be chosen only when it can't be done at all (decision 4,
            # engine-rs/docs/RULES-DECISIONS.md section 8): [A] with no card it could move
            # (`mode_choosable`), [B] once she has left play (glossary "banish"; 7.1.6). [A] with
            # fewer cards than it names is done as far as possible (1.2.3, `start_zone`). With
            # neither open the effect resolves with no effect (1.7.7). Rust `begin_lab_from`.
            if not self.mode_choosable(s,effect['operations'],owner,source,{'event':effect.get('event_context',{})}):
                choices=[c for c in choices if c.get('skip')]
            if self.own_card(s,source,effect.get('event_context')) is not None:
                choices.append({'alternative': True})
        if not choices:
            choices = [{'no_target': True}]
        return choices

    def singing_value(self,s,b):
        return self.rule_singing_value(s,b,max(self.cards[b.card]['cost'],self.keywords(s,b).get('Singer',0)))

    def _singers(self,s):
        return [b for b in s.players[s.active].board
                if self.cards[b.card]['type']=='Character' and b.ready and b.dry and not self.restricted(s,b,'sing')]

    @staticmethod
    def costless_activation(effect):
        """An activated ability with no cost at all: the "Once during your turn, you may …" kind."""
        cost=effect.get('cost') or {}
        return effect.get('trigger')=='activate' and not cost.get('exert') and not cost.get('ink') and not cost.get('extra')

    def costless_activation_usable(self,s,effect,b):
        """Whether a costless "Once during your turn, [if …,] you may [A] …" ability can be used now.

        Using it is choosing to do [A] (8.4.1, the same "Once during your turn, you may pay N ⬡
        to …" shape as Boost). While its "if" is false the effect doesn't apply (6.1.16.2: HeiHei -
        At the Crosswalk away from a location). When [A] can't be done, the use would resolve with
        no effect (6.1.4.1 an unpayable "you may pay", 6.1.5.1 no card to discard, 1.7.7 no legal
        move) and change nothing. Neither is offered: such a use doesn't fully resolve (6.1.1), so
        it wouldn't use up the once (6.1.13.2) and could be repeated without end.

        These are activated abilities (1.6.1) whose first step [A] is their cost (1.6.1.2), so [A]
        must be payable in full for the ability to be used (1.5.2, 4.4.3.4): an ink payment, a
        discard (Angel - Experiment 624, Goliath - Transformed Warrior, Rapunzel - Escaping the
        Tower) or a move (Carl's House - Flying High, HeiHei). See engine-rs/docs/RULES-DECISIONS.md."""
        seat,_=self.find(s,b.uid)
        context=self.source_snapshot(s,b)
        if effect.get('condition') and not self.condition_holds(s,effect['condition'],seat,b.uid,context):
            return False
        first=effect['operations'][0] if effect['operations'] else {}
        kind=first.get('op')
        p=s.players[seat]
        if kind=='pay':
            return bool(self.payments(p,first['amount']))
        if kind in {'discard_payment','discard_for_damage'}:
            return any(self.card_matches(c,first['filter']) for c in p.hand)
        if kind=='move_from_here':
            pool=[x.uid for x in p.board if self.cards[x.card]['type']=='Character'
                  and x.location==b.uid and not self.restricted(s,x,'move')]
            locations=[uid for uid in self._movement_locations(s,seat,first,b.uid,{'event':context}) if uid!=b.uid]
            return bool(self.filter_required_targets(s,pool,seat)) and bool(locations)
        if kind=='move_free':
            locations=self._movement_locations(s,seat,first,b.uid,{'event':context})
            pool=[uid for uid in self.targets(s,first['character_selector'],seat,b.uid,chosen=first.get('chosen_character',False),required=False)
                  if not self.restricted(s,self.find(s,uid)[1],'move')]
            if first['character_selector'].get('self'):
                pool=[uid for uid in pool if uid==b.uid]
            return any(any(not (first.get('different_location') and uid==self.find(s,c)[1].location) for uid in locations) for c in pool)
        return True

    def legal_actions(self,s):
        return self.rule_action_filter(s,self._legal_actions(s)+self.extra_play_actions(s))

    def free_move_refused(self,s,b,location,here):
        # Rule 6.1.10 (loops): whether the free move of `b` to `location` was already made this turn from
        # this position (`s.free_moves`; engine-rs game.rs `free_move_refused`). Made again, it would begin
        # the second pass of a loop that has already gone around once, and after a loop's passes "a new
        # action must be taken": the same move from the same position is not new. `here` holds this
        # position's `State.loop_parts` once worked out, which is only when a recorded free move is this
        # move with the characters placed as they are now.
        at=sorted([[x.uid,x.location] for p in s.players for x in p.board], key=lambda r: r[0])
        if not any(f[1]==at and f[2]==b.uid and f[3]==location.uid for f in s.free_moves):
            return False
        if 'parts' not in here:
            here['parts']=s.loop_parts()
        return [here['parts'][0],at,b.uid,location.uid] in s.free_moves

    def _legal_actions(self, s):
        if s.winner is not None:
            return []
        if s.singing:
            q=s.singing; selected=q['selected']; last=selected[-1] if selected else -1
            eligible=[b for b in self._singers(s) if b.uid>last]
            total=sum(self.singing_value(s,self.find(s,uid)[1]) for uid in selected)
            actions=[]
            if total>=q['required']:
                actions.append({'kind':'finish_singing'})
            for b in eligible:
                if total+sum(self.singing_value(s,c) for c in eligible if c.uid>=b.uid)>=q['required']:
                    actions.append({'kind':'choose_singer','source':b.uid})
            return actions
        if s.selection:
            selection=s.selection
            if selection.get('vm') and selection['kind']!='discard':
                return self.vm_choices(s)
            hand=s.players[selection['player']].hand
            return [{'kind':'discard_choice','indices':list(indices)}
                    for indices in combinations(range(len(hand)),min(selection['amount'],len(hand)))]
        if s.pending:
            e = s.pending[0]
            return [{'kind': 'resolve_action', **choice}
                    for choice in self._choices(s, e['effect'], e['controller'], e['source'])]
        if s.bag:
            owner = s.bag_owner if s.bag_owner is not None else s.active
            return [{'kind': 'resolve', 'index': i, **choice}
                    for i, e in enumerate(s.bag) if e['controller'] == owner
                    for choice in self._choices(s, e['effect'], owner, e['source'])]
        p = s.players[s.active]
        actions = []
        if self.can_ink(s,s.active) and self.ink_from_discard_allowed(s,s.active):
            actions.extend({'kind':'ink','index':i,'zone':'discard'} for i,cid in enumerate(p.discard) if self.cards[cid]['inkable'])
        for i, cid in enumerate(p.hand):
            c = self.cards[cid]
            actions.extend(self.variant_shift_actions(s,i,c))
            if c['inkable'] and self.can_ink(s,s.active):
                actions.append({'kind': 'ink', 'index': i})
            for payment in self.payments(p,self.play_cost(s,c)):
                for enter_exerted in self.entry_options(c):
                    actions.append({'kind': 'play', 'index': i, 'exerted': enter_exerted,**payment})
            shift_cost,shift_names=self.shift_option(s,c)
            if shift_cost is not None:
                for b in p.board:
                    if self.shift_base_matches(s,b,self.shift_rule(s,c)['filter']):
                        for payment in self.payments(p,self.play_cost(s,c,True,b.uid)):
                            for exerted in self.entry_options(c):
                                actions.append({'kind': 'shift', 'index': i, 'source': b.uid, 'exerted': exerted,**payment})
            if c['song']:
                for b in p.board:
                    singer = self.cards[b.card]
                    if singer['type'] == 'Character' and b.ready and b.dry and not self.restricted(s,b,'sing') and not self.restricted(s,b,'sing_alone') and self.singing_value(s,b)>=c['cost']:
                        actions.append({'kind': 'sing', 'index': i, 'source': b.uid})
                if 'Sing Together' in c['keywords'] and sum(self.singing_value(s,b) for b in self._singers(s))>=c['keywords']['Sing Together']:
                    actions.append({'kind':'begin_singing','index':i})
        challenges_exist = False
        quests_required = False
        # This position's `State.loop_parts`, worked out only if a free move needs them (`free_move_refused`).
        here = {}
        for b in p.board:
            c = self.cards[b.card]
            keywords=self.keywords(s,b)
            if b.ready:
                if (b.dry or self.permitted(s,b,'quest_drying')) and not b.no_quest and not self.restricted(s,b,'quest') and c['type'] == 'Character' and 'Reckless' not in keywords:
                    payments=self.turn_action_payments(s,b,'quest')
                    actions.extend({'kind':'quest','source':b.uid,**payment} for payment in payments)
                    quests_required |= bool(payments) and 'Adventurous' in keywords
                if (b.dry or 'Rush' in keywords) and not b.no_challenge and not self.restricted(s,b,'challenge') and c['type'] == 'Character' and 'Adventurous' not in keywords:
                    eligible = [t for t in s.players[1 - s.active].board if (not t.ready or self.cards[t.card]['type']=='Location' or self.permitted(s,b,'challenge_ready') or self.rule_challenge_ready(s,b,t)) and self.cards[t.card]['type'] in {'Character','Location'}
                                and not self.restricted(s,t,'be_challenged')
                                and ('Evasive' not in self.keywords(s,t) or 'Evasive' in keywords or 'Alert' in keywords)]
                    guards = [t for t in eligible if self.cards[t.card]['type']=='Character' and 'Bodyguard' in self.keywords(s,t)]
                    # Bodyguard constrains choosing a character, not a location.
                    if guards:
                        eligible = guards + [t for t in eligible if self.cards[t.card]['type']=='Location']
                    for t in eligible:
                        for payment in self.turn_action_payments(s,b,'challenge'):
                            actions.append({'kind':'challenge','source':b.uid,'target':t.uid,**payment})
                            if 'Reckless' in keywords:
                                challenges_exist=True
            if 'Boost' in c['keywords'] and not b.boosted:
                for payment in self.payments(p,c['keywords']['Boost']):
                    actions.append({'kind': 'boost', 'source': b.uid,**payment})
            if c['type'] == 'Character' and not self.restricted(s,b,'move'):
                for location in p.board:
                    lc = self.cards[location.card]
                    if lc['type']=='Location' and b.location != location.uid:
                        # Rule 6.1.10 (loops): free moves can go around between locations without end, and
                        # after a loop's passes "a new action must be taken" (`free_move_refused`).
                        if s.free_moves and self.move_cost(s,s.active,b,location)==0 and self.free_move_refused(s,b,location,here):
                            continue
                        for amount,discount in self.move_payment_options(s,s.active,b,location):
                            for payment in self.payments(p,amount):
                                actions.append({'kind':'move','source':b.uid,'target':location.uid,**discount,**payment})
            for i, effect in enumerate(self.abilities(s,b)):
                cost = effect['cost']
                if effect['trigger'] != 'activate':
                    continue
                if effect.get('limit') and s.resolved_counts.get(self.ability_limit_key(s,effect,b.uid,instance=b.card.instance),0)>=effect['limit']:
                    continue
                if self.costless_activation(effect) and not self.costless_activation_usable(s,effect,b):
                    continue
                if cost.get('exert') and (not b.ready or (c['type'] == 'Character' and not b.dry)):
                    continue
                for payment in self.payments(p,cost.get('ink',0)):
                    for extra in self.extra_cost_choices(s,s.active,b.uid,cost):
                        actions.append({'kind': 'activate', 'source': b.uid, 'effect': i,**payment,**extra})
        if not challenges_exist and not quests_required:
            actions.append({'kind': 'end'})
        return actions

    def _execute_flat(self, s, effect, owner, source, choice):
        if effect.get('condition') and not self.condition_holds(s,effect['condition'],owner,source,effect.get('event_context')):
            return
        if choice.get('skip'):
            return
        if choice.get('alternative'):
            seat, b = self.find(s, source)
            if b:
                self._remove(s, seat, b, 'discard')
            return
        succeeded = True
        for index, op in enumerate(effect['operations']):
            if op.get('requires_previous') and not succeeded:
                continue
            p = s.players[owner]
            seat, target = self.find(s, choice.get('target'))
            kind = op['op']
            if 'selector' in op and target is None:
                succeeded = False
                continue
            succeeded = True
            if kind == 'draw':
                self._draw(p, op['amount'],s,owner)
            elif kind == 'lore':
                for recipient in ([owner,1-owner] if op.get('side')=='both' else [owner]):
                    s.players[recipient].lore += op['amount']
            elif kind == 'gain_drops':
                recipient=owner if op.get('side','own')=='own' else 1-owner
                self._gain_ink_drops(s,recipient,op['amount'])
            elif kind == 'ramp_top':
                if p.deck:
                    self._put_inkwell(s,owner,[p.deck.pop(0)],exerted=op['exerted'],origin_zone='deck')
            elif kind == 'to_ink':
                self._remove(s,seat,target,'inkwell',ink_exerted=op['exerted'])
            elif kind == 'opponent_loses_lore':
                for recipient in ([owner,1-owner] if op.get('side')=='both' else [1-owner]):
                    s.players[recipient].lore=max(0,s.players[recipient].lore-op['amount'])
            elif kind == 'discard':
                s.selection={'player':owner,'owner':owner,'source':source,'amount':op['amount'],
                             'remaining':effect['operations'][index+1:]}
                return
            elif kind == 'discard_own_hand':
                self.discard_hand_cards(s,owner,range(len(p.hand)))
            elif kind == 'return_hand':
                self._remove(s, seat, target, 'hand')
            elif kind == 'banish':
                self._remove(s, seat, target, 'discard')
            elif kind == 'ready':
                # Readying turns an exerted card upright (glossary "ready", 5.1.1.1); a card already
                # ready, or one that can't ready, isn't readied. "[A]. If you do, [B]" then stops at
                # [A] (6.1.5.1); an independent "They can't quest" sentence applies either way
                # (6.1.4, 6.2.5).
                performed=not target.ready and self._ready(s,seat,target)
                if performed or not op.get('restriction_conditional'):
                    target.no_quest |= op.get('no_quest', False)
                    target.no_challenge |= op.get('no_challenge', False)
            elif kind == 'damage':
                self.start_damage_batch(s,self.ability_damage_rows(s,op,owner,target,{'event':effect.get('event_context',{})}))
            elif kind == 'heal':
                before=target.damage
                target.damage = max(0, target.damage - choice.get('amount',op['amount']))
                if before>target.damage:
                    self._emit(s,'healed',seat,target,amount=before-target.damage,by_owner=owner)
            elif kind == 'grant':
                for key,value in op['keywords'].items():
                    if self.rule_restricted(s,target,'gain_'+key):
                        continue
                    target.granted[key]=target.granted.get(key,0)+value if key in {'Challenger','Resist'} else max(target.granted.get(key,0),value)
            elif kind == 'exert':
                self._exert(s,seat,target)
            elif kind == 'modify':
                if op.get('source_strength'):
                    self._emit(s,'support_chosen',seat,target,by_owner=owner)
                source_context={**effect.get('event_context',{})}
                source_context.setdefault('source_strength',op.get('fallback',0))
                amount=self.quantity(s,{'kind':'source_stat','stat':'strength'},owner,source,source_context) if op.get('source_strength') else op['amount']
                target.modifiers[op['stat']] = target.modifiers.get(op['stat'], 0) + amount
            elif kind=='apply':
                self.add_timed(s,owner,target,op)
            elif kind == 'banish_source':
                source_owner, origin = self.find(s, source)
                if origin:
                    self._remove(s, source_owner, origin, 'discard')
            elif kind == 'damage_all':
                self.start_damage_batch(s,self.ability_damage_rows(s,op,owner,context={'event':effect.get('event_context',{})}))
            elif kind == 'banish_all':
                self.remove_batch(s,[(seat,b) for seat,p in enumerate(s.players) for b in p.board if self.cards[b.card]['type']=='Character'],'discard')
            elif kind == 'discard_hands':
                for seat in (s.active,1-s.active):
                    self.discard_hand_cards(s,seat,range(len(s.players[seat].hand)))
            elif kind == 'draw_both':
                for seat in (s.active,1-s.active):
                    self._draw(s.players[seat],op['amount'],s,seat)
            else:
                raise UnsupportedCard('Unknown executable operation: ' + kind)

    def step(self, state, action, check_legal=True):
        if check_legal and action not in self.legal_actions(state):
            raise IllegalAction(str(action))
        s = deepcopy(state)
        p = s.players[s.active]
        kind = action['kind']
        if kind.startswith('vm_'):
            self.resume_vm(s,action)
            if not s.pending and not s.selection and s.resolving_card:
                owner,cid=s.resolving_card
                self._to_discard(s,owner,[cid],'play')
                s.resolving_card=None
        elif kind=='play_rule':
            self.perform_play_rule(s,action)
        elif kind=='shift_variant':
            self.perform_variant_shift(s,action)
        elif kind == 'ink':
            self.perform_ink(s,action)
        elif kind=='begin_singing':
            cid=p.hand[action['index']]
            s.singing={'index':action['index'],'card':cid,'required':self.cards[cid]['keywords']['Sing Together'],'selected':[]}
            s.public_events.append({'event':'reveal','player':s.active,'card':cid})
        elif kind=='choose_singer':
            s.singing['selected'].append(action['source'])
        elif kind in {'play', 'sing', 'shift','finish_singing'}:
            index=s.singing['index'] if kind=='finish_singing' else action['index']
            # Determine the cost with the announced card still in hand (4.3.2).
            announced=self.cards[p.hand[index]]
            total_cost=self.play_cost(s,announced,kind=='shift',action.get('source') if kind=='shift' else None)
            self.consume_static_payments(s,s.active,announced)
            consumed=self.payment_modifiers(s,announced,kind=='shift')
            s.timed=[r for r in s.timed if r not in consumed]
            cid = p.hand.pop(index)
            card = self.cards[cid]
            singing_uids=[]
            if kind=='finish_singing':
                singers=[self.find(s,uid)[1] for uid in s.singing['selected']]
                singing_uids=[b.uid for b in singers]
                s.singing=None
                for singer in singers:
                    singer.ready=False
                for singer in singers:
                    self._emit(s,'exerted',s.active,singer)
                    self._emit(s,'sung',s.active,singer,song=cid,together=True)
            elif kind == 'sing':
                _, singer = self.find(s, action['source'])
                singing_uids=[singer.uid]
                self._exert(s,s.active,singer)
                self._emit(s,'sung',s.active,singer,song=cid,together=False)
            elif kind != 'shift':
                self._spend(s,s.active,total_cost,action)
            if card['type'] == 'Action':
                self._emit(s,'played',s.active,card=cid,paid=0 if kind in {'sing','finish_singing'} else total_cost)
                # Action resolution is mandatory before any triggers can resolve.
                actions = [e for e in card['effects'] if e['trigger'] == 'action']
                for e in actions:
                    program=deepcopy(e)
                    program['event_context']={'played_with_drop':bool(action.get('drops')),'source_instance':cid.instance,
                                              'source_card':str(cid),'source_type':'Action',
                                              'sang_this_song':kind in {'sing','finish_singing'},'song_singers':singing_uids}
                    s.pending.append({'controller': s.active, 'source': None, 'card': cid, 'effect': program})
                if actions:
                    s.resolving_card = (s.active, cid)
                else:
                    self._to_discard(s,s.active,[cid],'play')
            else:
                preplay_observers=[]
                covered=[]
                if kind == 'shift':
                    _, b = self.find(s, action['source'])
                    self._spend(s,s.active,total_cost,action)
                    b,preplay_observers,covered=self.cover_shift_bases(s,s.active,cid,[b],
                        exerted=bool(action.get('exerted')),spent_drops=action.get('drops',0))
                else:
                    b = Permanent(s.next_uid, cid, ready=not action.get('exerted', False))
                    b.played_with_drop=bool(action.get('drops'))
                    s.next_uid += 1
                    p.board.append(b)
                self.apply_entry(s,b)
                self._queue(s, s.active, b, 'played')
                self._emit(s,'played',s.active,b,paid=total_cost,extra_observers=preplay_observers,
                           shifted=kind=='shift',covered=covered)
                self.queue_entry_reward(s,s.active,b,bool(action.get('exerted')))
        elif kind == 'quest':
            _, b = self.find(s, action['source'])
            self.spend_turn_action_tax(s,b,'quest',action)
            self._exert(s,s.active,b)
            p.lore += max(0, self.stat(b, 'lore',s))
            self._queue(s, s.active, b, 'quests')
            self._emit(s,'quested',s.active,b)
        elif kind == 'activate':
            _, b = self.find(s, action['source'])
            effect = self.abilities(s,b)[action['effect']]
            self._spend(s,s.active,effect['cost'].get('ink',0),action)
            if effect['cost'].get('exert'):
                self._exert(s,s.active,b)
            program=deepcopy(effect)
            if self.costless_activation(effect):
                # Using a costless "Once during your turn, you may [A] …" ability is choosing to do
                # [A] (8.4.1): its "may", or its "you may pay N ⬡", isn't asked again. Declining
                # after using it would change nothing and leave it unused (6.1.1, 6.1.13.2).
                program['optional']=False
                if program['operations'] and program['operations'][0].get('op')=='pay':
                    program['operations'][0]['optional']=False
            program['event_context']=self.source_snapshot(s,b)
            program['event_context'].update(self.pay_extra_costs(s,s.active,b.uid,effect['cost'],action))
            s.pending.append({'controller': s.active, 'source': b.uid, 'card': b.card, 'effect': program})
        elif kind == 'resolve_action':
            e = s.pending.pop(0)
            self._execute(s, e['effect'], e['controller'], e['source'], action)
            if not s.pending and not s.selection and s.resolving_card:
                owner, cid = s.resolving_card
                self._to_discard(s,owner,[cid],'play')
                s.resolving_card = None
        elif kind == 'discard_choice':
            selection=s.selection
            discarded=self.discard_hand_cards(s,selection['player'],action['indices'])
            s.selection=None
            if selection.get('vm'):
                selection['context']['success']=True
                selection['context']['discarded_cards']=discarded
                if not discarded:
                    # 6.1.1: no card discarded (an empty hand, or a computed 0) didn't happen.
                    # Fewer than the text says because the hand ran out is as much as possible
                    # (1.2.3), a normal resolution.
                    self.limit_unresolved(selection['context'])
                self._run_program(s,selection['remaining'],selection['owner'],selection['source'],selection['context'])
            else:
                self._execute(s, {'operations':selection['remaining'],'optional':False,'alternative':None},
                              selection['owner'],selection['source'],{})
            if not s.pending and not s.selection and s.resolving_card:
                owner,cid=s.resolving_card
                self._to_discard(s,owner,[cid],'play')
                s.resolving_card=None
        elif kind == 'resolve':
            e = s.bag.pop(action['index'])
            self._execute(s, e['effect'], e['controller'], e['source'], action)
        elif kind == 'challenge':
            _, attacker = self.find(s, action['source'])
            self.spend_turn_action_tax(s,attacker,'challenge',action)
            defender_owner, defender = self.find(s, action['target'])
            self._exert(s,s.active,attacker)
            s.challenge={'attacker':attacker.uid,'defender':defender.uid,'phase':'declaration'}
            self._emit(s,'challenges',s.active,attacker,other_uid=defender.uid,other_card=defender.card)
            self._emit(s,'challenged',defender_owner,defender,other_uid=attacker.uid,other_card=attacker.card)
        elif kind == 'boost':
            # Boost N (8.4.1): paying N ink is the cost (6.1.5); once paid, the ability is used and
            # resolves (4.4.4). It has fully resolved, and spent its "once" (6.1.13.2), only when the top
            # card went under: with an empty deck nothing does (1.2.3), so it isn't fully resolved
            # (6.1.1) and may be paid again this turn (RULES-DECISIONS section 15).
            _, b = self.find(s, action['source'])
            self._spend(s,s.active,self.cards[b.card]['keywords']['Boost'],action)
            self._emit(s,'boost_used',s.active,b)
            if p.deck:
                b.under.append({'card': p.deck.pop(0), 'faceup': False})
                b.boosted = True
                self._emit(s,'under_put',s.active,b)
        elif kind == 'move':
            _, b = self.find(s, action['source'])
            _, location = self.find(s, action['target'])
            # Rule 6.1.10 (loops): a free move is noted with the position it is made from, before the
            # move changes it (`legal_actions`, `free_move_refused`).
            if self.move_cost(s,s.active,b,location)==0 and not action.get('move_discounts'):
                base,at=s.loop_parts()
                s.free_moves.append([base,at,b.uid,location.uid])
            self._spend(s,s.active,self.consume_move_discounts(s,s.active,b,location,action),action)
            b.location = location.uid
            self._emit(s,'moved',s.active,b,location=location.uid)
        elif kind == 'end':
            s.phase='ending'
            s.ending_stage='triggers'
            self._emit(s,'turn_end',s.active)
        else:
            raise IllegalAction(kind)
        s.trace.append({'seat': state.selection['player'] if state.selection else state.pending[0]['controller'] if state.pending else state.bag_owner if state.bag else state.active,
                        'turn': state.turn, 'action': action})
        if s.entry_queue and not s.selection and not s.pending:
            self._run_program(s,[],s.active,None,{'success':True,'event':{}})
        if not s.selection and not s.pending:
            # The last choice of a capped readying ('vm_applied_ready', Marshmallow - Cranky
            # Climber's ICY BLAST) is part of the Ready step's readying (3.2.1.1), none of 1.8.1's
            # occasions: `finish_ready_step` has just made that step's check and, with the bag empty,
            # the Set step's. A check here would follow the Set step's location lore (3.2.2.2) before
            # the bag's abilities resolve (3.2.2.3).
            if kind!='vm_applied_ready':
                self._check(s)
            self.advance_action_queue(s)
            if not s.pending:
                self._advance_phases(s)
        self.assert_invariants(s)
        return s

    def _finish_end(self,s):
        # Rules 3.4.1-3.4.2: expiry and resulting triggers finish before the
        # final end-turn check and the following player's Ready/Set/Draw steps.
        if not s.players[s.active].deck:
            s.winner=1-s.active
            return
        s.active=1-s.active
        s.turn+=1
        s.phase='starting'
        s.resolved_counts={}
        s.history=[]
        s.free_moves=[]
        p=s.players[s.active]
        p.inked=False
        p.inked_count=0
        s.starting_stage='ready'
        if self.begin_capped_ready(s):
            return
        self.ready_batch(s,s.active,list(p.board),inkwell=True)
        self.finish_ready_step(s)

    def turn_effects_active(self,s):
        # The Ready step readies first (3.2.1.1); effects that apply "during your turn" start
        # applying after that (3.2.1.2), so they and the rows waiting for "their next turn"
        # (`timed_for`) don't apply in the 'ready' stage, the capped readying's choice included.
        # Rules-derived from the numbered procedure (OQ-6, answer A); rules_tests/test_ready_step_order.py.
        return not (s.phase=='starting' and s.starting_stage=='ready')

    def during_turn(self,s,owner):
        return self.turn_effects_active(s) and s.active==owner

    def finish_ready_step(self,s):
        p=s.players[s.active]
        # 3.2.1: ready simultaneously, start during-turn effects, expire start
        # durations, then add at-start triggers. No bag resolution until Set.
        s.starting_stage='ready_complete'
        # 3.2.1.2: the rows "during their next turn" start applying, their keywords gained now (D15).
        self.start_waiting_rows(s)
        self.expire_timed(s,'start')
        self.expire_timed(s,'ready')
        self._emit(s,'turn_start',s.active)
        self._check(s)
        if s.winner is not None:
            return
        s.starting_stage='set'
        for b in p.board:
            b.dry=True
            b.boosted=False
            if self.cards[b.card]['type']=='Location':
                p.lore+=max(0,self.stat(b,'lore',s))
        # 3.2.2.2: the location lore "isn't a triggered ability and doesn't use the bag", so it is
        # none of the occasions 1.8.1 lists for the game state check (1.8.5: "Conditions are met
        # only when the game state check occurs"). Still in the Set step, 3.2.2.3 resolves the bag's
        # Ready- and Set-step abilities, and the first check after the lore is the one after the
        # first of them has resolved (6.7.5, 7.7.4.3; `step`'s check after that 'resolve'): a player
        # the lore took to 20 wins there (1.8.1.1), before the bag's other abilities. Only with the
        # bag empty is the next check the one at the end of the Set step, made here.
        if not s.bag:
            self._check(s)

    def _finish_start(self,s):
        s.phase='main'
        s.starting_stage=None
        self._draw(s.players[s.active],1,s,s.active)
        self._check(s)

    def _advance_phases(self,s):
        while not s.bag and not s.selection and not s.pending and s.winner is None:
            if s.challenge:
                if s.challenge['phase']=='declaration':
                    self._challenge_damage(s)
                else:
                    s.challenge=None
                    self.expire_timed(s,'challenge')
            elif s.phase=='ending':
                if s.ending_stage=='triggers':
                    s.ending_stage='expiry'
                    for p in s.players:
                        for b in p.board:
                            b.no_quest=b.no_challenge=False
                            b.modifiers.clear(); b.granted.clear()
                    self.expire_timed(s,'end')
                    self.expire_floating(s,'end')
                    self._check(s)
                else:
                    self._finish_end(s)
            elif s.phase=='starting':
                self._finish_start(s)
            else:
                break

    def _challenge_damage(self,s):
        frame=s.challenge; frame['phase']='damage'
        ao,a=self.find(s,frame['attacker']); do,d=self.find(s,frame['defender'])
        if not a or not d:
            return
        dealt_base=self.challenge_base_damage(s,a,self.stat(a,'strength',s))
        taken_base=self.challenge_base_damage(s,d,self.stat(d,'strength',s)) if self.cards[d.card]['type']!='Location' else 0
        dealt=max(0,dealt_base-self.keywords(s,d).get('Resist',0))
        taken=max(0,taken_base-self.keywords(s,a).get('Resist',0))
        if self.restricted(s,d,'damage_dealt'):
            dealt=dealt_base=0
        if self.restricted(s,a,'damage_dealt'):
            taken=taken_base=0
        # 4.6.9 Example C: a character that "takes no damage from the challenge" "won't be dealt
        # any damage", so nothing is dealt to it: no "damage_dealt", and no "would be dealt
        # damage" replacement applies to it (RULES-CHECK B14).
        if self.restricted(s,d,'challenge_damage'):
            dealt=dealt_base=0
        if self.restricted(s,a,'challenge_damage'):
            taken=taken_base=0
        # 4.6.6.1-4.6.6.2, 1.9.4.3: the damage dealt is the total after Resist.
        dealt_total,taken_total=dealt,taken
        frame['damage_pending']={}
        self.start_damage_batch(s,[{'target':d.uid,'amount':dealt,'dealt_amount':dealt_base,'total':dealt_total,'method':'deal','by_owner':ao,'by_uid':a.uid,'origin':'challenge',
                                   'damage_source_type':'Character','damage_source_owner':ao},
                                  {'target':a.uid,'amount':taken,'dealt_amount':taken_base,'total':taken_total,'method':'deal','by_owner':do,'by_uid':d.uid,'origin':'challenge',
                                   'damage_source_type':'Character','damage_source_owner':do}],
                                {'kind':'challenge'})

    def inventory(self, s):
        cards = [c for p in s.players for c in
                 p.deck + p.hand + p.discard + p.inkwell + [b.card for b in p.board]]
        cards.extend(u['card'] for p in s.players for b in p.board for u in b.under)
        cards.extend(e['card'] for e in s.limbo)
        cards.extend(e['card'] for e in s.action_queue if 'card' in e)
        if s.resolving_card:
            cards.append(s.resolving_card[1])
        return dict(Counter(cards))

    def assert_invariants(self, s):
        if self.inventory(s) != s.initial_counts:
            raise AssertionError('Card conservation violated.')
        instances=[getattr(c,'instance',None) for c in physical_cards(s)]
        if None in instances or sorted(instances)!=s.initial_physical:
            raise AssertionError('Physical card identity was duplicated, lost, or invented.')
        ids = [b.uid for p in s.players for b in p.board]
        if len(ids) != len(set(ids)):
            raise AssertionError('Duplicate instance identity.')
        for p in s.players:
            if p.inked_count<0:
                raise AssertionError('Negative normal-inking count.')
            if not 0 <= p.ready_ink <= len(p.inkwell):
                raise AssertionError('Invalid ink accounting.')
            if p.ink_drops<0:
                raise AssertionError('Negative ink drops.')
            if any(b.damage < 0 for b in p.board):
                raise AssertionError('Negative damage.')

    def observation(self, s, seat):
        """Policy interface: own hand; both public boards; no deck order/opponent hand."""
        def public_board(p):
            entries = [asdict(b) for b in p.board]
            for original,b in zip(p.board,entries):
                b['effects']=self.abilities(s,original)
                b['classifications']=sorted(self.classifications(s,original))
                b['under'] = [{'faceup':u['faceup'], 'card':u['card'] if u['faceup'] else None} for u in b['under']]
            return entries
        observation={'seat': seat, 'active': s.active, 'turn': s.turn,
                'bag': deepcopy(s.bag), 'pending': deepcopy(s.pending), 'selection':self.selection_observation(s,seat),
                'public_events':deepcopy(s.public_events),
                'singing':deepcopy(s.singing),
                'players': [{'hand': list(p.hand) if i == seat else None,
                             'hand_size': len(p.hand), 'deck_size': len(p.deck),
                             'public_deck_top':p.deck[0] if p.deck and self.public_deck_top(s,i) else None,
                             'board': public_board(p), 'discard': list(p.discard),
                             'ink_size': len(p.inkwell), 'ready_ink': p.ready_ink, 'ink_drops':p.ink_drops, 'inked_count':p.inked_count,'lore': p.lore}
                            for i, p in enumerate(s.players)]}
        def public(value):
            if isinstance(value,dict):
                return {k:public(v) for k,v in value.items() if k not in {'source_instance','event_instance','card_instance','under_instances',
                                                                            'source_stay','event_stay','under_stays','exact_stay','exact_stays'}}
            if isinstance(value,list):
                return [public(v) for v in value]
            return value
        # CardRef carries internal identity, but a policy receives plain JSON
        # strings and cannot infer an initial deck position from that identity.
        return json.loads(json.dumps(public(observation),ensure_ascii=False))

    def replay_digest(self, s):
        return hashlib.sha256(json.dumps(s.trace, sort_keys=True).encode()).hexdigest()
