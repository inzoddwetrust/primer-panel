import type { StartedBy } from './fleet'
import type { Findings } from './run'
// A server's card as the API gives it (DM-155): the head is the fleet's row;
// the buttons are data of the API -- the verbs of the machine the person may
// queue on this server. Changed by DM-229: the page draws no form of a verb's
// schema any more -- the buttons say which verbs the person may queue, and
// src/actions.ts makes the tasks of them, each with its window.

export interface FieldSchema {
  type?: string
  enum?: string[]
  anyOf?: FieldSchema[]
  items?: FieldSchema
  title?: string
  default?: unknown
}

export interface Button {
  verb: string
  preset: Record<string, unknown>
  schema: { type: string; properties: Record<string, FieldSchema>; required?: string[] }
  positionals: string[]
  sure: boolean
  name: 'always' | 'when' | 'ask' | 'never'
  destructive_options: Record<string, unknown[]>
  // The field whose release below the box's machine asks "are you sure?"
  // (DM-218: `tag` of `self-update`); null -- none.
  sure_below: string | null
  // DM-293: of self-update -- when the machine's releases came from GitHub,
  // and why they are not fresh; null -- another button
  releases?: { at: string | null; said: string | null } | null
}

export interface RunRow {
  run_id: string
  verb: string | null
  started_at: string | null
  ended_at: string | null
  outcome: string | null
  verdict: { result: string; verified: boolean } | null
  running: boolean
  started_by: StartedBy
  // DM-238: what it acted on and what its verdict found -- the history's words
  args?: Record<string, unknown> | null
  findings?: Findings | null
}
