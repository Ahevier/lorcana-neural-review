"""Public numerical encodings and rules-only deck proposals for four-track pilots.

No feature has a supplied preference weight. Learned systems start from random
parameters/programs. Card names/text are legal inputs, not strategy annotations.
"""
from collections import Counter,OrderedDict,defaultdict
import hashlib
import json
import math
import random
from functools import lru_cache

import numpy as np

from search import random_deck as _random_deck,mutate as _mutate,_deck_colors

STATE_DIM=40
CARD_DIM=20
ACTION_DIM=STATE_DIM+32+CARD_DIM*2+12


def _bucket(value,n):
    return int.from_bytes(hashlib.sha256(str(value).encode()).digest()[:8],'big')%n


def legal_deck(cards,deck):
    return (len(deck)>=60 and not (set(deck)-cards.keys()) and
            max(Counter(deck).values(),default=0)<=4 and len(_deck_colors(cards,deck))<=2)


def random_legal_deck(cards,rng):
    colors=sorted({color for card in cards.values() for color in card['colors']})
    groups=[(c,) for c in colors]+[(a,b) for i,a in enumerate(colors) for b in colors[i+1:]]
    rng.shuffle(groups)
    for group in groups:
        try:
            result=_random_deck(cards,group,rng)
        except ValueError:
            continue
        if legal_deck(cards,result):
            return result
    raise ValueError('No legal deck can be sampled from this public card pool.')


def mutate_deck(cards,deck,rng):
    # Occasional fresh proposals keep every legal ink combination reachable.
    # These probabilities allocate exploration, not a preferred curve/style.
    if rng.random()<.15:
        return random_legal_deck(cards,rng)
    if len(deck)!=60:
        raise ValueError('The local pilot mutator currently proposes 60-card decks.')
    result=_mutate(deck,cards,rng,changes=rng.randint(1,6))
    if not legal_deck(cards,result):
        raise ValueError('Deck mutation violated a construction rule.')
    return result


def _number(value,default=0):
    return float(value) if isinstance(value,(int,float)) else default


def _board(view):
    return {b['uid']:b for p in view['observation']['players'] for b in p['board']}


def _stat(cards,b,key):
    return b.get('current_stats',{}).get(key,cards[b['card']].get(key,0)+b.get('modifiers',{}).get(key,0))


def state_features(cards,view):
    obs=view['observation'];seat=view['seat'];values=[]
    for p in [obs['players'][seat],obs['players'][1-seat]]:
        board=p['board']
        values.extend([p['lore']/20,p['ready_ink']/20,p['ink_size']/20,p['ink_drops']/20,
                       p['hand_size']/20,p['deck_size']/60,len(board)/30,
                       sum(cards[b['card']]['type']=='Character' for b in board)/20,
                       sum(cards[b['card']]['type']=='Item' for b in board)/20,
                       sum(cards[b['card']]['type']=='Location' for b in board)/20,
                       sum(_stat(cards,b,'strength') for b in board)/100,
                       sum(_stat(cards,b,'willpower') for b in board)/100,
                       sum(_stat(cards,b,'lore') for b in board)/40,
                       sum(b['damage'] for b in board)/100,
                       sum(b['ready'] for b in board)/20,sum(b['dry'] for b in board)/20])
    hand=obs['players'][seat].get('hand') or []
    values.extend([float(obs['active']==seat),obs['turn']/100,len(obs.get('pending') or [])/20,
                   len(obs.get('bag') or [])/20,float(bool(obs.get('selection'))),float(bool(obs.get('singing'))),
                   sum(cards[c]['cost'] for c in hand)/max(1,len(hand))/10,
                   sum(cards[c]['inkable'] for c in hand)/max(1,len(hand))])
    return np.clip(np.asarray(values,dtype=np.float64),-10,10)


