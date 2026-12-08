import { browser } from '$app/env';
import { error } from '@sveltejs/kit';
import { demoListings } from '#lib/demo/marketplace.ts';
import { fetchListing, isListingId } from '#lib/listings/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params, fetch }) => {
  const { slug } = params;
  const demo = demoListings.find((item) => item.slug === slug);
  if (demo) return { demo, listingId: null, listingResult: null };
  if (!isListingId(slug)) error(404, 'This listing could not be found.');

  // The public API address may only be reachable from the browser.
  const listingResult = browser ? await fetchListing(slug, fetch) : null;
  return { demo: null, listingId: slug, listingResult };
};
