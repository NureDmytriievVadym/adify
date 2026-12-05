<script lang="ts">
  import { chatHref } from '#lib/routing/record-paths.ts';
  import { profileHref } from '#lib/accounts/public.ts';
  import { PUBLIC_API_BASE_URL } from '$app/env/public';
  import { page } from '$app/state';
  import { goto } from '$app/navigation';
  import type { PageData } from './$types';
  import { categoryName, formatUah } from '#lib/listings/catalog.ts';
  import {
    deleteListing,
    fetchListing,
    formatDay,
    formatDelivery,
    kyivToday,
    pauseListing,
    resumeListing,
    revealPhone,
    startChat,
    type ContactResult,
    formatSize,
    type ApiAudience,
    type Attachment,
    type ListingStatus,
    type ListingType,
    type Spec,
  } from '#lib/listings/api.ts';
  import ListingArtwork from '#lib/components/ListingArtwork.svelte';
  import PreviewNotice from '#lib/components/PreviewNotice.svelte';
  import ReportButton from '#lib/reports/ReportButton.svelte';
  import ListingModeration from '#lib/moderation/ListingModeration.svelte';
  import { canModerate } from '#lib/moderation/api.ts';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { presetLines, type PlacementPreset } from '#lib/catalog/categories.svelte.ts';

  let { data }: { data: PageData } = $props();

  interface View {
    id: string | null;
    ownerId: string | null;
    ownerHref: string | null;
    sample: boolean;
    categoryId: string;
    type: ListingType;
    title: string;
    description: string;
    owner: string;
    ownerRole: string;
    price: number;
    delivery: string;
    placement: Spec[];
    /** FR-115: the category's preset when the listing was published or moved to it. */
    preset: PlacementPreset | null;
    audience: ApiAudience | null;
    attachments: Attachment[];
    status: ListingStatus;
    expiryDate: string | null;
  }

  let live = $derived(data.listingResult);
  const moderating = $derived(canModerate(session.account?.role));

  const initials = (name: string) =>
    name
      .split(/\s+/)
      .map((word) => word[0])
      .join('')
      .slice(0, 2)
      .toUpperCase();

  const view: View | null = $derived.by(() => {
    if (data.demo) {
      const { categoryId, type, title, description, owner, price, delivery, placement } = data.demo;
      return {
        id: null,
        ownerId: null,
        ownerHref: null,
        sample: true,
        categoryId,
        type,
        title,
        description,
        owner,
        ownerRole: `${type === 'offer' ? 'Provider' : 'Customer'} · Sample profile`,
        price,
        delivery,
        placement,
        preset: null,
        audience: null,
        attachments: [],
        status: 'active',
        expiryDate: null,
      };
    }
    if (!live?.ok) return null;
    const { listing } = live;
    return {
      id: listing.id,
      ownerId: listing.owner.id,
      ownerHref: profileHref(listing.owner, 'listings'),
      sample: false,
      categoryId: listing.category,
      type: listing.type,
      title: listing.title,
      description: listing.description,
      owner: listing.owner.display_name,
      ownerRole: listing.owner.role === 'provider' ? 'Provider' : 'Customer',
      price: Number(listing.price_uah),
      delivery: formatDelivery(listing.delivery_days),
      placement: listing.specs,
      preset: (listing as { preset?: PlacementPreset | null }).preset ?? null,
      audience: listing.audience,
      attachments: listing.attachments,
      status: listing.status,
      expiryDate: listing.expiry_date,
    };
  });

  let phone: string | null = $state(null);
  let contactResult: (ContactResult & { ok: false }) | { ok: true; message: string } | null =
    $state(null);
  let contacting = $state(false);
  let changing = $state(false);
  let stateError: string | null = $state(null);
  let confirmingDelete = $state(false);
  let deleting = $state(false);
  let deleteError: string | null = $state(null);

  $effect(() => {
    void data.listingId;
    phone = null;
    contactResult = null;
    stateError = null;
    confirmingDelete = false;
    deleteError = null;
  });

  // FR-018–FR-020: only an active listing takes new orders; FR-026 still allows chats.
  const closed = $derived(!!view && view.status !== 'active');
  const stateLabels = { paused: 'Paused', expired: 'Expired', soft_deleted: 'Deleted' };
  const until = $derived(view?.expiryDate ? formatDay(view.expiryDate) : '');

  async function toggleState() {
    if (!view?.id) return;
    const { id, status } = view;
    const initialResult = data.listingResult;
    changing = true;
    stateError = null;
    try {
      const result = status === 'paused' ? await resumeListing(id) : await pauseListing(id);
      if (data.listingResult !== initialResult) return;
      if (result.ok) live = { ok: true, listing: result.listing };
      else {
        stateError = result.message;
        // The listing expired while the page was open: show its current state.
        if (result.type === 'listing_expired') {
          const fresh = await fetchListing(id);
          if (data.listingResult === initialResult && fresh.ok) live = fresh;
        }
      }
    } finally {
      changing = false;
    }
  }

  let copied = $state(false);
  let copyHint = $state(false);
  let phoneText: HTMLSpanElement | undefined = $state();

  // +380501110101 → +380 50 111 01 01, the way Ukrainian numbers are usually written.
  const formatPhone = (raw: string) =>
    raw.replace(/^\+380(\d{2})(\d{3})(\d{2})(\d{2})$/, '+380 $1 $2 $3 $4');

  // The Clipboard API can be refused (permissions, insecure origins), so fall back step by step.
  async function copyPhone() {
    if (!phone) return;
    copyHint = false;
    try {
      await navigator.clipboard.writeText(phone);
    } catch {
      const field = Object.assign(document.createElement('textarea'), { value: phone });
      document.body.append(field);
      field.select();
      const done = document.execCommand('copy');
      field.remove();
      if (!done) {
        getSelection()?.selectAllChildren(phoneText!);
        copyHint = true;
        return;
      }
    }
    copied = true;
    setTimeout(() => (copied = false), 2000);
  }

  async function removeListing() {
    if (!view?.id) return;
    deleting = true;
    deleteError = null;
    const result = await deleteListing(view.id);
    deleting = false;
    if (result.ok) return goto('/listings/mine', { state: { listingDeleted: result.result } });
    deleteError = result.message;
  }

  async function reveal() {
    if (!view?.id) return;
    contacting = true;
    const result = await revealPhone(view.id);
    contacting = false;
    if (result.ok) {
      phone = result.phone ?? null;
      contactResult = null;
    } else contactResult = result;
  }

  async function chat() {
    if (!view?.id) return;
    contacting = true;
    const result = await startChat(view.id);
    contacting = false;
    if (result.ok && result.chatId) return goto(chatHref(result.chatId));
    contactResult = result.ok ? null : result;
  }

  const signInHref = $derived(`/sign-in?next=${encodeURIComponent(page.url.pathname)}`);

  const attachmentUrl = (attachment: Attachment) => `${PUBLIC_API_BASE_URL}${attachment.url}`;

  const audienceLines = (audience: ApiAudience) => {
    const lines: { label: string; value: string }[] = [];
    if (audience.age_min !== null || audience.age_max !== null) {
      lines.push({
        label: 'Age',
        value:
          audience.age_min !== null && audience.age_max !== null
            ? `${audience.age_min}–${audience.age_max}`
            : audience.age_min !== null
              ? `${audience.age_min}+`
              : `Up to ${audience.age_max}`,
      });
    }
    if (audience.country) lines.push({ label: 'Country', value: audience.country });
    if (audience.socioeconomic)
      lines.push({ label: 'Socioeconomic background', value: audience.socioeconomic });
    if (audience.traits.length) lines.push({ label: 'Traits', value: audience.traits.join(', ') });
    return lines;
  };
