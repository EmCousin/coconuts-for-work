// The layouts of a space as the app reads them (backend/coconut/space_settings.py). The space sets what its people
// see: a few layouts with a name, each a whole arrangement of the app (the tabs of the bar in their order, or the one
// bar), and one of them the default. The only choice of a member is which of them to use (`layout` of the member's own
// file). This module has no state and reads no other module, so a script can check it alone.

// A tab of the bar: a page of the Library by its key, or Chat, the list of the chats (`key` is '' there).
export interface BarTab { kind: 'page' | 'chat'; name: string; symbol: string; key: string }
export interface SpaceLayout { id: string; name: string; oneBar: boolean; tabs: BarTab[] }
// `layout` is the ID of the layout of this member. `given` is false when the Mac gave no layouts (a Mac of before
// them): then there is one layout, made from what the Mac gave, and no choice.
export interface SpaceLayouts { layouts: SpaceLayout[]; default: string; layout: string; given: boolean }
// The fields of the member's own file that say which layout the member has.
export interface OwnLayout { version?: number; oneBar?: boolean; layout?: string }

// A layout has at most this many tabs: the app has this many routes for page tabs (`routes nav` of app.contract), and
// the service refuses more (MAX_TABS).
export const MAX_TABS = 12;
export const LAYOUT_ID = /^[a-z0-9][a-z0-9-]{0,31}$/;
const PAGE_KEY = /^[a-z0-9][a-z0-9-]{0,63}$/;
const ONE_BAR = 'one-bar';
const chat = (): BarTab => ({ kind: 'chat', name: 'Chat', symbol: '', key: '' });
const filed = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);
// The lines of the bar join the fields with a tab character, so a name and a symbol keep none.
const nameOf = (value: unknown): string => (typeof value === 'string' ? value.trim().replace(/\s+/g, ' ') : '');
const symbolOf = (value: unknown): string => (typeof value === 'string' ? value.replace(/\s+/g, '') : '');

// The page tabs of a file of before the layouts: each `{name, symbol, key}`, in order. The list counts only when every
// entry has a name and a key, so the `tabs` of a still older file (with `blocks` and no `key`) does nothing.
export const pageTabsOf = (value: unknown): BarTab[] | undefined => {
  const tabs = Array.isArray(value) ? value.filter(filed) : [];
  if (!Array.isArray(value) || tabs.length !== value.length || tabs.some((t) => nameOf(t.name) === '' || typeof t.key !== 'string' || !PAGE_KEY.test(t.key))) return undefined;
  return tabs.map((t) => ({ kind: 'page', name: nameOf(t.name), symbol: symbolOf(t.symbol), key: String(t.key) }));
};

// One tab of a layout, or undefined for an entry that is no tab. An entry without a `kind` is a page.
const tabOf = (value: unknown): BarTab | undefined => {
  if (!filed(value)) return undefined;
  const kind = value.kind ?? 'page';
  if (kind === 'chat') return 'key' in value ? undefined : { kind, name: nameOf(value.name) || 'Chat', symbol: symbolOf(value.symbol), key: '' };
  if (kind !== 'page' || nameOf(value.name) === '' || typeof value.key !== 'string' || !PAGE_KEY.test(value.key)) return undefined;
  return { kind, name: nameOf(value.name), symbol: symbolOf(value.symbol), key: value.key };
};
// The tabs of a layout: each valid entry once (a page by its key, and Chat), at most MAX_TABS. Chat is a tab like each
// other: where the list has it, or not there. A list where no entry has a `kind` is of before the layouts, when Chat
// was always the last tab: it gets Chat last, as the service gives it (tabs_of).
export const barTabsOf = (value: unknown): BarTab[] => {
  const entries = Array.isArray(value) ? value : [];
  const seen = new Set<string>();
  let tabs = entries.flatMap((entry) => {
    const tab = tabOf(entry);
    const mark = tab ? tab.key || 'kind:chat' : '';
    if (!tab || seen.has(mark)) return [];
    seen.add(mark);
    return [tab];
  });
  if (!entries.some((entry) => filed(entry) && 'kind' in entry)) tabs = [...tabs.slice(0, MAX_TABS - 1), chat()];
  return tabs.slice(0, MAX_TABS);
};

