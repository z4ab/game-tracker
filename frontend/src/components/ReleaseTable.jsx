import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { useMediaQuery } from '@astryxdesign/core/hooks'
import { Link } from '@astryxdesign/core/Link'
import { proportional, Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { formatReleaseDate, platformName } from '../format.js'
import { Loaded } from './status.jsx'

// Rows per page of /search and /upcoming.
const PAGE_SIZE = 50

export function Pager({ page, hasNext, onPage, summary }) {
  return (
    <HStack justify="between" align="center" gap={2} wrap="wrap">
      <div role="status"><Text color="secondary" hasTabularNumbers>{summary}</Text></div>
      <HStack gap={2}>
        <Button label="Previous" size="sm" isDisabled={page === 1} onClick={() => onPage(page - 1)} />
        <Button label="Next" size="sm" isDisabled={!hasNext} onClick={() => onPage(page + 1)} />
      </HStack>
    </HStack>
  )
}

// Phones get one column per row's text, with the other values stacked under the title:
// several columns side by side leave no room for whole words.
export const useNarrow = () => useMediaQuery('(max-width: 600px)')

export const gameColumn = {
  key: 'title',
  header: 'Title',
  // Keeps titles readable on a phone: the table scrolls sideways instead of squeezing them.
  width: proportional(2, { minWidth: 160 }),
  renderCell: (r) => <Link href={`/games/${r.game_id}`}>{r.title}</Link>,
}

// One page of releases with previous and next controls. `state` is a useLoad of Page<Release>.
export function ReleaseTable({ state, page, onPage, undated, empty }) {
  const rows = state.data?.results
  const first = (page - 1) * PAGE_SIZE + 1
  const narrow = useNarrow()
  const date = (r) => (r.release_date ? formatReleaseDate(r.release_date) : undated)
  const columns = narrow
    ? [{
        ...gameColumn,
        header: 'Release',
        renderCell: (r) => (
          <VStack gap={1}>
            {gameColumn.renderCell(r)}
            <Text color="secondary" hasTabularNumbers>
              {platformName(r.platform)} · {r.release_date || undated !== '-' ? date(r) : 'No date'}
            </Text>
          </VStack>
        ),
      }]
    : [
        gameColumn,
        { key: 'platform', header: 'Platform', width: proportional(1, { minWidth: 130 }), renderCell: (r) => platformName(r.platform) },
        { key: 'release_date', header: 'Release date', width: proportional(1, { minWidth: 130 }), renderCell: (r) => <Text hasTabularNumbers>{date(r)}</Text> },
      ]
  const summary = !rows ? '' : rows.length === 0 ? 'No releases' : `Releases ${first}–${first + rows.length - 1}`
  return (
    <VStack gap={3}>
      <Pager page={page} hasNext={state.data?.has_next} onPage={onPage} summary={summary} />
      <Loaded state={state} label="Loading releases">
        {({ results }) => (
          <Table data={results} idKey={(r) => `${r.game_id}|${r.platform_id}`} hasHover
            emptyState={page > 1
              ? <EmptyState title="Nothing on this page" actions={<Button label="Go to the first page" onClick={() => onPage(1)} />} isCompact />
              : empty}
            columns={columns} />
        )}
      </Loaded>
    </VStack>
  )
}
