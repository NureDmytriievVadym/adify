import { session } from '#lib/accounts/session.svelte.ts';

const SIGNED_DOWNLOAD_TYPE = 'application/vnd.adify.download+json';

export async function fetchPrivateFile(url: string, signal?: AbortSignal): Promise<Blob | null> {
  const response = await fetch(url, {
    headers: { Authorization: `Bearer ${session.accessToken}` },
    signal,
  });
  if (!response.ok) return null;
  if (response.headers.get('content-type')?.split(';')[0] !== SIGNED_DOWNLOAD_TYPE) {
    return await response.blob();
  }

  const link: { url: string } = await response.json();
  const target = new URL(link.url);
  if (
    target.protocol !== 'https:' &&
    !(window.location.protocol === 'http:' && target.protocol === 'http:')
  ) {
    return null;
  }
  // The signature authorizes this request. Keep Adify's session on the API origin.
  const file = await fetch(target, {
    credentials: 'omit',
    redirect: 'error',
    referrerPolicy: 'no-referrer',
    signal,
  });
  return file.ok ? await file.blob() : null;
}
