import { loadForAccount } from '#lib/accounts/session.svelte.ts';
import { fetchOrder, fetchPayment } from '#lib/orders/api.ts';
import { recordUuid } from '#lib/routing/record-paths.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params, url, fetch }) => {
  const id = recordUuid(params.id);
  const returning = url.searchParams.get('payment') === 'return';
  return {
    loaded: await loadForAccount(async () => {
      // Sync a returning payment before reading the resulting order status.
      const payment = returning ? await fetchPayment(id, fetch) : null;
      return { payment, order: await fetchOrder(id, fetch) };
    }),
  };
};
