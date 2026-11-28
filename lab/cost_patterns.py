"""Reveal costs, bound name facts, and loss of a specifically named ability.

A revealed card is not discarded or moved. Two physical hand positions must be
chosen, and one of their shared printed names binds subsequent 'that name'.
"""
import re

import lab

COST_OPERATORS={'named_payment_modifier'}
COST_STATIC_KINDS={'named_ability_loss'}
COST_ATOM_KINDS={'reveal_name_pair'}


# Official 5.2.6.3: the one character whose name line has no ampersand but is treated as if it did.
AMPERSAND_AS_IF={"Chip 'n' Dale - Recovery Rangers":" 'n' "}


def singular_names(name,full_name=None):
    """Official 5.2.6.1: a character with an ampersand between two names on its name line (or
    treated as having one, 5.2.6.3) also has each of those singular names."""
    mark=AMPERSAND_AS_IF.get(full_name,' & ')
    return name.split(mark) if mark in name else []


def printed_names(card):
    """Dual characters have combined and individual names; Shift aliases don't apply."""
    names={card['base_name'],*card.get('printed_name_aliases',[])}
    if card['type']!='Character':
        return frozenset(names)
    return frozenset(part for name in names for part in [name,*singular_names(name,card.get('label'))])


def compile_cost_pattern(a):
    import rules_catalog as rc
    text=re.sub(r'\s+\([^()]*\)','',lab.clean(a.get('effect','')))
    if a.get('type')=='static':
        match=re.fullmatch(r'Your (.+?) characters lose the Stone by Day ability\.',text)
        if match and match[1] in rc.CLASSIFICATIONS:
            return {'static':'named_ability_loss','scope':'friendly','filter':{'type':'Character','classification':match[1]},
                    'ability_name':'Stone by Day'}
        return None
    if a.get('type')!='activated':
        return None
    reveal='Reveal 2 cards with the same name in your hand'
    costs=a.get('costs',[])
    if costs.count(reveal)!=1:
        return None
    other=[cost for cost in costs if cost!=reveal]
    certificate=rc.compile_effect({'type':'activated','costs':other,'effect':'Gain 0 lore.'}) if other else None
    if other and certificate is None:
        return None
    cost=dict(certificate['cost']) if certificate else {}
    cost['extra']=list(cost.get('extra',[]))+[{'kind':'reveal_name_pair','count':2}]
    match=re.fullmatch(r'[Yy]ou pay (\d+) ⬡ less for the next card you play with that name this turn\.',text)
    if match:
        return rc.effect('activate',[{'op':'named_payment_modifier','amount':int(match[1]),'context_key':'revealed_name'}],cost=cost)
    child=rc.compile_effect({'type':'action','effect':text})
    if child:
        child.update(trigger='activate',cost=cost)
        return child
    return None


class CostPatternMixin:
    def start_cost_pattern(self,s,op,remaining,owner,source,context):
        if op['op']!='named_payment_modifier':
            raise RuntimeError('Unknown bound cost operation.')
        name=context.get('event',{}).get(op['context_key'])
        if not isinstance(name,str) or not name:
            raise RuntimeError('Named payment modifier has no revealed-name cost fact.')
        s.timed.append({'target':None,'owner':owner,'payment_modifier':True,'filter':{'names':[name]},
                        'amount':op['amount'],'shift_only':False,'expires_phase':'end','expires_turn':s.turn})
        return False

    def named_ability_lost(self,s,b,ability_name):
        if not ability_name:
            return False
        normalized=lab.clean(ability_name).casefold()
        target_owner,_=self.find(s,b.uid)
        for owner,player in enumerate(s.players):
            for source in player.board:
                for rule in self.cards[source.card].get('statics',[]):
                    if rule.get('static')!='named_ability_loss':
                        continue
                    if owner!=target_owner or lab.clean(rule['ability_name']).casefold()!=normalized:
                        continue
                    if rule.get('condition') and not self.condition_holds(s,rule['condition'],owner,source.uid):
                        continue
                    if self._pr_definition_matches(b.card,rule['filter'],b,s):
                        return True
        return False
