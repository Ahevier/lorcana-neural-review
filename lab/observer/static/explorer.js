/* Presentation-only links to saved experiments. Never sends training input. */
let savedExplorerRun='';
const savedExplorerCache=new Map();
function renderSavedDeckExplorer(parent,current=state.detail){
 const section=panel('Follow a deck’s history','Select a saved discovery experiment to inspect its real deck families and head-to-head results.','DECK EVOLUTION');
 const choices=state.runs.filter(r=>r.kind==='meta_league');
 if(!choices.length){empty(section,'No deck-search records are available','A recorded deck population and its parent IDs are needed for this view.');parent.append(section);return;}
 const own=current?.run?.kind==='meta_league'?current.run.id:null;
 if(!choices.some(r=>r.id===savedExplorerRun))savedExplorerRun=own||(choices.some(r=>r.id==='league-az-20261122')?'league-az-20261122':choices[0].id);
 const controls=el('div',null,'filterbar'),body=el('div');let selection=0;
 select(controls,'Saved experiment',choices.map(r=>({value:r.id,label:r.id})),savedExplorerRun,value=>{savedExplorerRun=value;void load(value);});
 section.append(controls,body);parent.append(section);
 async function load(id){
  const version=++selection;body.replaceChildren(el('p','Reading saved deck families and matchups…','subtle'));
  try{
   let data=current?.run?.id===id?current:savedExplorerCache.get(id);
   if(!data){data=await get('/api/run?id='+encodeURIComponent(id));if(data.run?.status==='completed')savedExplorerCache.set(id,data);}
   if(version!==selection||!body.isConnected)return;
   body.replaceChildren();
   const source=el('div',null,'notice-card'),judge=data.meta?.judge?.name||data.meta?.judge?.id||data.run?.pilot_id;
   source.append(el('strong','Source: '+id),el('p',`${fmt(arr(data.decks).length)} recorded lists · ${fmt(arr(data.matchups).length)} measured matchups${judge?' · judging bot '+judge:''}`));
   if(id!==state.run)source.append(el('p','These are saved discovery results from this experiment. They are separate from the current CardNet training and comparison.','subtle'));
   body.append(source);renderDeckEvolution(body,data);
  }catch(error){if(version!==selection||!body.isConnected)return;body.replaceChildren();empty(body,'Saved deck records could not be loaded',error.message);}
 }
 void load(savedExplorerRun);
}

function renderVisualShortcuts(parent){
 const box=panel('Watch decisions. Follow decks.','Open saved positions to compare checkpoint decisions, or explore the ancestry and matchups of evolved decks.','EXPLORE THE EVIDENCE');
 const row=el('div',null,'cardnet-history-links');
 row.append(button('Watch a learning moment',()=>switchTab('watch'),'button dark'),button('Explore deck families and matchups',()=>switchTab('decks'),'button dark'));
 box.append(row);parent.append(box);
}
