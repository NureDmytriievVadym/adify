<script lang="ts">
  import { profileHref, type PublicAccount } from '#lib/accounts/public.ts';

  let {
    account,
    active,
    ownProfile = false,
  }: {
    account: PublicAccount;
    active: 'profile' | 'rating';
    ownProfile?: boolean;
  } = $props();

  const listingsHref = $derived(ownProfile ? '/account' : profileHref(account, 'listings'));
  const ratingHref = $derived(profileHref(account));
</script>

<nav class="profile-tabs" aria-label="Profile sections">
  <a href={listingsHref} aria-current={active === 'profile' ? 'page' : undefined}
    >{ownProfile ? 'Profile' : 'Listings'}</a
  >
  <a href={ratingHref} aria-current={active === 'rating' ? 'page' : undefined}>Rating</a>
</nav>

<style>
  .profile-tabs {
    display: flex;
    gap: 24px;
    border-bottom: 1px solid var(--line);
  }

  .profile-tabs a {
    padding: 0 2px 12px;
    border-bottom: 2px solid transparent;
    color: var(--muted);
    font-size: 13px;
    font-weight: 600;
  }

  .profile-tabs a[aria-current='page'] {
    border-color: var(--accent);
    color: var(--ink);
  }
</style>
