#!/usr/bin/env python3
"""Isolated, capability-scoped AI playtest rooms; no model service is called."""
from __future__ import annotations
import argparse
from dataclasses import dataclass
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import time
from urllib.parse import urlsplit

from server import App, Handler, ROOT, LAB, actor
from search import choose_action


class AccessError(Exception):
    pass


class StaleChoice(Exception):
    pass


@dataclass
class Room:
    id: str
    table: object
    name: str
    play: str
    watch: str
    expires: float
    revoked: bool = False


class AgentApp(App):
    def __init__(self, config=None):
        super().__init__()
        self.rooms = {}
        self.capabilities = {}
        self.config = config or {}
        self.key = self.config.get('key') or self.key

    def create_room(self, payload):
        name = payload.get('name', 'AI playtest')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError('Give the room a name of 1–80 characters.')
        gid, table = self.create(payload)
        room = Room(gid, table, name.strip(), secrets.token_urlsafe(32), secrets.token_urlsafe(32), time.time()+86400)
        with self.lock:
            for rid, old in list(self.rooms.items()):
                if old.revoked or old.expires <= time.time() or rid not in self.games:
                    self.capabilities.pop(old.play, None); self.capabilities.pop(old.watch, None)
                    self.rooms.pop(rid, None); self.games.pop(rid, None)
            self.rooms[gid] = room
            self.capabilities[room.play] = (gid, 'play')
            self.capabilities[room.watch] = (gid, 'watch')
        return room

    def access(self, token, write=False):
        item = self.capabilities.get(token)
        room = self.rooms.get(item[0]) if item else None
        if not room or room.revoked or room.expires <= time.time():
            raise AccessError('This room link is invalid, revoked, or expired.')
        role = item[1]
        if write and role != 'play':
            raise AccessError('This is a read-only watch link.')
        return room, role

    def revoke(self, rid):
        with self.lock:
            room = self.rooms.get(rid)
            if not room:
                raise ValueError('Unknown room.')
            room.revoked = True
            self.capabilities.pop(room.play, None); self.capabilities.pop(room.watch, None)

    def describe(self, room):
        base = self.config.get('url', '').rstrip('/')
        return {'id':room.id, 'name':room.name, 'expires_at':room.expires, 'revoked':room.revoked,
                'play_url':base+'/play#token='+room.play, 'watch_url':base+'/play#token='+room.watch,
                'api_url':base+'/agent', 'play_token':room.play,
                'instructions_url':base+'/agent-guide'}

    def snapshot(self, room, role):
        snapshot = room.table.snapshot()
        snapshot['can_undo'] = False
        snapshot['access'] = {'can_act':role=='play', 'role':role}
        snapshot['room'] = {'id':room.id, 'name':room.name, 'expires_at':room.expires,
                            'opponent':'generic practice bot', 'perspective':0}
        snapshot['protocol'] = {'version':1, 'action_id_scope':'revision',
            'rules':'/agent/rules', 'catalog':'/agent/catalog', 'advance_limit':6,
            'terminal':snapshot['winner'] is not None or snapshot['budget_exhausted'] or bool(snapshot['error'])}
        return snapshot

    def submit(self, room, payload, route):
        t = room.table
        if type(payload.get('revision')) is not int or payload['revision'] != t.revision:
            raise StaleChoice('The position changed. Read /agent/state and choose again.')
        if t.error or t.steps >= 1800 or t.state.turn > 100 or t.state.winner is not None:
            raise ValueError('This playtest has finished or stopped; inspect its final state.')
        if route == '/agent/mulligan' and t.opening:
            indices = payload.get('indices', [])
            if not isinstance(indices, list) or any(type(i) is not int or not 0<=i<len(t.state.players[0].hand) for i in indices) or len(indices)!=len(set(indices)):
                raise ValueError('Use unique indices from the current opening hand.')
            t.state = t.engine.new_game(t.decks, t.seed, mulligans=[indices, []])
            t.opening = False; t.revision += 1
        elif route == '/agent/action' and not t.opening and actor(t.state)==0:
            t.snapshot()
            index = payload.get('action')
            if type(index) is not int or not 0<=index<len(t.actions):
                raise ValueError('Choose one action ID from the current legal-action list.')
            t.apply(t.actions[index], 0)
        elif route == '/agent/advance' and not t.opening and actor(t.state)==1:
            for _ in range(6):
                if t.state.winner is not None or actor(t.state)==0 or t.steps>=1800 or t.state.turn>100:
                    break
                actions = t.engine.legal_actions(t.state)
                if not actions:
                    raise ValueError('No legal continuation at this position.')
                obs = t.engine.observation(t.state, 1)
                t.apply(choose_action(t.engine.cards, obs, actions, t.rng), 1)
        else:
            raise ValueError('That operation is not available at this position.')

    def catalog(self):
        fields = ['label','type','cost','strength','willpower','lore','source_text','colors','inkable','classifications','song','effects']
        return {'catalog':self.engine.catalog['catalog_sha256'][:12], 'counts':self.engine.catalog['counts'],
                'cards':[{'id':cid, **{k:c.get(k) for k in fields}, 'image':self.images.get(cid)} for cid,c in self.engine.cards.items()]}


