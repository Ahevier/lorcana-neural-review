"""Applied abilities and durations bound to a particular source (6.1.13/6.4).

Applied effects follow the receiving permanent through Shift (8.10.5). A
source-bound effect identifies the original physical source, never its name or
the card that might subsequently cover it.
"""
from copy import deepcopy
import re

import lab

APPLIED_OPERATORS={'source_bound_apply'}
APPLIED_OPERATORS.add('rule_play_forbidden')
APPLIED_OPERATORS.add('entry_restore')
APPLIED_OPERATORS.add('rule_challenges_forbidden')
APPLIED_OPERATORS.add('next_entry_modifier')
APPLIED_OPERATORS.add('next_ready_cap')
_TIMING={'this turn':'this_turn','until the start of your next turn':'next_start',
         'until the end of your next turn':'next_end'}


def _quoted_properties(words):
    """Compile the complete quoted ability, or reject the entire grant."""
    import rules_catalog as rc
    words=words if words.endswith('.') else words+'.'
    # Static permissions/restrictions become properties of the applied row.
    if words=='This character can challenge ready characters.':
        return {'permissions':{'challenge_ready':True}}
    static=rc.compile_effect({'type':'static','effect':words})
    if static and static.get('static')=='continuous' and static.get('scope')=='self':
        allowed={'static','scope','changes','keywords','restrictions','permissions','classifications','effects'}
        if set(static)<=allowed:
            return {k:deepcopy(v) for k,v in static.items() if k not in {'static','scope'}}
    if ' — ' in words:
        costs,body=words.split(' — ',1)
        child=rc.compile_effect({'type':'activated','costs':costs.split(', '),'effect':body})
    elif words.startswith(('When ','Whenever ','Once ','Twice ','During ','At ')):
        child=rc.compile_effect({'type':'triggered','effect':words})
    else:
        return None
    if not child or child.get('trigger') not in {'activate','event','quests','played','leaves','played_or_leaves'}:
        return None
    return {'effects':[child]}


