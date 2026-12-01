import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';

export interface ParticipantReview {
  id: string;
  order_id: string;
  author_id: string;
  target_id: string;
  rating: number;
  text: string | null;
  created_at: string;
}

export interface PublicReview extends ParticipantReview {
  author_display_name: string;
  author_public_slug?: string | null;
}

export type ReviewResult<T> = { ok: true; value: T } | { ok: false; message: string };

async function get<T>(path: string, fetch: typeof globalThis.fetch): Promise<ReviewResult<T>> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1${path}`);
    if (response.ok) return { ok: true, value: (await response.json()) as T };
    const data = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    return { ok: false, message: data?.detail?.[0]?.msg ?? 'The request could not be completed.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

async function request<T>(path: string, body: object): Promise<ReviewResult<T>> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1${path}`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    });
    if (response.ok) return { ok: true, value: (await response.json()) as T };
    const data = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    return { ok: false, message: data?.detail?.[0]?.msg ?? 'The request could not be completed.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

export const createParticipantReview = (orderId: string, rating: number, text: string) =>
  request<ParticipantReview>(`/orders/${orderId}/reviews`, { rating, text: text.trim() });

export const fetchPublicReviews = (accountId: string, request: typeof fetch = fetch) =>
  get<PublicReview[]>(`/accounts/${accountId}/reviews`, request);
