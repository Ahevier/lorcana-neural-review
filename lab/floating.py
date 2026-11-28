"""Floating and delayed triggered abilities persist independently (6.2.7)."""
from copy import deepcopy
import re

from card_identity import discard_stay

FLOAT_OPERATORS={'spawn_trigger'}


def compile_floating(a):
    from rules_catalog import compile_effect,effect
    import lab
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a['type']!='action':
        return None
    text=re.sub(r'^For (?:the rest of )?this turn, ','',text)
    trigger,separator,body=text.partition(', ')
    if not separator:
        return None
    delayed=trigger in {'At the end of your turn','At the start of your next turn'}
    if not delayed and ' this turn' not in trigger and not a.get('effect','').startswith(('For this turn,','For the rest of this turn,')):
        return None
    trigger=trigger.replace(' this turn','')
    bound=bool(re.match(r'(?:Whenever|The next time) (?:they|that character) ',trigger))
    once=trigger.startswith('The next time ')
    if once:
        trigger='Whenever '+trigger[len('The next time '):]
    trigger=re.sub(r'^(Whenever) (?:they|that character) ',r'\1 this character ',trigger)
    trigger=re.sub(r'^(Whenever this character) challenge\b',r'\1 challenges',trigger)
    effect_target=body in {'banish them.','banish that character.'}
    if delayed and effect_target:
        child=effect('event',[{'op':'banish','ref':'last_target'}])
        child['listen']={'events':['turn_end' if trigger.startswith('At the end') else 'turn_start'],'side':'own'}
    else:
        child=compile_effect({'type':'triggered','effect':trigger+', '+body})
    if not child or child['trigger']!='event':
        return None
    return effect('action',[{'op':'spawn_trigger','effect':child,'duration':None if delayed else 'this_turn',
                             'bind_target':bound,'bind_effect_target':effect_target,'once':once or delayed}])


class FloatingMixin:
    def spawn_trigger(self,s,op,owner,source,context):
        program=deepcopy(op['effect'])
        origin=self.live_source(s,source,context.get('event'))
        if op.get('bind_effect_target'):
            if context.get('target') is None:
                return
            for operation in program['operations']:
                if operation.get('ref')=='last_target':
                    operation.pop('ref')
                    operation['ref_uid']=context['target']
        if op.get('bind_target'):
            if context.get('target') is None:
                return
            program['listen'].pop('self',None)
            program['listen']['fixed_uid']=context['target']
        event=deepcopy(context.get('event',{}))
        if origin:
            event.update(self.source_snapshot(s,origin))
        row={'id':s.next_floating,'owner':owner,'source':source,'card':origin.card if origin else None,
             'effect':program,'context':event,'once':op.get('once',False)}
        s.next_floating+=1
        if op.get('duration')=='this_turn':
            row.update(expires_turn=s.turn,expires_phase='end')
        s.floating.append(row)

    def emit_floating(self,s,event,actor,subject,card,details):
        for row in list(s.floating):
            effect=row['effect']; owner=row['owner']; source=row['source']
            if not self.event_matches(s,effect['listen'],event,actor,subject,owner,source,card,details):
                continue
            program=deepcopy(effect)
            # The event's card is this event's, with its own stay (events.py `_emit` records both):
            # the row's context is the creating ability's, whose `event_stay` named another card, or
            # this one in another stay (7.1.6, 6.1.11.1). It used to keep that stay beside this
            # event's instance (D23 (d)); no Core floating program reads either.
            event_card=subject.card if subject else details.get('card')
            program['event_context']={**row['context'],'event':event,'event_player':actor,
                'event_uid':subject.uid if subject else None,'event_card':card['id'] if card else None,
                'event_instance':getattr(event_card,'instance',None),'event_stay':discard_stay(s,event_card),**details}
            program['limit_key']='floating:'+str(row['id'])
            s.bag.append({'controller':owner,'source':source,'card':row['card'],'effect':program})
            if row['once']:
                s.floating.remove(row)

    def expire_floating(self,s,phase):
        s.floating=[r for r in s.floating if not (r.get('expires_phase')==phase and r['expires_turn']<=s.turn)]
