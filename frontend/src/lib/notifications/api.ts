import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';

/** COM-003: an in-app notification and whether its copy by email has arrived. */
export interface Notification {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  created_at: string;
  email_status: 'pending' | 'sent' | 'failed' | 'given_up';
}

export type NotificationsResult =
  { ok: true; value: Notification[] } | { ok: false; message: string };

export async function fetchNotifications(): Promise<NotificationsResult> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1/notifications`, {
      headers: { Authorization: `Bearer ${session.accessToken}` },
    });
    if (response.ok) return { ok: true, value: (await response.json()) as Notification[] };
    return { ok: false, message: 'Your notifications could not be loaded. Try again.' };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

export const formatWhen = (iso: string) =>
  new Intl.DateTimeFormat('en-US', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(new Date(iso));
