import { loadForAccount } from '#lib/accounts/session.svelte.ts';
import { fetchNotifications, notificationsDependency } from '#lib/notifications/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ url, fetch, depends }) => {
  depends(notificationsDependency);
  const requested = Number(url.searchParams.get('page') ?? 1);
  const pageNumber =
    Number.isSafeInteger(requested) && requested > 0 && requested <= 1000000 ? requested : 1;
  return { pageNumber, loaded: await loadForAccount(() => fetchNotifications(pageNumber, fetch)) };
};
