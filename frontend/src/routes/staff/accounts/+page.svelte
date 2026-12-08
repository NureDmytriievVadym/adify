<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { type LoadResult } from '#lib/catalog/request.ts';
  import {
    fetchAccount,
    findAccounts,
    formatMoment,
    kindLabel,
    moderate,
    statusLabel,
    type ModeratedAccount,
    type ModeratedAccountDetail,
    type SanctionAction,
  } from '#lib/sanctions/api.ts';

  // FR-067, FR-068, FR-104 (ADY-038): moderators warn, suspend, or ban a customer or
  // provider. Appeals arrive by support email; another moderator or an administrator
  // reinstates the account. Staff accounts are managed by administrators elsewhere.

  let query = $state('');
  let results = $state<LoadResult<ModeratedAccount[]> | null>(null);
  let selected = $state<ModeratedAccountDetail | null>(null);
  let loadError = $state('');
  let reason = $state('');
  let reasonError = $state('');
  let message = $state('');
  let notice = $state('');
  let busy = $state(false);
  let confirmation: Confirmation | null = $state(null);
  let noticeBox = $state<HTMLElement>();
  let detailHeading = $state<HTMLElement>();

  const accountId = $derived(session.account?.id);
  const isStaff = $derived(
    session.account?.role === 'moderator' || session.account?.role === 'administrator',
  );

  $effect(() => {
    if (!accountId || !isStaff) return;
    void search();
  });

  async function search(event?: SubmitEvent) {
    event?.preventDefault();
    results = await findAccounts(query.trim());
  }

  async function open(account: ModeratedAccount) {
    loadError = '';
    message = '';
    notice = '';
    reason = '';
    reasonError = '';
    const result = await fetchAccount(account.id);
    if (!result.ok) {
      loadError = result.message;
      return;
    }
    selected = result.value;
    await tick();
    detailHeading?.focus();
  }

  const done: Record<SanctionAction, string> = {
    warn: 'is warned. The warning shows on their account page.',
    suspend: 'is suspended. Their sessions have ended.',
    ban: 'is banned. Their email and phone cannot register again.',
    reinstate: 'is reinstated and can sign in again.',
  };

  async function run(action: SanctionAction) {
    if (!selected) return;
    const account = selected;
    busy = true;
    message = '';
    notice = '';
    const result = await moderate(account.id, action, reason.trim());
    busy = false;
    if (!result.ok) {
      reasonError = result.fieldErrors.reason ?? '';
      message = result.message ?? '';
      return;
    }
    selected = result.value;
    reason = '';
    notice = `${account.display_name} ${done[action]}`;
    await search();
    await tick();
    noticeBox?.focus();
  }

  async function request(action: SanctionAction) {
    message = '';
    notice = '';
    reasonError = reason.trim() ? '' : 'Enter the reason for this step.';
    if (reasonError) {
      await tick();
      document.getElementById('sanction-reason')?.focus();
      return;
    }
    if (!selected) return;
    const name = selected.display_name;
    if (action === 'suspend') {
      confirmation = {
        title: `Suspend ${name}?`,
        message:
          'They are signed out and cannot sign in for the suspension duration set by administrators. Access returns by itself after it.',
        confirmLabel: 'Suspend',
        danger: true,
        run: () => void run('suspend'),
      };
    } else if (action === 'ban') {
      confirmation = {
        title: `Ban ${name} permanently?`,
        message:
          'They are signed out for good, and their email address and phone number cannot register again. Only an appeal reviewed by another moderator lifts it.',
        confirmLabel: 'Ban permanently',
        danger: true,
        run: () => void run('ban'),
      };
    } else {
      await run(action);
    }
  }
</script>

<svelte:head><title>Account actions — Adify</title></svelte:head>

