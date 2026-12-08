import { profileHref } from '#lib/accounts/public.ts';
import type { ReportEntry, ReportPerson } from './api.ts';

export const targetTypes = ['listing', 'message', 'review', 'account'] as const;
export const reasons = ['fraud', 'illegal_content', 'spam', 'harassment', 'other'] as const;
export const label = (value: string) =>
  value.charAt(0).toUpperCase() + value.slice(1).replaceAll('_', ' ');

export const reportHref = (id: string) => `/reports/${encodeURIComponent(id)}`;
export const reportDate = (value: string) =>
  new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  );

export const isPublicPerson = (person: ReportPerson) =>
  person.role === 'customer' || person.role === 'provider';

export function targetLabel(report: ReportEntry): string {
  if (report.target_title) return report.target_title;
  if (report.target_type === 'review' && report.review_rating !== null) {
    return `Review · ${report.review_rating}/5`;
  }
  return report.target_text?.trim() || label(report.target_type);
}

export function targetHref(report: ReportEntry): string | null {
  if (report.target_removed) return null;
  switch (report.target_type) {
    case 'listing':
      return `/listings/${report.target_id}`;
    case 'message':
      return `${reportHref(report.id)}/chat`;
    case 'review':
      return report.review_profile_id
        ? `${profileHref({ id: report.review_profile_id })}#review-${report.target_id}`
        : null;
    case 'account':
      return report.reported_user && isPublicPerson(report.reported_user)
        ? profileHref(report.reported_user, 'listings')
        : null;
  }
}
