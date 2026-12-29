// First migration slice: native Telegram bot commands.
// Deliberately staged: /broadcast and the existing Mini App are NOT migrated yet.
import { api, db } from 'sdk';
import { subscribers } from '../schema.js';

function validPrivateMessage(message) {
  return Boolean(
    message?.chat?.type === 'private' &&
    Number.isSafeInteger(message.chat.id) &&
    message.from?.id === message.chat.id &&
    !message.from.is_bot
  );
}

export default async function (message) {
  if (!validPrivateMessage(message)) return;
  const chatId = message.chat.id;
  const text = typeof message.text === 'string' ? message.text.trim() : '';
  const command = text.split(/\s+/, 1)[0].split('@', 1)[0].toLowerCase();

  if (command === '/start') {
    // Never silently re-subscribe a person who explicitly opted out.
    await db.insert(subscribers)
      .values({ chatId, enabled: true })
      .onConflictDoNothing({ target: subscribers.chatId })
      .run();
    await api.sendMessage({
      chat_id: chatId,
      text: '♟ Chessgame\nПеренос шахматной Mini App на Telegram Serverless в процессе. Уведомления: /subscribe и /unsubscribe.',
    });
    return;
  }

  if (command === '/subscribe' || command === '/unsubscribe') {
    const enabled = command === '/subscribe';
    await db.insert(subscribers)
      .values({ chatId, enabled })
      .onConflictDoUpdate({
        target: subscribers.chatId,
        set: { enabled },
      })
      .run();
    await api.sendMessage({
      chat_id: chatId,
      text: enabled
        ? 'Новости Chessgame включены. Отключить: /unsubscribe'
        : 'Новости Chessgame отключены. Включить: /subscribe',
    });
    return;
  }

  if (command === '/broadcast' || command.startsWith('/broadcast')) {
    // Never accept a broadcast until the owner-only approval and delivery
    // workflow has been migrated and tested.
    await api.sendMessage({
      chat_id: chatId,
      text: 'Функция рассылок пока не перенесена. Действующую /broadcast не отключайте.',
    });
  }
}