def card_features(cards,cid,permanent=None):
    if cid not in cards:
        return np.zeros(CARD_DIM)
    card=cards[cid];b=permanent
    values=[card['cost']/10,(_stat(cards,b,'strength') if b else card['strength'])/10,
            (_stat(cards,b,'willpower') if b else card['willpower'])/10,
            (_stat(cards,b,'lore') if b else card['lore'])/5,float(card['inkable'])]
    values.extend(float(card['type']==kind) for kind in ['Character','Item','Location','Action'])
    values.extend([float(b.get('ready',False)) if b else 0,float(b.get('dry',False)) if b else 0,
                   b.get('damage',0)/10 if b else 0,len(b.get('under',[]))/10 if b else 0])
    # Hash the supplied executable semantics, treating operators symmetrically.
    hashed=np.zeros(7)
    def visit(value):
        if isinstance(value,dict):
            if 'op' in value or 'static' in value:
                hashed[_bucket(value.get('op',value.get('static')),7)]+=1
            for child in value.values():visit(child)
        elif isinstance(value,list):
            for child in value:visit(child)
    visit(card['effects']);visit(card['statics'])
    values.extend(np.minimum(hashed,10)/10)
    return np.asarray(values,dtype=np.float64)


def _action_card(cards,view,action,board=None):
    obs=view['observation'];own=obs['players'][view['seat']];board=_board(view) if board is None else board
    if action.get('source') in board:
        b=board[action['source']]
        # A played card is in the source zone; its Shift base is a separate fact.
        if action['kind'] not in {'shift','shift_variant','play_rule'}:
            return b['card'],b
    cid=action.get('card')
    if cid in cards:return cid,None
    index=action.get('index')
    if isinstance(index,int) and action['kind'] in {'ink','play','sing','shift','shift_variant','play_rule','begin_singing'}:
        zone=action.get('zone','hand')
        entries=own.get(zone)
        if zone=='under' and action.get('source_under') in board:
            entries=board[action['source_under']]['under']
        if entries and 0<=index<len(entries):
            item=entries[index];return item.get('card') if isinstance(item,dict) else item,None
    if action.get('source') in board:
        b=board[action['source']];return b['card'],b
    selection=obs.get('selection') or {}
    visible=selection.get('visible_cards') or []
    if isinstance(index,int) and 0<=index<len(visible):return visible[index],None
    return None,None


def action_signature(cards,view,index):
    """An observed legal action's reusable public description, without raw UIDs."""
    action=view['legal_actions'][index];board=_board(view);cid,_=_action_card(cards,view,action)
    result={k:v for k,v in action.items() if k not in {'source','sources','target','location','index','source_under'}}
    if cid is not None:result['acting_card']=cid
    for key in ['source','target','location','source_under']:
        if key not in action:continue
        value=action[key]
        result[key+'_card']=board[value]['card'] if value in board else None
    if 'sources' in action:result['sources_cards']=[board[uid]['card'] for uid in action['sources'] if uid in board]
    return json.loads(json.dumps(result,sort_keys=True))


def action_features(cards,view):
    shared=state_features(cards,view);board=_board(view);rows=[];cache={}
    def features(cid,b=None):
        key=(cid,b.get('uid') if b else None)
        if key not in cache:cache[key]=card_features(cards,cid,b)
        return cache[key]
    for action in view['legal_actions']:
        kind=np.zeros(32);kind[_bucket(action['kind'],32)]=1
        cid,b=_action_card(cards,view,action,board);target=board.get(action.get('target'))
        tail=[_number(action.get(k))/10 for k in ['amount','drops','effect','mode']]
        tail.extend([float(bool(action.get(k))) for k in ['skip','accept','alternative','exerted']])
        tail.extend([len(action.get('sources',[]))/2,len(action.get('indices',[]))/7,
                     float('location' in action),float('location' in action and action['location'] is None)])
        rows.append(np.concatenate([shared,kind,features(cid,b),
                    features(target['card'],target) if target else np.zeros(CARD_DIM),tail]))
    return np.asarray(rows,dtype=np.float64).reshape((-1,ACTION_DIM))


def rng_state(rng):
    return json.loads(json.dumps(rng.getstate()))


def restore_rng(value):
    def tuples(v):return tuple(tuples(x) for x in v) if isinstance(v,list) else v
    rng=random.Random();rng.setstate(tuples(value));return rng


