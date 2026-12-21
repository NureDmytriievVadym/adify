<script lang="ts">
  import { orderHref } from '#lib/routing/record-paths.ts';
  import { profileHref } from '#lib/accounts/public.ts';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { goto } from '$app/navigation';
  import { page } from '$app/state';
  import { roleName } from '#lib/chats/api.ts';
  import CreateOrderForm from '#lib/components/CreateOrderForm.svelte';
  import ChatMessages from '#lib/chats/ChatMessages.svelte';
  import { formatUah } from '#lib/listings/catalog.ts';
  import { statusLabel } from '#lib/orders/api.ts';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  const loaded = $derived(
    data.loaded?.accountId === session.account?.id ? data.loaded?.value : null,
  );
  const result = $derived(loaded?.chat);
  const orders = $derived(loaded?.orders.ok ? loaded.orders.value : []);
  let creating = $state(false);
  // ADY-063: a link from an email or the app lands here signed out; return after sign-in.
  const signInHref = $derived(
    `/sign-in?next=${encodeURIComponent(page.url.pathname + page.url.search)}`,
  );

  $effect(() => {
    void data.loaded;
    creating = false;
  });

  // FR-031: only the listing owner records orders.
  const isOwner = $derived(result?.ok && result.value.listing?.owner_id === session.account?.id);

  const stateLabel = (status: string) =>
    ({ paused: 'Paused', expired: 'Expired', soft_deleted: 'Deleted' })[status] ?? null;
</script>

<svelte:head>
  <title>{result?.ok ? `Chat with ${result.value.counterpart.display_name}` : 'Chat'} — Adify</title
  >
</svelte:head>

<div class="container page-content" class:is-loading={!session.restored}>
  <a class="text-link chat-back" href="/chats"><Icon name="chevron" size={16} /> All chats</a>

  {#if !session.account && session.restored}
    <h1 class="visually-hidden">Chat</h1>
    <p class="field-hint">Sign in to open this chat.</p>
    <a class="button button-dark" href={signInHref}>Sign in <Icon name="arrow" /></a>
  {:else if !session.account || !result}
    <h1 class="visually-hidden">Chat</h1>
    <p class="field-hint" role="status">Loading the chat…</p>
  {:else if !result.ok}
    <h1 class="visually-hidden">Chat</h1>
    <p class="form-alert" role="alert">{result.message}</p>
  {:else}
    {@const chat = result.value}
    <div class="chat-workspace">
      <section class="register-card orders-panel" aria-labelledby="orders-title">
        <div class="chat-orders-heading">
          <h2 id="orders-title" class="account-title">Orders</h2>
          {#if isOwner && chat.listing?.status === 'active' && !creating}
            <button
              class="button button-dark button-small"
              type="button"
              onclick={() => (creating = true)}>Create order</button
            >
          {/if}
        </div>
        <div class="orders-body">
          {#if isOwner && chat.listing && chat.listing.status !== 'active'}
            <p class="field-hint">
              This listing is {chat.listing.status} and is not accepting new orders.
            </p>
          {/if}
          {#if creating}
            <CreateOrderForm
              chatId={chat.id}
              oncreated={(order) => goto(orderHref(order.id))}
              oncancel={() => (creating = false)}
            />
          {/if}
          {#if orders.length === 0}
            <p class="field-hint">
              {isOwner
                ? 'No orders yet. When you agree on the details, create an order here.'
                : 'No orders yet. The listing owner creates the order once you agree on the details.'}
            </p>
          {:else}
            <ul class="order-list">
              {#each orders as order (order.id)}
                <li>
                  <a class="chat-row" href={orderHref(order.id)}>
                    <span class="chat-row-text">
                      <strong>{formatUah(Number(order.price_uah))}</strong>
                      <span>{order.details}</span>
                    </span>
                    <span class="order-state">{statusLabel[order.status]}</span>
                  </a>
                </li>
              {/each}
            </ul>
          {/if}
        </div>
      </section>

      <section class="register-card conversation-panel" aria-labelledby="chat-title">
        <div class="chat-header">
          <span class="avatar avatar-large"
            >{chat.counterpart.display_name.slice(0, 2).toUpperCase()}</span
          >
          <div>
            <h1 id="chat-title">
              Chat with <a href={profileHref(chat.counterpart)}>{chat.counterpart.display_name}</a>
            </h1>
            <p class="field-hint">
              {roleName(chat.counterpart.role)} ·
              {#if chat.listing}
                <a class="text-link" href={`/listings/${chat.listing.id}`}>{chat.listing.title}</a>
                {#if stateLabel(chat.listing.status)}
                  <span class="listing-state" class:expired={chat.listing.status !== 'paused'}
                    >{stateLabel(chat.listing.status)}</span
                  >
                {/if}
              {:else}
                The listing was deleted
              {/if}
            </p>
          </div>
        </div>
        {#key chat.id}
          <ChatMessages {chat} />
        {/key}
      </section>
    </div>
    <p class="small-note">
      Keep written contact inside Adify. Email addresses are never shown to other users.
    </p>
  {/if}
</div>

<style>
  .chat-workspace {
    display: grid;
    grid-template-columns: minmax(17rem, 1fr) minmax(0, 2.25fr);
    gap: clamp(12px, 2vw, 24px);
    block-size: clamp(29rem, calc(100dvh - 10rem), 52rem);
  }

  .orders-panel,
  .conversation-panel {
    grid-template-rows: auto minmax(0, 1fr);
    gap: 0;
    min-width: 0;
    min-height: 0;
    max-width: none;
    padding: 0;
  }

  .chat-header,
  .chat-orders-heading {
    padding: 14px clamp(12px, 2vw, 22px);
    border-bottom: 1px solid var(--line);
  }

  .chat-header {
    align-items: flex-start;
  }

  .chat-header h1 {
    overflow-wrap: anywhere;
  }

  .chat-orders-heading {
    flex-wrap: wrap;
  }

  .orders-body {
    overflow: auto;
    overscroll-behavior: contain;
    padding: 14px clamp(12px, 2vw, 20px);
  }

  .orders-body > .field-hint {
    margin-top: 0;
  }

  .orders-body .chat-row {
    flex-wrap: wrap;
    gap: 8px;
    padding: 12px;
  }

  .orders-body .chat-row-text {
    flex-basis: 100%;
  }

  .orders-body :global(.order-form-row) {
    grid-template-columns: minmax(0, 1fr);
  }

  @media (max-width: 760px) {
    .chat-workspace {
      grid-template-columns: minmax(0, 1fr);
      block-size: auto;
    }

    .orders-panel {
      max-block-size: min(40dvh, 22rem);
    }

    .conversation-panel {
      block-size: clamp(26rem, 72dvh, 45rem);
    }

    .chat-header h1 {
      font-size: 20px;
    }
  }
</style>
