"""Metadata/CNR fixtures only; execute on the Air, never simulate a game."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('aggregate_fixture_subject',HERE/'aggregate_expert.py')
A=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(A)

def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value));return path

def payload(game,mover=0,z=0.,visits=1):
    raw=struct.pack('<QIBHffHB',game,0,mover,1,.25,z,0,0)
    raw+=struct.pack('<HHH',235,0,0)+struct.pack('<5H',0,0,0,0,0)
    raw+=struct.pack('<HHBH',0,0,0,0)+struct.pack('<H',1)
    raw+=struct.pack('<B5HHHHHH',16,*[65535]*5,65535,65535,visits,188,0)
    return raw

def game_record(game,mover=0,winner=None,proof=False):
    z=0. if winner is None else 1. if mover==winner else -1.
    raw=payload(game,mover,z,60000 if proof else 1)
    per={'ply':0,'mover':mover,'legal':1,'recorded':True,'legal_index':[0],
         'actual_legal_index':0,'policy_counts_in_legal_order':[60000 if proof else 1],
         'actual_z':z,'actual_puct_simulations':0,'certified_winning_legal_indices':[0] if proof else [],
         'zero_outcome_record_payload_sha256':hashlib.sha256(raw[:19]+bytes(4)+raw[23:]).hexdigest()}
    return raw,{'game':game,'winner':winner,'expert_selfplay':{'per_ply':[per]}}

class Records(unittest.TestCase):
    def setUp(self):self.decoder=A.parser_module()
    def test_forced_single_is_retained_with_actual_draw_outcome(self):
        raw,g=game_record(2*A.START)
        self.assertEqual(A.validate_record(raw,self.decoder.decode_record(raw),g),'forced_single')
    def test_proof_does_not_rewrite_actual_loss_to_plus_one(self):
        raw,g=game_record(2*A.START,mover=0,winner=1,proof=True)
        self.assertEqual(A.validate_record(raw,self.decoder.decode_record(raw),g),'proof')
        changed=raw[:19]+struct.pack('<f',1.)+raw[23:]
        with self.assertRaisesRegex(ValueError,'outcome'):
            A.validate_record(changed,self.decoder.decode_record(changed),g)
    def test_changed_legal_policy_and_payload_are_rejected(self):
        raw,g=game_record(2*A.START);bad=copy.deepcopy(g)
        bad['expert_selfplay']['per_ply'][0]['policy_counts_in_legal_order']=[2]
        with self.assertRaisesRegex(ValueError,'policy'):
            A.validate_record(raw,self.decoder.decode_record(raw),bad)
        bad=copy.deepcopy(g);bad['expert_selfplay']['per_ply'][0]['zero_outcome_record_payload_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'payload'):
            A.validate_record(raw,self.decoder.decode_record(raw),bad)
    def test_truncated_length_prefixed_cnr_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.cnr';p.write_bytes(struct.pack('<I',100)+b'x')
            with self.assertRaisesRegex(ValueError,'truncated'):list(A.cnr_payloads(p))

class CompleteCorpus(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.colors=['Amber/Amethyst','Amber/Emerald','Amber/Ruby','Amber/Steel','Amethyst/Ruby',
                     'Amethyst/Sapphire','Amethyst/Steel','Emerald/Ruby','Emerald/Sapphire',
                     'Emerald/Steel','Ruby/Sapphire','Sapphire/Steel']
        self.tasks=[]
        for d in range(384):
            for s in (0,1):
                p=A.START+d;self.tasks.append({'game':2*p+s,'pair':p,'start':s,'seed':p,
                    'deal':{'role':'training','ink_pairs':[self.colors[d%12],self.colors[(d+1)%12]]}})
        self.task_path=self.root/'tasks.jsonl';self.task_path.write_text(''.join(json.dumps(t)+'\n' for t in self.tasks))
        self.manifest=write(self.root/'manifest.json',{'sha256':A.sha(self.task_path)})
        self.shards=[]
        encoder=write(self.root/'encoder.json',{});bank=write(self.root/'bank.json',{})
        core=write(self.root/'core.json',{});native=self.root/'chain_expert_selfplay';native.write_bytes(b'fixture-native')
        graph='f'*64
        def model(name,data):
            b=self.root/(name+'.bin');b.write_bytes(data)
            h=write(self.root/(name+'.json'),{'bin':b.name,'bin_sha256':A.sha(b)})
            return {'path':str(h),'header_sha256':A.sha(h),'bin_sha256':A.sha(b),
                    'encoder':str(encoder),'encoder_sha256':A.sha(encoder),'graph_sha256':graph}
        teacher=model('g8',b'g8');reference=model('v6',b'v6')
        self.constants=patch.multiple(A,G8=teacher['bin_sha256'],V6=reference['bin_sha256'],
                                     G8_HEADER=teacher['header_sha256'],V6_HEADER=reference['header_sha256'],
                                     BANK=A.sha(bank),ENC=A.sha(encoder),GRAPH=graph);self.constants.start()
        policy={'sims':1024,'cpuct':.75,'fpu':.2,'redeal':'known','hidden_worlds':1,
                'independent_four_world_teacher':False,'noise':False,'temperature_moves':0,'fast_sims':0,
                'full_prob':1,'critic':'originalG8','opening':'originalG8','all_card_actions':True,
                'guard':{'enabled':True,'max_nodes':1024,'max_depth':32}}
        for i in range(24):
            folder=self.root/f'shard-{i:03}';folder.mkdir();self.shards.append(folder)
            games=[];cnr=bytearray()
            for t in self.tasks[i::24]:
                raw,g=game_record(t['game']);g.update({k:t[k] for k in ('pair','start','seed')})
                g.update(verified=True,recorded=True,status='draw',plies=1,decisions=1)
                games.append(g);cnr+=struct.pack('<I',len(raw))+raw
            gp=folder/'games-00.jsonl';gp.write_text(''.join(json.dumps(g)+'\n' for g in games))
            cp=folder/'obs-00.cnr';cp.write_bytes(cnr)
            run={'format':A.NATIVE,'complete':True,'shard_index':i,'shards':24,'full_source_tasks':768,
                 'expected_games':32,'training_data':True,'policy_updates':0,'verify':True,
                 'cnr_format':'lorcana-cardnet-records/5','move_contract':'role-participants/6',
                 'tasks':str(self.task_path),'tasks_sha256':A.sha(self.task_path),
                 'record_files':[dict(A.artifact(cp),records=32)],'game_files':[A.artifact(gp)],
                 'teacher':teacher,'reference_v6':reference,'policy':policy,'source_bank':A.artifact(bank),
                 'source_core_manifest':A.artifact(core),'native_binary':A.artifact(native),'engine':{'fixture':True},
                 'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
            summary=dict(run,valid=True,games=32,completed=32,verified_games=32,decisions=32,
                         errors=0,unfinished=0,missing_games=0,verify_failed=0,knowledge_failures=0)
            write(folder/'run.json',run);write(folder/'summary.json',summary)
    def tearDown(self):self.constants.stop();self.tmp.cleanup()
    def test_exact_all_shard_corpus_stages_unchanged_bytes(self):
        out=self.root/'expert';v=A.aggregate(self.task_path,self.manifest,self.shards,out)
        self.assertEqual((v['games'],v['records'],v['counts']['forced_single']),(768,768,768))
        self.assertEqual(len(list(out.glob('*.cnr'))),24)
        self.assertTrue(all(Path(f['path']).read_bytes()==Path(f['source_path']).read_bytes() for f in v['record_files']))
        self.assertEqual(v['generic_split']['train']+v['generic_split']['held_out'],768)
    def test_duplicate_or_missing_shard_rejected_before_staging(self):
        bad=self.shards[:-1]+[self.shards[0]]
        with self.assertRaisesRegex(ValueError,'overlapping'):
            A.aggregate(self.task_path,self.manifest,bad,self.root/'bad')
        self.assertFalse((self.root/'bad').exists())
    def test_native_record_hash_mutation_is_rejected(self):
        cp=self.shards[0]/'obs-00.cnr';cp.write_bytes(cp.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError,'immutable input changed'):
            A.aggregate(self.task_path,self.manifest,self.shards,self.root/'bad')

if __name__=='__main__':unittest.main()
