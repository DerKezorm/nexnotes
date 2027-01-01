# Changelog

All notable changes to nexnotes. The format follows Keep a Changelog; the
project uses semantic versioning.

## 1.14.0 – 2027-01-02

### Added

- **AI tools can look at the pictures of a note.** Over MCP `read_note` now names the attachments of a note, and the new
  tool `read_attachment` gives one of its pictures (photo, scan or sketch) as an image the AI sees: made smaller where
  it is large, a HEIC from the phone as JPEG. It follows the rights of the note and the folders of the key; locked notes
  stay closed, and PDFs, sound and videos are not given. Every key and program that may read has the tool at once; deny
  it per key under "Rights per tool" if you do not want that.

### Fixed

- **Two more ways to the provider for a fresh sign-in.** An operator without a password who deleted a backup or turned
  the second factor for everybody off was asked to sign in again first and found no way to do it. Both dialogs now lead
  to the provider and back to the same page.

## 1.13.0 – 2026-12-31

### Added

- **Español.** nexnotes ships Spanish next to English, German and French: every text of the app, sign-in, mails and
  notifications included. It follows the browser, or pick it under Settings › My account › Profile › Language. The
  guide and What's new stay in English. The interface was translated by @estipardo. (#4)

### Fixed

- **A button to the provider where a fresh sign-in is needed.** An account without a password read "sign in again
  first" in the dialogs of Security and found no way to do it. The dialogs now lead to its provider and back.

### Changed

- French says "vous" throughout.

## 1.12.2 – 2026-12-30

### Fixed

- **"Stay signed in" lasts.** With it ticked you were still signed out 30 days after signing in, even if you used
  nexnotes every day. The 30 days now count from the last use, and "Signed-in devices" shows when a device was really
  last here.

## 1.12.1 – 2026-12-29

### Added

- **An account without a password links another sign-in provider** (module oidc 1.4.0). Linking always asked for the
  password; an account that came through a provider has none and could never link a second one. It now signs in once
  more at the provider it is linked to and goes on to the new one from there. To move from one provider to another, link
  the new one, then unlink the old one; the last way in always stays. An account with a password confirms with it, as
  before.

### Changed

- The box "Sign-in providers" (Settings › My account › Security) is the shared one of the sign-in module, the same in
  every nex app. It says itself what was linked, unlinked or went wrong.
- A provider that is switched off no longer counts as a way in: the last active link of an account without a password
  stays.
- Linking is finished only by a full session, not by one that still has to set up its second factor.

### Fixed

- On a phone the name of a sign-in provider stands whole; button and badge move to a second line (module ui 1.8.1).
- An account without a password that changes its username or email address after more than five minutes is asked for a
  fresh sign-in at its provider. The notice now has the button that leads there and back; before, it only said so. The
  same goes for taking the address the provider offers.
- After taking the address the provider offers, the page says "The address is your account's now." "Address taken." could
  be read as "already in use".
- French shows French. Since 1.11.0 it could be chosen, but nexnotes' own texts stayed English: they were never handed
  to the page. Every shipped language is loaded from one list now. "What's new" and the notes of the guide have no
  French words yet and stay English.
- What the server says itself is French too: the page of a read link and its PDF, exports, notifications in the
  browser, requests of AI programs, "(Copy)" and "(Version of …)" after a title, and the inbox in the list of folders
  of an API key. A language file of the operator for German, English or French now counts on the page of a read link
  as well.
- The French names of the smart folders every account gets, and of "Shared with me", cannot be given to a smart folder
  of one's own, as the German and English ones. One that has such a name already stays and can be saved.
- In French the three tiles at the top of the sidebar were cut off. They carry shorter words there; the phone's page
  with the folders, the tooltip and screen readers keep the whole names.

## 1.12.0 – 2026-12-24

### Added

- **Widgets that follow by themselves** (module geraete 0.2.0). When what the widgets of the iPhone and iPad app show
  changes, whether in the browser, on another device or by somebody a note is shared with, nexnotes tells them through
  the push relay the app already uses (`NEXNOTES_PUSH_RELAY`), and the widgets ask the server themselves. The nudge says
  nothing about the change; it goes out after a moment of calm and at most every five minutes per account. With the
  relay switched off, the widgets follow when the app is opened. Needs the app from version 1.7.1 on.
- App interface 0.20: `GET /api/app/1/widget` gives everything the widgets of an account draw in one answer (a locked
  note counts in the inbox and gives nothing else), `PUT` and `DELETE /api/app/1/widgets/push` register the widgets of a
  device. `hello.features` adds `widget`, and `widget_push` while the relay is on. Two new tables, added at the start.

### Changed

- Module ui 1.8.0: the shared parts know their words in Italian too. The languages of nexnotes stay as they are.

## 1.11.1 – 2026-12-20

### Security

