import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { Selector } from '@astryxdesign/core/Selector'
import { TextInput } from '@astryxdesign/core/TextInput'
import { useState } from 'react'
import { api } from '../api.js'
import { Page } from '../components/Page.jsx'
import { ReleaseTable } from '../components/ReleaseTable.jsx'
import { ErrorBanner } from '../components/status.jsx'
import { platformName } from '../format.js'
import { useLoad, useQuery } from '../hooks.js'

const options = (rows, id) => (rows ?? []).map((r) => ({ value: String(r[id]), label: r.name }))
// The picker searches labels, so they stay IGDB's and "windows" still finds PC.
const showPlatform = (option) => platformName(option.label)

export function Discover() {
  const { params, page, update } = useQuery()
  const q = params.get('q') ?? ''
  const platform = params.get('platform')
  const genre = params.get('genre')

  // The form holds a draft until submitted, and follows the URL when it changes (back button).
  const applied = JSON.stringify([q, platform, genre])
  const [draft, setDraft] = useState({ applied, q, platform, genre })
  if (draft.applied !== applied) setDraft({ applied, q, platform, genre })
  const edit = (change) => setDraft((d) => ({ ...d, ...change }))

  const platforms = useLoad('platforms', (signal) => api('/platforms', { signal }))
  const genres = useLoad('genres', (signal) => api('/genres', { signal }))

  const query = new URLSearchParams({ q, page })
  if (platform) query.set('platform', platform)
  if (genre) query.set('genre', genre)
  const releases = useLoad(`search?${query}`, (signal) => api(`/search?${query}`, { signal }))

  function search(event) {
    event.preventDefault()
    update({ q: draft.q, platform: draft.platform, genre: draft.genre, page: null })
  }

  // Says why the rows are in this order. It follows the searched text, not the draft.
  const order = q.trim()
    ? 'Best title matches first, then the most owned on Steam.'
    : 'Most owned on Steam first. Search by title, platform or genre.'

  return (
    <Page title="Discover" description={order}>
      <form role="search" onSubmit={search}>
        <HStack gap={3} align="end" wrap="wrap">
          <TextInput label="Title" isLabelHidden placeholder="Search titles" startIcon="search" value={draft.q}
            onChange={(value) => edit({ q: value })} hasClear width="min(320px, 100%)" />
          <Selector label="Platform" isLabelHidden placeholder="Any platform" options={options(platforms.data, 'platform_id')}
            value={draft.platform} onChange={(value) => edit({ platform: value })} hasClear hasSearch width={220}
            renderOption={showPlatform} renderValue={showPlatform} />
          <Selector label="Genre" isLabelHidden placeholder="Any genre" options={options(genres.data, 'genre_id')}
            value={draft.genre} onChange={(value) => edit({ genre: value })} hasClear hasSearch width={220} />
          <Button type="submit" label="Search" variant="primary" />
        </HStack>
      </form>
      <ErrorBanner error={platforms.error ?? genres.error} onRetry={() => { platforms.reload(); genres.reload() }} />
      <ReleaseTable state={releases} page={page} onPage={(n) => update({ page: n === 1 ? null : n })} undated="-"
        empty={<EmptyState title="No releases" description="Try other filters." isCompact />} />
    </Page>
  )
}
