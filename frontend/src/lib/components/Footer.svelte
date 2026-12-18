<script lang="ts">
  import Brand from './Brand.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { canModerate } from '#lib/moderation/api.ts';

  const moderating = $derived(canModerate(session.account?.role));
</script>

<footer class="site-footer">
  <div class="container">
    <div class="footer-main">
      <div>
        <Brand inverse href={moderating ? '/listings' : '/'} />
        <p>A better place to find your<br />next advertising partnership.</p>
      </div>
      <div class="footer-links">
        <h2>Explore</h2>
        <a href="/listings">Marketplace</a>
        {#if moderating}
          <a href="/reports">Reports</a>
        {:else}
          <a href="/how-it-works">How it works</a>
          <a href="/orders">Orders preview</a>
        {/if}
      </div>
      <div class="footer-note">
        <span class="eyebrow">Built for connections</span>
        <p>For the brands with a story.<br />And the people who can share it.</p>
      </div>
    </div>
    <div class="footer-bottom">
      <span>© {new Date().getFullYear()} Adify</span><span>Website preview · Sample content</span>
      <nav class="footer-policies" aria-label="Policies">
        <a href="/legal/terms-of-service">Terms</a>
        <a href="/legal/privacy-policy">Privacy</a>
        <a href="/legal">All policies</a>
      </nav>
    </div>
  </div>
</footer>
