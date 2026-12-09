<script lang="ts">
  import { invalidate } from '$app/navigation';
  import {
    changeReportStatus,
    reportsDependency,
    type ReportEntry,
    type ReportTransition,
  } from './api.ts';

  let { report }: { report: ReportEntry } = $props();
  const id = $props.id();
  let dialog = $state<HTMLDialogElement>();
  let decision = $state<'resolved' | 'dismissed'>('resolved');
  let details = $state('');
  let error = $state<string | null>(null);
  let dialogError = $state<string | null>(null);
  let pending = $state(false);
  const action = $derived(decision === 'resolved' ? 'Resolve report' : 'Dismiss report');
  const detailLabel = $derived(decision === 'resolved' ? 'Resolution details' : 'Dismissal reason');
  const text = $derived(details.trim());
  const maxLength = 2000;
  const tooLong = $derived(Array.from(text).length > maxLength);

  function open(status: typeof decision) {
    decision = status;
    details = '';
    dialogError = null;
    error = null;
    dialog?.showModal();
  }

  async function change(transition: ReportTransition) {
    if (pending) return;
    pending = true;
    error = null;
    dialogError = null;
    try {
      const result = await changeReportStatus(report.id, transition);
      if (transition.status !== 'in_review') {
        if (result.ok) dialog?.close();
        else dialogError = result.message;
      } else if (!result.ok) {
        error = result.message;
      }
      await invalidate(reportsDependency);
    } finally {
      pending = false;
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (!text || tooLong || report.status !== 'in_review') return;
    void change(
      decision === 'resolved'
        ? { status: decision, resolution_details: text }
        : { status: decision, reason: text },
    );
  }
</script>

{#if report.status === 'open' || report.status === 'in_review'}
  <div class="workflow-actions">
    {#if report.status === 'open'}
      <button
        class="button button-small button-dark"
        type="button"
        disabled={pending}
        onclick={() => change({ status: 'in_review' })}>Start review</button
      >
    {:else}
      <button
        class="button button-small button-dark"
        type="button"
        disabled={pending}
        onclick={() => open('resolved')}>Resolve report</button
      >
      <button
        class="button button-small button-outline"
        type="button"
        disabled={pending}
        onclick={() => open('dismissed')}>Dismiss report</button
      >
    {/if}
  </div>
{/if}
{#if error}<p class="field-error" role="alert">{error}</p>{/if}

<dialog
  class="confirm-dialog"
  aria-labelledby={`${id}-title`}
  bind:this={dialog}
  oncancel={(event) => {
    if (pending) event.preventDefault();
  }}
>
  <h2 id={`${id}-title`}>{action}?</h2>
  <form class="decision-form" onsubmit={submit}>
    <div class="form-field">
      <label for={`${id}-details`}>{detailLabel}</label>
      <textarea
        id={`${id}-details`}
        rows="4"
        maxlength={decision === 'dismissed' ? maxLength : undefined}
        required
        disabled={pending}
        aria-invalid={tooLong}
        aria-describedby={tooLong ? `${id}-length-error` : undefined}
        bind:value={details}></textarea>
      {#if tooLong}
        <p id={`${id}-length-error`} class="field-error" role="alert">
          Enter no more than {maxLength} characters.
        </p>
      {/if}
    </div>
    {#if dialogError}<p class="field-error" role="alert">{dialogError}</p>{/if}
    <div class="order-form-actions">
      <button class="button button-dark" type="submit" disabled={pending || !text || tooLong}
        >{pending ? 'Saving…' : action}</button
      >
      <button
        class="button button-outline"
        type="button"
        disabled={pending}
        onclick={() => dialog?.close()}>Cancel</button
      >
    </div>
  </form>
</dialog>

<style>
  .decision-form {
    display: grid;
    gap: 14px;
  }

  .decision-form .field-error {
    margin: 0;
  }

  .workflow-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
</style>
