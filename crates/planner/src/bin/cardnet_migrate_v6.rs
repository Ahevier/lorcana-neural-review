//! Weight-only migration to the explicit V6 action contract. Never plays or fits.
use std::path::PathBuf;
use lorcana_planner::cardnet::model::{CardNet,read_header};
use lorcana_planner::net::sha256_file;
use lorcana_planner::pycompat::J;
fn main(){
 let mut init=PathBuf::new();let mut out=PathBuf::new();let mut args=std::env::args().skip(1);
 while let Some(k)=args.next(){let v=args.next().expect("missing value");match k.as_str(){"--init"=>init=v.into(),"--out"=>out=v.into(),_=>panic!("--init G8.json --out NEW.json")}}
 assert!(!init.as_os_str().is_empty()&&!out.as_os_str().is_empty(),"--init G8.json --out NEW.json");
 assert!(!out.exists()&&!out.with_extension("bin").exists(),"refuse overwrite");
 let h=read_header(&init).expect("source header");let bin=init.with_file_name(h["bin"].as_str().expect("source sidecar"));
 let model=CardNet::load(&init).expect("source network");let migrated=model.migrate_moves_v6().expect("V4 to V6 migration");
 let provenance=serde_json::json!({"source":init,"header_sha256":sha256_file(&init).unwrap(),"bin_sha256":sha256_file(&bin).unwrap(),"source_moves":model.cfg.moves_version(),"destination_moves":migrated.cfg.moves_version(),"new_method_and_entity_role_columns_zero_initialized":true,"original_checkpoint_unchanged":true,"policy_behavior_preserved":false,"no_training":true});
 if let Some(p)=out.parent(){std::fs::create_dir_all(p).unwrap();}
 migrated.save(&out,vec![("migration".into(),J::from_value(&provenance))]).expect("save migrated network");
 println!("{}",serde_json::json!({"path":out,"bin_sha256":sha256_file(out.with_extension("bin")).unwrap(),"move_contract":lorcana_planner::cardnet::MOVE_CONTRACT_V6,"provenance":provenance}));
}
