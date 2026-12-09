<script lang="ts">
  import { invalidate } from '$app/navigation';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import { removeListing, removeReviews, reportsDependency, type ReportEntry } from './api.ts';

  let { report }: { report: ReportEntry } = $props();
  let confirmation = $state<Confirmation | null>(null);
  let pending = $state(false);
  let error = $state<string | null>(null);
  const action = $derived(`Remove ${report.target_type}`);

  function confirm() {
    if (report.status !== 'in_review') return;
    const { target_type: type, target_id: id } = report;
    confirmation = {
      title: `Remove ${type}?`,
      message:
        type === 'listing'
          ? 'The listing will be hidden and stop accepting orders. Existing orders and chats will be kept.'
          : 'The review will be removed from the public profile and excluded from its rating.',
      confirmLabel: action,
      danger: true,
      run: () => remove(type, id),
    };
  }

  async function remove(type: ReportEntry['target_type'], id: string) {
    pending = true;
    error = null;
    try {
      const result = type === 'listing' ? await removeListing(id) : await removeReviews([id]);
      if (!result.ok) error = result.message;
      await invalidate(reportsDependency);
    } finally {
      pending = false;
    }
  }
</script>

{#if report.status !== 'open' && (report.target_type === 'listing' || report.target_type === 'review')}
  <button
    class="button button-small delete-confirm"
    type="button"
    disabled={pending || report.target_removed || report.status !== 'in_review'}
    onclick={confirm}>{action}</button
  >
  {#if error}<p class="field-error" role="alert">{error}</p>{/if}
  <ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
{/if}
