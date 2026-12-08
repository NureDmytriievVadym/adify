<script lang="ts">
  import { invalidate } from '$app/navigation';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import {
    changeReportStatus,
    reportsDependency,
    type ReportEntry,
    type ReportTransition,
  } from './api.ts';

  let { report }: { report: ReportEntry } = $props();
  const id = $props.id();
  let dialog = $state<HTMLDialogElement>();
  let reason = $state('');
  let error = $state<string | null>(null);
  let dismissalError = $state<string | null>(null);
  let pending = $state(false);
  let confirmation = $state<Confirmation | null>(null);

  function open() {
    reason = '';
    dismissalError = null;
    error = null;
    dialog?.showModal();
  }

  async function change(transition: ReportTransition) {
    if (pending) return;
    pending = true;
    error = null;
    dismissalError = null;
    try {
      const result = await changeReportStatus(report.id, transition);
      if (transition.status === 'dismissed') {
        if (result.ok) dialog?.close();
        else dismissalError = result.message;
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
    const text = reason.trim();
    if (text) void change({ status: 'dismissed', reason: text });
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
        onclick={() =>
          (confirmation = {
            title: 'Resolve report?',
            message: 'This will close the report as resolved.',
            confirmLabel: 'Resolve report',
            run: () => change({ status: 'resolved' }),
          })}>Resolve report</button
      >
    {/if}
    <button
      class="button button-small button-outline"
      type="button"
      disabled={pending}
      onclick={open}>Dismiss report</button
    >
  </div>
{/if}
{#if error}<p class="field-error" role="alert">{error}</p>{/if}

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
<dialog
  class="confirm-dialog"
  aria-labelledby={`${id}-title`}
  bind:this={dialog}
  oncancel={(event) => {
    if (pending) event.preventDefault();
  }}
>
  <h2 id={`${id}-title`}>Dismiss report?</h2>
  <form class="dismissal-form" onsubmit={submit}>
    <div class="form-field">
      <label for={`${id}-reason`}>Dismissal reason</label>
      <textarea
        id={`${id}-reason`}
        rows="4"
        maxlength="2000"
        required
        disabled={pending}
        bind:value={reason}></textarea>
    </div>
    {#if dismissalError}<p class="field-error" role="alert">{dismissalError}</p>{/if}
    <div class="order-form-actions">
      <button class="button button-dark" type="submit" disabled={pending || !reason.trim()}
        >{pending ? 'Dismissing…' : 'Dismiss report'}</button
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
  .dismissal-form {
    display: grid;
    gap: 14px;
  }

  .dismissal-form .field-error {
    margin: 0;
  }

  .workflow-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
</style>
