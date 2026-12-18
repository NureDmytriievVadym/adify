import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from './session.svelte.ts';

// FR-071–FR-075 (ADY-040): external accounts whose ownership was proven through OAuth.
// Only who owns the account comes back; no audience or performance figures (FR-072).
export interface SocialAccount {
  id: string;
  platform: string;
  platform_name: string;
  handle: string | null;
  display_name: string | null;
  profile_url: string | null;
  verified_at: string;
  created_at: string;
}

export interface Platform {
  key: string;
  name: string;
}

type Failure = { ok: false; message: string };
export type StartResult = { ok: true; url: string } | Failure;
export type CompleteResult = { ok: true; account: SocialAccount; replaced: boolean } | Failure;

const unreachable = 'Adify is unreachable. Try again in a moment.';
const base = () => `${PUBLIC_API_BASE_URL}/api/v1/accounts/me/social-accounts`;
// The callback page leaves its result here for the account page to show once.
const FLASH_KEY = 'adify.social-connection';

async function request(path: string, method = 'GET', body?: object): Promise<Response | null> {
  try {
    return await fetch(`${base()}${path}`, {
      method,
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

async function failure(response: Response | null, fallback: string): Promise<Failure> {
  if (!response) return { ok: false, message: unreachable };
  const body = (await response.json().catch(() => null)) as { detail?: { msg?: string }[] } | null;
  const message = Array.isArray(body?.detail) ? body.detail[0]?.msg : undefined;
  return { ok: false, message: message || fallback };
}

async function list<T>(path: string): Promise<T[] | null> {
  const response = await request(path);
  return response?.ok ? ((await response.json()) as T[]) : null;
}

export const fetchSocialAccounts = () => list<SocialAccount>('');
export const fetchPlatforms = () => list<Platform>('/platforms');

export async function startConnection(
  platform: string,
  replaceId: string | null = null,
): Promise<StartResult> {
  const response = await request('/connect', 'POST', { platform, replace_id: replaceId });
  if (response?.ok) {
    const { authorize_url } = (await response.json()) as { authorize_url: string };
    return { ok: true, url: authorize_url };
  }
  return failure(response, 'Verification unavailable: the connection could not start.');
}

export async function completeConnection(returned: {
  state: string;
  code: string | null;
  error: string | null;
}): Promise<CompleteResult> {
  const response = await request('/callback', 'POST', returned);
  if (response?.ok) {
    const body = (await response.json()) as { account: SocialAccount; replaced: boolean };
    return { ok: true, ...body };
  }
  return failure(response, 'Verification unavailable. Nothing on your Adify account changed.');
}

export async function disconnectAccount(id: string): Promise<{ ok: true } | Failure> {
  const response = await request(`/${id}`, 'DELETE');
  return response?.ok
    ? { ok: true }
    : failure(response, 'The account could not be disconnected. Try again.');
}

export const accountName = (account: SocialAccount) =>
  account.display_name ?? account.handle ?? `${account.platform_name} account`;

export function leaveFlash(message: string) {
  sessionStorage.setItem(FLASH_KEY, message);
}

export function takeFlash(): string | null {
  const message = sessionStorage.getItem(FLASH_KEY);
  sessionStorage.removeItem(FLASH_KEY);
  return message;
}
