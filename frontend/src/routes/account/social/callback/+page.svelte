<script lang="ts">
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import { restoreSession, session } from '#lib/accounts/session.svelte.ts';
  import { accountName, completeConnection, leaveFlash } from '#lib/accounts/social.ts';

  // The platform sends the user back here with a code, or an error when consent failed.
  let failure: string | null = $state(null);
  let signedOut = $state(false);
  let sent = false;

  $effect(() => {
    if (sent) return;
    sent = true;
    const query = page.url.searchParams;
    const returned = {
      state: query.get('state') ?? '',
      code: query.get('code'),
      error: query.get('error'),
    };
    restoreSession().then(async () => {
      if (!session.account) {
        signedOut = true;
        return;
      }
      const result = await completeConnection(returned);
      if (!result.ok) {
        failure = result.message;
        return;
      }
      const name = accountName(result.account);
      const platform = result.account.platform_name;
      leaveFlash(
        result.replaced
          ? `${name} on ${platform} replaced the previous account and is verified.`
          : `${name} on ${platform} is verified.`,
      );
      await goto('/account#social-accounts', { replaceState: true });
    });
  });
</script>

<svelte:head><title>Connecting your account — Adify</title></svelte:head>

<div class="container page-content register-page">
  <div class="page-intro">
    <span class="eyebrow">SOCIAL ACCOUNTS</span>
    <h1>Connecting<br /><span>your account.</span></h1>
  </div>
  <section class="register-card" aria-labelledby="social-callback-title">
    {#if failure}
      <h2 id="social-callback-title" class="account-title">Verification unavailable</h2>
      <p class="field-error" role="alert">{failure}</p>
      <a class="button button-dark register-submit" href="/account#social-accounts"
        >Back to your account</a
      >
    {:else if signedOut}
      <h2 id="social-callback-title" class="account-title">Sign in first</h2>
      <p class="field-hint">
        Your session ended before the platform answered. Sign in, then connect the account again
        from your account page.
      </p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in</a>
    {:else}
      <h2 id="social-callback-title" class="account-title">Checking with the platform</h2>
      <p class="field-hint" role="status">Confirming which account is yours…</p>
    {/if}
  </section>
</div>
