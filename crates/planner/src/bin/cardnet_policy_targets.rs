//! Derive argmax-set policy targets from completed self-play CNR records.
//! Only the u16 visit fields change. Observations, moves, memory, game identity,
//! result/value labels and record ordering remain byte-for-byte untouched.
use std::fs::File;
use std::io::{BufReader, BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use lorcana_planner::cardnet::record;
use lorcana_planner::cardnet::{MOVE_CARDS,N_ZONES};
use lorcana_planner::cardnet_train::{record_files,Records};
use lorcana_planner::net::sha256_file;
use serde_json::{json,Value};

fn fail(s:&str)->! {eprintln!("cardnet_policy_targets: {s}");std::process::exit(2)}
struct Opts {data:Vec<PathBuf>,out:PathBuf,summary:Option<PathBuf>,threads:usize}
fn opts()->Opts {
    let mut o=Opts{data:Vec::new(),out:PathBuf::new(),summary:None,threads:1};let mut args=std::env::args().skip(1).peekable();
    while let Some(a)=args.next(){
        let mut val=||args.next().unwrap_or_else(||fail(&format!("{a} needs a value")));
        match a.as_str(){
            "--data"=>{o.data.push(PathBuf::from(val()));while args.peek().is_some_and(|x|!x.starts_with("--")){o.data.push(PathBuf::from(args.next().unwrap()));}},
            "--out"=>o.out=PathBuf::from(val()),"--source-summary"=>o.summary=Some(PathBuf::from(val())),
            "--threads"=>o.threads=val().parse().unwrap_or_else(|_|fail("invalid --threads")),
            "--help"=>{println!("cardnet_policy_targets --data CNR_OR_DIR [MORE...] --out NEW_DIR [--source-summary COMPLETED_SELFPLAY_SUMMARY.json --threads 1]");std::process::exit(0)},
            _=>fail(&format!("unknown argument {a}")),
        }
    }
    if o.data.is_empty()||o.out.as_os_str().is_empty()||o.threads==0{fail("--data, --out and positive --threads required");}
    if o.out.exists(){fail("output directory already exists; original records are never overwritten");}
    o
}
fn reject_evaluation(path:&Path){
    for p in path.ancestors(){if p.join("EVAL_ONLY").exists(){fail(&format!("{} is evaluator-only",path.display()));}}
    if path.components().any(|c|matches!(c.as_os_str().to_str(),Some("diagnostics"|"evaluation"|"eval"|"reporting"|"gate"|"final"))){fail("evaluation/probe paths are not accepted as training sources");}
}

struct Cur<'a>{b:&'a[u8],i:usize}
impl<'a> Cur<'a>{
    fn skip(&mut self,n:usize)->Result<(),String>{self.i=self.i.checked_add(n).filter(|&i|i<=self.b.len()).ok_or("truncated CNR payload")?;Ok(())}
    fn u8(&mut self)->Result<u8,String>{let x=*self.b.get(self.i).ok_or("truncated CNR byte")?;self.i+=1;Ok(x)}
    fn u16(&mut self)->Result<usize,String>{let a=self.u8()?;let b=self.u8()?;Ok(u16::from_le_bytes([a,b])as usize)}
    fn sparse(&mut self)->Result<(),String>{let n=self.u16()?;self.skip(n*4)}
}
/// Locate raw visit fields using the public CNR/5 layout; decode validates the
/// contents separately. All offsets must exhaust the exact payload.
fn visit_offsets(payload:&[u8])->Result<Vec<usize>,String>{
    let mut c=Cur{b:payload,i:0};c.skip(26)?;
    c.u16()?;c.sparse()?;
    let n=c.u16()?;for _ in 0..n{c.skip(5)?;let under=c.u16()?;c.skip(under*2)?;c.sparse()?;}
    for _ in 0..N_ZONES{let n=c.u16()?;c.skip(n*3)?;}
    let n=c.u16()?;c.skip(n*7)?;
    let n=c.u16()?;c.skip(n*11)?;
    if c.u8()?!=0{c.skip(11)?;}
    let n=c.u16()?;c.skip(n*6)?;
    let n=c.u16()?;let mut offsets=Vec::with_capacity(n);
    for _ in 0..n{c.skip(1+2*MOVE_CARDS+4)?;offsets.push(c.i);c.skip(2)?;c.u16()?;c.sparse()?;}
    if c.i!=payload.len(){return Err("unexpected trailing CNR bytes".into());}Ok(offsets)
}
fn argmax_set(visits:&[u16])->Vec<u16>{
    match visits.iter().copied().max(){Some(m)if m>0=>visits.iter().map(|&v|u16::from(v==m)).collect(),_=>visits.to_vec()}
}
fn entropy(visits:&[u16])->Option<f64>{
    let n: f64=visits.iter().map(|&v|f64::from(v)).sum();
    if n==0.0{return None;}Some(visits.iter().filter(|&&v|v>0).map(|&v|{let p=f64::from(v)/n;-p*p.ln()}).sum())
}
fn transform(payload:&[u8])->Result<(Vec<u8>,usize,Option<f64>,Option<f64>),String>{
    let before=record::decode(payload).map_err(|e|e.to_string())?;
    if before.origin.is_practice(){return Err("practice/probe records are not accepted".into());}
    let offsets=visit_offsets(payload)?;if offsets.len()!=before.visits.len(){return Err("move/visit layout mismatch".into());}
    let visits=argmax_set(&before.visits);let mut changed=payload.to_vec();
    for (&off,&v)in offsets.iter().zip(&visits){changed[off..off+2].copy_from_slice(&v.to_le_bytes());}
    let after=record::decode(&changed).map_err(|e|e.to_string())?;
    if after.visits!=visits{return Err("transformed target did not round-trip".into());}
    let mut restored_fields=after.clone();restored_fields.visits=before.visits.clone();
    if record::encode(&restored_fields)!=record::encode(&before){return Err("a decoded non-visit field changed".into());}
    let mut restored_bytes=changed.clone();for &off in &offsets{restored_bytes[off..off+2].copy_from_slice(&payload[off..off+2]);}
    if restored_bytes!=payload{return Err("a non-visit source byte changed".into());}
    let ties=if before.visits.iter().any(|&v|v>0){visits.iter().filter(|&&v|v==1).count()}else{0};
    Ok((changed,ties,entropy(&before.visits),entropy(&visits)))
}

