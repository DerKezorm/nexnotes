// One small note per node type of format "nexnotes-doc 1", as ProseMirror JSON. make-fixtures.mjs turns each into a
// Yjs update for the backend tests.

const t = (text, ...marks) => (marks.length ? { type: 'text', text, marks } : { type: 'text', text })
const p = (...content) => (content.length ? { type: 'paragraph', content } : { type: 'paragraph' })
const doc = (...content) => ({ type: 'doc', content })
const item = (checked, ...content) => ({ type: 'taskItem', attrs: { checked }, content })

export const CASES = {
  paragraph: doc(p(t('Hello, nexnotes. Grüße 😀 مرحبا'))),
  empty: doc(p()),
  heading: doc(
    { type: 'heading', attrs: { level: 1 }, content: [t('One')] },
    { type: 'heading', attrs: { level: 2, collapsed: true }, content: [t('Two, folded')] },
    p(t('under two')),
    { type: 'heading', attrs: { level: 3 }, content: [t('Three')] },
  ),
  marks: doc(
    p(
      t('bold', { type: 'bold' }),
      t(' '),
      t('italic', { type: 'italic' }),
      t(' '),
      t('under', { type: 'underline' }),
      t(' '),
      t('strike', { type: 'strike' }),
      t(' '),
      t('code', { type: 'code' }),
      t(' '),
      t('both', { type: 'bold' }, { type: 'italic' }),
      t(' '),
      t('link', { type: 'link', attrs: { href: 'https://example.com/a?b=c' } }),
      t(' '),
      t('mail', { type: 'link', attrs: { href: 'mailto:someone@example.com' } }),
    ),
  ),
  highlight: doc(
    p(
      t('default', { type: 'highlight' }),
      t(' '),
      t('green', { type: 'highlight', attrs: { color: 'green' } }),
      t(' '),
      t('rose', { type: 'highlight', attrs: { color: 'rose' } }),
    ),
  ),
  hardBreak: doc(p(t('line one'), { type: 'hardBreak' }, t('line two'))),
  bulletList: doc({
    type: 'bulletList',
    content: [
      { type: 'listItem', content: [p(t('a')), { type: 'bulletList', content: [{ type: 'listItem', content: [p(t('a1'))] }] }] },
      { type: 'listItem', content: [p(t('b'))] },
    ],
  }),
  orderedList: doc({
    type: 'orderedList',
    attrs: { start: 4 },
    content: [{ type: 'listItem', content: [p(t('four'))] }, { type: 'listItem', content: [p(t('five'))] }],
  }),
  taskList: doc({
    type: 'taskList',
    attrs: { doneToBottom: true },
    content: [
      item(true, p(t('milk'))),
      item(false, p(t('eggs')), { type: 'taskList', content: [item(false, p(t('brown')))] }),
      item(false, p(t('bread'))),
    ],
  }),
  table: doc({
    type: 'table',
    content: [
      { type: 'tableRow', content: [{ type: 'tableHeader', content: [p(t('Name'))] }, { type: 'tableHeader', content: [p(t('Qty'))] }] },
      {
        type: 'tableRow',
        content: [
          { type: 'tableCell', content: [p(t('Apples'))] },
          { type: 'tableCell', attrs: { colspan: 1, rowspan: 1, colwidth: [120], align: 'right' }, content: [p(t('3'))] },
        ],
      },
    ],
  }),
  blockquote: doc({ type: 'blockquote', content: [p(t('quoted')), p(t('twice'))] }),
  codeBlock: doc({ type: 'codeBlock', attrs: { language: 'python' }, content: [t("print('hi')\nx = 1")] }),
  horizontalRule: doc(p(t('above')), { type: 'horizontalRule' }, p(t('below'))),
  // Attachments (NOTES-10): blocks without content that name the attachment by its id.
  image: doc(
    p(t('Foto vom Platz:')),
    { type: 'image', attrs: { id: 'Zx3_aB9-cD4eF5gH6iJ7kL', size: 'small', name: 'Wohnzimmer.heic' } },
    { type: 'image', attrs: { id: 'Mn0pQ1rS2tU3vW4xY5zA6b' } },
    {
      type: 'bulletList',
      content: [{ type: 'listItem', content: [p(t('im Punkt')), { type: 'image', attrs: { id: 'Cc7dD8eE9fF0gG1hH2iI3j', size: 'full', name: 'Plan.png' } }] }],
    },
  ),
  attachment: doc(
    { type: 'attachment', attrs: { id: 'Pp4qQ5rR6sS7tT8uU9vV0w', name: 'Datenblatt Sofa.pdf' } },
    p(t('dazwischen')),
    { type: 'attachment', attrs: { id: 'Xx1yY2zZ3aA4bB5cC6dD7e', name: 'Grundriss.dwg' } },
  ),
  linkPreview: doc(
    {
      type: 'linkPreview',
      attrs: {
        href: 'https://moebel-beispiel.example.com/ecksofa?farbe=grau',
        title: 'Ecksofa Beispiel, 3-Sitzer',
        description: 'Maße, Bezüge und Lieferzeit im Überblick',
        site: 'moebel-beispiel.example.com',
        image: 'Ee8fF9gG0hH1iI2jJ3kK4l',
      },
    },
    { type: 'linkPreview', attrs: { href: 'https://example.org/' } },
  ),
  // Contacts from nexfolk (NOTES-30): no node of their own, a link and a link card to the contact address (the
  // contact's page in nexfolk, the reference nexnotes keeps in the fragment). Every reader of format 1 keeps them.
  contact: doc(
    p(
      t('Ruf '),
      t('Cleo Example', { type: 'link', attrs: { href: 'https://folk.example.com/?k=c0ffee00-0000-4000-8000-000000000001#nexnotes-contact=C0nt4ctR3f3r3nc3_00001' } }),
      t(' an.'),
    ),
    {
      type: 'linkPreview',
      attrs: {
        href: 'https://folk.example.com/?k=c0ffee00-0000-4000-8000-000000000001#nexnotes-contact=C0nt4ctR3f3r3nc3_00002',
        title: 'Cleo Example',
        site: 'nexfolk',
        image: 'C0nt4ctPh0t0_000000001',
      },
    },
  ),
  // Jump links (NOTES-32): no node, mark or attribute of their own, a link to `#<anchor>` of a heading of the note.
  // Every reader of format 1 keeps them; only readers that know them jump.
  jump: doc(
    p(t('Zum '), t('Ziel', { type: 'link', attrs: { href: '#ziel' } }), t(' und '), t('weiter', { type: 'link', attrs: { href: '#zweites-kapitel' } })),
    { type: 'heading', attrs: { level: 2 }, content: [t('Ziel')] },
    p(t('Text')),
    { type: 'heading', attrs: { level: 3 }, content: [t('Zweites Kapitel')] },
  ),
  // Links to other notes (NOTES-33): no node, mark or attribute of their own, a link to the note's address in the web
  // with the mark `#nexnotes-note`. Every reader of format 1 keeps them; only readers that know them open the note.
  notelink: doc(
    p(
      t('Siehe '),
      t('Einkaufsliste', { type: 'link', attrs: { href: 'https://notes.example.com/notes/0b8e3c3e-6f39-4c41-9a8e-1f2b3c4d5e6f#nexnotes-note' } }),
      t(' und '),
      t('Plan › Ablauf', { type: 'link', attrs: { href: 'http://10.0.0.5:8570/notes/7d1f2a90-3b4c-4d5e-8f60-718293a4b5c6#nexnotes-note=ablauf' } }),
      t(' und '),
      // A note made in the iPhone app: its id is 22 characters of base64url, on the server too.
      t('Vom iPhone', { type: 'link', attrs: { href: 'https://notes.example.com/notes/Qm9Wb21pUGhvbmVfMDAwMD#nexnotes-note' } }),
    ),
  ),
  // Sketches and recordings (NOTES-18): blocks without content that name their attachments.
  drawing: doc(
    p(t('Ablauf:')),
    { type: 'drawing', attrs: { id: 'Sk3tchP1ctur3_0000000a', data: 'Sk3tchD4t4_00000000000a', name: 'Skizze.png' } },
    { type: 'drawing', attrs: { id: 'Sk3tchP1ctur3_0000000b' } },
  ),
  recording: doc(
    { type: 'recording', attrs: { id: 'R3c0rd1ngS0und_000000a', name: 'Besprechung Montag.m4a', duration: 3130000, transcript: 'R3c0rd1ngT3xt_0000000a' } },
    p(t('danach')),
    { type: 'recording', attrs: { id: 'R3c0rd1ngS0und_000000b' } },
  ),
}

export const TITLES = {
  paragraph: 'Grüße 😀',
  empty: '',
}

export function titleOf(name) {
  return TITLES[name] ?? `Case ${name}`
}
