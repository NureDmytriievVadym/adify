<script lang="ts">
  import { invalidate } from '$app/navigation';
  import { untrack } from 'svelte';
  import { chatHref } from '#lib/routing/record-paths.ts';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { roleName } from '#lib/chats/api.ts';
  import { unreadChats } from '#lib/chats/unread.svelte.ts';
  import UnreadBadge from '#lib/chats/UnreadBadge.svelte';
  import type { PageProps } from './$types';

  let { data }: PageProps = $props();
  const result = $derived(
    data.loaded?.accountId === session.account?.id ? data.loaded?.value : null,
  );
  const unreadByChat = $derived(unreadChats.summary?.by_chat);

  $effect(() => {
    const unreadIds = Object.keys(unreadByChat ?? {});
    const loaded = untrack(() => result);
    if (loaded?.ok && unreadIds.length) {
      const visibleIds = new Set(loaded.value.map((chat) => chat.id));
      if (unreadIds.some((id) => !visibleIds.has(id))) void invalidate('app:chats');
    }
  });
</script>

<svelte:head><title>Chats — Adify</title></svelte:head>

<div class="container page-content" class:is-loading={!session.restored}>
  <div class="page-intro">
    <span class="eyebrow">YOUR CHATS</span>
    <h1>Your <span>chats.</span></h1>
    <p>Conversations you started from a listing, and the ones others started on yours.</p>
  </div>

  {#if !session.account && session.restored}
    <p class="field-hint">Sign in to see your chats.</p>
    <a class="button button-dark" href="/sign-in">Sign in <Icon name="arrow" /></a>
  {:else if !session.account || !result}
    <p class="field-hint" role="status">Loading your chats…</p>
  {:else if !result.ok}
    <p class="form-alert" role="alert">{result.message}</p>
  {:else if result.value.length === 0}
    <p class="field-hint">No chats yet. Open a listing and choose Start chat.</p>
    <a class="button button-dark" href="/listings">Browse the marketplace <Icon name="arrow" /></a>
  {:else}
    <ul class="chat-list">
      {#each result.value as chat (chat.id)}
        {@const unread = unreadByChat?.[chat.id] ?? 0}
        <li>
          <a class="chat-row" href={chatHref(chat.id)}>
            <span class="avatar">{chat.counterpart.display_name.slice(0, 2).toUpperCase()}</span>
            <span class="chat-row-text">
              <strong>{chat.counterpart.display_name}</strong>
              <span
                >{roleName(chat.counterpart.role)} · {chat.listing?.title ??
                  'Deleted listing'}</span
              >
            </span>
            {#if unread > 0}
              <span class="visually-hidden">
                {unread} unread {unread === 1 ? 'message' : 'messages'}
              </span>
              <UnreadBadge count={unread} />
            {/if}
            <Icon name="chevron" size={18} />
          </a>
        </li>
      {/each}
    </ul>
  {/if}
</div>
