import { autocompletion, completionKeymap } from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { bracketMatching, HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import { EditorState, Prec } from '@codemirror/state'
import { drawSelection, EditorView, keymap, lineNumbers } from '@codemirror/view'
import { tags } from '@lezer/highlight'
import { useEffect, useRef } from 'react'
import type { RefObject } from 'react'
import type { Column } from '../types'
import { DuckDB, suggest } from './duckdb'

const colors = HighlightStyle.define([
  { tag: tags.keyword, color: 'var(--code-keyword)', fontWeight: '600' },
  { tag: [tags.string, tags.special(tags.string)], color: 'var(--code-text)' },
  { tag: [tags.number, tags.bool, tags.null], color: 'var(--code-number)' },
  { tag: tags.comment, color: 'var(--ink-soft)', fontStyle: 'italic' },
])

interface Props {
  text: string
  columns: Column[]
  editorRef: RefObject<EditorView | null>
  onChange: (text: string) => void
  onRun: () => void
}

export default function SqlEditor({ text, columns, editorRef, onChange, onRun }: Props) {
  const box = useRef<HTMLDivElement>(null)
  // The editor is created once, so it reads the newest functions from here
  const latest = useRef({ text, onChange, onRun })

  useEffect(() => {
    latest.current = { text, onChange, onRun }
  })

  useEffect(() => {
    const view = new EditorView({
      parent: box.current!,
      state: EditorState.create({
        doc: latest.current.text,
        extensions: [
          lineNumbers(),
          history(),
          drawSelection(),
          bracketMatching(),
          autocompletion({ override: [suggest(columns)], icons: false }),
          syntaxHighlighting(colors),
          EditorView.lineWrapping,
          EditorView.contentAttributes.of({ 'aria-label': 'SQL query', spellcheck: 'false' }),
          DuckDB.language,
          Prec.highest(
            keymap.of([
              {
                key: 'Mod-Enter',
                run: () => {
                  latest.current.onRun()
                  return true
                },
              },
            ]),
          ),
          // Tab is left alone, so the keyboard can leave the editor
          keymap.of([...completionKeymap, ...defaultKeymap, ...historyKeymap]),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) latest.current.onChange(update.state.doc.toString())
          }),
        ],
      }),
    })
    editorRef.current = view
    return () => {
      editorRef.current = null
      view.destroy()
    }
  }, [columns, editorRef])

  return <div className="sql-editor" ref={box} />
}
