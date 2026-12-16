<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { io } from 'socket.io-client';
  import { PUBLIC_API_BASE_URL } from '$app/env/public';
  import { session } from '#lib/accounts/session.svelte.ts';
  import ReportButton from '#lib/reports/ReportButton.svelte';
  import type { Chat } from './api.ts';
  import ChatAttachment from './ChatAttachment.svelte';
  import ChatComposer from './ChatComposer.svelte';
  import {
    fetchAttachment,
    fetchMessages,
    markMessagesRead,
    messagesReadEvent,
    sendMessage,
  } from './messages.ts';

  let { chat }: { chat: Chat } = $props();
  let sending = false;
  let sendVersion = 0;
  let messages = $derived(chat.messages ?? []);
  let history = $state<HTMLDivElement>();
  let historyContent: HTMLDivElement;
  let followingLatest = true;
  let reloadMessages = $state<() => Promise<void>>();
  let markVisibleMessages = () => {};
  const messageTime = new Intl.DateTimeFormat('en', { hour: 'numeric', minute: '2-digit' });

  function scrollToLatest() {
    if (history) history.scrollTop = history.scrollHeight;
  }

  function trackScroll() {
    if (!history) return;
    followingLatest = history.scrollHeight - history.clientHeight - history.scrollTop < 80;
    if (followingLatest) markVisibleMessages();
  }

  async function submit(text: string, files: File[]) {
    sending = true;
    sendVersion++;
    const result = await sendMessage(chat.id, text, files);
    sending = false;
    if (!result.ok) return result.message;
    messages = [...messages, result.value];
    await tick();
    scrollToLatest();
    return null;
  }

  $effect(() => {
    const token = session.accessToken;
    const reload = reloadMessages;
    if (!token || !reload) return;
    const socket = io(PUBLIC_API_BASE_URL, {
      transports: ['websocket'],
      auth: { token, chat_id: chat.id },
    });
    socket.on('connect', reload);
    socket.on('chat_changed', reload);
    return () => {
      socket.removeAllListeners();
      socket.disconnect();
    };
  });

  onMount(() => {
    const resize = new ResizeObserver(() => {
      if (followingLatest) scrollToLatest();
    });
    if (history) resize.observe(history);
    resize.observe(historyContent);

    const controller = new AbortController();
    let marking = false;
    markVisibleMessages = async () => {
      const { signal } = controller;
      if (marking) return;
      marking = true;
      let marked = false;
      try {
        while (followingLatest && !document.hidden && !signal.aborted) {
          const ids = messages
            .filter((message) => message.unread)
            .slice(0, 200)
            .map((message) => message.id);
          if (!ids.length || !(await markMessagesRead(chat.id, ids, signal)) || signal.aborted)
            break;
          const readIds = new Set(ids);
          messages = messages.map((message) =>
            readIds.has(message.id) ? { ...message, unread: false } : message,
          );
          marked = true;
        }
      } finally {
        marking = false;
        if (marked && !signal.aborted) window.dispatchEvent(new Event(messagesReadEvent));
      }
    };
    scrollToLatest();
    markVisibleMessages();

    let polling = false;
    async function poll() {
      if (document.hidden || polling || sending) return;
      polling = true;
      const version = sendVersion;
      const latest = await fetchMessages(chat.id, controller.signal);
      polling = false;
      if (!latest || controller.signal.aborted || version !== sendVersion) return;
      if (
        latest.length !== messages.length ||
        latest.some((item, i) => item.id !== messages[i].id)
      ) {
        messages = latest;
        await tick();
      }
      markVisibleMessages();
    }
    reloadMessages = poll;
    const timer = setInterval(poll, 4000);
    document.addEventListener('visibilitychange', poll);
    return () => {
      resize.disconnect();
      controller.abort();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', poll);
    };
  });
</script>

<div class="conversation">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex (Keyboard users need to scroll the message history.) -->
  <div
    class="message-history"
    bind:this={history}
    role="log"
    aria-label="Messages"
    tabindex="0"
    onscroll={trackScroll}
  >
    <div class="history-content" bind:this={historyContent}>
      {#if messages.length === 0}
        <p class="field-hint empty-history">No messages yet.</p>
      {:else}
        <ul class="messages">
          {#each messages as message (message.id)}
            {@const isOwn = message.author_id === session.account?.id}
            <li class:own-message={isOwn}>
              <div class="message-bubble">
                <div class="message-content">
                  <span class="visually-hidden"
                    >{isOwn ? 'You' : chat.counterpart.display_name}:</span
                  >
                  {#if message.text}<p>{message.text}</p>{/if}
                  {#each message.attachments ?? [] as attachment (attachment.id)}
                    <ChatAttachment
                      {attachment}
                      fetchFile={(id, signal) => fetchAttachment(chat.id, id, signal)}
                    />
                  {/each}
                </div>
                {#if !isOwn}
                  <ReportButton targetType="message" targetId={message.id} />
                {/if}
              </div>
              <time datetime={message.created_at}
                >{messageTime.format(new Date(message.created_at))}</time
              >
            </li>
          {/each}
        </ul>
      {/if}
    </div>
  </div>
  <ChatComposer onsend={submit} />
</div>

<style>
  .conversation {
    display: grid;
    grid-template-rows: minmax(0, 1fr) auto;
    min-height: 0;
    min-width: 0;
  }

  .message-history {
    min-height: 0;
    overflow: auto;
    overscroll-behavior: contain;
    background: var(--paper);
  }

  .message-history:focus-visible {
    outline-offset: -3px;
  }

  .history-content {
    display: grid;
    min-height: 100%;
  }

  .empty-history {
    display: grid;
    place-items: center;
    min-height: 100%;
    margin: 0;
  }

  .messages {
    display: grid;
    align-content: start;
    gap: 12px;
    margin: 0;
    padding: 16px clamp(12px, 2vw, 22px);
    list-style: none;
  }

  .messages li {
    display: grid;
    gap: 3px;
    justify-self: start;
    min-width: 0;
    max-width: min(88%, 39rem);
  }

  .messages .own-message {
    justify-self: end;
    justify-items: end;
  }

  .message-bubble {
    display: flex;
    align-items: flex-start;
    min-width: 0;
    max-width: 100%;
    padding: 2px 4px 2px 12px;
    border: 1px solid var(--line);
    border-radius: 3px 9px 9px;
    background: var(--surface);
  }

  .own-message .message-bubble {
    padding-inline-end: 12px;
    border-color: #ffcec4;
    border-radius: 9px 3px 9px 9px;
    background: #fff1ed;
  }

  .message-content {
    display: grid;
    gap: 5px;
    min-width: 0;
    padding-block: 8px;
  }

  .message-content p {
    margin: 0;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }

  .messages time {
    color: var(--muted);
    font-size: 11px;
  }
</style>
