#!/usr/bin/env python3
"""Mobile playtest adapter. The rules engine and generated catalog are read-only."""
from __future__ import annotations
import argparse
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
import json
from pathlib import Path
import random
import re
import secrets
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent
sys.path.insert(0, str(LAB))
from engine import Engine
from rules_catalog import load_catalog
from search import choose_action, random_deck
from presentation import action_view, interaction_view

COLORS = ['Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel']


def actor(state):
    if state.selection:
        return state.selection['player']
    if state.pending:
        return state.pending[0]['controller']
    if state.bag:
        return state.bag_owner if state.bag_owner is not None else state.active
    return state.active


def title(kind):
    return kind.removeprefix('vm_').replace('_', ' ').capitalize()


class Table:
    def __init__(self, engine, images, colors, deck_text='', seed=None):
        self.engine, self.images = engine, images
        self.lock = threading.Lock()
        self.seed = secrets.randbelow(2**30) if seed is None else seed
        self.rng = random.Random(self.seed)
        self.decks = [self.parse_deck(deck_text) if deck_text.strip() else random_deck(engine.cards, colors, self.rng),
                      random_deck(engine.cards, self.rng.sample(COLORS, 2), self.rng)]
        self.state = engine.new_game(self.decks, self.seed)
        self.opening = True
        self.revision = 0
        self.log = []
        self.undo = []
        self.actions = []
        self.labels = []
        self.error = None
        self.steps = 0
        self.touched = time.time()

    def parse_deck(self, text):
        names = {c['label'].casefold(): cid for cid, c in self.engine.cards.items()}
        result = []
        for row in text.strip().splitlines():
            row = row.strip()
            if not row:
                continue
            m = re.fullmatch(r'(\d+)\s*[xX]?\s+(.+)', row)
            if not m or not 1 <= int(m[1]) <= 4:
                raise ValueError('Use one card per line, for example: 4 Card Name - Version.')
            name = m[2].replace(' – ', ' - ').replace(' — ', ' - ').casefold()
            if name not in names:
                raise ValueError(f'Not in this executable Core snapshot: {m[2]}')
            result.extend([names[name]] * int(m[1]))
        errors = self.engine.validate_deck(result)
        if errors:
            raise ValueError('; '.join(errors))
        return result

    def label(self, action, seat):
        s, e = self.state, self.engine
        k = action['kind']
        obs = e.observation(s, seat)
        board = {b['uid']: b for p in obs['players'] for b in p['board']}
        name = lambda cid: e.cards.get(str(cid), {}).get('label', 'Card')
        ref = lambda uid: name(board[uid]['card']) if uid in board else 'character'
        source = ref(action['source']) if 'source' in action else ''
        target = ref(action['target']) if action.get('target') in board else ''
        q = obs.get('selection') or {}
        index = action.get('index')
        selected = None
        if isinstance(index, int):
            if k in {'ink','play','sing','shift','begin_singing'}:
                zone = obs['players'][seat]['discard' if action.get('zone') == 'discard' else 'hand'] or []
            elif k == 'vm_recover':
                zone = obs['players'][q.get('zone_owner', seat)]['discard']
            elif q.get('visible_cards'):
                zone = q['visible_cards']
            elif (q.get('zone') or q.get('operation',{}).get('zone')) in {'hand','discard'}:
                zone_name=q.get('zone') or q['operation']['zone']
                zone = obs['players'][q.get('zone_owner',q.get('player',seat))][zone_name] or []
            else:
                zone = []
            if 0 <= index < len(zone) and isinstance(zone[index], str):
                selected = name(zone[index])
        if k == 'end':
            return 'End turn'
        if k == 'ink':
            text = 'Ink ' + (selected or 'card')
        elif k in {'play','shift','sing','begin_singing'}:
            text = {'play':'Play ', 'shift':'Shift ', 'sing':'Sing ', 'begin_singing':'Sing Together: '}[k] + (selected or 'card')
            if source:
                text += (' with ' if k == 'sing' else ' onto ') + source
        elif k == 'quest':
            return 'Quest with ' + source
        elif k == 'challenge':
            return source + ' challenges ' + target
        elif k == 'activate':
            _, b = e.find(s, action['source'])
            ability = e.abilities(s,b)[action['effect']]
            text = 'Use ' + source
            if ability.get('source_text'):
                text += ' · ' + ability['source_text'].split('\n')[0][:100]
        elif k == 'discard_choice':
            hand = obs['players'][seat]['hand'] or []
            return 'Discard ' + (', '.join(name(hand[i]) for i in action['indices']) or 'no cards')
        elif action.get('skip'):
            return 'Decline optional effect'
        elif action.get('no_target'):
            return 'Continue · no eligible target'
        elif k in {'resolve','resolve_action'}:
            entry = s.bag[action['index']] if k == 'resolve' else s.pending[0]
            text = 'Resolve ' + name(entry['card'])
            ability = entry['effect'].get('source_text','').split('\n')[0]
            if ability:
                text += ' · ' + ability[:85]
            if target:
                text += ' → ' + target
        elif 'accept' in action:
            text = ('Accept' if action['accept'] else 'Decline') + (' · pay ink' if 'pay' in k else '')
        elif 'bottom' in action:
            return 'Put on the bottom' if action['bottom'] else 'Keep on the top'
        else:
            text = {'resolve':'Resolve ability','resolve_action':'Resolve card', 'choose_singer':'Choose singer',
                    'finish_singing':'Finish singing','vm_look_take':'Take card','vm_look_order':'Order card',
                    'vm_look_finish':'Continue','vm_play_free':'Play for free','vm_heal_amount':'Remove damage',
                    'vm_branch':'Choose mode','vm_target':'Choose target'}.get(k, title(k))
            if selected:
                text += ' · ' + selected
            elif source:
                text += ' · ' + source
            elif isinstance(index, int):
                text += ' · option ' + str(index + 1)
            if target:
                text += ' → ' + target
        if 'amount' in action:
            text += ' · ' + str(action['amount'])
        if action.get('to_target') in board:
            text += ' → ' + ref(action['to_target'])
        if action.get('exerted'):
            text += ' · enter exerted'
        if action.get('drops'):
            text += f" · spend {action['drops']} ink drops"
        extras = action.get('extra_costs', [])
        for cost in extras:
            if cost['kind'] == 'discard':
                hand = obs['players'][seat]['hand'] or []
                text += ' · discard ' + ', '.join(name(hand[i]) for i in cost['values'])
            else:
                text += ' · ' + cost['kind'] + ' ' + ', '.join(ref(uid) for uid in cost['values'])
        return text

    def checkpoint(self):
        self.undo.append((deepcopy(self.state), self.rng.getstate(), len(self.log), self.steps))
        self.undo = self.undo[-12:]

    def apply(self, action, seat):
        label = self.label(action, seat)
        before = [p.lore for p in self.state.players]
        next_state = self.engine.step(self.state, action)
        self.state = next_state
        self.steps += 1
        after = [p.lore for p in self.state.players]
        self.log.append({'who':'You' if seat == 0 else 'Practice bot','text':label,'lore':after,'turn':next_state.turn})
        self.revision += 1
        if before != after:
            self.log[-1]['delta'] = [a-b for a,b in zip(after,before)]

    def payment_view(self, action, obs):
        """Describe this legal play's cost using the engine's own cost functions.

        Opaque under-cards and unobserved deck cards never gain identifying cost
        information through this view. This is presentation, not a simulator.
        """
        s,e=self.state,self.engine
        k=action['kind'];q=obs.get('selection') or {};op=q.get('operation') or {}
        if k not in {'play','shift','shift_variant','play_rule','vm_playrule'} or not isinstance(action.get('index'),int):
            return None
        owner=q.get('play_owner',q.get('owner',s.active)) if k=='vm_playrule' else s.active
        zone=action.get('zone') or q.get('zone') or op.get('zone','hand');index=action['index']
        if zone in {'hand','discard'}:
            visible=obs['players'][owner].get(zone)
            cid=visible[index] if isinstance(visible,list) and index<len(visible) else None
        elif zone=='under':
            parent=next((b for p in obs['players'] for b in p['board'] if b['uid']==action.get('source_under')),None)
            cid=parent['under'][index]['card'] if parent and index<len(parent['under']) else None
        elif zone=='deck':
            visible=q.get('visible_cards')
            cid=visible[index-q.get('offset',0)] if isinstance(visible,list) and 0<=index-q.get('offset',0)<len(visible) else None
            if cid is None and q.get('kind')=='playrule_top' and index==0:
                cid=next((event.get('card') for event in reversed(obs.get('public_events',[])) if event.get('event')=='reveal' and event.get('player')==owner),None)
            if cid is None and index==0:
                cid=obs['players'][owner].get('public_deck_top')
        else:
            cid=None
        if cid not in e.cards:return None
        card=e.cards[cid];method=action.get('method') or {'play':'paid','shift':'shift','shift_variant':'shift_variant'}.get(k)
        free=k=='vm_playrule' and op.get('free',False)
        required=0
        if method=='paid':cost=e.play_cost(s,card)
        elif method=='shift':cost=0 if free else e.play_cost(s,card,True,action['source'])
        elif method=='shift_variant':
            mode=card['statics'][action['mode']]
            cost=0 if free else e.variant_shift_cost(s,card,mode,action.get('sources',[action['source']]))
            required=0 if free else mode.get('required_drops',0)
        elif method in {'free','sing','shift_bottom_cost'}:cost=0
        else:return None
        drops=0 if free or method in {'free','sing','shift_bottom_cost'} else action.get('drops',0)
        return {'ready_ink':max(0,cost-drops),'ink_drops':drops+required}

    def snapshot(self):
        e,s = self.engine,self.state
        obs = e.observation(s,0)
        turn_actor = actor(s)
        self.actions = e.legal_actions(s) if not self.opening and turn_actor == 0 and s.winner is None else []
        self.labels = [self.label(a,0) for a in self.actions]
        for p, actual in zip(obs['players'], s.players):
            for b, original in zip(p['board'], actual.board):
                b['strength'] = e.stat(original,'strength',s)
                b['willpower'] = e.stat(original,'willpower',s)
                b['lore'] = e.stat(original,'lore',s)
                b['keywords'] = e.keywords(s,original)
        # Card definitions are public. Include only cards referred to by the
        # public observation; never enumerate an opponent's hidden zones.
        visible = set()
        def scan(v):
            if isinstance(v,str) and v in e.cards:
                visible.add(v)
            elif isinstance(v,list):
                for child in v: scan(child)
            elif isinstance(v,dict):
                for child in v.values(): scan(child)
        scan(obs)
        views=[action_view(a,i,label,obs) for i,(a,label) in enumerate(zip(self.actions,self.labels))]
        for action,view in zip(self.actions,views):
            payment=self.payment_view(action,obs)
            if payment is not None:view['payment']=payment
        visible.update(v['choice_card'] for v in views if v['choice_card'] in e.cards)
        cards = {cid:{k:e.cards[cid].get(k) for k in ['label','type','cost','strength','willpower','lore','source_text','colors','inkable','classifications']} | {'image':self.images.get(cid)} for cid in visible}
        context = s.pending[0] if s.pending else next((r for r in s.bag if r['controller']==turn_actor),None)
        prompt = 'Choose cards to replace, then keep your opening hand.' if self.opening else 'Your move. Tap a card to see its legal actions.'
        if not self.opening and turn_actor != 0:
            prompt = 'Practice bot is choosing…'
        elif s.selection:
            prompt = 'Make a choice to finish resolving this effect.'
        elif s.pending or s.bag:
            prompt = 'Resolve the next card or triggered ability.'
        if context:
            prompt += ' ' + (context['effect'].get('source_text') or '')[:500]
        return {'presentation_version':2,'revision':self.revision,'observation':obs,'cards':cards,'actions':views,'interaction':interaction_view(s,self.actions,views,self.opening),
                'actor':turn_actor,'winner':s.winner,'opening':self.opening,'prompt':prompt,'log':self.log[-100:],
                'can_undo':bool(self.undo),'error':self.error,'counts':e.catalog['counts'],'catalog':e.catalog['catalog_sha256'][:12],
                'budget_exhausted':self.steps >= 1800 or s.turn > 100}


