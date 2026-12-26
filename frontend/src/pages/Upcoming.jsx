import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Link } from '@astryxdesign/core/Link'
import { Tab, TabList } from '@astryxdesign/core/TabList'
import { api } from '../api.js'
import { useAuth } from '../auth.jsx'
import { Page } from '../components/Page.jsx'
import { ReleaseTable } from '../components/ReleaseTable.jsx'
import { SignInPrompt } from '../components/SignInPrompt.jsx'
import { ErrorBanner, Loading } from '../components/status.jsx'
import { useLoad, useQuery } from '../hooks.js'

export function Upcoming() {
  const { user, error, retry } = useAuth()
  const { params, page, update } = useQuery()
  // Without a choice in the URL, show "For you" to someone signed in.
  const tab = params.get('tab') === 'mine' || (!params.has('tab') && user) ? 'mine' : 'all'
  const mine = tab === 'mine'
  const waiting = user === undefined && !error

  const path = mine ? `/me/upcoming?page=${page}` : `/upcoming?page=${page}`
  const skip = (mine && !user) || (!params.has('tab') && waiting)
  const releases = useLoad(skip ? null : `${mine ? user.user_id : ''}:${path}`, (signal) => api(path, { signal }))

  // A new account has no platforms, and "nothing upcoming" would not say why the list is empty.
  const chosen = useLoad(mine && user ? `my-platforms:${user.user_id}` : null, (signal) => api('/me/platforms', { signal }))

  function content() {
    if (mine && chosen.data?.platform_ids.length === 0) {
      return (
        <EmptyState title="You haven't chosen any platforms" headingLevel={2}
          description="“For you” lists upcoming releases on your platforms, so it is empty until you choose some."
          actions={<Button label="Choose your platforms" variant="primary" href="/settings" />} />
      )
    }
    if (!skip) {
      return (
        <ReleaseTable state={releases} page={page} onPage={(n) => update({ page: n === 1 ? null : n })} undated="TBA"
          empty={mine
            ? <EmptyState title="No upcoming releases for you" isCompact
                description="Nothing is coming to your platforms that is not already in your library."
                actions={<Link href="/settings">Change platforms</Link>} />
            : <EmptyState title="No upcoming releases" isCompact />} />
      )
    }
    if (user === null) {
      return <SignInPrompt title="Log in to see releases for you" description="“For you” lists upcoming releases on your platforms." />
    }
    return error ? <ErrorBanner error={error} onRetry={retry} /> : <Loading />
  }

  return (
    <Page title="Upcoming releases"
      description={mine ? 'On your platforms, not already in your library.' : 'On all platforms. Undated (TBA) releases are last.'}>
      <TabList value={tab} onChange={(t) => update({ tab: t, page: null })} hasDivider>
        <Tab value="mine" label="For you" />
        <Tab value="all" label="All platforms" />
      </TabList>
      {content()}
    </Page>
  )
}
