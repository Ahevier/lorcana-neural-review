"""Live classifications, isolated from out-of-play card definitions (6.4/6.6).

Only classification-producing continuous effects participate in derivation. A
scoped working view lets dependent keyword/count conditions read the current
classification approximation without recursively traversing every other aura.
"""
from contextvars import ContextVar
import re

import lab

_CLASS_VIEW=ContextVar('lorcana_classification_view',default=None)


def compile_classification(a):
    import rules_catalog as rc
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a.get('type')=='static':
        match=re.fullmatch(r'Your (other )?characters gain the (.+?) classification\.',text)
        if match and match[2] in rc.CLASSIFICATIONS:
            return {'static':'continuous','scope':'friendly','type':'Character','other':bool(match[1]),
                    'changes':{},'keywords':{},'classifications':[match[2]]}
        match=re.fullmatch(r'All opposing characters gain the (.+?) classification\.',text)
        if match and match[1] in rc.CLASSIFICATIONS:
            return {'static':'continuous','scope':'opposing','type':'Character',
                    'changes':{},'keywords':{},'classifications':[match[1]]}
        return None
    if a.get('type')!='action':
        return None
    optional=text[:8].lower()=='you may '
    body=text[8:] if optional else text
    given=re.fullmatch(r'[Gg]ive chosen (.+?) the (.+?) classification (this turn|until the start of your next turn|until the end of your next turn)\.',body)
    if given:
        body='Chosen '+given[1]+' gains the '+given[2]+' classification '+given[3]+'.'
    match=re.fullmatch(r'[Cc]hosen (.+?) gains (.+?) (this turn|until the start of your next turn|until the end of your next turn)\.',body)
    if not match:
        return None
    target=rc.selector(match[1])
    if not target:
        return None
    phrase=match[2]
    classified=re.fullmatch(r'(?:(.+?) and )?(?:the )?(.+?) classification',phrase)
    if not classified or classified[2] not in rc.CLASSIFICATIONS:
        return None
    modifiers=rc.continuous_changes('gains '+classified[1]) if classified[1] else {'changes':{},'keywords':{}}
    if modifiers is None:
        return None
    timing={'this turn':'this_turn','until the start of your next turn':'next_start','until the end of your next turn':'next_end'}
    return rc.effect('action',[{'op':'apply','selector':target,'duration':timing[match[3]],
                                'classifications':[classified[2]],**modifiers}],optional)


class ClassificationMixin:
    def _base_classifications(self,s,b):
        result=set(self.cards[b.card].get('classifications',[]))
        for row in self.timed_for(s,b):
            result.update(row.get('classifications',[]))
        return result

    def classifications(self,s,b):
        working=_CLASS_VIEW.get()
        if working and working[:2]==(id(self),id(s)):
            return frozenset(working[2].get(b.uid,self._base_classifications(s,b)))
        # Most games contain no class-giving aura: do not traverse every stat or
        # keyword effect in order to answer a printed-classification query.
        grants=[(owner,source,row) for owner,p in enumerate(s.players) for source in p.board
                for row in self.cards[source.card].get('statics',[])
                if row.get('static')=='continuous' and row.get('classifications')]
        if not grants:
            return frozenset(self._base_classifications(s,b))
        members=[(owner,card) for owner,p in enumerate(s.players) for card in p.board]
        base={card.uid:self._base_classifications(s,card) for _,card in members}
        view={uid:set(classes) for uid,classes in base.items()}
        seen=set()
        supplied={tag for _,_,row in grants for tag in row['classifications']}
        max_steps=len(members)*len(supplied)+2
        while len(seen)<max_steps:
            signature=tuple((uid,tuple(sorted(classes))) for uid,classes in sorted(view.items()))
            if signature in seen:
                raise ValueError('Classification conditions form a non-converging dependency.')
            seen.add(signature)
            token=_CLASS_VIEW.set((id(self),id(s),view))
            try:
                next_view={uid:set(classes) for uid,classes in base.items()}
                for owner,source,row in grants:
                    if row.get('condition') and not self.condition_holds(s,row['condition'],owner,source.uid):
                        continue
                    for target_owner,target in members:
                        if self._classification_scope_matches(s,owner,source,row,target_owner,target):
                            next_view[target.uid].update(row['classifications'])
            finally:
                _CLASS_VIEW.reset(token)
            if next_view==view:
                return frozenset(next_view.get(b.uid,self._base_classifications(s,b)))
            view=next_view
        raise ValueError('Classification conditions form a non-converging dependency.')

    def _classification_scope_matches(self,s,owner,source,row,target_owner,target):
        scope=row.get('scope','self')
        if scope=='self' and target.uid!=source.uid:
            return False
        if scope=='friendly' and target_owner!=owner or scope=='opposing' and target_owner==owner:
            return False
        if scope=='here' and target.location!=source.uid:
            return False
        if row.get('other') and target.uid==source.uid:
            return False
        if scope in {'friendly','opposing','here'} and self.cards[target.card]['type']!=row.get('type','Character'):
            return False
        if row.get('classification') and row['classification'] not in self.classifications(s,target):
            return False
        if row.get('names') and not self.card_matches(target.card,{'names':row['names']}):
            return False
        if row.get('state')=='exerted' and target.ready or row.get('state')=='damaged' and not target.damage:
            return False
        return self._pr_definition_matches(target.card,row.get('filter',{}),target,s)

    def classified_card_matches(self,cid,predicate,classifications=None):
        """Match an event snapshot; never look up a former permanent's state."""
        classes=self.cards[cid].get('classifications',[]) if classifications is None else classifications
        if predicate.get('any_of') and not any(self.classified_card_matches(cid,p,classes) for p in predicate['any_of']):
            return False
        if predicate.get('classification') and predicate['classification'] not in classes:
            return False
        return self.card_matches(cid,{k:v for k,v in predicate.items() if k not in {'any_of','classification'}})
