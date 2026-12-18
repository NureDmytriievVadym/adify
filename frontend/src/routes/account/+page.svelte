<script lang="ts">
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import Icon from '#lib/components/Icon.svelte';
  import { session, signOut } from '#lib/accounts/session.svelte.ts';
  import VerificationStep from '#lib/components/VerificationStep.svelte';
  import ConnectedWebsites from '#lib/components/ConnectedWebsites.svelte';
  import SocialAccounts from '#lib/components/SocialAccounts.svelte';
  import { fetchStatus, type VerificationStatus } from '#lib/accounts/verification.ts';
  import { formatIban, savePayoutIban, validateIban } from '#lib/accounts/payout.ts';
  import { canModerate } from '#lib/moderation/api.ts';
  import { fetchMyWarnings, formatMoment, type Warning } from '#lib/sanctions/api.ts';

  const moderating = $derived(canModerate(session.account?.role));
  const status = (verified: boolean) => (verified ? 'Verified' : 'Not verified');
  // The verification email links here with its code so it can be entered with one click.
  const emailCode = $derived(page.url.searchParams.get('email_code') ?? '');

  let verification: VerificationStatus | null = $state(null);
  let warnings: Warning[] = $state([]);
  let statusFor: string | null = null;
  $effect(() => {
    const id = session.account?.id ?? null;
    if (!id || id === statusFor) return;
    statusFor = id;
    fetchStatus().then((result) => (verification = result));
    // FR-067: warnings from moderators, shown to customers and providers.
    warnings = [];
    if (session.account?.role === 'customer' || session.account?.role === 'provider') {
      fetchMyWarnings().then((result) => (warnings = result.ok ? result.value : []));
    }
  });

  // FR-093 (ADY-028): where the provider's payouts go.
  let iban = $state('');
  let ibanError: string | null = $state(null);
  let ibanSaved = $state(false);
  let savingIban = $state(false);

  async function saveIban(event: SubmitEvent) {
    event.preventDefault();
    ibanSaved = false;
    ibanError = validateIban(iban);
    if (ibanError) return;
    savingIban = true;
    const result = await savePayoutIban(iban);
    savingIban = false;
    if (!result.ok) {
      ibanError = result.message;
      return;
    }
    session.account = result.account;
    iban = '';
    ibanSaved = true;
  }

  async function leave() {
    await signOut();
    await goto('/sign-in');
  }
</script>

<svelte:head><title>Your account — Adify</title></svelte:head>