fn main(){
    let o=opts();let files=record_files(&o.data).unwrap_or_else(|e|fail(&e));for p in &files{reject_evaluation(p);}
    let summary_path=o.summary.unwrap_or_else(||files[0].parent().unwrap_or(Path::new(".")).join("summary.json"));reject_evaluation(&summary_path);
    let summary:Value=serde_json::from_slice(&std::fs::read(&summary_path).unwrap_or_else(|e|fail(&e.to_string()))).unwrap_or_else(|e|fail(&e.to_string()));
    let games=summary["games"].as_u64().unwrap_or(0);let expected=summary["decisions_recorded"].as_u64().unwrap_or(0);
    if summary["format"].as_str()!=Some("lorcana-az-selfplay-summary/1")||games==0||expected==0||summary["completed"].as_u64()!=Some(games)||["errors","ply_limit","verify_failed"].iter().any(|k|summary[k].as_u64()!=Some(0)){fail("source summary is not complete, verified, error-free self-play");}
    std::fs::create_dir_all(&o.out).unwrap_or_else(|e|fail(&e.to_string()));
    let mut total=0usize;let mut usable=0usize;let mut tied=0usize;let mut empty=0usize;let mut hbefore=0f64;let mut hafter=0f64;let mut sources=Vec::new();let mut outputs=Vec::new();
    for (ordinal,path)in files.iter().enumerate(){
        let checked=Records::load(&[path.clone()],None,o.threads).unwrap_or_else(|e|fail(&e));
        let mut r=BufReader::new(File::open(path).unwrap_or_else(|e|fail(&e.to_string())));
        let output=o.out.join(format!("targets-{ordinal:03}.cnr"));let temporary=output.with_extension("cnr.tmp");let mut w=BufWriter::new(File::create(&temporary).unwrap_or_else(|e|fail(&e.to_string())));let mut count=0usize;
        loop{
            let mut prefix=[0u8;4];let n=r.read(&mut prefix[..1]).unwrap_or_else(|e|fail(&e.to_string()));if n==0{break;}
            r.read_exact(&mut prefix[1..]).unwrap_or_else(|e|fail(&e.to_string()));let length=u32::from_le_bytes(prefix)as usize;
            if length==0||length>16*1024*1024{fail("invalid CNR record length");}
            let mut payload=vec![0;length];r.read_exact(&mut payload).unwrap_or_else(|e|fail(&e.to_string()));
            let original=checked.get(count);if record::encode(&original)!=record::encode(&record::decode(&payload).unwrap()){fail("Records validation differs from source payload");}
            let (new,nties,before,after)=transform(&payload).unwrap_or_else(|e|fail(&format!("{} record {count}: {e}",path.display())));
            if let(Some(a),Some(b))=(before,after){usable+=1;hbefore+=a;hafter+=b;if nties>1{tied+=1;}}else{empty+=1;}
            w.write_all(&prefix).unwrap();w.write_all(&new).unwrap();count+=1;
        }
        if count!=checked.len(){fail("record count changed during transformation");}w.flush().unwrap();drop(w);std::fs::rename(&temporary,&output).unwrap();
        let roundtrip=Records::load(&[output.clone()],None,o.threads).unwrap_or_else(|e|fail(&e));if roundtrip.len()!=count||roundtrip.game!=checked.game{fail("output record identities/order changed");}
        sources.push(json!({"file":path,"sha256":sha256_file(path).unwrap_or_default(),"records":count}));outputs.push(json!({"file":output,"sha256":sha256_file(&output).unwrap_or_default(),"records":count}));total+=count;
    }
    if total as u64!=expected{fail(&format!("source corpus has {total} records, summary declares {expected}; incomplete corpus refused"));}
    let manifest=json!({"format":"lorcana-policy-argmax-targets/1","method":"argmax_set","target_values":"1 on all exact positive maximum-visit ties, 0 elsewhere; zero/empty targets unchanged and unusable",
        "source_summary":{"path":summary_path,"sha256":sha256_file(&summary_path).unwrap_or_default(),"games":games,"completed":games,"decisions_recorded":expected},
        "sources":sources,"outputs":outputs,"records":total,"usable_records":usable,"tied_max_records":tied,"empty_visit_records":empty,
        "target_entropy_before_mean":if usable==0{0.0}else{hbefore/usable as f64},"target_entropy_after_mean":if usable==0{0.0}else{hafter/usable as f64},
        "invariance":{"non_visit_bytes_exact":true,"redecoded_fields_exact":true,"game_ids_preserved":true,"record_order_preserved":true,"source_decisions_matched":true},
        "engine":lorcana_planner::record::engine_identity(),"command":std::env::args().collect::<Vec<_>>(),
        "limitations":["Target sharpening is an objective change, not evidence that the teacher's maximum is optimal.","Derived visit values are target weights, not claimed search visit counts.","The original self-play corpus remains unchanged."]});
    std::fs::write(o.out.join("manifest.json"),serde_json::to_vec_pretty(&manifest).unwrap()).unwrap_or_else(|e|fail(&e.to_string()));println!("{manifest}");
}