# Version 1 remains unchanged above. In particular old checkpoint weights see
# exactly the same first 124 action features and first 40 state features.
STATE_DIM_V2=128
ACTION_DIM_V2=512
ACTION_SHARED_INDICES_V2=tuple(range(STATE_DIM))+tuple(range(ACTION_DIM,212))
ACTION_CHOICE_INDICES_V2=tuple(range(STATE_DIM,ACTION_DIM))+tuple(range(212,ACTION_DIM_V2))
FEATURE_SCHEMA_V2={
    'version':2,'state_dim':STATE_DIM_V2,'action_dim':ACTION_DIM_V2,
    'action_blocks':{'legacy':[0,124],'additional_shared_state':[124,212],
        'acting_card':[212,276],'source':[276,340],'target':[340,404],
        'location':[404,436],'action_structure':[436,484],'public_context':[484,512]},
    'state_blocks':{'legacy':[0,40],'own_hand':[40,64],'own_board':[64,80],
        'opposing_board':[80,96],'own_discard':[96,104],'opposing_discard':[104,112],
        'decision_context':[112,128]},
    'interpretation':'Public facts and symmetric stable embeddings; no feature supplies an action preference or reward.',
}
_V2_STATIC_CACHE=OrderedDict()
_V2_PRIVATE={'context','event_context','remaining','random_seed','seed','shuffle_counter',
             'initial_physical','hidden_state','initial_counts','card_instance','source_instance',
             'event_instance','under_instances','exact_instance','exact_instances',
             'limit_key','limit_identity','ontology_effect','grant_id'}
_V2_CARD_FIELDS={'type','colors','classifications','keywords','names','effects','statics'}


def clear_feature_cache_v2():
    """Call after replacing/mutating public card definitions in a fixture.

    Pilot catalog definitions are immutable. Cache entries retain only bounded
    public card dictionaries, never a game State or a private observation.
    """
    _V2_STATIC_CACHE.clear()
    _atom_json_v2.cache_clear()
    _token_hash_v2.cache_clear()
    _token_vector_v2.cache_clear()


class _PublicBoardV2(dict):
    """One-view memo tables; no state/observation survives a decision."""
    def __init__(self,view):
        super().__init__(_board(view))
        self.clean_cache={};self.token_cache={};self.key_cache={}


@lru_cache(maxsize=8192,typed=True)
def _atom_json_v2(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True)


@lru_cache(maxsize=65536)
def _token_hash_v2(token,size,namespace):
    digest=hashlib.blake2b((namespace+'\0'+token).encode(),digest_size=16).digest()
    first=int.from_bytes(digest[:4],'big')%size
    second=(first+1+int.from_bytes(digest[4:8],'big')%(size-1))%size
    return first,second,1 if digest[8]&1 else -1,1 if digest[9]&1 else -1


def _clean_v2(value,cache=None):
    cached=cache.get(id(value)) if cache is not None and isinstance(value,(dict,list,tuple)) else None
    if cached and cached[0] is value:return cached[1]
    if isinstance(value,dict):
        result={key:_clean_v2(child,cache) for key,child in value.items() if key not in _V2_PRIVATE
                and not str(key).endswith(('_instance','_instances'))}
    elif isinstance(value,(list,tuple)):result=[_clean_v2(child,cache) for child in value]
    else:return value
    if cache is not None:cache[id(value)]=(value,result)
    return result


def _tokens_v2(value,prefix='',cache=None):
    if value is None or isinstance(value,(str,int,float,bool)):
        return [prefix+'='+_atom_json_v2(value)]
    key=(id(value),prefix)
    cached=cache.get(key) if cache is not None and isinstance(value,(dict,list,tuple)) else None
    if cached and cached[0] is value:return cached[1]
    if cache is not None and prefix and isinstance(value,(dict,list,tuple)):
        # Flatten public subtrees once with relative paths. Source/target and
        # state/context roles then add their prefix without walking all effect
        # dictionaries again. Prefix-specific results are reused as well.
        result=[prefix+token for token in _tokens_v2(value,cache=cache)]
        cache[(id(value),prefix)]=(value,result)
        return result
    if isinstance(value,dict):
        result=[]
        for key,child in sorted(value.items()):
            if key in _V2_PRIVATE or str(key).endswith(('_instance','_instances')):
                continue
            result.extend(_tokens_v2(child,prefix+'/'+str(key),cache))
    elif isinstance(value,(list,tuple)):
        result=[token for i,child in enumerate(value) for token in _tokens_v2(child,prefix+'/'+str(i),cache)]
    else:return []
    if cache is not None:cache[(id(value),prefix)]=(value,result)
    return result


def _hash_tokens_v2(tokens,size,namespace):
    return _token_vector_v2(tuple(tokens),size,namespace)


