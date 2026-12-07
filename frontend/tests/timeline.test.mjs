import test from 'node:test'
import assert from 'node:assert/strict'
import { advanceTimeline, stageState } from '../src/store/timeline.ts'

const event = (type, module = 'knowledge_graph', details = {}) => ({ type, module, stage: 2, message: '', details })

test('failure -> retry -> success -> new failure reflects current state', () => {
  let state = advanceTimeline({}, event('error'))
  assert.equal(stageState(state[2]), 'error')
  state = advanceTimeline(state, event('progress', 'kg'))
  assert.equal(stageState(state[2]), 'running')
  state = advanceTimeline(state, event('text', 'kg', { status: 'completed' }))
  assert.equal(stageState(state[2]), 'completed')
  state = advanceTimeline(state, event('error'))
  assert.equal(stageState(state[2]), 'error')
})

test('unrelated output and event history truncation do not hide failures', () => {
  let state = advanceTimeline({}, event('error'))
  for (let i = 0; i < 250; i++) state = advanceTimeline(state, event('text', 'review'))
  assert.equal(stageState(state[2]), 'error')
  state = advanceTimeline(state, event('stage_change', 'review', { stage_completed: true }))
  assert.equal(stageState(state[2]), 'completed')
})

test('raw model output remains running until validated and saved', () => {
  let state = advanceTimeline({}, event('text', 'kg', { status: 'running' }))
  assert.equal(stageState(state[2]), 'running')
  state = advanceTimeline(state, event('error'))
  assert.equal(stageState(state[2]), 'error')
})

test('metadata aliases recover and stages remain independent', () => {
  let state = advanceTimeline({}, { ...event('error', 'verify'), stage: 1 })
  state = advanceTimeline(state, event('text'))
  assert.equal(stageState(state[1]), 'error')
  state = advanceTimeline(state, { ...event('text', 'metadata_correction'), stage: 1 })
  assert.equal(stageState(state[1]), 'completed')
})
