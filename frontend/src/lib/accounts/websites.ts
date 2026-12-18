import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from './session.svelte.ts';

// FR-106 (ADY-042): a website domain verified by a DNS TXT token.
export interface Website {
  id: string;
  domain: string;
  status: 'pending' | 'verified';
  txt_record_name: string;
  txt_record_value: string;
  token_expires_at: string;
  token_expired: boolean;
  verified_at: string | null;
  last_checked_at: string | null;
  last_check_result: 'verified' | 'not_found' | 'unavailable' | null;
  created_at: string;
}

export type WebsiteResult = { ok: true; website: Website } | { ok: false; message: string };

const unreachable = 'Adify is unreachable. Try again in a moment.';
const base = () => `${PUBLIC_API_BASE_URL}/api/v1/accounts/me/websites`;

async function call(path: string, body?: object): Promise<Response | null> {
  try {
    return await fetch(`${base()}${path}`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    return null;
  }
}

async function result(response: Response | null, fallback: string): Promise<WebsiteResult> {
  if (!response) return { ok: false, message: unreachable };
  if (response.ok) return { ok: true, website: (await response.json()) as Website };
  const body = (await response.json().catch(() => null)) as { detail?: { msg?: string }[] } | null;
  const message = Array.isArray(body?.detail) ? body.detail[0]?.msg : undefined;
  return { ok: false, message: message?.replace(/^Value error, /, '') || fallback };
}

export async function fetchWebsites(): Promise<Website[] | null> {
  try {
    const response = await fetch(base(), {
      headers: { Authorization: `Bearer ${session.accessToken}` },
    });
    return response.ok ? ((await response.json()) as Website[]) : null;
  } catch {
    return null;
  }
}

export const addWebsite = async (domain: string) =>
  result(await call('', { domain }), 'The website could not be added. Try again.');

export const verifyWebsite = async (id: string) =>
  result(await call(`/${id}/verify`), 'The DNS check could not run. Try again.');

export const reissueToken = async (id: string) =>
  result(await call(`/${id}/token`), 'A new token could not be issued. Try again.');

// FR-108 (ADY-043): remove a website, verified or not. The API answers 204 without a body.
export async function removeWebsite(
  id: string,
): Promise<{ ok: true } | { ok: false; message: string }> {
  try {
    const response = await fetch(`${base()}/${id}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${session.accessToken}` },
    });
    if (response.ok) return { ok: true };
    const body = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    const message = Array.isArray(body?.detail) ? body.detail[0]?.msg : undefined;
    return { ok: false, message: message || 'The website could not be removed. Try again.' };
  } catch {
    return { ok: false, message: unreachable };
  }
}

export const formatDay = (iso: string) =>
  new Intl.DateTimeFormat('en-US', { day: 'numeric', month: 'long', year: 'numeric' }).format(
    new Date(iso),
  );
