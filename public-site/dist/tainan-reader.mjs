// Isolated read-only candidate. No network or storage.
function makeReader(){
 const labels={engineering:"工程",goods:"財物",services:"勞務"},ids=Object.keys(labels);
 const sections={engineering:"4960",goods:"4961",services:"4962"};
 const endpoints={engineering:"84c8d48c-ebe9-45aa-bc17-a47b41cdaa93",goods:"39b5f06f-f8c2-405c-9b19-0edafdf4b987",services:"5146cb03-3886-4db9-8c4d-8acefd659cca"};
 const maxBytes=900000, meta="https://data.gov.tw/dataset/178031";
 const need=(ok,code)=>{if(!ok)throw Error(code)};
 const exact=(v,keys)=>v!==null&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));
 const int=(v,min,max)=>Number.isInteger(v)&&v>=min&&v<=max;
 const label=(v,max)=>typeof v==="string"&&v.trim()&&[...v].length<=max&&!/[\p{C}\u2028\u2029]/u.test(v);
 function bytes(s){let n=0;for(const c of s){const x=c.codePointAt(0);n+=x<128?1:x<2048?2:x<65536?3:4;}return n;}
 function day(v){need(typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v),"DATE");const t=Date.parse(v+"T00:00:00Z");need(Number.isFinite(t)&&new Date(t).toISOString().slice(0,10)===v,"DATE");return t;}
 function time(v){need(typeof v==="string"&&/^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?\+08:00$/.test(v),"TIME");day(v.slice(0,10));const t=Date.parse(v);need(Number.isFinite(t),"TIME");return t;}
 function rejectDuplicateKeys(raw){const stack=[];for(const [token] of raw.matchAll(/"(?:[^"\\]|\\[\s\S])*"|[{}\[\]:,]/g)){const top=stack.at(-1);if(token==="{")stack.push({keys:new Set(),key:true});else if(token==="[")stack.push(null);else if(token==="}"||token==="]")stack.pop();else if(token===","&&top)top.key=true;else if(token[0]==='"'&&top?.key){const k=JSON.parse(token);need(!top.keys.has(k),"DUPLICATE_KEY");top.keys.add(k);top.key=false;}}}
 function validate(raw,now=Date.now()){
  need(typeof raw==="string"&&raw.length>0&&raw.length<=maxBytes&&bytes(raw)<=maxBytes&&Number.isFinite(now),"SIZE_OR_CLOCK");
  const d=JSON.parse(raw);rejectDuplicateKeys(raw);
  need(exact(d,["schema","source","dataset","kind","metadata_url","generated_at","categories","rows"])&&d.schema==="or-tainan-public-v1"&&d.source==="tainan"&&d.dataset==="178031"&&d.kind==="formal_tender_local_sample"&&d.metadata_url===meta&&exact(d.categories,ids)&&Array.isArray(d.rows)&&d.rows.length<=600,"SCHEMA");
  const generated=time(d.generated_at);need(generated<=now,"FUTURE");
  let oldest=Infinity,window;const counts={},positions=new Set(),links=new Set();
  for(const id of ids){
   const g=d.categories[id];
   need(exact(g,["label","credit","observed_from","observed_at","start","end","count","pages"])&&g.label===labels[id]&&g.credit===`臺南市政府研究發展考核委員會｜臺南市政府${labels[id]}採購招標公告資料｜政府資料開放授權條款第 1 版`&&int(g.count,0,200)&&Array.isArray(g.pages)&&g.pages.length>=1&&g.pages.length<=4,"CATEGORY");
   need(day(g.end)-day(g.start)===6*86400000,"WINDOW");const key=g.start+"|"+g.end;need(window===undefined||key===window,"MIXED_WINDOW");window=key;
   const first=time(g.observed_from),last=time(g.observed_at);need(first<=last&&last<=generated,"OBSERVATION");oldest=Math.min(oldest,first);
   let sum=0,previous=first;
   g.pages.forEach((p,i)=>{need(exact(p,["resource_url","observed_at","rows","sha256"])&&int(p.rows,0,50)&&typeof p.sha256==="string"&&/^[0-9a-f]{64}$/.test(p.sha256),"PAGE");
    need(p.resource_url===`https://soa.tainan.gov.tw/Api/Service/Get/${endpoints[id]}?take=50&skip=${i*50}&sdate=${g.start}&edate=${g.end}`,"SOURCE_URL");
    const t=time(p.observed_at);need(t>=previous&&t<=last,"PAGE_TIME");previous=t;need(i===g.pages.length-1?p.rows<50:p.rows===50,"PAGINATION");sum+=p.rows;});
   need(time(g.pages[0].observed_at)===first&&previous===last&&sum===g.count,"PAGE_COUNT");counts[id]=0;
  }
  for(const row of d.rows){
   need(exact(row,["category","title","issuer","day","deadline","attachment_only","link","page","row"])&&ids.includes(row.category)&&label(row.title,500)&&label(row.issuer,160)&&typeof row.attachment_only==="boolean","ROW");
   const g=d.categories[row.category];need(day(row.day)>=day(g.start)&&day(row.day)<=day(g.end),"ROW_DATE");
   if(row.deadline!==null)need(typeof row.deadline==="string"&&/^\d{4}-\d{2}-\d{2} (?:[01]\d|2[0-3]):[0-5]\d$/.test(row.deadline)&&day(row.deadline.slice(0,10))>=day(row.day)&&!row.attachment_only,"DEADLINE");
   const pattern=new RegExp("^https://www\\.tainan\\.gov\\.tw/News_Content2\\.aspx\\?n="+sections[row.category]+"&s=[0-9]{1,16}$");need(typeof row.link==="string"&&pattern.test(row.link)&&!links.has(row.link),"OFFICIAL_LINK");links.add(row.link);
   need(int(row.page,1,g.pages.length)&&int(row.row,1,g.pages[row.page-1].rows),"ROW_POSITION");const pos=[row.category,row.page,row.row].join(":");need(!positions.has(pos),"DUPLICATE_POSITION");positions.add(pos);counts[row.category]++;
  }
  need(ids.every(id=>counts[id]===d.categories[id].count),"ROW_COUNT");return {snapshot:d,oldest,stale:now-oldest>=48*3600000};
 }
 function search(snapshot,query="",category=""){need(typeof query==="string"&&query.length<=200&&(category===""||ids.includes(category)),"QUERY");const norm=v=>v.normalize("NFKC").toLowerCase();const terms=norm(query).trim().split(/\s+/).filter(Boolean);return snapshot.rows.filter(r=>(!category||r.category===category)&&terms.every(t=>norm(r.title+" "+r.issuer).includes(t)));}
 function canReplace(next,old){if(!old)return true;const a=next.snapshot,b=old.snapshot;return time(a.generated_at)>=time(b.generated_at)&&ids.every(k=>time(a.categories[k].observed_from)>=time(b.categories[k].observed_from)&&time(a.categories[k].observed_at)>=time(b.categories[k].observed_at))&&(time(a.generated_at)>time(b.generated_at)||JSON.stringify(a)===JSON.stringify(b));}
 return {validate,search,canReplace,maxBytes,labels};
}
export const reader=makeReader();