GUIDE = '''# Ink & Lore AI playtest

Use your private /play#token=... link in a browser to play the graphical board.
The fragment is the room capability. Do not share a play link with another pilot.
The separate watch link is read-only, from the AI player's perspective.
Links expire after 24 hours and can be revoked by the owner.

An MCP is not required. For an HTTP-capable agent, send Authorization: Bearer
YOUR_ROOM_TOKEN to these endpoints on this host (never the owner's site key):

1. GET /agent/state. This does not advance the game. Read opening, actor,
   revision, observation, cards, actions, winner, error, and budget_exhausted.
2. GET /agent/rules for the pinned official rules text; GET /agent/catalog for
   public cards in this worker's catalog. Card IDs map to labels and printed text.
3. If opening=true, POST /agent/mulligan with {"revision":N,"indices":[]} to keep,
   or supply unique zero-based indices of opening cards to replace.
4. If actor=0, choose an action from actions and POST /agent/action with
   {"revision":N,"action":ACTION_ID}. IDs apply only to that revision.
5. If actor=1, POST /agent/advance with {"revision":N}; this plays at most six
   practice-bot decisions. Re-read its response; repeat if actor is still 1.
6. Stop on winner != null, error, or budget_exhausted. A 409 response means the
   position changed; read state again. Never retry a move blindly after a timeout.

The engine validates every move. Only your observation is provided: your hand,
public boards and discards, permitted reveals, and legal actions. Opponent hand,
deck order, RNG seed, and opponent deck list are not provided. Reads never play
moves. Undo and arbitrary state mutation are unavailable in AI rooms.

Your objective is to win. No tournament deck list or strategy is supplied.
The opponent is a generic practice heuristic; winning here is not evidence of
competitive strength or meta-deck recovery. Games are capped at 1,800 actions
or 100 turns. Games are in memory and require the Mac and tunnel to remain up.
'''


