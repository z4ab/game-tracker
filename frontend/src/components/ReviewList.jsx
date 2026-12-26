import { Avatar } from '@astryxdesign/core/Avatar'
import { Badge } from '@astryxdesign/core/Badge'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { formatDate } from '../format.js'
import { Pager } from './ReleaseTable.jsx'
import { Loaded } from './status.jsx'

export function ReviewList({ state, page, onPage }) {
  return (
    <VStack gap={4}>
      <Heading level={2}>Reviews</Heading>
      <Loaded state={state} label="Loading reviews">
        {({ results, has_next }) => (
          <>
            {results.length === 0 && <EmptyState title={page > 1 ? 'No more reviews' : 'No reviews yet'} isCompact />}
            {results.map((r) => (
              <HStack key={r.user_id} gap={3} align="start">
                <Avatar name={r.username} size="sm" />
                {/* minWidth lets a long unbroken word wrap instead of widening the page. */}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <VStack gap={1}>
                    <HStack gap={2} align="center" wrap="wrap">
                      <Text weight="semibold">{r.username}</Text>
                      {r.is_sample && <Badge label="Sample" />}
                      {r.score != null && <Badge label={`${r.score}/10`} />}
                      <Text type="supporting" color="secondary">{formatDate(r.created_at)}</Text>
                    </HStack>
                    {r.body && <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}><Text color="secondary">{r.body}</Text></div>}
                  </VStack>
                </div>
              </HStack>
            ))}
            {(page > 1 || has_next) && <Pager page={page} hasNext={has_next} onPage={onPage} summary={`Page ${page}`} />}
          </>
        )}
      </Loaded>
    </VStack>
  )
}
