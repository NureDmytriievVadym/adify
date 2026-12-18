<script lang="ts">
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import Icon from '#lib/components/Icon.svelte';
  import {
    addWebsite,
    fetchWebsites,
    formatDay,
    reissueToken,
    removeWebsite,
    verifyWebsite,
    type Website,
  } from '#lib/accounts/websites.ts';

  let websites: Website[] | null = $state(null);
  let loadFailed = $state(false);
  let domain = $state('');
  let addError: string | null = $state(null);
  let adding = $state(false);
  let busyId: string | null = $state(null);
  let feedback: Record<string, { ok: boolean; message: string }> = $state({});
  let copied: string | null = $state(null);
  let confirmation: Confirmation | null = $state(null);
  let removed: string | null = $state(null);

  $effect(() => {
    fetchWebsites().then((result) => {
      websites = result;
      loadFailed = result === null;
    });
  });

  function replace(website: Website) {
    websites = (websites ?? []).map((item) => (item.id === website.id ? website : item));
  }

  async function add(event: SubmitEvent) {
    event.preventDefault();
    addError = domain.trim() ? null : "Enter your website's domain, such as example.com.";
    if (addError) return;
    adding = true;
    const result = await addWebsite(domain);
    adding = false;
    if (!result.ok) {
      addError = result.message;
      return;
    }
    websites = [...(websites ?? []), result.website];
    domain = '';
  }

  async function verify(website: Website) {
    busyId = website.id;
    const result = await verifyWebsite(website.id);
    busyId = null;
    if (!result.ok) {
      feedback[website.id] = { ok: false, message: result.message };
      return;
    }
    replace(result.website);
    feedback[website.id] =
      result.website.status === 'verified'
        ? { ok: true, message: `${website.domain} is verified.` }
        : {
            ok: false,
            message:
              'Record not found. Publish the TXT record above; DNS changes can take a few minutes to appear, then check again.',
          };
  }

  async function renew(website: Website) {
    busyId = website.id;
    const result = await reissueToken(website.id);
    busyId = null;
    if (!result.ok) {
      feedback[website.id] = { ok: false, message: result.message };
      return;
    }
    replace(result.website);
    feedback[website.id] = { ok: true, message: 'A new token is ready. Publish it instead.' };
  }

  function confirmRemove(website: Website) {
    confirmation = {
      title: `Remove ${website.domain}?`,
      message:
        website.status === 'verified'
          ? 'The website is no longer verified, so a publication link on it will show the customer a warning. You can add it again and verify it again later.'
          : 'The TXT token for this website stops working. You can add the website again later.',
      confirmLabel: 'Remove website',
      danger: true,
      run: () => remove(website),
    };
  }

  async function remove(website: Website) {
    busyId = website.id;
    const result = await removeWebsite(website.id);
    busyId = null;
    if (!result.ok) {
      feedback[website.id] = { ok: false, message: result.message };
      return;
    }
    websites = (websites ?? []).filter((item) => item.id !== website.id);
    delete feedback[website.id];
    removed = website.domain;
  }

  async function copy(website: Website) {
    try {
      await navigator.clipboard.writeText(website.txt_record_value);
      copied = website.id;
    } catch {
      copied = null;
    }
  }
</script>

<section class="register-card websites-card" id="websites" aria-labelledby="websites-title">
  <h2 id="websites-title" class="account-title">Websites</h2>
  <p class="field-hint">
    Show that you control a website’s domain by publishing a DNS TXT record. Verification confirms
    control of the domain only, not its traffic, audience, or advertising results.
  </p>

  {#if loadFailed}
    <p class="field-error">Your websites could not be loaded. Reload the page.</p>
  {:else if websites === null}
    <p class="field-hint" role="status">Loading your websites…</p>
  {:else}
    {#if removed}
      <p class="field-hint" role="status">{removed} was removed.</p>
    {/if}
    {#each websites as website (website.id)}
      {@const verified = website.status === 'verified'}
      <div class="verification-step website" data-testid="website">
        <div class="verification-heading">
          <h3>{website.domain}</h3>
          <span class="verification-badge" class:verified
            >{verified ? 'Verified' : 'Not verified'}</span
          >
        </div>
        {#if verified}
          <p class="field-hint">
            Domain control verified on {formatDay(website.verified_at ?? website.created_at)}.
          </p>
        {:else if website.token_expired}
          <p class="field-hint">
            This token expired on {formatDay(website.token_expires_at)}. Get a new one to continue.
          </p>
          <button
            class="button button-dark button-small"
            type="button"
            disabled={busyId === website.id}
            onclick={() => renew(website)}>Get a new token</button
          >
        {:else}
          <p class="field-hint">
            Add this TXT record at your DNS provider, then check it. The token is valid until {formatDay(
              website.token_expires_at,
            )}.
          </p>
          <dl class="account-details txt-record">
            <div>
              <dt>Type</dt>
              <dd>TXT</dd>
            </div>
            <div>
              <dt>Name</dt>
              <dd>{website.txt_record_name} <span class="field-hint">(or @)</span></dd>
            </div>
            <div>
              <dt>Value</dt>
              <dd class="txt-value" data-testid="txt-value">{website.txt_record_value}</dd>
            </div>
          </dl>
          <div class="website-actions">
            <button
              class="button button-dark button-small"
              type="button"
              disabled={busyId === website.id}
              aria-label={`Verify ${website.domain}`}
              onclick={() => verify(website)}
              >{busyId === website.id ? 'Checking DNS…' : 'Verify'}</button
            >
            <button
              class="button button-outline button-small"
              type="button"
              onclick={() => copy(website)}
              >{copied === website.id ? 'Copied' : 'Copy the value'}</button
            >
          </div>
        {/if}
        <div class="website-actions">
          <button
            class="button button-outline button-small"
            type="button"
            disabled={busyId === website.id}
            aria-label={`Remove ${website.domain}`}
            onclick={() => confirmRemove(website)}>Remove</button
          >
        </div>
        {#if feedback[website.id]}
          <p
            class={feedback[website.id].ok ? 'field-hint' : 'field-error'}
            role={feedback[website.id].ok ? 'status' : 'alert'}
          >
            {feedback[website.id].message}
          </p>
        {/if}
      </div>
    {/each}

    <form class="website-add" novalidate onsubmit={add}>
      <div class="form-field">
        <label for="website-domain">Add a website</label>
        <input
          id="website-domain"
          name="domain"
          autocomplete="url"
          spellcheck="false"
          placeholder="example.com"
          aria-invalid={addError ? 'true' : undefined}
          aria-describedby={addError ? 'website-domain-error' : 'website-domain-hint'}
          bind:value={domain}
        />
        <p class="field-hint" id="website-domain-hint">
          The domain only; a pasted address such as https://example.com/about works too.
        </p>
        {#if addError}<p class="field-error" id="website-domain-error">{addError}</p>{/if}
      </div>
      <button class="button button-dark register-submit" type="submit" disabled={adding}
        >{adding ? 'Adding…' : 'Add the website'} <Icon name="arrow" /></button
      >
    </form>
  {/if}
</section>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
