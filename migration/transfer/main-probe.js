// Temporary CLI task. No updates, messages, enqueues or writes to the database.
import {api,db} from 'sdk';
import {sql} from 'sdk/db';
import {replay,category} from '../lib/PROBE_NAME/rules.js';
import {eloDelta} from '../lib/PROBE_NAME/competition.js';
import {search} from '../lib/PROBE_NAME/engine.js';

export default async function(){
  const me=await api.getMe();
  if(me.id!==8895800324)return 'CHESS_CHECK_WRONG_APP';
  const {b}=replay(['f2f3','e7e5','g2g4']);
  const move=search(b,false)[0].move;
  if(move!=='d8h4'||!replay(['f2f3','e7e5','g2g4',move]).b.isCheckmate())return 'CHESS_CHECK_RULES';
  if(eloDelta(800,800,1)!==16||category(120,2)!=='blitz')return 'CHESS_CHECK_ELO';
  const sample=JSON.stringify([{points:1},{points:3}]);
  const row=await db.get(sql`WITH scores AS (SELECT json_extract(value,'$.points') AS points FROM json_each(${sample})),
    ordered AS (SELECT points,rank() OVER(ORDER BY points DESC) AS pos FROM scores)
    SELECT points FROM ordered WHERE pos=1`);
  if(row?.points!==3)return 'CHESS_CHECK_SQL';
  return 'CHESS_CHECK_OK';
}
