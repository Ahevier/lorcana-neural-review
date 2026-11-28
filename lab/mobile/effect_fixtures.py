"""Local-only presentation fixtures using the pinned compiled card instructions.

These are explicit game-state fixtures, not constructed decks or strategy tests.
Run directly to inspect prompts on localhost:8767. Production Handler is unchanged.
"""
from copy import deepcopy
from urllib.parse import parse_qs, urlsplit

from server import App, Table, Handler, ThreadingHTTPServer


CASES = {'zone': 'zone_card', 'modes': 'branch', 'payment': 'pay',
         'look': 'look', 'optional': 'optional', 'discard': 'discard',
         'reveal': 'reveal_look', 'names': 'reveal_name', 'inkwell': 'reveal_inkwell',
         'target': 'damage'}


def nested_operations(value):
    if isinstance(value, dict):
        if 'op' in value:
            yield value
        for child in value.values():
            yield from nested_operations(child)
    elif isinstance(value, list):
        for child in value:
            yield from nested_operations(child)


def prompt_table(app, case='zone'):
    e=app.engine
    candidates=[]
    for cid, card in e.cards.items():
        for effect in card.get('effects', []):
            for operation in nested_operations(effect.get('operations', [])):
                if operation.get('op')==CASES[case]:
                    if operation.get('side', 'own')!='own':
                        continue
                    if case=='zone' and not (operation['zone']=='discard' and operation['destination']=='top' and operation['filter'].get('type')=='Character'):
                        continue
                    candidates.append((cid, card, effect, operation))
    if not candidates:
        raise ValueError('No pinned card instruction for fixture '+case)
    cid,card,effect,operation=candidates[0]
    t=Table(e,app.images,['Amber','Amethyst'],seed=321)
    is_action=card['type']=='Action'
    own_hand=([cid] if is_action else [])+['card:12','card:52','card:12','card:52']+['card:12','card:52']*5
    own_board=([cid] if not is_action else [])+[{'card':'card:12','damage':1,'dry':True}]
    t.state=e.scenario(hands=[own_hand,[]],boards=[own_board,[{'card':'card:52','damage':2,'dry':True,'ready':False}]],
                       decks=[['card:12','card:52']*8,['card:12','card:52']*8])
    p=t.state.players[0]
    if is_action:
        t.state.resolving_card=(0,p.hand.pop(0))
    # Move existing physical fixture cards between zones. Inventory is preserved.
    p.inkwell.extend(p.hand[-10:]);del p.hand[-10:];p.ready_ink=10;p.ink_drops=2
    p.discard.extend(p.hand[-2:]);del p.hand[-2:]
    context={'success':True,'event':{'source_card':cid,'source_type':card['type']}}
    source=None if is_action else t.state.players[0].board[0].uid
    e._run_program(t.state,[deepcopy(operation)],0,source,context)
    e.assert_invariants(t.state)
    t.opening=False
    return t


def legacy_snapshot(t):
    snap=t.snapshot();snap.pop('presentation_version',None)
    fields={'id','label','kind','verb','family','source_ref','source','target','to_target',
            'index','zone','has_extra_costs','amount','drops','exerted','accept','skip',
            'no_target','alternative','indices','bottom'}
    for i, view in enumerate(snap['actions']):
        snap['actions'][i]={key:value for key,value in view.items() if key in fields}
        if view['kind'].startswith('vm_'):
            snap['actions'][i]['label']=view['kind'].removeprefix('vm_').replace('_',' ').capitalize()+(' · option '+str(view['index']+1) if view['index'] is not None else '')
    return snap


if __name__=='__main__':
    app=App();app.fixture_case='zone'
    original=app.create
    def create(payload):
        gid,_=original({**payload,'deck':''})
        table=prompt_table(app,app.fixture_case)
        # Reproduce the metadata supplied by already-running version-one servers.
        table.snapshot=lambda t=table: legacy_snapshot_call(t)
        app.games[gid]=table
        return gid,table
    original_snapshot=Table.snapshot
    def legacy_snapshot_call(table):
        # Temporarily use the real class method for this isolated fixture only.
        saved=table.snapshot
        table.snapshot=lambda:original_snapshot(table)
        try:
            return legacy_snapshot(table)
        finally:
            table.snapshot=saved
    app.create=create
    class FixtureHandler(Handler):
        def do_GET(self):
            case=parse_qs(urlsplit(self.path).query).get('fixture',[None])[0]
            if case in CASES:
                app.fixture_case=case;app.games.clear()
            super().do_GET()
    httpd=ThreadingHTTPServer(('127.0.0.1',8767),FixtureHandler);httpd.app=app
    print('Local legacy-prompt fixtures ready on localhost:8767',flush=True)
    httpd.serve_forever()
