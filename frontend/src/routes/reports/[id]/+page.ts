import { browser } from '$app/env';
import { fetchReport, reportsDependency } from '#lib/moderation/api.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ depends, params, parent }) => {
  depends(reportsDependency);
  if (!browser) return { report: null };
  await parent();
  return { report: await fetchReport(params.id) };
};
