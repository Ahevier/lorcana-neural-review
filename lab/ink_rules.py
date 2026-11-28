"""Normal inking permissions and private inkwell-entry notifications.

Official 4.2.1/4.2.3 separates the turn action from effects putting cards into the
inkwell. 7.5.2 makes each physical card entering an individual event; 7.5.6 does
not reveal those effect-added cards or require their inkwell symbol.
"""
import re

import lab

INK_OPERATORS={'ink_allowance','ink_exert','ink_ramp_players','gain_drops','ink_gain_finished'}
INK_STATIC_KINDS={'ink_permission','ink_entry','ink_drop_replacement'}


def compile_ink(a):
    from rules_catalog import effect,compile_effect
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a['type']=='static':
        if text=='If you would get an ink drop, you may put the top card of your deck into your inkwell facedown and exerted instead.':
            return {'static':'ink_drop_replacement','replacement':'top_deck_for_one_drop'}
        if text in {'You may ink an additional card.','During your turn, you may ink an additional card.'}:
            return {'static':'ink_permission','additional':1}
        if text=='You can ink cards from your discard.':
            return {'static':'ink_permission','zone':'discard'}
        if text=="Cards enter opponents' inkwells exerted.":
            return {'static':'ink_entry','side':'opponent','exerted':True}
    if a['type']=='action' and text=='This turn, you may ink an additional card.':
        return effect('action',[{'op':'ink_allowance','amount':1}])
    if a['type']=='action':
        optional=text[:8].lower()=='you may '
        body=text[8:] if optional else text
        body=body[:1].upper()+body[1:]
        if body=='Exert all cards in your inkwell.':
            return effect('action',[{'op':'ink_exert'}],optional)
        match=re.fullmatch(r'Each player puts the top (card|\d+ cards) of their deck into their inkwell facedown( and exerted)?\.',body)
        if match:
            return effect('action',[{'op':'ink_ramp_players','count':1 if match[1]=='card' else int(match[1].split()[0]),'exerted':bool(match[2])}],optional)
        match=re.fullmatch(r'(Exert all cards in your inkwell\.) (.+)',body)
        if match:
            child=compile_effect({'type':'action','effect':match[2]})
            if child and not child.get('cost') and not child.get('alternative') and not child.get('limit'):
                tail=child['operations']
                if child.get('optional'):
                    tail=[{'op':'optional','operations':tail}]
                if child.get('condition'):
                    tail=[{'op':'if','predicate':child['condition'],'then':tail}]
                head=[{'op':'ink_exert'}]
                if optional:
                    head=[{'op':'optional','operations':head}]
                return effect('action',head+[{'op':'effect_block','operations':tail}])
    return None


