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

export async function fetchNotifications(page: number, request: typeof fetch) {
  try {
    const offset = (page - 1) * notificationPageSize;
    const response = await authorizedFetch(
      `?limit=${notificationPageSize + 1}&offset=${offset}`,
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
