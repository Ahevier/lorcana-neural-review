"""AI-room capability boundaries and real HTTP play, without any model calls."""
import json
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from agent_server import AgentApp, AgentHandler, AccessError, StaleChoice
from agent_client import RoomClient
from search import choose_action


class AgentChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=AgentApp({'key':'owner-test-only','url':'http://test.invalid'})
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),AgentHandler);cls.server.app=cls.app
        cls.server.allowed_origins={'https://phone.example'}
        cls.base='http://127.0.0.1:'+str(cls.server.server_port)
        cls.app.config['url']=cls.base
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()

    def room(self):
        return self.app.create_room({'name':'Test pilot','colors':['Amber','Amethyst']})

    def http(self,path,token=None,payload=None,headers=None):
        h={'Authorization':'Bearer '+token} if token else {}
        h.update(headers or {})
        body=None if payload is None else json.dumps(payload).encode()
        if body is not None:h['Content-Type']='application/json'
        req=Request(self.base+path,data=body,headers=h)
        try:
            with urlopen(req,timeout=10) as r:return r.status,r.read(),dict(r.headers)
        except HTTPError as e:return e.code,e.read(),dict(e.headers)

    def test_independent_rooms_and_scoped_credentials(self):
        a,b=self.room(),self.room()
        for token in [None,'wrong',self.app.key]:
            self.assertEqual(self.http('/agent/state',token)[0],403)
        state=json.loads(self.http('/agent/state',a.play)[1])
        self.assertEqual(state['room']['id'],a.id)
        self.assertNotIn(b.id,json.dumps(state))
        self.assertNotIn(a.watch,json.dumps(state))
        self.assertNotIn(self.app.key,json.dumps(state))
        self.assertEqual(self.http('/admin/rooms',a.play)[0],403)
        self.assertEqual(self.http('/admin/rooms',self.app.key)[0],200)

    def test_watch_links_cannot_move_or_create_rooms(self):
        r=self.room();state=json.loads(self.http('/agent/state',r.watch)[1])
        self.assertFalse(state['access']['can_act'])
        for path in ['/agent/action','/agent/mulligan','/agent/advance','/admin/rooms']:
            self.assertEqual(self.http(path,r.watch,{'revision':0,'indices':[],'action':0})[0],403)
        self.assertEqual(r.table.revision,0)

    def test_revocation_and_fixed_expiry(self):
        r=self.room();self.app.revoke(r.id)
        for token in [r.play,r.watch]:self.assertEqual(self.http('/agent/state',token)[0],403)
        r=self.room();r.expires=time.time()-1
        with self.assertRaises(AccessError):self.app.access(r.play)

    def test_gets_do_not_advance_state_or_rng_or_expose_hidden_zones(self):
        r=self.room();key=r.table.state.key();rng=r.table.rng.getstate()
        for _ in range(3):
            data=json.loads(self.http('/agent/state',r.play)[1])
            self.assertIsNone(data['observation']['players'][1]['hand'])
            for p in data['observation']['players']:self.assertNotIn('deck',p)
            for field in ['seed','decks','rng']:self.assertNotIn(field,data)
        self.assertEqual(r.table.state.key(),key);self.assertEqual(r.table.rng.getstate(),rng)
        self.assertEqual(r.table.revision,0)

    def test_mulligan_and_stale_actions_and_raw_moves_are_validated(self):
        r=self.room();client=RoomClient(self.app.describe(r)['play_url'])
        for indices in [[-1],[7],[0,0],[True]]:
            self.assertEqual(self.http('/agent/mulligan',r.play,{'revision':0,'indices':indices})[0],400)
        s=client.mulligan(0);self.assertFalse(s['opening']);self.assertEqual(s['revision'],1)
        self.assertEqual(self.http('/agent/action',r.play,{'revision':0,'action':0})[0],409)
        for action in [-1,100000,True,{'kind':'quest'}]:
            self.assertEqual(self.http('/agent/action',r.play,{'revision':1,'action':action})[0],400)
        before=r.table.state.key()
        self.assertEqual(self.http('/agent/action',r.play,{'revision':1,'action':0},headers={'Origin':'https://evil.example'})[0],403)
        self.assertEqual(r.table.state.key(),before)
        s=client.act(1,s['actions'][0]['id']);self.assertEqual(s['revision'],2)

    def test_public_bundle_has_no_owner_or_other_worker_credentials(self):
        status,data,_=self.http('/app.js');self.assertEqual(status,200)
        self.assertNotIn(self.app.key.encode(),data)
        self.assertIn(b'window.PlayAgentRoom=true',data)
        self.assertIn(b'window.PlaytestBackend=null',data)
        self.assertIn(b'window.PlaytestAgents=null',data)
        for path in ['/local-agents.json','/local-backend.json','/../AGENTS.md','/api/new']:
            self.assertNotEqual(self.http(path)[0],200)

    def test_rules_and_catalog_match_loaded_snapshot_without_strategy(self):
        status,data,_=self.http('/agent/rules');self.assertEqual(status,200);self.assertIn(b'1.8.1.2',data)
        catalog=json.loads(self.http('/agent/catalog')[1])
        self.assertEqual(catalog['catalog'],self.app.engine.catalog['catalog_sha256'][:12])
        self.assertEqual(len(catalog['cards']),len(self.app.engine.cards))
        self.assertTrue(all('source_text' in c for c in catalog['cards']))

    def test_owner_creation_and_revocation_over_http(self):
        status,body,headers=self.http('/admin/rooms',self.app.key,{'name':'HTTP pilot','colors':['Ruby','Steel']},headers={'Origin':'https://phone.example'})
        self.assertEqual(status,201);self.assertEqual(headers['Access-Control-Allow-Origin'],'https://phone.example')
        info=json.loads(body);self.assertIn('#token=',info['play_url'])
        self.assertNotIn(info['play_token'],info['watch_url'])
        self.assertEqual(self.http('/admin/rooms/'+info['id']+'/revoke',self.app.key,{})[0],200)
        self.assertEqual(self.http('/agent/state',info['play_token'])[0],403)

    def test_programmatic_pilot_finishes_an_actual_game(self):
        r=self.room();client=RoomClient(self.app.describe(r)['play_url']);s=client.mulligan(0)
        for _ in range(1800):
            if s['protocol']['terminal']:break
            if s['actor']==1:s=client.advance(s['revision'])
            else:
                actions=r.table.engine.legal_actions(r.table.state)
                chosen=choose_action(self.app.engine.cards,s['observation'],actions,r.table.rng)
                s=client.act(s['revision'],actions.index(chosen))
        self.assertIsNotNone(s['winner'])
        self.assertIsNone(s['error']);self.assertGreater(s['revision'],20)


if __name__=='__main__':unittest.main()
