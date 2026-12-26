import { Button } from '@astryxdesign/core/Button'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { NumberInput } from '@astryxdesign/core/NumberInput'
import { TextArea } from '@astryxdesign/core/TextArea'
import { VStack } from '@astryxdesign/core/VStack'
import { useState } from 'react'
import { api } from '../api.js'
import { useAction } from '../hooks.js'
import { ConfirmButton } from './ConfirmButton.jsx'
import { Announce, ErrorBanner } from './status.jsx'

const MAX_BODY = 2000

function validate(score, body) {
  if (score === null && !body.trim()) return { form: 'Give a score, write something, or both.' }
  const fields = {}
  if (score !== null && !(Number.isInteger(score) && score >= 1 && score <= 10)) fields.score = 'Use a whole number from 1 to 10.'
  if (body.length > MAX_BODY) fields.body = `Keep it to ${MAX_BODY} characters or fewer.`
  return fields
}

const fieldStatus = (message) => (message ? { type: 'error', message } : undefined)

function Fields({ review, pending, errors, onSubmit, children }) {
  const [score, setScore] = useState(review?.score ?? null)
  const [body, setBody] = useState(review?.body ?? '')
  return (
    <form noValidate onSubmit={(e) => { e.preventDefault(); onSubmit(score, body) }}>
      <VStack gap={3}>
        <NumberInput label="Score" description="1 to 10. Leave empty to post without a score." isOptional hasClear
          min={1} max={10} isIntegerOnly isWheelEnabled={false} value={score} onChange={setScore} width={180}
          status={fieldStatus(errors.score)} />
        <TextArea label="Review" isOptional maxLength={MAX_BODY} rows={4} value={body} onChange={setBody}
          status={fieldStatus(errors.body)} />
        <HStack justify="end" gap={2} wrap="wrap">
          {children}
          <Button type="submit" label={review ? 'Update review' : 'Post review'} variant="primary" isLoading={pending} />
        </HStack>
      </VStack>
    </form>
  )
}

// Write, change or delete the signed-in user's review of one game.
export function ReviewForm({ gameId, review, onChanged }) {
  const { run, pending, error } = useAction()
  const [invalid, setInvalid] = useState({})
  const [done, setDone] = useState('')

  const write = (message, options) => run(async () => {
    setDone('')
    await api(`/me/reviews/${gameId}`, options)
    setDone(message)
    onChanged()
  })

  function submit(score, body) {
    const problems = validate(score, body)
    setInvalid(problems)
    setDone('')
    if (Object.keys(problems).length) return
    write(review ? 'Review updated.' : 'Review posted.', { method: 'PUT', body: { score, body: body.trim() || null } })
  }

  return (
    <VStack gap={3}>
      <Heading level={2}>{review ? 'Your review' : 'Write a review'}</Heading>
      <Fields key={`${review?.created_at}|${review?.score}|${review?.body}`} review={review} pending={pending}
        errors={{ ...error?.fields, ...invalid }} onSubmit={submit}>
        {review && (
          <ConfirmButton label="Delete review" variant="ghost" isLoading={pending}
            title="Delete your review?" description="This cannot be undone." actionLabel="Delete"
            onConfirm={() => { setInvalid({}); write('Review deleted.', { method: 'DELETE' }) }} />
        )}
      </Fields>
      <ErrorBanner error={invalid.form ?? error} />
      <Announce>{done}</Announce>
    </VStack>
  )
}
