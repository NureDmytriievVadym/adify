<script lang="ts">
  import { profileHref } from '#lib/accounts/public.ts';
  import { page } from '$app/state';
  import { afterNavigate } from '$app/navigation';
  import { untrack } from 'svelte';
  import Brand from './Brand.svelte';
  import Icon from './Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import { fetchUnreadCount, messagesReadEvent } from '#lib/chats/messages.ts';
  import { unreadChats } from '#lib/chats/unread.svelte.ts';
  import UnreadBadge from '#lib/chats/UnreadBadge.svelte';

  let open = $state(false);
  const unreadCount = $derived(unreadChats.summary?.count ?? 0);
  afterNavigate(() => {
    open = false;
  });

  $effect(() => {
    unreadChats.summary = null;
    if (!session.account?.id) return;
    const controller = new AbortController();
    let pending = false;
    let requestId = 0;

    async function refresh(force = false) {
      if (controller.signal.aborted || document.hidden || (pending && !force)) return;
      const id = ++requestId;
      pending = true;
      const summary = await fetchUnreadCount(controller.signal);
      if (id !== requestId || controller.signal.aborted) return;
      pending = false;
      if (summary !== null) unreadChats.summary = summary;
    }

    const refreshNow = () => void refresh(true);
    untrack(refreshNow);
    const timer = setInterval(refresh, 5000);
    document.addEventListener('visibilitychange', refreshNow);
    window.addEventListener(messagesReadEvent, refreshNow);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshNow);
      window.removeEventListener(messagesReadEvent, refreshNow);
    };
  });

  const links = [
    { href: '/listings', label: 'Marketplace' },
    { href: '/how-it-works', label: 'How it works' },
    { href: '/orders', label: 'Orders preview' },
  ];
  // FR-109–FR-112, FR-113, FR-114, FR-121: the staff and administration pages.
  const adminLinks = [
    { href: '/staff', label: 'Staff panel' },
    { href: '/admin/staff', label: 'Staff accounts' },
    { href: '/admin/settings', label: 'Platform settings' },
    { href: '/admin/categories', label: 'Categories' },
    { href: '/admin/validation', label: 'Validation rules' },
  ];
</script>

<svelte:window
  onkeydown={(event) => {
    if (event.key === 'Escape') open = false;
  }}
/>

<header class="site-header">
  <div class="container header-inner">
    <Brand />
    <button
      class="menu-toggle"
      type="button"
      aria-expanded={open}
      aria-controls="main-navigation"
      aria-label={open ? 'Close navigation' : 'Open navigation'}
      onclick={() => {
        open = !open;
      }}><Icon name={open ? 'close' : 'menu'} /></button
    >
    <nav id="main-navigation" class:open aria-label="Main navigation">
      <div class="nav-links">
        {#each links as link (link.href)}
          <a
            href={link.href}
            aria-current={page.url.pathname.startsWith(link.href) ? 'page' : undefined}
            >{link.label}</a
          >
        {/each}
      </div>
      <div class="header-actions">
        {#if session.account?.role === 'administrator'}
          {#each adminLinks as link (link.href)}
            <a
              class="sign-in-link"
              href={link.href}
              aria-current={page.url.pathname.startsWith(link.href) ? 'page' : undefined}
              >{link.label}</a
            >
          {/each}
          <a
            class="sign-in-link"
            href="/notifications"
            aria-current={page.url.pathname.startsWith('/notifications') ? 'page' : undefined}
            >Notifications</a
          >
          <a class="button button-dark button-small" href="/account"
            >My account <Icon name="arrow" size={16} /></a
          >
        {:else if session.account}
          {#if session.account.role === 'moderator'}
            <a
              class="sign-in-link"
              href="/staff"
              aria-current={page.url.pathname.startsWith('/staff') ? 'page' : undefined}
              >Moderation panel</a
            >
          {:else}
            <a
              class="sign-in-link chats-link"
              href="/chats"
              aria-label={unreadCount
                ? `Chats, ${unreadCount} unread ${unreadCount === 1 ? 'message' : 'messages'}`
                : undefined}
            >
              Chats
              <UnreadBadge count={unreadCount} />
            </a>
            <a class="sign-in-link" href="/listings/mine">My listings</a>
            <a class="sign-in-link" href="/listings/new">New listing</a>
            <a class="sign-in-link" href={profileHref(session.account)}>Rating</a>
          {/if}
          <a
            class="sign-in-link"
            href="/notifications"
            aria-current={page.url.pathname.startsWith('/notifications') ? 'page' : undefined}
            >Notifications</a
          >
          <a class="button button-dark button-small" href="/account"
            >My account <Icon name="arrow" size={16} /></a
          >
        {:else}
          <a class="sign-in-link" href="/sign-in">Sign in</a>
          <a class="button button-dark button-small" href="/register"
            >Get started <Icon name="arrow" size={16} /></a
          >
        {/if}
      </div>
    </nav>
  </div>
</header>

<style>
  .chats-link {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
</style>