@lru_cache(maxsize=4096)
def _token_vector_v2(tokens,size,namespace):
    if not tokens:return np.zeros(size,dtype=np.float64)
    # Every addend is an integer sign, so vectorized accumulation preserves
    # the exact former float64 sums before the same scalar normalization.
    entries=np.asarray([_token_hash_v2(str(token),size,namespace) for token in tokens],dtype=np.int64)
    result=np.bincount(entries[:,:2].reshape(-1),weights=entries[:,2:].reshape(-1),minlength=size)
    result=result/max(1.,math.sqrt(2*len(tokens)))
    result.flags.writeable=False
    return result


def _fingerprint_v2(value,size,namespace):
    text=json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    raw=hashlib.shake_256((namespace+'\0'+text).encode()).digest(2*size)
    return np.frombuffer(raw,dtype='>u2').astype(np.float64)/32767.5-1.


def _static_card_v2(cards,cid):
    if cid not in cards:
        return np.zeros(64)
    card=cards[cid];key=id(card);cached=_V2_STATIC_CACHE.get(key)
    if cached and cached[0] is card and cached[1]==cid:
        _V2_STATIC_CACHE.move_to_end(key)
        return cached[2]
    result=np.zeros(64)
    result[:9]=[_number(card.get(key))/scale for key,scale in
                [('cost',10),('strength',10),('willpower',10),('lore',5)]]+[
                float(bool(card.get('inkable')))] + [float(card.get('type')==kind) for kind in ['Character','Item','Location','Action']]
    result[16:28]=_fingerprint_v2(str(cid),12,'card-identity')
    tags={'classifications':sorted(card.get('classifications',[])),
          'colors':sorted(card.get('colors',[])),'keywords':card.get('keywords',{})}
    result[28:40]=_hash_tokens_v2(_tokens_v2(tags),12,'card-tags')
    result[40:64]=_hash_tokens_v2(_tokens_v2({key:card.get(key) for key in _V2_CARD_FIELDS}),24,'card-semantics')
    _V2_STATIC_CACHE[key]=(card,cid,result)
    if len(_V2_STATIC_CACHE)>2048:_V2_STATIC_CACHE.popitem(last=False)
    return result


def _permanent_key_v2(permanent,board):
    if not permanent:return None
    cache=getattr(board,'key_cache',None)
    key=id(permanent)
    if cache is not None and key in cache:return cache[key]
    result={key:permanent[key] for key in ['card','ready','dry','damage','modifiers','granted',
        'no_quest','no_challenge','boosted','played_shift','played_with_drop','classifications',
        'current_stats','current_keywords','effects'] if key in permanent}
    location=board.get(permanent.get('location'))
    result['location_card']=location.get('card') if location else None
    result['location_state']={key:location.get(key) for key in ['ready','damage','current_stats']} if location else None
    result['under']=[{'faceup':bool(entry.get('faceup')),
        'card':entry.get('card') if entry.get('faceup') else None} for entry in permanent.get('under',[])]
    result=_clean_v2(result,getattr(board,'clean_cache',None))
    if cache is not None:cache[key]=result
    return result


def _card_v2(cards,cid,permanent=None):
    result=_static_card_v2(cards,cid).copy()
    if not permanent or cid not in cards:return result
    result[1:4]=[_number(_stat(cards,permanent,key))/scale for key,scale in
                 [('strength',10),('willpower',10),('lore',5)]]
    result[9:16]=[float(bool(permanent.get('ready'))),float(bool(permanent.get('dry'))),
        _number(permanent.get('damage'))/10,len(permanent.get('under',[]))/10,
        float(permanent.get('location') is not None),float(bool(permanent.get('played_shift'))),
        float(bool(permanent.get('boosted')))]
    tags={'classifications':sorted(permanent.get('classifications',cards[cid].get('classifications',[]))),
          'colors':sorted(cards[cid].get('colors',[])),
          'keywords':permanent.get('current_keywords',cards[cid].get('keywords',{}))}
    result[28:40]=_hash_tokens_v2(_tokens_v2(tags),12,'card-tags')
    return result


