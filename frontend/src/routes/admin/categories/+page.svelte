<script lang="ts">
  import { tick } from 'svelte';
  import Icon from '#lib/components/Icon.svelte';
  import ConfirmDialog, { type Confirmation } from '#lib/components/ConfirmDialog.svelte';
  import { session } from '#lib/accounts/session.svelte.ts';
  import {
    CREATIVE_FORMATS,
    presetIsEmpty,
    presetLines,
    setCategories,
  } from '#lib/catalog/categories.svelte.ts';
  import {
    createCategory,
    deleteCategory,
    draftOf,
    fetchAdminCategories,
    presetFromDraft,
    samePreset,
    updateCategory,
    type AdminCategory,
    type CategoryChanges,
    type PresetDraft,
  } from '#lib/catalog/admin.ts';
  import { isAdministratorRole, type LoadResult } from '#lib/catalog/request.ts';

  // FR-014, FR-114–FR-116: administrators rename, deactivate, delete, and add the ad
  // categories, and set the placement preset each one gives new listings.

  type Notice = { slug: string; kind: 'saved' | 'error'; text: string };

  let loaded = $state<LoadResult<AdminCategory[]> | null>(null);
  let items = $state<AdminCategory[]>([]);
  let editing = $state<string | null>(null);
  let name = $state('');
  let draft = $state<PresetDraft>({
    formats: [],
    dimensions: '',
    maxFileSizeKb: '',
    maxDurationSeconds: '',
  });
  let errors = $state<Record<string, string>>({});
  let editMessage = $state('');
  let saving = $state(false);
  let busy = $state<string | null>(null);
  // What the last action on a category did, shown on its card.
  let notice = $state<Notice | null>(null);
  // Shown above the list once a deleted category's card is gone.
  let pageNotice = $state('');
  let confirmation = $state<Confirmation | null>(null);

  let newName = $state('');
  let newSlug = $state('');
  let addErrors = $state<Record<string, string>>({});
  let addMessage = $state('');
  let adding = $state(false);

  let editor = $state<HTMLFormElement>();
  let addForm = $state<HTMLFormElement>();
  let list = $state<HTMLElement>();

  // A derived only changes when the id does, so a token refresh does not reload the page.
  const accountId = $derived(session.account?.id);
  const isAdministrator = $derived(isAdministratorRole(session.account?.role));

  $effect(() => {
    if (!accountId || !isAdministrator) return;
    loaded = null;
    fetchAdminCategories().then((result) => {
      loaded = result;
      if (result.ok) show(result.value);
    });
  });

  function show(next: AdminCategory[]) {
    items = next;
    // The header, forms, and filters on this tab see the change at once.
    setCategories(next);
  }

  const replace = (updated: AdminCategory) =>
    show(items.map((item) => (item.slug === updated.slug ? updated : item)));

  const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? '' : 's'}`;

  function usage(category: AdminCategory): string {
    if (!category.listings) return 'Not used by any listing';
    const others = category.listings - category.active_listings;
    return `${plural(category.active_listings, 'active listing')}${
      others ? ` and ${others} paused, expired, or deleted` : ''
    }`;
  }

  async function focusNotice(slug: string) {
    await tick();
    list?.querySelector<HTMLElement>(`[data-notice="${slug}"]`)?.focus();
  }

  async function openEditor(category: AdminCategory) {
    editing = category.slug;
    name = category.name;
    draft = draftOf(category.preset);
    errors = {};
    editMessage = '';
    notice = null;
    pageNotice = '';
    await tick();
    editor?.querySelector<HTMLElement>('[name="name"]')?.focus();
  }

  async function closeEditor(slug: string) {
    editing = null;
    await tick();
    list?.querySelector<HTMLElement>(`[data-edit="${slug}"]`)?.focus();
  }

  async function focusFirstError() {
    await tick();
    const order = ['name', 'formats', 'dimensions', 'max_file_size_kb', 'max_duration_seconds'];
    const field = order.find((key) => errors[key] || errors[`preset.${key}`]);
    const target = field
      ? editor?.querySelector<HTMLElement>(`[name="${field}"]`)
      : editor?.querySelector<HTMLElement>('.form-alert');
    target?.focus();
  }

  const fieldError = (key: string) =>
    errors[key] ??
    errors[`preset.${key}`] ??
    Object.entries(errors).find(([path]) => path.startsWith(`preset.${key}.`))?.[1];

  function savedText(before: AdminCategory, after: AdminCategory, changes: CategoryChanges) {
    const lines: string[] = [];
    if (changes.name) lines.push(`Renamed from ${before.name} to ${after.name}.`);
    if (changes.preset)
      lines.push(
        'The new preset applies to listings published from now on; existing listings and orders keep theirs.',
      );
    return `Saved. ${lines.join(' ')}`;
  }

  async function save(event: SubmitEvent, category: AdminCategory) {
    event.preventDefault();
    errors = {};
    editMessage = '';
    const changes: CategoryChanges = {};
    const trimmed = name.trim();
    if (trimmed.length < 2 || trimmed.length > 60) errors.name = 'Use 2 to 60 characters.';
    else if (trimmed !== category.name) changes.name = trimmed;
    const preset = presetFromDraft(draft);
    if (!preset.ok) Object.assign(errors, preset.errors);
    else if (!samePreset(preset.preset, category.preset)) changes.preset = preset.preset;
    if (Object.keys(errors).length) return focusFirstError();
    if (!changes.name && !changes.preset) {
      notice = {
        slug: category.slug,
        kind: 'saved',
        text: 'Nothing to save: the name and preset are unchanged.',
      };
      editing = null;
      return focusNotice(category.slug);
    }

    saving = true;
    const result = await updateCategory(category.slug, changes);
    saving = false;
    if (!result.ok) {
      errors = result.fieldErrors;
      editMessage = result.message ?? '';
      return focusFirstError();
    }
    replace(result.value);
    editing = null;
    notice = {
      slug: category.slug,
      kind: 'saved',
      text: savedText(category, result.value, changes),
    };
    focusNotice(category.slug);
  }

  async function setActive(category: AdminCategory, active: boolean) {
    busy = category.slug;
    notice = null;
    pageNotice = '';
    const result = await updateCategory(category.slug, { active });
    busy = null;
    if (!result.ok) {
      notice = {
        slug: category.slug,
        kind: 'error',
        text: result.message ?? Object.values(result.fieldErrors)[0] ?? 'Try again.',
      };
      return focusNotice(category.slug);
    }
    replace(result.value);
    notice = {
      slug: category.slug,
      kind: 'saved',
      text: active
        ? `${category.name} is offered for new listings again.`
        : `${category.name} is deactivated. New listings cannot choose it; listings that use it keep it.`,
    };
    focusNotice(category.slug);
  }

  function askDelete(category: AdminCategory) {
    notice = null;
    pageNotice = '';
    if (category.listings) {
      // FR-114: a category in use is retired by deactivating it, never deleted.
      notice = {
        slug: category.slug,
        kind: 'error',
        text: `${category.name} is used by ${
          category.active_listings
            ? plural(category.active_listings, 'active listing')
            : plural(category.listings, 'listing')
        }, so it cannot be deleted. ${
          category.active
            ? 'Deactivate it instead: listings that use it keep it, and new listings cannot choose it.'
            : 'It is already inactive, so new listings cannot choose it.'
        }`,
      };
      focusNotice(category.slug);
      return;
    }
    confirmation = {
      title: `Delete ${category.name}?`,
      message:
        'No listing uses this category. It is removed from every list, which cannot be undone.',
      confirmLabel: 'Delete category',
      danger: true,
      run: () => remove(category),
    };
  }

  async function remove(category: AdminCategory) {
    busy = category.slug;
    const result = await deleteCategory(category.slug);
    busy = null;
    if (!result.ok) {
      notice = { slug: category.slug, kind: 'error', text: result.message ?? 'Try again.' };
      // The counts may be out of date: someone published a listing meanwhile.
      fetchAdminCategories().then((fresh) => fresh.ok && show(fresh.value));
      return focusNotice(category.slug);
    }
    show(items.filter((item) => item.slug !== category.slug));
    pageNotice = `${category.name} is deleted.`;
    await tick();
    document.querySelector<HTMLElement>('.category-admin-page-notice')?.focus();
  }

  async function add(event: SubmitEvent) {
    event.preventDefault();
    addErrors = {};
    addMessage = '';
    const trimmed = newName.trim();
    if (trimmed.length < 2 || trimmed.length > 60) addErrors.name = 'Use 2 to 60 characters.';
    const slug = newSlug.trim();
    if (slug && !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug))
      addErrors.slug = 'Use lowercase Latin letters and digits, joined by single hyphens.';
    if (Object.keys(addErrors).length) {
      await tick();
      addForm
        ?.querySelector<HTMLElement>(`[name="new-${addErrors.name ? 'name' : 'slug'}"]`)
        ?.focus();
      return;
    }
    adding = true;
    const result = await createCategory(slug ? { name: trimmed, slug } : { name: trimmed });
    adding = false;
    if (!result.ok) {
      addErrors = result.fieldErrors;
      addMessage = result.message ?? '';
      await tick();
      const field = addErrors.name ? 'new-name' : addErrors.slug ? 'new-slug' : null;
      (field
        ? addForm?.querySelector<HTMLElement>(`[name="${field}"]`)
        : addForm?.querySelector<HTMLElement>('.form-alert')
      )?.focus();
      return;
    }
    show([...items, result.value]);
    newName = '';
    newSlug = '';
    notice = {
      slug: result.value.slug,
      kind: 'saved',
      text: `${result.value.name} is added and offered for new listings. Set its placement preset with Edit.`,
    };
    focusNotice(result.value.slug);
  }
</script>

<svelte:head><title>Ad categories — Adify</title></svelte:head>

<div class="container page-content register-page category-admin-page">
  <div class="page-intro">
    <span class="eyebrow">ADMINISTRATION</span>
    <h1>Ad<br /><span>categories.</span></h1>
    <p>
      Rename, deactivate, or add the categories listings use, and set the placement preset each one
      gives new listings. Every change is recorded in the audit log.
    </p>
  </div>

  {#if !session.account && session.restored}
    <section class="register-card">
      <p class="field-hint">Sign in as an administrator to manage the ad categories.</p>
      <a class="button button-dark register-submit" href="/sign-in">Sign in <Icon name="arrow" /></a
      >
    </section>
  {:else if !session.account}
    <p class="field-hint" role="status">Loading…</p>
  {:else if !isAdministrator}
    <section class="register-card" role="alert" aria-labelledby="forbidden-title">
      <h2 id="forbidden-title" class="account-title">Administrators only</h2>
      <p class="field-hint">Only an administrator can manage the ad categories.</p>
      <a class="button button-outline register-submit" href="/account">Go to my account</a>
    </section>
  {:else if !loaded}
    <p class="field-hint" role="status">Loading the categories…</p>
  {:else if !loaded.ok}
    <section class="register-card" role="alert">
      <h2 class="account-title">
        {loaded.reason === 'forbidden' ? 'Administrators only' : 'Something went wrong'}
      </h2>
      <p class="field-hint">{loaded.message}</p>
    </section>
  {:else}
    {#if pageNotice}
      <p class="category-admin-notice category-admin-page-notice" role="status" tabindex="-1">
        {pageNotice}
      </p>
    {/if}
    <ul class="category-admin-list" bind:this={list}>
      {#each items as category (category.slug)}
        <li class="register-card category-admin-card">
          <div class="category-admin-head">
            <h2 id={`category-${category.slug}`} class="account-title">{category.name}</h2>
            <span class="category-admin-state" class:inactive={!category.active}
              >{category.active ? 'Active' : 'Inactive'}</span
            >
          </div>
          <p class="field-hint">
            Slug <code>{category.slug}</code> · {usage(category)}
          </p>

          {#if editing === category.slug}
            <form
              class="category-admin-editor"
              novalidate
              bind:this={editor}
              onsubmit={(event) => save(event, category)}
              aria-label={`Edit ${category.name}`}
            >
              {#if editMessage}
                <p class="form-alert" role="alert" tabindex="-1">{editMessage}</p>
              {/if}
              <div class="form-field">
                <label for="category-name">Name</label>
                <input
                  id="category-name"
                  name="name"
                  maxlength="60"
                  autocomplete="off"
                  bind:value={name}
                  aria-invalid={fieldError('name') ? 'true' : undefined}
                  aria-describedby={[
                    'category-name-hint',
                    fieldError('name') && 'category-name-error',
                  ]
                    .filter(Boolean)
                    .join(' ')}
                />
                <p class="field-hint" id="category-name-hint">
                  The new name shows everywhere at once. Listings keep the slug.
                </p>
                {#if fieldError('name')}
                  <p class="field-error" id="category-name-error">{fieldError('name')}</p>
                {/if}
              </div>

              <fieldset class="category-admin-preset">
                <legend>Placement preset</legend>
                <p class="field-hint">
                  Applies to listings published from now on. Existing listings and orders keep the
                  preset they were created with. Leave a limit empty for none.
                </p>
                <fieldset
                  class="category-admin-formats"
                  name="formats"
                  tabindex="-1"
                  aria-describedby={fieldError('formats') ? 'preset-formats-error' : undefined}
                >
                  <legend>Formats</legend>
                  {#each CREATIVE_FORMATS as format (format)}
                    <label
                      ><input type="checkbox" value={format} bind:group={draft.formats} />
                      {format}</label
                    >
                  {/each}
                </fieldset>
                {#if fieldError('formats')}
                  <p class="field-error" id="preset-formats-error">{fieldError('formats')}</p>
                {/if}
                <div class="form-field">
                  <label for="preset-dimensions">Sizes in pixels</label>
                  <input
                    id="preset-dimensions"
                    name="dimensions"
                    autocomplete="off"
                    placeholder="728x90, 300x250"
                    bind:value={draft.dimensions}
                    aria-invalid={fieldError('dimensions') ? 'true' : undefined}
                    aria-describedby={[
                      'preset-dimensions-hint',
                      fieldError('dimensions') && 'preset-dimensions-error',
                    ]
                      .filter(Boolean)
                      .join(' ')}
                  />
                  <p class="field-hint" id="preset-dimensions-hint">
                    Width x height, separated by commas.
                  </p>
                  {#if fieldError('dimensions')}
                    <p class="field-error" id="preset-dimensions-error">
                      {fieldError('dimensions')}
                    </p>
                  {/if}
                </div>
                <div class="category-admin-limits">
                  <div class="form-field">
                    <label for="preset-size">Maximum file size (KB)</label>
                    <input
                      id="preset-size"
                      name="max_file_size_kb"
                      inputmode="numeric"
                      autocomplete="off"
                      bind:value={draft.maxFileSizeKb}
                      aria-invalid={fieldError('max_file_size_kb') ? 'true' : undefined}
                      aria-describedby={fieldError('max_file_size_kb')
                        ? 'preset-size-error'
                        : undefined}
                    />
                    {#if fieldError('max_file_size_kb')}
                      <p class="field-error" id="preset-size-error">
                        {fieldError('max_file_size_kb')}
                      </p>
                    {/if}
                  </div>
                  <div class="form-field">
                    <label for="preset-duration">Maximum duration (seconds)</label>
                    <input
                      id="preset-duration"
                      name="max_duration_seconds"
                      inputmode="numeric"
                      autocomplete="off"
                      bind:value={draft.maxDurationSeconds}
                      aria-invalid={fieldError('max_duration_seconds') ? 'true' : undefined}
                      aria-describedby={fieldError('max_duration_seconds')
                        ? 'preset-duration-error'
                        : undefined}
                    />
                    {#if fieldError('max_duration_seconds')}
                      <p class="field-error" id="preset-duration-error">
                        {fieldError('max_duration_seconds')}
                      </p>
                    {/if}
                  </div>
                </div>
              </fieldset>

              <div class="edit-actions">
                <button class="button button-dark" type="submit" disabled={saving}>
                  {saving ? 'Saving…' : 'Save changes'}
                  <Icon name="arrow" />
                </button>
                <button
                  class="button button-outline"
                  type="button"
                  onclick={() => closeEditor(category.slug)}>Cancel</button
                >
              </div>
            </form>
          {:else}
            {#if presetIsEmpty(category.preset)}
              <p class="field-hint">No placement preset: creatives have no fixed limits.</p>
            {:else}
              <dl class="specification-list" aria-label={`${category.name} placement preset`}>
                {#each presetLines(category.preset) as line (line.label)}<div>
                    <dt>{line.label}</dt>
                    <dd>{line.value}</dd>
                  </div>{/each}
              </dl>
            {/if}
            <div class="category-admin-actions">
              <button
                class="button button-outline button-small"
                type="button"
                data-edit={category.slug}
                disabled={busy === category.slug}
                onclick={() => openEditor(category)}
                >Edit<span class="visually-hidden"> {category.name}</span></button
              >
              <button
                class="button button-outline button-small"
                type="button"
                disabled={busy === category.slug}
                onclick={() => setActive(category, !category.active)}
                >{category.active ? 'Deactivate' : 'Activate'}<span class="visually-hidden">
                  {category.name}</span
                ></button
              >
              <button
                class="button button-outline button-small category-admin-delete"
                type="button"
                disabled={busy === category.slug}
                onclick={() => askDelete(category)}
                >Delete<span class="visually-hidden"> {category.name}</span></button
              >
            </div>
          {/if}

          {#if notice?.slug === category.slug}
            <p
              class={notice.kind === 'error' ? 'form-alert' : 'category-admin-notice'}
              role={notice.kind === 'error' ? 'alert' : 'status'}
              tabindex="-1"
              data-notice={category.slug}
            >
              {notice.text}
            </p>
          {/if}
        </li>
      {/each}
    </ul>

    <form
      class="register-card category-admin-add"
      novalidate
      bind:this={addForm}
      onsubmit={add}
      aria-labelledby="add-category-title"
    >
      <h2 id="add-category-title" class="account-title">Add a category</h2>
      <p class="field-hint">
        Internet advertising only. A new category is active, comes last, and has no placement preset
        until you set one.
      </p>
      {#if addMessage}
        <p class="form-alert" role="alert" tabindex="-1">{addMessage}</p>
      {/if}
      <div class="form-field">
        <label for="new-category-name">Name</label>
        <input
          id="new-category-name"
          name="new-name"
          maxlength="60"
          autocomplete="off"
          bind:value={newName}
          aria-invalid={addErrors.name ? 'true' : undefined}
          aria-describedby={addErrors.name ? 'new-category-name-error' : undefined}
        />
        {#if addErrors.name}
          <p class="field-error" id="new-category-name-error">{addErrors.name}</p>
        {/if}
      </div>
      <div class="form-field">
        <label for="new-category-slug">Slug (optional)</label>
        <input
          id="new-category-slug"
          name="new-slug"
          maxlength="40"
          autocomplete="off"
          placeholder="podcast-ads"
          bind:value={newSlug}
          aria-invalid={addErrors.slug ? 'true' : undefined}
          aria-describedby={['new-category-slug-hint', addErrors.slug && 'new-category-slug-error']
            .filter(Boolean)
            .join(' ')}
        />
        <p class="field-hint" id="new-category-slug-hint">
          Used in links and never changes. Leave it empty to derive it from the name.
        </p>
        {#if addErrors.slug}
          <p class="field-error" id="new-category-slug-error">{addErrors.slug}</p>
        {/if}
      </div>
      <button class="button button-dark register-submit" type="submit" disabled={adding}>
        {adding ? 'Adding…' : 'Add category'}
        <Icon name="arrow" />
      </button>
    </form>
  {/if}
</div>

<ConfirmDialog {confirmation} onclose={() => (confirmation = null)} />
