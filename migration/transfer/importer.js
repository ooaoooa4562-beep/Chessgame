import {layout,keys} from './layout.js';

// Used only in a separate restore project. The live application has no upload API.
// The schema is fixed and the input supplies only bound values, never SQL or identifiers.
const ensure=(condition,message)=>{if(!condition)throw Error(message)};
const manifestOf=m=>JSON.stringify({version:1,batch:m.batch,counts:keys.map(k=>m.counts[k])});
export function batches(data){
  const chunks=[];
  for(const table of keys){
    const rows=data.tables[table];
    for(let start=0;start<rows.length;start+=10)chunks.push({table,rows:rows.slice(start,start+10)});
  }
  return chunks;
}
export async function restore(db,input){
  const {action,manifest:m}=input;
  ensure(m&&/^[0-9a-f]{64}$/.test(m.batch)&&keys.every(k=>Number.isSafeInteger(m.counts?.[k])&&m.counts[k]>=0),'Invalid manifest');
  const plan=manifestOf(m);
  const total=keys.reduce((sum,k)=>sum+Math.ceil(m.counts[k]/10),0);
  ensure(total&&total<10000,'Invalid size');
  const state=()=>db.get('SELECT * FROM chess_transfer WHERE id=1',{});
  if(action==='open'){
    const empty=[...keys,'events'].map(k=>'NOT EXISTS(SELECT 1 FROM chess_'+k+')').join(' AND ');
    await db.run('INSERT INTO chess_transfer(id,manifest,cursor,complete) SELECT 1,:plan,0,0 WHERE '+empty+' ON CONFLICT(id) DO NOTHING',{':plan':plan});
  }
  const session=await state();
  ensure(session&&session.manifest===plan,'Destination is not empty or belongs to another transfer');
  if(action==='open')return {cursor:session.cursor,complete:!!session.complete};
  ensure(!session.complete,'Transfer sealed');
  const cursor=session.cursor;
  if(action==='seal'){
    ensure(cursor===total,'Missing chunks');
    const tests=keys.map(k=>'(SELECT count(*) FROM chess_'+k+')='+m.counts[k]);
    tests.push('NOT EXISTS(SELECT 1 FROM chess_events)','NOT EXISTS(SELECT 1 FROM chess_broadcasts WHERE status<>\'archived\')',
      'NOT EXISTS(SELECT 1 FROM chess_rooms WHERE result=\'\')');
    const r=await db.run('UPDATE chess_transfer SET complete=1 WHERE id=1 AND complete=0 AND cursor=:n AND '+tests.join(' AND '),{':n':total});
    ensure(r.rowsAffected===1,'Reconciliation failed');
    return {cursor,complete:true};
  }
  ensure(action==='append'&&input.cursor===cursor&&cursor<total,'Stale chunk');
  let i=cursor;
  const k=keys.find(key=>{
    const chunks=Math.ceil(m.counts[key]/10);
    if(i<chunks)return true;
    i-=chunks;return false;
  });
  const fields=layout[k].split(' '),rows=input.rows;
  ensure(input.table===k&&Array.isArray(rows)&&rows.length===Math.min(10,m.counts[k]-i*10),'Incorrect chunk');
  ensure(rows.every(r=>Array.isArray(r)&&r.length===fields.length&&r.every(x=>typeof x==='string'||Number.isSafeInteger(x))),'Invalid row');
  const args={':payload':JSON.stringify(rows),':cursor':cursor};
  const values=fields.map((_,n)=>"json_extract(j.value,'$["+n+"]')");
  const equal=fields.map((f,n)=>'t.'+f+' IS '+values[n]).join(' AND ');
  const table='chess_'+k;
  // A failed request can be retried with the same bytes. No previous row is overwritten.
  await db.run('INSERT INTO '+table+'('+fields.join(',')+') SELECT '+values.join(',')+
    ' FROM json_each(:payload) j WHERE EXISTS(SELECT 1 FROM chess_transfer WHERE id=1 AND cursor=:cursor AND complete=0) ON CONFLICT DO NOTHING',args);
  const advanced=await db.run('UPDATE chess_transfer SET cursor=cursor+1 WHERE id=1 AND cursor=:cursor AND complete=0'+
    ' AND NOT EXISTS(SELECT 1 FROM json_each(:payload) j WHERE NOT EXISTS(SELECT 1 FROM '+table+' t WHERE '+equal+'))'+
    ' AND (SELECT count(*) FROM '+table+')='+(i*10+rows.length),args);
  ensure(advanced.rowsAffected===1,'Chunk conflict or wrong row count');
  return {cursor:cursor+1,complete:false};
}
