<script lang="ts">
  import { profileHref } from '#lib/accounts/public.ts';
  import ProfileTabs from '#lib/components/ProfileTabs.svelte';
  import LiveListingCard from '#lib/components/LiveListingCard.svelte';
  import ReportButton from '#lib/reports/ReportButton.svelte';
  import ReviewModeration from '#lib/moderation/ReviewModeration.svelte';
  import { canModerate } from '#lib/moderation/api.ts';
  import { session } from '#lib/accounts/session.svelte.ts';
  import type { LayoutData } from './$types';

  let { data, showRating }: { data: LayoutData; showRating: boolean } = $props();

  const profileData = $derived(data.profileData);
  const profile = $derived(profileData?.account);
  const activeTab = $derived(showRating ? 'rating' : 'profile');
  const moderating = $derived(canModerate(session.account?.role));
  const stars = (rating: number) => `${'★'.repeat(rating)}${'☆'.repeat(5 - rating)}`;
  const reviewDate = (value: string) =>
    new Intl.DateTimeFormat('en', { dateStyle: 'medium' }).format(new Date(value));
</script>

<svelte:head>
  <title>{profile ? `${profile.display_name} — Adify` : 'Profile — Adify'}</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container page-content" class:profile-loading={!profileData && !data.profileError}>
  {#if data.profileError}
    <p class="form-alert" role="alert">{data.profileError}</p>
  {:else if !profileData}
    <p class="field-hint" role="status">Loading profile…</p>
  {:else}
    {@const account = profileData.account}
    {@const reviews = profileData.reviews}
    {@const listings = profileData.listings}
    <section class="register-card profile-card" aria-labelledby="profile-title">
      <div>
        <span class="eyebrow">ADIFY PROFILE</span>
        <div class="profile-heading">
          <h1 id="profile-title">{account.display_name}</h1>
          {#if session.restored && !moderating && session.account?.id !== account.id}
            {#key account.id}
              <ReportButton targetType="account" targetId={account.id} />
            {/key}
          {/if}
        </div>
        <p class="field-hint">{account.role === 'provider' ? 'Provider' : 'Customer'}</p>
      </div>

      {#if session.account?.id !== account.id}
        <ProfileTabs {account} active={activeTab} />
      {/if}

      {#if activeTab === 'rating'}
        <section aria-labelledby="rating-title">
          <h2 id="rating-title" class="account-title">Rating</h2>
          {#if !reviews.ok}
            <p class="form-alert" role="alert">{reviews.message}</p>
          {:else if reviews.value.length}
            {@const average =
              reviews.value.reduce((sum, review) => sum + review.rating, 0) / reviews.value.length}
            <div class="rating-summary">
              <span class="rating-summary-label">Overall rating</span>
              <div class="rating-summary-score">
                <span class="rating-stars" aria-label={`${average.toFixed(1)} out of 5 stars`}
                  >{stars(Math.round(average))}</span
                >
                <strong>{average.toFixed(1)} <span>/ 5</span></strong>
              </div>
              <span class="rating-summary-count"
                >Based on {reviews.value.length}
                {reviews.value.length === 1 ? 'review' : 'reviews'}</span
              >
            </div>
          {/if}
          {#if reviews.ok}
            {#key account.id}
              <ReviewModeration reviews={reviews.value} enabled={moderating}>
                {#snippet children(checkbox, removeButton)}
                  {#if reviews.value.length === 0}
                    <p class="field-hint">No reviews yet.</p>
                  {:else}
                    <!-- svelte-ignore a11y_no_noninteractive_tabindex (The scroll area is keyboard accessible.) -->
                    <div
                      class="profile-review-scroll"
                      role="region"
                      aria-label="Reviews"
                      tabindex="0"
                    >
                      <ol class="profile-review-list">
                        {#each reviews.value as review (review.id)}
                          <li id={`review-${review.id}`}>
                            <div class="profile-review-heading">
                              <a
                                href={profileHref(
                                  {
                                    id: review.author_id,
                                    public_slug: review.author_public_slug,
                                  },
                                  'listings',
                                )}>{review.author_display_name}</a
                              >
                              <time datetime={review.created_at}
                                >{reviewDate(review.created_at)}</time
                              >
                            </div>
                            <div class="profile-review-body">
                              <div class="profile-review-content">
                                <div class="profile-review-rating">
                                  {@render checkbox(review)}
                                  <span
                                    class="rating-stars"
                                    aria-label={`${review.rating} out of 5 stars`}
                                    >{stars(review.rating)}</span
                                  >
                                  <strong>{review.rating}/5</strong>
                                </div>
                                {#if review.text}<p class="profile-review-text">
                                    {review.text}
                                  </p>{/if}
                              </div>
                              {#if moderating}
                                {@render removeButton(review)}
                              {:else if session.restored && session.account?.id !== review.author_id}
                                <ReportButton targetType="review" targetId={review.id} />
                              {/if}
                            </div>
                          </li>
                        {/each}
                      </ol>
                    </div>
                  {/if}
                {/snippet}
              </ReviewModeration>
            {/key}
          {/if}
        </section>
      {:else}
        <section aria-label="Public listings">
          {#if !listings.ok}
            <p class="form-alert" role="alert">{listings.message}</p>
          {:else if listings.items.length === 0}
            <p class="field-hint">No active listings published yet.</p>
          {:else}
            <div class="listing-grid marketplace-grid">
              {#each listings.items as listing (listing.id)}
                <LiveListingCard {listing} />
              {/each}
            </div>
            {#if listings.total > listings.items.length}
              <p class="field-hint">
                Showing {listings.items.length} of {listings.total} active listings.
              </p>
            {/if}
          {/if}
        </section>
      {/if}
    </section>
  {/if}
</div>

<style>
  .profile-loading {
    min-height: 100vh;
  }

  .profile-card {
    width: 100%;
    max-width: none;
    margin-inline: auto;
  }

  .profile-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }

  .profile-card h1 {
    margin: 8px 0 4px;
    font-size: clamp(32px, 6vw, 48px);
    letter-spacing: -1.5px;
    min-width: 0;
    overflow-wrap: anywhere;
  }

  .profile-card > div:first-child .field-hint {
    text-transform: capitalize;
  }

  .rating-summary {
    display: grid;
    grid-template-columns: auto 1fr auto;
    align-items: center;
    gap: 8px 20px;
    margin-top: 18px;
    padding: 18px 22px;
    border: 1px solid #ffd1c9;
    border-left: 4px solid var(--accent);
    background: #fff4f1;
  }

  .rating-summary-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }

  .rating-summary-score {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 8px 14px;
  }

  .rating-stars {
    margin: 0;
    color: var(--accent);
    font-size: 18px;
    letter-spacing: 0.06em;
  }

  .rating-summary-score .rating-stars {
    font-size: 24px;
  }

  .rating-summary-score strong {
    font-size: 22px;
  }

  .rating-summary-score strong span {
    color: var(--muted);
    font-size: 14px;
    font-weight: 500;
  }

  .rating-summary-count {
    color: var(--muted);
    font-size: 13px;
  }

  .profile-review-scroll {
    max-block-size: min(55dvh, 36rem);
    overflow-y: auto;
    margin-block-start: 18px;
  }

  .profile-review-list {
    display: grid;
    gap: 12px;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .profile-review-list li {
    padding: 18px 20px;
    border: 1px solid var(--line);
    background: #fff;
    scroll-margin-block-start: 6rem;
  }

  .profile-review-list li:target {
    border-color: var(--accent);
  }

  .profile-review-heading {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
    font-size: 13px;
    font-weight: 600;
  }

  .profile-review-heading > a {
    justify-self: start;
    text-decoration: underline;
    text-decoration-color: var(--line);
    text-underline-offset: 3px;
    overflow-wrap: anywhere;
  }

  .profile-review-heading time {
    color: var(--muted);
    font-weight: 400;
  }

  .profile-review-body {
    display: flex;
    align-items: flex-end;
    gap: 8px;
  }

  .profile-review-content {
    flex: 1;
    min-width: 0;
  }

  .profile-review-rating {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .profile-review-rating .rating-stars {
    font-size: 16px;
  }

  .profile-review-rating strong {
    padding: 3px 8px;
    background: var(--surface);
    font-size: 12px;
  }

  .profile-review-text {
    margin: 8px 0 0;
    font-size: 14px;
    line-height: 1.6;
    white-space: pre-line;
    overflow-wrap: anywhere;
  }

  @media (max-width: 640px) {
    .rating-summary {
      grid-template-columns: 1fr;
      gap: 8px;
      padding: 16px 18px;
    }
  }
</style>
