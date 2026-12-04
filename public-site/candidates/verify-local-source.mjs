import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {reader} from '../dist/tainan-reader.mjs';
import {validatePlan,stalePlan} from '../dist/taichung-reader.mjs';
import {publicationGate} from './source-publication-gate.mjs';
const [id,nextPath,oldPath]=process.argv.slice(2);
const read=p=>new TextDecoder('utf-8',{fatal:true}).decode(readFileSync(p));
const nextRaw=read(nextPath),oldRaw=read(oldPath);
if(id==='tainan'){
 const next=reader.validate(nextRaw),old=reader.validate(oldRaw);
 assert.ok(!next.stale&&reader.canReplace(next,old));
 assert.ok(Date.parse(next.snapshot.generated_at)>Date.parse(old.snapshot.generated_at));
}else if(id==='taichung-plan'){
 const next=validatePlan(nextRaw),old=validatePlan(oldRaw);
 assert.deepEqual(Object.keys(next).sort(),['observedAt','rows','schema','sha256']);
 for(const row of next.rows)assert.deepEqual(Object.keys(row).sort(),['kind','months','number','title']);
 assert.ok(!stalePlan(next)&&Date.parse(next.observedAt)>Date.parse(old.observedAt)&&next.rows.length>=old.rows.length);
}else{
 publicationGate.verify(id,nextRaw,oldRaw);
}
console.log('LOCAL_READER_VERIFIED '+id);
