import { browser } from '$app/env';
import { isListingId } from '#lib/listings/api.ts';
import {
  fetchReports,
  reportStatuses,
  reportsDependency,
  type ReportFilters,
} from '#lib/moderation/api.ts';
import { reasons, targetTypes } from '#lib/moderation/report-display.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ depends, parent, url }) => {
  const { searchParams } = url;
  const pageNumber = Number(searchParams.get('page') ?? '1');
  const page =
    Number.isSafeInteger(pageNumber) && pageNumber > 0 && pageNumber <= 1000000 ? pageNumber : 1;
  const status = searchParams.get('status') ?? '';
  const id = searchParams.get('target_id') ?? '';
  const targetId = isListingId(id) ? id : undefined;
  const filters: ReportFilters = {
    target_type: targetId
      ? 'listing'
      : targetTypes.find((type) => type === searchParams.get('target')),
    target_id: targetId,
    status: reportStatuses.find(
      (value) => value === (status === 'rejected' ? 'dismissed' : status),
    ),
    reason: reasons.find((reason) => reason === searchParams.get('reason')),
  };
  depends(reportsDependency);
  if (!browser) return { page, filters, reports: null };
  await parent();
  return { page, filters, reports: await fetchReports(filters, page) };
};
