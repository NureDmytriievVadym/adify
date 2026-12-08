import { loadForAccount } from '#lib/accounts/session.svelte.ts';
import { fetchChat } from '#lib/chats/api.ts';
import { fetchChatOrders } from '#lib/orders/api.ts';
import { recordUuid } from '#lib/routing/record-paths.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params, fetch }) => {
  const id = recordUuid(params.id);
  return {
    loaded: await loadForAccount(async () => {
      const [chat, orders] = await Promise.all([fetchChat(id, fetch), fetchChatOrders(id, fetch)]);
      return { chat, orders };
    }),
  };
};
