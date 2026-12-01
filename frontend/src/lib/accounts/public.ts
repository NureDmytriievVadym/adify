import { PUBLIC_API_BASE_URL } from '$app/env/public';

export interface PublicAccount {
  id: string;
  display_name: string;
  public_slug?: string | null;
  role: 'customer' | 'provider';
}

export function profileHref(
  account: Pick<PublicAccount, 'id' | 'public_slug'>,
  tab: 'rating' | 'listings' = 'rating',
): string {
  const base = `/profiles/${encodeURIComponent(account.public_slug || account.id)}`;
  return tab === 'rating' ? `${base}/rating` : base;
}

export type PublicAccountResult =
  { ok: true; value: PublicAccount } | { ok: false; message: string };

export async function fetchPublicAccount(
  accountId: string,
  request: typeof fetch = fetch,
): Promise<PublicAccountResult> {
  try {
    const response = await request(
      `${PUBLIC_API_BASE_URL}/api/v1/accounts/${encodeURIComponent(accountId)}/public`,
    );
    if (response.ok) return { ok: true, value: (await response.json()) as PublicAccount };
    const body = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    return {
      ok: false,
      message: body?.detail?.[0]?.msg ?? 'This profile could not be loaded.',
    };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}
