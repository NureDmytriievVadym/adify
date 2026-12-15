<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { type LoadResult } from '#lib/catalog/request.ts';
  import { formatUah } from '#lib/listings/catalog.ts';
  import {
    auditLabel,
    fetchChargeableOrders,
    fetchChargebacks,
    openChargeback,
    payoutLabel,
    resolveChargeback,
    type ChargeableOrder,
    type Chargeback,
  } from '#lib/chargebacks/api.ts';

  // FR-099 (ADY-033): monobank runs a chargeback when a cardholder disputes a charged payment.
  // The administrator records it here, which freezes the order's funds and blocks its payout,
  // and marks it resolved when monobank closes it. Separate from Adify's order disputes.

  let loaded = $state<LoadResult<Chargeback[]> | null>(null);
  let chargeable = $state<LoadResult<ChargeableOrder[]> | null>(null);
  let reasons = $state<Record<string, string>>({});
  let notes = $state<Record<string, string>>({});
  let errors = $state<Record<string, string>>({});
  let message = $state('');
  let notice = $state('');
  let busy = $state<string | null>(null);
  let noticeBox = $state<HTMLElement>();

  const accountId = $derived(session.account?.id);
  const isAdministrator = $derived(session.account?.role === 'administrator');

  $effect(() => {
    if (!accountId || !isAdministrator) return;
    loaded = null;
    void refresh();
  });

  async function refresh() {
    [loaded, chargeable] = await Promise.all([fetchChargebacks(), fetchChargeableOrders()]);
  }

  const date = (iso: string) =>
    new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(
      new Date(iso),
    );

  const shortId = (id: string) => id.slice(0, 8);

  async function done(text: string) {
    notice = text;
    await refresh();
    await tick();
    noticeBox?.focus();
  }

  async function record(order: ChargeableOrder) {
    const key = `reason-${order.id}`;
    const reason = (reasons[order.id] ?? '').trim();
    message = '';
    notice = '';
    errors = {};
    if (!reason) {
      errors = { [key]: 'Enter the reason monobank reported.' };
      await tick();
      document.getElementById(key)?.focus();
      return;
    }
    busy = order.id;
    const result = await openChargeback(order.id, reason);
    busy = null;
    if (!result.ok) {
      errors = result.fieldErrors.reason ? { [key]: result.fieldErrors.reason } : {};
      message = result.message ?? '';
      return;
    }
    reasons[order.id] = '';
    await done(
      `Chargeback recorded for “${order.listing_title}”. The funds are frozen and the payout is on hold.`,
    );
  }

  async function resolve(chargeback: Chargeback) {
    const key = `note-${chargeback.id}`;
    const note = (notes[chargeback.id] ?? '').trim();
    message = '';
    notice = '';
    errors = {};
    if (!note) {
      errors = { [key]: 'Enter how monobank resolved the chargeback.' };
      await tick();
      document.getElementById(key)?.focus();
      return;
    }
    busy = chargeback.id;
    const result = await resolveChargeback(chargeback.id, note);
    busy = null;
    if (!result.ok) {
      errors = result.fieldErrors.note ? { [key]: result.fieldErrors.note } : {};
      message = result.message ?? '';
      return;
    }
    notes[chargeback.id] = '';
    await done(
      `Chargeback for “${chargeback.order.listing_title}” resolved. The funds are unfrozen.`,
    );
  }
</script>

<svelte:head><title>Chargebacks — Adify</title></svelte:head>

