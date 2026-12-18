<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { formatMoment, type OrderResult } from '#lib/orders/api.ts';
  import { fetchDisputeQueue, type DisputeQueueItem } from '#lib/orders/disputes.ts';

  // FR-054, FR-090 (ADY-031): the disputes moderators decide. A dispute can be decided once the
  // other participant's counter-evidence period has ended; those come first.

  let queue = $state<OrderResult<DisputeQueueItem[]> | null>(null);

  const accountId = $derived(session.account?.id);
  const isStaff = $derived(
    session.account?.role === 'moderator' || session.account?.role === 'administrator',
  );

  $effect(() => {
    if (!accountId || !isStaff) return;
    void load();
  });

  async function load() {
    queue = null;
    queue = await fetchDisputeQueue();
  }
</script>

<svelte:head>
  <title>Disputes — Adify</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container page-content register-page staff-page">
  <div class="page-intro">
    <span class="eyebrow">MODERATION</span>
    <h1>Order<br /><span>disputes.</span></h1>
    <p>
      Review what both participants said and decide each dispute. The other participant has a few
      business days to add counter-evidence; a dispute can be decided only after that.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in with a staff account to decide disputes.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isStaff}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Moderators only</h2>
      <p class="field-hint">Only moderators and administrators decide order disputes.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !queue}
    <p class="field-hint" role="status">Loading the disputes…</p>
  {:else if !queue.ok}
    <p class="form-alert staff-page-notice" role="alert">{queue.message}</p>
    <button class="button button-outline button-small" type="button" onclick={load}>Retry</button>
  {:else if !queue.value.length}
    <section class="register-card">
      <p class="field-hint" role="status">No order is disputed right now.</p>
    </section>
  {:else}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (The scroll area is keyboard accessible.) -->
    <div class="dispute-queue" role="region" aria-labelledby="queue-title" tabindex="0">
      <table>
        <caption id="queue-title">Disputed orders ({queue.value.length})</caption>
        <thead>
          <tr>
            <th scope="col">Order</th>
            <th scope="col">Customer</th>
            <th scope="col">Provider</th>
            <th scope="col">Opened</th>
            <th scope="col">Counter-evidence</th>
            <th scope="col">Decision</th>
          </tr>
        </thead>
        <tbody>
          {#each queue.value as item (item.order.id)}
            <tr>
              <td>
                <a class="text-link" href="/staff/disputes/{item.order.id}"
                  >{item.order.listing_title}</a
                >
                <span class="field-hint">{item.order.price_uah} UAH</span>
              </td>
              <td>{item.order.customer.display_name}</td>
              <td>{item.order.provider.display_name}</td>
              <td>
                <time datetime={item.created_at}>{formatMoment(item.created_at)}</time>
                <span class="field-hint">by {item.opened_by.display_name}</span>
              </td>
              <td
                >{item.counter_evidence_count ? `${item.counter_evidence_count} added` : 'None'}</td
              >
              <td>
                {#if item.evidence_period_open}
                  <span class="dispute-waiting"
                    >From <time datetime={item.evidence_due_at}
                      >{formatMoment(item.evidence_due_at)}</time
                    ></span
                  >
                {:else}
                  <span class="dispute-ready">Ready to decide</span>
                {/if}
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
</div>
