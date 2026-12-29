import {api,db,EndpointError} from 'sdk';
import {restore} from '../lib/importer.js';
import {target} from '../lib/target.js';

export default async function(input,ctx){
  if(ctx?.initData?.user?.id!==8261666607||ctx.initData.user.is_bot)
    throw new EndpointError('Только владелец',{code:'FORBIDDEN'});
  const me=await api.getMe();
  if(!Number.isSafeInteger(target)||target<=0||target===8895800324||me.id!==target)
    throw new EndpointError('Проверь тестового бота',{code:'WRONG_BOT'});
  if(input?.action==='identify')return {id:me.id,username:me.username};
  try{return await restore(db,input)}
  catch{throw new EndpointError('Проверка не прошла. Проверь файл, целевую базу и статус импорта.',{code:'TRANSFER_CONFLICT'})}
}