class AgentHandler(Handler):
    def token(self):
        value = self.headers.get('Authorization', '')
        return value[7:] if value.startswith('Bearer ') else ''

    def asset(self, data, content_type):
        self.send_response(200)
        self.send_header('Content-Type', content_type+'; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers(); self.wfile.write(data)

    def do_OPTIONS(self):
        origin = self.headers.get('Origin')
        path = urlsplit(self.path).path
        headers={h.strip().lower() for h in self.headers.get('Access-Control-Request-Headers','').split(',') if h.strip()}
        if not self.allowed_origin(origin) or not path.startswith('/admin/') or not headers<={'content-type','authorization'} or self.headers.get('Access-Control-Request-Method') not in {'GET','POST'}:
            self.respond(403, {'error':'Origin or request is not allowed.'}); return
        self.send_response(204); self.cors_headers()
        self.send_header('Access-Control-Allow-Methods','GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Content-Type, Authorization'); self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        app = self.server.app
        if path in {'/','/agent-guide'}:
            self.asset(GUIDE.encode(), 'text/plain'); return
        if path == '/agent/rules':
            self.asset((LAB/'references/rules-2026-10.txt').read_bytes(),'text/plain');return
        if path == '/agent/catalog':
            self.respond(200,app.catalog());return
        assets={'/play':('index.html','text/html'), '/style.css':('style.css','text/css'),
                '/icon.svg':('icon.svg','image/svg+xml'), '/manifest.webmanifest':('manifest.webmanifest','application/manifest+json')}
        if path in assets:
            filename, kind=assets[path]; self.asset((ROOT/filename).read_bytes(),kind); return
        if path == '/app.js':
            # No owner credential or other preview-worker token is shipped here.
            bundle = 'window.PlayAgentRoom=true;window.PlaytestBackend=null;window.PlaytestAgents=null;\nwindow.PlayCatalog='+json.dumps(app.catalog(),ensure_ascii=False)+';\n'
            bundle += '\n'.join((ROOT/name).read_text() for name in ['effects.js','interaction.js','decks.js','playtable.js','builder.js','agents.js'])
            self.asset(bundle.encode(), 'text/javascript'); return
        try:
            if path == '/admin/rooms':
                if not secrets.compare_digest(self.token(),app.key): raise AccessError('Owner access required.')
                self.respond(200, {'rooms':[app.describe(r) for r in app.rooms.values() if not r.revoked and r.expires>time.time()]}); return
            room,role=app.access(self.token())
            if path == '/agent/state':
                with room.table.lock: self.respond(200,app.snapshot(room,role))
            elif path == '/agent/catalog': self.respond(200,app.catalog())
            elif path == '/agent/rules': self.asset((LAB/'references/rules-2026-10.txt').read_bytes(),'text/plain')
            else: self.respond(404,{'error':'Unknown endpoint. Read /agent-guide.'})
        except AccessError as exc:
            self.respond(403,{'error':str(exc)})

    def do_POST(self):
        app=self.server.app;path=urlsplit(self.path).path
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host') and not self.allowed_origin(origin):
            self.respond(403,{'error':'Origin mismatch.'}); return
        try:
            if path.startswith('/admin/'):
                if not secrets.compare_digest(self.token(),app.key): raise AccessError('Owner access required.')
                room=None
            else:
                room,role=app.access(self.token(),write=True)
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=24000: raise ValueError('Request is too large or empty.')
            payload=json.loads(self.rfile.read(size))
            if not isinstance(payload,dict): raise ValueError('Send a JSON object.')
            if path=='/admin/rooms':
                room=app.create_room(payload); self.respond(201,app.describe(room));return
            if path.startswith('/admin/rooms/') and path.endswith('/revoke'):
                app.revoke(path.split('/')[3]);self.respond(200,{'revoked':True});return
            if path not in {'/agent/mulligan','/agent/action','/agent/advance'} or room is None:
                self.respond(404,{'error':'Unknown endpoint.'});return
            with room.table.lock:
                try:
                    app.submit(room,payload,path)
                except (AccessError,StaleChoice,ValueError,KeyError,TypeError): raise
                except Exception:
                    room.table.error='The engine stopped this playtest at an unresolved position.'
                    self.respond(422,{'error':room.table.error});return
                self.respond(200,app.snapshot(room,role))
        except AccessError as exc: self.respond(403,{'error':str(exc)})
        except StaleChoice as exc: self.respond(409,{'error':str(exc)})
        except (ValueError,KeyError,TypeError) as exc: self.respond(400,{'error':str(exc)})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8770)
    args=parser.parse_args()
    config_path=ROOT/'local-agents.json'
    config=json.loads(config_path.read_text()) if config_path.exists() else {}
    app=AgentApp(config)
    server=ThreadingHTTPServer(('127.0.0.1',args.port),AgentHandler);server.app=app
    server.allowed_origins=set(config.get('origins',[]))
    print(f'Isolated AI rooms ready on localhost:{args.port}',flush=True)
    server.serve_forever()


if __name__=='__main__': main()
