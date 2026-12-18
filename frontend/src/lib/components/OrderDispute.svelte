<script lang="ts">
  import ConfirmDialog, { type Confirmation } from './ConfirmDialog.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { formatSize } from '#lib/listings/api.ts';
  import { downloadOrderFile, fetchOrder, formatMoment, type Order } from '#lib/orders/api.ts';
  import {
    EXPLANATION_LIMIT,
    MAX_FILES,
    NOTE_LIMIT,
    addCounterEvidence,
    fetchDispute,
    openDispute,
    outcomeSummary,
    validateCounterEvidence,
    validateDispute,
    type Dispute,
  } from '#lib/orders/disputes.ts';

  // FR-052 (ADY-030): either participant disputes an order in progress or in review with an
  // explanation and optional files. A disputed order shows what was said to both of them.
  // FR-090 (ADY-031): the other participant answers with counter-evidence until the period
  // ends; a moderator decides only after that.
  // FR-054 (ADY-032): a moderator may ask for more evidence, and then both participants can add
  // it until the new period ends; the decision shows what happens to the money and why.
  let { order, onchange }: { order: Order; onchange: (order: Order) => void } = $props();

  let writing = $state(false);
  let explanation = $state('');
  let files: File[] = $state([]);
  let error: string | null = $state(null);
  let busy = $state(false);
  let confirmation: Confirmation | null = $state(null);
  let dispute = $state<Dispute | null>(null);

  let answerNote = $state('');
  let answerFiles: File[] = $state([]);
  let answerError: string | null = $state(null);
  let answerSent = $state(false);
  let fileInput = $state<HTMLInputElement>();

  // ADY-029: a dispute a moderator resolved still shows what was said, and the decision.
  const resolved = $derived(Boolean(order.dispute_outcome));
  const otherParty = $derived(
    dispute?.opened_by.id === order.customer.id ? order.provider : order.customer,
  );
  const isOpener = $derived(Boolean(dispute && session.account?.id === dispute.opened_by.id));
  // ADY-032: after a moderator's request the participant who opened the dispute adds too.
  const requested = $derived(Boolean(dispute?.evidence_requests.length));
  const answering = $derived(
    Boolean(
      dispute && !resolved && (session.account?.id === otherParty.id || (requested && isOpener)),
    ),
  );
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

  function chooseAnswerFiles(event: Event) {
    answerFiles = Array.from((event.currentTarget as HTMLInputElement).files ?? []);
    answerError = null;
  }

  async function answer(event: SubmitEvent) {
    event.preventDefault();
    answerSent = false;
    answerError = validateCounterEvidence(answerNote, answerFiles);
    if (answerError) return;
    busy = true;
    const added = await addCounterEvidence(order.id, answerNote, answerFiles);
    if (!added.ok) {
      busy = false;
      answerError = added.message;
      return;
    }
    dispute = added.value;
    answerNote = '';
    answerFiles = [];
    if (fileInput) fileInput.value = '';
    answerSent = true;
    // The answer is order evidence too, so the evidence list is refreshed.
    const next = await fetchOrder(order.id);
    busy = false;
    if (next.ok) onchange(next.value);
  }

  async function download(file: { url: string; filename: string }) {
    const result = await downloadOrderFile(file);
    if (!result.ok) error = result.message;
  }
</script>

<h2 class="account-title">Dispute</h2>

{#if disputed}
  {#if resolved && order.dispute_outcome}
    <p class="dispute-outcome">
      A moderator resolved this dispute{dispute?.resolved_at
        ? ` on ${formatMoment(dispute.resolved_at)}`
        : ''}: {outcomeSummary(order.dispute_outcome, order.price_uah, order.dispute_refund_uah)}.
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

    {#if requested}
      <h3 class="dispute-subtitle">The moderator asked for more evidence</h3>
      <ul class="evidence-list">
        {#each dispute.evidence_requests as item (item.id)}
          <li class="evidence-item">
            <div class="evidence-meta">
              <strong>Moderator</strong>
              <span>{formatMoment(item.created_at)}</span>
            </div>
            <p class="evidence-note">{item.note}</p>
          </li>
        {/each}
      </ul>
    {/if}

    <h3 class="dispute-subtitle">Counter-evidence</h3>
    {#if !resolved}
      <p class="field-hint dispute-deadline">
        {#if dispute.evidence_period_open && requested}
          Both participants can add evidence until
          <strong
            ><time datetime={dispute.evidence_due_at}>{formatMoment(dispute.evidence_due_at)}</time
            ></strong
          >. A moderator decides only after that.
        {:else if dispute.evidence_period_open}
          {answering ? 'You can' : `${otherParty.display_name} can`} add counter-evidence until
          <strong
            ><time datetime={dispute.evidence_due_at}>{formatMoment(dispute.evidence_due_at)}</time
            ></strong
          >. A moderator decides only after that.
        {:else}
          The counter-evidence period ended on
          <time datetime={dispute.evidence_due_at}>{formatMoment(dispute.evidence_due_at)}</time>. A
          moderator decides next.
        {/if}
      </p>
    {/if}
    {#if dispute.counter_evidence.length}
      <ul class="evidence-list">
        {#each dispute.counter_evidence as item (item.id)}
          <li class="evidence-item">
            <div class="evidence-meta">
              <strong>{item.author.display_name}</strong>
              <span>{formatMoment(item.created_at)}</span>
            </div>
            {#if item.note}<p class="evidence-note">{item.note}</p>{/if}
            {#if item.files.length}
              <ul class="file-list evidence-files">
                {#each item.files as file (file.id)}
                  <li>
                    <button type="button" class="text-button" onclick={() => download(file)}
                      >{file.filename}</button
                    >
                    <span>{formatSize(file.size)}</span>
                  </li>
                {/each}
              </ul>
            {/if}
          </li>
        {/each}
      </ul>
    {:else}
      <p class="field-hint">
        {answering ? 'You have' : `${otherParty.display_name} has`} not added counter-evidence{resolved ||
        !dispute.evidence_period_open
          ? ''
          : ' yet'}.
      </p>
    {/if}
    {#if answering && dispute.evidence_period_open}
      <form class="order-form" novalidate onsubmit={answer}>
        {#if answerError}<p class="form-alert" role="alert">{answerError}</p>{/if}
        {#if answerSent}<p class="field-hint" role="status">
            Your {isOpener ? 'evidence' : 'counter-evidence'} was added. The moderator will see it.
          </p>{/if}
        <div class="form-field">
          <label for="counter-note">Your side of the story</label>
          <textarea id="counter-note" rows="4" maxlength={NOTE_LIMIT} bind:value={answerNote}
          ></textarea>
        </div>
        <div class="form-field">
          <label for="counter-files">Files (optional)</label>
          <input
            id="counter-files"
            type="file"
            multiple
            bind:this={fileInput}
            onchange={chooseAnswerFiles}
            aria-describedby="counter-files-hint"
          />
          <p class="field-hint" id="counter-files-hint">
            Up to {MAX_FILES} files of 10 MB each. Every file is scanned for malware.
          </p>
        </div>
        <div class="order-form-actions">
          <button class="button button-dark" type="submit" disabled={busy}
            >{busy ? 'Adding…' : isOpener ? 'Add evidence' : 'Add counter-evidence'}</button
          >
        </div>
      </form>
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
