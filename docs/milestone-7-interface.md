# Milestone 7: Interface

## What was built

- Sign-up and login pages
- A page to paste a GitHub link, with progress while the code is indexed
- A chat that shows answers as they are written, and saved chats in a sidebar
- **Clickable citations**: a number opens the file, scrolled to the cited lines, which are highlighted
- Light and dark themes, and a layout for phones

| File in `frontend/src` | Job |
|---|---|
| `App.tsx` | Decides what to show: waiting, login or the app |
| `Workspace.tsx` | Sidebar with saved chats, and the current page |
| `Home.tsx` | Adding a repository |
| `ChatPage.tsx` | Progress, asking and the conversation |
| `Answer.tsx`, `markCitations.ts` | Shows an answer safely, with citation buttons |
| `CodePanel.tsx` | The cited file |
| `api.ts` | Every request, including reading the answer stream |

Two API routes were added: `GET /api/repositories` lists what is ready to ask about, and `GET /api/repositories/{id}/file` returns a file as it was indexed.

## Decisions

**Why show the stored file and not GitHub's?** Line numbers are only right for the exact version that was indexed. The GitHub link points at that same commit.

**Why aren't links in answers clickable?** A hostile repository could talk the model into writing "Log in again" with a link to a fake page. Links appear as text, with their address.

**Why no images in answers?** Loading an image tells its server who is reading, and its address could carry text from the chat. Images are dropped.

**Why turn `[[cite:1]]` into a button after parsing the Markdown?** Replacing it in the raw text would break when a marker sits inside `code`. Working on the parsed answer handles both.

**Why `fetch` and not `EventSource` for the stream?** `EventSource` can only send GET requests, and a question is sent with POST. Reading the stream by hand takes about 20 lines.

**Why no router or state library?** There are three pages. The part of the address after `#` picks one, so refresh, bookmarks and the back button work.

**Why is an unfinished answer kept apart from the saved messages?** It can still fail. It joins the conversation only when the server says it is done, so the screen matches what was saved.

**Why no code colouring?** The highlighted lines are what matters, and it would add a library. It can be added later.

## Problems found by trying it

- **The code font joined `->` into an arrow symbol**, which showed code that isn't in the file. Joined characters are now off.
- **On a phone, the example pushed the login form down the page.** It is hidden there.

## Checks

- 33 interface tests, including nine hostile answers and a stream cut into packets as small as one byte
- A real question in a browser, on `pallets/itsdangerous`: the citation opened and highlighted the right lines
- Desktop dark and phone light, with no sideways scrolling

## Known gaps

- Leaving the page while an answer is being written loses it.
- Very long files (up to 200 KB) are drawn all at once, which could be slow on an old phone.

## Interview questions to practise

1. **How do you prevent XSS in the answers?** React escapes text, the Markdown library drops HTML, and links and images are disabled. Tests feed it hostile answers and check that nothing active appears.
2. **How does the stream reader handle packets?** A packet can hold several events or half of one, or even half a character. The text decoder joins split characters, and the reader keeps any unfinished event until the rest arrives.
3. **What if the connection drops midway?** Every answer must end with a `done` or `error` event. If neither arrives, the page says the answer is incomplete and offers to ask again.
4. **Why does the page poll for progress?** Indexing takes minutes and changes slowly. A request every 2.5 seconds is simple and survives a server restart.
5. **What happens when a login expires?** The server replies 401, and any page that gets one returns to the login form.
6. **How is it accessible?** Every button and field has a name, citations read as "Source 1: file, lines 2 to 3", Escape closes the code, and focus returns to where it was.
