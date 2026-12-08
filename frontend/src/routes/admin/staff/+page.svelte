<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { type LoadResult } from '#lib/catalog/request.ts';
  import {
    actionLabel,
    createStaff,
    deactivateStaff,
    emptyDraft,
    fetchStaff,
    fetchStaffChanges,
    reactivateStaff,
    sendStaffPasswordReset,
    statusLabel,
    type StaffAccount,
    type StaffChange,
    type StaffDraft,
  } from '#lib/staff/api.ts';

  // FR-109–FR-112, FR-116: administrators create and (de)activate moderators and other
  // administrators. The last active administrator cannot be deactivated.

  let loaded = $state<LoadResult<StaffAccount[]> | null>(null);
  let accounts = $state<StaffAccount[]>([]);
  let history = $state<LoadResult<StaffChange[]> | null>(null);
  let draft = $state<StaffDraft>(emptyDraft());
  let errors = $state<Record<string, string>>({});
  let message = $state('');
  let notice = $state('');
  let creating = $state(false);
  let busy = $state<string | null>(null);
  let form = $state<HTMLFormElement>();
  let noticeBox = $state<HTMLElement>();

  const accountId = $derived(session.account?.id);
  const isAdministrator = $derived(session.account?.role === 'administrator');

  $effect(() => {
    if (!accountId || !isAdministrator) return;
    loaded = null;
    void loadAccounts();
    void loadHistory();
  });

  async function loadAccounts() {
    const result = await fetchStaff();
    loaded = result;
    if (result.ok) accounts = result.value;
  }

  async function loadHistory() {
    history = await fetchStaffChanges();
  }

  const date = (iso: string | null, fallback = 'Never') =>
    iso
      ? new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(
          new Date(iso),
        )
      : fallback;

  function validationProblems(value: StaffDraft): Record<string, string> {
    const problems: Record<string, string> = {};
    if (!value.display_name.trim()) problems.display_name = 'Enter a display name.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.email.trim()))
      problems.email = 'Enter a valid email address.';
    const phone = value.phone.replace(/[\s()-]/g, '');
    if (!/^\+380\d{9}$/.test(phone))
      problems.phone = 'Enter a Ukrainian phone number in the format +380XXXXXXXXX.';
    if (value.password.length < 8 || !/[A-Za-z]/.test(value.password) || !/\d/.test(value.password))
      problems.password = 'Use at least 8 characters, including at least one letter and one digit.';
    else if (new TextEncoder().encode(value.password).length > 72)
      problems.password = 'Use at most 72 bytes.';
    return problems;
  }

  async function focusFirstError() {
    await tick();
    const target =
      form?.querySelector<HTMLElement>('[aria-invalid="true"]') ??
      form?.querySelector<HTMLElement>('.form-alert');
    target?.focus();
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    message = '';
    notice = '';
    errors = validationProblems(draft);
    if (Object.keys(errors).length) return focusFirstError();

    creating = true;
    const result = await createStaff({ ...draft, display_name: draft.display_name.trim() });
    creating = false;
    if (!result.ok) {
      errors = result.fieldErrors;
      message = result.message ?? 'The staff account could not be created. Try again.';
      return focusFirstError();
    }
    notice = `Created ${result.value.role} ${result.value.display_name}. Share the initial password securely, or email a reset link below.`;
    draft = emptyDraft();
    await Promise.all([loadAccounts(), loadHistory()]);
    await tick();
    noticeBox?.focus();
  }

  async function act(kind: 'deactivate' | 'reactivate' | 'reset', account: StaffAccount) {
    busy = account.id;
    message = '';
    notice = '';
    const result =
      kind === 'deactivate'
        ? await deactivateStaff(account.id)
        : kind === 'reactivate'
          ? await reactivateStaff(account.id)
          : await sendStaffPasswordReset(account.id);
    busy = null;

    if (!result.ok) {
      message =
        result.message ??
        result.fieldErrors.status ??
        'The staff account could not be changed. Try again.';
      return;
    }
    notice =
      kind === 'deactivate'
        ? `${account.display_name} is deactivated. Sign-in is blocked immediately.`
        : kind === 'reactivate'
          ? `${account.display_name} can sign in again.`
          : `A password reset link was emailed to ${account.email}.`;
    await Promise.all([loadAccounts(), loadHistory()]);
    await tick();
    noticeBox?.focus();
  }