- **Pillow 13.0.0 and pillow-heif 1.8.1.** The libraries that decode the pictures you upload (avatars, pictures in
  notes, link previews, scanned pages) are updated. The previous Pillow (12.3.0) had published security advisories
  for decoding image files; 13.0.0 has none open. Pictures look and work as before.

## 1.11.0 – 2026-12-17

### Added

- **French** as a built-in language next to English and German: every text of the app, sign-in included, translated
  by [AlanCretel](https://github.com/AlanCretel) (#2). It follows the browser or the account's language; the account
  language (profile, setup, invitation) takes `fr`. Mails and What's new stay in English for now.

## 1.10.1 – 2026-12-09

### Added

- Designs from nexdesign in the iPhone and iPad app: `hello` under `/api/app/1` names the feature `designs`. A paired
  device uses the routes of the browser with its own token (`/api/nexdesign/status`, `/api/nexdesign/designs`, the
  small picture, `POST /api/notes/{id}/designs`), the card's picture comes as every attachment.

## 1.10.0 – 2026-12-09

### Added

- **Designs from nexdesign** (module verbinden 0.5.0, `designs.read`): **Design** beside **Board** in the toolbar of a
  note finds a design in nexdesign (the ones changed last, or by name and words on them) with a small picture of its
  first page and puts it at the cursor as a card with picture and name. **Open in nexdesign** opens it, **Refresh**
  takes a new picture (never by itself); a design that is gone or a nexdesign that cannot be reached is said, the last
  picture stays. nexnotes only reads designs.

## 1.9.0 – 2026-12-06

Sign-in and security as in every nex app (shared module konten 1.4.0).

### Added

- **Recovery codes for every second factor**: a passkey alone brings them too, the first passkey along with it when
  the account has none. New codes are confirmed with the password or, for an account without one, by signing in at
  the provider again. Removing the last passkey of an account without an authenticator takes its codes along.
- **A passkey after a provider**: after a provider that is not trusted with the second factor, nexnotes asks for the
  code or the passkey as after the password (`/login?step=code`, `&passkey=1` offers the passkey, `&code=0` hides the
  code field for a passkey alone without recovery codes). A passkey counts as a second factor for the sign-in through
  a provider.

### Changed

- **My account › Security** is built from the shared boxes: password, authenticator app, passkeys (one window to add
  one, a name suggested from the device), recovery codes (shown once, copyable over http too), the devices signed in
  with their address, and a confirmation before signing out everywhere else. The browser's side of passkeys comes from
  the module (`vendor/nexkonten/webauthn`).
- **"Second factor for everybody" counts for accounts without a password too.** Such an account owes a passkey (it
  gets no authenticator app); the page that asks for the factor shows the box Passkeys, whose routes stay open, and the
  first passkey frees it. Spared are a sign-in through a provider trusted with the second factor, and an account
  without a password where no passkey can be added (passkeys switched off, or no public https address entered).
  Paired devices and API keys of an account without a password are spared only when every provider it is linked to
  checks the second factor itself; otherwise they answer `second_factor_required` until it has a passkey.
- Where a provider checks the second factor itself, an account may remove its last factor.
- "These devices still have access" shows an empty list only where the operator made the link.

## 1.8.3 – 2026-12-04

### Fixed

- Replacing the whole text of a note (`PUT /api/v1/notes/{id}/content`, MCP `replace_note`) keeps the order of the
  new text. Before, when the beginning of the note changed, new paragraphs could end up at the end of the note,
  depending on an internal number of the document.

## 1.8.2 – 2026-12-04

### Added

- `POST /api/app/1/notes/{id}/anchors-moved` for the iPhone and iPad app: when a heading is renamed in the app, links
  from other notes follow it, as after the same rename in the browser. Needs the right to write the note. `hello` names
  the feature `anchors_moved`.

## 1.8.1 – 2026-12-04

### Fixed

- Links to notes made in the iPhone and iPad app work like any other: such a note keeps the app's id (16 to 32
  characters of base64url, not a UUID) on the server too, and the server and the browser now know it as the target of
  a link (`#nexnotes-note`). Before, a link to it was a plain address: no note symbol, no opening in the same tab, no
  entry under **Links to this note**, and its text did not follow a new title. Links written before count as soon as
  their note is changed again. The exchange case `notelink` holds such a link now.

## 1.8.0 – 2026-12-04

Links inside a note and between notes. The format of a note (nexnotes-doc 1) is unchanged: both are links as before,
so the published iPhone app reads them.

### Jump links (NOTES-32)

- A link with `href="#<anchor>"` leads to a heading of the same note; anchors are made as GitHub makes them (lower
  case, punctuation dropped, spaces to `-`, `-1`, `-2` for repeats, as github-slugger), counted in text order, the same on the server,
  in the browser and in the iOS exchange cases (`interop/anchor-cases.json`).
- The link dialog lists the headings by level; `#anchor` can be typed as the address. Writing, a click puts the cursor
  and Ctrl/⌘+click or the middle button jumps; read only, a click jumps. A folded section unfolds, the heading lights
  up, **Back** returns to the link. A link to a heading that is gone says so.
