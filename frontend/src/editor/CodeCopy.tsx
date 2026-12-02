/** "Code kopieren" in the read view of a version (NOTES-27): the button of the editor's code blocks (`codeCopy.ts`) for
 * a block drawn by React. */
import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'

import { codeCopyButton } from './codeCopy'

export function CodeBlock({ text }: { text: string }) {
  const { t } = useTranslation()
  const box = useRef<HTMLDivElement>(null)
  const current = useRef(text)
  current.current = text
  useEffect(() => {
    const button = codeCopyButton(t, () => current.current)
    box.current?.append(button)
    return () => button.remove()
  }, [t])
  return (
    <div className="nn-code" ref={box}>
      <pre>
        <code>{text}</code>
      </pre>
    </div>
  )
}