def compile_applied(a):
    import rules_catalog as rc
    from extra_patterns import _group_selector
    if a.get('type')!='action':
        return None
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    match=re.fullmatch(r"[Ee]ach opponent can't ready more than (\d+) of their characters at the start of their next turn\.",body)
    if match:
        return rc.effect('action',[{'op':'next_ready_cap','maximum':int(match[1])}],optional)
    if body in {"Characters can't challenge until the start of your next turn.","characters can't challenge until the start of your next turn."}:
        return rc.effect('action',[{'op':'rule_challenges_forbidden'}],optional)
    if body=='The next character you play this turn enters play exerted and gains Bodyguard until the start of your next turn.':
        return rc.effect('action',[{'op':'next_entry_modifier','filter':{'type':'Character'},'exerted':True,
                                    'keywords':{'Bodyguard':1},'grant_duration':'next_start'}],optional)
    match=re.fullmatch(r'[Cc]hosen (.+?) (gets? .+?) and can\x27t ⟳ to sing songs (this turn|until the start of your next turn)\.',body)
    if match and (target:=rc.selector(match[1])) and (changes:=rc.continuous_changes(match[2])):
        return rc.effect('action',[{'op':'apply','selector':target,'duration':_TIMING[match[3]],**changes,'restrictions':{'sing':True}}],optional)
    match=re.fullmatch(r'[Cc]hosen (.+?) gains Singer and counts as having \+(\d+) cost to sing songs (this turn|until the start of your next turn)\.',body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'apply','selector':target,'duration':_TIMING[match[3]],'keywords':{'Singer':0},'singing_bonus':int(match[2])}],optional)
    match=re.fullmatch(r'[Oo]pponents can\x27t play (actions|items|actions or items) until the start of your next turn\.',body)
    if match:
        types=[{'type':{'actions':'Action','items':'Item'}[word]} for word in match[1].split(' or ')]
        return rc.effect('action',[{'op':'rule_play_forbidden','filter':types[0] if len(types)==1 else {'any_of':types}}],optional)
    # The source is captured at resolution. A source that already left or was
    # covered cannot establish a fresh while-source effect on its replacement.
    match=re.fullmatch(r'[Cc]hoose a (.+?)\. While this item is in play, that (character|location|item) gains (.+)\.',body)
    if match and (target:=rc.selector(match[1])) and target['type']==match[2].capitalize():
        properties=rc.continuous_changes('gains '+match[3])
        if properties:
            return rc.effect('action',[{'op':'source_bound_apply','target_filter':target,**properties}],optional)
    match=re.fullmatch(r"[Cc]hoose a (.+?)\. They can't (challenge or quest|quest or challenge|quest|challenge) while this item is in play\.",body)
    if match and (target:=rc.selector(match[1])):
        return rc.effect('action',[{'op':'source_bound_apply','target_filter':target,
                                    'restrictions':{key:True for key in match[2].split(' or ')}}],optional)
    match=re.fullmatch(r'(.+?) (?:gains?|(?:(gets? .+?) and gains?)|(?:gains? (.+?) and)) “([^“”]+)” (this turn|until the start of your next turn|until the end of your next turn)\.',body)
    if not match:
        return None
    subject,modifier,keyword_modifier,words,timing=match.groups()
    modifier=modifier or keyword_modifier
    properties=_quoted_properties(words)
    changes=rc.continuous_changes(modifier) if modifier else {'changes':{},'keywords':{}}
    if properties is None or changes is None:
        return None
    # One application contains both conjuncts, so each property has exactly the
    # same target, grant identity, and expiration boundary.
    for field in ('changes','keywords'):
        properties[field]={**properties.get(field,{}),**changes[field]}
    operation={'op':'apply','duration':_TIMING[timing],**properties}
    if subject[:7].lower()=='chosen ' and (target:=rc.selector(subject[7:])):
        return rc.effect('action',[{**operation,'selector':target}],optional)
    if subject in {'This character','this character','He','he','She','she','They','they'}:
        return rc.effect('action',[{'op':'self_op','operation':operation}],optional)
    if subject.lower().startswith(('your ','all ','each opposing ')):
        group=re.sub(r'^[Aa]ll ','',subject)
        group=re.sub(r'^[Ee]ach opposing ','opposing ',group)
        target=_group_selector(group[:1].lower()+group[1:])
        if target:
            return rc.effect('action',[{'op':'group','selector':target,'operations':[operation]}],optional)
    return None


