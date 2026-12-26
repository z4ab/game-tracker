import { Banner } from '@astryxdesign/core/Banner'
import { Divider } from '@astryxdesign/core/Divider'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Link } from '@astryxdesign/core/Link'
import { Section } from '@astryxdesign/core/Section'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { useParams } from 'react-router'
import { api } from '../api.js'
import { useAuth } from '../auth.jsx'
import { LibrarySection } from '../components/LibrarySection.jsx'
import { Page } from '../components/Page.jsx'
import { ReviewForm } from '../components/ReviewForm.jsx'
import { ReviewList } from '../components/ReviewList.jsx'
import { SignInPrompt } from '../components/SignInPrompt.jsx'
import { ErrorBanner, Loaded, Loading } from '../components/status.jsx'
import { formatReleaseDate, platformName } from '../format.js'
import { useLoad, useQuery } from '../hooks.js'
import { NotFound } from './NotFound.jsx'

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

const Fact = ({ name, children }) => (
  <VStack gap={1}>
    <Heading level={2}>{name}</Heading>
    <Text color="secondary">{children}</Text>
  </VStack>
)

function About({ game }) {
  const rating = game.average_rating === null
    ? 'Not rated yet'
    : `${game.average_rating.toFixed(2)} out of 10 from ${plural(game.rating_count, 'rating')}`
  return (
    <VStack gap={4}>
      <Text weight="semibold">{`${rating} · ${plural(game.review_count, 'review')}`}</Text>
      <VStack gap={1}>
        <Heading level={2}>Platforms</Heading>
        {game.platforms.length === 0 && <Text color="secondary">None listed</Text>}
        <ul>
          {game.platforms.map((p) => (
            <li key={p.platform_id}>
              <Text>{platformName(p.name)}: {p.release_date ? formatReleaseDate(p.release_date) : 'date to be announced'}</Text>
            </li>
          ))}
        </ul>
      </VStack>
      <Fact name="Genres">
        {game.genres.length === 0 && 'None listed'}
        {game.genres.map((g, i) => (
          <span key={g.genre_id}>{i > 0 && ', '}<Link href={`/?genre=${g.genre_id}`}>{g.name}</Link></span>
        ))}
      </Fact>
      <Fact name="Developers">{game.developers.join(', ') || 'Unknown'}</Fact>
      <Fact name="Publishers">{game.publishers.join(', ') || 'Unknown'}</Fact>
      {game.steam_app_id && (
        <Text><Link href={`https://store.steampowered.com/app/${game.steam_app_id}`} isExternalLink>View on Steam</Link></Text>
      )}
    </VStack>
  )
}

// The signed-in user's library entry and review, or a prompt to get an account.
function Mine({ gameId, title, onReviewChanged }) {
  const { user, error, retry } = useAuth()
  const mine = useLoad(user ? `mine:${user.user_id}:${gameId}` : null, (signal) => api(`/me/games/${gameId}`, { signal }))

  if (user === null) {
    return <SignInPrompt title="Keep track of this game" description="Log in to add it to your library or review it." />
  }
  if (!user) return error ? <ErrorBanner error={error} onRetry={retry} /> : <Loading />

  return (
    <Loaded state={mine} label="Loading your entry">
      {({ entry, review }) => (
        <VStack gap={6} key={user.user_id}>
          <LibrarySection gameId={gameId} title={title} entry={entry} onChanged={mine.reload} />
          {user.is_demo
            ? <Banner status="info" title="The demo account can't write reviews" collapsible={false}
                description="Visitors share it. Log out and use your own account to post a review." />
            : <ReviewForm gameId={gameId} review={review} onChanged={() => { mine.reload(); onReviewChanged() }} />}
        </VStack>
      )}
    </Loaded>
  )
}

function GameDetails({ gameId }) {
  const { page, update } = useQuery()
  const game = useLoad(`game:${gameId}`, (signal) => api(`/games/${gameId}`, { signal }))
  const reviews = useLoad(`reviews:${gameId}:${page}`, (signal) => api(`/games/${gameId}/reviews?page=${page}`, { signal }))
  const data = game.data

  if (game.error?.status === 404) return <NotFound title="Game not found" />

  return (
    <Page title={data?.title ?? 'Game'} description={data?.year ? String(data.year) : undefined}>
      <Loaded state={game} label="Loading game">
        {(loaded) => (
          <HStack gap={6} align="start" wrap="wrap">
            <div style={{ flex: '1 1 240px', minWidth: 0 }}><About game={loaded} /></div>
            <div style={{ flex: '2 1 280px', minWidth: 0 }}>
              <VStack gap={6}>
                <Section variant="muted" padding={4}>
                  <Mine gameId={gameId} title={loaded.title} onReviewChanged={() => { game.reload(); reviews.reload() }} />
                </Section>
                <Divider />
                <ReviewList state={reviews} page={page} onPage={(n) => update({ page: n === 1 ? null : n })} />
              </VStack>
            </div>
          </HStack>
        )}
      </Loaded>
    </Page>
  )
}

export function Game() {
  const { id } = useParams()
  if (!/^[1-9]\d*$/.test(id)) return <NotFound title="Game not found" />
  return <GameDetails key={id} gameId={Number(id)} />
}
