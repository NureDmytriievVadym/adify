import { browser } from '$app/env';
import { restoreSession, session } from '#lib/accounts/session.svelte.ts';
import { fetchListings } from '#lib/listings/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch }) => {
  if (!browser) return { accountId: null, result: null };

  await restoreSession();
  const accountId = session.account?.id ?? null;
  const result = accountId ? await fetchListings({ mine: true }, fetch) : null;
  return { accountId, result };
};
