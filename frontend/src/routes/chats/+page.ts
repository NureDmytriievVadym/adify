import { loadForAccount } from '#lib/accounts/session.svelte.ts';
import { fetchChats } from '#lib/chats/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, depends }) => {
  depends('app:chats');
  return { loaded: await loadForAccount(() => fetchChats(fetch)) };
};
