<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import LiveListingCard from '#lib/components/LiveListingCard.svelte';
  import { page } from '$app/state';
  import { invalidate } from '$app/navigation';
  import { session } from '#lib/accounts/session.svelte.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();

  const result = $derived(data.accountId === session.account?.id ? data.result : null);
  const loading = $derived(!session.restored || (!!session.account && !result));
  let retrying = $state(false);

  async function retry() {
    retrying = true;
    try {
      await invalidate('app:my-listings');
    } finally {
      retrying = false;
    }
  }
</script>

<svelte:head><title>My listings — Adify</title></svelte:head>

<div class="container page-content" class:listings-loading={loading}>
  <div class="page-intro">
    <span class="eyebrow">YOUR LISTINGS</span>
    <h1>My <span>listings.</span></h1>
    <p>
      Everything you have published. Other users can open each one from the marketplace; you can
      edit the details at any time.
    </p>
  </div>

  {#if page.state.listingDeleted}
    <p class="save-notice" role="status">
      <Icon name="check" size={16} />
      {page.state.listingDeleted === 'removed'
        ? 'Your listing was deleted.'
        : 'Your listing was deleted. Its orders still show it, but it is gone from the marketplace.'}
    </p>
  {/if}
  {#if !session.account && session.restored}
    <p class="field-hint">Sign in to see your listings.</p>
    <a class="button button-dark" href="/sign-in">Sign in <Icon name="arrow" /></a>
  {:else if !session.account || !result}
    <p class="field-hint" role="status">Loading your listings…</p>
  {:else if !result.ok}
    <div class="load-error">
      <p class="form-alert" role="alert">{result.message}</p>
      <button class="button button-outline" type="button" disabled={retrying} onclick={retry}
        >{retrying ? 'Trying again…' : 'Try again'}</button
      >
    </div>
  {:else if result.items.length === 0}
    <p class="field-hint">You have not published anything yet.</p>
    <a class="button button-dark" href="/listings/new">Create a listing <Icon name="arrow" /></a>
  {:else}
    <div class="listing-grid marketplace-grid">
      {#each result.items as listing (listing.id)}<LiveListingCard {listing} editable />{/each}
    </div>
  {/if}
</div>

<style>
  .listings-loading {
    min-height: 100vh;
  }
</style>
