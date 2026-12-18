<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import { POLICY_STATUS, policies } from '#lib/legal/policies.ts';
</script>

<svelte:head
  ><title>Policies — Adify</title><meta
    name="description"
    content="The terms of service, privacy policy and other rules that apply to customers and providers on Adify."
  /></svelte:head
>

<div class="container page-content">
  <div class="page-intro">
    <span class="eyebrow">LEGAL</span>
    <h1>Adify <span>policies.</span></h1>
    <p>The rules that apply to everyone who uses Adify, as customers or as providers.</p>
  </div>
  <p class="policy-notice" role="note">
    These policies are drafts ({POLICY_STATUS}). Adify’s product owner and legal counsel finalize
    them before launch, and nothing here is legal advice.
  </p>
  <ul class="policy-list" aria-label="Policies">
    {#each policies as policy (policy.slug)}
      <li>
        <a class="policy-card" href="/legal/{policy.slug}">
          <strong>{policy.title}</strong>
          <span>{policy.summary}</span>
          <span class="policy-card-more">Read <Icon name="arrow" size={14} /></span>
        </a>
      </li>
    {/each}
  </ul>
</div>
