import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Page } from '../components/Page.jsx'

export function NotFound({ title = 'Page not found' }) {
  return (
    <Page title={title}>
      <EmptyState title="There is nothing at this address" headingLevel={2}
        actions={<Button label="Go to Discover" variant="primary" href="/" />} />
    </Page>
  )
}
