<script lang="ts">
  import ConfirmDialog, { type Confirmation } from './ConfirmDialog.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { formatUah } from '#lib/listings/catalog.ts';
  import {
    answerPriceChange,
    formatMoment,
    priceChangeEffect,
    proposePriceChange,
    validatePrice,
    type Order,
    type OrderResult,
    type PriceChange,
  } from '#lib/orders/api.ts';

  // ADY-024 (FR-045): either participant proposes a new agreed price; the other accepts or
  // declines it. Accepting can ask the customer for the difference or refund part of a charge,
  // so it is confirmed first. Nothing changes while the order is disputed (FR-051).
  let { order, onchange }: { order: Order; onchange: (order: Order) => void } = $props();

  let proposing = $state(false);
  let price = $state('');
  let busy = $state(false);
  let error: string | null = $state(null);
  let confirmation: Confirmation | null = $state(null);

  const me = $derived(session.account?.id);
  const changes = $derived(order.price_changes ?? []);
  const pending = $derived(changes.find((change) => change.status === 'pending'));
  const answered = $derived(changes.filter((change) => change.status !== 'pending').reverse());
  const amount = (value: string) => formatUah(Number(value));

  const outcome: Record<PriceChange['status'], string> = {
    pending: 'waiting for an answer from',
    accepted: 'accepted by',
    declined: 'declined by',
    withdrawn: 'withdrawn by',
    closed: 'closed: the order ended before an answer',
  };

  async function run(action: () => Promise<OrderResult<Order>>) {
    busy = true;
    error = null;
    const next = await action();
    busy = false;
    if (!next.ok) {
      error = next.message;
      return;
    }
    proposing = false;
    price = '';
    onchange(next.value);
  }

  function propose(event: SubmitEvent) {
    event.preventDefault();
    error = validatePrice(price, order.price_uah);
    if (error) return;
    void run(() => proposePriceChange(order.id, price));
  }

  function confirmAccept(change: PriceChange) {
    confirmation = {
      title: `Accept ${amount(change.new_price_uah)}?`,
      message: `The agreed price changes from ${amount(change.old_price_uah)} to ${amount(change.new_price_uah)}. ${priceChangeEffect(order, change)}`,
      confirmLabel: 'Accept new price',
      run: () => run(() => answerPriceChange(order.id, change.id, 'accept')),
    };
  }

  function confirmDecline(change: PriceChange) {
    confirmation = {
      title: 'Decline the new price?',
      message: `The agreed price stays ${amount(order.price_uah)}.`,
      confirmLabel: 'Decline',
      danger: true,
      run: () => run(() => answerPriceChange(order.id, change.id, 'decline')),
    };
  }
</script>

<h2 class="account-title" id="price-title">Price</h2>
<p class="field-hint">
  If the work changes, either of you can propose a new agreed price. It takes effect only once the
  other one accepts it.
</p>
{#if order.price_change_blocker}
  <p class="field-hint" role="status">{order.price_change_blocker}</p>
{/if}
{#if error}<p class="form-alert" role="alert">{error}</p>{/if}

{#if pending}
  <div class="price-proposal" aria-label="Proposed price" role="group">
    <p class="order-details">
      <strong
        >{pending.proposed_by.id === me ? 'You' : pending.proposed_by.display_name} proposed {amount(
          pending.new_price_uah,
        )}</strong
      >
      instead of {amount(pending.old_price_uah)}.
    </p>
    <p class="field-hint">
      {formatMoment(pending.proposed_at)} · The provider would receive {amount(
        pending.provider_payout_uah,
      )} after the platform fee.
    </p>
    {#if pending.proposed_by.id === me}
      <p class="field-hint">Waiting for the other participant to accept or decline.</p>
      <div class="order-form-actions">
        <button
          type="button"
          class="button button-outline"
          disabled={busy}
          onclick={() => run(() => answerPriceChange(order.id, pending.id, 'withdraw'))}
          >Withdraw proposal</button
        >
      </div>
    {:else if !order.price_change_blocker}
      <div class="order-form-actions">
        <button
          type="button"
          class="button button-dark"
          disabled={busy}
          onclick={() => confirmAccept(pending)}>Accept new price</button
        >
        <button
          type="button"
          class="button button-outline"
          disabled={busy}
          onclick={() => confirmDecline(pending)}>Decline</button
        >
      </div>
    {:else}
      <div class="order-form-actions">
        <button
          type="button"
          class="button button-outline"
          disabled={busy}
          onclick={() => confirmDecline(pending)}>Decline</button
        >
      </div>
    {/if}
  </div>
{:else if order.price_change_allowed}
  {#if proposing}
    <form class="order-form" novalidate onsubmit={propose}>
      <div class="form-field">
        <label for="new-price">New price in UAH</label>
        <input
          id="new-price"
          type="text"
          inputmode="decimal"
          autocomplete="off"
          bind:value={price}
          aria-describedby="new-price-hint"
        />
        <p class="field-hint" id="new-price-hint">
          {order.work_started_at || order.status === 'paid'
            ? 'A higher price asks the customer for the difference only; a lower one is charged or refunded through Mono.'
            : 'The customer pays the new price instead.'}
        </p>
      </div>
      <div class="order-form-actions">
        <button class="button button-dark" type="submit" disabled={busy}
          >{busy ? 'Sending…' : 'Propose price'}</button
        >
        <button
          class="button button-outline"
          type="button"
          disabled={busy}
          onclick={() => ((proposing = false), (error = null), (price = ''))}>Cancel</button
        >
      </div>
    </form>
  {:else}
    <button class="button button-outline" type="button" onclick={() => (proposing = true)}
      >Propose a new price</button
    >
  {/if}
{/if}

{#if answered.length}
  <h3 class="change-requests-title">Price history</h3>
  <ol class="order-stage-list">
    {#each answered as change (change.id)}
      <li>
        <strong class="order-details"
          >{amount(change.old_price_uah)} → {amount(change.new_price_uah)}</strong
        >
        <span>
          Proposed by {change.proposed_by.display_name} on {formatMoment(change.proposed_at)} ·
          {#if change.status === 'closed'}
            {outcome.closed}
          {:else}
            {outcome[change.status]}
            {change.answered_by?.display_name ?? 'the other participant'}{change.answered_at
              ? ` on ${formatMoment(change.answered_at)}`
              : ''}
          {/if}
        </span>
        {#if change.amount_due_uah}
          <span>The customer had to pay the difference of {amount(change.amount_due_uah)}.</span>
        {/if}
        {#if change.refunded_uah}
          <span
            >A refund of {amount(change.refunded_uah)} to the customer's card; see the refunds below.</span
          >
        {/if}
      </li>
    {/each}
  </ol>
{/if}

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />

<style>
  .price-proposal {
    display: grid;
    gap: 8px;
    padding: 14px;
    border: 1px solid var(--line);
    border-radius: 8px;
  }

  .price-proposal p {
    margin: 0;
  }
</style>