#[cfg(test)]
mod tests{
    use super::*;
    use lorcana_planner::cardnet::{MoveObs,KnownCard,Pending,Pick,NO_CARD,NO_ENTITY,NO_ABILITY};
    use lorcana_planner::cardnet::obs::{Observer,N_SCALARS};
    #[test]
    fn ties_keep_uniform_support_without_arbitrary_first_choice(){assert_eq!(argmax_set(&[7,9,9,2]),vec![0,1,1,0]);assert_eq!(argmax_set(&[3,9,2]),vec![0,1,0]);assert_eq!(argmax_set(&[0,0]),vec![0,0]);assert_eq!(argmax_set(&[]),Vec::<u16>::new());}
    #[test]
    fn only_visit_bytes_change_in_a_complete_record(){
        let mut obs=Observer::empty();obs.scalars.resize(N_SCALARS,0.0);obs.scalars[3]=0.75;obs.zones[0]=vec![1,1,2];
        obs.known.push(KnownCard{card:1,mine:true,zones:1,position:2,entity:NO_ENTITY});
        let p=Pending{card:1,ability:NO_ABILITY,keyword:0,mine:true,source:NO_ENTITY,subject:2,subject_entity:NO_ENTITY};obs.pending.push(p.clone());obs.resolving=Some(p);
        obs.picked.push(Pick{order:2,role:3,card:1,entity:NO_ENTITY});
        let a=MoveObs{kind:0,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![0.0;135]};let mut b=a.clone();b.kind=1;b.nums[4]=0.5;
        let source=record::ObsRecord{game:123456,ply:17,mover:1,legal:2,root_value:-0.375,z:1.0,played:1,origin:record::Origin::SelfPlay,obs,moves:vec![a,b],visits:vec![7,11]};
        let raw=record::encode(&source);let (new,ties,_,after)=transform(&raw).unwrap();let mut decoded=record::decode(&new).unwrap();assert_eq!(decoded.visits,vec![0,1]);assert_eq!(ties,1);assert_eq!(after,Some(0.0));decoded.visits=source.visits.clone();assert_eq!(decoded,source);
        let offsets=visit_offsets(&raw).unwrap();let changed:Vec<_>=raw.iter().zip(&new).enumerate().filter(|(_, (a,b))|a!=b).map(|(i,_)|i).collect();assert!(changed.iter().all(|i|offsets.iter().any(|o|*i==*o||*i==*o+1)));
    }
}
