(function(){
 const DB=window.__DB||{};
 function coll(name){const docs=(DB[name]||[]);
  const snap={docs:docs.map(d=>({id:d.id,exists:true,data:()=>d.data})),forEach(f){this.docs.forEach(f);},size:docs.length,docChanges:()=>docs.map(d=>({type:'added',doc:{id:d.id,data:()=>d.data}}))};
  return {onSnapshot(cb){setTimeout(()=>cb(snap),0);return ()=>{};},get:async()=>snap,
   doc(id){const d=docs.find(x=>x.id===id);return {get:async()=>({exists:!!d,data:()=>d&&d.data}),set:async()=>{},delete:async()=>{},onSnapshot(cb){setTimeout(()=>cb({exists:!!d,data:()=>d&&d.data}),0);return()=>{};}};}};}
 window.claude={use:async(k)=>{if(k==='db')return {collection:coll,doc:(p)=>{const [c,i]=p.split('/');return coll(c).doc(i);}};
   if(k==='user')return {id:async()=>'x',can:async()=>false,profiles:async()=>({})}; return null;}};
})();
