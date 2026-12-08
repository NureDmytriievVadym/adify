import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';

export interface ReportNotification {
  report_id: string;
  title: string;
  message: string;
  created_at: string;
  read_at: string | null;
}

export const notificationPageSize = 20;
export const notificationsDependency = 'app:notifications';
export const notificationReadEvent = 'adify:notification-read';

const base = `${PUBLIC_API_BASE_URL}/api/v1/notifications`;

function authorizedFetch(path: string, request: typeof fetch = fetch, options?: RequestInit) {
  return request(`${base}${path}`, {
    ...options,
    cache: 'no-store',
    headers: { Authorization: `Bearer ${session.accessToken}` },
  });
}

export async function fetchReportNotifications(page: number, request: typeof fetch) {
  try {
    const offset = (page - 1) * notificationPageSize;
    const response = await authorizedFetch(
      `/reports?limit=${notificationPageSize + 1}&offset=${offset}`,
      request,
    );
    if (response.ok) {
      const rows = (await response.json()) as ReportNotification[];
      return {
        items: rows.slice(0, notificationPageSize),
        hasNext: rows.length > notificationPageSize,
      };
    }
  } catch {
    // The page shows a retry control when the request fails.
  }
  return null;
}

export async function fetchUnreadNotifications(signal: AbortSignal): Promise<number | null> {
  try {
    const response = await authorizedFetch('/unread-count', fetch, { signal });
    if (response.ok) {
      const { count } = (await response.json()) as { count: number };
      return typeof count === 'number' ? count : null;
    }
  } catch {
    // Keep the previous count while the connection is unavailable.
  }
  return null;
}

export async function markNotificationRead(reportId: string): Promise<boolean> {
  try {
    const response = await authorizedFetch(`/${encodeURIComponent(reportId)}/read`, fetch, {
      method: 'POST',
    });
    return response.ok;
  } catch {
    return false;
  }
}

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

export async function fetchNotifications(request: typeof fetch): Promise<NotificationsResult> {
  try {
    const response = await authorizedFetch('', request);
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
