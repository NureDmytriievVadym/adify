import { loadForAccount, session } from '#lib/accounts/session.svelte.ts';
import {
  fetchNotifications,
  fetchReportNotifications,
  notificationsDependency,
} from '#lib/notifications/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ url, fetch, depends }) => {
  depends(notificationsDependency);
  const requested = Number(url.searchParams.get('page') ?? 1);
  const pageNumber =
    Number.isSafeInteger(requested) && requested > 0 && requested <= 1000000 ? requested : 1;
  const loaded = await loadForAccount(async () => {
    const role = session.account?.role;
    const [general, reports] = await Promise.all([
      fetchNotifications(fetch),
      role === 'customer' || role === 'provider'
        ? fetchReportNotifications(pageNumber, fetch)
        : undefined,
    ]);
    return { general, reports };
  });
  return { pageNumber, loaded };
};