class App:
    def __init__(self):
        self.engine = Engine(load_catalog(LAB/'output/core/executable-graph.jsonld'))
        raw = json.loads((LAB/'data/allCards.json').read_text())['cards']
        self.images = {'card:'+str(c['id']):c.get('images',{}).get('full') for c in raw}
        self.games = {}
        self.key = secrets.token_urlsafe(24)
        self.lock = threading.Lock()

    def create(self, payload):
        colors = payload.get('colors',['Amber','Amethyst'])
        if not isinstance(colors,list) or len(colors)!=2 or len(set(colors))!=2 or any(c not in COLORS for c in colors):
            raise ValueError('Choose two different ink colors.')
        table = Table(self.engine,self.images,colors,payload.get('deck',''))
        with self.lock:
            stale = [gid for gid,g in self.games.items() if time.time()-g.touched>86400]
            for gid in stale: del self.games[gid]
            if len(self.games)>=32: raise ValueError('Too many open tables. Restart the server to clear them.')
            gid = secrets.token_urlsafe(20)
            self.games[gid] = table
        return gid,table


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, status, value):
        data = json.dumps(value,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.cors_headers()
        self.send_header('Content-Length',str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def authorized(self):
        bearer=self.headers.get('Authorization','')
        if bearer.startswith('Bearer ') and secrets.compare_digest(bearer[7:],self.server.app.key):
            return True
        cookie = SimpleCookie(self.headers.get('Cookie',''))
        return bool(cookie.get('table_access') and secrets.compare_digest(cookie['table_access'].value,self.server.app.key))

    def allowed_origin(self, origin):
        return origin in getattr(self.server,'allowed_origins',set())

    def cors_headers(self):
        origin=self.headers.get('Origin')
        if self.allowed_origin(origin):
            self.send_header('Access-Control-Allow-Origin',origin)
            self.send_header('Vary','Origin')

    def do_OPTIONS(self):
        origin=self.headers.get('Origin')
        headers={h.strip().lower() for h in self.headers.get('Access-Control-Request-Headers','').split(',') if h.strip()}
        if not self.allowed_origin(origin) or not urlsplit(self.path).path.startswith('/api/') or not headers<={'content-type','authorization'} or self.headers.get('Access-Control-Request-Method') not in {'GET','POST'}:
            self.respond(403,{'error':'Origin or request is not allowed.'});return
        self.send_response(204);self.cors_headers()
        self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Content-Type, Authorization')
        self.send_header('Access-Control-Max-Age','600');self.end_headers()

    def do_GET(self):
        url = urlsplit(self.path)
        key = parse_qs(url.query).get('key',[''])[0]
        if url.path=='/' and (key and secrets.compare_digest(key,self.server.app.key) or self.client_address[0] in {'127.0.0.1','::1'} and urlsplit('http://'+self.headers.get('Host','')).hostname in {'localhost','127.0.0.1','::1'} and not any(self.headers.get(h) for h in ['CF-Connecting-IP','X-Forwarded-For','Forwarded']) and not self.authorized()):
            self.send_response(303)
            self.send_header('Set-Cookie','table_access='+self.server.app.key+'; HttpOnly; SameSite=Lax; Path=/'+('; Secure' if self.headers.get('X-Forwarded-Proto')=='https' else ''))
            self.send_header('Location','/'); self.end_headers(); return
        if not self.authorized():
            self.respond(403,{'error':'Open the private phone link printed by the playtest server on your Mac.'}); return
        if url.path=='/api/table':
            gid = parse_qs(url.query).get('id',[''])[0]
            table = self.server.app.games.get(gid)
            if not table:
                self.respond(404,{'error':'This table is no longer available. Start a new game.'}); return
            with table.lock:
                table.touched = time.time()
                self.respond(200,table.snapshot())
            return
        paths = {'/':'index.html','/app.js':'app.js','/interaction.js':'interaction.js','/style.css':'style.css','/icon.svg':'icon.svg','/manifest.webmanifest':'manifest.webmanifest'}
        if url.path not in paths:
            self.respond(404,{'error':'Not found'}); return
        path = ROOT/paths[url.path]
        types = {'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.webmanifest':'application/manifest+json'}
        data = path.read_bytes()
        self.send_response(200); self.send_header('Content-Type',types[path.suffix]+'; charset=utf-8')
        self.send_header('Cache-Control','no-cache'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Content-Length',str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def do_POST(self):
        if not self.authorized(): self.respond(403,{'error':'Reopen the private phone link.'}); return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host') and not self.allowed_origin(origin):
            self.respond(403,{'error':'Origin mismatch.'}); return
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0 < size <= 24000: raise ValueError('Request is too large or empty.')
            payload = json.loads(self.rfile.read(size))
            if urlsplit(self.path).path=='/api/new':
                gid,table = self.server.app.create(payload)
                self.respond(200,{'id':gid,**table.snapshot()}); return
            table = self.server.app.games.get(payload.get('id'))
            if not table:
                self.respond(404,{'error':'Table expired. Start a new game.'}); return
            with table.lock:
                table.touched = time.time()
                if payload.get('revision') != table.revision:
                    self.respond(409,{'error':'The table changed. Refresh before choosing again.'}); return
                route = urlsplit(self.path).path
                if route=='/api/mulligan' and table.opening:
                    indices = payload.get('indices',[])
                    if not isinstance(indices,list) or any(type(i) is not int for i in indices): raise ValueError('Invalid opening selection.')
                    table.state = table.engine.new_game(table.decks,table.seed,mulligans=[indices,[]])
                    table.opening=False; table.revision+=1
                elif route=='/api/action' and not table.opening and actor(table.state)==0:
                    table.snapshot()
                    index = payload.get('action')
                    if type(index) is not int or not 0<=index<len(table.actions): raise ValueError('Choose a currently legal action.')
                    table.checkpoint(); table.apply(table.actions[index],0)
                elif route=='/api/advance' and not table.opening:
                    for _ in range(6):
                        if table.state.winner is not None or actor(table.state)==0 or table.error or table.steps>=1800 or table.state.turn>100: break
                        actions = table.engine.legal_actions(table.state)
                        if not actions: raise ValueError('No legal continuation at this position.')
                        obs = table.engine.observation(table.state,1)
                        action = choose_action(table.engine.cards,obs,actions,table.rng)
                        table.apply(action,1)
                elif route=='/api/undo' and table.undo:
                    state,rng,length,steps = table.undo.pop()
                    table.state=state; table.rng.setstate(rng); table.log=table.log[:length]
                    table.steps=steps; table.error=None; table.revision+=1
                else:
                    raise ValueError('That choice is not available now.')
                self.respond(200,table.snapshot())
        except (ValueError,KeyError,TypeError) as exc:
            self.respond(400,{'error':str(exc)})
        except Exception as exc:
            # Preserve the last valid state and stop autoplay on unsupported edge cases.
            if 'table' in locals():
                table.error='An engine error stopped play. Undo or start another game; the last valid position is preserved.'
            print('Playtest error:',type(exc).__name__,str(exc),file=sys.stderr)
            self.respond(422,{'error':'The rules engine could not advance this position. Refresh to inspect it or undo.'})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--allow-origin',action='append',default=[],help='Explicit private UI origin for a separate API worker.')
    args=parser.parse_args()
    app=App()
    config_path=ROOT/'local-backend.json'
    if config_path.exists():
        config=json.loads(config_path.read_text())
        if config.get('port')==args.port:
            app.key=config['key']
    server=ThreadingHTTPServer((args.host,args.port),Handler); server.app=app
    server.allowed_origins=set(args.allow_origin)
    print(f'Playtest table: http://localhost:{args.port}/',flush=True)
    if not args.allow_origin:
        print(f'Phone link: http://<your-Mac-Wi-Fi-IP>:{args.port}/?key={app.key}',flush=True)
    print('Catalog:',app.engine.catalog['counts'],flush=True)
    server.serve_forever()

if __name__=='__main__': main()