class InkMixin:
    def _gain_ink_drops(self,s,recipient,amount):
        """Notify only gains that actually occur, after replacement processing."""
        s.players[recipient].ink_drops+=amount
        self._notify_ink_drops(s,recipient,amount)

    def _notify_ink_drops(self,s,recipient,amount):
        for _ in range(amount):
            self._emit(s,'gain_drop',recipient,amount=1)
        if amount:
            self._emit(s,'gain_drops',recipient,amount=amount)

    def start_ink_operation(self,s,operation,remaining,owner,source,context):
        if operation['op']=='ink_gain_finished':
            context['success']=all(context['ink_gain_results'].pop(operation['group']))
            return False
        if operation['op']!='gain_drops':
            self.apply_ink_operation(s,operation,owner)
            return False
        recipient=owner if operation.get('side','own')=='own' else 1-owner
        amount=max(0,int(self.quantity(s,operation['amount'],owner,source,
                                     {**context,**context.get('event',{})})))
        if not amount:
            # 6.1.1: gaining 0 ink drops resolves with no effect (resolution.py `limit_unresolved`).
            self.limit_unresolved(context)
        if operation.get('side')=='both':
            # 6.7.6: turn order, independent of the ability's controller.
            # Keep one shared resolution context for the replacement event.
            group=str(context.get('next_ink_gain_group',0))
            context['next_ink_gain_group']=int(group)+1
            context.setdefault('ink_gain_results',{})[group]=[]
            child={k:v for k,v in operation.items() if k not in {'condition','requires_previous'}}
            children=[{**child,'side':'own' if player==owner else 'opponent','amount':amount,'gain_group':group}
                      for player in (s.active,1-s.active)]
            self._run_program(s,children+[{'op':'ink_gain_finished','group':group}]+remaining,owner,source,context)
            return True
        # CR 6.5.2: the entire resolving ability is one replacement event,
        # including separate gain instructions and suspended continuations.
        key=f'top_deck_for_one_drop:{recipient}'
        offered=context.setdefault('ink_drop_replacement_chances',[])
        applied=context.setdefault('ink_drop_replacements_applied',[])
        candidates={b.uid:{'player':recipient,'uid':b.uid,'instance':b.card.instance} for seat,b,row in self._ink_rules(s,recipient)
                    if seat==recipient and row['static']=='ink_drop_replacement'}
        seen={(row['player'],self.resolve_uid(s,row['uid']),row['instance']) for row in offered}
        choices=[uid for uid,row in candidates.items() if (recipient,uid,row['instance']) not in seen]
        if amount and choices and key not in applied:
            offered.extend(candidates[uid] for uid in choices)
            self._suspend(s,'ink_drop_replacement',owner,source,remaining,context,
                          recipient=recipient,amount=amount,candidates=choices,replacement_key=key,
                          operation=operation)
            s.selection['player']=recipient
            return True
        self._gain_ink_drops(s,recipient,amount)
        self._ink_gain_result(context,operation,amount>0)
        return False

    def _ink_gain_result(self,context,operation,complete):
        context['success']=complete
        if 'gain_group' in operation:
            context['ink_gain_results'][operation['gain_group']].append(complete)

    def ink_choices(self,s):
        q=s.selection
        return ([{'kind':'vm_ink_drop_replacement','source':uid} for uid in q['candidates']]+
                [{'kind':'vm_ink_drop_replacement','skip':True}])

    def resume_ink(self,s,action,q):
        recipient=q['recipient'];amount=q['amount']
        cards=[]
        if not action.get('skip'):
            # Singular "an ink drop" replaces one counter, not the entire gain.
            # 6.5.1 allows partial replacement; 6.5.5/6.5.8 prohibit repeating
            # it for the remaining counters or another copy in this event.
            amount-=1
            q['context']['ink_drop_replacements_applied'].append(q['replacement_key'])
            p=s.players[recipient]
            cards=[p.deck.pop(0)] if p.deck else []
            self._put_inkwell(s,recipient,cards,exerted=True,origin_zone='deck',notify=False)
        s.players[recipient].ink_drops+=amount
        # Finish the modified gain instruction before observing its entries.
        self._notify_inkwell(s,recipient,len(cards))
        self._notify_ink_drops(s,recipient,amount)
        self._ink_gain_result(q['context'],q['operation'],amount==q['amount'] and amount>0)
        self._run_program(s,q['remaining'],q['owner'],q['source'],q['context'])

    def _ink_rules(self,s,owner):
        for source_owner,player in enumerate(s.players):
            for source in player.board:
                for rule in self.cards[source.card].get('statics',[]):
                    if rule['static'] not in INK_STATIC_KINDS:
                        continue
                    if rule.get('condition') and not self.condition_holds(s,rule['condition'],source_owner,source.uid):
                        continue
                    yield source_owner,source,rule

    def ink_limit(self,s,owner):
        additional=sum(rule.get('additional',0) for source_owner,_,rule in self._ink_rules(s,owner)
                       if source_owner==owner and rule['static']=='ink_permission')
        additional+=sum(row['additional'] for row in s.timed if row.get('ink_allowance') and row['owner']==owner)
        return 1+additional

    def can_ink(self,s,owner):
        p=s.players[owner]
        # Retain compatibility with older fixture states that set only inked.
        used=max(p.inked_count,int(p.inked))
        return self.during_turn(s,owner) and used<self.ink_limit(s,owner)

    def ink_from_discard_allowed(self,s,owner):
        return any(source_owner==owner and row['static']=='ink_permission' and row.get('zone')=='discard'
                   for source_owner,_,row in self._ink_rules(s,owner))

    def ink_enters_exerted(self,s,owner):
        return any(row['static']=='ink_entry' and row.get('exerted') and
                   (row.get('side')=='opponent' and source_owner!=owner or row.get('side','own')=='own' and source_owner==owner)
                   for source_owner,_,row in self._ink_rules(s,owner))

    def _notify_inkwell(self,s,owner,count):
        # Deliberately no CID, physical instance, source position or card type.
        for _ in range(count):
            self._emit(s,'inkwell_entered',owner)

    def _put_inkwell(self,s,owner,cards,exerted=False,origin_zone=None,notify=True):
        cards=list(cards)
        p=s.players[owner]
        p.inkwell.extend(cards)
        if not exerted and not self.ink_enters_exerted(s,owner):
            p.ready_ink+=len(cards)
        if origin_zone=='discard':
            for cid in cards:
                self._emit(s,'discard_left',owner,card=cid)
        if notify:
            self._notify_inkwell(s,owner,len(cards))

    def perform_ink(self,s,action):
        owner=s.active;p=s.players[owner];zone=action.get('zone','hand')
        cards=getattr(p,zone)
        cid=cards[action['index']]
        # Normal inking reveals and verifies its card, unlike effect ramp.
        s.public_events.append({'event':'reveal','player':owner,'card':cid})
        cid=cards.pop(action['index'])
        p.inked_count=max(p.inked_count,int(p.inked))+1
        p.inked=True
        self._put_inkwell(s,owner,[cid],origin_zone=zone)
        self._emit(s,'inked',owner,card=cid,origin_zone=zone)

    def apply_ink_allowance(self,s,operation,owner):
        s.timed.append({'ink_allowance':True,'owner':owner,'additional':operation['amount'],
                        'target':None,'expires_phase':'end','expires_turn':s.turn})

    def apply_ink_operation(self,s,operation,owner):
        if operation['op']=='ink_allowance':
            self.apply_ink_allowance(s,operation,owner)
        elif operation['op']=='ink_exert':
            s.players[owner].ready_ink=0
        elif operation['op']=='ink_ramp_players':
            for player in (s.active,1-s.active):
                p=s.players[player]
                cards=p.deck[:operation['count']]
                del p.deck[:len(cards)]
                self._put_inkwell(s,player,cards,exerted=operation['exerted'],origin_zone='deck')
        else:
            raise RuntimeError('Unknown ink operation: '+operation['op'])
