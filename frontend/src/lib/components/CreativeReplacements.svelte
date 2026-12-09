<script lang="ts">
  import ConfirmDialog, { type Confirmation } from './ConfirmDialog.svelte';
  import CreativePreview from './CreativePreview.svelte';
  import CreativeReport from './CreativeReport.svelte';
  import Icon from './Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import {
    answerCreativeReplacement,
    creativeMeasure,
    downloadOrderFile,
    formatMoment,
    requestCreativeReplacement,
    type CreativeCheck,
    type CreativeReplacement,
    type Order,
  } from '#lib/orders/api.ts';
  import { hasPreview } from '#lib/orders/preview.ts';

  // ADY-064 (FR-044, FR-120, FR-121): after work starts the customer may propose a new
  // creative for one in effect. It is checked like an upload and replaces nothing until the
  // provider agrees; the provider may decline. A dispute blocks both participants.
  let { order, onchange }: { order: Order; onchange: (order: Order) => void } = $props();

  let asking = $state(false);
  let creativeId = $state('');
  let file: File | null = $state(null);
  let text = $state('');
  let reason = $state('');
  let busy = $state(false);
  let error: string | null = $state(null);
  let outcome: { accepted: boolean; report: CreativeCheck[] } | null = $state(null);
  let fileInput: HTMLInputElement | undefined = $state();
  let confirmation: Confirmation | null = $state(null);

  const me = $derived(session.account?.id);
  const replacements = $derived(order.creative_replacements ?? []);
  const pending = $derived(replacements.find((r) => r.status === 'pending'));
  const answered = $derived(replacements.filter((r) => r.status !== 'pending'));
  const inEffect = $derived((order.creatives ?? []).filter((c) => !c.replaced_at));
  const allowed = $derived(Boolean(order.creative_replacement_allowed));
  const blocker = $derived(order.creative_replacement_blocker ?? null);
  const working = $derived(['in_progress', 'in_review'].includes(order.status));
  const shown = $derived(Boolean(blocker || allowed || replacements.length));

  function open() {
    asking = true;
    error = null;
    outcome = null;
    creativeId = inEffect.length === 1 ? inEffect[0].id : '';
  }

  function close() {
    asking = false;
    error = null;
    file = null;
    text = '';
    reason = '';
  }

  async function send(event: SubmitEvent) {
    event.preventDefault();
    error = null;
    outcome = null;
    if (!creativeId) {
      error = 'Choose the creative to replace.';
      return;
    }
    if (!file && !text.trim()) {
      error = 'Choose a file or enter a text for the new creative.';
      return;
    }
    busy = true;
    const result = await requestCreativeReplacement(order.id, creativeId, file, text, reason);
    busy = false;
    if (!result.ok) {
      error = result.message;
      return;
    }
    outcome = result.value;
    if (result.value.accepted) {
      close();
      if (fileInput) fileInput.value = '';
      onchange(result.value.order);
    }
  }

  async function answer(request: CreativeReplacement, agree: boolean) {
    busy = true;
    error = null;
    const result = await answerCreativeReplacement(order.id, request.id, agree);
    busy = false;
    if (!result.ok) {
      error = result.message;
      return;
    }
    onchange(result.value);
  }

  function confirmAnswer(request: CreativeReplacement, agree: boolean) {
    const version = request.creative_version;
    confirmation = agree
      ? {
          title: `Replace version ${version}?`,
          message: `The proposed creative takes effect as a new version and version ${version} is kept only as history. The order stays as it is.`,
          confirmLabel: 'Agree to replace',
          run: () => answer(request, true),
        }
      : {
          title: 'Decline the replacement?',
          message: `Version ${version} stays in effect and the order stays as it is. The customer can ask again.`,
          confirmLabel: 'Decline replacement',
          danger: true,
          run: () => answer(request, false),
        };
  }

  async function download(item: { url: string | null; filename: string | null }) {
    if (!item.url || !item.filename) return;
    const result = await downloadOrderFile({ url: item.url, filename: item.filename });
    if (!result.ok) error = result.message;
  }

  function closedAs(request: CreativeReplacement): string {
    if (request.status === 'agreed')
      return `Agreed on ${formatMoment(request.agreed_at ?? request.answered_at ?? '')} by both participants: it is now version ${request.new_version}.`;
    if (request.status === 'declined')
      return `Declined by the provider${request.answered_at ? ` on ${formatMoment(request.answered_at)}` : ''}: version ${request.creative_version} stayed in effect.`;
    return 'Closed: the customer accepted the work before the provider answered.';
  }
</script>

