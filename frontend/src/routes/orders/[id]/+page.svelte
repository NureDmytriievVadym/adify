<script lang="ts">
  import { chatHref } from '#lib/routing/record-paths.ts';
  import { profileHref } from '#lib/accounts/public.ts';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import Icon from '#lib/components/Icon.svelte';
  import OrderCreatives from '#lib/components/OrderCreatives.svelte';
  import OrderDestination from '#lib/components/OrderDestination.svelte';
  import OrderDispute from '#lib/components/OrderDispute.svelte';
  import OrderEnd from '#lib/components/OrderEnd.svelte';
  import OrderPayout from '#lib/components/OrderPayout.svelte';
  import OrderEvidence from '#lib/components/OrderEvidence.svelte';
  import OrderPriceChange from '#lib/components/OrderPriceChange.svelte';
  import OrderRefunds from '#lib/components/OrderRefunds.svelte';
  import OrderPublication from '#lib/components/OrderPublication.svelte';
  import OrderReview from '#lib/components/OrderReview.svelte';
  import OrderStages from '#lib/components/OrderStages.svelte';
  import ParticipantReviewForm from '#lib/components/ParticipantReviewForm.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { page } from '$app/state';
  import { categoryName, formatUah } from '#lib/listings/catalog.ts';
  import {
    formatDay,
    formatMoment,
    startPayment,
    startWork,
    statusLabel,
    type Order,
    type Payment,
  } from '#lib/orders/api.ts';

  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  const loaded = $derived(
    data.loaded?.accountId === session.account?.id ? data.loaded?.value : null,
  );
  let result = $derived(loaded?.order);
  // ADY-063: a dispute email opened without a session returns here after sign-in.
  const signInHref = $derived(
    `/sign-in?next=${encodeURIComponent(page.url.pathname + page.url.search)}`,
  );
  const paymentNote = $derived(loaded?.payment?.ok ? returnNote(loaded.payment.value) : null);
  let paymentError: string | null = $state(null);
  let paying = $state(false);
  let starting = $state(false);
  let startError: string | null = $state(null);
  let confirmation: Confirmation | null = $state(null);

  // What the customer sees after Mono sends them back to the order.
  function returnNote(payment: Payment): string | null {
    if (payment.status === 'created' || payment.status === 'processing')
      return 'Mono is still processing the payment. Refresh this page in a moment.';
    if (payment.status === 'failure')
      return `The payment did not go through${payment.failure_reason ? ` (${payment.failure_reason})` : ''}. You can try again.`;
    if (payment.status === 'expired') return 'The payment page expired. Start the payment again.';
    return null;
  }

  // FR-038: the customer pays on Mono's page; the funds are held until work starts.
  async function pay(order: Order) {
    paying = true;
    paymentError = null;
    const started = await startPayment(order.id);
    const checkout =
      started.ok && started.value.page_url ? URL.parse(started.value.page_url) : null;
    if (
      checkout &&
      (checkout.protocol === 'https:' ||
        (window.location.protocol === 'http:' && checkout.protocol === 'http:'))
    ) {
      return window.location.assign(checkout.href);
    }
    paying = false;
    paymentError = started.ok ? 'The payment could not be started. Try again.' : started.message;
  }

  // FR-039: starting work confirms the requirements; Mono then charges the held funds.
  async function begin(order: Order) {
    starting = true;
    startError = null;
    const started = await startWork(order.id);
    starting = false;
    if (started.ok) result = started;
    else startError = started.message;
  }

  // Starting work charges the customer's card, so it is confirmed first.
  function confirmStart(order: Order) {
    confirmation = {
      title: 'Start work on this order?',
      message: `Mono will charge the held ${formatUah(Number(order.price_uah))}. You confirm that you received and understood the requirements; this cannot be undone.`,
      confirmLabel: 'Start work',
      run: () => begin(order),
    };
  }

  // FR-036: the listing owner may be either party, so the page marks who is who.
  function partyNote(order: Order, partyId: string) {
    const me = session.account?.id;
    const other = order.customer.id === me ? order.provider.id : order.customer.id;
    const owner = order.is_listing_owner ? me : other;
    const notes = [partyId === me && 'you', partyId === owner && 'listing owner'].filter(Boolean);
    return notes.length ? ` (${notes.join(', ')})` : '';
  }

  $effect(() => {
    void data.loaded;
    paymentError = null;
    startError = null;
    confirmation = null;
  });
</script>

<svelte:head><title>Order — Adify</title></svelte:head>

