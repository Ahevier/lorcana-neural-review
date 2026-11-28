/* Public card definitions and user-authored decks only. No strategy presets. */
(function(root){
  'use strict';
  const normalize=value=>String(value||'').normalize('NFKC').replace(/[–—]/g,'-').replace(/\s+/g,' ').trim().toLowerCase();
  function index(cards){return new Map(cards.map(c=>[c.id,c]));}
  function entries(deck,cards){const byId=index(cards);return Object.entries(deck.cards||{}).filter(([,n])=>Number.isInteger(n)&&n>0).map(([id,count])=>({id,count,card:byId.get(id)}));}
  function summary(deck,cards){
    const rows=entries(deck,cards),total=rows.reduce((n,r)=>n+r.count,0);
    const colors=[...new Set(rows.flatMap(r=>r.card?.colors||[]))];
    const inkable=rows.reduce((n,r)=>n+(r.card?.inkable?r.count:0),0);
    const curve=Array(9).fill(0),errors=[];
    if(total<60)errors.push(`Add ${60-total} more card${60-total===1?'':'s'} to reach 60.`);
    if(colors.length>2)errors.push('A Core deck can contain at most two ink colors.');
    if(rows.some(r=>r.count>4))errors.push('Use at most four copies of each full card name.');
    if(rows.some(r=>!r.card))errors.push('Remove cards that are no longer in this Core catalog.');
    for(const r of rows)if(r.card)curve[Math.min(8,r.card.cost)]+=r.count;
    return {total,colors,inkable,curve,errors,legal:errors.length===0,unique:rows.length};
  }
  function change(deck,id,delta,cards){
    if(!index(cards).has(id)&&!(delta<0&&deck.cards[id]))throw Error('This card is not in the playable Core catalog.');
    const next=structuredClone(deck),count=(next.cards[id]||0)+delta;
    if(!Number.isInteger(count)||count<0||count>4)throw Error('Choose between zero and four copies.');
    if(count)next.cards[id]=count;else delete next.cards[id];
    return next;
  }
  function parse(text,cards){
    const names=new Map(cards.map(c=>[normalize(c.label),c.id])),result={};
    for(const [line,row] of text.split(/\r?\n/).entries()){
      if(!row.trim())continue;
      const m=row.trim().match(/^(\d+)\s*[xX]?\s+(.+)$/);
      if(!m||Number(m[1])<1||Number(m[1])>4)throw Error(`Line ${line+1}: use a count from 1 to 4, then the full card name.`);
      const id=names.get(normalize(m[2]));
      if(!id)throw Error(`Line ${line+1}: not in the playable Core catalog: ${m[2]}`);
      result[id]=(result[id]||0)+Number(m[1]);
      if(result[id]>4)throw Error(`Line ${line+1}: more than four copies of ${m[2]}.`);
    }
    if(!Object.keys(result).length)throw Error('Paste at least one card and its quantity.');
    return result;
  }
  function exportText(deck,cards){return entries(deck,cards).sort((a,b)=>(a.card?.label||a.id).localeCompare(b.card?.label||b.id)).map(r=>`${r.count} ${r.card?.label||r.id}`).join('\n');}
  function filter(cards,filters={}){
    const q=normalize(filters.query);
    let result=cards.filter(c=>(!q||normalize(c.label+' '+c.source_text+' '+(c.classifications||[]).join(' ')).includes(q))&&
      (!filters.colors?.length||c.colors.every(color=>filters.colors.includes(color)))&&
      (!filters.type||(filters.type==='Song'?c.song:c.type===filters.type))&&
      (!filters.cost||(filters.cost==='8+'?c.cost>=8:c.cost===Number(filters.cost)))&&
      (!filters.inkable||c.inkable));
    result.sort(filters.sort==='name'?(a,b)=>a.label.localeCompare(b.label):filters.sort==='cost-desc'?(a,b)=>b.cost-a.cost||a.label.localeCompare(b.label):(a,b)=>a.cost-b.cost||a.label.localeCompare(b.label));
    return result;
  }
  function read(raw,cards){
    try{
      const value=JSON.parse(raw||'null');
      if(value?.version!==1||!Array.isArray(value.decks))return {version:1,decks:[],active:null};
      const decks=value.decks.filter(d=>d&&typeof d.id==='string'&&typeof d.name==='string'&&d.cards&&typeof d.cards==='object').map(d=>({...d,cards:Object.fromEntries(Object.entries(d.cards).filter(([id,n])=>typeof id==='string'&&Number.isInteger(n)&&n>=1&&n<=4))}));
      return {version:1,decks,active:decks.some(d=>d.id===value.active)?value.active:decks[0]?.id||null};
    }catch{return {version:1,decks:[],active:null};}
  }
  const api={normalize,index,entries,summary,change,parse,exportText,filter,read};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  root.DeckModel=api;
})(typeof window!=='undefined'?window:globalThis);