def _decision_context_v2(view,board):
    obs=view['observation'];selection=obs.get('selection') or {}
    # Only documented public fields are read. A malformed caller supplying an
    # opponent hand/deck/inkwell or private VM context cannot inject its faces.
    result={'selection':{key:selection[key] for key in ['kind','player','owner','count','amount',
        'maximum','minimum','required','visible_cards','filter','number','limit','total','damage',
        'move','destination','zone','zone_owner','names','remaining_count'] if key in selection},
        'pending':[{'card':row.get('card'),'effect':row.get('effect')} for row in obs.get('pending',[])],
        'bag':[{'card':row.get('card'),'effect':row.get('effect')} for row in obs.get('bag',[])]}
    if selection.get('source') in board:
        result['source']=_permanent_key_v2(board[selection['source']],board)
    context=obs.get('decision_context') or view.get('decision_context') or {}
    result['public_effect']={key:context[key] for key in ['source_card','operation','program','branches','zone_owner','zone'] if key in context}
    return result


def _zone_tokens_v2(cards,entries,role):
    result=[]
    for cid in entries:
        if cid not in cards:continue
        result.append(role+'/card='+str(cid))
        card=cards[cid]
        result.extend(_tokens_v2({key:card.get(key) for key in ['type','cost','inkable','colors','classifications','keywords']},role))
    return result


def state_features_v2(cards,view):
    """128 strategy-neutral public facts; the first 40 exactly match V1."""
    return _state_features_v2(cards,view,_PublicBoardV2(view))


def _state_features_v2(cards,view,board,legacy=None):
    obs=view['observation'];seat=view['seat'];own=obs['players'][seat];other=obs['players'][1-seat]
    cache=board.token_cache
    return np.concatenate([state_features(cards,view) if legacy is None else legacy,
        _hash_tokens_v2(_zone_tokens_v2(cards,own.get('hand') or [],'hand'),24,'own-hand'),
        _hash_tokens_v2([t for b in own['board'] for t in _tokens_v2(_permanent_key_v2(b,board),cache=cache)],16,'own-board'),
        _hash_tokens_v2([t for b in other['board'] for t in _tokens_v2(_permanent_key_v2(b,board),cache=cache)],16,'opposing-board'),
        _hash_tokens_v2(_zone_tokens_v2(cards,own.get('discard') or [],'discard'),8,'own-discard'),
        _hash_tokens_v2(_zone_tokens_v2(cards,other.get('discard') or [],'discard'),8,'opposing-discard'),
        _hash_tokens_v2(_tokens_v2(_decision_context_v2(view,board),cache=cache),16,'decision-context')])


def _choice_v2(cards,view,action,board):
    obs=view['observation'];seat=view['seat'];own=obs['players'][seat]
    selection=obs.get('selection') or {};context=obs.get('decision_context') or view.get('decision_context') or {}
    cid,permanent=_action_card(cards,view,action,board)
    chosen=[];program=None
    if action['kind'] in {'resolve','resolve_action'}:
        queue=obs.get('pending',[]) if action['kind']=='resolve_action' else obs.get('bag',[])
        index=0 if action['kind']=='resolve_action' else action.get('index',0)
        if type(index) is int and 0<=index<len(queue):
            row=queue[index];cid=row.get('card',cid);permanent=board.get(row.get('source'));program=row.get('effect')
    if type(action.get('effect')) is int and action.get('source') in board:
        source=board[action['source']];effects=source.get('effects',cards[source['card']].get('effects',[]))
        if 0<=action['effect']<len(effects):program=effects[action['effect']]
    branches=context.get('branches') or (context.get('operation') or {}).get('branches')
    if isinstance(branches,list) and type(action.get('index')) is int and 0<=action['index']<len(branches):
        if action['kind'] in {'vm_branch','vm_choice_mode','vm_mode','vm_choose_mode'}:
            program=branches[action['index']]
    if action.get('indices') is not None:
        hand=own.get('hand') or []
        chosen=[hand[i] for i in action['indices'] if type(i) is int and 0<=i<len(hand)]
        if chosen:cid=sorted(chosen)[0];permanent=None
    index=action.get('index')
    if type(index) is int and cid is None:
        visible=selection.get('visible_cards')
        if isinstance(visible,list) and 0<=index<len(visible):
            entry=visible[index];cid=entry.get('card') if isinstance(entry,dict) and entry.get('faceup',True) else entry if isinstance(entry,str) else None
        elif action['kind'].startswith('vm_'):
            zone=selection.get('zone') or context.get('zone')
            player=selection.get('zone_owner',context.get('zone_owner',seat))
            if player in (0,1) and zone in {'hand','discard'} and (zone!='hand' or player==seat):
                entries=obs['players'][player].get(zone) or []
                if 0<=index<len(entries):cid=entries[index]
    source=board.get(action.get('source')) or board.get(selection.get('source'))
    if source is None and context.get('source_card') in cards and cid is None:cid=context['source_card']
    target=board.get(action.get('target'))
    location=board.get(action.get('location'))
    if location is None and target and cards[target['card']].get('type')=='Location':location=target
    if location is None and permanent:location=board.get(permanent.get('location'))
    clean_cache=getattr(board,'clean_cache',None)
    semantic={key:_clean_v2(value,clean_cache) for key,value in action.items() if key not in
        {'source','sources','target','targets','location','index','indices','source_under','singers'}|_V2_PRIVATE
        and not str(key).endswith(('_instance','_instances'))}
    for key in ['source','target','location','source_under']:
        if key in action:semantic[key]=_permanent_key_v2(board.get(action[key]),board)
    for key in ['sources','targets','singers']:
        if key in action:semantic[key]=[_permanent_key_v2(board.get(uid),board) for uid in action[key]]
    if 'index' in action:
        semantic['index_card']=cid
        if cid is None or action['kind'] in {'vm_branch','vm_mode','vm_choose_mode','vm_zone_under_position'}:
            semantic['choice_index']=index
    if 'indices' in action:semantic['selected_cards']=sorted(chosen)
    semantic['acting_card']=cid
    program=_clean_v2(program,clean_cache)
    semantic['selected_program']=program
    return cid,permanent,source,target,location,semantic,program


