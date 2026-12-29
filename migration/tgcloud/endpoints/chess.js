import {admin} from '../lib/admin.js';
import {demo,profileFor,newRoom,joinRoom,roomAction,ownRooms,active,watch,watchList,fail,OWNER} from '../lib/game.js';
import {replay,uci} from '../lib/rules.js';
import {dashboard,publicProfile,friends,friendship,puzzleList,puzzleAction,notificationStats} from '../lib/social.js';
import {earned,ratings,leaders,leagues} from '../lib/competition.js';
import {api} from 'sdk';
import {startRun,runAction,records} from '../lib/challenges.js';

export default async function(input,ctx){
  if(!input||typeof input.path!=='string'||input.path.length>256||input.path.includes('?'))fail('Invalid route');
  const p=await profileFor(ctx),path=input.path, data=input.data||{};
  if(typeof data!=='object'||Array.isArray(data))fail('Invalid request');
  if(path==='auth'){
    const b=replay([]).b,me=await api.getMe();
    return {name:p.name,avatar:p.avatar,telegram:true,admin:p.player===OWNER,earned:await earned(p.player),audio_scope:p.code,bot_username:me.username||'',
      opening:{fen:b.fen(),legal:b.moves({verbose:true}).map(uci)},migration:true};
  }
  if(path==='new')return newRoom(p,data);
  if(path==='join')return joinRoom(p,data.id);
  if(path==='active')return {id:(await active(p))?.id||null};
  if(path==='history')return {games:(await ownRooms(p.player)).map(r=>({id:r.id,white:r.white_name,black:r.black_name,
    mode:r.mode,result:r.result,plies:r.line.length,assisted:!!r.assisted,grandmaster:false}))};
  if(path==='dashboard')return dashboard(p);
  if(path==='ratings')return ratings(p.player);
  if(path==='leaders')return leaders(p.player,input.query);
  if(path==='leagues')return leagues(p.player);
  if(path==='profile')return publicProfile(p);
  if(path==='friends')return friends(p);
  if(path==='friends/request')return friendship(p,'','request',data);
  if(path==='puzzles')return puzzleList(p);
  if(path==='challenges/start')return startRun(p,data);
  if(path==='challenges/records')return records(p);
  if(path==='watch')return watchList(p);
  if(path==='admin/notifications')return notificationStats(p);
  if(path.startsWith('admin/')&&p.player!==OWNER)fail('Нет доступа','FORBIDDEN');
  const parts=path.split('/');
  if(path==='admin/auto/start')return demo(p,data);
  if(path==='admin/bot/reconnect')return {message:'Telegram API доступен',bot:(await api.getMe()).username};
  if(parts[0]==='admin'&&parts.length===4&&((parts[1]==='auto'&&parts[3]==='step')||
    (parts[1]==='room'&&['hint','win-test'].includes(parts[3]))))return roomAction(p,parts[2],parts[3],data);
  if(path.startsWith('admin/'))return admin(p,path,data,input.query);
  if(parts[0]==='room'&&parts.length===3&&['step','win-test','hint'].includes(parts[2]))fail('Нет доступа','FORBIDDEN');
  if(parts[0]==='room'&&parts.length===4&&['analysis/move','analysis/deep','retry/move','coach/consent'].includes(parts.slice(2).join('/')))
    return roomAction(p,parts[1],parts.slice(2).join('/'),data);
  if(parts[0]==='room'&&parts[2]==='retry'&&parts.length===3)return roomAction(p,parts[1],'retry',{ply:Number(input.query?.ply)});
  if(parts[0]==='room'&&parts.length>=2&&parts.length<=3)return roomAction(p,parts[1],parts[2]||'get',data);
  if(parts[0]==='challenges'&&parts.length>=2&&parts.length<=3)return runAction(p,parts[1],parts[2]||'get',data);
  if(parts[0]==='watch'&&parts.length===2)return watch(p,parts[1]);
  if(parts[0]==='friends'&&(parts.length===2||parts[2]==='action'&&parts.length===3))return friendship(p,parts[1],parts.length===2?'profile':'action',data);
  if(parts[0]==='puzzles'&&parts.length===3)return puzzleAction(p,parts[1],parts[2],data);
  fail('Функция ещё не перенесена в Telegram Serverless','NOT_MIGRATED');
}
