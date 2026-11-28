"""Translate engine-provided legal actions into interaction affordances.

This layer groups choices; it never adds actions, filters targets, or predicts
combat outcomes. Only a legal action ID can be committed by the client.
"""
import json

VERBS={'ink':'Ink','play':'Play','shift':'Shift','sing':'Sing','begin_singing':'Sing together',
       'quest':'Quest','challenge':'Challenge','activate':'Activate','boost':'Boost','move':'Move',
       'choose_singer':'Choose singer','finish_singing':'Finish singing','end':'End turn',
       'resolve':'Resolve ability','resolve_action':'Resolve card','vm_target':'Choose target'}
HAND_KINDS={'ink','play','shift','sing','begin_singing','play_rule','shift_variant'}


def action_view(action,index,label,observation):
    kind=action['kind']
    source_ref=None
    if kind in HAND_KINDS:
        source_ref=f"{action.get('zone','hand')}:{action['index']}"
    elif action.get('source') is not None:
        source_ref=f"board:{action['source']}"
    # Distinct triggered abilities and activated abilities must not collapse.
    family=json.dumps([kind,source_ref,action.get('effect'),action.get('index') if kind=='resolve' else None],separators=(',',':'))
    q=observation.get('selection') or {}
    choice_card=None
    pool=None
    if kind=='vm_recover':
        pool=observation['players'][q.get('zone_owner',0)]['discard']
    elif kind.startswith('vm_') and isinstance(action.get('index'),int):
        pool=q.get('visible_cards')
        zone=q.get('zone') or (q.get('operation') or {}).get('zone')
        if kind in {'vm_zone_under_order','vm_recover'}:
            zone='discard'
        if pool is None and zone in {'hand','discard'}:
            pool=observation['players'][q.get('zone_owner',q.get('player',0))].get(zone)
    if isinstance(pool,list) and isinstance(action.get('index'),int) and 0<=action['index']<len(pool):
        candidate=pool[action['index']]
        choice_card=candidate if isinstance(candidate,str) else None
    verb=VERBS.get(kind,kind.removeprefix('vm_').replace('_',' ').capitalize())
    if action.get('skip') or action.get('accept') is False:
        verb='Decline'
    elif action.get('accept') is True:
        verb='Accept'
    result={'id':index,'label':label,'kind':kind,'verb':verb,'family':family,'source_ref':source_ref,
            'source':action.get('source'),'target':action.get('target'),'to_target':action.get('to_target'),
            'index':action.get('index'),'zone':action.get('zone'),'choice_card':choice_card,
            'has_extra_costs':bool(action.get('extra_costs'))}
    # These describe already-legal choices. Do not discard their meaning before
    # the client can name the player, destination, mode, or payment involved.
    for field in ['amount','drops','exerted','accept','skip','no_target','alternative','indices','bottom',
                  'player','pay','reveal','move','decline','decline_play','destination','name',
                  'method','sources','singers','source_under','bottom_cost_index','extra_costs',
                  'mode','location','shift_method','together']:
        if field in action:
            result[field]=action[field]
    return result


def interaction_view(state,actions,views,opening):
    resolving=bool(state.selection or state.pending or state.bag or state.singing)
    mode='opening' if opening else 'resolution' if resolving else 'main'
    auto=None
    if not opening and len(actions)==1:
        action=actions[0]
        if action['kind'] in {'resolve','resolve_action'} and not any(
            action.get(key) is not None and action.get(key) is not False
            for key in ['target','to_target','indices','amount','accept','skip','alternative']
        ):
            auto=0
    return {'mode':mode,'required':resolving,'auto_action':auto,
            'target_ids':sorted({v['target'] for v in views if v['target'] is not None}),
            'family_count':len({v['family'] for v in views})}
