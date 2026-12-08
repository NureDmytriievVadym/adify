import { browser } from '$app/env';
import { redirect } from '@sveltejs/kit';
import { restoreSession, session } from '#lib/accounts/session.svelte.ts';
import { canModerate } from '#lib/moderation/api.ts';
import type { LayoutLoad } from './$types';

const userRoute =
  /^\/(?:chats|orders|how-it-works)(?:\/|$)|^\/listings\/(?:mine|new|[^/]+\/edit)(?:\/|$)/;

export const load: LayoutLoad = async ({ url }) => {
  if (browser && userRoute.test(url.pathname)) {
    await restoreSession();
    if (canModerate(session.account?.role)) redirect(303, '/reports');
  }
};