<div class="container page-content" class:is-loading={!session.restored}>
  {#if !session.account && session.restored}
    <h1 class="visually-hidden">Order</h1>
    <p class="field-hint">Sign in to see this order.</p>
    <a class="button button-dark" href={signInHref}>Sign in <Icon name="arrow" /></a>
  {:else if !session.account || !result}
    <h1 class="visually-hidden">Order</h1>
    <p class="field-hint" role="status">Loading the order…</p>
  {:else if !result.ok}
    <h1 class="visually-hidden">Order</h1>
    <p class="form-alert" role="alert">{result.message}</p>
  {:else}
    {@const order = result.value}
    {#if order.chat_id}
      <a class="text-link chat-back" href={chatHref(order.chat_id)}
        ><Icon name="chevron" size={16} /> Back to the chat</a
      >
    {/if}
    <section class="order-page" aria-labelledby="order-title">
      <header class="order-header">
        <div class="order-title-row">
          <h1 id="order-title">{order.listing.title}</h1>
          <span class="order-state">{statusLabel[order.status]}</span>
        </div>
        <dl class="order-meta">
          <div>
            <dt>Agreed price</dt>
            <dd>{formatUah(Number(order.price_uah))}</dd>
          </div>
          <div>
            <dt>Deadline</dt>
            <dd>{order.deadline ? formatDay(order.deadline) : 'No overall deadline'}</dd>
          </div>
        </dl>
      </header>

      {#if order.funds_frozen}
        <p class="form-alert" role="status">
          A chargeback for this payment is open at monobank. The funds are frozen and the payout is
          on hold until it is resolved.
        </p>
      {/if}

      <div class="order-columns">
        <div class="order-column">
          {#if order.status === 'awaiting_payment'}
            <section class="order-panel" aria-label="Payment">
              <h2 class="account-title">Payment</h2>
              {#if order.payment_context === 'additional' && order.amount_due_uah}
                <p class="field-hint" id="difference-due">
                  The agreed price changed to {formatUah(Number(order.price_uah))}. {order.customer
                    .id === session.account?.id
                    ? 'Pay'
                    : 'The customer pays'} only the difference of
                  <strong>{formatUah(Number(order.amount_due_uah))}</strong>; then the order returns
                  to “{statusLabel[order.payment_return_status ?? 'paid'].toLowerCase()}”.
                  {order.work_started_at
                    ? 'Mono charges it at once, because work has already started.'
                    : 'Mono holds it with the rest until the provider starts work.'} The order cannot
                  be completed before it is paid.
                </p>
              {/if}
              {#if order.customer.id === session.account?.id}
                {#if order.payment_context !== 'additional'}
                  <p class="field-hint">
                    Pay by card in UAH through Mono. The funds are held, not charged, until the
                    provider starts work.
                  </p>
                {/if}
                {#if paymentNote}<p class="form-alert" role="alert">{paymentNote}</p>{/if}
                {#if paymentError}<p class="form-alert" role="alert">{paymentError}</p>{/if}
                <OrderEnd
                  {order}
                  primaryPending={paying}
                  onchange={(next) => (result = { ok: true, value: next })}
                >
                  {#snippet primaryAction(canceling)}
                    <button
                      type="button"
                      class="button button-dark"
                      disabled={paying || canceling}
                      onclick={() => pay(order)}
                      >{paying
                        ? 'Opening Mono…'
                        : `Pay ${formatUah(Number(order.amount_due_uah ?? order.price_uah))}`}
                      <Icon name="arrow" /></button
                    >
                  {/snippet}
                </OrderEnd>
              {:else}
                <p class="field-hint">
                  Waiting for the customer to pay {formatUah(
                    Number(order.amount_due_uah ?? order.price_uah),
                  )} through Mono.
                </p>
                <OrderEnd {order} onchange={(next) => (result = { ok: true, value: next })} />
              {/if}
            </section>
          {:else if order.status === 'paid'}
            <section class="order-panel" aria-label="Start work">
              <h2 class="account-title">Start work</h2>
              {#if order.provider.id === session.account?.id}
                <p class="field-hint">
                  Starting work confirms that you received and understood the order requirements.
                  Mono then charges the held funds.
                </p>
                {#if order.start_deadline}
                  <p class="field-hint">
                    Start by {formatMoment(order.start_deadline)}. Otherwise the order is canceled
                    and the funds go back to the customer.
                  </p>
                {/if}
                {#if order.work_start_blocker}
                  <p class="form-alert" id="start-blocker">
                    {order.work_start_blocker}. The customer must attach a creative that passes
                    validation before work can start.
                  </p>
                {/if}
                {#if startError}<p class="form-alert" role="alert">{startError}</p>{/if}
                <OrderEnd
                  {order}
                  primaryPending={starting}
                  onchange={(next) => (result = { ok: true, value: next })}
                >
                  {#snippet primaryAction(rejecting)}
                    <button
                      type="button"
                      class="button button-dark"
                      disabled={starting || rejecting || Boolean(order.work_start_blocker)}
                      aria-describedby={order.work_start_blocker ? 'start-blocker' : undefined}
                      onclick={() => confirmStart(order)}
                      >{starting ? 'Starting work…' : 'Start work'} <Icon name="arrow" /></button
                    >
                  {/snippet}
                </OrderEnd>
              {:else}
                {#if order.work_start_blocker && order.customer.id === session.account?.id}
                  <p class="form-alert" id="start-blocker" role="status">
                    {order.work_start_blocker}. The provider can start work only after you attach a
                    creative that passes validation.
                    <a href="#creatives">Attach a creative</a>
                  </p>
                  {#if order.start_deadline}
                    <p class="field-hint">
                      Attach it before {formatMoment(order.start_deadline)}. Otherwise the order is
                      canceled and Mono releases the held funds.
                    </p>
                  {/if}
                {:else}
                  <p class="field-hint">
                    Waiting for the provider to start work{order.start_deadline
                      ? ` by ${formatMoment(order.start_deadline)}`
                      : ''}. If they do not, the order is canceled and Mono releases the held funds.
                  </p>
                {/if}
                <OrderEnd {order} onchange={(next) => (result = { ok: true, value: next })} />
              {/if}
            </section>
          {:else if ['in_progress', 'in_review', 'done'].includes(order.status)}
            <section class="order-panel" aria-label="Work">
              <h2 class="account-title">Work</h2>
              {#if order.work_started_at}
                <p class="field-hint">
                  Work started on {formatMoment(order.work_started_at)}.
                </p>
              {/if}
              <OrderReview {order} onchange={(next) => (result = { ok: true, value: next })} />
              {#if order.status === 'in_progress' && order.customer.id === session.account.id}
                <OrderEnd {order} onchange={(next) => (result = { ok: true, value: next })} />
              {/if}
            </section>
            <OrderPublication {order} />
          {:else if order.status === 'canceled' || order.status === 'rejected'}
            <section class="order-panel" aria-label="Order outcome">
              <OrderEnd {order} onchange={(next) => (result = { ok: true, value: next })} />
            </section>
          {/if}

          {#if order.payout}
            <section class="order-panel" aria-label="Payout">
              <OrderPayout payout={order.payout} />
            </section>
          {/if}

          {#if order.price_changes?.length || !['canceled', 'rejected', 'done'].includes(order.status)}
            <section class="order-panel" aria-labelledby="price-title">
              <OrderPriceChange {order} onchange={(next) => (result = { ok: true, value: next })} />
            </section>
          {/if}

          {#if order.refunds?.length}
            <section class="order-panel" aria-label="Refund">
              <OrderRefunds {order} />
            </section>
          {/if}

          {#if ['in_progress', 'in_review', 'disputed'].includes(order.status) || order.dispute_outcome}
            <section class="order-panel" aria-label="Dispute">
              <OrderDispute {order} onchange={(next) => (result = { ok: true, value: next })} />
            </section>
          {/if}

          <section class="order-panel" aria-label="Creatives">
            <OrderCreatives {order} onchange={(next) => (result = { ok: true, value: next })} />
          </section>

          <section class="order-panel" aria-label="Destination link">
            <OrderDestination {order} onchange={(next) => (result = { ok: true, value: next })} />
          </section>

          <section class="order-panel" aria-label="Evidence">
            <OrderEvidence {order} onchange={(next) => (result = { ok: true, value: next })} />
          </section>

          <section class="order-panel" aria-label="Work stages">
            <OrderStages {order} onchange={(next) => (result = { ok: true, value: next })} />
          </section>

          {#if order.status === 'done'}
            <section class="order-panel" aria-label="Participant review">
              <ParticipantReviewForm {order} />
            </section>
          {/if}
        </div>

        <aside class="order-column" aria-label="Order summary">
          <section class="order-panel" aria-labelledby="order-summary-title">
            <h2 class="account-title" id="order-summary-title">Order summary</h2>
            <dl class="order-facts">
              <div>
                <dt>Listing</dt>
                <dd>
                  <a class="text-link" href={`/listings/${order.listing.id}`}>View listing</a>
                </dd>
              </div>
              <div>
                <dt>Customer</dt>
                <dd>
                  <a class="text-link" href={profileHref(order.customer)}
                    >{order.customer.display_name}</a
                  >{partyNote(order, order.customer.id)}
                </dd>
              </div>
              <div>
                <dt>Provider</dt>
                <dd>
                  <a class="text-link" href={profileHref(order.provider)}
                    >{order.provider.display_name}</a
                  >{partyNote(order, order.provider.id)}
                </dd>
              </div>
              {#if order.commission_percent}
                <div>
                  <dt>Platform fee</dt>
                  <dd>
                    {Number(order.commission_percent)}% · {formatUah(
                      Number(order.platform_fee_uah),
                    )}{order.status === 'done' && order.dispute_outcome !== 'full_refund'
                      ? ' withheld'
                      : ''}
                  </dd>
                </div>
                <div>
                  <dt>Provider receives</dt>
                  <dd>{formatUah(Number(order.provider_payout_uah))}</dd>
                </div>
              {/if}
            </dl>
            {#if order.status === 'paid'}
              <p class="field-hint" role="status">
                Paid{order.paid_at ? ` on ${formatDay(order.paid_at.slice(0, 10))}` : ''}. Mono
                holds the funds until the provider starts work.
              </p>
            {:else if order.dispute_outcome === 'full_refund'}
              <p class="field-hint">
                Mono charged the payment; the customer gets it back in full after the dispute.
              </p>
            {:else if order.dispute_outcome === 'split'}
              <p class="field-hint">
                Mono charged the payment; after the dispute the customer gets {formatUah(
                  Number(order.dispute_refund_uah),
                )} back and the provider is paid for the rest.
              </p>
            {:else if order.dispute_outcome === 'full_release'}
              <p class="field-hint">
                Mono charged the payment; after the dispute the provider is paid for all of it.
              </p>
            {:else if order.work_started_at}
              <p class="field-hint">Mono charged the payment.</p>
            {/if}
          </section>

          <details
            class="order-panel order-brief"
            open={order.status === 'awaiting_payment' || order.status === 'paid'}
          >
            <summary>Details &amp; requirements</summary>
            <div class="order-brief-content">
              <h3 class="order-subtitle">Details</h3>
              <p class="order-details">{order.details}</p>
              <h3 class="order-subtitle">Technical requirements</h3>
              <p class="field-hint">
                Copied from the {order.requirements.listing_type === 'offer'
                  ? 'offering'
                  : 'request'} in
                {categoryName(order.requirements.category)} when the order was created. Later changes
                to the listing do not affect this order.
              </p>
              {#if order.requirements.has_requirements}
                <dl class="order-facts">
                  {#each order.requirements.specs as spec (spec.label)}
                    <div>
                      <dt>{spec.label}</dt>
                      <dd>{spec.value}</dd>
                    </div>
                  {/each}
                </dl>
              {:else}
                <p class="order-no-requirements">
                  No technical requirements: the customer did not set any for this ad request.
                </p>
              {/if}
            </div>
          </details>
        </aside>
      </div>
    </section>
  {/if}
</div>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />

<style>
  .order-page {
    display: grid;
    gap: 24px;
  }

  .order-header {
    display: grid;
    gap: 12px;
    padding-block: 4px 20px;
    border-bottom: 1px solid var(--line);
  }

  .order-title-row,
  .order-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 10px 20px;
  }

  .order-title-row h1 {
    margin: 0;
    font-size: clamp(28px, 4vw, 52px);
    line-height: 1.1;
    letter-spacing: -0.05em;
    overflow-wrap: anywhere;
  }

  .order-meta,
  .order-meta dd {
    margin: 0;
  }

  .order-meta dt {
    font-size: 12px;
    color: var(--muted);
  }

  .order-meta dd {
    font-size: 15px;
    font-weight: 600;
  }

  .order-columns {
    display: grid;
    grid-template-columns: minmax(0, 1.7fr) minmax(0, 1fr);
    align-items: start;
    gap: 20px;
  }

  .order-column {
    display: grid;
    gap: 16px;
  }

  .order-panel {
    display: grid;
    gap: 12px;
    min-width: 0;
    padding: clamp(16px, 2.5vw, 28px);
    border: 1px solid var(--line);
    border-radius: 8px;
    background: var(--surface);
    overflow-wrap: anywhere;
  }

  .order-panel :global(.account-title) {
    font-size: 20px;
  }

  .order-panel > :global(.button) {
    justify-self: start;
  }

  .order-facts {
    margin: 0;
    font-size: 13px;
    line-height: 1.4;
  }

  .order-facts > div {
    display: grid;
    grid-template-columns: minmax(70px, 30%) minmax(0, 1fr);
    align-items: baseline;
    gap: 8px;
    padding-block: 7px;
  }

  .order-facts > div + div {
    border-top: 1px solid var(--line);
  }

  .order-facts dt {
    color: var(--muted);
  }

  .order-facts dd {
    margin: 0;
  }

  .order-brief {
    display: block;
  }

  .order-brief summary {
    cursor: pointer;
    font-weight: 600;
  }

  .order-brief-content {
    display: grid;
    gap: 8px;
    margin-top: 14px;
  }

  .order-subtitle,
  .order-details {
    margin: 0;
    font-size: 14px;
  }

  .order-subtitle {
    font-weight: 600;
  }

  .order-details + .order-subtitle {
    margin-top: 8px;
  }

  @media (max-width: 800px) {
    .order-columns {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
