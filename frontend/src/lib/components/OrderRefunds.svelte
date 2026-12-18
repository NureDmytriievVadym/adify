<script lang="ts">
  import { session } from '#lib/accounts/session.svelte.ts';
  import { formatUah } from '#lib/listings/catalog.ts';
  import { formatMoment, type Order, type Refund } from '#lib/orders/api.ts';

  // FR-096–FR-098 (ADY-029): where the customer's money went. Mono returns it only to the
  // card the customer paid with: a released hold was never charged, and a refund of a charge
  // reaches the card in 5–10 business days.
  let { order }: { order: Order } = $props();

  const customer = $derived(order.customer.id === session.account?.id);

  const labels: Record<Refund['kind'], Record<Refund['status'], string>> = {
    hold_release: { pending: 'Releasing', succeeded: 'Released', failed: 'Not released' },
    charge_refund: {
      pending: 'Refund in progress',
      succeeded: 'Refunded',
      failed: 'Refund failed',
    },
  };

  // Mono masks the card as 411111******1111; it is shown in groups of four.
  const formatCard = (card: string) =>
    card
      .replace(/\*/g, '•')
      .replace(/(.{4})(?=.)/g, '$1 ')
      .trim();

  function destination(refund: Refund) {
    if (!customer) return "To the customer's card they paid with.";
    return refund.card
      ? `To your card ${formatCard(refund.card)}, the one you paid with.`
      : 'To the card you paid with.';
  }

  function why(refund: Refund) {
    if (refund.reason === 'dispute_refund')
      return order.dispute_outcome === 'split'
        ? "A moderator split the money in the dispute; this is the customer's part of the price."
        : 'A moderator resolved the dispute with a full refund.';
    if (refund.reason === 'late_payment') return 'The payment arrived after the order had ended.';
    if (refund.reason === 'price_change')
      return refund.kind === 'hold_release'
        ? 'The agreed price was lowered, so this hold was no longer needed.'
        : 'The agreed price was lowered after the payment was charged.';
    return null;
  }

  function timing(refund: Refund) {
    const bank = customer ? 'your bank' : "the customer's bank";
    if (refund.status === 'failed')
      return `Mono could not return the money${refund.failure_reason ? ` (${refund.failure_reason})` : ''}. Contact Adify support.`;
    if (refund.kind === 'hold_release')
      return `Nothing was charged: Mono canceled the hold${refund.completed_at ? ` on ${formatMoment(refund.completed_at)}` : ''}. When the money becomes available again depends on ${bank}.`;
    if (refund.status === 'succeeded')
      return `Mono completed the refund${refund.completed_at ? ` on ${formatMoment(refund.completed_at)}` : ''}. A refund of a charged payment reaches the card in 5–10 business days.`;
    return 'Mono is processing the refund. A refund of a charged payment reaches the card in 5–10 business days.';
  }
</script>

<h2 class="account-title">{order.refunds.length > 1 ? 'Refunds' : 'Refund'}</h2>
<ul class="refund-list">
  {#each order.refunds as refund (refund.id)}
    {@const reason = why(refund)}
    <li class="refund">
      <div class="refund-head">
        <strong>{formatUah(Number(refund.amount_uah))}</strong>
        <span class="refund-status" data-status={refund.status}
          >{labels[refund.kind][refund.status]}</span
        >
      </div>
      {#if reason}<p class="field-hint">{reason}</p>{/if}
      <p class="field-hint">{destination(refund)}</p>
      <p class="field-hint">{timing(refund)}</p>
    </li>
  {/each}
</ul>

<style>
  .refund-list {
    display: grid;
    gap: 12px;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .refund {
    display: grid;
    gap: 4px;
  }

  .refund + .refund {
    padding-top: 12px;
    border-top: 1px solid var(--line);
  }

  .refund p {
    margin: 0;
  }

  .refund-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 8px 12px;
  }

  .refund-status {
    padding: 2px 10px;
    border-radius: 999px;
    background: #fff3d6;
    color: #7a5200;
    font-size: 12px;
    font-weight: 600;
  }

  .refund-status[data-status='succeeded'] {
    background: #e3f1e5;
    color: #1d5b2a;
  }

  .refund-status[data-status='failed'] {
    background: #fde4e1;
    color: #8f1d12;
  }
</style>
