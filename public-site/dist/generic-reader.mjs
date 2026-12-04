// Strict reader for the current or-source-ingestion-v1 source projections.
function buildReader(){
 const configs=Object.freeze({
  "taichung-social":Object.freeze({agency:"臺中市政府社會局",dataset:"https://data.gov.tw/dataset/177096",kind:"forecast",year:115}),
  "taichung-land":Object.freeze({agency:"臺中市政府地政局",dataset:"https://data.gov.tw/dataset/176876",kind:"forecast",year:115}),
  "fnp-lease":Object.freeze({agency:"財政部國有財產署",dataset:"https://data.gov.tw/dataset/9656",kind:"lease"}),
  "taisugar-landscape":Object.freeze({agency:"台灣糖業股份有限公司",dataset:"https://data.gov.tw/dataset/169062",kind:"asset_tender"}),
  "twport-hq":Object.freeze({agency:"臺灣港務股份有限公司",dataset:"https://data.gov.tw/dataset/10193",kind:"tender_notice"})
 });
 const maxBytes=900000, maxRows=10000, hour=3600000;
 const require=(ok,code)=>{if(!ok)throw Error(code)};
 const exact=(v,keys)=>v!==null&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));
 const integer=(v,min,max)=>Number.isInteger(v)&&v>=min&&v<=max;
 const label=(v,max=500)=>typeof v==="string"&&v.trim()===v&&v.length>0&&[...v].length<=max&&!/[\p{C}\u2028\u2029]/u.test(v);
 function byteLength(s){let n=0;for(const c of s){const x=c.codePointAt(0);n+=x<128?1:x<2048?2:x<65536?3:4;}return n;}
 function day(v){require(typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v),"DATE");const t=Date.parse(v+"T00:00:00Z");require(Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===v,"DATE");return t;}
 function stamp(v){
  require(typeof v==="string","TIME");const m=/^(\d{4}-\d{2}-\d{2})T([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,6}))?\+00:00$/.exec(v);
  require(m,"TIME");const ms=day(m[1])+Number(m[2])*hour+Number(m[3])*60000+Number(m[4])*1000+Number((m[5]||"").padEnd(6,"0"))/1000;
  return ms;
 }
 function rejectKeys(raw){const stack=[];for(const [t] of raw.matchAll(/"(?:[^"\\]|\\[\s\S])*"|[{}\[\]:,]/g)){const top=stack.at(-1);if(t==="{")stack.push({keys:new Set(),key:true});else if(t==="[")stack.push(null);else if(t==="}"||t==="]")stack.pop();else if(t===","&&top)top.key=true;else if(t[0]==='"'&&top?.key){const key=JSON.parse(t);require(!top.keys.has(key),"DUPLICATE_KEY");top.keys.add(key);top.key=false;}}}
 function validate(raw,id,now=Date.now()){
  require(Object.hasOwn(configs,id),"UNKNOWN_SOURCE");const c=configs[id];
  require(typeof raw==="string"&&raw.length>0&&raw.length<=maxBytes&&byteLength(raw)<=maxBytes&&Number.isFinite(now),"SIZE");
  const d=JSON.parse(raw);rejectKeys(raw);
  require(exact(d,["schema","source","dataset","license","observedAt","sha256","rows"])&&d.schema==="or-source-ingestion-v1"&&d.source===id&&d.dataset===c.dataset&&d.license==="https://data.gov.tw/license"&&typeof d.sha256==="string"&&/^[a-f0-9]{64}$/.test(d.sha256)&&Array.isArray(d.rows)&&d.rows.length>0&&d.rows.length<=maxRows,"SCHEMA");
  const observed=stamp(d.observedAt);require(observed<=now,"FUTURE");
  const ids=new Set(),locators=new Set();
  let evidenceCount=0;
  for(const item of d.rows){
   require(exact(item,["record","evidence"])&&Array.isArray(item.evidence)&&item.evidence.length>0,"RECORD");
   const r=item.record;
   const fields=c.kind==="forecast"?["id","title","agency","category","plannedMonths","url","kind"]:c.kind==="lease"?["id","agency","title","postedDate","openingDate","lots","stoppedLots","url","kind"]:c.kind==="asset_tender"?["id","caseId","round","title","agency","postedDate","deadlineDate","url","kind"]:["id","title","agency","postedDate","noticeStartDate","noticeEndDate","url","kind"];
   require(exact(r,fields)&&label(r.id)&&label(r.title)&&r.agency===c.agency&&r.kind===c.kind&&!ids.has(r.id),"RECORD");
   ids.add(r.id);
   if(c.kind==="forecast"){
    require(/^[0-9]{1,12}$/.test(r.id)&&["工程","財物","勞務","工程類","財物類","勞務類"].includes(r.category)&&r.url===c.dataset&&Array.isArray(r.plannedMonths)&&r.plannedMonths.length<=12&&r.plannedMonths.every((m,i)=>integer(m,1,12)&&(i===0||m>r.plannedMonths[i-1])),"FORECAST");
   }else if(c.kind==="lease"){
    require(day(r.openingDate)>=day(r.postedDate)&&integer(r.lots,1,maxRows)&&integer(r.stoppedLots,0,r.lots)&&typeof r.url==="string"&&r.url.length<=2000&&/^https:\/\/esvc\.fnp\.gov\.tw\/download(?:\?[^\s#\\\p{C}]*)?$/u.test(r.url),"LEASE");
   }else if(c.kind==="asset_tender"){
    require(/^[0-9]{1,16}$/.test(r.id)&&label(r.caseId,80)&&integer(r.round,1,1000)&&day(r.deadlineDate)>=day(r.postedDate)&&r.url==="https://www.taisugar.com.tw/chinese/tender_detail.aspx?sn="+r.id+"&k=3&n=10104","ASSET_TENDER");
   }else{
    day(r.postedDate);require(/^[1-9][0-9]{0,8}$/.test(r.id)&&!/[<>]/.test(r.title)&&day(r.noticeEndDate)>=day(r.noticeStartDate)&&r.url==="https://www.twport.com.tw/zh-tw/news/Announcement?a=104&id="+r.id,"TWPORT_NOTICE");
   }
   for(const e of item.evidence){
    require(exact(e,["source","locator","observedAt","sha256"])&&e.source===id&&e.observedAt===d.observedAt&&e.sha256===d.sha256,"EVIDENCE");
    require(c.kind==="lease"?e.locator===r.id:integer(e.locator,id==="taichung-land"?2:1,100000),"LOCATOR");
    require(!locators.has(e.locator),"DUPLICATE_LOCATOR");locators.add(e.locator);
    require(++evidenceCount<=maxRows,"EVIDENCE_COUNT");
   }
  }
  return {snapshot:d,observed};
 }
 function canReplace(next,old){return !old||(next.observed>=old.observed&&(next.observed>old.observed||JSON.stringify(next.snapshot)===JSON.stringify(old.snapshot)));}
 function matches(value,query){require(typeof query==="string"&&query.length<=200,"QUERY");const norm=v=>v.normalize("NFKC").toLowerCase();const terms=norm(query).trim().split(/\s+/).filter(Boolean);return value.snapshot.rows.filter(({record:r})=>terms.every(t=>norm([r.title,r.agency,r.caseId||"",r.category||"",r.kind==="lease"?"標租":r.kind==="asset_tender"?"景觀植栽招標":r.kind==="tender_notice"?"港務總公司招標公告":"採購規劃"].join(" ")).includes(t)));}
 function stale(value,now=Date.now()){return now-value.observed>=48*hour;}
 function createLoader(id,{read,storage,clock=Date.now}){
  require(Object.hasOwn(configs,id)&&typeof read==="function","UNKNOWN_SOURCE");const key="opportunity-radar.generic.v1."+id;let current=null,inFlight=null;
  function restore(){try{const raw=storage?.getItem(key);if(raw!=null){const next=validate(raw,id,clock());if(canReplace(next,current))current=next;}}catch{}}
  function status(problem){return {value:current,problem,stale:current?stale(current,clock()):null};}
  async function run(){restore();try{const raw=await read(id);const next=validate(raw,id,clock());restore();require(canReplace(next,current),"ROLLBACK");current=next;try{storage?.setItem(key,raw);}catch{}return status(null);}catch{return status(current?"last-good":"unavailable");}}
  return {load(){if(!inFlight)inFlight=run().finally(()=>{inFlight=null;});return inFlight;}};
 }
 return {configs,validate,canReplace,matches,stale,createLoader,maxBytes};
}
export const genericReader=buildReader();
