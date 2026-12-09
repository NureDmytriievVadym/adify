<script lang="ts">
  import Icon from './Icon.svelte';
  import {
    createParticipantReview,
    fetchPublicReviews,
    type ParticipantReview,
  } from '#lib/reviews/api.ts';
  import type { Order } from '#lib/orders/api.ts';
  import { session } from '#lib/accounts/session.svelte.ts';

  let { order }: { order: Order } = $props();

  let existingReview = $state<ParticipantReview | null>(null);
  let loading = $state(true);
  let loadError = $state<string | null>(null);
  let lookupVersion = 0;
  let rating = $state(5);
  let text = $state('');
  let busy = $state(false);
  let error = $state<string | null>(null);

  async function loadReview(orderId: string, authorId: string, targetId: string) {
    const version = ++lookupVersion;
    loading = true;
    loadError = null;
    const result = await fetchPublicReviews(targetId);
    if (version !== lookupVersion) return;
    loading = false;
    if (!result.ok) {
      loadError = result.message;
      return;
    }
    existingReview =
      result.value.find((review) => review.order_id === orderId && review.author_id === authorId) ??
      null;
  }

  $effect(() => {
    const authorId = session.account?.id;
    if (!authorId) return;
    const orderId = order.id;
    const targetId = order.customer.id === authorId ? order.provider.id : order.customer.id;
    void loadReview(orderId, authorId, targetId);
    return () => {
      lookupVersion += 1;
    };
  });

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (rating < 1 || rating > 5) return;
    busy = true;
    error = null;
    const result = await createParticipantReview(order.id, rating, text);
    busy = false;
    if (result.ok) {
      existingReview = result.value;
      return;
    }
    error = result.message;
  }
</script>

{#if order.status === 'done'}
  {#if loading}
    <p class="field-hint" role="status">Checking for your review…</p>
  {:else if loadError}
    <p class="form-alert" role="alert">{loadError} Refresh the page to try again.</p>
  {:else if existingReview}
    <section class="participant-review" aria-label="Your published review">
      <h2 class="account-title">Your review</h2>
      <p class="participant-review-rating">
        <span aria-label={`${existingReview.rating} out of 5 stars`}
          >{'★'.repeat(existingReview.rating)}{'☆'.repeat(5 - existingReview.rating)}</span
        >
        <strong>{existingReview.rating}/5</strong>
      </p>
      {#if existingReview.text}
        <p class="participant-review-text">{existingReview.text}</p>
      {:else}
        <p class="field-hint participant-review-empty">No written comment.</p>
      {/if}
    </section>
  {:else}
    <form class="order-form" onsubmit={submit}>
      <div class="form-field">
        <label for="participant-rating">Rating</label>
        <select id="participant-rating" bind:value={rating}>
          {#each [5, 4, 3, 2, 1] as value (value)}
            <option {value}>{value} star{value === 1 ? '' : 's'}</option>
          {/each}
        </select>
      </div>
      <div class="form-field">
        <label for="participant-review">Review (optional)</label>
        <textarea id="participant-review" rows="4" maxlength="500" bind:value={text}></textarea>
      </div>
      {#if error}<p class="form-alert" role="alert">{error}</p>{/if}
      <button class="button button-dark" type="submit" disabled={busy}
        >{busy ? 'Publishing…' : 'Publish review'} <Icon name="arrow" size={16} /></button
      >
    </form>
  {/if}
{/if}

<style>
  .participant-review {
    padding-top: 20px;
    border-top: 1px solid var(--line);
  }

  .participant-review .account-title {
    margin-bottom: 12px;
  }

  .participant-review-rating {
    display: flex;
    align-items: baseline;
    gap: 10px;
    margin: 0;
  }

  .participant-review-rating span {
    color: var(--accent);
    font-size: 20px;
    letter-spacing: 0.08em;
  }

  .participant-review-rating strong {
    font-size: 13px;
    font-weight: 600;
  }

  .participant-review-text {
    margin: 8px 0 0;
    font-size: 14px;
    line-height: 1.6;
    white-space: pre-line;
  }

  .participant-review-empty {
    margin-top: 8px;
  }
</style>
