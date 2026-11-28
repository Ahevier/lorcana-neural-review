"""Printing identity from the pinned official gallery, never spelling guesses."""
from collections import defaultdict
from copy import deepcopy
import hashlib
import re

# The fields lab.normalize reads from a card's current printing (rule 1.1.5), not its identity. (Its
# clarifications are the newest any printing carries, set from all the group's printings below.)
PRINTED_FIELDS=('card_type','colors','ink_cost','inkable','lore','current_source_id','source_text',
                'errata','effects')


def canonical_card_id(catalog,identifier):
    value=str(identifier)
    if value.isdecimal():
        value='card:'+value
    return catalog.get('printing_aliases',{}).get('ids',{}).get(value,value)


def reference_aliases(catalog):
    """Evaluation may accept a printing label or ID; return canonical IDs."""
    names={cid:cid for cid in catalog['definitions']}
    names.update({card['label']:cid for cid,card in catalog['definitions'].items()})
    names.update({card['id']:card['id'] for card in catalog['excluded']})
    names.update({card['name']:card['id'] for card in catalog['excluded']})
    aliases=catalog.get('printing_aliases',{})
    names.update(aliases.get('ids',{}))
    names.update(aliases.get('labels',{}))
    names.update({identifier[5:]:canonical for identifier,canonical in list(names.items())
                  if identifier.startswith('card:')})
    conflicts=catalog.get('legality_conflicts',{})
    conflict_ids={names[name] for name in conflicts if name in names}
    return {name:cid for name,cid in names.items() if name not in conflicts and cid not in conflict_ids}


def canonicalize_official_cards(cards,by_id,official,source):
    """Coalesce eligible entries only when official deck_building_id agrees.

    Each normalized entry's entire printing set must agree with the official
    identity. Missing/conflicting evidence raises an error rather than falling
    back to capitalization, baseId links, text similarity, or support status.
    """
    digest=hashlib.sha256(official).hexdigest()
    if digest!=source['source_uncompressed_sha256']:
        raise ValueError('Official card identity evidence checksum mismatch.')
    records={}
    for match in re.finditer(rb'culture_invariant_id:(\d+),deck_building_id:"([0-9a-f]{40})"',official):
        source_id=int(match[1]);identity=match[2].decode()
        if source_id in records and records[source_id]['deck_building_id']!=identity:
            raise ValueError('Official printing has conflicting deck-building identities.')
        records[source_id]={'deck_building_id':identity,'official_identity_record':match[0].decode()}
    grouped=defaultdict(list)
    for card in cards:
        ids=card['source_ids']
        if any(source_id not in records for source_id in ids):
            raise ValueError('Eligible printing lacks official identity evidence: '+card['id'])
        identities={records[source_id]['deck_building_id'] for source_id in ids}
        if len(identities)!=1:
            raise ValueError('Same-name printing group has conflicting official identities: '+card['id'])
        grouped[next(iter(identities))].append(card)
    canonical=[];aliases={'ids':{},'labels':{}};duplicates=[]
    for identity,group in sorted(grouped.items()):
        chosen=min(group,key=lambda node:(bool(by_id[int(node['id'][5:])].get('baseId')),int(node['id'][5:])))
        node=deepcopy(chosen)
        # Rule 1.1.5: the card is played by its newest printing (lab.current_printing), which may be
        # another member's (card 2417, "Can't Hold it Back Anymore"): that member gives the text and
        # printed characteristics, the chosen member the identity (id, label, names).
        current=max(group,key=lambda member:max(member['source_ids']))
        if current is not chosen:
            node.update({key:deepcopy(current[key]) for key in PRINTED_FIELDS if key in current})
            for index,effect in enumerate(node.get('effects',[])):
                effect['id']=f"effect:{node['id'][5:]}:{index}"
        node['source_ids']=sorted({source_id for member in group for source_id in member['source_ids']})
        # Rule 1.1.4: the clarifications are the newest ones any printing of the card carries
        # (lab.current_clarifications), whichever member holds that printing.
        clarified=[source_id for source_id in node['source_ids'] if by_id[source_id].get('clarifications')]
        node['clarifications']=deepcopy(by_id[max(clarified)]['clarifications']) if clarified else []
        node['deck_building_id']=identity
        printings=[{'id':'card:'+str(source_id),'label':by_id[source_id]['fullName'],
                    'printed_name':by_id[source_id]['name'],'source_id':source_id,
                    'source_identifier':by_id[source_id]['fullIdentifier'],**records[source_id]}
                   for source_id in node['source_ids']]
        node['printing_aliases']=printings
        node['printed_name_aliases']=sorted({printing['printed_name'] for printing in printings}
                                           -{by_id[int(node['id'][5:])]['name']})
        for printing in printings:
            aliases['ids'][printing['id']]=node['id']
            old=aliases['labels'].setdefault(printing['label'],node['id'])
            if old!=node['id']:
                raise ValueError('Printing label resolves to multiple official identities.')
        if len(group)>1:
            duplicates.append({'deck_building_id':identity,'canonical_id':node['id'],'canonical_label':node['name'],
                'merged_eligible_ids':sorted(member['id'] for member in group),
                'merged_eligible_labels':sorted(member['name'] for member in group),
                'printing_aliases':deepcopy(printings)})
        canonical.append(node)
    canonical.sort(key=lambda node:node['name'])
    evidence={'source_url':source['source_url'],'source_path':source['source_path'],
              'source_uncompressed_sha256':digest,'identity_field':'deck_building_id',
              'eligible_printed_name_entries_before':len(cards),'eligible_deck_building_identities':len(canonical),
              'collapsed_printed_name_entries':len(cards)-len(canonical),'merged_identity_groups':duplicates,
              'policy':'Every eligible entry is retained under its verified official identity before ability compilation.'}
    return canonical,aliases,evidence
