<script lang="ts">
  import Icon from './Icon.svelte';
  import { presetIsEmpty, presetSummary } from '#lib/catalog/categories.svelte.ts';
  import { formatSize } from '#lib/listings/api.ts';
  import {
    downloadOrderFile,
    formatMoment,
    uploadCreative,
    type Creative,
    type CreativeCheck,
    type Order,
  } from '#lib/orders/api.ts';

  // FR-120, FR-121, FR-123 (ADY-055): the customer uploads a creative, Adify checks it against
  // the order's requirements and shows every check. Only creatives that pass are kept.
  let { order, onchange }: { order: Order; onchange: (order: Order) => void } = $props();

  let file: File | null = $state(null);
  let text = $state('');
  let message: string | null = $state(null);
  let busy = $state(false);
  let outcome: { accepted: boolean; report: CreativeCheck[] } | null = $state(null);
  let fileInput: HTMLInputElement | undefined = $state();

  const creatives = $derived(order.creatives ?? []);
  const allowed = $derived(Boolean(order.creative_upload_allowed));
  const required = $derived(Boolean(order.requirements.requires_creatives));
  const preset = $derived(order.requirements.preset);

  function choose(event: Event) {
    file = (event.currentTarget as HTMLInputElement).files?.[0] ?? null;
    message = null;
    outcome = null;
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    message = null;
    outcome = null;
    if (!file && !text.trim()) {
      message = 'Choose a file or enter a text.';
      return;
    }
    busy = true;
    const result = await uploadCreative(order.id, file, text);
    busy = false;
    if (!result.ok) {
      message = result.message;
      return;
    }
    outcome = result.value;
    if (result.value.accepted) {
      file = null;
      text = '';
      if (fileInput) fileInput.value = '';
      onchange(result.value.order);
    }
  }

  async function download(creative: Creative) {
    if (!creative.url || !creative.filename) return;
    const result = await downloadOrderFile({ url: creative.url, filename: creative.filename });
    if (!result.ok) message = result.message;
  }

  const measured = (creative: Creative) =>
    [
      creative.size === null ? null : formatSize(creative.size),
      creative.width ? `${creative.width}×${creative.height} px` : null,
      creative.duration_seconds ? `${creative.duration_seconds} s` : null,
    ]
      .filter(Boolean)
      .join(' · ');
</script>

{#snippet report(checks: CreativeCheck[])}
  <ul class="creative-report">
    {#each checks as check (check.name)}
      <li class:failed={!check.passed}>
        <strong>{check.passed ? 'Passed' : 'Failed'}: {check.label}</strong>
        <span>{check.actual}, allowed {check.allowed}</span>
      </li>
    {/each}
  </ul>
{/snippet}

{#if allowed || required || creatives.length}
  <h2 class="account-title" id="creatives">Creatives</h2>
  <p class="field-hint">
    {required
      ? 'Work can start only after a creative passes validation.'
      : 'Advertising materials for this order. A creative is optional here.'}
    {#if preset && !presetIsEmpty(preset)}Requirements: {presetSummary(preset)}.{/if}
  </p>

  {#if creatives.length}
    <ol class="evidence-list">
      {#each creatives as creative (creative.id)}
        <li class="evidence-item">
          <div class="evidence-meta">
            <strong>Version {creative.version}</strong>
            <span>{formatMoment(creative.created_at)}</span>
          </div>
          {#if creative.filename}
            <p class="creative-file">
              <button type="button" class="text-button" onclick={() => download(creative)}
                >{creative.filename}</button
              >
              <span>{measured(creative)}</span>
            </p>
          {/if}
          {#if creative.text}<p class="evidence-note">{creative.text}</p>{/if}
          <details>
            <summary>Validation report</summary>
            {@render report(creative.report)}
          </details>
        </li>
      {/each}
    </ol>
  {:else}
    <p class="field-hint">No validated creative yet.</p>
  {/if}

  {#if allowed}
    <form class="order-form evidence-form" novalidate onsubmit={submit}>
      {#if message}<p class="form-alert" role="alert">{message}</p>{/if}
      <div class="form-field">
        <label for="creative-file">Creative file</label>
        <input
          id="creative-file"
          type="file"
          bind:this={fileInput}
          onchange={choose}
          aria-describedby="creative-file-hint"
        />
        <p class="field-hint" id="creative-file-hint">
          The type is detected from the file itself, and every file is scanned for malware.
        </p>
      </div>
      <div class="form-field">
        <label for="creative-text">Caption or ad text (optional)</label>
        <textarea id="creative-text" rows="3" maxlength="20000" bind:value={text}></textarea>
      </div>
      <div class="order-form-actions">
        <button class="button button-dark" type="submit" disabled={busy}
          >{busy ? 'Checking…' : 'Check and upload'} <Icon name="arrow" size={16} /></button
        >
      </div>
    </form>
  {:else if message}
    <p class="form-alert" role="alert">{message}</p>
  {/if}

  {#if outcome}
    <div class="creative-outcome" role="status">
      <p>
        <strong
          >{outcome.accepted
            ? 'The creative passed validation and was added.'
            : 'The creative was rejected and not saved. Fix the failed checks and upload again.'}</strong
        >
      </p>
      {#if !outcome.accepted}{@render report(outcome.report)}{/if}
    </div>
  {/if}
{/if}
