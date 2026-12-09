import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';
import type { ListingStatus, ListingType } from '#lib/listings/api.ts';
import type { ChatMessage } from './messages.ts';

export interface Chat {
  id: string;
  listing: {
    id: string;
    owner_id: string;
    title: string;
    type: ListingType;
    status: ListingStatus;
  } | null;
  counterpart: {
    id: string;
    display_name: string;
    public_slug?: string | null;
    role: 'customer' | 'provider';
  };
  created_at: string;
  messages?: ChatMessage[];
}

export type ChatResult<T> = { ok: true; value: T } | { ok: false; message: string };

async function get<T>(path: string, request: typeof fetch): Promise<ChatResult<T>> {
  try {
    const response = await request(`${PUBLIC_API_BASE_URL}/api/v1${path}`, {
      headers: { Authorization: `Bearer ${session.accessToken}` },
    });
    if (response.ok) return { ok: true, value: (await response.json()) as T };
    const body = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    return { ok: false, message: body?.detail?.[0]?.msg ?? 'This chat could not be loaded.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

export const fetchChats = (request: typeof fetch = fetch) => get<Chat[]>('/chats', request);
export const fetchChat = (id: string, request: typeof fetch = fetch) =>
  get<Chat>(`/chats/${id}`, request);

export const roleName = (role: Chat['counterpart']['role']) =>
  role === 'provider' ? 'Provider' : 'Customer';
