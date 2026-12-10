<script lang="ts">
  import { page } from '$app/state';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { formatSize } from '#lib/listings/api.ts';
  import {
    downloadOrderFile,
    formatMoment,
    type Evidence,
    type OrderResult,
  } from '#lib/orders/api.ts';
  import {
    NOTE_LIMIT,
    fetchDisputeCase,
    resolveWithFullRefund,
    type DisputeCase,
  } from '#lib/orders/disputes.ts';

  // FR-054, FR-090 (ADY-031): everything a moderator reviews before deciding a dispute. The
  // decision stays disabled, with the deadline shown, until the other participant's
  // counter-evidence period ends. A full refund is the outcome available so far (ADY-029).

  let result = $state<OrderResult<DisputeCase> | null>(null);
  let note = $state('');
  let error: string | null = $state(null);
  let busy = $state(false);
  let confirmation: Confirmation | null = $state(null);

  const orderId = $derived(page.params.id ?? '');
  const accountId = $derived(session.account?.id);
  const isStaff = $derived(
    session.account?.role === 'moderator' || session.account?.role === 'administrator',
  );
  const found = $derived(result?.ok ? result.value : null);
  const waiting = $derived(Boolean(found?.dispute.evidence_period_open));
  const decided = $derived(Boolean(found?.dispute.resolved_at));

  $effect(() => {
    const id = orderId;
    if (!accountId || !isStaff || !id) return;
    void load(id);
  });

  async function load(id: string) {
    result = await fetchDisputeCase(id);
  }

  async function decide() {
    busy = true;
    const done = await resolveWithFullRefund(orderId, note);
    if (!done.ok) {
      busy = false;
      error = done.message;
      return;
    }
    note = '';
    await load(orderId);
    busy = false;
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    error = note.trim() ? null : 'Explain the decision.';
    if (error) return;
    confirmation = {
      title: 'Refund the customer in full?',
      message:
        'Mono returns every payment of this order to the customer’s card and the order is done. This cannot be undone.',
      confirmLabel: 'Resolve with a full refund',
      danger: true,
      run: decide,
    };
  }

  async function download(file: { url: string; filename: string }) {
    const downloaded = await downloadOrderFile(file);
    if (!downloaded.ok) error = downloaded.message;
  }
</script>

{#snippet files(list: Evidence['files'])}
  {#if list.length}
    <ul class="file-list evidence-files">
      {#each list as file (file.id)}
        <li>
          <button type="button" class="text-button" onclick={() => download(file)}
            >{file.filename}</button
          >
          <span>{formatSize(file.size)}</span>
        </li>
      {/each}
    </ul>
  {/if}
{/snippet}

{#snippet submissions(list: Evidence[], empty: string)}
  {#if list.length}
    <ul class="evidence-list">
      {#each list as item (item.id)}
        <li class="evidence-item">
          <div class="evidence-meta">
            <strong>{item.author.display_name}</strong>
            <span>{formatMoment(item.created_at)}</span>
          </div>
          {#if item.note}<p class="evidence-note">{item.note}</p>{/if}
          {@render files(item.files)}
        </li>
      {/each}
    </ul>
  {:else}
    <p class="field-hint">{empty}</p>
  {/if}
{/snippet}

<svelte:head>
  <title>{found ? `Dispute: ${found.order.listing_title}` : 'Dispute'} — Adify</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="container page-content register-page staff-page">
  <a class="text-link" href="/staff/disputes">← All disputes</a>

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
    </section>
  {:else if !result}
    <p class="field-hint" role="status">Loading the dispute…</p>
  {:else if !result.ok}
    <p class="form-alert staff-page-notice" role="alert">{result.message}</p>
  {:else if found}
    <div class="page-intro">
      <span class="eyebrow">DISPUTE</span>
      <h1>{found.order.listing_title}</h1>
      <p>
        {found.order.customer.display_name} (customer) and {found.order.provider.display_name}
        (provider), {found.order.price_uah} UAH. Opened by {found.dispute.opened_by.display_name}
        on {formatMoment(found.dispute.created_at)}.
      </p>
    </div>

    <div class="dispute-case">
      <div class="dispute-case-main">
        <section class="register-card" aria-labelledby="claim-title">
          <h2 id="claim-title" class="account-title">
            What {found.dispute.opened_by.display_name} said
          </h2>
          <p class="evidence-note">{found.dispute.explanation}</p>
          {@render files(found.dispute.files)}
        </section>

        <section class="register-card" aria-labelledby="counter-title">
          <h2 id="counter-title" class="account-title">Counter-evidence</h2>
          {@render submissions(
            found.dispute.counter_evidence,
            waiting
              ? 'Nothing added yet. The other participant can still answer.'
              : 'The other participant added no counter-evidence.',
          )}
        </section>

        <section class="register-card" aria-labelledby="evidence-title">
          <h2 id="evidence-title" class="account-title">All order evidence</h2>
          {@render submissions(found.evidence, 'The participants submitted no evidence.')}
        </section>
      </div>

      <section class="register-card dispute-decision" aria-labelledby="decision-title">
        <h2 id="decision-title" class="account-title">Decision</h2>
        {#if decided}
          <p class="field-hint" role="status">
            Resolved on {formatMoment(found.dispute.resolved_at ?? '')} with a full refund to the customer.
          </p>
          {#if found.dispute.resolution_note}
            <p class="evidence-note">{found.dispute.resolution_note}</p>
          {/if}
        {:else}
          {#if waiting}
            <p class="dispute-wait" id="decision-deadline">
              The other participant can add counter-evidence until
              <strong
                ><time datetime={found.dispute.evidence_due_at}
                  >{formatMoment(found.dispute.evidence_due_at)}</time
                ></strong
              >. You can decide after that.
            </p>
          {:else}
            <p class="field-hint" id="decision-deadline">
              The counter-evidence period ended on {formatMoment(found.dispute.evidence_due_at)}.
            </p>
          {/if}
          <form class="order-form" novalidate onsubmit={submit}>
            {#if error}<p class="form-alert" role="alert">{error}</p>{/if}
            <p class="field-hint">
              Outcome: a full refund of every payment to the customer’s card. The order becomes done
              and the provider is not paid.
            </p>
            <div class="form-field">
              <label for="decision-note">Reason for the decision</label>
              <textarea
                id="decision-note"
                rows="4"
                maxlength={NOTE_LIMIT}
                disabled={waiting}
                bind:value={note}></textarea>
            </div>
            <div class="order-form-actions">
              <button
                class="button button-dark"
                type="submit"
                disabled={waiting || busy}
                aria-describedby="decision-deadline"
                >{busy ? 'Resolving…' : 'Resolve with a full refund'}</button
              >
            </div>
          </form>
        {/if}
      </section>
    </div>
  {/if}
</div>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