// The layouts of a list: each valid one once by its ID. The one bar has no tabs.
const layoutsOf = (value: unknown): SpaceLayout[] => {
  const seen = new Set<string>();
  return (Array.isArray(value) ? value : []).flatMap((item) => {
    if (!filed(item) || typeof item.id !== 'string' || !LAYOUT_ID.test(item.id) || seen.has(item.id)) return [];
    seen.add(item.id);
    const oneBar = item.oneBar === true;
    const tabs = oneBar ? [] : barTabsOf(item.tabs);
    // The service gives no tab bar without a tab. A list of a hand that has none is Chat alone.
    return [{ id: item.id, name: nameOf(item.name) || item.id, oneBar, tabs: oneBar || tabs.length > 0 ? tabs : [chat()] }];
  });
};

// The ID of the layout of a member with the own file `own`, as the service finds it (member_layout): the `layout` of
// the file when it names a layout of the space; the one bar of before the layouts (`oneBar` of a file of version 2
// with no `layout`) while the space has a layout "one-bar" with the one bar; else the default.
export const memberLayoutOf = (layouts: SpaceLayout[], fallback: string, own: OwnLayout): string => {
  if (typeof own.layout === 'string' && layouts.some((l) => l.id === own.layout)) return own.layout;
  if (own.layout === undefined && own.oneBar === true && own.version === 2 && layouts.some((l) => l.id === ONE_BAR && l.oneBar)) return ONE_BAR;
  return fallback;
};

// What `space` of the answer of GET /v1/arrangement says, for a member with the own file `own`.
// A Mac with the layouts gives `{layouts, default, layout}`: the layout of the member is the one that the Mac names,
// and the app finds it itself only when the answer names none (the fixture, which has no service).
// A Mac of before the layouts gives `{tabs}` or null: one layout, with those page tabs (the starter tabs for an answer
// without a valid list, as the app of before showed) and Chat last, and the one bar when the own file has it.
export const spaceLayoutsOf = (space: unknown, own: OwnLayout, starter: unknown): SpaceLayouts => {
  const s = filed(space) ? space : {};
  const layouts = layoutsOf(s.layouts);
  if (layouts.length === 0) {
    const pages = (pageTabsOf(s.tabs) ?? pageTabsOf(starter) ?? []).filter((t, i, all) => all.findIndex((o) => o.key === t.key) === i);
    const oneBar = own.version === 2 && own.oneBar === true;
    return { layouts: [{ id: 'default', name: 'Default', oneBar, tabs: oneBar ? [] : [...pages.slice(0, MAX_TABS - 1), chat()] }], default: 'default', layout: 'default', given: false };
  }
  const fallback = typeof s.default === 'string' && layouts.some((l) => l.id === s.default) ? s.default : layouts[0].id;
  const named = typeof s.layout === 'string' && layouts.some((l) => l.id === s.layout) ? s.layout : undefined;
  return { layouts, default: fallback, layout: named ?? memberLayoutOf(layouts, fallback, own), given: true };
};

// One tab as a line of the bar (Layout.tabs of shapes.contract): name, symbol, key and kind apart by a tab.
export const lineOf = (tab: BarTab): string => [tab.name, tab.symbol, tab.key, tab.kind].join('\t');
// What a layout shows, in a few words, for its row in Settings.
export const wordsOf = (layout: SpaceLayout): string => (layout.oneBar ? 'One bar' : layout.tabs.map((t) => t.name).join(', '));

// MARK: What another member sees (backend/coconut/member_prefs.py and view_as.py)

// A member of the space, for the row of People in Settings: `layout` is the quiet line of the row, the layout of the
// member and how many pages the member pinned ("Support desk · chosen · 2 pins").
export interface SpacePerson { id: string; name: string; layout: string }
// A chat of the viewed member: a private one has no name, and `at` is the time of its last change (ms of the epoch).
export interface ViewChat { name: string; private: boolean; at: number }
export interface ViewPage { id: string; key: string; title: string; pinned: boolean }
// What a member sees: the bar as lines (`lineOf`; none for the one bar), for each line the page that its tab shows
// (the ID of the page with that key, else the key, '' for Chat), the quiet lines on the layout, the text size and the
// pins, the pages with the pinned ones first, and the chats, the newest first. `error` says why there is no view.
export interface MemberView { id: string; name: string; error: string; oneBar: boolean; tabs: string[]; pageIds: string[]; lines: string[]; pages: ViewPage[]; chats: ViewChat[] }