{#snippet proposal(request: CreativeReplacement)}
  {#if request.filename}
    <p class="creative-file">
      <button type="button" class="text-button" onclick={() => download(request)}
        >{request.filename}</button
      >
      <span>{creativeMeasure(request)}</span>
    </p>
  {/if}
  {#if request.text}<p class="evidence-note">{request.text}</p>{/if}
  {#if request.reason}
    <p class="evidence-note"><strong>Reason:</strong> {request.reason}</p>
  {/if}
{/snippet}

{#if shown}
  <h3 class="change-requests-title" id="creative-replacements">Replacing a creative</h3>
  {#if blocker}
    <p class="form-alert" role="status">{blocker}</p>
  {:else if working}
    <p class="field-hint">
      Work has started, so a creative is replaced only if the provider agrees. They may decline,
      even when most of the work is done.
    </p>
  {/if}
  {#if error}<p class="form-alert" role="alert">{error}</p>{/if}

  {#if pending}
    <div class="evidence-item replacement-pending">
      <div class="evidence-meta">
        <strong>Replacement requested for version {pending.creative_version}</strong>
        <span>{formatMoment(pending.requested_at)}</span>
      </div>
      {@render proposal(pending)}
      {#if !blocker && hasPreview(order, pending)}
        <CreativePreview {order} item={pending} label="Preview of the proposed creative" />
      {/if}
      <details>
        <summary>Validation report</summary>
        <CreativeReport checks={pending.report} />
      </details>
      {#if blocker}
        <p class="field-hint">The request waits until the dispute is resolved.</p>
      {:else if order.provider.id === me}
        <p class="field-hint">
          Agreeing replaces version {pending.creative_version} with this creative. Declining keeps version
          {pending.creative_version} in effect.
        </p>
        <div class="order-form-actions">
          <button
            type="button"
            class="button button-dark"
            disabled={busy}
            onclick={() => confirmAnswer(pending, true)}>Agree to replace</button
          >
          <button
            type="button"
            class="button button-outline"
            disabled={busy}
            onclick={() => confirmAnswer(pending, false)}>Decline</button
          >
        </div>
      {:else}
        <p class="field-hint" role="status">
          Waiting for the provider to agree or decline. Version {pending.creative_version} stays in effect
          until they agree.
        </p>
      {/if}
    </div>
  {/if}

  {#if allowed && !asking}
    <div class="order-form-actions">
      <button type="button" class="button button-outline" onclick={open}
        >Request a replacement</button
      >
    </div>
  {:else if allowed}
    <form class="order-form evidence-form" novalidate onsubmit={send}>
      <div class="form-field">
        <label for="replacement-target">Creative to replace</label>
        <select id="replacement-target" bind:value={creativeId}>
          {#if inEffect.length > 1}<option value="">Choose a version</option>{/if}
          {#each inEffect as creative (creative.id)}
            <option value={creative.id}
              >Version {creative.version}{creative.filename
                ? ` · ${creative.filename}`
                : ''}</option
            >
          {/each}
        </select>
      </div>
      <div class="form-field">
        <label for="replacement-file">New creative file</label>
        <input
          id="replacement-file"
          type="file"
          bind:this={fileInput}
          onchange={(event) => {
            file = event.currentTarget.files?.[0] ?? null;
            outcome = null;
          }}
          aria-describedby="replacement-file-hint"
        />
        <p class="field-hint" id="replacement-file-hint">
          It is checked against the order’s requirements like the first upload. Nothing is replaced
          until the provider agrees.
        </p>
      </div>
      <div class="form-field">
        <label for="replacement-text">Caption or ad text (optional)</label>
        <textarea id="replacement-text" rows="3" maxlength="20000" bind:value={text}></textarea>
      </div>
      <div class="form-field">
        <label for="replacement-reason">Why replace it? (optional)</label>
        <textarea id="replacement-reason" rows="2" maxlength="2000" bind:value={reason}></textarea>
      </div>
      <div class="order-form-actions">
        <button class="button button-dark" type="submit" disabled={busy}
          >{busy ? 'Checking…' : 'Check and send request'} <Icon name="arrow" size={16} /></button
        >
        <button class="button button-outline" type="button" onclick={close}>Cancel</button>
      </div>
    </form>
  {/if}

  {#if outcome}
    <div class="creative-outcome" role="status">
      <p>
        <strong
          >{outcome.accepted
            ? 'The new creative passed validation. The provider has been asked to agree.'
            : 'The new creative was rejected, so no request was sent and nothing changed. Fix the failed checks and try again.'}</strong
        >
      </p>
      {#if !outcome.accepted}<CreativeReport checks={outcome.report} />{/if}
    </div>
  {/if}

  {#if answered.length}
    <ol class="evidence-list replacement-history" aria-label="Replacement requests">
      {#each answered as request (request.id)}
        <li class="evidence-item">
          <div class="evidence-meta">
            <strong>Replacement of version {request.creative_version}</strong>
            <span>Requested {formatMoment(request.requested_at)}</span>
          </div>
          {@render proposal(request)}
          <p class="field-hint">{closedAs(request)}</p>
        </li>
      {/each}
    </ol>
  {/if}
{/if}

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
