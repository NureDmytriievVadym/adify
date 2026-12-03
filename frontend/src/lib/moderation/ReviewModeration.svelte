<script lang="ts">
  import { invalidateAll } from '$app/navigation';
  import type { Snippet } from 'svelte';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import type { PublicReview } from '#lib/reviews/api.ts';
  import { removeReviews } from './api.ts';

  type ReviewControl = Snippet<[PublicReview]>;
  let {
    reviews,
    enabled,
    children,
  }: {
    reviews: PublicReview[];
    enabled: boolean;
    children: Snippet<[ReviewControl, ReviewControl]>;
  } = $props();

  let selection = $state<string[]>([]);
  const selected = $derived(
    reviews.filter((review) => selection.includes(review.id)).map((review) => review.id),
  );
  let confirmation = $state<Confirmation | null>(null);
  let pending = $state(false);
  let error = $state<string | null>(null);
  let notice = $state<string | null>(null);

  function select(id: string, checked: boolean) {
    selection = checked ? [...selection, id] : selection.filter((selectedId) => selectedId !== id);
  }

  function confirmRemoval(ids: string[], bulk: boolean) {
    const count = ids.length;
    confirmation = {
      title: count === 1 ? 'Remove review?' : `Remove ${count} reviews?`,
      message:
        count === 1
          ? 'The review will be removed from the public profile and excluded from its rating.'
          : 'The selected reviews will be removed from public profiles and excluded from their ratings.',
      confirmLabel: bulk ? 'Remove selected reviews' : 'Remove review',
      danger: true,
      run: () => remove(ids),
    };
  }

  async function remove(ids: string[]) {
    pending = true;
    error = null;
    notice = null;
    try {
      const result = await removeReviews(ids);
      if (!result.ok) {
        error = result.message;
        return;
      }
      const { removed_ids: removed, skipped_ids: skipped } = result.value;
      selection = selection.filter((id) => !ids.includes(id));
      notice = `Removed ${removed.length} ${removed.length === 1 ? 'review' : 'reviews'}.`;
      if (skipped.length) {
        notice += ` ${skipped.length} ${skipped.length === 1 ? 'review was' : 'reviews were'} already unavailable.`;
      }
      await invalidateAll();
    } finally {
      pending = false;
    }
  }
</script>

{#snippet checkbox(review: PublicReview)}
  {#if enabled}
    <input
      type="checkbox"
      aria-label={`Select review by ${review.author_display_name}`}
      checked={selected.includes(review.id)}
      disabled={pending}
      onchange={(event) => select(review.id, event.currentTarget.checked)}
    />
  {/if}
{/snippet}

{#snippet removeButton(review: PublicReview)}
  {#if enabled}
    <button
      class="button button-outline button-small"
      type="button"
      disabled={pending}
      onclick={() => confirmRemoval([review.id], false)}>Remove review</button
    >
  {/if}
{/snippet}

{@render children(checkbox, removeButton)}

{#if enabled}
  {#if reviews.length}
    <div class="review-actions">
      <span class="field-hint" aria-live="polite">{selected.length} selected</span>
      <button
        class="button delete-confirm button-small"
        type="button"
        disabled={pending || selected.length === 0}
        onclick={() => confirmRemoval(selected, true)}>Remove selected reviews</button
      >
    </div>
  {/if}
  {#if error}<p class="field-error" role="alert">{error}</p>{/if}
  {#if notice}<p class="field-hint" role="status">{notice}</p>{/if}
  <ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
{/if}

<style>
  .review-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: flex-end;
    gap: 12px;
    margin-top: 14px;
  }

  input[type='checkbox'] {
    width: 18px;
    height: 18px;
    margin: 0;
    vertical-align: middle;
    accent-color: var(--accent);
  }
</style>
