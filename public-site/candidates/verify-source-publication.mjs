// Local-only verifier, never outputs source rows or exception messages.
import {openSync,readSync,fstatSync,closeSync} from "node:fs";
import {genericReader} from "../dist/generic-reader.mjs";
import {publicationGate} from "./source-publication-gate.mjs";

function readBounded(path){
 const fd=openSync(path,"r");
 try{
  if(!fstatSync(fd).isFile())throw Error("NOT_REGULAR_FILE");
  const data=Buffer.alloc(genericReader.maxBytes+1);
  let size=0;
  while(size<data.length){
   const n=readSync(fd,data,size,data.length-size,null);
   if(!n)break;
   size+=n;
  }
  if(size===0||size>genericReader.maxBytes)throw Error("SIZE");
  return new TextDecoder("utf-8",{fatal:true}).decode(data.subarray(0,size));
 }finally{closeSync(fd);}
}
try{
 const [id,next,previous,...extra]=process.argv.slice(2);
 if(!id||!next||extra.length)throw Error("ARGUMENTS");
 const receipt=publicationGate.verify(id,readBounded(next),previous?readBounded(previous):null);
 process.stdout.write(JSON.stringify(receipt)+"\n");
}catch(error){
 const codes=new Set(["STALE_CANDIDATE","OUT_OF_ORDER","COUNT_DROP","BATCH_LOT_DROP","SIZE","SCHEMA","FUTURE","EVIDENCE","RECORD","UNKNOWN_SOURCE","NOT_REGULAR_FILE","TIME","DATE","FORECAST","LEASE","LOCATOR","DUPLICATE_LOCATOR","DUPLICATE_KEY","EVIDENCE_COUNT","ARGUMENTS"]);
 process.stdout.write(JSON.stringify({status:"REJECTED",reason:codes.has(error?.message)?error.message:"INVALID_INPUT_OR_IO"})+"\n");
 process.exitCode=1;
}
