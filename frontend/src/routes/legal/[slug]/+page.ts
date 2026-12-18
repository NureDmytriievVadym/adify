import { error } from '@sveltejs/kit';
import { findPolicy } from '#lib/legal/policies.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = ({ params }) => {
  const policy = findPolicy(params.slug);
  if (!policy) error(404, 'This policy could not be found.');
  return { policy };
};