<div class="container page-content register-page staff-page">
  <div class="page-intro">
    <span class="eyebrow">MODERATION</span>
    <h1>Account<br /><span>actions.</span></h1>
    <p>
      Warn, suspend, or permanently ban a customer or provider who breaks the marketplace rules. Ban
      appeals arrive by support email and are reviewed by another moderator or an administrator.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in with a staff account to moderate accounts.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isStaff}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Moderators only</h2>
      <p class="field-hint">
        Only moderators and administrators can warn, suspend, or ban accounts.
      </p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else}
    {#if notice}
      <div
        class="settings-notice staff-page-notice"
        role="status"
        tabindex="-1"
        bind:this={noticeBox}
      >
        <p>{notice}</p>
      </div>
    {/if}
    {#if message || loadError}
      <p class="form-alert staff-page-notice" role="alert">{message || loadError}</p>
    {/if}

    <div class="sanction-columns">
      <section class="register-card" aria-labelledby="find-title">
        <h2 id="find-title" class="account-title">Find an account</h2>
        <form class="sanction-search" role="search" onsubmit={search}>
          <div class="form-field">
            <label for="account-query">Name, email, or phone</label>
            <input id="account-query" bind:value={query} maxlength="100" autocomplete="off" />
          </div>
          <button class="button button-outline button-small" type="submit">Search</button>
        </form>
        {#if !results}
          <p class="field-hint" role="status">Loading the accounts…</p>
        {:else if !results.ok}
          <p class="form-alert" role="alert">{results.message}</p>
        {:else if results.value.length === 0}
          <p class="field-hint">No customer or provider matches.</p>
        {:else}
          <ul class="sanction-results">
            {#each results.value as account (account.id)}
              <li>
                <button
                  type="button"
                  class="sanction-result"
                  aria-current={selected?.id === account.id ? 'true' : undefined}
                  onclick={() => open(account)}
                >
                  <span>
                    <strong>{account.display_name}</strong>
                    <span class="field-hint">{account.email} · {account.role}</span>
                  </span>
                  <span
                    class="staff-badge"
                    class:suspended={account.status === 'suspended'}
                    class:banned={account.status === 'banned'}>{statusLabel[account.status]}</span
                  >
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      </section>

      {#if selected}
        <section class="register-card staff-card" aria-labelledby="account-title">
          <div class="staff-card-head">
            <div>
              <h2 id="account-title" class="account-title" tabindex="-1" bind:this={detailHeading}>
                {selected.display_name}
              </h2>
              <p class="field-hint">{selected.email} · {selected.phone}</p>
            </div>
            <span
              class="staff-badge"
              class:suspended={selected.status === 'suspended'}
              class:banned={selected.status === 'banned'}>{statusLabel[selected.status]}</span
            >
          </div>
          <dl class="staff-details">
            <div>
              <dt>Role</dt>
              <dd>{selected.role}</dd>
            </div>
            <div>
              <dt>Registered</dt>
              <dd>{formatMoment(selected.created_at)}</dd>
            </div>
            {#if selected.suspended_until}
              <div>
                <dt>Suspended until</dt>
                <dd>{formatMoment(selected.suspended_until)}</dd>
              </div>
            {/if}
          </dl>

          <form
            class="sanction-form"
            novalidate
            onsubmit={(event) => {
              event.preventDefault();
              void request('warn');
            }}
          >
            <div class="form-field">
              <label for="sanction-reason">Reason</label>
              <textarea
                id="sanction-reason"
                rows="3"
                maxlength="2000"
                bind:value={reason}
                aria-invalid={reasonError ? 'true' : undefined}
                aria-describedby={reasonError ? 'sanction-reason-error' : 'sanction-reason-hint'}
              ></textarea>
              <p class="field-hint" id="sanction-reason-hint">
                A warning's reason is shown to the user. For a reinstatement, note the appeal
                outcome.
              </p>
              {#if reasonError}
                <p class="field-error" id="sanction-reason-error">{reasonError}</p>
              {/if}
            </div>
            <div class="staff-card-actions">
              {#if selected.status === 'banned'}
                <button
                  class="button button-dark button-small"
                  type="button"
                  disabled={busy}
                  onclick={() => request('reinstate')}>Lift the ban</button
                >
              {:else}
                <button class="button button-outline button-small" type="submit" disabled={busy}
                  >Warn</button
                >
                {#if selected.status === 'suspended'}
                  <button
                    class="button button-dark button-small"
                    type="button"
                    disabled={busy}
                    onclick={() => request('reinstate')}>Lift the suspension</button
                  >
                {:else}
                  <button
                    class="button button-outline button-small"
                    type="button"
                    disabled={busy}
                    onclick={() => request('suspend')}>Suspend</button
                  >
                {/if}
                <button
                  class="button button-small delete-confirm"
                  type="button"
                  disabled={busy}
                  onclick={() => request('ban')}>Ban permanently</button
                >
              {/if}
            </div>
          </form>

          <div class="settings-history">
            <h3 class="sanction-history-title">Moderation history</h3>
            {#if selected.history.length === 0}
              <p class="field-hint">No moderation steps yet.</p>
            {:else}
              <div class="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">When</th>
                      <th scope="col">Step</th>
                      <th scope="col">Reason</th>
                      <th scope="col">By</th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each selected.history as step (step.id)}
                      <tr>
                        <td>{formatMoment(step.created_at)}</td>
                        <td
                          >{kindLabel[step.kind]}{step.ends_at
                            ? ` until ${formatMoment(step.ends_at)}`
                            : ''}</td
                        >
                        <td class="sanction-reason">{step.reason}</td>
                        <td>{step.created_by}</td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
              </div>
            {/if}
          </div>
        </section>
      {:else}
        <section class="register-card">
          <p class="field-hint">Choose an account to see its history and take a step.</p>
        </section>
      {/if}
    </div>
  {/if}
</div>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