def action_features_v2(cards,view):
    """512 features with an exact V1 action prefix and no supplied preferences.

    Shared indices are noncontiguous: use ACTION_SHARED_INDICES_V2 and
    ACTION_CHOICE_INDICES_V2 rather than assuming a 128-column state prefix.
    """
    legacy=action_features(cards,view);board=_PublicBoardV2(view)
    shared=_state_features_v2(cards,view,board,legacy[0,:STATE_DIM] if len(legacy) else None);rows=[];cache={}
    owners={b['uid']:owner for owner,p in enumerate(view['observation']['players']) for b in p['board']}
    def descriptor(cid,b=None):
        key=(cid,b.get('uid') if b else None)
        if key not in cache:cache[key]=_card_v2(cards,cid,b)
        return cache[key]
    for i,action in enumerate(view['legal_actions']):
        cid,permanent,source,target,location,semantic,program=_choice_v2(cards,view,action,board)
        numeric=[_number(action.get(key))/20 for key in ['amount','drops','effect','mode']]
        numeric.extend([float(bool(action.get(key))) for key in ['skip','accept','alternative','exerted','decline','decline_play','move']])
        numeric.extend([len(action.get('sources',[]))/8,len(action.get('targets',[]))/8,len(action.get('indices',[]))/8,
                        float('index' in action),_number(semantic.get('choice_index'))/20])
        structure=np.concatenate([np.asarray(numeric),_hash_tokens_v2(_tokens_v2(semantic,cache=board.token_cache),16,'action-fields'),
                                   _fingerprint_v2(semantic,16,'action-identity')])
        relations=[float(source is not None and target is not None and source['uid']==target['uid']),
                   float(source is not None and location is not None and source.get('location')==location['uid']),
                   float(target is not None and location is not None and target.get('location')==location['uid']),
                   float('location' in action and action['location'] is None)]
        for b in [source,target,location,permanent]:
            relations.extend([float(b is not None and owners.get(b['uid'])==view['seat']),
                              float(b is not None and owners.get(b['uid'])!=view['seat'])])
        contextual={'selected_program':program,'acting_state':_permanent_key_v2(permanent,board),
                    'source_state':_permanent_key_v2(source,board),'target_state':_permanent_key_v2(target,board),
                    'location_state':_permanent_key_v2(location,board),
                    'location_semantics':{key:cards[location['card']].get(key) for key in _V2_CARD_FIELDS} if location else None}
        context=np.concatenate([np.asarray(relations),_hash_tokens_v2(_tokens_v2(contextual,cache=board.token_cache),16,'role-context')])
        loc=descriptor(location['card'],location) if location else np.zeros(64)
        location_features=np.concatenate([loc[:16],loc[16:24],loc[40:48]])
        rows.append(np.concatenate([legacy[i],shared[40:],descriptor(cid,permanent),
            descriptor(source['card'],source) if source else np.zeros(64),
            descriptor(target['card'],target) if target else np.zeros(64),location_features,structure,context]))
    result=np.asarray(rows,dtype=np.float64).reshape((-1,ACTION_DIM_V2))
    if not np.isfinite(result).all():raise ValueError('Nonfinite public V2 features.')
    return result