- Renaming a heading takes the links to it along, in the same change. Guests of a link, the PDF and Markdown keep the
  jump links.
- Hovering shows where a link leads (`Ctrl + click: …`), and the pointer is a hand while Ctrl/⌘ is held.

### Links between notes (NOTES-33)

- A link to another note is a link mark with `href=<origin>/notes/<id>#nexnotes-note` or
  `…#nexnotes-note=<anchor>`; it is known by the marker and the id, never by the host. Pasting or typing the address
  of a note of this server makes one.
- In the link dialog under **Other note** (search by title, then the whole note or a heading) and by typing `[[` in the
  text (`Title#` lists the headings). Ctrl/⌘+click opens the note in the same tab at the heading, **Back** returns to
  the link; the middle button opens a new tab. A note symbol stands before every such link; its title says when the
  target is in the trash, gone or not visible.
- **Links to this note** below the text: the notes that link here and that the reader may see (50 at most, then
  "and n more"); a click opens one at its link.
- The text of a link follows the target's title and heading: the server rewrites it in the background when a title
  changes (without an author and without notifications), the browser posts renamed headings to
  `POST /api/notes/{id}/anchors-moved`.
- New table `note_links` (source, target, anchor), kept with every change of a note's text. New endpoints for the web
  app: `GET /api/note-links/find`, `GET /api/note-links/targets`, `GET /api/notes/{id}/headings`,
  `GET /api/notes/{id}/backlinks`, `POST /api/notes/{id}/anchors-moved`.
- The ZIP export turns links between exported notes into relative links between the Markdown files; a duplicated
  folder points links between its copied notes to the copies; the guest page and the PDF show them as text.

### Changed

- The link dialog chooses first: **Place in this note**, **Address** or **Other note**, and shows only that part. An
  existing link opens on its own kind.
- The guide has the chapter "Links in and between notes".

## 1.7.0 – 2026-12-03