const wordOf = (value: unknown): string => (typeof value === 'string' ? value : '');
// The layout of a member in a few words, for the row of People: "Support desk · chosen", "Default · the company’s
// default", "Support desk · set by the company" (the operator of the Mac placed the member on it), or the name alone
// for the one bar of before the layouts. A `by` that this app does not know (a Mac that is newer than the app) is the
// name alone too: the app says nothing that it does not know.
const layoutWords = (layout: unknown): string => {
  const l = filed(layout) ? layout : {};
  const name = nameOf(l.name) || wordOf(l.id) || 'Default';
  return l.by === 'choice' ? `${name} · chosen` : l.by === 'default' ? `${name} · the company’s default` : l.by === 'company' ? `${name} · set by the company` : name;
};
// How many pages a member pinned, after the layout in the row of People: " · 1 pin", " · 3 pins", or nothing for no
// pin and for a Mac that gives a phone no pins (before 2026-12-14). The view of the member names the pages.
const pinWords = (pins: unknown): string => {
  const count = Array.isArray(pins) ? new Set(pins.filter((p) => typeof p === 'string' && p !== '')).size : 0;
  return count === 0 ? '' : count === 1 ? ' · 1 pin' : ` · ${count} pins`;
};

// The other members of the answer of GET /v1/team/rooms/<space>/prefs, in its order: each with an ID and a name, and
// not the reader, whom the answer lists too (`me` is the reader's member ID, or `myName` the name where the Mac gave no ID).
export const peopleOf = (answer: unknown, me: string, myName: string): SpacePerson[] => {
  const members = filed(answer) && Array.isArray(answer.members) ? answer.members.filter(filed) : [];
  return members.flatMap((m) => {
    const id = wordOf(m.member), name = nameOf(m.name);
    if (id === '' || name === '' || (me !== '' ? id === me : name === myName)) return [];
    return [{ id, name, layout: `${layoutWords(m.layout)}${pinWords(m.pins)}` }];
  });
};

// No view, and why.
export const noView = (id: string, name: string, error: string): MemberView => ({ id, name, error, oneBar: false, tabs: [], pageIds: [], lines: [], pages: [], chats: [] });

// The answer of GET /v1/team/rooms/<space>/view-as/<member> as the screen draws it. `timeOf` gives the time of a chat
// in ms. A private chat keeps no name here, whatever the answer has.
export const viewOf = (answer: unknown, id: string, timeOf: (at: unknown) => number): MemberView => {
  const a = filed(answer) ? answer : {};
  const name = nameOf(a.name);
  const layout = filed(a.layout) ? a.layout : {};
  const oneBar = layout.oneBar === true;
  const bar = oneBar ? [] : barTabsOf(layout.tabs);
  const listed = (Array.isArray(a.pages) ? a.pages.filter(filed) : []).flatMap((p): ViewPage[] => (wordOf(p.id) === '' ? [] : [{ id: wordOf(p.id), key: wordOf(p.key), title: nameOf(p.title) || wordOf(p.key) || 'Page', pinned: p.pinned === true }]));
  const pages = [...listed.filter((p) => p.pinned), ...listed.filter((p) => !p.pinned)];
  const chats = (Array.isArray(a.chats) ? a.chats.filter(filed) : []).map((c): ViewChat => {
    const open = c.private === false && nameOf(c.name) !== '';
    return { name: open ? nameOf(c.name) : '', private: !open, at: timeOf(c.at) };
  });
  const text = filed(a.text) ? wordOf(a.text.value) : '';
  const layoutName = nameOf(layout.name) || wordOf(layout.id) || 'Default';
  // Where the layout comes from. Only the one bar of before the layouts is "from before the layouts"; a `by` that this
  // app does not know says nothing, so no person reads a wrong sentence about a member.
  const by = layout.by === 'choice' ? `chosen by ${name}` : layout.by === 'default' ? 'the company’s default' : layout.by === 'company' ? 'set by the company' : layout.by === 'one_bar' ? 'from before the layouts' : '';
  const pinned = pages.filter((p) => p.pinned).map((p) => p.title);
  const lines = [`Layout: ${layoutName}${by === '' ? '' : `, ${by}`}`, ...(text !== '' && text !== 'normal' ? [`Text size: ${text}`] : []), ...(pinned.length > 0 ? [`Pinned: ${pinned.join(', ')}`] : [])];
  return { id, name, error: '', oneBar, tabs: bar.map(lineOf), pageIds: bar.map((t) => (t.kind === 'chat' ? '' : pages.find((p) => p.key === t.key)?.id ?? t.key)), lines, pages, chats: chats.sort((x, y) => y.at - x.at) };
};