</script>

<svelte:head
  ><title>{view ? `${view.title} — Adify` : 'Listing — Adify'}</title>
  {#if view?.sample}<meta
      name="description"
      content={`Sample ${categoryName(view.categoryId).toLowerCase()} listing. ${view.title}. Explore the Adify website preview.`}
    />{/if}</svelte:head
>

<div class="container page-content" class:listing-loading={!view && !live}>
  <nav class="breadcrumbs" aria-label="Breadcrumb">
    <a href="/">Home</a><Icon name="chevron" size={13} /><a href="/listings">Marketplace</a><Icon
      name="chevron"
      size={13}
    /><span aria-current="page">{data.demo ? 'Sample listing' : 'Listing'}</span>
  </nav>
  {#if view}
    {#if view.sample}<PreviewNotice />{/if}
    <div class="detail-layout">
      <div class="detail-main">
        <div class="detail-title">
          <span class="eyebrow"
            >{categoryName(view.categoryId)} · {view.type === 'offer'
              ? 'Advertising offer'
              : 'Ad request'}</span
          >
          {#if closed}
            <span class="listing-state" class:expired={view.status !== 'paused'}
              >{stateLabels[view.status as keyof typeof stateLabels]}</span
            >
          {/if}
          <h1>{view.title}</h1>
          {#if !view.sample && page.state.listingSaved}
            <p class="save-notice" role="status">
              <Icon name="check" size={16} /> Your changes are saved.
            </p>
          {/if}
        </div>
        <ListingArtwork category={view.categoryId} large />
        <section class="detail-section">
          <h2>About this {view.type === 'offer' ? 'placement' : 'request'}</h2>
          <p>{view.description}</p>
        </section>
        <section class="detail-section">
          <h2>Placement specification</h2>
          {#if view.placement.length}<p class="muted">
              The technical requirements for this {view.sample ? 'example placement' : 'listing'}.
            </p>
            <dl class="specification-list">
              {#each view.placement as spec (spec.label)}<div>
                  <dt>{spec.label}</dt>
                  <dd>{spec.value}</dd>
                </div>{/each}
            </dl>{:else}<p>
              {view.type === 'offer'
                ? 'No technical requirements specified by the provider.'
                : 'No technical requirements specified by the customer.'}
            </p>{/if}
        </section>
        {#if view.preset}
          <section class="detail-section">
            <h2>Placement preset</h2>
            <p class="muted">
              The {categoryName(view.categoryId)} limits in effect when this listing was published. Creatives
              for its orders follow them.
            </p>
            <dl class="specification-list">
              {#each presetLines(view.preset) as line (line.label)}<div>
                  <dt>{line.label}</dt>
                  <dd>{line.value}</dd>
                </div>{/each}
            </dl>
          </section>
        {/if}
        {#if view.audience}
          <section class="detail-section">
            <h2>Target audience</h2>
            <dl class="specification-list">
              {#each audienceLines(view.audience) as line (line.label)}<div>
                  <dt>{line.label}</dt>
                  <dd>{line.value}</dd>
                </div>{/each}
            </dl>
          </section>
        {/if}
        {#if view.attachments.length}
          <section class="detail-section">
            <h2>Attachments</h2>
            <ul class="attachment-grid">
              {#each view.attachments as attachment (attachment.id)}
                <li>
                  <a href={attachmentUrl(attachment)} target="_blank" rel="noopener noreferrer">
                    {#if attachment.content_type.startsWith('image/')}
                      <img src={attachmentUrl(attachment)} alt="" loading="lazy" />
                    {:else}
                      <span class="attachment-file" aria-hidden="true"
                        >{attachment.content_type === 'application/pdf' ? 'PDF' : 'MP4'}</span
                      >
                    {/if}
                    {attachment.filename}
                    <span>{formatSize(attachment.size)}</span>
                  </a>
                </li>
              {/each}
            </ul>
          </section>
        {/if}
      </div>
      <aside class="detail-sidebar">
        <div class="provider-card">
          <div class="provider-heading">
            <span class="avatar avatar-large">{initials(view.owner)}</span>
            <div>
              {#if view.ownerHref}
                <a class="text-link" href={view.ownerHref}><strong>{view.owner}</strong></a>
              {:else}
                <strong>{view.owner}</strong>
              {/if}
              <span>{view.ownerRole}</span>
            </div>
          </div>
          <div class="detail-price">
            <span>{view.type === 'offer' ? 'Placement price' : 'Request budget'}</span><strong
              >{formatUah(view.price)}</strong
            >
          </div>
          <div class="delivery-info">
            <Icon name="clock" size={18} /><span>Estimated delivery: {view.delivery}</span>
          </div>
          {#if moderating}
            {#if view.id}
              {#key view.id}
                <ListingModeration
                  listingId={view.id}
                  alreadyRemoved={view.status === 'soft_deleted'}
                />
              {/key}
            {/if}
          {:else if !view.sample && session.account && view.ownerId === session.account.id && view.status === 'soft_deleted'}
            <p class="listing-state-note closed-note">
              You deleted this listing. It is hidden from the marketplace and kept only because
              orders refer to it.
            </p>
          {:else if !view.sample && session.account && view.ownerId === session.account.id}
            <div class="preview-actions">
              <a class="button button-dark" href={`/listings/${view.id}/edit`}
                >Edit listing <Icon name="arrow" size={18} /></a
              >
              <button
                class="button button-outline"
                type="button"
                disabled={changing || view.status === 'expired'}
                aria-describedby="listing-state-note"
                onclick={toggleState}
                >{view.status === 'active' ? 'Pause listing' : 'Resume listing'}</button
              >
            </div>
            {#if stateError}<p class="field-error" role="alert">{stateError}</p>{/if}
            <p id="listing-state-note" class="small-note listing-state-note" aria-live="polite">
              {view.status === 'active'
                ? `Active until ${until}. Pausing hides it from the marketplace and stops new orders; existing orders continue.`
                : view.status === 'paused'
                  ? `Paused: hidden from the marketplace and not accepting new orders. You can resume it until ${until}.`
                  : view.expiryDate && view.expiryDate <= kyivToday()
                    ? `Expired on ${until}. An expired listing cannot be resumed.`
                    : 'This listing expired and cannot be resumed.'}
            </p>
            <p class="small-note">This is your listing. Changes appear here as soon as you save.</p>
            <div class="delete-listing">
              {#if confirmingDelete}
                <p class="delete-question" id="delete-question">
                  <strong>Delete this listing?</strong> If it has orders, it stays in their records but
                  leaves the marketplace for good. Otherwise it is removed permanently.
                </p>
                <div class="delete-actions" role="group" aria-labelledby="delete-question">
                  <button
                    class="button button-small delete-confirm"
                    type="button"
                    disabled={deleting}
                    onclick={removeListing}>Delete listing</button
                  >
                  <button
                    class="button button-small button-outline"
                    type="button"
                    disabled={deleting}
                    onclick={() => (confirmingDelete = false)}>Keep it</button
                  >
                </div>
                {#if deleteError}<p class="field-error" role="alert">{deleteError}</p>{/if}
              {:else}
                <button
                  class="delete-trigger"
                  type="button"
                  onclick={() => (confirmingDelete = true)}>Delete listing</button
                >
              {/if}
            </div>
          {:else if session.restored || view.sample}
            <div class="preview-actions" aria-describedby="contact-note">
              {#if view.sample}
                <button class="button button-dark" type="button" disabled
                  >Start chat <Icon name="social" size={18} /></button
                >
              {:else if !session.account}
                <a class="button button-dark" href={signInHref}
                  >Start chat <Icon name="social" size={18} /></a
                >
              {:else}
                <button
                  class="button button-dark"
                  type="button"
                  disabled={contacting}
                  onclick={chat}>Start chat <Icon name="social" size={18} /></button
                >
              {/if}
              {#if view.sample}
                <button class="button button-outline" type="button" disabled
                  >Reveal phone number</button
                >
              {:else if !session.account}
                <a class="button button-outline" href={signInHref}>Reveal phone number</a>
              {:else if phone}
                <div class="revealed-phone">
                  <div class="revealed-phone-text">
                    <span class="revealed-phone-label">Phone</span>
                    <span class="revealed-phone-number" bind:this={phoneText}
                      >{formatPhone(phone)}</span
                    >
                  </div>
                  <div class="revealed-phone-actions">
                    <a class="phone-action phone-call" href={`tel:${phone}`}
                      ><Icon name="phone" size={15} /><span class="phone-action-label">Call</span
                      ></a
                    >
                    <button class="phone-action" type="button" onclick={copyPhone}
                      ><Icon name={copied ? 'check' : 'copy'} size={15} /><span
                        class="phone-action-label">{copied ? 'Copied' : 'Copy'}</span
                      ></button
                    >
                  </div>
                </div>
                {#if copyHint}
                  <p class="small-note" role="status">
                    The number is selected. Press Ctrl+C (⌘C on a Mac) to copy it.
                  </p>
                {/if}
              {:else}
                <button
                  class="button button-outline"
                  type="button"
                  disabled={contacting}
                  onclick={reveal}>Reveal phone number</button
                >
              {/if}
            </div>
            {#if closed}
              <p id="closed-note" class="listing-state-note closed-note">
                {view.status === 'paused'
                  ? 'This listing is paused and is not accepting new orders. You can still chat with the owner.'
                  : view.status === 'expired'
                    ? 'This listing has expired and is not accepting new orders. You can still chat with the owner.'
                    : 'The owner deleted this listing, so it is not accepting new orders. You can still chat with the owner.'}
              </p>
            {/if}
            {#if contactResult}
              <p class={contactResult.ok ? 'small-note' : 'field-error'} role="alert">
                {contactResult.message}
                {#if !contactResult.ok && contactResult.type === 'verification_required'}
                  <a class="text-link" href="/account#verification">Verify now</a>
                {/if}
              </p>
            {/if}
            <p id="contact-note" class="small-note">
              {view.sample
                ? 'Contact actions are unavailable in this preview. In the marketplace, they require a signed-in account with verified email and phone.'
                : !session.account
                  ? 'Sign in to reveal the owner’s phone number or start a chat. Email addresses are never shown to other users.'
                  : 'Revealing the phone number and starting a chat need a verified email address and phone number. Email addresses are never shown to other users.'}
            </p>
          {/if}
          {#if view.id && session.restored && !moderating && view.ownerId !== session.account?.id}
            {#key view.id}
              <ReportButton targetType="listing" targetId={view.id} />
            {/key}
          {/if}
        </div>
        <div class="sidebar-note">
          <Icon name="shield" size={22} />
          <p>
            <strong>Clear requirements. Shared expectations.</strong><br />Review the placement
            specification before agreeing on an order.
          </p>
        </div>
        {#if !moderating}
          <a class="text-link" href="/orders/demo"
            >View an example order <Icon name="arrow" size={17} /></a
          >
        {/if}
      </aside>
    </div>
  {:else if live && !live.ok}
    <div class="page-intro">
      <h1>{live.notFound ? 'Listing not found.' : 'Something went wrong.'}</h1>
      <p role="alert">{live.message}</p>
      <a class="button button-dark" href="/listings">Back to the marketplace</a>
    </div>
  {:else}
    <p class="field-hint" role="status">Loading the listing…</p>
  {/if}
</div>

<style>
  .listing-loading {
    min-height: 100vh;
  }
</style>
