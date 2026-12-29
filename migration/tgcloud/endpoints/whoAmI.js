// A safe proof of Mini App authentication using verified TGCloud init data.
// Not a replacement for /api/auth or the rest of the Chessgame API.
import { EndpointError } from 'sdk';

export default async function (_input, ctx) {
  const user = ctx?.initData?.user;
  if (!user || !Number.isSafeInteger(user.id)) {
    throw new EndpointError('Telegram authentication required', { code: 'UNAUTHORIZED' });
  }
  return {
    player: 'tg:' + user.id,
    name: [user.first_name, user.last_name].filter(Boolean).join(' ') || 'Игрок',
    language: user.language_code || 'ru',
  };
}

