import { browser } from '$app/env';
import { fetchPublicAccount } from '#lib/accounts/public.ts';
import { fetchListings } from '#lib/listings/api.ts';
import { fetchPublicReviews } from '#lib/reviews/api.ts';
import type { LayoutLoad } from './$types';

export const load: LayoutLoad = async ({ params, fetch }) => {
  // The public API address is configured for the browser and may be unreachable from SSR.
  if (!browser) return { profileData: null, profileError: null };

  const profile = await fetchPublicAccount(params.id, fetch);
  if (!profile.ok) return { profileData: null, profileError: profile.message };

  const accountId = profile.value.id;
  const [reviews, listings] = await Promise.all([
    fetchPublicReviews(accountId, fetch),
    fetchListings({ ownerId: accountId, limit: 50 }, fetch),
  ]);

  return { profileData: { account: profile.value, reviews, listings }, profileError: null };
};
