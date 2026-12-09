<script lang="ts">
  import { page } from '$app/state';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { canModerate } from '#lib/moderation/api.ts';
  import Icon from '#lib/components/Icon.svelte';
  import { tick } from 'svelte';
  import { submitReport, type ReportReason, type ReportTarget } from './api.ts';

  let { targetType, targetId }: { targetType: ReportTarget; targetId: string } = $props();
  const id = $props.id();
  const title = $derived(targetType === 'account' ? 'Report user' : `Report ${targetType}`);
  const showFlag = $derived(targetType === 'message' || targetType === 'review');
  const triggerClass = $derived(
    showFlag ? 'report-flag' : 'button button-outline button-small report-trigger',
  );
  const signInHref = $derived(
    `/sign-in?next=${encodeURIComponent(page.url.pathname + page.url.search)}`,
  );

  let dialog = $state<HTMLDialogElement>();
  let trigger = $state<HTMLButtonElement>();
  let closeButton = $state<HTMLButtonElement>();
  let reason: ReportReason | '' = $state('');
  let description = $state('');
  let sending = $state(false);
  let sent = $state(false);
  let error: string | null = $state(null);

  function open() {
    reason = '';
    description = '';
    sent = false;
    error = null;
    dialog?.showModal();
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (!reason || !description.trim() || sending || sent || canModerate(session.account?.role))
      return;
    sending = true;
    error = await submitReport(targetType, targetId, reason, description.trim());
    sent = error === null;
    sending = false;
    if (sent) {
      await tick();
      closeButton?.focus();
    }
  }
</script>

{#snippet triggerContent()}
  {#if showFlag}
    <Icon name="flag" size={18} />
  {:else}
    {targetType === 'account' ? title : 'Report'}
  {/if}
{/snippet}

{#if session.account && !canModerate(session.account.role)}
  <button
    class={triggerClass}
    type="button"
    aria-label={title}
    title={showFlag ? title : undefined}
    bind:this={trigger}
    onclick={open}
  >
    {@render triggerContent()}
  </button>
  <dialog
    bind:this={dialog}
    class="confirm-dialog"
    aria-labelledby={`${id}-title`}
    onclose={() => trigger?.focus()}
    oncancel={(event) => {
      if (sending) event.preventDefault();
    }}
  >
    <h2 id={`${id}-title`}>{title}</h2>
    {#if sent}
      <p id={`${id}-status`} role="status">Your report was sent to moderation.</p>
      <button
        type="button"
        class="button button-dark"
        aria-describedby={`${id}-status`}
        bind:this={closeButton}
        onclick={() => dialog?.close()}>Close</button
      >
    {:else}
      <form class="report-form" onsubmit={submit}>
        <div class="form-field">
          <label for={`${id}-reason`}>Reason</label>
          <select id={`${id}-reason`} bind:value={reason} required disabled={sending}>
            <option value="" disabled>Select a reason</option>
            <option value="fraud">Fraud</option>
            <option value="illegal_content">Illegal content</option>
            <option value="spam">Spam</option>
            <option value="harassment">Harassment</option>
            <option value="other">Other</option>
          </select>
        </div>
        <div class="form-field">
          <label for={`${id}-description`}>Description</label>
          <textarea
            id={`${id}-description`}
            bind:value={description}
            rows={4}
            maxlength={2000}
            required
            disabled={sending}></textarea>
        </div>
        {#if error}<div class="field-error" role="alert">{error}</div>{/if}
        <div class="order-form-actions">
          <button
            type="submit"
            class="button button-dark"
            disabled={sending || !reason || !description.trim()}
          >
            {sending ? 'Sending…' : 'Submit report'}
          </button>
          <button
            type="button"
            class="button button-outline"
            disabled={sending}
            onclick={() => dialog?.close()}>Cancel</button
          >
        </div>
      </form>
    {/if}
  </dialog>
{:else if !session.account}
  <a class={triggerClass} aria-label={title} title={showFlag ? title : undefined} href={signInHref}>
    {@render triggerContent()}
  </a>
{/if}

<style>
  .report-trigger,
  .report-flag {
    --report-red: #b42318;
  }

  .report-trigger {
    margin-top: 8px;
    border-color: currentColor;
    background: transparent;
    color: var(--report-red);
  }

  .report-trigger:hover {
    color: #912018;
  }

  .report-flag {
    display: grid;
    place-items: center;
    flex: 0 0 36px;
    width: 36px;
    height: 36px;
    padding: 0;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: var(--report-red);
    cursor: pointer;
  }

  .report-flag:hover {
    background: #b4231812;
  }

  .report-flag:focus-visible {
    outline: 2px solid currentColor;
    outline-offset: 2px;
  }

  .report-form {
    display: grid;
    gap: 12px;
  }
</style>