nexnotes and [nexcanvas](https://github.com/DerKezorm/nexcanvas) read each other (shared module verbinden 0.4.0): boards in notes, notes on boards.
Content flows one way per thing and nothing syncs by itself, so there are no conflicts, duplicates or loops.

### Boards in notes

- **Board** beside **Contact** in the toolbar of a note one may write: the boards nexcanvas lets the connection read
  (`boards.read`, the ones changed last or by words), a picture of the one chosen, **Insert** puts it at the cursor as
  a link card of format 1 (`<nexcanvas>/b/<id>#nexnotes-board=<ms>`, the board's name, its space, site `nexcanvas`).
- The picture is a snapshot in the page's look (light or dark): nexcanvas sends an SVG, the browser draws it, the
  server keeps only pixels drawn anew as an attachment of the note. **Refresh** takes a new one over the connection
  of the one who clicks (with the right to write the note); a board that is gone, nexcanvas out of reach or a board of
  another nexcanvas are said on the card, which keeps the last picture.
- Older readers (the published iPhone app, the guests of a link, the PDF) show it as a link card with its picture.

### Notes on boards

- nexnotes grants `notes.read` under `/api/v1/note-cards` (by words, by repeated `id`, the ones changed last) and
  `/api/v1/note-cards/{id}`: only id, title, plain text, checklist, folder (name, symbol, color), when changed and the
  path that opens it, only in the folders given, never locked notes, attachments, shares or members. The connection's
  token opens nothing else; an API key none of these. A board in such a note is the line `Board: <title>`.

## 1.6.0 – 2026-12-02

Twelve more symbols from the shared kit ui 1.7.0. Your notes are not touched.

- The catalogue has 272 symbols: `apple`, `archive-x`, `book-dashed`, `code-xml`, `database-backup`, `key` (the classic
  key), `layout-dashboard`, `network`, `notepad-text`, `play`, `scan`, `test-tube-diagonal`, each in its group, also in
  `/api/v1`, the `enum` of the MCP tools and the PDF (`export_icons.json`).
- `/api/app/1` gives them to the app of the short names under their lucide names. `key` was nexnotes' round key
  (`key-round`): that app draws the classic key as its round key, and a `key` it sends stays its round key.

## 1.5.0 – 2026-12-02

Symbols and colors are chosen the way every nex app chooses them, from one catalogue of 260 symbols (the shared kit
ui 1.6.0). Stored symbols are renamed to lucide names once, after a backup. Your notes are not touched.

### Symbol and color

- The dialog **Symbol and color** of a folder is the kit's `SymbolColorDialog`: the look on top, the color (the twelve
  folder colors, **No color**, own colors as `#rrggbb` and the ones used last on this browser, kept where they were),
  the symbol with search in the page's language, German and English. Nothing is stored before **Save**; **Cancel**
  leaves everything as it was (before, every click was stored at once and the dialog had **Done** only).
- **New folder**, the smart folder's editor and the symbol before a note's title use the kit's `ColorField` and
  `SymbolPicker`; every symbol is drawn by `SymbolMark`. nexnotes' own picker, color field and symbol lists are gone,
  and so are the names of the symbols in its language files (they come with the kit).
- The marks of nextasks' areas and lists read nextasks' own names through the kit (`symbolFromAppName`).

### Symbol names

- A symbol is stored and spoken as the **lucide name** of the catalogue (`list-checks`, `book-open`, `funnel`). 89 of
  nexnotes' 260 short names were different; two of them (`book`, the open book, and `phone`, the smartphone) are lucide
  names that draw something else. The first start of 1.5.0 renames them in notes, folders and smart folders, once
  (setting `symbol_names`), after a backup of the update kind; a database with nothing to rename is only marked. A
  backup of an older version is renamed at the start that swaps it in.
- `/api/v1`, MCP (`set_note_style`, `set_folder_style`, the `enum` of their `icon`) and the browser take and give
  lucide names only. The guide's folders and notes carry lucide names; the PDF draws them as before
  (`export_icons.json` under the new names).
- The published iPhone app keeps its short names: `/api/app/1` translates what it sends and every `icon` it gets
  (nextasks' names stay nextasks'), unless the app says `X-Nex-Symbols: lucide`; `hello.features` names
  `lucide_symbols` for an app that does.

## 1.4.0 – 2026-12-02

Photos and videos from your own Immich go straight into a note, contacts from nexfolk show with their picture and
details, every code block has a button to copy it, and a folder can be duplicated with everything in it. AI tools read
and change a note's look and whole text. Your notes are not touched.

### From Immich

- **From Immich** beside **Attach** in a note (NOTES-31, the shared module immich 0.1.1): on a laptop the paperclip
  opens a small menu (**Choose files …**, **From Immich …**), on a phone the sheet has **From Immich** next to Photo,
  File and Link. It shows only while your own Immich is connected, and never in a locked note.
- The dialog has the timeline (a month to jump to), **New in Immich** (the last 48 hours), albums and a search, and
  takes several photos and videos at once. Videos show their length; what is larger than the operator's limit per file
  is greyed out with its size and the limit, written whole on two lines, before anything is loaded. Its head (the ways,
  the month, the search) and its foot (how many are chosen, **Cancel**, **Add**) stay in place; only the photos scroll
  between them, on a laptop and on a phone.
- Every file chosen becomes a block at once and comes like an upload: the server fetches the original from Immich and
  keeps it the way of `POST /api/attachments` (place and camera data removed, its view and preview, the limit per
  file and the storage). It is a copy: it stays when you disconnect or delete it in Immich. It keeps its name from
  Immich (`IMG_1234.HEIC`); a photo Immich knows by an id only is named after when it was taken
  (`IMG_20261120_100000.HEIC`).
- Both cards **Immich** show Immich's logo (the service they connect to; see `THIRD-PARTY.md`).
- My account › Connections has the card **Immich**: connect with an API key of your own made in Immich (a link goes
  straight to its key page, the permissions it needs are listed, the key is checked at once and missing permissions are
  named); it shows as which Immich account you are connected, or that Immich does not answer, refused the key or was
  switched off. The key is kept sealed and never shown again.
- Server › Connections has the card **Immich** for the operator: Immich allowed (off on a new server), the one address
  of the Immich of this server, checked when kept (found with its version, not reachable, certificate not trusted), and
  how many accounts connected. Which accounts may use it is the new right **Immich allowed** under Server › Accounts ›
  Manage (konten 1.3.0, on for every account; new column `accounts.immich_allowed`).
- New routes `/api/immich/…` and, for the iPhone app later, `/api/app/1/immich/…` (reading and taking only;
  `hello.features` names `immich`). New table `immich_links`.

### Contacts from nexfolk

- **Contact** beside **Link** in the toolbar of a note you may write (also in the bar above a phone's keyboard;
  Ctrl+Alt+P, on a Mac ⌘+⌥+P) opens a search in your own nexfolk (name, company, mail or
  phone; only the address books you gave nexnotes). A contact goes in **as name** (hover or put the cursor on it for
  picture, name, company, phone and mail; phone and mail can be clicked; Ctrl or ⌘ and a click, or a click in a note
  you only read, opens the contact in nexfolk) or **as card** with its picture.
- The details always come current from nexfolk, read over the connection of whoever put the contact in, for everybody
  who sees the note: members it is shared with (without a nexfolk of their own) and guests of a link (without a way
  into nexfolk). Name and picture stay in the note when nexfolk cannot be reached.
- A copy shows its contacts at once: **Duplicate** of a note, MCP `duplicate_note` and a folder duplicated with its
  notes. A contact pasted into another note shows its details there when whoever pasted it may see it in another note
  (new route `POST /api/notes/{id}/contacts/bind`, asked by the browser after a paste); otherwise it shows only its
  name until whoever put it in opens that note. A copy shows the details only while whoever made it may still see the
  original, so nobody reads a contact they could not see.
- The page of a link for guests waits at most 3 seconds for nexfolk (all contacts together), then shows name and
  picture as the note keeps them.
- No new format: a contact is a link (and a link card) to the contact's page in nexfolk. The published iPhone app and
  older pages show it as a link or a link card and keep it when they save.
- PDF: the card with name and picture as the note keeps them. Markdown, `/api/v1` and MCP `read_note`: the name as a
  link `[Name](…)`, which stays a contact when written back.
- Needs nexfolk with the shared module verbinden 0.3.0 (purpose `cards.read`) and a connection made with one click under
  My account › Connections. New routes `GET /api/contacts/status`, `GET /api/contacts/search`,
  `POST|GET /api/notes/{id}/contacts`, `GET /api/notes/{id}/contacts/{ref}/photo`.

### Copying code

- Every code block has a faint **Copy code** button at its top right. It shows while the pointer is over the block
  (always on a touch screen), copies the block's text exactly as it stands and turns into a tick for a moment. It is
  there in the editor, in notes shared to read, in versions of the history and on the page of a link for guests; never
  in the PDF or on paper. Code inside a sentence has none. The page of a link for guests now carries one small script,
  allowed by its nonce, when the note has a code block; any other page stays without a script.

### Folders

- **Duplicate …** in the menu of a folder (sidebar, folder page, phone) copies it with every folder below it, symbols
  and colors included, beside the original under a new name. With **Copy the notes too** (off unless ticked) the notes
  come along, each with copies of its own attachments, so deleting the copy never touches the original. Locked notes
  stay behind and are counted. The copy is always yours and is shared with nobody, also when the folder was shared
  with you. New routes `POST /api/folders/{id}/duplicate` and `POST /api/app/1/folders/{id}/duplicate`
  (`{"name", "notes"}`); `hello.features` names `folder_copy`.
- A folder somebody shared with you has **Duplicate …** too, beside it under **Shared with me** and at the top of its
  page. The copy lies at the top of your own folders.

### AI tools (MCP)

- `read_note` names the note's symbol, color, paper and `etag`.
- New `replace_note`: the whole text anew on the state `read_note` gave (`etag`). If the note changed since, nothing is
  written and no copy is made: read it again and try once more, as with `PUT /api/v1/notes/{id}/content`. Symbol,
  folder, color, paper and the day it was made stay.
- New `set_note_style`: symbol, color, paper and title of a note.
- New `set_folder_style`: rename one of your folders or give it a symbol and a color.
- New `duplicate_note`: a copy with symbol, color and paper, under a new title and in a folder of your choice; good for
  notes made from a template note.
- The same rights as before: locked notes stay closed, notes shared to read are not written, keys limited to folders
  stay inside them; each new tool has its row under **Rights per tool**.

### Notes

- Writing before, after and between pictures, files, videos, link and contact cards, sketches and recordings: the
  arrow keys and a click beside a block (upper half before it, lower half after it) lead to a line there, or where
  there is none to a honey bar that becomes a line as soon as you type or press Enter (also with a phone's keyboard).
  Enter on a chosen block starts a line after it. Only the editor changes; the format of notes stays as it is.

### Changed

- **Duplicate** of a note takes its color along now, as it did its symbol and paper (and as MCP `duplicate_note` does).
- Shared modules: immich 0.1.1 (new), konten 1.3.0, verbinden 0.3.0.

### Fixed

- Folding or unfolding the list column puts the focus on its button again also when the column is drawn late (a list
  that loads first, a busy machine); before, the focus could stay on the page.
- With nextasks connected, a note opened from a notification marks the changed line again; the mark got lost when the
  note's text was drawn anew.

### Update

Nothing to do: pull the image and start it again. Before the update nexnotes makes a backup. At its first start it adds
the new modules' parts to the database by itself: the column `accounts.immich_allowed` and the tables `immich_links`,
`note_contacts` and `note_contact_notes`; nothing that is there changes. No new environment variables, ports or
paths.

- **Immich** is off from the start. To use it, switch on **Immich allowed** under Settings › Server › Connections,
  card **Immich**, and enter the address of your Immich; every account may use it then, until you take the right
  **Immich allowed** under Server › Accounts › Manage. Each person connects with an API key of their own.
- **Contacts** need nexfolk 0.4.0 or later (with the shared module verbinden 0.3.0) and its address under Server ›
  Connections › Other nex apps; each person then connects once under My account › Connections.
- The published iPhone app keeps working unchanged; it shows a contact as a link or a link card and keeps it when it
  saves.

## 1.3.0 – 2026-12-02

Sharing looks and works like in every nex app (the shared module teilen 0.1.3). What was shared stays shared. Mails
about your account come in your language.

### Sharing

- **Share …** of a note or folder shows every account of the server with picture and name; the search narrows them by
  name or finds one by the whole email address. Choose **Read** or **Edit**, then tap the person; **Has access** lists
  the owner and everybody else with their right. Every change counts at once.
- Nobody's email address is shown to others any more, also not on the routes of before (`email` stays, empty).
- A new share mails the person, in their language, with a button to the note or folder. The mail is on from the start;
  each account switches it off under My account › Notifications (**When somebody shares something with you**);
  sharing happens all the same. New route `PUT /api/me/share-mail` `{"on"}`, `share_mail` in `/api/auth/me`.
- The read link is the dialog's **Link for guests**: its token is kept sealed, so the same address can be copied again;
  it holds until revoked or until a chosen day, and its page names no last day when it holds until revoked. Links
  made before keep their address; **New address** replaces one that cannot be shown. The list under My account ›
  Security and the operator's switch are called **Links for guests**.
- Leaving a note or folder that is in the trash works again.
- New people are no longer invited from the dialog; it points to Settings › Server › Accounts.
- New routes `/api/sharing/…` and `/api/app/1/sharing/…` (`hello.features` names `shares`). The routes of before
  (`/api/shares/…`, `/api/notes/{id}/read-link`, `/api/read-links`, the same under `/api/app/1`) keep their answers,
  `write` included; `/api/v1` and MCP still say `write`. The level `write` is stored as `edit` from this version on.

### Mails in your language

- The account keeps the language of the browser it last came with (setup, invitation, every sign-in). Mails about
  the account (new sign-in, new password, new device, a share) go out in the account's own language, else its
  browser's, else the operator's, else the operator's browser's, else English.
- The field Language in the profile shows the language the account keeps, with **As the browser** as the first
  choice.
- An invitation mail goes out in the inviter's own language, then the language of the page, then the inviter's
  browser's, then the operator's.

### Also

- The search field of the search and of the symbol picker is the one of every nex app: an X empties it and keeps the
  focus, Escape empties it too, a second Escape leaves the search.
- A language added under Server › General › Languages now also translates the cards every nex app shares (devices,
  keys, log, backup, mail, connections, updates …), and the template to download carries their words under
  `_module`.
- Shared modules: konten 1.2.0, post 1.2.1, teilen 0.1.3, ui 1.5.0, sprachen 1.1.0, geraete 0.1.8, log 1.0.1,
  mcp 1.1.6, schluessel 1.2.2, sicherung 1.0.6, updates 0.1.5, verbinden 0.2.2.

## 1.2.0 – 2026-11-27

nexnotes now connects with your other nex apps in one click, works with AI tools the same way as every nex app, and
its settings are laid out like those of the other nex apps. Your notes are not touched.

### Connect nex apps

Under **My account › Connections**, each app nexnotes works with has a card of its own: **nextasks**, **nexlore**
and **nextime**. Click **Connect with …**, agree once in the other app, and you are back, connected. No key
to make, copy and paste. The page where you agree says in plain words what each app may do (for example "Create and
change tasks") and shows the account you are signed in with. Each app may only do what the connection is for, nothing
more. The card shows since when you are connected, when the connection was last used and what it allows, with
**Disconnect**, which ends it on both sides (**End access** where only the other app uses nexnotes, as nextime does);
**Check now** appears while the other app cannot be reached.

- **nextasks: now connected with one click.** Everything you did with a key works the same way over the new
  connection: put the cursor in a line or select several and send them with **To nextasks** in the head of the note
  (each line becomes a task, with a list and an optional due date, and keeps a mark that leads to it); **As a nextasks
  task** in the bar at selected text; **As a nextasks task** in a note's menu turns the whole note into one task (the
  title becomes the task, the text its notes, and the task leads back to the note). You still choose which areas and
  lists nexnotes may use and which list comes first. A connection you made with a key keeps working until you
  connect with one click: the new connection replaces it.
- **nexlore, new:** **To nexlore** in a note's menu puts the note into a space of nexlore you pick, with its title and
  text. The note stays here as it is. Notes in the vault are never sent.
- **nextime, new:** in nextime, **Note in nexnotes** in an event's panel makes a note in your nexnotes inbox with the
  event's title, its time, place and notes. Clicking it again for the same event finds the note made before. nextime
  may only add notes; it reads nothing of yours.
- **The operator sets the other apps up once**, under **Server › Connections › Other nex apps**: the address of each app,
  and whether nexnotes may reach apps in the local network (**Connections into the local network**). After that every
  account only clicks. nexnotes checks each address when you save it. When another nex app connects, it suggests the
  addresses it knows; you take one over with a click. Connections can be switched off for everybody there; nothing is
  deleted. When something goes wrong in the other app, you come back to your card and read there what happened.

### iPhone, iPad and Mac

- **Your devices in one place**, under **My account › Connections › Devices**: every iPhone, iPad and Mac with the
  nexnotes app and when it last checked in. Rename a device, disconnect one or all at once, and connect a new one
  with **Connect iPhone or iPad** (QR code).
- **Notifications per device** under My account › Notifications: which notifications each device gets.
- **A mail when a device is added**, as for a sign-in from a new browser (unless you switched that mail off).
- The published iPhone and iPad app keeps working unchanged. The code to type in below the QR code, and model and
  app version in the list, need a coming version of the app.

### AI tools (MCP)

- **MCP keys by hand again**, read only or read and write, and limited to folders, under My account › Connections ›
  AI tools (MCP). A program that connects itself can be limited to folders too.
- **Rights per tool**: for every key and every program, allow a tool, ask first, or deny it. What asks waits under
  **Waiting requests** for your answer (24 hours), and your browsers get a notification that a program is waiting
  for your yes, in your language and with the note's title and the folder's name.
- New API keys no longer offer "Also for AI tools (MCP)". Older keys with it keep working; there it can only be
  switched off. Scripts that make keys over the API with `mcp: true` work as before.
- MCP starts switched off on a new installation. An installation that had it keeps it on.
- Connecting programs is stricter: a program may only name return addresses with a plain host name or an IP
  address, and a request you allow runs exactly as it was asked, or not at all.

### Settings like in every nex app

- **Areas with an address of their own**: My account (Profile, Security, Appearance, Notifications, Connections) and
  Server for the operator, with Connections of its own for the other nex apps and the interfaces. On a phone the list
  of the areas comes first.
- **Light or dark belongs to your account** and follows you to every device; "As the system" follows each device.
- **API keys and AI tools (MCP)** are cards of their own under My account › Connections: make a key with folders and
  an end date, see it once, edit or revoke it.
- **Notifications** under My account › Notifications: which way your notifications come, this browser on or off with
  a test notification, your other browsers (remove one), the iPhone and iPad app, and per device which
  notifications it gets.
- **Install on this device** is always under My account › Connections: the button where the browser offers it,
  otherwise how it is done in your browser.
- **Ready for the internet?** under Server › Sign-in: each time you open the page, nexnotes checks its address, the
  second factor, the protection against guessing, cookies and the proxy.
- **Storage for new accounts** under Server › General › Limits: the limit every new account starts with.
- **Backups** under Server › Storage and backups at a time of day you choose, now also every month. "Back up now"
  asks first and takes an optional note, shown with the backup in the list.
- **Own languages** under Server › General › Languages: upload a language file and download a template. Files are
  checked more strictly, and a broken one says why.
- **What's new**: after an update a notice at the top says what is new; Settings › About nexnotes shows it again
  at any time.
- **Updates**: a new installation asks once at setup whether nexnotes may look for new versions. Only the operator
  sees whether a newer version is out and switches the check; members see their own version. nexnotes asks when an
  operator opens Settings › About nexnotes, at most once a day; in the background only while the check is on and a
  device of an operator wants notices of new versions, then at most once a day. The question goes out without the
  version of this server.

### Changed

- Sign-in providers, authentik in one step and the mail server are under Server › Sign-in and Server › Mail, laid out
  as in the other nex apps. The test mail carries nexnotes' logo.
- The switches for the API and MCP are under Server › Connections › Interfaces.
- The operator's account list has one row per account with **Manage**. A key the operator blocked can be unblocked
  again.
- A blocked or deleted account's own API and MCP keys and its paired devices rest and work again once it is back,
  without connecting anew; connected AI tools are disconnected. A device not used for a year is disconnected.
- Every signed-in account sees the profile pictures of the others, as in every nex app.
- Mails about your account go out at once instead of within a minute.
- A new email address shows "Address not confirmed yet" with a link to send, until you confirm it.
- Dates and times read the same way everywhere in the settings.

### Fixed

- **Menus stay on screen**: the menu of a note low in the list, and every other menu (also those of the selection
  bar and the search filters), opens upward or moves up instead of running off the window. The choice of paper
  shows two by two with a small preview, and the colours of a note's menu wrap on a phone, so no menu scrolls
  sideways.
- The settings no longer show an empty strip and a second scroll bar below the page.
- nexnotes starts again in a container with all capabilities dropped (`cap_drop: ALL`); the check of the data folder
  stopped every start there.

### For the operator

- **Nothing to do for an update.** Before it changes anything, nexnotes makes a backup named "before 1.2.0". Every
  API key, MCP key and older nexdeck card key keeps working, paired devices stay connected and the published
  iPhone app keeps working unchanged, a connection to nextasks
  made with a key keeps working, backups stay readable, and the old addresses of the settings lead to their new
  place. No new environment variables, ports or paths.
- **Interface change:** turning "Require a second factor of everybody" off asks for your password once more, on the
  page and in the API: `PUT /api/settings` with `"two_factor_required": false` now needs `"current_password"` (else
  401 `wrong_password`), as does the new `PUT /api/server/sign-in` with `"factor_required": false`.
- To connect apps in one click, enter their addresses once under Server › Connections › Other nex apps. Apps in your
  local network (LAN, VPN) also need **Connections into the local network** there.
- The iPhone app has two switches under Server › Connections › Interfaces: **Allow the iPhone app** and **Connect new
  devices** (both on). Server › Accounts › Manage shows how many devices an account has and when they last checked
  in, and disconnects them.

## 1.1.0 – 2026-11-25

Accounts, sign-in and mail are built anew, the same way as in the other nex apps. Your notes are not touched.

### Added

- **A username of your own.** You choose it when you set nexnotes up or accept an invitation, and you can change it
  later in your profile.
- **Sign in with your username or your email address.**
- **Passkeys**: sign in with your fingerprint, your face or your device's PIN, without a password. A passkey also
  counts as the second step after the password.
- **"Stay signed in"** on the sign-in page. Without it, nexnotes signs you out when the browser closes, after
  12 hours at the latest.
- **Your signed-in devices** under Security: where you are signed in, with a sign-out for each one or for all others
  at once.
- **Forgot your password?** nexnotes mails you a link, when the server can send mail.
- **A mail when your account signs in somewhere new** (you can switch it off).
- **A new email address counts once you confirm it** with the link nexnotes mails to it (when the server can send
  mail).
- **A profile picture from your sign-in provider**, as long as you have not set one yourself.
- **Operator tools**: rename accounts, change display names and remove addresses in the account list, which also
  marks addresses that two accounts share. A password link for an account can go out by mail. The mail settings take
  a sender name, warn about a connection without encryption and show how the last mail went. Passkeys can be
  switched off for the whole server.

### Changed

- The account pages (profile, security, setup, invitation, sign-in) have a new, calmer layout.
- Wrong passwords and codes slow down whoever guesses at every door: after five failed tries, the next one has to
  wait.
- Mails that cannot be sent at once are tried again later.
- Display names are unique.
- New authenticators come with ten recovery codes instead of eight.

### For the operator

- **Nothing to do for an update.** Everybody stays signed in, paired devices and API tokens keep working, and
  everybody who signed in with their email address keeps doing so. The one exception: an address that two accounts
  share signs neither of them in; they use their username, and the account list shows which ones.
- **The setup code is only for a new server without any account.** A running installation never asks for it. A code
  you set yourself in `NEXNOTES_SETUP_TOKEN` needs at least 16 characters; a shorter one is ignored, and the log says
  so.
- **When the second factor locks people out**, set `NEXNOTES_SECOND_FACTOR_OFF=true` and restart: nobody is asked
  for a second factor until you remove it again. The log warns while it is set.
- **When the operator has lost the password**,
  `docker exec -u nexnotes nexnotes python -m app.emergency reset-link <username or email>` prints a link to set a
  new one.

## 1.0.1 – 2026-11-24

The first published image.

### Fixed

- The arm64 image takes the SQLite that comes with it, not Debian's older one (the image of 1.0.0 did not build).

## 1.0.0 – 2026-11-24

The first release.

### Added

- **Notes** with a title first, formatting by toolbar, by Markdown as you type or by a bar at selected text:
  headings that fold, an outline, checklists that move what is done to the bottom, tables, code, highlights, links
  as cards, a paper and a symbol per note.
- **Editing together, live** (Yjs): everybody with access writes at the same time and sees the others' cursors.
- **Inbox, folders and subfolders** with symbol and colour, `#tags` in the text, pins and colours, and **smart
  folders** from conditions (text, tag, folder, period, open checklists, attachment, colour, shared).
- **Four list styles** (list, cards, compact, tiles) with hints (checklists, attachments, tags) switched on and off
  one by one, sorting and date groups per folder.
- **Tabs** (Alt-click opens a new one) and **two notes side by side**; the sidebar and the list fold away.
- **Search** over titles, text, tags and recognised text, with Ctrl+K.
- **Attachments**: pictures in three sizes, PDFs to leaf through, videos, a gallery of every attachment; **text
  recognition** with Tesseract in nine languages; sketches and recordings from the iOS app shown in the browser.
- **Sharing** notes and folders with other accounts, to read or to write, and **read links** with a last day.
- **Notifications** for shared notes and folders, by Web Push and to the iOS app.
- **The vault**: notes encrypted end to end on the device.
- **History** of every note with its authors, **trash** for 90 days.
- **Export** as Markdown, as a ZIP with attachments, or as a PDF set with Typst; a folder or everything in the
  background.
- **nextasks**: send lines and checklists as tasks. **nexdeck**: a card with pinned notes or a checklist.
- **API** under `/api/v1` with API tokens per account and a description at `/api/v1/docs`; **MCP** at `/api/mcp`
  with a key or by OAuth.
- **On the phone**: one view at a time, installable as a web app, the Android share menu leads into the inbox.
- **A guide** in English and German as the first content of every account.
- **Accounts** by invitation, a second factor (TOTP), sign-in with any number of OpenID Connect providers,
  one-step setup for authentik.
- **For the operator**: backups every night and before every update, upload and restore, a log in four levels, a
  storage overview, mail for invitations and password resets.
- **Languages**: English and German, and your own as JSON files.
