<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import {
    fetchPlatformSettings,
    fetchSettingChanges,
    formatSetting,
    plainNumber,
    sameValue,
    savePlatformSettings,
    validateSetting,
    type LoadResult,
    type PlatformSetting,
    type SettingChange,
    type SettingErrors,
  } from '#lib/platform/settings.ts';

  // FR-113, FR-116: administrators change business rules without a deployment.

  let loaded = $state<LoadResult<PlatformSetting[]> | null>(null);
  let settings = $state<PlatformSetting[]>([]);
  let inputs = $state<Record<string, string>>({});
  let errors = $state<SettingErrors>({});
  let message = $state('');
  // What the last save did: nothing to save, or the saved changes as old → new lines.
  let notice = $state<{ saved: string[] } | null>(null);
  let saving = $state(false);
  let history = $state<LoadResult<SettingChange[]> | null>(null);
  let form = $state<HTMLFormElement>();
  let noticeBox = $state<HTMLElement>();

  // A derived only changes when the id does, so a token refresh does not reload the form.
  const accountId = $derived(session.account?.id);
  const isAdministrator = $derived(session.account?.role === 'administrator');

  $effect(() => {
    if (!accountId || !isAdministrator) return;
    loaded = null;
    fetchPlatformSettings().then((result) => {
      loaded = result;
      if (result.ok) start(result.value);
    });
    loadHistory();
  });

  function start(source: PlatformSetting[]) {
    settings = source;
    inputs = Object.fromEntries(source.map((setting) => [setting.key, plainNumber(setting.value)]));
    errors = {};
  }

  function loadHistory() {
    fetchSettingChanges().then((result) => (history = result));
  }

  const groups = $derived(
    settings.reduce<{ name: string; settings: PlatformSetting[] }[]>((list, setting) => {
      const group = list.find((item) => item.name === setting.group);
      if (group) group.settings.push(setting);
      else list.push({ name: setting.group, settings: [setting] });
      return list;
    }, []),
  );

  const allowed = (setting: PlatformSetting) =>
    setting.unit === '%'
      ? `${plainNumber(setting.minimum)}–${plainNumber(setting.maximum)}%`
      : `${plainNumber(setting.minimum)}–${formatSetting(setting.maximum, setting.unit)}`;

  const changedAt = (iso: string) =>
    new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' }).format(
      new Date(iso),
    );

  async function focusFirstError() {
    await tick();
    const key = settings.find((setting) => errors[setting.key])?.key;
    const target = key
      ? form?.querySelector<HTMLElement>(`[name="${key}"]`)
      : form?.querySelector<HTMLElement>('.form-alert');
    target?.focus();
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    message = '';
    notice = null;
    errors = {};
    const changes: Record<string, string> = {};
    for (const setting of settings) {
      const raw = inputs[setting.key] ?? '';
      const problem = validateSetting(setting, raw);
      if (problem) errors[setting.key] = problem;
      else if (!sameValue(setting, raw)) changes[setting.key] = raw.trim().replace(',', '.');
    }
    if (Object.keys(errors).length > 0) return focusFirstError();
    if (Object.keys(changes).length === 0) {
      notice = { saved: [] };
      await tick();
      return noticeBox?.focus();
    }

    saving = true;
    const before = settings;
    const result = await savePlatformSettings(changes);
    saving = false;
    if (!result.ok) {
      errors = result.fieldErrors;
      message = result.message ?? '';
      return focusFirstError();
    }
    notice = {
      saved: before
        .filter((setting) => setting.key in changes)
        .map((setting) => {
          const saved = result.settings.find((item) => item.key === setting.key);
          return `${setting.label}: ${formatSetting(setting.value, setting.unit)} → ${formatSetting(saved?.value ?? setting.value, setting.unit)}`;
        }),
    };
    start(result.settings);
    loadHistory();
    await tick();
    noticeBox?.focus();
  }
</script>

<svelte:head><title>Platform settings — Adify</title></svelte:head>

