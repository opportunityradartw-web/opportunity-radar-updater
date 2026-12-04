import {genericReader} from "../dist/generic-reader.mjs";
function buildGate(reader){
 function need(ok,code){if(!ok)throw Error(code);}
 function counts(value){
  const rows=value.snapshot.rows, config=reader.configs[value.snapshot.source];
  const metrics={records:rows.length};
  if(config.kind==="lease"){
   metrics.lots=rows.reduce((n,item)=>n+item.record.lots,0);
  }
  return metrics;
 }
 function verify(id,candidateRaw,previousRaw=null,now=Date.now()){
  const candidate=reader.validate(candidateRaw,id,now);
  need(!reader.stale(candidate,now),"STALE_CANDIDATE");
  const nextCounts=counts(candidate);
  if(previousRaw!==null){
   const previous=reader.validate(previousRaw,id,now);
   need(candidate.observed>previous.observed&&reader.canReplace(candidate,previous),"OUT_OF_ORDER");
   const oldCounts=counts(previous);
   need(Object.keys(oldCounts).every(key=>nextCounts[key]>=oldCounts[key]),"COUNT_DROP");
   if(reader.configs[id].kind==="lease"){
    const priorLots=new Map(previous.snapshot.rows.map(({record:r})=>[r.id,r.lots]));
    need(candidate.snapshot.rows.every(({record:r})=>!priorLots.has(r.id)||r.lots>=priorLots.get(r.id)),"BATCH_LOT_DROP");
   }
  }
  return {status:"VERIFIED",source:id,counts:nextCounts};
 }
 return {verify};
}
export const publicationGate=buildGate(genericReader);
