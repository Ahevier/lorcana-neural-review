"""Choice-preserving effect continuations derived from rules 6.1 and 6.7.

No source card names occur here. Private choices stay private; resolving an effect
can pause for input without allowing another turn action or a premature state check.
"""
from copy import deepcopy
from contextvars import ContextVar
from card_identity import discard_stay,physical_cards,same_stay
from floating import FLOAT_OPERATORS
from batch_rules import BATCH_OPERATORS
from movement_rules import MOVE_OPERATORS
from zone_rules import ZONE_OPERATORS
from control_rules import CONTROL_OPERATORS,freeze_refill
from shift_rules import SHIFT_OPERATORS
from play_rules import PLAY_OPERATORS
from linked_rules import LINKED_OPERATORS
from choice_rules import CHOICE_OPERATORS
from cost_patterns import COST_OPERATORS
from cost_patterns import printed_names
from reveal_rules import REVEAL_OPERATORS
from predicate_rules import COUNTED_QUANTITY_KINDS
from ink_rules import INK_OPERATORS
from damage_rules import DAMAGE_OPERATORS
from applied_rules import APPLIED_OPERATORS
from chosen_rules import text_chooses

# The rule families `_run_program_steps` hands an instruction to before its target step.
VM_STEP_FAMILIES=(DAMAGE_OPERATORS,APPLIED_OPERATORS,COST_OPERATORS,CHOICE_OPERATORS,PLAY_OPERATORS,INK_OPERATORS,
                  ZONE_OPERATORS,BATCH_OPERATORS,REVEAL_OPERATORS)


VM_OPERATORS={'optional','branch','if','look','recover','bottom_deck','shuffle_deck',
              'self_op','group','discard_player','take_under','put_hand_under','pay','payment_modifier','move_damage'}
VM_OPERATORS.add('play_free')
VM_OPERATORS.add('ready_ink')
VM_OPERATORS |= {'player_choose','choose_group'}
VM_OPERATORS.add('zone_card')
VM_OPERATORS |= {'under_top','recover_event'}
VM_OPERATORS.add('player_draw')
VM_OPERATORS |= FLOAT_OPERATORS | REVEAL_OPERATORS | BATCH_OPERATORS | MOVE_OPERATORS | ZONE_OPERATORS | CONTROL_OPERATORS | SHIFT_OPERATORS | PLAY_OPERATORS | LINKED_OPERATORS | CHOICE_OPERATORS | COST_OPERATORS | INK_OPERATORS
VM_OPERATORS |= {'discard_payment','discard_for_damage'}
VM_OPERATORS.add('effect_block')
VM_OPERATORS.add('top_deck')
VM_OPERATORS |= DAMAGE_OPERATORS
VM_OPERATORS |= APPLIED_OPERATORS
_RESOLUTION_CONTEXT=ContextVar('lorcana_resolution_context',default=None)