<div class="container page-content register-page staff-page">
  <div class="page-intro">
    <span class="eyebrow">ADMINISTRATION</span>
    <h1>Charge<span>backs.</span></h1>
    <p>
      When a cardholder disputes a charged payment with their bank, monobank runs the chargeback.
      Record it here to freeze the order's funds and hold its payout, then mark it resolved when
      monobank closes it. This is separate from order disputes between participants.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in as an administrator to handle chargebacks.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isAdministrator}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Administrators only</h2>
      <p class="field-hint">Only an administrator can record or resolve chargebacks.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !loaded}
    <p class="field-hint" role="status">Loading the chargebacks…</p>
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
      <p class="form-alert staff-page-notice" role="alert">{message}</p>
    {/if}

    <section class="staff-list-section" aria-labelledby="chargebacks-title">
      <h2 id="chargebacks-title" class="account-title">Chargebacks</h2>
      {#if loaded.value.length === 0}
        <p class="field-hint">No chargebacks yet. Record one for a charged order below.</p>
      {:else}
        <ul class="staff-list chargeback-list">
          {#each loaded.value as chargeback (chargeback.id)}
            {@const noteId = `note-${chargeback.id}`}
            <li class="register-card staff-card">
              <div class="staff-card-head">
                <div>
                  <h3>{chargeback.order.listing_title}</h3>
                  <p class="field-hint">
                    Order {shortId(chargeback.order.id)} · {chargeback.order.customer} → {chargeback
                      .order.provider}
                  </p>
                </div>
                <span class="staff-badge" class:suspended={chargeback.status === 'open'}
                  >{chargeback.status === 'open' ? 'Funds frozen' : 'Resolved'}</span
                >
              </div>
              <dl class="staff-details">
                <div>
                  <dt>Amount</dt>
                  <dd>{formatUah(Number(chargeback.amount_uah))}</dd>
                </div>
                <div>
                  <dt>Payout</dt>
                  <dd>{payoutLabel(chargeback.order.payout_status)}</dd>
                </div>
                <div class="chargeback-wide">
                  <dt>Reason</dt>
                  <dd>{chargeback.reason}</dd>
                </div>
                {#if chargeback.resolution_note}
                  <div class="chargeback-wide">
                    <dt>Resolution</dt>
                    <dd>{chargeback.resolution_note}</dd>
                  </div>
                {/if}
              </dl>
              {#if chargeback.status === 'open'}
                <form
                  class="chargeback-form"
                  novalidate
                  onsubmit={(event) => {
                    event.preventDefault();
                    void resolve(chargeback);
                  }}
                >
                  <div class="form-field">
                    <label for={noteId}>How monobank resolved it</label>
                    <input
                      id={noteId}
                      bind:value={notes[chargeback.id]}
                      maxlength="1000"
                      autocomplete="off"
                      aria-invalid={errors[noteId] ? 'true' : undefined}
                      aria-describedby={errors[noteId] ? `${noteId}-error` : undefined}
                    />
                    {#if errors[noteId]}
                      <p class="field-error" id={`${noteId}-error`}>{errors[noteId]}</p>
                    {/if}
                  </div>
                  <button
                    class="button button-dark button-small"
                    type="submit"
                    disabled={busy === chargeback.id}
                    >{busy === chargeback.id ? 'Resolving…' : 'Mark resolved'}</button
                  >
                </form>
              {/if}
              <div class="settings-history chargeback-audit">
                <h4>Audit log</h4>
                <div class="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">When</th>
                        <th scope="col">Action</th>
                        <th scope="col">Administrator</th>
                      </tr>
                    </thead>
                    <tbody>
                      {#each chargeback.audit as entry (entry.action + entry.created_at)}
                        <tr>
                          <td>{date(entry.created_at)}</td>
                          <td>{auditLabel[entry.action] ?? entry.action}</td>
                          <td>{entry.actor}</td>
                        </tr>
                      {/each}
                    </tbody>
                  </table>
                </div>
              </div>
            </li>
          {/each}
        </ul>
      {/if}
    </section>

    <section class="staff-list-section" aria-labelledby="chargeable-title">
      <h2 id="chargeable-title" class="account-title">Record a chargeback</h2>
      <p class="field-hint">
        Charged orders without an open chargeback, latest first. The monobank sandbox has no
        chargeback notifications, so recording one here also simulates it.
      </p>
      {#if !chargeable}
        <p class="field-hint" role="status">Loading the charged orders…</p>
      {:else if !chargeable.ok}
        <p class="form-alert" role="alert">{chargeable.message}</p>
      {:else if chargeable.value.length === 0}
        <p class="field-hint">No charged orders. Mono charges an order when its work starts.</p>
      {:else}
        <ul class="staff-list chargeback-list">
          {#each chargeable.value as order (order.id)}
            {@const reasonId = `reason-${order.id}`}
            <li class="register-card staff-card">
              <div class="staff-card-head">
                <div>
                  <h3>{order.listing_title}</h3>
                  <p class="field-hint">
                    Order {shortId(order.id)} · {order.customer} → {order.provider}
                  </p>
                </div>
                <span class="staff-badge">{order.status.replace('_', ' ')}</span>
              </div>
              <dl class="staff-details">
                <div>
                  <dt>Charged</dt>
                  <dd>{formatUah(Number(order.charged_uah))}</dd>
                </div>
                <div>
                  <dt>Payout</dt>
                  <dd>{payoutLabel(order.payout_status)}</dd>
                </div>
              </dl>
              <form
                class="chargeback-form"
                novalidate
                onsubmit={(event) => {
                  event.preventDefault();
                  void record(order);
                }}
              >
                <div class="form-field">
                  <label for={reasonId}>Reason monobank reported</label>
                  <input
                    id={reasonId}
                    bind:value={reasons[order.id]}
                    maxlength="2000"
                    autocomplete="off"
                    aria-invalid={errors[reasonId] ? 'true' : undefined}
                    aria-describedby={errors[reasonId] ? `${reasonId}-error` : undefined}
                  />
                  {#if errors[reasonId]}
                    <p class="field-error" id={`${reasonId}-error`}>{errors[reasonId]}</p>
                  {/if}
                </div>
                <button
                  class="button button-outline button-small"
                  type="submit"
                  disabled={busy === order.id}
                  >{busy === order.id ? 'Recording…' : 'Record chargeback'}</button
                >
              </form>
            </li>
          {/each}
        </ul>
      {/if}
    </section>
  {/if}
</div>
