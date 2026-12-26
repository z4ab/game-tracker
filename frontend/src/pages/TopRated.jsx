import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Selector } from '@astryxdesign/core/Selector'
import { pixel, Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { api } from '../api.js'
import { Page } from '../components/Page.jsx'
import { gameColumn, useNarrow } from '../components/ReleaseTable.jsx'
import { ErrorBanner, Loaded } from '../components/status.jsx'
import { useLoad, useQuery } from '../hooks.js'

export function TopRated() {
  const { params, update } = useQuery()
  const genre = /^\d+$/.test(params.get('genre') ?? '') ? params.get('genre') : null
  const genres = useLoad('genres', (signal) => api('/genres', { signal }))
  const games = useLoad(genre && `top:${genre}`, (signal) => api(`/genres/${genre}/top`, { signal }))
  const narrow = useNarrow()

  const rank = (rows) => ({ key: 'rank', header: '#', width: pixel(48), renderCell: (g) => <Text color="secondary" hasTabularNumbers>{rows.indexOf(g) + 1}</Text> })
  const average = (g) => <Text weight="semibold" hasTabularNumbers>{g.average_rating.toFixed(2)}</Text>
  // On a phone the numbers go under the title.
  const columns = (rows) => (narrow
    ? [rank(rows), {
        ...gameColumn,
        header: 'Game',
        renderCell: (g) => (
          <VStack gap={1}>
            {gameColumn.renderCell(g)}
            <Text color="secondary" hasTabularNumbers>
              {`${g.average_rating.toFixed(2)} average · ${g.rating_count} rating${g.rating_count === 1 ? '' : 's'}`}
            </Text>
          </VStack>
        ),
      }]
    : [
        rank(rows),
        gameColumn,
        { key: 'average_rating', header: 'Average rating', align: 'end', renderCell: average },
        { key: 'rating_count', header: 'Ratings', align: 'end', renderCell: (g) => <Text color="secondary" hasTabularNumbers>{g.rating_count}</Text> },
      ])

  return (
    <Page title="Top rated" description="The 10 highest-rated games in a genre, by average review score."
      actions={
        <Selector label="Genre" isLabelHidden placeholder="Choose a genre" hasClear hasSearch width={240}
          options={(genres.data ?? []).map((g) => ({ value: String(g.genre_id), label: g.name }))}
          value={genre} onChange={(g) => update({ genre: g })} />
      }>
      <ErrorBanner error={genres.error} onRetry={genres.reload} />
      {!genre
        ? <EmptyState title="Choose a genre" description="Rankings appear once you pick a genre." headingLevel={2} />
        : (
          <Loaded state={games} label="Loading rankings">
            {(rows) => (
              <Table data={rows} idKey="game_id" hasHover
                emptyState={<EmptyState title="No rated games" description="No game in this genre has enough scores yet." isCompact />}
                columns={columns(rows)} />
            )}
          </Loaded>
        )}
    </Page>
  )
}