class ResolutionMixin:
    def healing_maximum(self,op,target):
        special=op.get('name_amount')
        return special['amount'] if special and self.card_matches(target.card,{'names':special['names']}) else op['amount']

    def current_resolution_context(self,s,source):
        active=_RESOLUTION_CONTEXT.get()
        if active and active[0] is self and active[1]==source:
            return active[2]
        if s.selection and s.selection.get('source')==source:
            return s.selection.get('context',{})
        return {}

    def record_chosen(self,s,chooser,uid,source,context,choice=None):
        """Record an actual in-play selection, separate from fixed references.

        Every card picked as the effect resolves counts as selected for "other" later in the same
        effect (6.1.6). It is recorded as chosen, the event that "chosen" listeners see (Tod -
        Knows All the Tricks, Flynn Rider - High-Climbing Rogue), only when the pick is a choice
        (docs/RULES-DECISIONS.md section 17). `choice` says which picks are:
        - None: the ability's text decides (`context['chooses']`, chosen_rules.text_chooses). A
          pick is a choice when the text calls it one, "choose" or "chosen" (6.1.3.1 Example A;
          6.7.3 and the glossary's "requirement": "up to 2 chosen characters" is a choice, "a
          character" a selection; 8.15.2). Pluto - Rescue Dog's "one of your characters",
          Recovered Page's "one of your characters or locations with Boost" and I'm Never Not by
          Your Side's "any number of your characters" choose nothing.
        - True: a choice whatever the text says, because a rule makes it one. Moving a character
          chooses the character and the location (4.7.1: "A player can choose only their
          characters to move. A player can choose only their locations to move characters to";
          4.7.3.1, 4.7.4), whether a turn action or an effect moves it: Hyperia City Express's
          "Move a character of yours to a location" chooses both (movement_rules).
        - False: never a choice: a "this character" reference ("move ... damage ... to this
          character")."""
        _,target=self.find(s,uid)
        if target:
            context.setdefault('selected_targets',[]).append(uid)
            if not (context.get('chooses',True) if choice is None else choice):
                return
            event=context.get('event',{})
            origin=self.live_source(s,source,event)
            source_type=event.get('source_type') or (self.cards[origin.card]['type'] if origin else None)
            source_card=event.get('source_card') or (str(origin.card) if origin else None)
            self._emit(s,'chosen',chooser,target,choosing_source_uid=source,
                       choosing_source_type=source_type,choosing_source_card=source_card)

    def first_operation(self,operations):
        first=operations[0] if operations else {}
        while first.get('op')=='effect_block':
            first=first['operations'][0] if first['operations'] else {}
        return first

    # Instruction kinds `_run_program_steps` runs before its target step, by themselves; with the
    # rule families in `VM_STEP_FAMILIES` they are never asked there for one chosen target.
    VM_OWN_STEP_KINDS=frozenset({'batch_damage','branch','choose_group','discard','discard_payment','discard_player',
                                 'effect_block','group','if','look','optional','pay','payment_modifier','play_free',
                                 'player_choose','player_draw','put_hand_under','ready_ink','recover','recover_event',
                                 'refill_hand','refill_prepared','self_op','shuffle_deck','spawn_trigger','take_under',
                                 'temporary_return','zone_card'})

    def open_modes(self,s,branches,owner,source,context):
        """The modes of a "choose one" (`branch`, `choice_mode`) that can be chosen now.

        6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] ... If
        [A] can't be chosen, then [B] has to be chosen, and vice versa." Its example: "If the player
        doesn't or can't choose and discard a card, they must banish Megara." A mode can't be
        chosen only when it can't be done at all (docs/RULES-DECISIONS.md section 8, decision 4);
        none open: the effect resolves with no effect (1.7.7). A mode that can be done in part can
        be chosen, and it is done as far as possible (6.1.5.2 has no "completely"; 1.2.3, 6.1.2);
        see `mode_choosable`."""
        return [i for i,mode in enumerate(branches) if self.mode_choosable(s,mode,owner,source,context)]

    def mode_choosable(self,s,operations,owner,source,context):
        """Whether one mode (a list of instructions) can be chosen (6.1.5.2, see `open_modes`).

        A mode that can be done in part can be chosen (docs/RULES-DECISIONS.md section 8, decision
        4: 6.1.5.2, 1.2.3, 6.1.2): Baloo - Carefree Bear's "Each player chooses and discards a card"
        while only one player has a card is open, and that player discards. So a mode is open while
        any part of it is (`_mode_part_choosable`). A part can't be done at all when it would do
        nothing whatever the player does:
        - a required choice with no legal option: a choice is legal only if it meets all defined
          requirements without violating any limiters (6.7.3, 6.1.3.1), and an opposing card with
          Ward can't be chosen (8.15.1); with no legal choice the effect resolves with no effect
          (1.7.7);
        - an "if" whose condition is false: the effect doesn't apply (6.1.16.2) and resolves with
          no effect (6.7.2.1);
        - an "each"/"all" instruction over no card, a draw or mill from an empty deck: it moves or
          changes no card, so it resolved with no effect and didn't happen (6.1.1; decision 2,
          RULES-DECISIONS section 6);
        - a "may" whose instruction has no legal card to act on (6.1.4 gives the player the choice
          of doing it; 1.7.7 leaves nothing to do);
        - an instruction on "this character" once the ability's card has left play: it has no card
          to act on and doesn't happen (7.1.6, 6.1.1, 6.1.11.1; the VM's `self_op` finds no card).
        Rust `lab_mode_open` (lab_exec.rs) decides the same."""
        previous=True
        for op in operations:
            if op.get('requires_previous') and not previous:
                continue
            previous=self._mode_part_choosable(s,op,owner,source,context)
            if previous:
                return True
        return False

    def _mode_part_choosable(self,s,op,owner,source,context):
        """Whether one part of a mode can be done at all (`mode_choosable`; Rust `lab_part_open`)."""
        kind=op['op']
        event=context.get('event')
        if op.get('condition') and not self.condition_holds(s,op['condition'],owner,source,event):
            # The VM skips the instruction (`_run_program_steps`): while the checked condition is
            # false the effect doesn't apply (6.1.16.2), so it does nothing.
            return False
        if kind=='effect_block':
            return self.mode_choosable(s,op['operations'],owner,source,context)
        if kind=='if':
            # "If [Condition], [Effect]": while the condition is false the effect doesn't apply
            # (6.1.16.2), and the effect resolves with no effect (6.7.2.1). Only the instructions
            # the check selects can be done: "then" while it holds, "else" ("Otherwise") while it
            # doesn't. Firefly Swarm: "If 2 or more other cards were put into your discard this
            # turn, banish chosen character"; Rivera Family Photo: "If you have 10 or more cards in
            # your discard, gain 1 lore".
            matched=self.condition_holds(s,op['predicate'],owner,source,event)
            branch=op.get('then',[]) if matched else op.get('else',[])
            return self.mode_choosable(s,branch,owner,source,context)
        if kind in {'branch','choice_mode'}:
            return bool(self.open_modes(s,op['branches'],owner,source,context))
        if kind=='optional':
            # "You may [A]": the player chooses whether it happens as it resolves (6.1.4), so it can
            # be done while [A] can; with no legal card for [A] it resolves with no effect (1.7.7).
            # Buzz Lightyear - Providing Cover: "You may return an action card with cost 2 or less
            # from your discard to your hand" with no such card in the discard. Declining runs its
            # `else`, so it can be done while either can (Rust `lab_mode_open`).
            return (self.mode_choosable(s,op['operations'],owner,source,context)
                    or bool(op.get('else')) and self.mode_choosable(s,op['else'],owner,source,context))
        if kind=='self_op':
            # "This character ..." is the ability's own card (`own_card`): the VM runs the
            # instruction on it, and finds no card once that card has left play (7.1.6: it is a new
            # card; a permanent that enters later gets a fresh uid) or, with
            # SHIFTED_ONTO_SOURCE_IS_STACK False, once a card is shifted onto it (B29), so the
            # instruction doesn't happen (6.1.1, 6.1.11.1). Such a mode can't be done at all, whatever the player does,
            # so it can't be chosen (decision 4; 6.1.5.2) and the other mode has to be. While the
            # card is in play the mode is its instruction on that card, as the VM runs it. Tramp -
            # Quick on His Feet, GIVE CHASE: "This character gains Rush this turn" after The Robot
            # Queen's damage banished him leaves "Exert chosen character with 1 ¤ or less"; every mode
            # of Camilo Madrigal - Prankster and of Mrs. Incredible - Super Stretchy is on "this
            # character", so with the card gone the effect resolves with no effect (1.7.7). Rust
            # `lab_part_open`.
            card=self.own_card(s,source,context.get('event'))
            return card is not None and self._mode_part_choosable(s,{**op['operation'],'ref_uid':card.uid},owner,source,context)
        if kind=='group':
            # "Each [X] ...": every match, Ward cards too, since nothing is chosen (8.15.2): the
            # VM's `group` list. Over no card it does nothing (6.1.1; decision 2, RULES-DECISIONS
            # section 6): Trust In Me's "Each opposing character gets -1 ◊ until the start of your
            # next turn" with no opposing character.
            return bool(self.targets(s,op['selector'],owner,source,chosen=False))
        facts={**context,**context.get('event',{})}
        # A draw or a mill takes cards from the top of a deck (glossary, "draw": "A player can draw
        # only from their deck"); from an empty deck it moves no card (6.1.1, the VM's `performed`
        # for `draw`). Fewer cards than the text says is done in part (1.2.3). Baloo - Carefree
        # Bear: "Each player draws a card"; Rivera Family Photo: "Put the top 2 cards of your deck
        # into your discard".
        if kind=='draw':
            return bool(s.players[owner].deck) and self._mode_target_open(s,op,owner,source,facts)
        if kind=='draw_both':
            return any(p.deck for p in s.players)
        if kind in {'zone_mill','zone_mill_type'}:
            return bool(s.players[owner].deck)
        if kind=='recover':
            # The cards the VM's `recover` offers; with none there is no legal choice (1.7.7).
            player=owner if op.get('side','own')=='own' else 1-owner
            return any(self.card_matches(c,op.get('filter',{}))
                       and (not op.get('other') or c.instance!=context.get('event',{}).get('source_instance'))
                       for c in s.players[player].discard)
        if kind=='play_free':
            # The cards the VM's `play_free` offers; with none there is no legal choice (1.7.7).
            return any(self.card_matches(c,op['filter']) and self.rule_can_play(s,owner,c)
                       for c in getattr(s.players[owner],op['zone']))
        if kind in {'discard','discard_player'}:
            # "[Player] chooses and discards N cards": the choice needs a card in that hand.
            side=op.get('side','own')
            player=owner if side=='own' else 1-owner if side=='opponent' else s.active if side=='active' else 1-s.active
            return self.quantity(s,op.get('amount',1),owner,source,facts)<=0 or bool(s.players[player].hand)
        if kind=='player_choose':
            player=owner if op.get('side','own')=='own' else 1-owner
            return bool(self.targets(s,op['selector'],player,source,context=facts))
        if kind=='zone_transform':
            # "Put N cards from your discard ...": the cards `start_zone` offers (`_zone_pool`), of
            # either player for "chosen player's" (`side` any). With none it moves no card, so it
            # can't be done at all (1.7.7; decision 4: Mamá Imelda - No-Nonsense Ancestor with an
            # empty discard); fewer than N is done in part (1.2.3). Rust `zt_open`.
            players=(0,1) if op.get('side')=='any' and 'zone_owner' not in op else (self._zone_seat(s,op,owner),)
            return any(self._zone_pool(s,op,owner,source,context,player) for player in players)
        return self._mode_target_open(s,op,owner,source,facts)

    def _mode_target_open(self,s,op,owner,source,facts):
        """The VM's target step, asked before the mode is chosen (Rust `lab_target_open`): an
        instruction it asks one chosen target for (a `selector` and no `ref_uid`, `_choices`) can be
        done only if a legal one exists (6.7.3, 6.1.3.1; Ward 8.15.1; 1.7.7). A target that can be
        declined (`optional`, "you may ... chosen ...") is the same: the player may decline it as it
        resolves (6.1.4), but with no legal target it can't be done at all. Every other instruction
        needs no choice here: those `_run_program_steps` runs before its target step
        (`_mode_part_choosable` judges `optional`, `group` and `self_op` itself) and "each" damage
        (`all`). "This character" as a `self` selector needs no choice either, but the target step
        offers only the source, so once that card has left play (7.1.6) the instruction has no card
        and does nothing (6.1.1): it can't be done at all. No catalog "choose one" mode has a `self`
        selector (theirs are `self_op`); Rust `lab_target_open` reads `self_only` the same way."""
        kind=op['op']
        selector=op.get('selector')
        if (selector is None or 'ref_uid' in op or (kind=='damage' and op.get('all'))
                or kind in self.VM_OWN_STEP_KINDS or any(kind in family for family in VM_STEP_FAMILIES)):
            return True
        if isinstance(selector,dict) and selector.get('self'):
            return self.own_card(s,source,facts) is not None
        return bool(self.targets(s,selector,owner,source,required=kind!='move_damage',context=facts))

    def bound_play_condition_holds(self,s,operations,context):
        """The "if" of "If [those cards are X], you may play them", checked before the "may".

        Rule 6.7.2.1: a secondary "if" condition is checked first; if it is false the effect
        resolves with no effect (6.1.16.2, 6.2.4), so its "may" (6.1.4, made in step 6.7.2.3) is
        never offered. play_rules.py compiles exactly these sentences into a play instruction bound
        to cards an earlier part of the ability handled; the instruction's filter is the "if":
        - Widow Tweed - Kindly Soul: "If that character is named Tod, you may play him for free"
          (`instance_context_field`: the card the ability returned from the discard);
        - Tiana - Party Hostess: "If you discarded a location card this way, you may play it from
          your discard for free" (`instances_context_field`: the cards it discarded);
        - Sulley & Boo - Scare Buddies: "if any of the cards that were under them are character
          cards, you may play those characters from your discard for free" (`instances_event_field`:
          the cards that were under the source as it left play).
        The condition is about those cards themselves, wherever they are now. An instruction bound
        to the triggering card (`instance_event_field`: "you may play this character from your
        discard") only names its card and has no "if"."""
        first=self.first_operation(operations)
        if first.get('op')!='playrule_instruction':
            return True
        if first.get('instance_context_field'):
            values=[context.get(first['instance_context_field'])]
        elif first.get('instances_context_field'):
            values=list(context.get(first['instances_context_field']) or [])
        elif first.get('instances_event_field'):
            values=list((context.get('event') or {}).get(first['instances_event_field']) or [])
        else:
            return True
        wanted={getattr(v,'instance',v) for v in values if v is not None}
        return any(self.card_matches(c,first.get('filter',{})) for c in physical_cards(s) if c.instance in wanted)

    def freeze_counts(self,s,operations,owner,source,context):
        """6.1.8/6.7.2.1: count each non-static 'for each' number once."""
        result=deepcopy(operations)
        def counted(value):
            if isinstance(value,list):
                return any(counted(v) for v in value)
            if not isinstance(value,dict):
                return False
            return value.get('kind') in ({'count','under_count'} | COUNTED_QUANTITY_KINDS) or any(counted(v) for v in value.values())
        def visit(ops):
            for op in ops:
                if op['op']=='effect_block':
                    continue
                if op['op']=='refill_hand':
                    op['prepared']=freeze_refill(s,op,owner)
                if counted(op.get('amount')):
                    op['amount']=self.quantity(s,op['amount'],owner,source,context)
                for field in ('changes','keywords'):
                    for key,value in op.get(field,{}).items():
                        if counted(value):
                            op[field][key]=self.quantity(s,value,owner,source,context)
                for key in ('operations','then','else'):
                    visit(op.get(key,[]))
                if op.get('operation'):
                    visit([op['operation']])
                for branch in op.get('branches',[]):
                    visit(branch)
        visit(result)
        return result

    def _suspend(self,s,kind,owner,source,remaining,context,**details):
        s.selection={'vm':True,'kind':kind,'player':owner,'owner':owner,'source':source,
                     'remaining':remaining,'context':deepcopy(context),**details}

    def _execute(self,s,effect,owner,source,choice):
        limit_key=None
        if effect.get('limit'):
            # 6.1.13.2: a limited ("once", "twice") ability checks, as it resolves, whether it has
            # already fully resolved in its period; if it has, it resolves with no effect. A use is
            # counted only once the ability has fully resolved (6.1.1), in `_finish_limited_use`.
            limit_key=self.ability_limit_key(s,effect,source)
            if s.resolved_counts.get(limit_key,0)>=effect['limit']:
                return
        # A false secondary "if" (6.2.4) or a declined "may" (6.1.4) resolves with no effect, so
        # the ability isn't fully resolved (6.1.1) and its use isn't counted.
        if effect.get('condition') and not self.condition_holds(s,effect['condition'],owner,source,effect.get('event_context')):
            return
        if not self.bound_play_condition_holds(s,effect['operations'],{'event':effect.get('event_context') or {}}):
            return
        if choice.get('skip'):
            return
        if choice.get('alternative'):
            b=self.own_card(s,source,effect.get('event_context'))
            if b:
                seat,_=self.find(s,b.uid)
                self._remove(s,seat,b,'discard')
                if limit_key is not None:
                    s.resolved_counts[limit_key]=s.resolved_counts.get(limit_key,0)+1
            return
        context={'success':True,'event':deepcopy(effect.get('event_context',{})),
                 'selected_targets':list(effect.get('event_context',{}).get('selected_targets',[]))}
        if context['event'].get('event')=='healed':
            # An ability that a removal of damage triggers counts "each 1 damage removed" from that
            # removal, the event's amount (1.9.2.3, 6.1.8): Isabela Madrigal - Caring Cultivator's
            # "gain 1 lore for each 1 damage removed". A removal the ability itself makes replaces it.
            context['removed_damage']=context['event'].get('amount',0)
        if limit_key is not None:
            context['limit_key']=limit_key
        if effect.get('trigger')=='activate':
            # An activated ability's cost is paid before its effect resolves (4.4.3.4, 4.4.4).
            context['activated']=True
        operations=self.freeze_counts(s,effect['operations'],owner,source,context['event'])
        # Whether this ability's text chooses the cards it picks (docs/RULES-DECISIONS.md section
        # 17; `record_chosen`). An activated ability's cost, before its "—" (6.3.1), is left out.
        # A program compiled without its text (Support, an entry reward) keeps the default: every
        # Core one says "chosen" (rules_tests/test_port_a44.py, ChosenTextChecks).
        if effect.get('source_text'):
            context['chooses']=text_chooses(effect['source_text'],effect.get('trigger')=='activate')
        self._run_program(s,operations,owner,source,context,choice)

    def limit_unresolved(self,context):
        """6.1.1: an effect of a limited ability didn't happen or resolved with no effect, so the
        ability isn't fully resolved and this resolution doesn't use up its limit (6.1.13.2)."""
        if context.get('limit_key') is not None:
            context['limit_unresolved']=True

    def _note_limited_progress(self,context):
        """Read the step outcome a limited ability's program left in `context['success']`.

        `success` is False when the previous step didn't happen: a declined "may" or payment, no
        legal target, a target already in the state the step would put it in, a failed "[A]" of
        "[A]. If you do, [B]" and the skipped [B], a false "if" with no "otherwise". The one False
        that isn't a failure is a performed "otherwise" alternative (`limit_alternative`)."""
        if context.get('limit_key') is None:
            return
        if context.get('success') is False:
            if not context.get('limit_alternative'):
                context['limit_unresolved']=True
        else:
            context.pop('limit_alternative',None)

    def _finish_limited_use(self,s,context):
        """Count one use of a limited ability whose whole program has fully resolved (6.1.1)."""
        key=context.get('limit_key')
        if key is None or context.get('limit_counted'):
            return
        context['limit_counted']=True
        if not context.get('limit_unresolved'):
            s.resolved_counts[key]=s.resolved_counts.get(key,0)+1

    def event_subject_uid(self,s,context):
        """The permanent "them" / "that character" names (6.1.11): the event's card, in the stack it
        was in, while it is still in that stack, on top or covered by a Shift since (8.10.5). None
        once it has left: the part of the effect looking for it in play finds nothing (6.1.11.1).

        A Temporary Shift card returned alone (8.10.8.5: "return only that card") leaves the stack
        behind with the same uid, but it is a new card in the hand (7.1.6) and the card it uncovered
        was never that character (5.1.1.5, 5.1.1.8; A46). The same physical card played back onto
        that stack since is a new card too: it changed zones (7.1.6), e.g. returned, discarded by
        BOTTOMLESS PIT and played back from the discard by FRESH START, so it must still be in the
        stay it had at the event (`event_stay`; card_identity.discard_stay names a card in play by
        its next discard stay, and a trip through a discard uses that stay up). Every
        `ref: event_subject` reads it, and so do damage_rules.py's `damage_barrier` and
        `exclude_event_subject` (D23 (b)), as Rust's `event_subject` serves `ref_subject` and
        `dg_pool`. An event without a card instance (a synthetic context) keeps the uid alone."""
        event=context.get('event',{})
        uid=event.get('event_uid')
        instance=event.get('event_instance')
        stay=event.get('event_stay')
        _,stack=self.find(s,uid)
        if stack is not None and instance is not None:
            cards=[stack.card]+[u['card'] for u in stack.under]
            if not any(getattr(c,'instance',None)==instance and (stay is None or discard_stay(s,c)==stay) for c in cards):
                return None
        return uid

    def _run_program(self,s,operations,owner,source,context,initial_choice=None):
        token=_RESOLUTION_CONTEXT.set((self,source,context))
        try:
            return self._run_program_steps(s,operations,owner,source,context,initial_choice)
        finally:
            _RESOLUTION_CONTEXT.reset(token)

    def _run_program_steps(self,s,operations,owner,source,context,initial_choice=None):
        if s.entry_queue:
            return self.run_entry_rewards(s,operations,owner,source,context,initial_choice)
        first=self.first_operation(operations)
        choice=initial_choice if 'selector' in first and first['op'] not in {'group'} else None
        while operations:
            self._note_limited_progress(context)
            if s.entry_queue:
                return self.run_entry_rewards(s,operations,owner,source,context,choice)
            origin=self.live_source(s,source,context.get('event'))
            if origin is not None:
                context.setdefault('event',{}).update(self.source_snapshot(s,origin))
            op=deepcopy(operations[0]); operations=operations[1:]
            if op.get('requires_previous') and not context.get('success'):
                continue
            if op.get('condition') and not self.condition_holds(s,op['condition'],owner,source,context.get('event')):
                context['success']=False
                continue
            kind=op['op']
            if kind in DAMAGE_OPERATORS:
                if self.start_damage(s,op,operations,owner,source,context):
                    return
                continue
            if kind in APPLIED_OPERATORS:
                if self.start_applied(s,op,operations,owner,source,context):
                    return
                continue
            if kind in COST_OPERATORS:
                if self.start_cost_pattern(s,op,operations,owner,source,context):
                    return
                continue
            if kind in CHOICE_OPERATORS:
                if self.start_choice(s,op,operations,owner,source,context):
                    return
                continue
            if kind in PLAY_OPERATORS:
                if self.start_play_rule(s,op,operations,owner,source,context):
                    return
                continue
            if kind in INK_OPERATORS:
                if self.start_ink_operation(s,op,operations,owner,source,context):
                    return
                continue
            if kind=='temporary_return':
                self.resolve_temporary_return(s,owner,source,op,context)
                continue
            if kind=='effect_block':
                children=self.freeze_counts(s,op['operations'],owner,source,{**context,**context.get('event',{})})
                operations=children+operations
                continue
            if kind=='refill_hand':
                operations=op['prepared']+operations
                continue
            if kind=='refill_prepared':
                player=op['player']
                if op['discard']:
                    self._suspend(s,'discard',owner,source,operations,context,amount=op['discard'])
                    s.selection['player']=player
                    return
                self._draw(s.players[player],op['draw'],s,player)
                continue
            if kind in ZONE_OPERATORS:
                if self.start_zone(s,op,operations,owner,source,context):
                    return
                continue
            if kind in BATCH_OPERATORS:
                continuation=self.damage_vm_continuation(operations,owner,source,context) if kind=='batch_damage' else None
                self.execute_batch(s,op,owner,source,context.get('event',{}),continuation=continuation)
                if kind=='batch_damage':
                    return
                continue
            if kind in REVEAL_OPERATORS:
                if self.start_reveal(s,op,operations,owner,source,context):
                    return
                continue
            if kind=='spawn_trigger':
                self.spawn_trigger(s,op,owner,source,context)
                continue
            if kind=='discard_payment':
                indices=[i for i,c in enumerate(s.players[owner].hand) if self.card_matches(c,op['filter'])]
                if not indices:
                    context['success']=False
                    continue
                self._suspend(s,'discard_payment',owner,source,operations,context,indices=indices,offered=op['operations'])
                return
            if kind=='player_draw':
                side=op['side']
                player=owner if side=='own' else 1-owner if side=='opponent' else s.active if side=='active' else 1-s.active
                if side=='any' or op.get('optional'):
                    self._suspend(s,'player_draw',owner,source,operations,context,operation=op,recipient=player)
                    if op.get('optional'):
                        s.selection['player']=player
                    return
                self._draw(s.players[player],op['amount'],s,player)
                continue
            if kind=='recover_event':
                event=context.get('event',{})
                field='source' if op['reference']=='source' else 'event'
                p=s.players[owner]
                # "That card from your discard": the card in the stay its event named. If it left the
                # discard, even to come back, it is a new card and this part fails (7.1.6, 6.1.11.1).
                index=next((i for i,c in enumerate(p.discard) if same_stay(c,event.get(field+'_instance'),event.get(field+'_stay'))),None)
                context['success']=index is not None
                if index is not None:
                    cid=p.discard.pop(index)
                    if op['destination']=='inkwell':
                        self._put_inkwell(s,owner,[cid],exerted=op.get('exerted',False),origin_zone='discard')
                    else:
                        getattr(p,op['destination']).append(cid)
                        self._emit(s,'discard_left',owner,card=cid)
                continue
            if kind=='zone_card':
                if op['destination']=='under' and self.own_card(s,source,context.get('event')) is None:
                    context['success']=False
                    continue
                if op.get('side')=='any':
                    self._suspend(s,'choose_zone_owner',owner,source,operations,context,operation=op)
                    return
                player=op.get('zone_owner',owner if op.get('side','own')=='own' else 1-owner)
                indices=[i for i,c in enumerate(getattr(s.players[player],op['zone'])) if self.card_matches(c,op['filter'])]
                if not indices:
                    context['success']=False
                    continue
                self._suspend(s,'zone_card',owner,source,operations,context,zone_owner=player,
                              operation=op,indices=indices)
                return
            if kind in {'player_choose','choose_group'}:
                player=owner if op.get('side','own')=='own' else 1-owner
                maximum=max(0,op.get('maximum',1))
                if kind=='choose_group' and not maximum:
                    context['success']=True
                    continue
                pool=self.targets(s,op['selector'],player,source,required=kind!='choose_group')
                if not pool:
                    # 1.7.7: no legal choice, so this effect resolves with no effect.
                    self.limit_unresolved(context)
                    continue
                self._suspend(s,kind,owner,source,operations,context,pool=pool,offered=op['operations'],
                              chosen=[],maximum=maximum)
                s.selection['player']=player
                return
            if kind=='ready_ink':
                s.players[owner].ready_ink=len(s.players[owner].inkwell)
                continue
            if kind=='play_free':
                zone=getattr(s.players[owner],op['zone'])
                indices=[i for i,c in enumerate(zone) if self.card_matches(c,op['filter']) and self.rule_can_play(s,owner,c)]
                if not indices:
                    context['success']=False
                    continue
                self._suspend(s,'play_free',owner,source,operations,context,zone=op['zone'],indices=indices)
                return
            if kind=='payment_modifier':
                s.timed.append({'target':None,'owner':owner,'payment_modifier':True,
                                'filter':op['filter'],'amount':self.quantity(s,op['amount'],owner,source,context),
                                'shift_only':op.get('shift_only',False),'expires_phase':'end','expires_turn':s.turn})
                continue
            if kind=='optional':
                if not self.bound_play_condition_holds(s,op['operations'],context):
                    # 6.7.2.1: its "if" is false, so the effect resolves with no effect and
                    # there is no "may" to choose.
                    context['success']=False
                    continue
                self._suspend(s,'optional',owner,source,operations,context,offered=op['operations'],
                              **({'declined':op['else']} if op.get('else') else {}))
                return
            if kind=='pay':
                self._suspend(s,'pay',owner,source,operations,context,amount=op['amount'],
                              offered=op['operations'],optional=op.get('optional',True))
                return
            if kind=='branch':
                # 6.1.5.2: only a mode that can be chosen is offered; with none, the effect resolves
                # with no effect (1.7.7, 6.1.1).
                modes=self.open_modes(s,op['branches'],owner,source,context)
                if not modes:
                    context['success']=False
                    self.limit_unresolved(context)
                    continue
                self._suspend(s,'branch',owner,source,operations,context,branches=op['branches'],modes=modes)
                return
            if kind=='if':
                matched=self.condition_holds(s,op['predicate'],owner,source,context.get('event'))
                branch=op.get('then',[]) if matched else op.get('else',[])
                if not matched and not branch:
                    context['success']=False
                operations=list(branch)+operations
                continue
            if kind=='group':
                targets=list(self.targets(s,op['selector'],owner,source,chosen=False))
                if not targets:
                    self.limit_unresolved(context)
                operations=[{**child,'ref_uid':uid} for uid in targets for child in op['operations']]+operations
                continue
            if kind=='self_op':
                # "This character": the ability's own card (`own_card`; B29), none once it has left
                # play, so the instruction finds no card and doesn't happen (6.1.1, 6.1.11.1).
                card=self.own_card(s,source,context.get('event'))
                operations=[{**op['operation'],'ref_uid':card.uid if card else None}]+operations
                continue
            if kind=='look':
                # Fewer cards than the text names is as much as possible (1.2.3, the Reflection
                # example); none is `success` False, an effect that didn't happen (6.1.1).
                count=min(op['count'],len(s.players[owner].deck))
                if not count:
                    context['success']=False
                    continue
                self._suspend(s,'look',owner,source,operations,context,count=count,
                              take=op.get('take',1),filter=op.get('filter',{}),
                              optional=op.get('optional',True),reveal=op.get('reveal',False),
                              rest=op.get('rest','bottom'),stage='take')
                return
            if kind=='recover':
                player=owner if op.get('side','own')=='own' else 1-owner
                indices=[i for i,c in enumerate(s.players[player].discard) if self.card_matches(c,op.get('filter',{}))
                         and (not op.get('other') or c.instance!=context.get('event',{}).get('source_instance'))]
                if not indices:
                    context['success']=False
                    continue
                self._suspend(s,'recover',owner,source,operations,context,zone_owner=player,
                              destination=op.get('destination','hand'),indices=indices)
                return
            if kind in {'discard','discard_player'}:
                side=op.get('side','own')
                player=owner if side=='own' else 1-owner if side=='opponent' else s.active if side=='active' else 1-s.active
                amount=self.quantity(s,op['amount'],owner,source,{**context,**context.get('event',{})})
                self._suspend(s,'discard',owner,source,operations,context,amount=amount)
                s.selection['player']=player
                return
            if kind=='shuffle_deck':
                self._shuffle(s,owner if op.get('side','own')=='own' else 1-owner)
                continue
            if kind=='take_under':
                b=self.own_card(s,source,context.get('event'))
                context['success']=bool(b and b.under)
                if b:
                    cards=[u['card'] for u in b.under]
                    b.under=[]
                    if op.get('destination','hand')=='hand':
                        s.players[owner].hand.extend(cards)
                    else:
                        self._put_inkwell(s,owner,cards,exerted=op.get('exerted',False),origin_zone='under')
                continue
            if kind=='put_hand_under':
                b=self.own_card(s,source,context.get('event'))
                if not b or not s.players[owner].hand:
                    context['success']=False
                    continue
                self._suspend(s,'put_hand_under',owner,source,operations,context)
                return
            if kind=='banish' and 'ref_uids' in op:
                self.banish_together(s,op['ref_uids'],context)
                continue
            if 'selector' in op and 'ref_uid' not in op:
                if choice is None:
                    self._suspend(s,'target',owner,source,[op]+operations,context)
                    return
                current=choice; choice=None
            else:
                current={}
                if 'ref_uid' in op:
                    current['target']=op['ref_uid']
                elif op.get('ref')=='last_target':
                    current['target']=context.get('target')
                elif op.get('ref')=='event_subject':
                    current['target']=self.event_subject_uid(s,context)
            seat,target=self.find(s,current.get('target'))
            if target and 'selector' in op and 'ref_uid' not in op and not (isinstance(op['selector'],dict) and op['selector'].get('self')):
                self.record_chosen(s,owner,target.uid,source,context)
            if 'selector' in op or 'ref_uid' in op or op.get('ref') in {'last_target','event_subject'}:
                context['success']=target is not None
                if target is None:
                    continue
                context['target']=target.uid
                context['target_owner']=seat
                context['target_card']=target.card
                context['target_damage']=target.damage
                context.update({'target_'+stat:self.stat(target,stat,s) for stat in ('strength','willpower','lore')})
                context['target_under_count']=len(target.under)
            else:
                context['success']=True
            if kind=='discard_for_damage':
                indices=[i for i,c in enumerate(s.players[owner].hand) if self.card_matches(c,op['filter'])]
                if not indices or target is None:
                    context['success']=False
                    continue
                if context.get('activated'):
                    # Angel - Experiment 624, GOOD AIM ("Once during your turn, you may choose and
                    # discard a card to deal 2 damage to chosen character") is an activated ability:
                    # the discard is its cost (1.6.1.2), paid before the effect resolves (4.4.3.4,
                    # 4.4.4), so the damage is calculated after it. With her last card gone,
                    # UNTOUCHABLE's Resist +2 applies. Resist is read as the damage is dealt.
                    offered={'op':'damage','ref_uid':target.uid,'amount':op['amount']}
                else:
                    # A triggered "[A] to deal N damage" (David Xanatos - Steel Clan Leader, Sprout -
                    # Experiment 509): the discard is part of the effect (6.1.5, 6.1.5.1). The damage
                    # is calculated first, Resist included (6.7.2.2, 1.9.4.2 Example B), and dealt
                    # after the discard (6.7.2.3), so Resist the discard gives doesn't count.
                    amount=max(0,op['amount']-self.keywords(s,target).get('Resist',0))
                    dealt=op['amount']
                    if self.restricted(s,target,'damage_dealt'):
                        amount=dealt=0
                    offered={'op':'damage','ref_uid':target.uid,'amount':amount,'dealt_amount':dealt,'prepared':True}
                self._suspend(s,'discard_payment',owner,source,operations,context,indices=indices,offered=[offered])
                return
            if kind in LINKED_OPERATORS:
                if self.execute_linked(s,op,owner,source,context,target,operations):
                    return
                continue
            if kind in MOVE_OPERATORS:
                if self.start_movement(s,op,operations,owner,source,context,target):
                    return
                continue
            if kind=='under_top':
                p=s.players[owner]
                if p.deck:
                    target.under.append({'card':p.deck.pop(0),'faceup':False})
                    self._emit(s,'under_put',owner,target)
                else:
                    context['success']=False
                continue
            if kind=='move_damage':
                destination_owner,destination=self.find(s,current.get('to_target'))
                if target and destination:
                    # "to this character" names the source, as the origin's "this character" does
                    # (Isabela Madrigal - Perfectly in Control, Luisa Madrigal): not a choice.
                    # Moving damage is no move of a character (4.7).
                    fixed=isinstance(op.get('destination'),dict) and op['destination'].get('self')
                    self.record_chosen(s,owner,destination.uid,source,context,choice=False if fixed else None)
                    amount=min(current['amount'],target.damage)
                    target.damage-=amount
                    incoming=self.modify_damage(s,destination,amount,'move')
                    destination.damage+=incoming
                    if incoming:
                        self.credit_damage(s,destination,source,context)
                    if amount:
                        self._emit(s,'healed',seat,target,amount=amount,by_owner=owner)
                    if incoming:
                        self._emit(s,'damage',destination_owner,destination,amount=incoming,method='move')
                    context.update(success=amount>0,removed_damage=amount)
                continue
            if kind in {'bottom_deck','top_deck'}:
                entries=[{'card':target.card,'faceup':True}]+deepcopy(target.under)
                self._remove(s,seat,target,'deck')
                del s.players[seat].deck[-len(entries):]
                group=s.next_group; s.next_group+=1
                s.limbo.extend({'owner':seat,'group':group,**entry} for entry in entries)
                self._suspend(s,'order_limbo',owner,source,operations,context,group=group,zone_owner=seat,
                              destination='top' if kind=='top_deck' else 'bottom',offset=0)
                s.selection['player']=seat
                return
            if kind=='heal' and target:
                if op.get('all'):
                    current['amount']=target.damage
                elif 'chosen_amount' in op:
                    current['amount']=op['chosen_amount']
                elif 'amount' not in current:
                    frozen={**op,'ref_uid':target.uid};frozen.pop('selector',None)
                    self._suspend(s,'heal_amount',owner,source,[frozen]+operations,context,
                                  maximum=min(target.damage,self.healing_maximum(op,target)))
                    return
            before_damage=target.damage if target else 0
            before_ready=target.ready if target else False
            before_lore=sum(p.lore for p in s.players)
            before_deck=len(s.players[owner].deck)
            primitive=deepcopy(op); primitive.pop('requires_previous',None)
            if kind=='damage' and target and target.damage and 'damaged_amount' in primitive:
                primitive['amount']=primitive['damaged_amount']
            primitive.pop('ref',None); primitive.pop('ref_uid',None)
            if isinstance(primitive.get('amount'),dict):
                primitive['amount']=self.quantity(s,primitive['amount'],owner,source,{**context,**context.get('event',{})})
            # 6.1.1: a step that didn't happen leaves the ability not fully resolved: drawing no card
            # (a computed 0, or an empty deck); putting the top card of an empty deck into the
            # inkwell; gaining 0 lore. Drawing fewer cards than the text says because the deck runs
            # out is doing as much as possible, a normal resolution (1.2.3, 6.7.2.3). Ink drops go
            # through `start_ink_operation` (ink_rules.py), which checks them the same way.
            performed=True
            if kind=='draw':
                performed=primitive.get('amount',1)>0 and before_deck>0
            elif kind=='ramp_top':
                performed=before_deck>0
            elif kind=='lore':
                performed=primitive.get('amount',1)>0
            if primitive.get('changes'):
                primitive['changes']={k:self.quantity(s,v,owner,source,{**context,**context.get('event',{})}) for k,v in primitive['changes'].items()}
            if target and 'selector' not in primitive and kind in {'return_hand','banish','ready','damage','heal','grant','exert','modify','to_ink','apply'}:
                primitive['selector']='character'
            if kind in {'damage','damage_all'}:
                self.start_damage_batch(s,self.ability_damage_rows(s,primitive,owner,target,context),
                                        self.damage_vm_continuation(operations,owner,source,context))
                return
            self._execute_flat(s,{'operations':[primitive],'optional':False,'alternative':None,
                                  'event_context':context.get('event',{})},owner,source,current)
            self.settle_keywords(s)
            if kind=='opponent_loses_lore':
                context['lore_lost']=before_lore-sum(p.lore for p in s.players)
            if kind=='exert' and target:
                context['success']=before_ready and not target.ready
            elif kind=='ready' and target:
                context['success']=not before_ready and target.ready
            elif kind=='banish' and target:
                context['success']=any(cid.instance==target.card.instance for cid in s.players[seat].discard)
            elif kind=='return_hand' and target:
                context['success']=any(cid.instance==target.card.instance for cid in s.players[seat].hand)
            if kind=='heal' and target:
                context['removed_damage']=before_damage-target.damage
                context['success']=context['removed_damage']>0
            if not performed:
                self.limit_unresolved(context)
            if s.selection:
                raise RuntimeError('A primitive unexpectedly paused outside the effect VM.')
        # The program ran to its end: the ability's resolution is over (6.1.1, 6.1.13.2).
        self._note_limited_progress(context)
        self._finish_limited_use(s,context)

    def card_matches(self,cid,predicate):
        cid=self.canonical_card_id(cid)
        c=self.cards[cid]
        return (not predicate.get('any_of') or any(self.card_matches(cid,p) for p in predicate['any_of'])) and (
            not predicate.get('type') or c['type']==predicate['type']) and (
            not predicate.get('classification') or predicate['classification'] in c.get('classifications',[])) and (
            not predicate.get('keyword') or predicate['keyword'] in c['keywords']) and (
            not predicate.get('color') or predicate['color'] in c['colors']) and (
            predicate.get('exact_cost') is None or c['cost']==predicate['exact_cost']) and (
            predicate.get('minimum_cost') is None or c['cost']>=predicate['minimum_cost']) and (
            predicate.get('max_cost') is None or c['cost']<=predicate['max_cost']) and (
            not predicate.get('names') or bool(set(predicate['names']) & printed_names(c)))

    def vm_choices(self,s):
        q=s.selection; kind=q['kind']; owner=q['player']
        if kind=='ink_drop_replacement':
            return self.ink_choices(s)
        if kind.startswith('linked_'):
            return self.linked_choices(s)
        if kind.startswith('damage_'):
            return self.damage_choices(s)
        if kind.startswith('playrule_'):
            return self.play_rule_choices(s)
        if kind.startswith('applied_'):
            return self.applied_choices(s)
        if kind.startswith('choice_'):
            return self.choice_choices(s)
        if kind.startswith('zone_') and kind!='zone_card':
            return self.zone_choices(s)
        if kind.startswith('move_'):
            return self.movement_choices(s)
        if kind.startswith('reveal_'):
            return self.reveal_choices(s)
        if kind=='heal_amount':
            return [{'kind':'vm_heal_amount','amount':n} for n in range(q['maximum']+1)]
        if kind=='discard_payment':
            return [{'kind':'vm_discard_payment','index':i} for i in q['indices']]
        if kind=='player_draw':
            return [{'kind':'vm_player_draw','accept':value,'player':player} for player in ([0,1] if q['operation']['side']=='any' else [q['recipient']])
                    for value in ([False,True] if q['operation'].get('optional') else [True])]
        if kind=='choose_zone_owner':
            return [{'kind':'vm_zone_owner','player':i} for i in (0,1)]
        if kind=='zone_card':
            return [{'kind':'vm_zone_card','index':i} for i in q['indices']]
        if kind in {'player_choose','choose_group'}:
            if kind=='player_choose':
                return [{'kind':'vm_choose','target':uid} for uid in q['pool']]
            targets,finish=self.required_group_choices(s,q['pool'],q['player'],q['chosen'],q['maximum'])
            return ([{'kind':'vm_choose_finish'}] if finish else [])+[{'kind':'vm_choose','target':uid} for uid in targets]
        if kind=='optional':
            return [{'kind':'vm_optional','accept':value} for value in (False,True)]
        if kind=='play_free':
            return [{'kind':'vm_play_free','index':i,'exerted':exerted} for i in q['indices']
                    for exerted in self.entry_options(self.cards[getattr(s.players[owner],q['zone'])[i]])]
        if kind=='pay':
            payments=[{'kind':'vm_pay','accept':True,**p} for p in self.payments(s.players[owner],q['amount'])]
            return payments+([{'kind':'vm_pay','accept':False}] if q['optional'] or not payments else [])
        if kind=='branch':
            return [{'kind':'vm_branch','index':i} for i in q.get('modes',range(len(q['branches'])))]
        if kind=='target':
            effect={'operations':q['remaining'][:1],'optional':False,'alternative':None,
                    'event_context':{**q['context'],**q['context'].get('event',{})}}
            return [{'kind':'vm_target',**c} for c in self._choices(s,effect,q['owner'],q['source'])]
        if kind=='recover':
            return [{'kind':'vm_recover','index':i} for i in q['indices']]
        if kind=='look':
            if q['stage']=='take':
                eligible=[i for i,c in enumerate(s.players[owner].deck[:q['count']]) if self.card_matches(c,q['filter'])]
                actions=[{'kind':'vm_look_take','index':i} for i in eligible] if q['take'] else []
                if q['optional'] or not eligible or not q['take']:
                    actions.append({'kind':'vm_look_finish'})
                return actions
            if q['rest']=='either':
                return [{'kind':'vm_look_either','bottom':b} for b in (False,True)]
            if q['rest']=='choose_top':
                return [{'kind':'vm_look_top','index':i} for i in range(q['count'])]
            return [{'kind':'vm_look_order','index':i} for i in range(q.get('offset',0),q.get('offset',0)+q['count'])] if q['count'] else [{'kind':'vm_look_finish'}]
        if kind=='order_limbo':
            return [{'kind':'vm_order','index':i} for i,e in enumerate(s.limbo) if e['group']==q['group']]
        if kind=='put_hand_under':
            return [{'kind':'vm_put_under','index':i} for i in range(len(s.players[owner].hand))]
        raise RuntimeError('Unknown effect selection: '+kind)

    @staticmethod
    def leaves_play_together(operations):
        """Whether a `choose_group`'s instructions for each chosen card are one banish of that card,
        the form in which several chosen cards leave play (Grab Your Bow is the Core catalog's only
        `choose_group` or `group` whose instruction makes a card leave play). Other instructions
        keep one copy per chosen card."""
        return (len(operations)==1 and operations[0].get('op')=='banish'
                and not any(key in operations[0] for key in ('selector','ref','ref_uid','ref_uids','condition','requires_previous')))

    def banish_together(self,s,uids,context):
        """Banish the cards `uids` as one batch (batch_rules.py `remove_batch`): every departure is
        announced while all of them are still in play, so each one's "whenever ... is banished"
        abilities see the others leave (rule 7.4.3; its example is Be Prepared). `context` is left
        as one banish per card, in this order, leaves it: the last card's target facts, taken as
        they leave play, and `success` if that card reached its player's discard."""
        entries=[]
        for uid in uids:
            seat,target=self.find(s,uid)
            context['success']=target is not None
            if target is None:
                continue
            entries.append((seat,target))
            context.update(target=target.uid,target_owner=seat,target_card=target.card,target_damage=target.damage)
            context.update({'target_'+stat:self.stat(target,stat,s) for stat in ('strength','willpower','lore')})
            context['target_under_count']=len(target.under)
        if not entries:
            return
        self.remove_batch(s,entries,'discard')
        self.settle_keywords(s)
        if context['success']:
            seat,target=entries[-1]
            context['success']=any(cid.instance==target.card.instance for cid in s.players[seat].discard)

    def resume_vm(self,s,action):
        q=s.selection; s.selection=None
        if q['kind']=='ink_drop_replacement':
            self.resume_ink(s,action,q)
            return
        if q['kind'].startswith('linked_'):
            self.resume_linked(s,action,q)
            return
        if q['kind'].startswith('damage_'):
            self.resume_damage(s,action,q)
            return
        if q['kind'].startswith('playrule_'):
            self.resume_play_rule(s,action,q)
            return
        if q['kind'].startswith('applied_'):
            self.resume_applied(s,action,q)
            return
        if q['kind'].startswith('choice_'):
            self.resume_choice(s,action,q)
            return
        if q['kind'].startswith('zone_') and q['kind']!='zone_card':
            self.resume_zone(s,action,q)
            return
        if q['kind'].startswith('move_'):
            self.resume_movement(s,action,q)
            return
        if q['kind'].startswith('reveal_'):
            self.resume_reveal(s,action,q)
            return
        owner,source,ctx=q['owner'],q['source'],q['context']
        operations=q['remaining']; kind=q['kind']
        if kind=='heal_amount':
            operations[0]['chosen_amount']=action['amount']
            self._run_program(s,operations,owner,source,ctx)
            return
        if kind=='discard_payment':
            cid=s.players[owner].hand.pop(action['index'])
            self._to_discard(s,owner,[cid],'hand')
            self._emit(s,'discarded',owner,card=cid)
            self._run_program(s,list(q['offered'])+operations,owner,source,ctx)
            return
        if kind=='player_draw':
            if action['accept']:
                player=action['player']
                self._draw(s.players[player],q['operation']['amount'],s,player)
            else:
                # A declined "may draw" resolves with no effect (6.1.4, 6.1.1).
                self.limit_unresolved(ctx)
            self._run_program(s,operations,owner,source,ctx)
            return
        if kind=='choose_zone_owner':
            operation={**q['operation'],'zone_owner':action['player'],'side':'specified'}
            self._run_program(s,[operation]+operations,owner,source,ctx)
            return
        if kind=='zone_card':
            op=q['operation']; player=q['zone_owner']; p=s.players[player]
            cid=getattr(p,op['zone']).pop(action['index'])
            if op.get('reward_lore'):
                s.players[owner].lore+=self.cards[cid]['lore']
            destination=op['destination']
            if destination=='top':
                p.deck.insert(0,cid)
            elif destination=='under':
                b=self.own_card(s,source,ctx.get('event'))
                if b is None:
                    raise RuntimeError('A card put under this character lost its card in play.')
                b.under.append({'card':cid,'faceup':op['faceup']})
                self._emit(s,'under_put',player,b)
            elif destination=='inkwell':
                self._put_inkwell(s,player,[cid],exerted=op.get('exerted',False),origin_zone=op['zone'])
            else:
                getattr(p,destination).append(cid)
            if op['zone']=='discard' and destination!='inkwell':
                self._emit(s,'discard_left',player,card=cid)
            if op.get('shuffle'):
                self._shuffle(s,player)
            ctx['success']=True
            if op.get('all'):
                operations=[op]+operations
            self._run_program(s,operations,owner,source,ctx)
            return
        if kind in {'player_choose','choose_group'}:
            if action['kind']=='vm_choose':
                self.record_chosen(s,q['player'],action['target'],source,ctx)
                q['chosen'].append(action['target'])
                if kind=='choose_group' and len(q['chosen'])<q['maximum']:
                    s.selection=q
                    return
            if not q['chosen']:
                # "Up to N" finished with none chosen: legal (6.1.3), but nothing happens (6.1.1).
                self.limit_unresolved(ctx)
            if kind=='choose_group' and len(q['chosen'])>1 and self.leaves_play_together(q['offered']):
                # "Banish up to 2 chosen characters" (Grab Your Bow) is one instruction, performed on
                # every chosen card at once (6.7.2.3), so they leave play together and each one's
                # abilities see the others leave (7.4.3). Banished one per copy, the first card
                # left alone and missed the rest (Cruella De Vil - Style Icon's OUT OF SEASON).
                operations=[{**q['offered'][0],'ref_uids':list(q['chosen'])}]+operations
            else:
                operations=[{**child,'ref_uid':uid} for uid in q['chosen'] for child in q['offered']]+operations
            self._run_program(s,operations,owner,source,ctx)
            return
        if kind=='optional':
            ctx['success']=action['accept']
            if action['accept']:
                operations=list(q['offered'])+operations
            else:
                # Its `else`: what the ability still does when this "may" is declined. The choice
                # covers only its own sentence; the others resolve as normal (6.1.4, 6.2.5). Rust
                # `OpKind::Optional` runs the same branch (`else_at`).
                operations=list(q.get('declined',[]))+operations
        elif kind=='play_free':
            cid=getattr(s.players[owner],q['zone'])[action['index']]
            self.prepare_free_play(s,owner,cid)
            cid=getattr(s.players[owner],q['zone']).pop(action['index'])
            if q['zone']=='discard':
                self._emit(s,'discard_left',owner,card=cid)
            self.enter_played(s,owner,cid,exerted=action['exerted'],deferred=True)
            ctx['success']=True
        elif kind=='pay':
            ctx['success']=action['accept']
            if action['accept']:
                self._spend(s,owner,q['amount'],action)
                operations=list(q['offered'])+operations
        elif kind=='branch':
            operations=list(q['branches'][action['index']])+operations
        elif kind=='target':
            self._run_program(s,operations,owner,source,ctx,action)
            return
        elif kind=='recover':
            player=q['zone_owner']; cid=s.players[player].discard.pop(action['index'])
            if q['destination']=='inkwell':
                self._put_inkwell(s,player,[cid],origin_zone='discard')
            else:
                getattr(s.players[player],q['destination']).append(cid)
                self._emit(s,'discard_left',player,card=cid)
            ctx.update(success=True,recovered_card=cid,recovered_instance=cid.instance)
        elif kind=='put_hand_under':
            b=self.own_card(s,source,ctx.get('event'))
            if b is None:
                raise RuntimeError('A card put under this character lost its card in play.')
            b.under.append({'card':s.players[owner].hand.pop(action['index']),'faceup':False})
            self._emit(s,'under_put',owner,b)
            ctx['success']=True
        elif kind=='order_limbo':
            entry=s.limbo.pop(action['index'])
            if q.get('destination')=='top':
                s.players[entry['owner']].deck.insert(q['offset'],entry['card'])
                q['offset']+=1
            else:
                s.players[entry['owner']].deck.append(entry['card'])
            if any(e['group']==q['group'] for e in s.limbo):
                s.selection=q
                return
        elif kind=='look':
            p=s.players[owner]; k=action['kind']
            if k=='vm_look_take':
                cid=p.deck.pop(action['index']); p.hand.append(cid)
                q['count']-=1; q['take']-=1
                if q['reveal']:
                    s.public_events.append({'event':'reveal','player':owner,'card':cid})
                if not q['take']:
                    q['stage']='order'
                s.selection=q
                return
            if k=='vm_look_finish':
                if q['stage']=='take' and q['count']:
                    q['stage']='order'; s.selection=q
                    return
            elif k=='vm_look_either':
                if action['bottom'] and q['count']:
                    p.deck.append(p.deck.pop(0))
            elif k=='vm_look_order':
                cid=p.deck.pop(action['index'])
                if q['rest']=='top':
                    p.deck.insert(q.get('offset',0),cid)
                    q['offset']=q.get('offset',0)+1
                else:
                    p.deck.append(cid)
                q['count']-=1
                if q['count']:
                    s.selection=q
                    return
            elif k=='vm_look_top':
                p.deck.insert(0,p.deck.pop(action['index']))
                q.update(rest='bottom',offset=1,count=q['count']-1)
                if q['count']:
                    s.selection=q
                    return
        else:
            raise RuntimeError('Unsupported effect continuation.')
        self._run_program(s,operations,owner,source,ctx)

    def selection_observation(self,s,seat):
        q=deepcopy(s.selection)
        if not q:
            return None
        if q.get('kind','').startswith('zone_') and q['kind']!='zone_card':
            return self.zone_observation(s,q,seat)
        if q.get('kind','').startswith('reveal_'):
            return self.reveal_observation(s,q,seat)
        if q.get('kind')=='look':
            offset=q.get('offset',0)
            q['visible_cards']=list(s.players[q['player']].deck[offset:offset+q['count']]) if seat==q['player'] else None
        if q.get('kind')=='order_limbo':
            q['visible_cards']=[e['card'] if e['faceup'] else None for e in s.limbo if e['group']==q['group']]
        if q.get('kind')=='playrule_top' and q.get('public') is False:
            # A declined "may reveal" (Fairy Godmother - Magical Benefactor; play_rules.py
            # `resume_play_rule`): the top card isn't revealed (6.1.4, 6.1.14.1), but its player, whom
            # the later sentences direct to play it or put it on the bottom, looks at it (7.1.3); the
            # other player can't look at a card in a deck (7.1.3, 7.2.2). As `reveal_observation` shows
            # a private `reveal_top_choice`.
            q['visible_cards']=list(s.players[q['player']].deck[:1]) if seat==q['player'] else None
        if q.get('kind')=='zone_card' and q['operation']['zone']=='hand' and seat!=q['player']:
            q['indices']=None
        return q
