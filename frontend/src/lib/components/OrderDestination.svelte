<script lang="ts">
  import { tick } from 'svelte';
  import {
    MAX_DESTINATION_LENGTH,
    setDestinationLink,
    validateDestination,
    type Order,
  } from '#lib/orders/api.ts';

  // FR-126 (ADY-058): the customer says where the ad should lead; Adify builds the UTM
  // tracking link from it. The provider sees the same links but cannot change them.
  let { order, onchange }: { order: Order; onchange: (order: Order) => void } = $props();

  // Another save, or a refresh of the order, replaces what the field shows.
  let link = $derived(order.destination_url ?? '');
  let error: string | null = $state(null);
  let saving = $state(false);
  let copied = $state(false);
  let copyFailed = $state(false);
  let input: HTMLInputElement | undefined = $state();

  const editable = $derived(Boolean(order.destination_editable));
  const changed = $derived(link.trim() !== (order.destination_url ?? ''));

  async function save(next: string) {
    error = validateDestination(next);
    if (!error) {
      saving = true;
      const result = await setDestinationLink(order.id, next);
      saving = false;
      if (result.ok) onchange(result.value);
      else error = result.message;
    }
    if (error) {
      await tick();
      input?.focus();
    }
  }

  async function copy(text: string) {
    copied = false;
    copyFailed = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch {
      copyFailed = true;
    }
  }
</script>

<h2 class="account-title">Destination link</h2>

{#if editable || order.destination_url}
  {#if editable}
    <form
      class="destination-form"
      novalidate
      onsubmit={(event) => {
        event.preventDefault();
        save(link);
      }}
    >
      <div class="form-field">
        <label for="destination_url">Where should the ad lead?</label>
        <input
          id="destination_url"
          name="destination_url"
          type="url"
          inputmode="url"
          autocomplete="off"
          placeholder="https://example.com/landing"
          maxlength={MAX_DESTINATION_LENGTH + 100}
          bind:value={link}
          bind:this={input}
          aria-invalid={error ? 'true' : undefined}
          aria-describedby={error ? 'destination-error destination-hint' : 'destination-hint'}
        />
        <p class="field-hint" id="destination-hint">
          Optional. Only https links, up to 2,048 characters. Adify adds tracking parameters to it.
        </p>
        {#if error}<p class="field-error" id="destination-error" role="alert">{error}</p>{/if}
      </div>
      <div class="destination-actions">
        <button class="button button-dark" type="submit" disabled={saving || !changed}>
          {saving ? 'Saving…' : order.destination_url ? 'Update link' : 'Save link'}
        </button>
        {#if order.destination_url}
          <button
            class="button button-outline"
            type="button"
            disabled={saving}
            onclick={() => save('')}>Remove link</button
          >
        {/if}
      </div>
    </form>
  {:else}
    <dl class="account-details">
      <div>
        <dt>Customer’s link</dt>
        <dd class="destination-value">{order.destination_url}</dd>
      </div>
    </dl>
  {/if}

  {#if order.tracking_url}
    <div class="tracking-box">
      <h3 class="tracking-title">Tracking link</h3>
      <p class="field-hint" id="tracking-hint">
        Use this link in the ad. The utm_source, utm_medium and utm_campaign parameters show the
        traffic from Adify in your own analytics.
      </p>
      <code class="tracking-link" aria-describedby="tracking-hint">{order.tracking_url}</code>
      <div class="destination-actions">
        <button
          class="button button-outline button-small"
          type="button"
          onclick={() => copy(order.tracking_url ?? '')}>Copy tracking link</button
        >
        {#if copied}<span class="field-hint" role="status">Copied.</span>{/if}
        {#if copyFailed}
          <span class="field-error" role="alert">Copy failed. Select the link and copy it.</span>
        {/if}
      </div>
    </div>
  {/if}
{:else}
  <p class="field-hint">The customer hasn’t added a link for this ad.</p>
{/if}
