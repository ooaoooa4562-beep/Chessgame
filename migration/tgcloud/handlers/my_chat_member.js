import {db} from 'sdk';
import {sql} from 'sdk/db';
export default async function(event){
  const id=event?.chat?.id, status=event?.new_chat_member?.status;
  if(event?.chat?.type!=='private'||!Number.isSafeInteger(id)||id<=0||!['kicked','member'].includes(status))return;
  // Record reachability separately; never change opt-out on unblock.
  await db.run(sql`UPDATE chess_subscribers SET blocked=${status==='kicked'?1:0} WHERE chat_id=${id}`);
}
