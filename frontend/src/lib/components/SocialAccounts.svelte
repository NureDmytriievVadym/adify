<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import { formatDay } from '#lib/accounts/websites.ts';
  import {
    accountName,
    disconnectAccount,
    fetchPlatforms,
    fetchSocialAccounts,
    startConnection,
    takeFlash,
    type Platform,
    type SocialAccount,
  } from '#lib/accounts/social.ts';

  let accounts: SocialAccount[] | null = $state(null);
  let platforms: Platform[] = $state([]);
  let loadFailed = $state(false);
  let chosen = $state('');
  let connectError: string | null = $state(null);
  let leaving = $state(false);
  let busyId: string | null = $state(null);
  let confirmId: string | null = $state(null);
  let feedback: Record<string, string> = $state({});
  let flash: string | null = $state(null);

  const SEPARATOR = ' · ';
  const chosenName = $derived(platforms.find((item) => item.key === chosen)?.name);

  $effect(() => {
    flash = takeFlash();
    Promise.all([fetchSocialAccounts(), fetchPlatforms()]).then(([found, offered]) => {
      accounts = found;
      loadFailed = found === null;
      platforms = offered ?? [];
      chosen = platforms[0]?.key ?? '';
    });
  });

  // The platform's consent screen opens in this tab and comes back to the callback page.
  async function go(platform: string, replaceId: string | null, onError: (msg: string) => void) {
    leaving = true;
    const result = await startConnection(platform, replaceId);
    if (result.ok) {
      window.location.assign(result.url);
      return;
    }
    leaving = false;
    onError(result.message);
  }

  function connect(event: SubmitEvent) {
    event.preventDefault();
    connectError = null;
    go(chosen, null, (message) => (connectError = message));
  }

  function replace(account: SocialAccount) {
    go(account.platform, account.id, (message) => (feedback[account.id] = message));
  }

  async function disconnect(account: SocialAccount) {
    busyId = account.id;
    const result = await disconnectAccount(account.id);
    busyId = null;
    confirmId = null;
    if (!result.ok) {
      feedback[account.id] = result.message;
      return;
    }
    accounts = (accounts ?? []).filter((item) => item.id !== account.id);
    flash = `${accountName(account)} on ${account.platform_name} is disconnected.`;
  }
</script>

<!-- Back from the platform through the browser history, the page may come from its cache. -->
<svelte:window onpageshow={(event) => event.persisted && (leaving = false)} />

<section
  class="register-card social-card"
  id="social-accounts"
  aria-labelledby="social-accounts-title"
>
  <h2 id="social-accounts-title" class="account-title">Social accounts</h2>
  <p class="field-hint">
    Connect an account to show that it is yours. The badge confirms ownership only, not audience
    size, performance, or advertising results. Adify never keeps the platform’s access tokens.
  </p>
  {#if flash}<p class="field-hint social-flash" role="status">{flash}</p>{/if}

  {#if loadFailed}
    <p class="field-error">Your social accounts could not be loaded. Reload the page.</p>
  {:else if accounts === null}
    <p class="field-hint" role="status">Loading your social accounts…</p>
  {:else}
    {#each accounts as account (account.id)}
      {@const name = accountName(account)}
      {@const details = [
        account.handle && account.handle !== name ? account.handle : null,
        `Verified on ${formatDay(account.verified_at)}`,
      ]
        .filter(Boolean)
        .join(SEPARATOR)}
      <div class="verification-step social-account" data-testid="social-account">
        <div class="verification-heading">
          <h3><span class="social-platform">{account.platform_name}</span> {name}</h3>
          <span class="verification-badge verified">Ownership verified</span>
        </div>
        <p class="field-hint">
          {details}{#if account.profile_url}{SEPARATOR}<a
              href={account.profile_url}
              target="_blank"
              rel="noopener noreferrer">View on {account.platform_name}</a
            >{/if}
        </p>
        {#if confirmId === account.id}
          <div class="website-actions" role="group" aria-label={`Disconnect ${name}?`}>
            <span class="field-hint">Disconnect {name}? Its badge goes away.</span>
            <button
              class="button button-dark button-small"
              type="button"
              disabled={busyId === account.id}
              onclick={() => disconnect(account)}>Disconnect</button
            >
            <button
              class="button button-outline button-small"
              type="button"
              onclick={() => (confirmId = null)}>Keep it</button
            >
          </div>
        {:else}
          <div class="website-actions">
            <button
              class="button button-outline button-small"
              type="button"
              disabled={leaving}
              aria-label={`Replace ${name} on ${account.platform_name}`}
              onclick={() => replace(account)}>Replace</button
            >
            <button
              class="button button-outline button-small"
              type="button"
              aria-label={`Disconnect ${name} on ${account.platform_name}`}
              onclick={() => (confirmId = account.id)}>Disconnect</button
            >
          </div>
        {/if}
        {#if feedback[account.id]}
          <p class="field-error" role="alert">{feedback[account.id]}</p>
        {/if}
      </div>
    {/each}

    {#if platforms.length}
      <form class="website-add" novalidate onsubmit={connect}>
        <div class="form-field">
          <label for="social-platform">Connect an account</label>
          <select
            id="social-platform"
            name="platform"
            aria-describedby={connectError ? 'social-platform-error' : 'social-platform-hint'}
            bind:value={chosen}
          >
            {#each platforms as platform (platform.key)}
              <option value={platform.key}>{platform.name}</option>
            {/each}
          </select>
          <p class="field-hint" id="social-platform-hint">
            You sign in on the platform’s own page and come back here.
          </p>
          {#if connectError}
            <p class="field-error" id="social-platform-error" role="alert">{connectError}</p>
          {/if}
        </div>
        <button class="button button-dark register-submit" type="submit" disabled={leaving}
          >{leaving ? 'Opening…' : `Connect with ${chosenName}`} <Icon name="arrow" /></button
        >
      </form>
    {:else}
      <p class="field-hint">Social account verification is unavailable right now.</p>
    {/if}
  {/if}
</section>
