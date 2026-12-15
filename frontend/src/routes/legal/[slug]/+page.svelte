<script lang="ts">
  import { POLICY_STATUS, policies } from '#lib/legal/policies.ts';

  let { data } = $props();

  const policy = $derived(data.policy);
  const others = $derived(policies.filter((item) => item.slug !== policy.slug));
</script>

<svelte:head
  ><title>{policy.title} — Adify</title><meta
    name="description"
    content={policy.summary}
  /></svelte:head
>

<div class="container page-content">
  <a class="back-link" href="/legal">← All policies</a>
  <div class="page-intro">
    <span class="eyebrow">LEGAL</span>
    <h1>{policy.title}</h1>
    <p>{policy.summary}</p>
  </div>
  <p class="policy-notice" role="note">
    Draft for legal review ({POLICY_STATUS}). It describes how Adify is built to work and is not
    legal advice. Points marked “still to be confirmed” are open until legal counsel approves them.
  </p>
  <article class="policy-body">
    {#each policy.sections as section (section.heading)}
      <section>
        <h2>{section.heading}</h2>
        {#each section.paragraphs ?? [] as paragraph (paragraph)}
          <p>{paragraph}</p>
        {/each}
        {#if section.items}
          <ul>
            {#each section.items as item (item)}<li>{item}</li>{/each}
          </ul>
        {/if}
      </section>
    {/each}
  </article>
  <nav class="policy-others" aria-label="Other policies">
    <h2>Other policies</h2>
    <ul>
      {#each others as item (item.slug)}
        <li><a href="/legal/{item.slug}">{item.title}</a></li>
      {/each}
    </ul>
  </nav>
</div>
