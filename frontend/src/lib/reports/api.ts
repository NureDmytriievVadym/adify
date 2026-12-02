import { PUBLIC_API_BASE_URL } from '$app/env/public';
import { session } from '#lib/accounts/session.svelte.ts';

export type ReportTarget = 'listing' | 'message' | 'review' | 'account';
export type ReportReason = 'fraud' | 'illegal_content' | 'spam' | 'harassment' | 'other';

export async function submitReport(
  targetType: ReportTarget,
  targetId: string,
  reason: ReportReason,
  description: string,
): Promise<string | null> {
  try {
    const response = await fetch(`${PUBLIC_API_BASE_URL}/api/v1/reports`, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        target_type: targetType,
        target_id: targetId,
        reason,
        description,
      }),
    });
    if (response.ok) return null;
    const body = (await response.json().catch(() => null)) as {
      detail?: { msg?: string }[];
    } | null;
    return body?.detail?.[0]?.msg ?? 'Your report could not be sent. Try again.';
  } catch {
    return 'Adify is unreachable. Try again in a moment.';
  }
}
