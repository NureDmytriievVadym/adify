import { browser } from '$app/env';
import { fetchReportedChat } from '#lib/moderation/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params, parent }) => {
  if (!browser) return { reportId: params.id, chat: null };
  await parent();
  return { reportId: params.id, chat: await fetchReportedChat(params.id) };
};
