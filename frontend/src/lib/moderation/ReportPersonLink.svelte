<script lang="ts">
  import { profileHref } from '#lib/accounts/public.ts';
  import type { ReportPerson } from './api.ts';
  import { isPublicPerson } from './report-display.ts';

  let { person, fallback }: { person: ReportPerson | null; fallback?: string | null } = $props();
</script>

{#if person && isPublicPerson(person)}
  <a class="text-link" href={profileHref(person, 'listings')}>{person.display_name}</a>
{:else}
  {person?.display_name ?? fallback ?? 'Unavailable'}
{/if}
