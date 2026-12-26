import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Layout, LayoutContent, LayoutHeader } from '@astryxdesign/core/Layout'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { useEffect } from 'react'

export function Page({ title, description, actions, children }) {
  useEffect(() => { document.title = `${title} · Game Tracker` }, [title])
  return (
    // height="auto" lets the header scroll away: on a phone it would otherwise fill a third of the screen.
    <Layout height="auto"
      header={
        <LayoutHeader hasDivider padding={4}>
          <HStack justify="between" align="center" gap={4} wrap="wrap">
            <VStack gap={1}>
              <Heading level={1}>{title}</Heading>
              {description && <Text color="secondary">{description}</Text>}
            </VStack>
            {actions}
          </HStack>
        </LayoutHeader>
      }
      content={<LayoutContent padding={4}><VStack gap={4}>{children}</VStack></LayoutContent>}
    />
  )
}