<div class="container page-content register-page">
  <div class="page-intro">
    <span class="eyebrow">YOUR ACCOUNT</span>
    {#if session.account}
      <h1>Hello,<br /><span>{session.account.display_name}.</span></h1>
      <p>Your account details. Only your phone number is ever shown to other users.</p>
    {:else}
      <h1>Your<br /><span>account.</span></h1>
    {/if}
  </div>

  {#if session.account}
    {#if warnings.length}
      <section class="register-card account-warnings" aria-labelledby="warnings-title">
        <h2 id="warnings-title" class="account-title">
          {warnings.length === 1 ? 'A warning from moderators' : 'Warnings from moderators'}
        </h2>
        <ul>
          {#each warnings as warning (warning.id)}
            <li>
              <p>{warning.reason}</p>
              <span class="field-hint">{formatMoment(warning.created_at)}</span>
            </li>
          {/each}
        </ul>
        <p class="field-hint">
          Breaking the marketplace rules again can lead to a suspension or a permanent ban.
        </p>
      </section>
    {/if}
    <div class="account-columns">
      <section class="register-card" aria-labelledby="profile-title">
        <h2 id="profile-title" class="account-title">Profile</h2>
        <dl class="account-details">
          <div>
            <dt>Role</dt>
            <dd class="account-role">{session.account.role}</dd>
          </div>
          <div>
            <dt>Email address</dt>
            <dd>{session.account.email} · {status(session.account.email_verified)}</dd>
          </div>
          <div>
            <dt>Phone number</dt>
            <dd>{session.account.phone} · {status(session.account.phone_verified)}</dd>
          </div>
        </dl>

        {#if session.account.role === 'customer' || session.account.role === 'provider'}
          <a class="button button-dark register-submit" href="/listings/new"
            >{session.account.role === 'customer'
              ? 'Create an ad request'
              : 'Create an ad offering'}
            <Icon name="arrow" /></a
          >
          <a class="button button-outline register-submit" href="/listings/mine">My listings</a>
        {:else if session.account.role === 'administrator'}
          <a class="button button-dark register-submit" href="/admin/staff"
            >Staff accounts <Icon name="arrow" /></a
          >
          <a class="button button-outline register-submit" href="/staff">Staff panel</a>
        {:else if session.account.role === 'moderator'}
          <a class="button button-dark register-submit" href="/staff"
            >Moderation panel <Icon name="arrow" /></a
          >
        {/if}
        <button class="button button-outline register-submit" type="button" onclick={leave}
          >Sign out</button
        >
      </section>
      <section
        class="register-card verification-card"
        id="verification"
        aria-labelledby="verify-title"
      >
        <h2 id="verify-title" class="account-title">Verification</h2>
        <p class="field-hint">
          {moderating
            ? 'Manage the verified contact details for your account.'
            : session.account.email_verified && session.account.phone_verified
              ? 'Your email address and phone number are verified. You can reveal phone numbers, start chats, create listings, and place orders.'
              : 'Verify your email address and phone number to reveal phone numbers, start chats, create listings, and place orders.'}
        </p>
        <VerificationStep
          channel="email"
          destination={session.account.email}
          verified={session.account.email_verified}
          status={verification?.email}
          initialCode={emailCode}
        />
        <VerificationStep
          channel="phone"
          destination={session.account.phone}
          verified={session.account.phone_verified}
          status={verification?.phone}
        />
      </section>
      {#if session.account.role === 'provider'}
        <section class="register-card payout-card" id="payouts" aria-labelledby="payout-title">
          <h2 id="payout-title" class="account-title">Payouts</h2>
          <p class="field-hint">
            When a customer accepts your work, Adify pays the order price less the platform fee to
            this account within 1–2 business days.
          </p>
          {#if session.account.payout_iban}
            <p class="payout-iban" data-testid="payout-iban">
              {formatIban(session.account.payout_iban)}
            </p>
          {/if}
          <form novalidate onsubmit={saveIban}>
            <div class="form-field">
              <label for="payout-iban"
                >{session.account.payout_iban ? 'Change the payout IBAN' : 'Payout IBAN'}</label
              >
              <input
                id="payout-iban"
                name="iban"
                autocomplete="off"
                spellcheck="false"
                placeholder="UA00 0000 0000 0000 0000 0000 0000 0"
                aria-invalid={ibanError ? 'true' : undefined}
                aria-describedby={ibanError ? 'payout-iban-error' : 'payout-iban-hint'}
                bind:value={iban}
              />
              <p class="field-hint" id="payout-iban-hint">
                A Ukrainian IBAN: UA and 27 digits. Spaces are fine.
              </p>
              {#if ibanError}<p class="field-error" id="payout-iban-error">{ibanError}</p>{/if}
            </div>
            {#if ibanSaved}<p class="field-hint" role="status">The payout IBAN is saved.</p>{/if}
            <button class="button button-dark register-submit" type="submit" disabled={savingIban}
              >{savingIban ? 'Saving…' : 'Save the IBAN'} <Icon name="arrow" /></button
            >
          </form>
        </section>
      {/if}
      {#if session.account.role === 'customer' || session.account.role === 'provider'}
        <SocialAccounts />
        <ConnectedWebsites />
      {/if}
    </div>
  {:else if session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in to see your account.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else}
    <p class="field-hint" role="status">Loading your account…</p>
  {/if}
</div>