</script>

<svelte:head><title>Staff accounts — Adify</title></svelte:head>

<div class="container page-content register-page staff-page">
  <div class="page-intro">
    <span class="eyebrow">ADMINISTRATION</span>
    <h1>Staff<br /><span>accounts.</span></h1>
    <p>
      Moderators and administrators sign in on the web only. Public registration never creates a
      staff account, and the last active administrator cannot be deactivated.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in as an administrator to manage staff accounts.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isAdministrator}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Administrators only</h2>
      <p class="field-hint">Only an administrator can create or deactivate staff accounts.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !loaded}
    <p class="field-hint" role="status">Loading the staff accounts…</p>
  {:else if !loaded.ok}
    <section class="register-card" role="alert">
      <h2 class="account-title">
        {loaded.reason === 'forbidden' ? 'Administrators only' : 'Something went wrong'}
      </h2>
      <p class="field-hint">{loaded.message}</p>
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
    {#if message}
      <p class="form-alert staff-page-notice" role="alert" tabindex="-1">{message}</p>
    {/if}

    <form
      class="register-card staff-create"
      novalidate
      bind:this={form}
      onsubmit={submit}
      aria-label="Create a staff account"
    >
      <h2 class="account-title">Create a staff account</h2>
      <p class="field-hint">
        The account is active immediately. Its email and phone are treated as verified because an
        administrator vouches for them.
      </p>
      <div class="staff-create-fields">
        <div class="form-field">
          <label for="staff-name">Display name</label>
          <input
            id="staff-name"
            name="display_name"
            bind:value={draft.display_name}
            autocomplete="off"
            aria-invalid={errors.display_name ? 'true' : undefined}
            aria-describedby={errors.display_name ? 'staff-name-error' : undefined}
          />
          {#if errors.display_name}
            <p class="field-error" id="staff-name-error">{errors.display_name}</p>
          {/if}
        </div>
        <div class="form-field">
          <label for="staff-email">Email address</label>
          <input
            id="staff-email"
            name="email"
            type="email"
            bind:value={draft.email}
            autocomplete="off"
            aria-invalid={errors.email ? 'true' : undefined}
            aria-describedby={errors.email ? 'staff-email-error' : undefined}
          />
          {#if errors.email}
            <p class="field-error" id="staff-email-error">{errors.email}</p>
          {/if}
        </div>
        <div class="form-field">
          <label for="staff-phone">Phone number</label>
          <input
            id="staff-phone"
            name="phone"
            type="tel"
            bind:value={draft.phone}
            placeholder="+380XXXXXXXXX"
            autocomplete="off"
            aria-invalid={errors.phone ? 'true' : undefined}
            aria-describedby={errors.phone ? 'staff-phone-error' : undefined}
          />
          {#if errors.phone}
            <p class="field-error" id="staff-phone-error">{errors.phone}</p>
          {/if}
        </div>
        <div class="form-field">
          <label for="staff-role">Role</label>
          <select id="staff-role" name="role" bind:value={draft.role}>
            <option value="moderator">Moderator</option>
            <option value="administrator">Administrator</option>
          </select>
        </div>
        <div class="form-field">
          <label for="staff-password">Initial password</label>
          <input
            id="staff-password"
            name="password"
            type="password"
            bind:value={draft.password}
            autocomplete="new-password"
            aria-invalid={errors.password ? 'true' : undefined}
            aria-describedby={errors.password ? 'staff-password-error' : 'staff-password-hint'}
          />
          <p class="field-hint" id="staff-password-hint">
            At least 8 characters with a letter and a digit. Share it securely; a reset link can be
            emailed later.
          </p>
          {#if errors.password}
            <p class="field-error" id="staff-password-error">{errors.password}</p>
          {/if}
        </div>
      </div>
      <div class="edit-actions">
        <button class="button button-dark" type="submit" disabled={creating}>
          {creating ? 'Creating…' : 'Create staff account'}
          <Icon name="arrow" />
        </button>
      </div>
    </form>

    <section class="staff-list-section" aria-labelledby="staff-list-title">
      <h2 id="staff-list-title" class="account-title">Staff accounts</h2>
      {#if accounts.length === 0}
        <p class="field-hint">No staff accounts. Create the first moderator above.</p>
      {:else}
        <ul class="staff-list">
          {#each accounts as account (account.id)}
            <li class="register-card staff-card">
              <div class="staff-card-head">
                <div>
                  <h3>{account.display_name}</h3>
                  <p class="field-hint">{account.email} · {account.phone}</p>
                </div>
                <span
                  class:deactivated={Boolean(account.deactivated_at)}
                  class:suspended={account.status === 'suspended' && !account.deactivated_at}
                  class:banned={account.status === 'banned'}
                  class="staff-badge">{statusLabel(account)}</span
                >
              </div>
              <dl class="staff-details">
                <div>
                  <dt>Role</dt>
                  <dd>{account.role}</dd>
                </div>
                <div>
                  <dt>Created</dt>
                  <dd>{date(account.created_at)}</dd>
                </div>
                <div>
                  <dt>Last sign-in</dt>
                  <dd>{date(account.last_login_at, 'Never signed in')}</dd>
                </div>
                {#if account.deactivated_at}
                  <div>
                    <dt>Deactivated</dt>
                    <dd>{date(account.deactivated_at)}</dd>
                  </div>
                {/if}
              </dl>
              {#if account.last_active_administrator}
                <p class="field-hint">
                  This is the last active administrator, so it cannot be deactivated. Create or
                  reactivate another administrator first.
                </p>
              {/if}
              <div class="staff-card-actions">
                {#if account.status === 'active'}
                  <button
                    class="button button-outline button-small"
                    type="button"
                    disabled={busy === account.id || account.last_active_administrator}
                    title={account.last_active_administrator
                      ? 'The last active administrator cannot be deactivated.'
                      : undefined}
                    onclick={() => act('deactivate', account)}
                    >Deactivate {account.display_name}</button
                  >
                  <button
                    class="button button-outline button-small"
                    type="button"
                    disabled={busy === account.id}
                    onclick={() => act('reset', account)}
                    >Send password reset to {account.display_name}</button
                  >
                {:else if account.deactivated_at}
                  <button
                    class="button button-outline button-small"
                    type="button"
                    disabled={busy === account.id}
                    onclick={() => act('reactivate', account)}
                    >Reactivate {account.display_name}</button
                  >
                {/if}
              </div>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    <section
      class="register-card settings-history staff-history"
      aria-labelledby="staff-history-title"
    >
      <h2 id="staff-history-title" class="account-title">Staff change history</h2>
      {#if !history}
        <p class="field-hint" role="status">Loading the history…</p>
      {:else if !history.ok}
        <p class="form-alert" role="alert">{history.message}</p>
      {:else if history.value.length === 0}
        <p class="field-hint">No staff changes yet.</p>
      {:else}
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Account</th>
                <th scope="col">Change</th>
                <th scope="col">Administrator</th>
              </tr>
            </thead>
            <tbody>
              {#each history.value as change (change.id)}
                <tr>
                  <td>{date(change.changed_at)}</td>
                  <td>{change.display_name || change.target_id}</td>
                  <td>{actionLabel(change.action)}</td>
                  <td>{change.changed_by}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
    </section>
  {/if}
</div>
