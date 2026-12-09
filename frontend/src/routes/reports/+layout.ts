import { browser } from '$app/env';
import { error, redirect } from '@sveltejs/kit';
import { restoreSession, session } from '#lib/accounts/session.svelte.ts';
import { canModerate } from '#lib/moderation/api.ts';
import type { LayoutLoad } from './$types';
import './reports.css';

export const load: LayoutLoad = async ({ url }) => {
  if (!browser) return;
  await restoreSession();
  if (!session.account) {
    redirect(303, `/sign-in?next=${encodeURIComponent(url.pathname + url.search)}`);
  }
  if (!canModerate(session.account.role)) error(403, 'Moderation access required.');
};
