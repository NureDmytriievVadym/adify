<script lang="ts">
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';

  // FR-110, FR-117: the web-only staff panel. Moderators see the moderation area;
  // administrators also get the administration pages.

  const isStaff = $derived(
    session.account?.role === 'moderator' || session.account?.role === 'administrator',
  );
  const isAdministrator = $derived(session.account?.role === 'administrator');

  const adminPages = [
    {
      href: '/admin/staff',
      title: 'Staff accounts',
      text: 'Create and deactivate moderators and administrators. Protect the last active administrator.',
    },
    {
      href: '/admin/settings',
      title: 'Platform settings',
      text: 'Commission, order timeouts, suspension length, and attachment limits.',
    },
    {
      href: '/admin/categories',
      title: 'Categories and presets',
      text: 'Add or retire ad categories and edit their placement specifications.',
    },
    {
      href: '/admin/validation',
      title: 'Validation rules',
      text: 'Maintain the prohibited words and characters used by listing and creative checks.',
    },
    {
      href: '/admin/audit',
      title: 'Audit log',
      text: 'Every moderation decision, setting change, and staff action, kept for administrators.',
    },
    {
      href: '/admin/chargebacks',
      title: 'Chargebacks',
      text: 'Record monobank chargebacks to freeze an order’s funds, and resolve them to release the payout.',
    },
  ];

  const moderation: { title: string; text: string; href?: string }[] = [
    {
      title: 'Reports',
      text: 'Review reported listings, reviews, messages, and accounts, and update each report status.',
    },
    {
      title: 'Content actions',
      text: 'Remove listings and reviews that break the platform rules.',
    },
    {
      title: 'Account actions',
      text: 'Warn or suspend an account, or ban it permanently.',
      href: '/staff/accounts',
    },
    {
      title: 'Disputes',
      text: 'Review order evidence and record a written decision for a disputed order.',
      href: '/staff/disputes',
    },
  ];
</script>

<svelte:head><title>Staff panel — Adify</title></svelte:head>

<div class="container page-content register-page staff-panel-page">
  <div class="page-intro">
    <span class="eyebrow">STAFF</span>
    {#if session.account}
      <h1>Welcome,<br /><span>{session.account.display_name}.</span></h1>
      <p>
        You are signed in as {session.account.role}. Moderator and administrator tools are web-only;
        the Android application does not expose them.
      </p>
    {:else}
      <h1>Staff<br /><span>panel.</span></h1>
      <p>Moderator and administrator tools for Adify staff.</p>
    {/if}
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in with a staff account to open the staff panel.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isStaff}
    <section class="register-card" role="alert" aria-labelledby="staff-only-title">
      <h2 id="staff-only-title" class="account-title">Staff only</h2>
      <p class="field-hint">
        This panel is for moderators and administrators. Customer and provider accounts use the
        marketplace and their orders.
      </p>
      <a class="button button-outline register-submit" href="/listings">Go to the marketplace</a>
    </section>
  {:else}
    <section class="register-card staff-panel-card" aria-labelledby="moderation-title">
      <h2 id="moderation-title" class="account-title">Moderation panel</h2>
      <p class="field-hint">
        All moderators have equal permissions (FR-103). Administrators have the same moderation
        permissions plus the administration pages.
      </p>
      <ul class="staff-access">
        {#each moderation as item (item.title)}
          <li>
            <h3>
              {#if item.href}<a class="text-link" href={item.href}>{item.title}</a
                >{:else}{item.title}{/if}
            </h3>
            <p>{item.text}</p>
          </li>
        {/each}
      </ul>
    </section>

    {#if isAdministrator}
      <section aria-labelledby="administration-title">
        <h2 id="administration-title" class="account-title staff-section-title">Administration</h2>
        <ul class="staff-admin-links">
          {#each adminPages as page (page.href)}
            <li>
              <a class="register-card staff-admin-card" href={page.href}>
                <h3>{page.title}</h3>
                <p>{page.text}</p>
                <span class="text-link">Open <Icon name="arrow" size={16} /></span>
              </a>
            </li>
          {/each}
        </ul>
      </section>
    {:else}
      <section class="register-card" aria-labelledby="moderator-account-title">
        <h2 id="moderator-account-title" class="account-title">Your staff account</h2>
        <p class="field-hint">
          A moderator account is created and deactivated by an administrator in Staff accounts. If
          you need a new password, ask an administrator to send you a reset link.
        </p>
        <a class="button button-outline register-submit" href="/account">My account</a>
      </section>
    {/if}
  {/if}
</div>
