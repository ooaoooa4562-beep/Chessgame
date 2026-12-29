// TGCloud migration prototype. Do not overwrite production schema without review.
import { table, integer } from 'sdk/db';

export const subscribers = table('chess_subscribers', {
  chatId: integer('chat_id').primaryKey(),
  enabled: integer('enabled', { mode: 'boolean' }).notNull().default(true),
});
