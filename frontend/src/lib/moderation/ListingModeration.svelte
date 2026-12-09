<script lang="ts">
  import { goto } from '$app/navigation';
  import { onMount } from 'svelte';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import { fetchListingReportCounts, removeListing } from './api.ts';

  let { listingId, alreadyRemoved = false }: { listingId: string; alreadyRemoved?: boolean } =
    $props();
  let confirmation = $state<Confirmation | null>(null);
  let pending = $state(false);
  let error = $state<string | null>(null);
  let removed = $state(false);
  let reports = $state<Awaited<ReturnType<typeof fetchListingReportCounts>> | null>(null);
  const reportsHref = $derived(
    `/reports?target=listing&target_id=${encodeURIComponent(listingId)}`,
  );

  onMount(() => {
    void fetchListingReportCounts(listingId).then((result) => (reports = result));
  });

  function confirmRemoval() {
    confirmation = {
      title: 'Remove listing?',
      message:
        'The listing will be hidden and stop accepting orders. Existing orders and chats will be kept.',
      confirmLabel: 'Remove listing',
      danger: true,
      run: remove,
    };
  }

  async function remove() {
    pending = true;
    error = null;
    const result = await removeListing(listingId);
    pending = false;
    if (result.ok) {
      removed = true;
      await goto('/listings', { invalidateAll: true });
    } else {
      error = result.message;
    }
  }
</script>

<section class="moderation-actions" aria-label="Moderation actions">
  <h2>Moderation actions</h2>
  <button
    class="button delete-confirm"
    type="button"
    disabled={pending || removed || alreadyRemoved}
    onclick={confirmRemoval}>Remove listing</button
  >
  {#if error}<p class="field-error" role="alert">{error}</p>{/if}
  {#if removed || alreadyRemoved}<p class="field-hint" role="status">Removed</p>{/if}
  <a class="button button-outline view-reports" href={reportsHref}>
    View reports{reports?.ok ? ` (${reports.value.total})` : ''}
  </a>
  {#if reports?.ok}
    <p class="field-hint report-count" role="status">
      {#if reports.value.total === 0}
        No reports
      {:else}
        {reports.value.open} open {reports.value.open === 1 ? 'report' : 'reports'}
      {/if}
    </p>
  {:else if reports}
    <p class="field-error report-count" role="alert">{reports.message}</p>
  {/if}
</section>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />

<style>
  .moderation-actions {
    display: grid;
    gap: 10px;
    margin-top: 18px;
  }

  h2 {
    margin: 0;
    font-size: 14px;
  }

  .view-reports {
    min-block-size: 52px;
    text-transform: uppercase;
  }

  .report-count {
    margin: 0;
  }
</style>
