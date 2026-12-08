import { PUBLIC_API_BASE_URL } from '$app/env/public';
import type { Account } from '#lib/accounts/registration.ts';
import { session } from '#lib/accounts/session.svelte.ts';
import type { ChatMessage } from '#lib/chats/messages.ts';
import type { ReportReason, ReportTarget } from '#lib/reports/api.ts';

export const canModerate = (role: Account['role'] | undefined) =>
  role === 'moderator' || role === 'administrator';

interface ReviewRemovalResult {
  removed_ids: string[];
  skipped_ids: string[];
}

export interface ReportPerson {
  id: string;
  display_name: string;
  public_slug: string | null;
  role: Account['role'];
}

export const reportStatuses = ['open', 'in_review', 'resolved', 'dismissed'] as const;
export type ReportStatus = (typeof reportStatuses)[number];
export type ReportTransition =
  | { status: 'in_review' }
  | { status: 'resolved'; resolution_details: string }
  | { status: 'dismissed'; reason: string };

export interface ReportEntry {
  id: string;
  reason: ReportReason;
  description: string;
  status: ReportStatus;
  created_at: string;
  target_type: ReportTarget;
  target_id: string;
  target_text: string | null;
  target_title: string | null;
  reporter: ReportPerson;
  reported_user: ReportPerson | null;
  reported_user_id: string | null;
  review_profile_id: string | null;
  review_rating: number | null;
  target_removed: boolean;
  dismissal_reason: string | null;
  resolution_details: string | null;
}

interface ReportPage {
  items: ReportEntry[];
  total: number;
  statuses: ReportStatus[];
}

interface ReportedChat {
  reported_message_id: string;
  participants: ReportPerson[];
  messages: ChatMessage[];
}

const moderationUrl = `${PUBLIC_API_BASE_URL}/api/v1/moderation`;
const authorization = () => ({ Authorization: `Bearer ${session.accessToken}` });

type Result<T> = { ok: true; value: T } | { ok: false; message: string };

async function request<T>(path: string, options?: RequestInit): Promise<Result<T>> {
  try {
    const response = await fetch(`${moderationUrl}${path}`, {
      cache: 'no-store',
      ...options,
      headers: { ...authorization(), ...options?.headers },
    });
    if (response.ok) {
      return {
        ok: true,
        value: response.status === 204 ? (undefined as T) : await response.json(),
      };
    }
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    return {
      ok: false,
      message:
        typeof body?.detail === 'string'
          ? body.detail
          : 'The moderation request could not be completed. Try again.',
    };
  } catch {
    return { ok: false, message: 'Adify is unreachable. Try again in a moment.' };
  }
}

export const removeListing = (id: string) => request<void>(`/listings/${id}`, { method: 'DELETE' });

export const removeReviews = (ids: string[]) =>
  request<ReviewRemovalResult>('/reviews/remove', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ review_ids: ids }),
  });

export const reportPageSize = 20;
export const reportsDependency = 'moderation:reports';

export interface ReportFilters {
  target_type?: string;
  target_id?: string;
  status?: string;
  reason?: string;
}

export function fetchReports(filters: ReportFilters, page = 1, pageSize = reportPageSize) {
  const query = new URLSearchParams({
    limit: String(pageSize),
    offset: String((page - 1) * pageSize),
  });
  for (const [name, value] of Object.entries(filters)) {
    if (value) query.set(name, value);
  }
  return request<ReportPage>(`/reports/queue?${query}`);
}

export async function fetchListingReportCounts(
  listingId: string,
): Promise<Result<{ total: number; open: number }>> {
  const filters = { target_type: 'listing', target_id: listingId };
  const [all, open] = await Promise.all([
    fetchReports(filters, 1, 1),
    fetchReports({ ...filters, status: 'open' }, 1, 1),
  ]);
  if (!all.ok) return all;
  if (!open.ok) return open;
  return { ok: true, value: { total: all.value.total, open: open.value.total } };
}

export const fetchReport = (id: string) =>
  request<ReportEntry>(`/reports/${encodeURIComponent(id)}`);

export const changeReportStatus = (id: string, transition: ReportTransition) =>
  request<void>(`/reports/${encodeURIComponent(id)}/status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(transition),
  });

export const fetchReportedChat = (id: string) =>
  request<ReportedChat>(`/reports/${encodeURIComponent(id)}/chat`);

export async function fetchReportedAttachment(
  reportId: string,
  attachmentId: string,
  signal?: AbortSignal,
) {
  try {
    const response = await fetch(
      `${moderationUrl}/reports/${encodeURIComponent(reportId)}/chat/attachments/${encodeURIComponent(attachmentId)}`,
      { headers: authorization(), signal },
    );
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}
