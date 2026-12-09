<script lang="ts">
  import { formatUah } from '#lib/listings/catalog.ts';
  import { formatDay, type Payout } from '#lib/orders/api.ts';

  // FR-057, FR-094 (ADY-028): what the provider receives for a done order, and when.
  let { payout }: { payout: Payout } = $props();
</script>

<h2 class="account-title">Payout</h2>
<dl class="account-details payout-details">
  <div>
    <dt>You receive</dt>
    <dd><strong>{formatUah(Number(payout.amount_uah))}</strong></dd>
  </div>
  <div>
    <dt>Platform fee</dt>
    <dd>
      {Number(payout.commission_percent)}% · {formatUah(Number(payout.platform_fee_uah))}
    </dd>
  </div>
  <div>
    <dt>To account</dt>
    <dd>{payout.iban ?? 'No payout IBAN yet'}</dd>
  </div>
  <div>
    <dt>Status</dt>
    <dd>
      {payout.status === 'frozen'
        ? 'On hold: chargeback open'
        : payout.status === 'scheduled' && payout.scheduled_for
          ? `Scheduled for ${formatDay(payout.scheduled_for)}`
          : 'Waiting for your payout IBAN'}
    </dd>
  </div>
</dl>
{#if payout.status === 'awaiting_iban'}
  <p class="form-alert" role="status">
    Add your payout IBAN on <a class="text-link" href="/account#payouts">your account page</a>. The
    payout is then scheduled for the second business day.
  </p>
{:else if payout.status === 'frozen'}
  <p class="field-hint">The payout is scheduled again once monobank resolves the chargeback.</p>
{:else}
  <p class="field-hint">Payouts go out 1–2 business days after the customer accepts the work.</p>
{/if}
