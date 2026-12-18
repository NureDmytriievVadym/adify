<script lang="ts">
  import { page } from '$app/state';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { formatUah } from '#lib/listings/catalog.ts';
  import { formatSize } from '#lib/listings/api.ts';
  import {
    downloadOrderFile,
    formatMoment,
    type Evidence,
    type OrderResult,
  } from '#lib/orders/api.ts';
  import {
    NOTE_LIMIT,
    decide,
    fetchDisputeCase,
    outcomeSummary,
    splitParts,
    validateDecision,
    type Decision,
    type DisputeCase,
  } from '#lib/orders/disputes.ts';

  // FR-054, FR-090 (ADY-031, ADY-032): everything a moderator reviews before deciding a
  // dispute, and the decision itself: release the money to the provider, refund the customer,
  // split it, or ask both participants for more evidence. Each needs a written reason, and
  // nothing can be decided while a counter-evidence period runs.

  type Choice = Decision['kind'];

  let result = $state<OrderResult<DisputeCase> | null>(null);
  let choice = $state<Choice | null>(null);
  let providerPercent = $state(70);
  let note = $state('');
  let error: string | null = $state(null);
  let notice: string | null = $state(null);
  let busy = $state(false);
  let confirmation: Confirmation | null = $state(null);

  const orderId = $derived(page.params.id ?? '');
  const accountId = $derived(session.account?.id);
  const isStaff = $derived(
    session.account?.role === 'moderator' || session.account?.role === 'administrator',
  );
  const found = $derived(result?.ok ? result.value : null);
  const waiting = $derived(Boolean(found?.dispute.evidence_period_open));
  const decided = $derived(Boolean(found?.dispute.outcome));
  const requested = $derived(Boolean(found?.dispute.evidence_requests.length));
  const commission = $derived(Number(found?.order.commission_percent ?? 0));
  const whole = $derived(
    found ? splitParts(found.order.price_uah, 100, found.order.commission_percent) : null,
  );
  const parts = $derived(
    found && Number.isInteger(providerPercent) && providerPercent >= 1 && providerPercent <= 99
      ? splitParts(found.order.price_uah, providerPercent, found.order.commission_percent)
      : null,
  );
  const decision = $derived<Decision | null>(
    choice === 'split' ? { kind: 'split', providerPercent } : choice ? { kind: choice } : null,
  );
  const LABELS: Record<Choice, string> = {
    full_release: 'Release to the provider',
    full_refund: 'Refund in full',
    split: 'Split the money',
    request_evidence: 'Ask for more evidence',
  };
  const submitLabel = $derived(choice ? LABELS[choice] : 'Decide');

  $effect(() => {
    const id = orderId;
    if (!accountId || !isStaff || !id) return;
    void load(id);
  });

  async function load(id: string) {
    result = await fetchDisputeCase(id);
  }

  async function send(chosen: Decision) {
    busy = true;
    notice = null;
    const done = await decide(orderId, chosen, note);
    if (!done.ok) {
      busy = false;
      error = done.message;
      return;
    }
    note = '';
    choice = null;
    if (chosen.kind === 'request_evidence') {
      notice = 'You asked for more evidence. Both participants were notified.';
    }
    await load(orderId);
    busy = false;
  }

  function confirmationFor(chosen: Decision): Confirmation {
    const price = formatUah(Number(found?.order.price_uah ?? 0));
    const run = () => send(chosen);
    if (chosen.kind === 'request_evidence') {
      return {
        title: 'Ask for more evidence?',
        message:
          'The order stays disputed and both participants are notified with your reason. A new counter-evidence period starts; you decide after it ends.',
        confirmLabel: 'Ask for more evidence',
        run,
      };
    }
    if (chosen.kind === 'full_release') {
      return {
        title: 'Release the money to the provider?',
        message: `The provider keeps the full price of ${price} and is paid ${formatUah(whole?.payout ?? 0)} after the ${commission}% fee. The order becomes done. This cannot be undone.`,
        confirmLabel: 'Release to the provider',
        danger: true,
        run,
      };
    }
    if (chosen.kind === 'split') {
      return {
        title: `Split ${chosen.providerPercent}/${100 - chosen.providerPercent}?`,
        message: `Mono returns ${formatUah(parts?.refund ?? 0)} to the customer’s card, and the provider is paid ${formatUah(parts?.payout ?? 0)} after the fee. The order becomes done. This cannot be undone.`,
        confirmLabel: 'Split the money',
        danger: true,
        run,
      };
    }
    return {
      title: 'Refund the customer in full?',
      message: `Mono returns every payment of this order, ${price}, to the customer’s card and the order becomes done. The provider is not paid. This cannot be undone.`,
      confirmLabel: 'Refund in full',
      danger: true,
      run,
    };
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    notice = null;
    error = validateDecision(decision, note);
    if (error || !decision) return;
    confirmation = confirmationFor(decision);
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

        {#if requested}
          <section class="register-card" aria-labelledby="requests-title">
            <h2 id="requests-title" class="account-title">Requests for more evidence</h2>
            <ul class="evidence-list">
              {#each found.dispute.evidence_requests as item (item.id)}
                <li class="evidence-item">
                  <div class="evidence-meta">
                    <strong>Asked on {formatMoment(item.created_at)}</strong>
                    <span>Answer by {formatMoment(item.due_at)}</span>
                  </div>
                  <p class="evidence-note">{item.note}</p>
                </li>
              {/each}
            </ul>
          </section>
        {/if}

        <section class="register-card" aria-labelledby="counter-title">
          <h2 id="counter-title" class="account-title">Counter-evidence</h2>
          {@render submissions(
            found.dispute.counter_evidence,
            waiting
              ? 'Nothing added yet. The participants can still answer.'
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
        {#if decided && found.dispute.outcome}
          <p class="dispute-outcome" role="status">
            Resolved on {formatMoment(found.dispute.resolved_at ?? '')}: {outcomeSummary(
              found.dispute.outcome,
              found.order.price_uah,
              found.dispute.refund_uah,
            )}.
          </p>
          {#if found.dispute.resolution_note}
            <p class="evidence-note">{found.dispute.resolution_note}</p>
          {/if}
        {:else}
          {#if notice}<p class="field-hint" role="status">{notice}</p>{/if}
          {#if waiting}
            <p class="dispute-wait" id="decision-deadline">
              {requested ? 'Both participants' : 'The other participant'} can add evidence until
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
            <fieldset class="role-options decision-options" disabled={waiting || busy}>
              <legend>Outcome</legend>
              <label class="role-option">
                <input type="radio" name="decision" value="full_release" bind:group={choice} />
                <span class="role-title">Release to the provider</span>
                <span class="role-description"
                  >The provider is paid {formatUah(whole?.payout ?? 0)} after the {commission}% fee.
                  The order becomes done.</span
                >
              </label>
              <label class="role-option">
                <input type="radio" name="decision" value="full_refund" bind:group={choice} />
                <span class="role-title">Refund the customer in full</span>
                <span class="role-description"
                  >Mono returns {formatUah(Number(found.order.price_uah))} to the customer’s card. The
                  provider is not paid. The order becomes done.</span
                >
              </label>
              <label class="role-option">
                <input type="radio" name="decision" value="split" bind:group={choice} />
                <span class="role-title">Split the money</span>
                <span class="role-description"
                  >Part goes back to the customer’s card and the provider is paid for the rest. The
                  order becomes done.</span
                >
              </label>
              {#if choice === 'split'}
                <div class="form-field decision-split">
                  <label for="provider-percent">Provider’s share, %</label>
                  <input
                    id="provider-percent"
                    type="number"
                    min="1"
                    max="99"
                    step="1"
                    inputmode="numeric"
                    bind:value={providerPercent}
                    aria-describedby="split-parts"
                  />
                  <p class="field-hint" id="split-parts" aria-live="polite">
                    {#if parts}
                      The customer gets {formatUah(parts.refund)} back. The provider keeps {formatUah(
                        parts.share,
                      )} and is paid {formatUah(parts.payout)} after the fee.
                    {:else}
                      A whole percent from 1 to 99.
                    {/if}
                  </p>
                </div>
              {/if}
              <label class="role-option">
                <input type="radio" name="decision" value="request_evidence" bind:group={choice} />
                <span class="role-title">Ask for more evidence</span>
                <span class="role-description"
                  >The order stays disputed. Both participants can add evidence during a new
                  counter-evidence period.</span
                >
              </label>
            </fieldset>
            <div class="form-field">
              <label for="decision-note">Reason for the decision</label>
              <textarea
                id="decision-note"
                rows="4"
                maxlength={NOTE_LIMIT}
                disabled={waiting}
                aria-describedby="decision-note-hint"
                bind:value={note}></textarea>
              <p class="field-hint" id="decision-note-hint">Both participants see it.</p>
            </div>
            <div class="order-form-actions">
              <button
                class="button button-dark"
                type="submit"
                disabled={waiting || busy}
                aria-describedby="decision-deadline">{busy ? 'Saving…' : submitLabel}</button
              >
            </div>
          </form>
        {/if}
      </section>
    </div>
  {/if}
</div>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