class AppliedMixin:
    def begin_capped_ready(self,s):
        owner=s.active
        caps=[row['maximum'] for row in s.timed if row.get('ready_cap') and row['player']==owner and row['expires_turn']==s.turn]
        if not caps:
            return False
        p=s.players[owner]
        others=[card.uid for card in p.board if self.cards[card.card]['type']!='Character' and not card.ready and self.can_ready(s,owner,card)]
        pool=[card.uid for card in p.board if self.cards[card.card]['type']=='Character' and not card.ready and self.can_ready(s,owner,card)]
        maximum=min(min(caps),len(pool))
        if maximum:
            self._suspend(s,'applied_ready_cap',owner,None,[],{'success':True,'event':{}},pool=pool,maximum=maximum,chosen=[],ready_others=others)
        else:
            self.ready_batch(s,owner,[self.find(s,uid)[1] for uid in others],inkwell=True)
            self.finish_ready_step(s)
        return True

    def entry_choice_options(self,card,forced_exerted=False):
        if forced_exerted and not any(row.get('entry_reward') for row in card.get('statics',[])):
            return [True]
        return self.entry_options(card)

    def queue_entry_reward(self,s,owner,target,choice,deferred=False):
        if not choice:
            return
        for row in self.cards[target.card].get('statics',[]):
            if not row.get('entry_reward'):
                continue
            for program in row['effects']:
                entry={'owner':owner,'source':target.uid,'operations':deepcopy(program['operations']),
                       'context':{'success':True,'event':self.source_snapshot(s,target)}}
                if deferred:
                    s.action_queue.append({'entry_effect':True,**entry})
                else:
                    s.entry_queue.append(entry)

    def run_entry_rewards(self,s,remaining,owner,source,context,initial_choice=None):
        entries=s.entry_queue;s.entry_queue=[]
        entry=entries.pop(0)
        restore={'op':'entry_restore','saved_owner':owner,'saved_source':source,'saved_context':deepcopy(context),
                 'remaining':deepcopy(remaining),'initial_choice':deepcopy(initial_choice),'entries':entries}
        operations=self.freeze_counts(s,entry['operations'],entry['owner'],entry['source'],entry['context']['event'])
        self._run_program(s,operations+[restore],entry['owner'],entry['source'],entry['context'])

    def start_applied(self,s,op,remaining,owner,source,context):
        if op['op']=='next_ready_cap':
            player=1-owner
            s.timed.append({'target':None,'owner':owner,'player':player,'ready_cap':True,'maximum':op['maximum'],
                            'expires_phase':'ready','expires_turn':s.turn+(2 if s.active==player else 1)})
            return False
        if op['op']=='rule_challenges_forbidden':
            s.timed.append({'target':None,'owner':owner,'global_restriction':'challenge',
                            'expires_phase':'start','expires_turn':s.turn+(2 if s.active==owner else 1)})
            return False
        if op['op']=='next_entry_modifier':
            s.timed.append({'target':None,'owner':owner,'next_entry':True,'filter':deepcopy(op['filter']),
                            'exerted':op['exerted'],'entry_keywords':deepcopy(op['keywords']),'grant_duration':op['grant_duration'],
                            'expires_phase':'end','expires_turn':s.turn})
            return False
        if op['op']=='entry_restore':
            s.entry_queue=op['entries']+s.entry_queue
            self._run_program(s,op['remaining'],op['saved_owner'],op['saved_source'],op['saved_context'],op.get('initial_choice'))
            return True
        if op['op']=='rule_play_forbidden':
            s.timed.append({'target':None,'owner':owner,'play_forbidden':True,'filter':deepcopy(op['filter']),
                            'expires_phase':'start','expires_turn':s.turn+(2 if s.active==owner else 1)})
            return False
        if op['op']!='source_bound_apply':
            raise RuntimeError('Unknown applied operation.')
        pool=self.targets(s,op['target_filter'],owner,source)
        if not pool:
            context['success']=False
            return False
        event=context.get('event',{})
        origin=self.live_source(s,source,event)
        instance=event.get('source_instance')
        if instance is None and origin:
            instance=origin.card.instance
        self._suspend(s,'applied_target',owner,source,remaining,context,
                      operation=deepcopy(op),pool=pool,source_instance=instance)
        return True

    def applied_choices(self,s):
        if s.selection['kind']=='applied_ready_cap':
            q=s.selection
            return [{'kind':'vm_applied_ready','target':uid} for uid in q['pool'] if uid not in q['chosen']]
        return [{'kind':'vm_applied_target','target':uid} for uid in s.selection['pool']]

    def resume_applied(self,s,action,q):
        if q['kind']=='applied_ready_cap':
            q['chosen'].append(action['target'])
            if len(q['chosen'])<q['maximum']:
                s.selection=q
                return
            cards=[self.find(s,uid)[1] for uid in q['chosen']+q['ready_others']]
            cards=[card for card in cards if card]
            self.ready_batch(s,q['player'],cards,inkwell=True)
            self.finish_ready_step(s)
            return
        owner,source,context=q['owner'],q['source'],q['context']
        _,target=self.find(s,action['target'])
        context['success']=target is not None
        if target:
            self.record_chosen(s,q['player'],target.uid,source,context)
            context.update(target=target.uid,target_card=target.card)
            operation={**q['operation'],'duration':'while_source','source_uid':source,
                       'source_instance':q['source_instance']}
            self.add_timed(s,owner,target,operation)
            self.settle_keywords(s)
        self._run_program(s,q['remaining'],owner,source,context)
