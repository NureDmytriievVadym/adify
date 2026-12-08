<script lang="ts">
  import ConfirmDialog, { type Confirmation } from './ConfirmDialog.svelte';
  import { formatSize } from '#lib/listings/api.ts';
  import { downloadOrderFile, fetchOrder, formatMoment, type Order } from '#lib/orders/api.ts';
  import {
    EXPLANATION_LIMIT,
    MAX_FILES,
    fetchDispute,
    openDispute,
    validateDispute,
    type Dispute,
  } from '#lib/orders/disputes.ts';

  // FR-052 (ADY-030): either participant disputes an order in progress or in review with an
  // explanation and optional files. A disputed order shows what was said to both of them.
  let { order, onchange }: { order: Order; onchange: (order: Order) => void } = $props();

  let writing = $state(false);
  let explanation = $state('');
  let files: File[] = $state([]);
  let error: string | null = $state(null);
  let busy = $state(false);
  let confirmation: Confirmation | null = $state(null);
  let dispute: Dispute | null = $state(null);

  // ADY-029: a dispute a moderator resolved still shows what was said, and the decision.
  const resolved = $derived(Boolean(order.dispute_outcome));
  const disputed = $derived(order.status === 'disputed' || resolved);
  // Only the state matters here: a refreshed order must not load the dispute again.
  const disputedId = $derived(disputed ? order.id : null);

  $effect(() => {
    const id = disputedId;
    dispute = null;
    if (!id) return;
    fetchDispute(id).then((result) => {
      if (disputedId !== id) return;
      if (result.ok) dispute = result.value;
      else error = result.message;
    });
  });

  function choose(event: Event) {
    files = Array.from((event.currentTarget as HTMLInputElement).files ?? []);
    error = null;
  }

  async function send() {
    busy = true;
    const opened = await openDispute(order.id, explanation, files);
    if (!opened.ok) {
      busy = false;
      error = opened.message;
      return;
    }
    const next = await fetchOrder(order.id);
    busy = false;
    writing = false;
    explanation = '';
    files = [];
    if (next.ok) onchange(next.value);
    else error = next.message;
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    error = validateDispute(explanation, files);
    if (error) return;
    // Only a moderator can move a disputed order, so the step is confirmed.
    confirmation = {
      title: 'Open a dispute?',
      message:
        'The order is frozen for both participants until a moderator decides. This cannot be undone.',
      confirmLabel: 'Open dispute',
      danger: true,
      run: send,
    };
  }

  async function download(file: { url: string; filename: string }) {
    const result = await downloadOrderFile(file);
    if (!result.ok) error = result.message;
  }
</script>

<h2 class="account-title">Dispute</h2>

{#if disputed}
  {#if resolved}
    <p class="field-hint">
      A moderator resolved this dispute{dispute?.resolved_at
        ? ` on ${formatMoment(dispute.resolved_at)}`
        : ''}: the customer gets a full refund to the card they paid with.
    </p>
    {#if dispute?.resolution_note}
      <p class="evidence-note">{dispute.resolution_note}</p>
    {/if}
  {:else}
    <p class="field-hint">
      This order is disputed. Neither participant can change it until a moderator decides.
    </p>
  {/if}
  {#if error}<p class="form-alert" role="alert">{error}</p>{/if}
  {#if dispute}
    <div class="evidence-meta">
      <strong>Opened by {dispute.opened_by.display_name}</strong>
      <span>{formatMoment(dispute.created_at)}</span>
    </div>
    <p class="evidence-note">{dispute.explanation}</p>
    {#if dispute.files.length}
      <ul class="file-list evidence-files">
        {#each dispute.files as file (file.id)}
          <li>
            <button type="button" class="text-button" onclick={() => download(file)}
              >{file.filename}</button
            >
            <span>{formatSize(file.size)}</span>
          </li>
        {/each}
      </ul>
    {/if}
  {:else if !error}
    <p class="field-hint" role="status">Loading the dispute…</p>
  {/if}
{:else}
  <p class="field-hint">
    If something went wrong and you cannot agree, a moderator can decide. In review, a dispute is
    possible only before the order is completed automatically.
  </p>
  {#if error}<p class="form-alert" role="alert">{error}</p>{/if}
  {#if writing}
    <form class="order-form" novalidate onsubmit={submit}>
      <div class="form-field">
        <label for="dispute-explanation">What went wrong?</label>
        <textarea
          id="dispute-explanation"
          rows="5"
          maxlength={EXPLANATION_LIMIT}
          bind:value={explanation}></textarea>
      </div>
      <div class="form-field">
        <label for="dispute-files">Files for the dispute (optional)</label>
        <input
          id="dispute-files"
          type="file"
          multiple
          onchange={choose}
          aria-describedby="dispute-files-hint"
        />
        <p class="field-hint" id="dispute-files-hint">
          Up to {MAX_FILES} files of 10 MB each. Every file is scanned for malware.
        </p>
      </div>
      <div class="order-form-actions">
        <button class="button button-dark" type="submit" disabled={busy}
          >{busy ? 'Opening…' : 'Submit dispute'}</button
        >
        <button
          class="button button-outline"
          type="button"
          disabled={busy}
          onclick={() => {
            writing = false;
            error = null;
            files = [];
          }}>Cancel</button
        >
      </div>
    </form>
  {:else}
    <button class="button button-outline" type="button" onclick={() => (writing = true)}
      >Open a dispute</button
    >
  {/if}
{/if}

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