<div class="container page-content register-page settings-page">
  <div class="page-intro">
    <span class="eyebrow">ADMINISTRATION</span>
    <h1>Platform<br /><span>settings.</span></h1>
    <p>
      Business rules for every order and listing. Changes apply without a deployment, and each one
      is kept in the change history below.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in as an administrator to manage the platform settings.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isAdministrator}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Administrators only</h2>
      <p class="field-hint">Only an administrator can see or change the platform settings.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !loaded}
    <p class="field-hint" role="status">Loading the settings…</p>
  {:else if !loaded.ok}
    <section class="register-card" role="alert">
      <h2 class="account-title">
        {loaded.reason === 'forbidden' ? 'Administrators only' : 'Something went wrong'}
      </h2>
      <p class="field-hint">{loaded.message}</p>
    </section>
  {:else}
    <form
      class="register-card settings-form"
      novalidate
      bind:this={form}
      onsubmit={submit}
      aria-label="Platform settings"
    >
      {#if notice}
        <div class="settings-notice" role="status" tabindex="-1" bind:this={noticeBox}>
          {#if notice.saved.length === 0}
            <p>Nothing to save: every value is unchanged.</p>
          {:else}
            <p>Saved. These values apply from now on.</p>
            <ul>
              {#each notice.saved as line (line)}<li>{line}</li>{/each}
            </ul>
          {/if}
        </div>
      {/if}
      {#if message}
        <p class="form-alert" role="alert" tabindex="-1">{message}</p>
      {/if}

      {#each groups as group (group.name)}
        <fieldset class="settings-group">
          <legend>{group.name}</legend>
          {#each group.settings as setting (setting.key)}
            <div class="form-field">
              <label for={setting.key}
                >{setting.label}<span class="visually-hidden"> ({setting.unit})</span></label
              >
              <div class="setting-input">
                <input
                  id={setting.key}
                  name={setting.key}
                  inputmode={setting.decimal_places ? 'decimal' : 'numeric'}
                  autocomplete="off"
                  bind:value={inputs[setting.key]}
                  aria-invalid={errors[setting.key] ? 'true' : undefined}
                  aria-describedby={[
                    `${setting.key}-hint`,
                    errors[setting.key] && `${setting.key}-error`,
                  ]
                    .filter(Boolean)
                    .join(' ')}
                />
                <span class="setting-unit" aria-hidden="true">{setting.unit}</span>
              </div>
              <p class="field-hint" id={`${setting.key}-hint`}>
                {setting.description}
                Allowed: {allowed(setting)}.{setting.limit_note ? ` ${setting.limit_note}` : ''}
                Default: {formatSetting(setting.default, setting.unit)}.
              </p>
              {#if errors[setting.key]}
                <p class="field-error" id={`${setting.key}-error`}>{errors[setting.key]}</p>
              {/if}
            </div>
          {/each}
        </fieldset>
      {/each}

      <div class="edit-actions">
        <button class="button button-dark" type="submit" disabled={saving}>
          {saving ? 'Saving…' : 'Save changes'}
          <Icon name="arrow" />
        </button>
      </div>
    </form>

    <section class="register-card settings-history" aria-labelledby="history-title">
      <h2 id="history-title" class="account-title">Change history</h2>
      {#if !history}
        <p class="field-hint" role="status">Loading the history…</p>
      {:else if !history.ok}
        <p class="form-alert" role="alert">{history.message}</p>
      {:else if history.value.length === 0}
        <p class="field-hint">No changes yet. Every setting still has its default.</p>
      {:else}
        <div class="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Setting</th>
                <th scope="col">Change</th>
                <th scope="col">Administrator</th>
              </tr>
            </thead>
            <tbody>
              {#each history.value as change (change.id)}
                <tr>
                  <td>{changedAt(change.changed_at)}</td>
                  <td>{change.label}</td>
                  <td>
                    {formatSetting(change.old_value, change.unit)} → {formatSetting(
                      change.new_value,
                      change.unit,
                    )}
                  </td>
                  <td>{change.changed_by.display_name}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
    </section>
  {/if}
</div>
