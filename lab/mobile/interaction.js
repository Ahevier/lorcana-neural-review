/* Pure interaction planning over server-provided legal actions. */
(function(root){
  const api={
    normalize(table){
      const verbs={ink:'Ink',play:'Play',sing:'Sing',shift:'Shift',begin_singing:'Sing together',quest:'Quest',challenge:'Challenge',activate:'Activate',boost:'Boost',move:'Move',resolve:'Resolve ability',resolve_action:'Resolve card'};
      table.actions=table.actions.map(a=>{
        if(a.family)return a;
        const hand=['ink','play','sing','shift','begin_singing'].includes(a.kind);
        const ref=hand?`${a.zone||'hand'}:${a.index}`:a.source!=null?`board:${a.source}`:null;
        // Old servers remain playable without restarting their in-memory games.
        return {...a,source_ref:ref,verb:verbs[a.kind]||a.kind.replace(/^vm_/,'').replaceAll('_',' '),family:JSON.stringify([a.kind,ref,a.effect,a.kind==='resolve'?a.index:null])};
      });
      table.interaction=table.interaction||{mode:'main',required:!!(table.observation.selection||table.observation.pending.length||table.observation.bag.length||table.observation.singing),auto_action:null};
      return root.EffectPresentation?root.EffectPresentation.decorate(table,root.PlayCatalog||{cards:[]}):table;
    },
    group(actions){const groups=new Map();for(const action of actions){const key=action.family||action.kind; if(!groups.has(key))groups.set(key,{key,verb:action.verb||action.kind,kind:action.kind,actions:[]});groups.get(key).actions.push(action);}return [...groups.values()];},
    forCard(actions,ref){return actions.filter(a=>a.source_ref===ref);},
    facet(actions,used=[]){
      for(const key of ['target','source','to_target']){
        if(used.includes(key))continue;
        const candidates=actions.filter(a=>a[key]!=null&&(key!=='source'||['sing','shift'].includes(a.kind)));
        if(candidates.length)return {key,ids:[...new Set(candidates.map(a=>a[key]))]};
      }
      return null;
    },
    pick(actions,key,value){return actions.filter(a=>a[key]===value);},
    forced(table){return table.interaction?.auto_action!=null?table.actions.find(a=>a.id===table.interaction.auto_action):null;},
    canEnd(table){return table.actions.some(a=>a.kind==='end');}
  };
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  root.PlayInteraction=api;
})(typeof window!=='undefined'?window:globalThis);