def action_signature_v2(cards,view,index):
    """Reusable public choice meaning, with no UIDs or mutable board state."""
    action=view['legal_actions'][index];board=_board(view)
    cid,permanent,source,target,location,semantic,program=_choice_v2(cards,view,action,board)
    result={key:value for key,value in action.items() if key not in
            {'source','sources','target','targets','location','index','indices','source_under','singers'}}
    if cid is not None:result['acting_card']=str(cid)
    for field in ['source','target','location','source_under']:
        if field in action:
            result[field+'_card']=board[action[field]]['card'] if action[field] in board else None
    for field in ['sources','targets','singers']:
        if field in action:result[field+'_cards']=[board[uid]['card'] for uid in action[field] if uid in board]
    if 'choice_index' in semantic:result['choice_index']=semantic['choice_index']
    if 'selected_cards' in semantic:result['selected_cards']=semantic['selected_cards']
    if program is not None:result['selected_program']=_clean_v2(program)
    return json.loads(json.dumps(_clean_v2(result),sort_keys=True,ensure_ascii=False))


def feature_collision_audit(cards,episodes,version='legacy',max_examples=8):
    """Read-only training diagnostic, including irreducible public symmetries.

    Raw distinct actions may legitimately refer to identical physical copies.
    Different V2 semantic keys sharing a row are reported separately as actual
    representation collisions. The audit supplies no preference or reward.
    """
    if version not in {'legacy','v2'}:raise ValueError('Unknown feature version.')
    function=action_features if version=='legacy' else action_features_v2
    total=Counter();kinds=defaultdict(Counter);examples=[];seen=set()
    for episode in episodes:
        if episode.get('split','training')!='training':raise ValueError('Feature diagnosis cannot read held-out episodes.')
        fingerprint=hashlib.sha256(json.dumps(episode,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        if fingerprint in seen:continue
        seen.add(fingerprint);total['episodes']+=1
        for step in episode.get('steps',[]):
            view=step['view'];actions=view['legal_actions']
            if len(actions)<2:continue
            features=function(cards,view);groups=defaultdict(list);board=_board(view)
            semantic=[json.dumps(_choice_v2(cards,view,a,board)[5],sort_keys=True,separators=(',',':'),ensure_ascii=False) for a in actions]
            signatures=[json.dumps(action_signature(cards,view,i),sort_keys=True) for i in range(len(actions))]
            for index,row in enumerate(features):groups[row.tobytes()].append(index)
            total['choice_views']+=1;total['actions']+=len(actions)
            for indices in groups.values():
                raw=len({json.dumps(actions[i],sort_keys=True) for i in indices})>1
                distinct=len({semantic[i] for i in indices})>1
                legacy_distinct=len({signatures[i] for i in indices})>1
                if raw:total['raw_collision_groups']+=1;total['raw_aliased_actions']+=len(indices)
                if distinct:total['semantic_collision_groups']+=1;total['semantic_aliased_actions']+=len(indices)
                if legacy_distinct:total['different_legacy_signature_groups']+=1
                for i in indices:
                    kind=kinds[actions[i]['kind']];kind['actions']+=1
                    if raw:kind['raw_aliased_actions']+=1
                    if distinct:kind['semantic_aliased_actions']+=1
                if distinct and len(examples)<max_examples:
                    examples.append({'actions':[actions[i] for i in indices[:3]],
                                     'semantic_keys':[json.loads(semantic[i]) for i in indices[:3]]})
    metrics=['episodes','choice_views','actions','raw_collision_groups','raw_aliased_actions',
             'semantic_collision_groups','semantic_aliased_actions','different_legacy_signature_groups']
    return {'version':version,'totals':{key:total[key] for key in metrics},'by_action_kind':dict(kinds),'semantic_collision_examples':examples,
            'scope':'Own training views only; raw aliases include genuinely equivalent visible copies; hashing is not a proof of state sufficiency.'}


# Short alias retained for diagnostic callers using the initially proposed API.
collision_audit=feature_collision_audit
