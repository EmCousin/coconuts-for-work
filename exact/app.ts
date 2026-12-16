// The data module of Coconuts on Exact. Paired with a Mac, it answers the screens from the state of the Mac's Coconuts,
// read through the relay with the tunnel of the Mac (tunnel.ts, tunnel/, docs/relay-transport.md), and sends messages
// with their files, stops and reads back to it. Before a pairing it shows a pairing code and nothing else.
//
// The fixture. The tests have no Mac. A build with COCONUT_FIXTURE=1 (`bun exact.mjs test` and `verify` set it) answers
// them from preview.json, a copy of a preview fixture, and the Acme space of its space preview
// (team-preview.json), in memory until the app launches again. A build for a person has no such setting, so `FIXTURE`
// is false there and no screen reads the fixture (docs/exact.md, "The fixture of the tests").
//
// The connection. The relay takes a socket without headers only with a socket ticket (`prepare` asks for it over
// HTTPS), so `socket` opens a stream resource with `?ticket=`. Its mapper only queues the bytes that come and wakes the
// answer that waits for them: the Noise handshake and the frames run in answers (`sync`, the writes), which pause
// between steps so each turn stays inside its time budget. A waiting answer goes on when another answer is asked, so
// `deliver` is asked for each event of the socket. Each connection is one round: a closed socket or an error starts the
// next round with a new ticket and a new handshake. The first read takes the Mac's whole state; each read after it
// waits on the Mac for the next change (`updates?wait=20`) and merges it, while writes go beside it on the same socket.
//
// Time. A data module reads no clock. A time of the fixture is in milliseconds from the launch (its history is
// negative: the fixture moves its server_time to the launch, as PreviewStateFixture.decode does), and a source adds the
// launch (`zero`, the contract's `time.epochAtZero`). A state of the Mac is in milliseconds from its server_time, which
// is its `zero`. So the screens hold times since 1970.
import type { Answer, Database, NativeModule, Result, Sources, Storage, StreamEvent, StreamSocket, Store } from './app.contract.d.ts';
import { attest, resetAttestation } from '@exact/attestation';
import { showNotification } from '@exact/notifications';
import { openNotification } from './push-envelope.ts';
import { noPause, random, type Pause } from './crypto.ts';
import { elementOf, matchLocally } from './layout-map.ts';
import { LAYOUT_ID, lineOf, noView, pageTabsOf, peopleOf, spaceLayoutsOf, viewOf, wordsOf, type SpaceLayouts } from './space-layouts.ts';
import { dropRoute, pushFault, registerPush, relayOrDirect, unregisterPush, type PushConfig, type PushEnvironment, type PushSubscription, type RelayRoute } from './push.ts';
import {
  MAX_PAYLOAD, PATIENCE, clientToken, connect, fromBase64Url, newBox, newKeys, openBox, pairingPsk, parseSetup, relayTicket, text, toBase64Url, utf8,
  type Box, type Keys, type Link, type Reply, type Setup, type Tunnel,
} from './tunnel.ts';
import preview from './preview.json';
import fixtureSpace from './team-preview.json';
import starterLayout from './starter-layout.json';
import PULL_QUERY from './github-pull-query.json';

// Whether this build answers the tests from the fixture: a setting of the build (app.json `env`), not of a launch.
const FIXTURE = import.meta.env.COCONUT_FIXTURE ?? '';
const LOCAL_BUILD = import.meta.env.COCONUT_LOCAL ?? '';
const LOCAL = LOCAL_BUILD === '1' && FIXTURE !== '1';
const LOCAL_ORIGIN = 'http://127.0.0.1:8970';
const LOCAL_SESSION = 'coconut-local-session';
let localSession = '';
const localFetch = (path: string, options: RequestInit & { exactTimeout?: number } = {}): Promise<Response> => fetch(`${LOCAL_ORIGIN}/local${path}`, {
  ...options,
  headers: { ...options.headers, 'X-Coconuts-Local': localSession },
});
// The cases of the fixture: a test asks for one with `stored fixtureCase "<name>"`, and the fixture then answers as a
// Mac does there. No screen sets the case, and an answer of a Mac never reads it.
const FIXTURE_CASES = {
  // The read of the layout fails: the phone keeps its copy.
  layoutUnread: 'layout-unread',
  // The write of the layout that the member chose fails.
  layoutRefused: 'layout-refused',
  // A Mac of before the layouts: it gives the page tabs alone, so the company has one layout.
  oneLayout: 'one-layout',
  // A Mac of before the list of the members.
  noPeople: 'no-people',
  // A company with nothing yet: no chat, no page and no turn of an agent.
  empty: 'empty',
  // The operator of the Mac placed Leo on his layout (`by: "company"`), and the Mac says of Ines a `by` that this app
  // does not know, as a Mac that is newer than the app would.
  placed: 'placed',
  // No page loads.
  pageUnloaded: 'page-unloaded',
  // The Keychain does not say whether this phone is paired.
  keychainUnread: 'keychain-unread',
};
// The relay of the company that built this app, for requests and for sockets. A pairing setup that names another relay
// is refused, because the grants name this one, and another relay is another binary. These two lines hold the example
// company: scripts/exact-own-id.sh builds with the relay of the company file (docs/company.md). Exact takes only a
// literal in a grant, so the two stay text here, in double quotes, which is how scripts/company.py finds them.
const RELAY = "https://coconuts-relay.acme.example";
const RELAY_SOCKET = "wss://coconuts-relay.acme.example";
const SAVED = 'coconut-pairing';
// The phone's routing key and X25519 key for notifications through the relay, and its last route (push.ts).
const PUSH = 'coconut-push';
// The picked files of a message (app:/tmp/picked), the smaller copies of photos that go to the Mac (UPLOADS), and the
// last state of the Mac (CACHE).
const UPLOADS = 'app:/tmp/upload';
// The copies of pasted pictures (pastePhotos). The first paste of a launch removes the copies of earlier launches.
const PASTED = `${UPLOADS}/pasted`;
let pasteSwept = false;
const CACHE = 'app:/data/coconut.db';
// The count of the inbox for the widget (shareInbox). A kept value, because only a write of one reloads the widget.
// The key keeps its first name: it is in the grants, and a new grant is a new binary.
const INBOX_COUNT = 'coconut-needs-you';
// The person's sign-in to GitHub (docs/issues.md): the token and the login name, in the Keychain only. The token goes to
// no other place than GITHUB_SITE, GITHUB_API and the paired Mac, which watches the inbox for the notices (handGithub).
// GITHUB_APP is the public name of the app at GitHub, not a secret.
const GITHUB = 'coconut-github';
const GITHUB_SITE = 'https://github.com';
const GITHUB_API = 'https://api.github.com';
const GITHUB_APP = 'Ov23li9HznTMcjssdGdq';
export const grants = [
  `net.fetch ${RELAY}`, `net.websocket ${RELAY_SOCKET}`, `secret.keep ${SAVED}`, `secret.keep ${PUSH}`,
  `secret.keep ${INBOX_COUNT}`, 'fs.read app:/tmp/picked', `fs.read ${UPLOADS}`, `fs.write ${UPLOADS}`, `sqlite.open ${CACHE}`,
  // A pasted picture is a `doc:` file of this launch (pastePhotos). A binary built before this grant cannot take an update that has it.
  'fs.read doc:/',
  // Notifications through the relay (push.ts): the system prompt, the provider token and app verification. A binary built
  // before these grants cannot take an update that has them.
  'device.notifications purpose.notifications', 'device.push', 'device.attestation',
  // The inbox reads and writes GitHub as the person (docs/issues.md). A binary built before these grants cannot take
  // an update that has them.
  `net.fetch ${GITHUB_SITE}`, `net.fetch ${GITHUB_API}`, `secret.keep ${GITHUB}`,
  `net.fetch ${LOCAL_ORIGIN}`,
  `secret.keep ${LOCAL_SESSION}`,
  // "Scan a code" on the pairing screen reads the QR of a pairing link (startScan in app.contract) with the camera.
  // A binary built before this grant cannot take an update that has it.
  'device.camera scanPurpose',
].join('\n');
// How long a read of updates waits for each frame of its answer: the Mac holds it up to 25 seconds.
const LONG_POLL = 45000;

type Home = Result<'loadHome'>;
type Chat = Result<'loadChat'>;
type Agent = Home['agents'][number];
type Row = Home['chats'][number];
type Message = Chat['messages'][number];
type Photo = Message['photos'][number];
type Turn = Chat['turn'];
type Live = Result<'sync'>;
type Sock = Result<'socket'>;
type PageList = Result<'loadPages'>;
type FoundPage = PageList['pages'][number];
type Notify = Result<'loadNotify'>;
type PageFile = Result<'openPage'>;
type PageAsk = Result<'readPageAsk'>;
type Layout = Result<'loadArrangement'>;
type SpaceSettings = Result<'loadSpaceSettings'>;
type People = Result<'loadPeople'>;
type MemberView = Result<'viewMember'>;
type Found = Result<'findMessages'>;
type Pull = Result<'loadPull'>;
type Snippet = Found['messages'][number]['runs'];

// The parts of the fixture that are read here.
interface FxArtifact { id: string; task_id: string; title: string; preview: string }
interface FxMessage { id: string; bot_id: string; task_id: string | null; kind: string; role: string; text: string; created_at: string }
interface FxTask { id: string; bot_id: string; status: string; updated_at: string; phase?: string; phase_detail?: string; phase_started_at?: string; turn_started_at?: string }
interface FxBot { id: string; name: string; archived: boolean; unread_count: number; chat_of: string | null; chat_title: string | null }
// What a chat runs with: a model of a provider and its reasoning effort (null: the model's own default).
interface Selection { model: string; provider: string; reasoning_effort: string | null }
// A model of a catalog (`model_catalog` of GET /v1/state/settings, and of the fixture), with the efforts it takes.
interface CatalogModel { id: string; name: string; provider: string; reasoning_efforts: string[]; default_reasoning_effort: string | null }
// The models and the default of every chat: one agent folder runs the chats of an agent, so `/model` and `/effort`
// change the default.
interface Catalog { default: Selection; models: CatalogModel[] }
interface Fixture {
  server_time: string;
  bots: FxBot[];
  messages: FxMessage[];
  tasks: FxTask[];
  artifacts: FxArtifact[];
  model_catalog: Catalog;
}
const fx = preview as unknown as Fixture;

const SECOND = 1000, MINUTE = 60000, HOUR = 3600000, DAY = 86400000;

// An ISO 8601 time in milliseconds since 1970, by the days of the civil calendar: no Date, which a data module may not
// read for the time.
const daysFromCivil = (year: number, month: number, day: number): number => {
  const y = month <= 2 ? year - 1 : year;
  const era = Math.floor(y / 400);
  const yoe = y - era * 400;
  const doy = Math.floor((153 * (month + (month > 2 ? -3 : 9)) + 2) / 5) + day - 1;
  return era * 146097 + yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy - 719468;
};
const parse = (iso: string): number => {
  const m = /^(\d+)-(\d+)-(\d+)T(\d+):(\d+):(\d+)/.exec(iso);
  return m ? daysFromCivil(Number(m[1]), Number(m[2]), Number(m[3])) * DAY + Number(m[4]) * HOUR + Number(m[5]) * MINUTE + Number(m[6]) * SECOND : 0;
};

const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
// AgentChats.untitled: a further chat of an agent that has no title yet.
const UNTITLED = 'New agent';

// BotPhase.label, in plain words: a tool step of any kind is Working (the owner, 2026-11-30: "get rid of this jargon").
// Only thinking before the first step and writing the answer have words of their own.
const PHASES: Record<string, string> = {
  thinking: 'Thinking', working: 'Working', reading: 'Working', editing: 'Working', command: 'Working', testing: 'Working',
  searching: 'Working', browsing: 'Working', memory: 'Working', github: 'Working', helpers: 'Working', writing: 'Writing',
};

// A photo as the data module keeps it: a file of the Mac by its artifact id (`file`), or an address that the view loads
// itself (`url`: a web address, or a picture of the app's assets in the fixture).
interface PhotoRef { key: string; file: string; url: string; caption: string; width: number; height: number }
// A row of a chat. `from` joins the photos that one agent sent one after another into one row (Message.photoSender).
// `reads` marks words that the person wrote in the chat, which read it (`unread.mark_read`): not a file or a photo.
interface Msg {
  id: string; kind: string; mine: boolean; author: string; at: number; title: string; body: string; detail: string; failed: boolean;
  sender: string; quote: string; quoteAuthor: string; photos: PhotoRef[]; from: string; reads: boolean;
  reactions: string[];
  // The person's own reactions among `reactions`, in a chat with a space agent (absent: all of them).
  chosen?: string[];
  // `entry` is the ID of a message of a chat with a space agent.
  // Words of an agent that still come: no reply goes to them yet, and they make no haptic until they end.
  // A row that the service takes no reply or reaction to: a Stop's note of the system shows as words.
  fixed?: boolean;
  streaming?: boolean;
  entry?: string;
  // The key of the page that the About line names: a tap on the line opens it.
  aboutKey?: string;
  // The row of the message that this one answers, and its first photo: the quote shows the photo and a tap goes to the row.
  quoteRow?: string;
  quotePhoto?: PhotoRef;
}
// The newest message that came from another side and is whole (`heard` of a chat).
const heardOf = (messages: Msg[]): Msg | undefined => [...messages].reverse().find((m) => !m.mine && !m.streaming && m.kind !== 'activity');
// The read position (`first`) of the newest whole reply of the other side in a chat with a space agent (`readTo` of a chat).
const replyRead = (chat: ChatState): number => {
  const replies = new Set(chat.messages.filter((m) => !m.mine && !m.streaming).map((m) => m.entry));
  return (directOf(chat.id)?.messages ?? []).reduce((most, m) => (replies.has(m.id) ? Math.max(most, m.first) : most), 0);
};
// A turn that runs: `startedAt` is the start of its newest step (the Mac's `phase_started_at`). `turnAt` is the start of
// the turn (the Mac's `turn_started_at`), which the working line and the row of the chat time; absent, the turn started
// with its step.
interface Run { startedAt: number; turnAt?: number; phase: string; detail: string }
// A message that waits for the next turn of a chat: the task that holds it, its words as the Mac keeps them
// (ATTACHMENT_ONLY for files alone), the ids of its files on the Mac, and whether it went to the running turn already
// (`steering`), after which it no longer changes.
interface Held { id: string; task: string; text: string; files: string[]; state: 'queued' | 'steering' }
interface ChatState {
  id: string;
  kind: 'agent' | 'direct';
  agentId: string;
  agentName: string;
  title: string;
  // The title of the chat itself (Bot.chatLabel), which its header shows; the list names the agent before it.
  label: string;
  messages: Msg[];
  run: Run | null;
  unread: number;
  // The newest message that the person read (`last_read_message_id`): the New line goes under it.
  readMark: string;
  // The person can rename it: an agent of this Mac or a further chat of one, and not Coconut.
  renamable?: boolean;
  // An archived chat of the Mac. It shows in Idle with the others, but gives its agent no place in the picker.
  archived?: boolean;
  muted?: boolean;
  // The messages that a task of the chat holds for its next turn, oldest first: each shows as a bubble of the person
  // with Delivered under it. `coconut` is the Coconut chat.
  queue: Held[];
  coconut: boolean;
  // A chat with a space agent: the space bot ID of the agent, and the chat (docs/team-log.md,
  // "Conversations with an agent"): `main`, the ID of one that the person started, or '' on a Mac without them.
  directAgent?: string;
  thread?: string;
  // A group chat (GroupOf), and the name of its agent ('' for none).
  group?: GroupOf;
  groupAgent?: string;
  // The Mac's mark (`card` of a chat of the Mac) of a chat that an earlier version of the app closed by itself: an
  // archived one is no chat that the person deleted (loadHome).
  selfClosed?: boolean;
}
interface State {
  // The epoch of time 0: null for the fixture, whose 0 is the launch; the server_time of a state of the Mac.
  zero: number | null;
  chats: Map<string, ChatState>;
  agents: Agent[];
  // The name of the first space of the Mac, or empty: the title of the people in the list of agents.
  spaceName: string;
  counter: number;
  // The main agent: the bot that the Mac marks `coconut` (coconut_chat.py), or the fixture's Coconut.
  mainId: string;
}

const message = (id: string, kind: string, mine: boolean, at: number, body: string, extra: Partial<Msg> = {}): Msg => {
  // Words of Ask Coconut carry one line for the agent that names what the person was looking at (`aboutLine`); the
  // person's bubble shows their words and the thing as a small "About" line under them.
  const about = kind === 'text' && mine ? aboutOf(body) : null;
  return {
    id, kind, mine, author: '', at, title: '', body: about ? about.words : body, detail: about ? `About: ${about.title}` : '', failed: false,
    sender: '', quote: '', quoteAuthor: '', photos: [], from: '', reads: false, reactions: [], ...(about ? { aboutKey: about.key } : {}), ...extra,
  };
};

// What the person was looking at when they used Ask Coconut, as one plain line that the agent reads after the words.
// It names a page by its title, key and agent.
const ABOUT = '(The person was looking at ';
const aboutLine = (title: string, key: string, agent: string): string => `${ABOUT}the page "${title}", key ${key}${agent === '' ? '' : `, written by ${agent}`}.)`;
const aboutOf = (text: string): { words: string; title: string; key: string } | null => {
  const at = text.lastIndexOf(`\n\n${ABOUT}`);
  if (at < 0 || !text.trimEnd().endsWith('.)')) return null;
  const line = text.slice(at + 2);
  const title = /"([^"]*)"/.exec(line)?.[1] ?? '';
  return title === '' ? null : { words: text.slice(0, at), title, key: /", key (.+?)(?:, written by [^,]*)?\.\)$/.exec(line.trimEnd())?.[1] ?? '' };
};

const said = (text: string | null | undefined): string => (text ?? '').trim();

// MARK: Photos

// The files of photos that the phone keeps (a tile and a larger copy of each), by artifact id, and the ones that did not
// load this launch. The copies live in the scratch folder of uploads, which the grants of build 19 name.
const PHOTOS = 'app:/tmp/upload/photos';
interface KeptPhoto { tile: string; full: string }
const kept = new Map<string, KeptPhoto>();
const unloadable = new Set<string>();
// How large a tile and the viewer's copy are: a tile of 280 points on a phone of 3 pixels a point, and a photo that
// fills a screen.
const TILE_SIDE = 840;
const FULL_SIDE = 2400;

// FileRules.isImageName: the files that the chat shows as photos.
const IMAGE_NAME = /\.(png|jpe?g|gif|webp|hei[cf])$/i;
// The title of a chat that opened with files and no words: Photo for pictures, else the name of the first file.
const filesTitle = (files: Array<{ name: string; type: string }>): string =>
  files.length === 0 ? '' : files.every((f) => f.type.toLowerCase().startsWith('image/') || IMAGE_NAME.test(f.name)) ? 'Photo' : files[0].name;
// The title of each chat with a space agent that opened with files, kept once its first message was loaded (directsOf),
// and with the cache of the state (`titles`), as a later launch loads only the newest page of messages.
const openedTitle = new Map<string, string>();
// TranscriptPresentation.photo: a message that is one Markdown image line, `![caption](address)`, with a web address or
// a file of the Mac (`coconut-file://<id>`); or the older form, an image address with an optional caption line above.
const photoIn = (text: string): { address: string; caption: string } | null => {
  if (text.length > 2048) return null;
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter((line) => line !== '');
  if (lines.length === 1) {
    const m = /^!\[((?:\\.|[^\]\\])*)\]\((?:<([^<>]+)>|([^\s<>()]+))\)$/.exec(lines[0]);
    const address = m ? (m[2] ?? m[3]).replace(/ /g, '%20') : '';
    if (m && /^(https|coconut-file):\/\/[^/\s]+/i.test(address)) return { address, caption: m[1].replace(/\\(.)/g, '$1') };
  }
  if (lines.length < 1 || lines.length > 2) return null;
  const address = lines[lines.length - 1];
  if (address.includes(' ') || !/^https:\/\/[^/\s]+/i.test(address) || !IMAGE_NAME.test(address.split(/[?#]/)[0])) return null;
  return { address, caption: lines.length === 2 ? lines[0] : '' };
};
const photoRef = (address: string, caption: string): PhotoRef => {
  const file = /^coconut-file:\/\/([0-9a-f-]{36})/i.exec(address);
  return file
    ? { key: `file:${file[1].toLowerCase()}`, file: file[1].toLowerCase(), url: '', caption, width: 0, height: 0 }
    : { key: `url:${address}`, file: '', url: address, caption, width: 0, height: 0 };
};
// The photo as a tile shows it: a file of the Mac once the phone keeps it, an address at once.
const photoOf = (p: PhotoRef): Photo => {
  if (p.file === '') return { key: p.key, src: p.url, full: p.url, caption: p.caption, state: 'ready', width: p.width, height: p.height };
  const have = kept.get(p.file);
  const state = have ? 'ready' : unloadable.has(p.file) ? 'failed' : 'loading';
  return { key: p.key, src: have?.tile ?? '', full: have?.full ?? '', caption: p.caption, state, width: p.width, height: p.height };
};

// MARK: Messages

// TranscriptPresentation.visibleMessages: what a chat leaves out. A reply still streaming without words,
// reactions, the silence marker, settings notices, a generic
// "Working" or "Done" beside a real result, empty texts, the marker of a message of files alone, and the second copy of
// an answer that older workers kept as a file.
const GENERIC_PROGRESS = new Set(['working', 'working on your request', 'preparing an answer']);
const GENERIC_DONE = new Set(['ready to review', 'done', 'complete', 'completed', 'task complete', 'task completed', 'work complete', 'work completed']);
const isLabel = (text: string, labels: Set<string>): boolean => text.length <= 40 && labels.has(text.trim().replace(/^[.!…]+|[.!…]+$/g, '').toLowerCase());
const LEGACY_SETTINGS = 'New actions use this permission mode. An action already executing may finish.';

const kindName = (kind: string): string => kind.slice(0, 1).toUpperCase() + kind.slice(1);

// The fixture's main agent.
const FIXTURE_MAIN = 'fixture-coconut';
// The chat of the fixture that works, and its running task.
const SUPPORT = '00000000-0000-4000-8000-000000000002';
const SUPPORT_TASK = '00000000-0000-4000-8000-000000000023';

const build = (): State => {
  const server = parse(fx.server_time);
  const rel = (iso: string): number => parse(iso) - server;
  const chats = new Map<string, ChatState>();
  const agents: Agent[] = [];
  const bySent = (a: FxMessage, b: FxMessage): number => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0);

  for (const bot of fx.bots) {
    const messages = fx.messages.filter((m) => m.bot_id === bot.id).sort(bySent).map((m): Msg => {
      const at = rel(m.created_at);
      // A file is a message with no words: the task it belongs to names it.
      const artifact = m.kind === 'artifact' ? fx.artifacts.find((a) => a.task_id === m.task_id) : undefined;
      if (artifact) return message(m.id, 'artifact', false, at, artifact.preview, { title: artifact.title });
      return message(m.id, m.kind === 'activity' ? 'activity' : 'text', m.role === 'user', at, m.text, { reads: m.role === 'user' && m.kind === 'text' });
    });
    const agent = bot.chat_of ?? bot.id;
    if (!bot.chat_of) agents.push({ id: bot.id, name: bot.name });
    const label = bot.chat_of ? said(bot.chat_title) || UNTITLED : bot.name;
    // The New line goes under the newest message that the person read: the fixture counts the unread ones.
    const read = bot.unread_count > 0 ? messages[messages.length - 1 - bot.unread_count] : undefined;
    chats.set(bot.id, {
      id: bot.id, kind: 'agent', agentId: bot.chat_of ?? bot.id, agentName: bot.name, title: bot.chat_of ? `${bot.name} · ${label}` : bot.name,
      label, messages, run: null, unread: bot.unread_count, readMark: read?.id ?? '',
      queue: [], coconut: false, renamable: true,
    });
  }
  fixtureExtras(chats, rel);
  // The fixture's main agent, Coconut: preview.json has none.
  agents.unshift({ id: FIXTURE_MAIN, name: 'Coconut' });
  chats.set(FIXTURE_MAIN, {
    id: FIXTURE_MAIN, kind: 'agent', agentId: FIXTURE_MAIN, agentName: 'Coconut', title: 'Coconut', label: 'Coconut',
    run: null, unread: 0, readMark: '', queue: [], coconut: true,
    messages: [
      message('fixture-main-1', 'text', true, -20 * HOUR, 'Water the plants tonight', { reads: true }),
      message('fixture-main-2', 'text', false, -20 * HOUR + MINUTE, 'Added to your to-dos for tonight.'),
      message('fixture-main-3', 'text', true, -50 * MINUTE, 'Find out which sellers the Friday refunds touched.', { reads: true }),
      message('fixture-main-4', 'text', false, -49 * MINUTE, 'I am matching the refunds to their sellers now.'),
      message('fixture-main-6', 'page', false, -48 * MINUTE, '', { title: 'Revenue by category', detail: 'preview-revenue' }),
    ],
  });

  // A task that works is the running turn of its agent, with its newest step: the phase, its detail and its start, as
  // AppStore.runningPhase reads them. A task without a step yet starts at its last update and thinks.
  for (const task of fx.tasks) {
    const chat = chats.get(task.bot_id);
    if (!chat || task.status !== 'working') continue;
    chat.run = {
      startedAt: rel(task.phase_started_at ?? task.updated_at), turnAt: rel(task.turn_started_at ?? task.phase_started_at ?? task.updated_at),
      phase: (task.phase && PHASES[task.phase]) || PHASES.thinking, detail: task.phase_detail ?? '',
    };
  }
  // Support works, and two messages wait for its next turn (MessageQueue): one that the running turn can take now, and
  // one with a file, which waits for the next turn.
  const support = chats.get(SUPPORT);
  if (support?.run) {
    support.queue = [
      { id: 'fixture-queued-1', task: SUPPORT_TASK, text: 'Add how much each seller was refunded.', files: [], state: 'queued' },
      { id: 'fixture-queued-2', task: SUPPORT_TASK, text: 'Use this list of sellers we already contacted.', files: [], state: 'queued' },
    ];
    const last = newest(support);
    for (const [i, h] of support.queue.entries()) {
      everHeld.set(h.id, h.task);
      support.messages.push(message(h.id, 'text', true, last + (i + 1) * MINUTE, h.text, { reads: true }));
    }
  }

  // The first agent has a turn that stopped on an error of the model's
  // service: the stop stays where it happened, and the row of the agent shows no state for it.
  const first = fx.bots.find((b) => !b.archived && !b.chat_of);
  const releases = first ? chats.get(first.id) : undefined;
  if (first && releases) {
    const at = (releases.messages[0]?.at ?? 0) - 10 * MINUTE;
    releases.messages.unshift(
      message('fixture-stopped-1', 'text', true, at, 'Ship the retry fix.', { reads: true }),
      message('fixture-stopped-2', 'activity', false, at + MINUTE, stoppedLine('The model provider returned a server error before this reply completed.')),
    );
  }

  // A space has no chat of people (people write to people in Messages): the fixture has its space agent only.
  // The space agent of the fixture space, in its one-to-one chat (`openDirect`).
  chats.set(FIXTURE_SPACE_AGENT, {
    id: FIXTURE_SPACE_AGENT, kind: 'direct', agentId: '', agentName: 'Juno', title: 'Juno', label: 'Juno',
    run: null, unread: 1, readMark: '', queue: [], coconut: false, directAgent: FIXTURE_SPACE_AGENT.slice(3), thread: 'main',
    messages: [
      message(`${FIXTURE_SPACE_AGENT}-1`, 'text', true, -26 * MINUTE, 'Which sellers got the Friday refund twice?', { reads: true }),
      message(`${FIXTURE_SPACE_AGENT}-2`, 'text', false, -25 * MINUTE, 'Two: **Studio A** and **Studio B**. I reversed the second refund of each and wrote to both.', { author: 'Juno' }),
      // Two photos that the agent sent one after another, each with its caption: one row (directRows).
      ...[['failed-payouts', 'Failed payouts by reason'], ['webhook-answers', 'Webhook answers by hour']].map(([name, caption], i) => message(`${FIXTURE_SPACE_AGENT}-p${i}`, 'photos', false, -24 * MINUTE + i * SECOND, '', {
        author: 'Juno', from: `assistant ${FIXTURE_SPACE_AGENT.slice(3)}`, photos: [{ key: `url:assets/fixture/${name}.png`, file: '', url: `assets/fixture/${name}.png`, caption, width: 1260, height: 810 }],
      })),
      // A report that the agent wrote as one HTML document: the chat draws it in its row (FIXTURE_HTML).
      message(`${FIXTURE_SPACE_AGENT}-h`, 'html', false, -24 * MINUTE + 30 * SECOND, 'HTML · Tap to open', { author: 'Juno', title: htmlTitle(FIXTURE_HTML) }),
      // A short reply that the agent wrote with HTML marks, not as a whole document: a bubble draws its marks as
      // Markdown (htmlMarksIn), and no tag shows.
      message(`${FIXTURE_SPACE_AGENT}-f`, 'text', false, -24 * MINUTE + 40 * SECOND, htmlMarksIn(FIXTURE_HTML_MARKS) ?? FIXTURE_HTML_MARKS, { author: 'Juno' }),
      // A table of the held payouts.
      ...[
        '| Account | Held | Decision |\n| --- | --- | --- |\n| paperhouse | $3.1k | Hold stands |\n| studio-a | $420 | Release |\n| norah.k | $1.2k | Hold stands |\n| bytecraft | $88 | Release |\n| lena-art | $2.7k | Review |\n| mikaoyama | $640 | Release |\n| northwind | $5.0k | Hold stands |',
      ].map((body, i) => message(`${FIXTURE_SPACE_AGENT}-t${i}`, 'text', false, -23 * MINUTE + i * SECOND, body, { author: 'Juno' })),
      message(`${FIXTURE_SPACE_AGENT}-4`, 'text', false, -23 * MINUTE + 10 * SECOND, 'Three holds stand until the sellers answer. I released three, and one is in review.', { author: 'Juno' }),
    ],
  });
  directFiles.set(`${FIXTURE_SPACE_AGENT}-h`, { path: '', name: htmlTitle(FIXTURE_HTML), html: FIXTURE_HTML });
  // A chat that the person started with the space agent, with a question of an earlier version of the app and the answer that the person tapped: plain messages now.
  const offsite = `${FIXTURE_SPACE_AGENT}-fixtureoffsite`;
  chats.set(offsite, {
    ...(chats.get(FIXTURE_SPACE_AGENT) as ChatState), id: offsite, title: 'Plan the company offsite', label: 'Plan the company offsite', unread: 0, thread: 'fixtureoffsite',
    messages: [
      message(`${offsite}-1`, 'text', true, -3 * HOUR, 'Plan the company offsite\nTwo days in May, for 8 people.', { reads: true }),
      message(`${offsite}-2`, 'text', false, -3 * HOUR + MINUTE, 'Two hotels have rooms for 8 on 14 and 15 May. **Lakeside** is quieter, **City Center** is closer to the office.', { author: 'Juno' }),
      message(`${offsite}-3`, 'text', false, -3 * HOUR + MINUTE, 'Which hotel?\n- Lakeside\n- City Center', { author: 'Juno' }),
      message(`${offsite}-4`, 'text', true, -3 * HOUR + 3 * MINUTE, 'Chose: Lakeside', { reads: true }),
      message(`${offsite}-5`, 'text', false, -3 * HOUR + 4 * MINUTE, 'Booked **Lakeside** for 14 and 15 May. I will send the agenda tomorrow.', { author: 'Juno' }),
    ],
  });
  // A chat about a page.
  const summary = `${FIXTURE_SPACE_AGENT}-fixturepage`;
  const chart: PhotoRef = { key: 'url:assets/fixture/failed-payouts.png', file: '', url: 'assets/fixture/failed-payouts.png', caption: '', width: 1260, height: 810 };
  chats.set(summary, {
    ...(chats.get(FIXTURE_SPACE_AGENT) as ChatState), id: summary, title: 'Weekly summary', label: 'Weekly summary', unread: 0, thread: 'fixturepage', selfClosed: false,
    messages: [
      message(`${summary}-1`, 'text', true, -5 * HOUR, `Add the refunds to the weekly summary.\n\n${aboutLine('Weekly summary', 'weekly-summary', '')}`, { reads: true }),
      message(`${summary}-2`, 'text', false, -5 * HOUR + MINUTE, 'Added. The page shows them under Highlights.', { author: 'Juno' }),
      // A photo of the agent, the person's answer to it, and words that the agent still writes.
      message(`${summary}-3`, 'photos', false, -5 * HOUR + 2 * MINUTE, '', { author: 'Juno', from: `assistant ${FIXTURE_SPACE_AGENT.slice(3)}`, photos: [chart] }),
      message(`${summary}-4`, 'text', true, -5 * HOUR + 3 * MINUTE, 'Why does Tuesday stand out?', { reads: true, quote: 'Photo', quoteAuthor: 'Juno', quoteRow: `${summary}-3`, quotePhoto: chart }),
      message(`${summary}-5`, 'text', false, -5 * HOUR + 4 * MINUTE, 'Tuesday had one bank that turned down', { author: 'Juno', streaming: true }),
    ],
  });
  // A group chat of the space that the person made, with two members and the space agent: each message of another
  // names who wrote it.
  chats.set(FIXTURE_GROUP, {
    id: FIXTURE_GROUP, kind: 'direct', agentId: '', agentName: 'Launch week', title: 'Launch week', label: 'Launch week',
    run: null, unread: 2, readMark: '', queue: [], coconut: false, directAgent: FIXTURE_GROUP.slice(3), thread: '',
    group: { id: 'launch', mine: true, agent: FIXTURE_SPACE_AGENT.slice(3), createdAt: '', members: [{ member: 'you', name: fixtureSpace.me, you: true }, ...fixtureSpace.people.map((name) => ({ member: name.toLowerCase(), name }))] },
    groupAgent: 'Juno',
    messages: [
      message(`${FIXTURE_GROUP}-1`, 'text', true, -50 * MINUTE, 'Are we ready for the launch on Thursday?', { reads: true }),
      message(`${FIXTURE_GROUP}-2`, 'text', false, -48 * MINUTE, 'The page is ready. The pricing table still needs a check.', { author: 'Maya' }),
      message(`${FIXTURE_GROUP}-3`, 'text', false, -47 * MINUTE, 'I checked the pricing table against the plans: all three prices match.', { author: 'Juno' }),
      message(`${FIXTURE_GROUP}-4`, 'text', false, -20 * MINUTE, 'Then I send the email on Thursday at nine.', { author: 'Leo' }),
    ],
  });
  return { zero: null, chats, agents, spaceName: fixtureSpace.name, counter: 0, mainId: FIXTURE_MAIN };
};

// What the fixture shows besides preview.json, so its chats have the parts that preview.json lacks: a photo, a page of the
// Library, and a background process that finished
// in a chat of Releases. The pictures are in the app's assets (assets/fixture), charts of the numbers that the
// fixture's messages give.
const fixtureExtras = (chats: Map<string, ChatState>, rel: (iso: string) => number): void => {
  const add = (chatId: string, row: Msg): void => {
    const chat = chats.get(chatId);
    if (!chat) return;
    chat.messages = [...chat.messages, row].sort((a, b) => a.at - b.at);
  };
  const payouts = '00000000-0000-4000-8000-000000000003';
  add(payouts, message('fixture-photo-payouts', 'photos', false, rel('2026-09-08T11:21:00Z'), '', {
    photos: [{ key: 'url:assets/fixture/failed-payouts.png', file: '', url: 'assets/fixture/failed-payouts.png', caption: 'Failed payouts by reason', width: 1260, height: 810 }],
    from: `assistant:${payouts}`,
  }));
  add(payouts, message('fixture-page-payouts', 'page', false, rel('2026-09-08T11:23:00Z'), '', {
    title: 'Revenue by category', detail: 'preview-revenue', from: `assistant:${payouts}`,
  }));
  const sidekiq = '00000000-0000-4000-8000-000000000004';
  // A long reply of Releases, in several bubbles: a line, a list with its lead-in, a code block and a closing question.
  add('00000000-0000-4000-8000-000000000001', message('fixture-long-releases', 'text', false, rel('2026-09-08T11:40:00Z'),
    'Here is the retry fix.\n\nWhat changed:\n- The job keeps its idempotency key after a timeout.\n- A second try reuses the key, so the payment goes out once.\n\n'
    + '```ruby\nkey = payout.idempotency_key ||= SecureRandom.uuid\n```\n\nAll 212 payout specs pass.\n\nShall I open the pull request?'));
  add(sidekiq, message('fixture-process-queues', 'process', false, rel('2026-09-08T09:00:00Z'), 'Finished in store · 4s', {
    title: 'bin/rails runner Jobs.queues', detail: 'cd ~/store && bin/rails runner \'Jobs.queues.each { |q| puts "#{q.name} #{q.size}" }\'',
    from: `assistant:${sidekiq}`,
  }));
};

// The fixture's state is built once, when the first source asks, and not at the top of the module: the top of a data
// module runs before the first frame. The Mac's state is the newest that `sync` read. `useLive` follows the screens.
let fixtureState: State | undefined;
let liveState: State | undefined;
let useLive = false;
const ensure = (): State => {
  if (useLive) return liveState ?? emptyState();
  if (!fixtureState) fixtureState = build();
  return fixtureState;
};
const emptyState = (): State => ({ zero: null, chats: new Map(), agents: [], spaceName: '', counter: 0, mainId: '' });
// The epoch to add to the times of a state.
const zeroOf = (s: State, launch: number): number => s.zero ?? launch;
// The time of a row made here, `at` milliseconds after the launch, in the times of a state.
const localAt = (s: State, at: number): number => (s.zero === null ? at : launchAt + at - s.zero);
// The rows of `outgoing` in the state that the screens read now, in place of the ones it showed before.
const showOutgoing = (chatId: string): void => {
  const s = ensure();
  const chat = s.chats.get(chatId);
  if (!chat || s.zero === null) return;
  const zero = s.zero;
  const rows = (outgoing.get(chatId) ?? []).flatMap((send) => send.rows.map((m) => ({ ...m, at: m.at - zero })));
  chat.messages = [...chat.messages.filter((m) => !m.id.startsWith('out-')), ...rows];
};
// A message that did not go stays under its rows with the reason, in a chat with an agent of the person or a space's.
const notSent = (chatId: string, mine: Outgoing | null | undefined, at: number, error: unknown): void => {
  if (mine) {
    mine.failed = true;
    mine.rows = [...mine.rows, message(`${mine.rows[0]?.id ?? 'out'}-f`, 'activity', false, launchAt + at, `Not sent: ${failed(error)}`)];
  }
  showOutgoing(chatId);
};

// MARK: Changes that show at once

// A change of the person shows before the Mac has it (docs/exact.md, "At once"). Its source changes what the phone shows
// and answers a Change with an id; `commitChange` then sends it. A refusal puts the screen back, and the Change says why
// and where the screen says it (`where`: bar, chat, page or notify; '' for nowhere).
type Change = { id: string; ok: boolean; error: string; where: string };
const toSend = new Map<string, { where: string; send: () => Promise<string> }>();
let changeCount = 0;
// `send` answers '' when the Mac took the change, else why not, and puts the screen back itself.
const later = (where: string, send: () => Promise<string>): Change => {
  changeCount += 1;
  const id = `change-${changeCount}`;
  toSend.set(id, { where, send });
  return { id, ok: true, error: '', where };
};
// A change that is complete on the phone (the fixture), and one that the phone refuses before it shows.
const done: Change = { id: '', ok: true, error: '', where: '' };
const refused = (where: string, error = ''): Change => ({ id: '', ok: false, error, where });
// What the Mac's state does not show yet. Each read of the Mac builds the state again (`fromSnapshot`), and each entry
// changes it once more, in the order of the taps, until the state shows it by itself (`apply` answers false) or three
// reads after the Mac took it. Each change owns its entry (the key that `showNow` answers), so a refusal takes back
// only its own change: the screen then shows the Mac's state with the changes that still wait. The fixture's state is
// changed once, for good.
const showing = new Map<string, { apply: (s: State) => boolean; left: number }>();
let showCount = 0;
const showNow = (apply: (s: State) => boolean): string => {
  showCount += 1;
  const key = `show-${showCount}`;
  if (apply(ensure()) && useLive) showing.set(key, { apply, left: Infinity });
  return key;
};
const took = (key: string): void => {
  const shown = showing.get(key);
  if (shown) shown.left = 3;
};
// The state of the Mac again, with no change of this phone that the Mac refused.
const rebuild = (): void => {
  const base = latest ?? keptSnap;
  if (useLive && base) liveState = fromSnapshot(base);
};
const putBack = (key: string): void => {
  showing.delete(key);
  rebuild();
};
// The changes of one value of the Mac (the notification settings, the work hours, the model) that wait for it, in the
// order of the taps. The screen shows the value that the Mac last confirmed with each of them; a request builds on that
// value with its own change only, and a refusal drops only its own change.
type Pending<T> = Set<(v: T) => T>;
const withPending = <T>(value: T, pending: Pending<T>): T => [...pending].reduce((v, edit) => edit(v), value);

// MARK: Delivered and Read

// The messages of the person that a task of the Mac held for its next turn at any time this launch, with that task.
const everHeld = new Map<string, string>();
const taken = new Set<string>();

// The newest message that is no notice: the age and the place of the row of a chat.
const newest = (chat: ChatState): number => chat.messages.reduce((t, m) => (m.kind === 'notice' ? t : Math.max(t, m.at)), -Infinity);

// The words of a message without its table rows and the dash of a list item; a message that is only a table gives the words of its
// first row.
const untabled = (body: string): string => {
  // A table is a block of pipe lines whose second line is a rule (as `parasOf` reads it); a fenced block stays as it is.
  const lines = body.replace(/\r\n?/g, '\n').split('\n');
  const pipe = (l: string | undefined): boolean => l !== undefined && /^\s*\|/.test(l);
  const rows: string[] = [];
  const kept: string[] = [];
  let fenced = false;
  for (let i = 0; i < lines.length; i++) {
    if (FENCE.test(lines[i])) fenced = !fenced;
    if (fenced || FENCE.test(lines[i])) {
      kept.push(lines[i]);
      continue;
    }
    let j = i;
    while (pipe(lines[j]) && !pipe(lines[i - 1])) j++;
    if (j - i > 1 && /^[\s|:-]+$/.test(lines[i + 1])) {
      rows.push(...lines.slice(i, j));
      i = j - 1;
    } else kept.push(lines[i].replace(/^\s*[-*]\s+/, ''));
  }
  const rest = kept.join('\n').trim();
  if (rows.length === 0) return rest;
  return rest !== '' ? rest : rows[0].split('|').map((c) => c.trim()).filter((c) => c !== '').join(' ');
};

// The line under the name of a chat: the newest text, with 'You: ' for the person's own (ChatRowText). A photo reads as Photo, with its
// caption (MessagePhoto.preview).
const lastLine = (chat: ChatState): string => {
  for (let i = chat.messages.length - 1; i >= 0; i--) {
    const m = chat.messages[i];
    // The Coconut chat shows its last answer, not the person's words.
    if (chat.coconut && m.mine) continue;
    const photo = m.kind === 'photos' ? m.photos[m.photos.length - 1] : undefined;
    const text = photo ? (photo.caption === '' ? 'Photo' : `Photo: ${photo.caption}`) : m.kind === 'text' ? untabled(m.body) : '';
    if (text === '') continue;
    // The line is plain text: the bold of a word in the Markdown goes. A group chat names who wrote it.
    return (m.mine ? 'You: ' : chat.group && m.author !== '' ? `${m.author}: ` : '') + text.replace(/\*\*([^*]+)\*\*/g, '$1').replace(/\s+/g, ' ');
  }
  // A group chat without a message shows who is in it.
  return chat.group ? membersLine(chat.group, chat.groupAgent ?? '') : 'No messages yet';
};

// The line under the name of a chat (BotRowSubtitle): one fact in bold, then the last message, as the second line of
// Messages. The fact is only about now: Working… while a turn runs. A turn that stopped is a row of its chat where it happened, never a fact of the row (the
// owner, 2026-12-01: a failure of the morning showed "Blocked or failed." all day). `status` is working or idle. A working
// row times its turn (`step`), as BotContactRow does.
const rowOf = (s: State, chat: ChatState, zero: number): Row => {
  const status = chat.run ? 'working' : 'idle';
  const [lead, line] = chat.run ? ['Working…', lastLine(chat)]
    : ['', lastLine(chat)];
  // A group chat without a message has the time of its start.
  const said = newest(chat);
  const at = Number.isFinite(said) || !chat.group ? said : (s.zero === null ? 0 : parse(chat.group.createdAt) - s.zero);
  return {
    // One row is one chat: an agent's main chat is titled by the agent, a further one by its topic with
    // the agent's name under it (`agent`). So is a space agent's.
    id: chat.id, kind: chat.kind, title: chat.label,
    agent: (chat.kind === 'agent' && chat.id !== chat.agentId) || isAgentThread(chat) ? chat.agentName : '',
    lead, line, status,
    // A muted chat counts no unread: no badge, and it does not move up.
    active: chat.run !== null, unread: chat.muted === true ? 0 : chat.unread, at: Number.isFinite(at) ? zero + at : zero, empty: !Number.isFinite(at),
    step: status === 'working' && chat.run ? zero + (chat.run.turnAt ?? chat.run.startedAt) : 0,
    canDelete: (chat.kind === 'agent' && !chat.coconut) || hasThreads(chat),
  };
};

// The agents with the newest chat first: the picker lists them so, and the first is where a message goes by default.
// An archived chat does not count, as in AgentChats.activity.
const ordered = (s: State): Agent[] => {
  const latest = (p: Agent): number => Array.from(s.chats.values()).filter((c) => c.agentId === p.id && !c.archived).reduce((t, c) => Math.max(t, newest(c)), -Infinity);
  return [...s.agents].sort((a, b) => latest(b) - latest(a) || (a.name < b.name ? -1 : 1));
};

// MARK: The Mac's state

// The parts of the Mac's state (`GET /v1/state` with recent content) that are read here.
interface LvBot {
  id: string; name: string; avatar: string; archived: boolean; pinned: boolean; project?: boolean; profile: string; status: string;
  unread_count: number; chat_of?: string | null; chat_title?: string | null; last_read_message_id?: string | null; notifications?: boolean;
  coconut?: boolean; project_key?: string | null; chats?: boolean;
}
// An agent is every live bot of this Mac that is no chat (no `chat_of`, not archived), each agent folder's own and the
// The harness home's. The flagged bot is named Coconut.
const agentNameOf = (b: LvBot): string => (b.coconut === true ? 'Coconut' : b.name);
interface LvReference { message_id: string; text: string; author: string; role: string; document_id?: string | null }
interface LvNotice { ok: boolean; command?: string | null; label?: string | null; place?: string | null; duration?: string | null; exit_code?: number | null; output?: string | null }
interface LvMessage {
  id: string; bot_id: string; task_id: string | null; kind: string; role: string; text: string; created_at: string; decision_id: string | null;
  artifact_id: string | null; streaming?: boolean; sender_bot_id?: string | null; recipient_bot_ids?: string[] | null; thread_id?: string | null;
  reply_to?: LvReference | null; work_context?: { id: string; title: string } | null; reaction_event?: unknown; process_notice?: LvNotice | null;
  document_id?: string | null; reactions?: string[] | null;
}
// A message that a task holds for its next turn (message_queue.py): absent when none waits.
interface LvQueued { id: string; text: string; created_at: string; attachment_ids?: string[] | null; state: string; can_steer?: boolean }
// The chat of a task is `conversation_bot_id`, but a task that another agent sent stays in the chat of its own agent
// (AgentTask.chatBotId).
interface LvTask {
  id: string; bot_id: string; status: string; title: string | null; created_at: string; updated_at: string; phase?: string | null; phase_detail?: string | null;
  phase_started_at?: string | null; turn_started_at?: string | null; queued_messages?: LvQueued[] | null; conversation_bot_id?: string | null; source_bot_id?: string | null; scheduled_at?: string | null;
  source_task_id?: string | null; parent_task_id?: string | null;
}
interface LvArtifact { id: string; title: string; preview: string; kind?: string; status?: string; url?: string | null }
// An issue or a pull request of the inbox of the member, as GitHub has it (docs/issues.md), a checkbox of the task list
// of its body, and a comment.
interface LvIssueTask { index: number; text: string; checked: boolean }
interface LvIssue {
  id: string; repo: string; number: number; url: string; pull_request: boolean; title: string; body: string; tasks: LvIssueTask[]; state: string;
  labels: string[]; assignees: string[]; author: string; comments: number; created_at: string; updated_at: string;
  // Listed because it waits on the review of the person, who is not assigned to it.
  review?: boolean;
}
interface LvIssueComment { id: number | string; author: string; body: string; url: string; created_at: string }
// A Mac may send more keys (an older list of questions for the person, and `has.issues`, `issues` and `issues_fault`
// of an older inbox): the app reads none of them (docs/issues.md).
interface Snapshot { server_time: string; cursor: number; model: string | null; bots: LvBot[]; messages: LvMessage[]; tasks: LvTask[]; artifacts: LvArtifact[]; space_name?: string; titles?: Record<string, string>; spaces?: LiveSpace[]; device?: string }
// An answer of `GET /v1/updates` (X-Coconut-Updates 4): the changes after `after` up to `cursor`, or
// a whole state in `reset` when the Mac cannot list them.
interface Page {
  after: number;
  cursor: number;
  server_time: string;
  reset?: Snapshot;
  bots?: LvBot[];
  tasks?: LvTask[];
  messages?: LvMessage[];
  removed_messages?: string[];
  artifacts?: LvArtifact[];
  collection_deltas?: boolean;
  removed_artifacts?: string[];
  settings_changed?: boolean;
  documents_changed?: boolean;
  business_changed?: string[];
  team_changed?: boolean;
  // The words that agents write now, whole so far, for a read that asks for them (`drafts=1`).
  drafts?: Draft[];
  team_messages_changed?: string[];
  team_directs_changed?: unknown[];
  team_bot_directs_changed?: unknown[];
  team_typing_changed?: string[];
}

// MARK: Spaces

// The space agents of each active space of the Mac (GET /v1/team/rooms), read with the state and again when the Mac
// says that a space changed. A space has no chat of people: people write to people in Messages.
// The reactions on a message of a direct chat with a space agent: one item for each emoji, `mine` when the person has it.
interface LvReaction { emoji: string; mine: boolean }
const reactionView = (r?: LvReaction[] | null): { reactions: string[]; chosen: string[] } => ({
  reactions: (r ?? []).map((x) => x.emoji), chosen: (r ?? []).filter((x) => x.mine).map((x) => x.emoji),
});
interface LvTeamBot { id: string; name: string; this_mac?: boolean; direct?: boolean }
// A chat with a space agent of the list of the spaces (`bot_directs`): one with a message that shows. `typing` of a chat with
// an agent is the seconds left of the agent's typing sign, which its Mac writes while a turn runs (docs/team-log.md, rule
// 12 of the section on the Mac without a person), or null.
interface LvDirectSummary { member: string; member_name: string; bot?: string; bot_name?: string; unread: number; typing?: number | null }
// `direct_files`: the chats with its agents take photos and files (a phone member of a space).
// `members`: the other members of the space, by name (the service leaves out the reader); `bot_only` marks an agent.
interface LvMember { member?: string; name: string; this_mac?: boolean; bot_only?: boolean }
interface LvRoom { room: string; name: string; state: string; member?: string; member_name?: string; members?: LvMember[]; bots?: LvTeamBot[]; bot_directs?: LvDirectSummary[]; direct_files?: boolean; groups?: LvGroup[]; group_people?: LvPerson[] }
// A group chat of the list of the spaces (`groups`, docs/team-log.md, "Group chats of phone members"): a chat of chosen
// members of the space, with the agent (`agent`: its space bot ID) or with none. `mine` marks the chat that the person
// made, who alone changes its name and its members. `changed` differs whenever a message, a reaction, the name or a
// member does.
interface LvPerson { member: string; name: string; you?: boolean }
interface LvGroup { id: string; name: string; mine: boolean; agent: string | null; agent_name?: string | null; members: LvPerson[]; unread: number; typing?: number | null; created_at: string; changed?: string }
// `people`: the members that the person can put into a group chat; absent from a Mac without group chats.
interface LiveSpace { space: string; name: string; directs: LiveDirect[]; people?: LvPerson[]; memberName?: string }
// A direct chat of this Mac's person with a space agent that runs on another Mac (docs/team-log.md, "Direct chat with an
// agent"). `other` is its space bot ID. Its route is /v1/team/rooms/<room>/directs/<other>.
// `card` marks a question or a tapped answer of an earlier version of the app: both show as plain messages.
interface LvDirectMessage {
  id: string; first: number; this_mac: boolean; text: string; created_at: string; card?: string | null;
  // Who wrote a message of a group chat (the agent too); a chat with an agent names none.
  writer_name?: string | null;
  // The message that this one answers: its first words, and its files from a Mac that sends them (2026-12-10 on).
  reply?: { id?: string; this_mac: boolean; text: string; writer_name?: string | null; files?: LvDirectMessage['files'] } | null;
  // The message that this one answers.
  reply_to?: string | null;
  reactions?: LvReaction[] | null;
  // The photos and files of the message, from a Mac that takes them in this chat (`direct_files` of the space).
  files?: Array<{ id: string; name: string; type: string | null; size: number; width: number | null; height: number | null }> | null;
}
// A chat with a space agent of `GET <chat>/threads`, newest first.
// `typing`: the seconds left of the agent's sign in this chat; `card`: true for a chat that an earlier version of the
// app closed by itself (`selfClosed`), false for a chat about a page, absent from an older Mac.
// `changed` (a Mac from 2026-12-07 on) differs whenever a message of the chat or a reaction on one does.
interface LvThread { id: string; title: string | null; unread: number; typing?: number | null; card?: boolean; archived?: boolean; changed?: string }
// One chat with a space agent. A Mac with chats names each of them
// (`thread`: `main` or the ID that the person started, `title` its first line); an older Mac has one ('').
interface LiveDirect {
  id: string; space: string; other: string; name: string; unread: number; messages: LvDirectMessage[]; thread: string; title: string;
  typing: boolean; files?: boolean; selfClosed?: boolean;
  // The `changed` of the Mac's list when the phone read these messages.
  changed?: string;
  // What the chat cost (`GET <chat>/usage`), from a Mac that says it (2026-12-11 on).
  usage?: LvUsage;
  // A group chat: `other` is then `g-<room>-<group>`, and its route is /v1/team/rooms/<room>/groups/<group>.
  group?: GroupOf;
}
// What a chat keeps of its group: its ID on the Mac, whether the person made it, its agent (a space bot ID, or '' for a
// chat of people only), its members, and when it started.
interface GroupOf { id: string; mine: boolean; agent: string; members: LvPerson[]; createdAt: string }
// The route of a chat on the Mac: of a chat with a space agent, or of a group chat.
const chatBase = (d: LiveDirect): string => `/v1/team/rooms/${encodeURIComponent(d.space)}/${d.group ? `groups/${encodeURIComponent(d.group.id)}` : `directs/${encodeURIComponent(d.other)}`}`;
// The members of a group chat in one line: "You, Maya and Leo", with the agent last.
const membersLine = (g: GroupOf, agentName: string): string => {
  const names = [...g.members.map((m) => (m.you ? 'You' : m.name)).sort((a, b) => Number(b === 'You') - Number(a === 'You')), ...(agentName === '' ? [] : [agentName])];
  return names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
};
// The name of a new group chat whose name field is empty: its members line with real names ("Gianfranco, Maya, Leo and
// Juno"), cut at a whole name to the 80 characters that the Mac takes (team_groups.py MAX_NAME). The Mac counts code
// points, so the cut does too, and an emoji stays whole.
const madeName = (me: string, people: string[], agentName: string): string => {
  const names = [...(me ? [me] : []), ...people];
  const line = () => [...membersLine({ id: '', mine: true, agent: '', createdAt: '', members: names.map((n) => ({ member: n, name: n })) }, agentName)];
  while (line().length > 80 && names.length > 1) names.pop();
  return line().slice(0, 80).join('');
};
// One turn of an agent in a chat: the reply that it wrote (`message`, null for none), its cost in US dollars (null: the
// Mac has no price for its model), whether that cost is an estimate from the price file of the Mac, its tokens, and
// `split`, the cost by kind of token (null without a price).
interface LvTurnCost {
  message: string | null; cost_usd: number | null; estimated: boolean; model: string; seconds: number;
  input_tokens: number; output_tokens: number; cache_read_tokens: number; cache_write_tokens: number;
  split?: { input_tokens: number; output_tokens: number; cache_read_tokens: number; cache_write_tokens: number } | null;
}
// The cost of one chat: the total of its turns, its tokens, and its newest turns.
interface LvUsage { cost_usd: number; cost_known: boolean; cost_estimated: boolean; tokens: number; turn_count: number; turns: LvTurnCost[] }
// A Mac that has no `usage` route answers 404: the phone asks it no more until the app starts again.
let usageOff = false;
let liveSpaces: LiveSpace[] = [];
// A reply that an agent still writes in a chat with a space agent: its words so far. The Mac keeps none of them: the
// whole message takes its place. `drafting` is the switch of Settings (`showDrafts`): off, the phone asks for none.
interface Draft { room: string; bot: string; thread: string; text: string; created_at: string }
let liveDrafts: Draft[] = [];
let drafting = true;
const SPACE_PAGE = 50;
// The fixture's space agent, by the id that `openDirect` opens for the space bot ID `t-acme-juno`.
const FIXTURE_SPACE_AGENT = 'dm-t-acme-juno';
// The HTML document of the fixture: a small report with its own styles, light and dark.
const FIXTURE_HTML = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Refunds this week</title>
<style>
  :root { color-scheme: light dark; --ink: #1c1c1e; --quiet: #6e6e73; --line: #e5e5ea; --ground: #ffffff; --up: #1a7f37; --down: #c62828; }
  @media (prefers-color-scheme: dark) { :root { --ink: #f2f2f7; --quiet: #98989f; --line: #38383a; --ground: #1c1c1e; --up: #4cc26a; --down: #ff6b6b; } }
  body { margin: 0; padding: 16px; font: 15px/1.4 -apple-system, system-ui, sans-serif; color: var(--ink); background: var(--ground); }
  h1 { font-size: 19px; margin: 0 0 2px; }
  p { margin: 0 0 14px; color: var(--quiet); }
  h2 { font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--quiet); margin: 18px 0 6px; }
  table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
  th, td { text-align: right; padding: 7px 0; border-bottom: 1px solid var(--line); }
  th:first-child, td:first-child { text-align: left; }
  th { font-weight: 600; color: var(--quiet); font-size: 13px; }
  .up { color: var(--up); } .down { color: var(--down); }
</style>
</head>
<body>
<h1>Refunds this week</h1>
<p>Monday to Friday, against the week before.</p>
<h2>By day</h2>
<table>
<tr><th>Day</th><th>Refunds</th><th>Amount</th><th>Change</th></tr>
<tr><td>Monday</td><td>12</td><td>$418</td><td class="up">−8%</td></tr>
<tr><td>Tuesday</td><td>9</td><td>$301</td><td class="up">−21%</td></tr>
<tr><td>Wednesday</td><td>14</td><td>$512</td><td class="down">+6%</td></tr>
<tr><td>Thursday</td><td>11</td><td>$377</td><td class="up">−3%</td></tr>
<tr><td>Friday</td><td>31</td><td>$1,204</td><td class="down">+164%</td></tr>
</table>
<h2>By reason</h2>
<table>
<tr><th>Reason</th><th>Refunds</th><th>Share</th></tr>
<tr><td>Charged twice</td><td>22</td><td>29%</td></tr>
<tr><td>Did not want it</td><td>19</td><td>25%</td></tr>
<tr><td>File did not open</td><td>17</td><td>22%</td></tr>
<tr><td>Other</td><td>19</td><td>25%</td></tr>
</table>
</body>
</html>`;
// A short reply of the fixture with HTML marks in its words (htmlMarksIn).
const FIXTURE_HTML_MARKS = '<p>Payouts are <b>up 12%</b> this week.</p><ul><li>Held: <i>three</i></li><li>See <a href="https://example.com/payouts">the report</a></li></ul>';
// The fixture's group chat: `dm-g-<room>-<group>`, as a group chat of the Mac.
const FIXTURE_GROUP = 'dm-g-acme-launch';
// A chat with a space agent: `dm-<team bot ID>` (`t-<room>-<entry>`), and a further one `dm-<team bot ID>-<thread>`.
const threadChatId = (agent: string, thread: string): string => (thread === '' || thread === 'main' ? `dm-${agent}` : `dm-${agent}-${thread}`);
// The chats that the person deleted (archived on this Mac): the list of the Mac leaves them out, so the phone
// keeps each one for Restore until the list has it again.
const archivedThreads = new Map<string, LiveDirect>();
// The original chat with a space agent, which stands for the agent (the pencil's menu, a link of a page).
// A chat with a space agent on a Mac with chats: Delete archives it on that Mac.
const hasThreads = (c: ChatState): boolean => c.kind === 'direct' && c.directAgent !== undefined && (c.thread ?? '') !== '';
const isAgentMain = (c: ChatState): boolean => c.kind === 'direct' && c.id.startsWith('dm-t-') && !isAgentThread(c);
// A further chat with a space agent, which the person started.
const isAgentThread = (c: ChatState): boolean => c.kind === 'direct' && c.thread !== undefined && c.thread !== '' && c.thread !== 'main';

// False while no read of the spaces ended. A read ends only after all its requests, so a read that failed, or that a new
// round let go, leaves the spaces as they were; the next round then reads them again, also with no space change.
let spacesRead = false;
// The requests of one read of the spaces go side by side, at most SPACE_READS at once (the tunnel was checked with eight
// at once: docs/exact.md, "Requests side by side"). Each caller waits for a free place.
const SPACE_READS = 6;
type Ask = (method: string, path: string) => Promise<Reply>;
const askingAtMost = (mac: Connection, most: number): Ask => {
  let active = 0;
  const waiting: Array<() => void> = [];
  return async (method, path) => {
    while (active >= most) await new Promise<void>((resolve) => waiting.push(resolve));
    active += 1;
    try {
      return await mac.request(method, path, headers(method));
    } finally {
      active -= 1;
      waiting.shift()?.();
    }
  };
};
// Reads of the spaces apply in the order that they started: an older read that ends after a newer one changes nothing.
let spaceReads = 0;
let spacesApplied = 0;
// One read of the spaces runs at a time, and at most one follows it: each event, send or page link that asks for a read
// while one runs waits for it, and the first of them to go on starts the next read, which the others join. Each caller
// awaits and starts in its own answer, where Exact lets the tunnel send. A read that a write made void (readSpacesNow
// answers false) is read again once, in the same run.
let spacesRunning: Promise<void> | null = null;
const readSpaces = async (mac: Connection): Promise<void> => {
  const asked = spacesRunning;
  if (asked) {
    await asked.catch(() => undefined);
    // Another caller started a read after this one asked: it sees this caller's changes too.
    if (spacesRunning) return spacesRunning;
  }
  spacesRunning = (async () => {
    if (!(await readSpacesNow(mac))) await readSpacesNow(mac);
  })().finally(() => {
    spacesRunning = null;
  });
  return spacesRunning;
};
// All the requests of a batch end before the batch answers, also when one fails, so no request of a read runs on
// after the read ends; then the first failure, if any, is the answer.
const allEnded = async <T>(work: Array<Promise<T>>): Promise<T[]> => {
  const ended = await Promise.allSettled(work);
  const failure = ended.find((e): e is PromiseRejectedResult => e.status === 'rejected');
  if (failure) throw failure.reason;
  return ended.map((e) => (e as PromiseFulfilledResult<T>).value);
};
// False when a write that the Mac took after the read started made it void.
const readSpacesNow = async (mac: Connection): Promise<boolean> => {
  spacesRead = false;
  const from = pairing;
  const started = ++spaceReads;
  // `X-Coconut-Team: direct` asks for the direct chats.
  const reply = await mac.request('GET', '/v1/team/rooms', headers('GET', { 'X-Coconut-Team': 'direct' }));
  // A refusal (404 of a Mac without spaces) means no spaces. A failure of the Mac (5xx) leaves the spaces as they were,
  // also those of the cache, and the next read asks again.
  if (reply.status !== 200) {
    if (reply.status < 500 && started > spacesApplied) [liveSpaces, spacesRead, spacesApplied] = [[], true, started];
    return true;
  }
  const spaces = (((await jsonOf(reply)) as { rooms?: LvRoom[] }).rooms ?? []).filter((r) => r.state === 'active');
  const ask = askingAtMost(mac, SPACE_READS);
  // The deleted chats of this read, which apply with its spaces.
  const archived = new Map<string, LiveDirect | null>();
  // A list of chats that failed in this read: the read applies, but counts as no read, so the next sync reads again.
  const failed = { list: false };
  // The spaces, their agents and their chats keep the order of the Mac's lists, whichever answer comes first.
  const listed: LiveSpace[] = await allEnded(spaces.map(async (r) => ({
    space: r.room, name: r.name,
    directs: await directsOf(ask, r, archived, failed),
    ...(r.groups ? { people: r.group_people ?? [], memberName: r.member_name ?? '' } : {}),
  })));
  // A read that started before a write that the Mac took (`wrote`) could undo it on the screen: it changes nothing, and
  // readSpaces reads once more (the update poll can have taken the write's event already).
  if (started <= spacesWritten) return false;
  if (started < spacesApplied) return true;
  spacesApplied = started;
  for (const [id, kept] of archived) {
    if (kept) archivedThreads.set(id, kept);
    else archivedThreads.delete(id);
  }
  liveSpaces = listed;
  // A space that the Mac left is no longer the name of Home.
  if (from === pairing && macSpace !== '' && !listed.some((l) => l.name === macSpace)) {
    macSpace = '';
    // The snapshot that the phone saves holds the name too.
    if (latest) latest.space_name = '';
  }
  spacesRead = !failed.list;
  return true;
};

// The newest read of the spaces that started before the last write of a chat that the Mac took (a send, a new chat, a
// Delete or a Restore of a chat).
let spacesWritten = 0;
const wrote = (): void => {
  spacesWritten = spaceReads;
};
// A message that the Mac took goes into the chat of the thread that its answer names. An answer that names no thread
// (an older Mac, or a send that named none) waits for a read of the spaces.
const tookMessage = async (direct: LiveDirect, made: { thread?: string; message?: LvDirectMessage }): Promise<void> => {
  wrote();
  const message = made.message;
  const into = made.thread && message?.id
    ? liveSpaces.flatMap((t) => t.directs).find((d) => d.space === direct.space && d.id === threadChatId(direct.other, made.thread ?? ''))
    : undefined;
  if (!into || !message) {
    await readSpaces(tunnel as Connection).catch(() => undefined);
    return;
  }
  if (!into.messages.some((m) => m.id === message.id)) into.messages = [...into.messages, message];
};

// The direct chats of a space: each space agent that answers direct messages, and each chat with one that has messages,
// with the newest page of those messages. An older Mac can still list a chat of two people (`directs`): it shows nowhere.
const directsOf = async (ask: Ask, r: LvRoom, archived: Map<string, LiveDirect | null>, failed: { list: boolean }): Promise<LiveDirect[]> => {
  const found = new Map<string, LiveDirect>();
  const add = (other: string, name: string, unread: number, typing = false): void => {
    const known = found.get(other);
    if (known) Object.assign(known, { unread, typing });
    else found.set(other, { id: threadChatId(other, ''), space: r.room, other, name, unread, messages: [], thread: '', title: '', typing, files: r.direct_files === true });
  };
  for (const b of (r.bots ?? []).filter((b) => b.direct === true && !b.this_mac).sort((a, b) => a.name.localeCompare(b.name))) add(b.id, b.name, 0);
  for (const d of r.bot_directs ?? []) if (d.bot) add(d.bot, d.bot_name ?? d.member_name, d.unread ?? 0, (d.typing ?? 0) > 0);
  const talked = new Set((r.bot_directs ?? []).map((d) => d.bot ?? ''));
  const more = await allEnded([...found.values()].filter((d) => talked.has(d.other)).map(async (d): Promise<LiveDirect[]> => {
    const base = `/v1/team/rooms/${encodeURIComponent(r.room)}/directs/${encodeURIComponent(d.other)}`;
    // A space agent: each chat that the list of the Mac has. A list that fails keeps the chats of this agent that the
    // phone holds, and the next sync reads the spaces again (`failed`). The deleted chats come too, marked `archived`,
    // and the phone keeps each one for Restore.
    const listed = await ask('GET', `${base}/threads?archived=include`);
    if (listed.status !== 200) {
      failed.list = true;
      const held = liveSpaces.find((l) => l.space === r.room)?.directs.filter((h) => h.other === d.other) ?? [];
      Object.assign(d, held.find((h) => h.id === d.id) ?? {});
      return held.filter((h) => h.id !== d.id);
    }
    d.thread = 'main';
    d.unread = 0;
    const chats = await allEnded((((await jsonOf(listed)) as { threads?: LvThread[] }).threads ?? []).map(async (t): Promise<LiveDirect | null> => {
      // Deleted chats needs only the title of a deleted chat, so its messages load after Restore.
      if (t.archived === true) {
        archived.set(threadChatId(d.other, t.id), { ...d, id: threadChatId(d.other, t.id), thread: t.id, title: t.title ?? '', unread: 0, typing: false, selfClosed: t.card, messages: [] });
        return null;
      }
      const into = t.id === 'main' ? d : { ...d, id: threadChatId(d.other, t.id), thread: t.id, title: t.title ?? '' };
      // A Mac that names the typing of each chat; an older Mac names only the agent's (`bot_directs`).
      into.typing = t.typing !== undefined ? (t.typing ?? 0) > 0 : d.typing;
      into.unread = t.unread ?? 0;
      into.selfClosed = t.card;
      // The messages that the phone holds stay while the Mac's `changed` and unread count are those of its copy: only a
      // chat that changed asks for its page. A Mac without `changed` gets every page, as before.
      const had = liveSpaces.find((l) => l.space === r.room)?.directs.find((h) => h.id === into.id);
      const same = t.changed !== undefined && !!had && had.messages.length > 0 && had.changed === t.changed && had.unread === into.unread;
      into.messages = same && had ? had.messages : await threadMessages(ask, base, t.id, into.id);
      // A page that failed keeps the old messages (threadMessages) and no `changed`, so the next read asks again.
      into.changed = same || !had || into.messages !== had.messages ? t.changed : undefined;
      // The cost comes when a turn ends, after its last message: the phone asks when the chat changed, when the agent
      // stopped writing, and until it has an answer. While the agent writes, the cost of the turn is not known.
      const ended = had?.typing === true && !into.typing;
      into.usage = usageOff || into.typing || (same && !ended && had?.usage !== undefined) ? had?.usage : await threadUsage(ask, base, t.id, had?.usage);
      archived.set(into.id, null);
      return into === d ? null : into;
    }));
    return chats.filter((c): c is LiveDirect => c !== null);
  }));
  return [...found.values(), ...more.flat(), ...(await groupsOf(ask, r))];
};
// The group chats of a space, each with the newest page of its messages. A chat whose `changed` and unread count are
// those of the phone's copy keeps its messages.
const groupsOf = (ask: Ask, r: LvRoom): Promise<LiveDirect[]> => allEnded((r.groups ?? []).map(async (g): Promise<LiveDirect> => {
  const other = `g-${r.room}-${g.id}`;
  const d: LiveDirect = {
    id: threadChatId(other, ''), space: r.room, other, name: g.name, unread: g.unread ?? 0, messages: [], thread: '', title: g.name, typing: (g.typing ?? 0) > 0, files: false,
    group: { id: g.id, mine: g.mine === true, agent: g.agent ?? '', members: g.members ?? [], createdAt: g.created_at },
  };
  const had = liveSpaces.find((l) => l.space === r.room)?.directs.find((h) => h.id === d.id);
  const same = g.changed !== undefined && !!had && had.changed === g.changed && had.unread === d.unread;
  d.messages = same && had ? had.messages : await threadMessages(ask, chatBase(d), '', d.id);
  d.changed = same || !had || d.messages !== had.messages ? g.changed : undefined;
  // Only a chat with an agent has turns that cost.
  const ended = had?.typing === true && !d.typing;
  d.usage = d.group?.agent === '' || usageOff || d.typing || (same && !ended && had?.usage !== undefined) ? had?.usage : await threadUsage(ask, chatBase(d), 'group', had?.usage);
  return d;
}));
// The name of the agent of a group chat, as each message of the agent names it.
const groupAgentName = (d: LiveDirect): string => (d.group?.agent ? liveSpaces.flatMap((t) => t.directs).find((x) => !x.group && x.other === d.group?.agent)?.name ?? d.messages.find((m) => !m.this_mac && m.writer_name && !d.group?.members.some((p) => p.name === m.writer_name))?.writer_name ?? 'Agent' : '');
// The newest page of one chat with a space agent. A page that fails keeps the messages that the phone had for that chat
// (also those of the cache), only of the same thread: `main` and the one chat of a Mac without chats share an id.
const threadMessages = async (ask: Ask, base: string, thread: string, id: string): Promise<LvDirectMessage[]> => {
  const page = await ask('GET', `${base}/messages?limit=${SPACE_PAGE}${thread === '' ? '' : `&thread=${encodeURIComponent(thread)}`}`);
  if (page.status === 200) return ((await jsonOf(page)) as { messages?: LvDirectMessage[] }).messages ?? [];
  const had = directOf(id);
  return had?.thread === thread ? had.messages : [];
};
// What one chat with a space agent cost. An answer that fails keeps the cost that the phone had.
const threadUsage = async (ask: Ask, base: string, thread: string, had: LvUsage | undefined): Promise<LvUsage | undefined> => {
  const answer = await ask('GET', `${base}/usage${thread === '' || thread === 'group' ? '' : `?thread=${encodeURIComponent(thread)}`}`).catch(() => null);
  // An older Mac has no such route. A chat that the Mac deleted meanwhile answers 404 too, so only `main` decides.
  if (answer?.status === 404 && (thread === '' || thread === 'main')) usageOff = true;
  if (answer?.status !== 200) return had;
  const usage = (await jsonOf(answer)) as Partial<LvUsage>;
  return Array.isArray(usage.turns) ? { cost_usd: usage.cost_usd ?? 0, cost_known: usage.cost_known === true, cost_estimated: usage.cost_estimated === true, tokens: usage.tokens ?? 0, turn_count: usage.turn_count ?? usage.turns.length, turns: usage.turns } : had;
};
const directOf = (chatId: string): LiveDirect | undefined => liveSpaces.flatMap((t) => t.directs).find((d) => d.id === chatId) ?? archivedThreads.get(chatId);
// The chat that a write names: none on a Mac without chats.
const threadOf = (d: LiveDirect): { thread?: string } => (d.thread === '' ? {} : { thread: d.thread });
// A message of a direct chat as a row. A question of an earlier version of the app (`card: ask`) is the agent's words,
// and the answer that the person tapped then (`card: answer`, "Chose: <option>") the person's words.
const SEAT = /^(Coconut, for [^:\n]{1,80}): /;
// The quote of a message that answers another one: its first line, or Photo or the name of its file when it has no
// words; its first photo; and its row, which a tap on the quote goes to.
const quoteOf = (d: LiveDirect, reply: NonNullable<LvDirectMessage['reply']>): Partial<Msg> => {
  const files = reply.files ?? [];
  const picture = files.find(isPicture);
  const photo = (): PhotoRef | undefined => {
    if (!picture || !reply.id) return undefined;
    const file = `d${reply.id}${picture.id}`;
    directPaths.set(file, `${filesBase(d, reply.id)}${encodeURIComponent(picture.id)}`);
    return { key: `file:${file}`, file, url: '', caption: '', width: picture.width ?? 0, height: picture.height ?? 0 };
  };
  return {
    quote: (htmlIn(reply.text) === null ? reply.text.split('\n')[0] : htmlTitle(htmlIn(reply.text) ?? '')) || (picture ? 'Photo' : files[0]?.name ?? ''), quoteAuthor: reply.this_mac ? 'You' : d.group ? reply.writer_name ?? '' : d.name,
    quoteRow: reply.id ? `${d.id}-${reply.id}` : '', quotePhoto: photo(),
  };
};
// MARK: HTML in a chat

// An agent's message that is one HTML document: it starts with `<!doctype html>`, `<html` or a block tag such as `<div`
// and ends with a closing tag, or it is one fenced block marked `html` that holds such a document. A bubble shows Markdown only and escapes raw HTML, so such a message shows as a card that opens the
// document, drawn, full screen. Only an agent's message: the words of a person stay words.
const HTML_FENCE = /^```html[ \t]*\n([\s\S]*?)\n```$/i;
const htmlIn = (text: string): string | null => {
  const t = text.trim();
  const fenced = HTML_FENCE.exec(t);
  const html = fenced ? fenced[1].trim() : t;
  // A document, or a message that is all HTML from its first block tag to its last `>`.
  const whole = /^(<!doctype\s+html|<html[\s>])/i.test(html) || /^<(body|div|section|article|main|header|table|style|svg|h[1-6])[\s>][\s\S]*<\/[a-z0-9]+>$/i.test(html);
  if (!whole || !html.endsWith('>')) return null;
  return html;
};
// An agent's message with HTML marks in its words, not a whole document: `<b>`, `<p>`, `<br>`, `<ul><li>`, `<a href>`
// and the like. A bubble escapes raw HTML, so such a message showed its tags. Its marks become the Markdown that a
// bubble draws (bold, italics, code, links, headings, lists, quotes, rules), and any other tag goes with its words kept.
// Text in Markdown code (a fence or backticks) is left as written, and so is a message with no tag that we know.
const HTML_MARK = /<\/?(p|br|b|strong|i|em|u|s|del|strike|code|pre|a|h[1-6]|ul|ol|li|blockquote|hr|div|span|font|small|sup|sub|mark|table|thead|tbody|tr|td|th|img)\b[^<>]*>/i;
const HTML_ENTITIES: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', '#39': "'", mdash: '—', ndash: '–', hellip: '…', rsquo: '’', lsquo: '‘', rdquo: '”', ldquo: '“', bull: '•', middot: '·', times: '×', rarr: '→', larr: '←', uarr: '↑', darr: '↓' };
const unentity = (t: string): string => t.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+[0-9]*);/gi, (all, name: string) => {
  if (name[0] === '#') {
    const code = name[1] === 'x' || name[1] === 'X' ? parseInt(name.slice(2), 16) : parseInt(name.slice(1), 10);
    return name === '#39' ? "'" : Number.isFinite(code) && code > 0 && code < 0x110000 ? String.fromCodePoint(code) : all;
  }
  return HTML_ENTITIES[name.toLowerCase()] ?? all;
});
const attrOf = (tag: string, name: string): string => {
  const m = new RegExp(`\\s${name}\\s*=\\s*("([^"]*)"|'([^']*)'|([^\\s>]+))`, 'i').exec(tag);
  return m ? unentity(m[2] ?? m[3] ?? m[4] ?? '') : '';
};
// One run of HTML (no Markdown code in it) as Markdown.
const markdownOfHtml = (html: string): string => {
  let t = html.replace(/<!--[\s\S]*?-->/g, '').replace(/<(script|style|head|title)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '');
  // A table: one Markdown table, its first row the head.
  t = t.replace(/<table\b[^>]*>([\s\S]*?)<\/table\s*>/gi, (_, inner: string) => {
    const rows = [...inner.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr\s*>/gi)].map(r => [...r[1].matchAll(/<t([dh])\b[^>]*>([\s\S]*?)<\/t\1\s*>/gi)].map(c => markdownOfHtml(c[2]).replace(/\s*\n\s*/g, ' ').replace(/\|/g, '\\|').trim()));
    const wide = Math.max(0, ...rows.map(r => r.length));
    if (wide === 0) return '';
    const line = (r: string[]) => `| ${[...r, ...Array(wide - r.length).fill('')].join(' | ')} |`;
    return `\n\n${[line(rows[0]), `|${' --- |'.repeat(wide)}`, ...rows.slice(1).map(line)].join('\n')}\n\n`;
  });
  t = t.replace(/<pre\b[^>]*>([\s\S]*?)<\/pre\s*>/gi, (_, inner: string) => `\n\n\`\`\`\n${unentity(inner.replace(/<\/?code\b[^>]*>/gi, '').replace(/<[^>]+>/g, '')).replace(/^\n+|\n+$/g, '')}\n\`\`\`\n\n`);
  t = t.replace(/<code\b[^>]*>([\s\S]*?)<\/code\s*>/gi, (_, inner: string) => `\`${unentity(inner.replace(/<[^>]+>/g, ''))}\``);
  t = t.replace(/<a\b([^>]*)>([\s\S]*?)<\/a\s*>/gi, (all, attrs: string, inner: string) => {
    const href = attrOf(` ${attrs}`, 'href');
    const words = inner.replace(/<[^>]+>/g, '').trim();
    return /^(https?:|mailto:)/i.test(href) ? `[${words || href}](${href.replace(/\)/g, '%29')})` : words;
  });
  t = t.replace(/<img\b([^>]*)>/gi, (_, attrs: string) => {
    const src = attrOf(` ${attrs}`, 'src');
    return /^https:/i.test(src) ? `![${attrOf(` ${attrs}`, 'alt')}](${src})` : attrOf(` ${attrs}`, 'alt');
  });
  t = t.replace(/<h([1-6])\b[^>]*>([\s\S]*?)<\/h\1\s*>/gi, (_, n: string, inner: string) => `\n\n${'#'.repeat(Number(n))} ${inner.replace(/\s*\n\s*/g, ' ').trim()}\n\n`);
  t = t.replace(/<\/?(b|strong)\b[^>]*>/gi, '**').replace(/<\/?(i|em)\b[^>]*>/gi, '*').replace(/<\/?(s|del|strike)\b[^>]*>/gi, '~~');
  t = t.replace(/<br\s*\/?>/gi, '\n').replace(/<hr\b[^>]*>/gi, '\n\n---\n\n');
  t = t.replace(/<blockquote\b[^>]*>([\s\S]*?)<\/blockquote\s*>/gi, (_, inner: string) => `\n\n${markdownOfHtml(inner).trim().split('\n').map(l => `> ${l}`).join('\n')}\n\n`);
  // Lists, the innermost first, so a list in a list indents under its item.
  for (let pass = 0; pass < 6 && /<(ul|ol)\b/i.test(t); pass++) {
    t = t.replace(/<(ul|ol)\b[^>]*>((?:(?!<(?:ul|ol)\b)[\s\S])*?)<\/\1\s*>/gi, (_, kind: string, inner: string) => {
      const items = [...inner.matchAll(/<li\b[^>]*>([\s\S]*?)(?=<li\b|$)/gi)].map(i => i[1].replace(/<\/li\s*>/gi, '').trim().replace(/\n{2,}/g, '\n')).filter(i => i !== '');
      return `\n\n${items.map((item, n) => `${kind.toLowerCase() === 'ol' ? `${n + 1}.` : '-'} ${item.split('\n').map((l, k) => (k === 0 ? l : `  ${l}`)).join('\n')}`).join('\n')}\n\n`;
    });
  }
  t = t.replace(/<\/?(p|div|section|article|header|footer|main)\b[^>]*>/gi, '\n\n');
  t = unentity(t.replace(/<\/?[a-z][a-z0-9-]*\b[^<>]*>/gi, ''));
  return t;
};
const htmlMarksIn = (text: string): string | null => {
  // The parts of the message outside Markdown code: a fence, then a run of backticks.
  const parts = text.split(/(^ {0,3}(?:```|~~~)[^\n]*\n[\s\S]*?^ {0,3}(?:```|~~~)[ \t]*$|`[^`\n]+`)/m);
  if (!parts.some((part, n) => n % 2 === 0 && HTML_MARK.test(part))) return null;
  const md = parts.map((part, n) => (n % 2 === 0 ? markdownOfHtml(part) : part)).join('');
  return md.replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
};
// The title of an HTML document: its `<title>`, else HTML.
const htmlTitle = (html: string): string => {
  const t = /<title[^>]*>([^<]{1,120})<\/title>/i.exec(html)?.[1].replace(/\s+/g, ' ').trim() ?? '';
  return t === '' ? 'HTML' : t.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'");
};
// The HTML that the file viewer draws: the document with a policy before all else that lets it load nothing from the
// web (its styles, scripts, pictures and fonts are its own, inline or `data:`). The viewer runs its scripts in a
// sandbox with no origin, as a page of the Library. The policy does not stop the document from moving its own frame to
// a web address (a `<meta http-equiv="refresh">` or a script that sets `location`): such a document can still tell a
// server that it was opened.
const HTML_POLICY = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline' data:; script-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:">`;
const HTML_VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">';
const safeHtml = (html: string): string => {
  const doctype = /^\s*<!doctype[^>]*>/i.exec(html)?.[0] ?? '';
  const rest = html.slice(doctype.length);
  const viewport = /<meta[^>]+name=["']?viewport/i.test(rest) ? '' : HTML_VIEWPORT;
  return `${doctype || '<!doctype html>'}\n${HTML_POLICY}${viewport}\n${rest}`;
};
const HTML_NAME = /\.x?html?$/i;
// The copy that a chat draws in the row of the message (`html` row): the same document under the same policy, which
// never scrolls by itself (the chat scrolls) and tells the app how tall it is, at once and each time its height
// changes. A frame cannot measure its guest, and the guest runs in a sandbox with no origin, so it says its height in
// a message (`htmlSized` of the view), which is all that the app reads from it.
const HTML_HEIGHT = 'coconut-height:';
const HTML_INLINE = `<style>html{overflow:hidden}</style>`;
const HTML_TELLS = `<script>(function(){var last=0;function tell(){var d=document.documentElement,b=document.body;var h=Math.ceil(Math.max(d.getBoundingClientRect().height,b?b.scrollHeight:0));if(h>0&&h!==last){last=h;parent.postMessage('${HTML_HEIGHT}'+h,'*')}}addEventListener('load',tell);addEventListener('resize',tell);if(window.ResizeObserver)new ResizeObserver(tell).observe(document.documentElement)})()</script>`;
const inlineHtml = (html: string): string => {
  const safe = safeHtml(html);
  const head = safe.indexOf('\n', safe.indexOf(HTML_POLICY)) + 1;
  return `${safe.slice(0, head)}${HTML_INLINE}\n${safe.slice(head)}\n${HTML_TELLS}`;
};
// The inline copy of each `html` row that the phone wrote, by the id of its row: its file, and the document that the
// file holds, so a message whose words changed is written again under another name (drawHtml).
const htmlDrawn = new Map<string, { path: string; html: string }>();
let htmlCount = 0;
// A short name for the words of a document (FNV-1a), for the name of its inline copy.
const htmlMark = (html: string): string => {
  let h = 0x811c9dc5;
  for (let i = 0; i < html.length; i++) h = Math.imul(h ^ html.charCodeAt(i), 0x01000193) >>> 0;
  return h.toString(36);
};

const directRow = (d: LiveDirect, m: LvDirectMessage, at: number): Msg => {
  const id = `${d.id}-${m.id}`;
  const mine = m.this_mac || m.card === 'answer';
  // A message that answers another one quotes its first line.
  const quote = { ...(m.reply ? quoteOf(d, m.reply) : {}), ...reactionView(m.reactions) };
  // A message that the Coconut agent wrote for the person (team_directs.team_seat) names it over the bubble.
  const seat = m.this_mac ? SEAT.exec(m.text) : null;
  if (seat) return message(id, 'text', true, at, m.text.slice(seat[0].length), { author: seat[1], entry: m.id, ...quote });
  // An agent's message that is one Markdown image of a web address is a photo, as in an agent chat. A Mac without a person
  // keeps no file of the Mac (`coconut-file://`): such a line stays text.
  const photo = mine || m.reply ? null : photoIn(m.text);
  if (photo && photo.address.startsWith('https:')) {
    return message(id, 'photos', false, at, '', { author: d.name, entry: m.id, photos: [photoRef(photo.address, photo.caption)], from: `assistant ${d.other}` });
  }
  // An agent's message that is an HTML document: the chat draws it in its row (drawHtml), and a tap opens it full
  // screen (openFile).
  const html = mine || m.card ? null : htmlIn(m.text);
  if (html !== null) {
    const title = htmlTitle(html);
    directFiles.set(id, { path: '', name: title, html });
    return message(id, 'html', false, at, 'HTML · Tap to open', { author: d.group ? m.writer_name ?? '' : d.name, entry: m.id, title, ...quote });
  }
  // An agent's message with HTML marks in its words shows them as Markdown (htmlMarksIn).
  const marked = mine || m.card ? null : htmlMarksIn(m.text);
  // A message of a group chat names its writer.
  return message(id, 'text', mine, at, marked ?? m.text, { author: mine ? '' : d.group ? m.writer_name ?? '' : d.name, entry: m.id, ...quote });
};
// The photos of a chat with a space agent: the files that the phone can make a tile of (FileRules.isImageName).
const PHOTO_TYPE = /^image\/(png|jpe?g|gif|webp|hei[cf])$/i;
const isPicture = (f: { name: string; type: string | null }): boolean => PHOTO_TYPE.test(f.type ?? '') || IMAGE_NAME.test(f.name);
// The route of the files of a message of a chat with a space agent.
const filesBase = (d: LiveDirect, message: string): string => `/v1/team/rooms/${encodeURIComponent(d.space)}/directs/${encodeURIComponent(d.other)}/messages/${encodeURIComponent(message)}/files/`;
// The route of each photo of a chat with a space agent, by its file key: the phone loads it from there (fetchPhoto).
const directPaths = new Map<string, string>();
// The route and the name of each other file of a chat with a space agent, by the id of its row (openFile).
// An HTML document that an agent wrote as a message has no route: its `html` is the file.
const directFiles = new Map<string, { path: string; name: string; html?: string }>();
// A message of a direct chat with its files: its words, one row of its photos, and a file row for each other file.
const directRows = (d: LiveDirect, m: LvDirectMessage, at: number): Msg[] => {
  const files = m.files ?? [];
  if (files.length === 0) return [directRow(d, m, at)];
  const base = filesBase(d, m.id);
  const pictures = files.filter(isPicture);
  // The words of an agent's photo are its caption (`caption` of POST /v1/gateway/files), under the photo and not a
  // bubble of their own, so photos that the agent sends one after another stay one row. Long words stay a bubble.
  const caption = !m.this_mac && pictures.length > 0 && !m.card && m.text.length <= 300 && !m.text.includes('\n') ? m.text : '';
  const photos = pictures.map((f, i): PhotoRef => {
    const file = `d${m.id}${f.id}`;
    directPaths.set(file, base + encodeURIComponent(f.id));
    return { key: `file:${file}`, file, url: '', caption: i === 0 ? caption : '', width: f.width ?? 0, height: f.height ?? 0 };
  });
  const author = m.this_mac ? '' : d.name;
  return [
    ...(m.text === '' || caption !== '' ? [] : [directRow(d, m, at)]),
    ...(photos.length === 0 ? [] : [message(`${d.id}-${m.id}-p`, 'photos', m.this_mac, at, '', { author, entry: m.id, photos, from: m.this_mac ? 'user' : `assistant ${d.other}` })]),
    ...files.filter((f) => !pictures.includes(f)).map((f) => {
      const id = `${d.id}-${m.id}-${f.id}`;
      directFiles.set(id, { path: base + encodeURIComponent(f.id), name: f.name });
      return message(id, 'artifact', m.this_mac, at, bytesText(f.size), { author, entry: m.id, title: f.name });
    }),
  ];
};

// The values of `updates` over those of `values`, by id: a known one in its place, a new one at the end.
const merge = <T extends { id: string }>(updates: T[], values: T[]): T[] => {
  const places = new Map(values.map((v, i) => [v.id, i]));
  const result = [...values];
  for (const value of updates) {
    const at = places.get(value.id);
    if (at === undefined) {
      places.set(value.id, result.length);
      result.push(value);
    } else {
      result[at] = value;
    }
  }
  return result;
};

// The state after a page of updates, as StateUpdates.applying makes it, or null when the page does not follow it.
const applying = (page: Page, snap: Snapshot): Snapshot | null => {
  if (page.after !== snap.cursor) return null;
  if (page.reset) return page.reset.cursor === page.cursor ? page.reset : null;
  if (page.cursor < page.after) return null;
  const next: Snapshot = { ...snap, cursor: page.cursor, server_time: page.server_time };
  if (page.bots) next.bots = page.bots;
  if (page.tasks) next.tasks = merge(page.tasks, snap.tasks);
  if (page.messages || page.removed_messages?.length) {
    // The messages stay in the order they came: `fromSnapshot` orders the messages of each chat, and a sort of every
    // message of the Mac on each page cost the phone's time.
    const gone = new Set(page.removed_messages ?? []);
    next.messages = merge(page.messages ?? [], snap.messages).filter((m) => !gone.has(m.id));
  }
  if (page.collection_deltas) {
    const files = new Set(page.removed_artifacts ?? []);
    next.artifacts = merge(page.artifacts ?? [], snap.artifacts).filter((a) => !files.has(a.id));
  } else if (page.artifacts) next.artifacts = page.artifacts;
  return next;
};

// The messages of the Mac that the search leaves out (OmniSearch.localMessages): one that streams, and one of another
// kind than text, which its row may still show as words.
const unsearched = new Set<string>();

const chatOf = (task: LvTask): string => (task.source_bot_id ? task.bot_id : task.conversation_bot_id ?? task.bot_id);
// The messages that the tasks of a chat hold for the next turn, in the order of the tasks and then of their delivery.
const heldOf = (tasks: LvTask[], chatId: string): Held[] => tasks.flatMap((task) => (chatOf(task) !== chatId ? [] : (task.queued_messages ?? []).map((q): Held => ({
  id: q.id, task: task.id, text: q.text, files: q.attachment_ids ?? [], state: q.state === 'steering' ? 'steering' : 'queued',
}))));
// A model id as a name: claude-opus-5-5 is Claude Opus 5.5.
const modelName = (id: string): string => id.split('-').reduce((name, part) => {
  if (/^\d+$/.test(part) && /\d$/.test(name)) return `${name}.${part}`;
  return `${name}${name === '' ? '' : ' '}${/^\d/.test(part) ? part : part.slice(0, 1).toUpperCase() + part.slice(1)}`;
}, '');

// The models of the fixture: those of preview.json, which `/model` and `/effort` change in memory. A space has no model to choose
// (`main_agent` of `has` is false, and GET /v1/state/settings sends no `model_catalog`).
// The time on the Mac of the last read of its settings: they are read again at most once a
// minute, and at once when an update says that they changed. `settingsGot`: a read of this pairing answered.
let settingsAt = -Infinity;
let settingsGot = false;
let fixtureCatalog: Catalog | null = null;
const catalogNow = (): Catalog | null => {
  if (useLive) return null;
  if (!fixtureCatalog) fixtureCatalog = { default: { ...fx.model_catalog.default }, models: fx.model_catalog.models };
  return fixtureCatalog;
};
const entryOf = (catalog: Catalog, s: Selection): CatalogModel | undefined => catalog.models.find((m) => m.id === s.model && m.provider === s.provider);
// A model in the Model menu: its provider and its id, as ModelCatalogEntry.selectionKey.
const keyOf = (m: { provider: string; id: string }): string => `${m.provider}\u001f${m.id}`;
// The name of the model of a chat, as the working line shows it: the fixture's default.
const modelOfChat = (): string => {
  const catalog = catalogNow();
  const selection = catalog?.default;
  if (!selection) return '';
  return (catalog ? entryOf(catalog, selection)?.name : undefined) ?? modelName(selection.model);
};
// ModelPresentation.effortName, in plain words: none is Off, low is Low, xhigh is Extra high.
const EFFORTS: Record<string, string> = { none: 'Off', xhigh: 'Extra high', max: 'Maximum' };
const effortName = (effort: string): string => EFFORTS[effort] ?? effort.slice(0, 1).toUpperCase() + effort.slice(1);

// The text of a message of files alone: the Mac needs a text for each message, and the chat does not show this one
// (AttachmentOnly).
const ATTACHMENT_ONLY = '[attachment]';
// The epoch of the launch, which the screens give with each read: a time of the contract is from the launch.
let launchAt = 0;
// A message that this phone sends to a chat of the Mac, from Send until a state of the Mac shows it: its rows, at times
// since 1970 (the words and a row for each file, and why it failed), its text as the Mac keeps it, and the ids of the
// chat's messages with that text when it was sent. The Mac answers a message with its task, not the message, so a
// state shows the message when it has a message of the person with that text and a new id. Each state shows the rows
// of the sends that it does not show yet after its own rows. A failure stays until the next send of the chat, and a
// send that went and that two states do not show goes with the third (`states`). `id` names its row in the queue, and
// `files` counts its files.
interface Outgoing { id: string; rows: Msg[]; text: string; files: number; before: Set<string>; went: boolean; states: number; failed: boolean }
const outgoing = new Map<string, Outgoing[]>();
// The messages to a space agent that its Mac accepted and that no read of the chat holds yet.
const accepted = (chatId: string): Outgoing[] => (outgoing.get(chatId) ?? []).filter((o) => o.went);
// The number of the last send, for the ids of its rows (`out-<n>`). Each state of the Mac counts its own rows from 0
// again, and the rows of a send outlive states.
let sends = 0;
const shows = (snap: Snapshot, chatId: string, send: Outgoing): boolean => snap.messages.some((m) =>
  m.bot_id === chatId && m.role === 'user' && m.kind === 'text' && m.text.trim() === send.text && !send.before.has(m.id));
// A message that shows and has yet to go, by its chat: what `queueMessage` took for `sendMessage`, and its rows in a
// chat of the Mac. `at` is from the launch.
// `reply` is the message that it answers: its ID in an agent's chat, its entry in a chat with a space agent, or empty.
const unsent = new Map<string, { words: string; files: PickedFile[]; photos: string[]; at: number; send: Outgoing | null; reply: string }>();

// The messages of a chat that it shows (TranscriptPresentation.visibleMessages, see GENERIC_PROGRESS).
const visible = (messages: LvMessage[], artifacts: Map<string, LvArtifact>): LvMessage[] => {
  // The tasks whose agent gave a real result: a generic "Done" of theirs says nothing more.
  const answered = new Set<string>();
  for (const o of messages) {
    if (o.task_id && o.role === 'assistant' && ['text', 'artifact', 'decision'].includes(o.kind) && o.text !== '' && !isLabel(o.text, GENERIC_DONE)) {
      answered.add(`${o.task_id} ${o.sender_bot_id ?? o.bot_id}`);
    }
  }
  return messages.filter((m) => {
    const text = m.text.trim();
    if (m.streaming && (text === '' || '[SILENT]'.startsWith(text))) return false;
    // A question for the person of an earlier version of the app has no words of its own: it makes no row.
    if (m.kind === 'decision' && text === '') return false;
    if (m.reaction_event) return false;
    if (['text', 'bot_exchange'].includes(m.kind) && (m.role === 'assistant' || !!m.sender_bot_id) && !m.decision_id && !m.artifact_id && text === '[SILENT]') return false;
    if (m.role === 'system' && !m.decision_id && !m.artifact_id && !(m.recipient_bot_ids ?? []).length && !m.streaming
      && (['policy.updated', 'settings.updated'].includes(m.kind) || (m.kind === 'activity' && !m.task_id && !m.thread_id && text === LEGACY_SETTINGS))) return false;
    const completion = m.kind === 'activity' || (m.kind === 'text' && m.role === 'assistant' && !m.decision_id && !(m.recipient_bot_ids ?? []).length && !m.streaming);
    if (completion && m.task_id && isLabel(m.text, GENERIC_DONE) && answered.has(`${m.task_id} ${m.sender_bot_id ?? m.bot_id}`)) return false;
    if (m.kind === 'activity') return !isLabel(m.text, GENERIC_PROGRESS);
    if (m.kind === 'text' && text === '') return false;
    if (m.kind === 'text' && m.role === 'user' && text === ATTACHMENT_ONLY) return false;
    // Older workers saved the answer of a task twice: as its result and as a message.
    const artifact = m.kind === 'artifact' && m.artifact_id ? artifacts.get(m.artifact_id) : undefined;
    if (!artifact || artifact.kind !== 'task' || artifact.status !== 'completed' || artifact.url || !artifact.preview || !m.task_id) return true;
    return !messages.some((a) => a.task_id === m.task_id && a.kind === 'text' && a.role === 'assistant' && !a.streaming
      && !(a.recipient_bot_ids ?? []).length && (a.sender_bot_id ?? a.bot_id) === (m.sender_bot_id ?? m.bot_id) && a.text.startsWith(artifact.preview));
  });
};

// A new name of a chat in this phone's state: an agent's goes to each of its chats, its row and its place in the menus.
const relabel = (s: State, chat: ChatState, to: string): void => {
  if (chat.id === chat.agentId) {
    for (const c of s.chats.values()) if (c.agentId === chat.id && c.id !== chat.id) Object.assign(c, { agentName: to, title: `${to} · ${c.label}` });
    for (const p of s.agents) if (p.id === chat.id) p.name = to;
    Object.assign(chat, { agentName: to, title: to, label: to });
  } else Object.assign(chat, { label: to, title: `${chat.agentName} · ${to}` });
  version += 1;
};

// "This turn stopped: <reason>" for the summary of a failed task: its first sentence in plain words. An error of the
// model's service that the Mac passes on as it came (an "API Error" with its JSON) reads as that.
const stoppedLine = (summary: string): string => {
  const said = summary.replace(/^Task failed:\s*/i, '').trim();
  const raw = said === '' || /^api error|[{}]/i.test(said);
  const first = raw ? 'The model’s service had an error.' : (said.match(/^.+?[.!?](?=\s|$)/)?.[0] ?? said).slice(0, 160);
  return `This turn stopped: ${/^[A-Z][a-z]/.test(first) ? first[0].toLowerCase() + first.slice(1) : first}`;
};

// A message of the Mac as a row of its chat (TranscriptMessageRow): a photo, a file, a page of the Library, a
// background process that ended, an activity line or a bubble. `names` are the names of the Mac's agents.
const rowOfMessage = (m: LvMessage, at: number, artifacts: Map<string, LvArtifact>, names: Map<string, string>, handoff?: (m: LvMessage) => { id: string; title: string } | null): Msg => {
  // A hand-off of an agent to another one in its own chat: a link row to the chat that took the work.
  const passed = handoff?.(m);
  if (passed) return message(m.id, 'handoff', false, at, names.get((m.recipient_bot_ids ?? [])[0]) ?? '', { title: passed.title, detail: passed.id });
  const mine = m.role === 'user';
  // Who wrote a message to another agent, and to whom: the sender, an arrow and the others.
  const recipients = m.recipient_bot_ids ?? [];
  const to = recipients.length === 1 && recipients[0] === m.bot_id ? [] : recipients;
  const toNames = to.map((id) => names.get(id) ?? 'Deleted agent').join(', ');
  const from = m.sender_bot_id ?? '';
  const sender = from !== '' && names.has(from) && (from !== m.bot_id || recipients.length > 0)
    ? `${names.get(from)}${toNames === '' ? '' : ` → ${toNames}`}`
    : from !== '' && from !== m.bot_id ? 'Deleted agent' : mine && toNames !== '' ? `To ${toNames}` : '';
  // The message that this one answers: a quoted message or page.
  const quote = m.reply_to?.text ?? '';
  const quoteAuthor = !m.reply_to ? '' : m.reply_to.role === 'document' ? 'Library page' : m.reply_to.author;
  const base = { sender, quote, quoteAuthor, from: `${m.role} ${[m.sender_bot_id ?? m.bot_id, ...recipients].join(' ')}`, reactions: m.reactions ?? [], streaming: m.streaming === true };
  // An image that the person attached shows as the image, and so does a reply of an agent that is one image.
  const artifact = m.artifact_id ? artifacts.get(m.artifact_id) : undefined;
  if (mine && m.kind === 'artifact' && m.artifact_id && IMAGE_NAME.test(m.text)) {
    return message(m.id, 'photos', true, at, '', { ...base, photos: [photoRef(`coconut-file://${m.artifact_id}`, '')] });
  }
  const photo = !mine && m.role === 'assistant' && m.kind === 'text' && !m.streaming && !m.decision_id && !m.artifact_id && !m.reply_to && !m.work_context
    ? photoIn(m.text) : null;
  if (photo) return message(m.id, 'photos', false, at, '', { ...base, photos: [photoRef(photo.address, photo.caption)] });
  if (artifact) return message(m.id, 'artifact', mine, at, artifact.preview, { ...base, title: artifact.title });
  if (m.kind === 'document') return message(m.id, 'page', false, at, '', { ...base, title: m.text.trim() || 'Library page', detail: m.document_id ?? '' });
  const notice = m.role === 'assistant' ? m.process_notice : null;
  if (notice) {
    // ProcessNoticeRow: "Finished in coconut" or "Failed · exit 2", with the run time. A failure shows the last lines
    // of its output at once; the command shows on a tap.
    const status = (notice.ok ? 'Finished' : 'Failed') + (notice.place ? ` in ${notice.place}` : '');
    const caption = [status, !notice.ok && notice.exit_code != null ? `exit ${notice.exit_code}` : '', notice.duration ?? ''].filter((part) => part !== '').join(' · ');
    return message(m.id, 'process', false, at, caption, {
      ...base, title: notice.label || notice.command || 'Background task', detail: notice.ok ? said(notice.command) : said(notice.output) || said(notice.command),
      failed: !notice.ok,
    });
  }
  if (m.kind === 'activity') return message(m.id, 'activity', false, at, m.text, base);
  // The Mac's note of a turn that failed (an agent's `status` message; a Stop's is the system's) is a quiet line where it
  // happened, not words of the agent.
  if (m.kind === 'status' && m.role === 'assistant') return message(m.id, 'activity', false, at, stoppedLine(m.text), base);
  return message(m.id, 'text', mine, at, m.text, {
    ...base, reads: mine && m.kind === 'text',
    fixed: m.kind !== 'text' || (m.role !== 'user' && m.role !== 'assistant'),
  });
};

const fromSnapshot = (snap: Snapshot): State => {
  const server = parse(snap.server_time);
  const rel = (iso: string): number => parse(iso) - server;
  // An archived chat shows too: Idle has it among the others, since the person merged Idle and Archived. A message of the person brings it back on the Mac.
  const bots = snap.bots;
  // A chat belongs to the agent that `chat_of` names; a chat of an older Mac without it, to the agent of its profile.
  const agentById = new Map(bots.filter((b) => !b.chat_of).map((b) => [b.id, b]));
  const agentOfProfile = new Map(bots.filter((b) => b.project === true && !b.archived).map((b) => [b.profile, b]));
  const artifacts = new Map(snap.artifacts.map((a) => [a.id, a]));
  unsearched.clear();
  for (const m of snap.messages) if (m.kind !== 'text' || m.streaming) unsearched.add(m.id);
  const byBot = new Map<string, LvMessage[]>();
  for (const m of snap.messages) {
    const list = byBot.get(m.bot_id);
    if (list) list.push(m);
    else byBot.set(m.bot_id, [m]);
  }
  const bySent = (a: LvMessage, b: LvMessage): number =>
    (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  // A message of the main agent to another agent names the task of that agent: its chat and title.
  const taskById = new Map(snap.tasks.map((task) => [task.id, task]));
  const botById = new Map(bots.map((b) => [b.id, b]));
  const handoffOf = (m: LvMessage): { id: string; title: string } | null => {
    const to = (m.recipient_bot_ids ?? []).filter((id) => id !== m.bot_id);
    if (m.sender_bot_id !== m.bot_id || to.length === 0) return null;
    const task = m.task_id ? taskById.get(m.task_id) : undefined;
    const chatKey = task ? chatOf(task) : to[0];
    const target = botById.get(chatKey);
    return { id: chatKey, title: said(target?.chat_title) || said(task?.title) || target?.name || 'A chat' };
  };
  const chats = new Map<string, ChatState>();
  const agents: Agent[] = [];
  const names = new Map(bots.map((b) => [b.id, b.name]));
  const mainId = bots.find((b) => b.coconut === true)?.id ?? '';
  const queues = snap.tasks.filter((t) => (t.queued_messages ?? []).length > 0);
  // A held message that left its task's list while the task went on was taken by a turn; one that left it with a Stop
  // was not.
  const holding = new Set(queues.flatMap((t) => (t.queued_messages ?? []).map((q) => q.id)));
  const statusOf = new Map(snap.tasks.map((t) => [t.id, t.status]));
  for (const [id, holder] of everHeld) {
    const status = statusOf.get(holder) ?? '';
    if (!holding.has(id) && status !== '' && status !== 'cancelled' && status !== 'failed') taken.add(id);
  }
  for (const bot of bots) {
    const root = !bot.chat_of ? bot : agentById.get(bot.chat_of) ?? agentOfProfile.get(bot.profile) ?? bot;
    const agent = agentNameOf(root);
    if (!bot.chat_of && !bot.archived) agents.push({ id: bot.id, name: agent });
    // The messages that wait for the next turn stay in the chat as bubbles (Delivered), and the ones that the person
    // deleted go at once.
    const queue = heldOf(queues, bot.id);
    for (const h of queue) everHeld.set(h.id, h.task);
    const own = byBot.get(bot.id) ?? [];
    const messages = visible(own.sort(bySent), artifacts).map((m) => rowOfMessage(m, rel(m.created_at), artifacts, names, bot.coconut === true ? handoffOf : undefined));
    // What this phone sends to the chat and the Mac does not show yet.
    const sends = (outgoing.get(bot.id) ?? []).filter((send) => !shows(snap, bot.id, send) && !(send.went && ++send.states > 2));
    if (sends.length > 0) outgoing.set(bot.id, sends);
    else outgoing.delete(bot.id);
    for (const send of sends) for (const row of send.rows) messages.push({ ...row, at: row.at - server });
    // A chat that nobody wrote in shows nowhere (AgentChats.isBlank), but an agent's own and a starred chat always show. An
    // archived one shows only under Deleted chats of You.
    const unread = bot.unread_count;
    if (messages.length === 0 && queue.length === 0 && unread === 0 && bot.status === 'idle' && !bot.pinned && !!bot.chat_of) continue;
    // A further chat of an agent has a title of its own, which the list names after the agent (Bot.listName).
    // A chat that opened with files alone has the title `[attachment]` on the Mac: its files name it, as in the chat that the phone made.
    const lead: Array<{ name: string; type: string }> = [];
    for (const m of messages) {
      if (m.kind === 'photos') lead.push({ name: 'Photo.jpg', type: 'image/jpeg' });
      else if (m.kind === 'artifact') lead.push({ name: m.title, type: '' });
      else break;
    }
    const titled = said(bot.chat_title);
    const label = bot.chat_of ? (titled === '' || titled === ATTACHMENT_ONLY ? filesTitle(lead) : titled) || UNTITLED : agentNameOf(bot);
    chats.set(bot.id, {
      id: bot.id, kind: 'agent', agentId: root.id, agentName: agent, title: bot.chat_of ? `${agent} · ${label}` : label, label,
      messages, run: null, unread, readMark: bot.last_read_message_id ?? '',
      archived: bot.archived, muted: bot.notifications === false, queue, coconut: bot.coconut === true,
      renamable: bot.coconut !== true,
    });
  }
  for (const task of snap.tasks) {
    const chat = chats.get(task.bot_id);
    if (!chat) continue;
    if (task.status === 'working') {
      // The newest step that the Mac reported: what the agent does now, and since when (AppStore.runningPhase).
      chat.run = {
        startedAt: rel(task.phase_started_at ?? task.created_at), turnAt: rel(task.turn_started_at ?? task.phase_started_at ?? task.created_at),
        phase: (task.phase && PHASES[task.phase]) || PHASES.working, detail: task.phase_detail ?? '',
      };
    }
  }
  const directs = liveSpaces.flatMap((t) => t.directs);
  for (const kept of archivedThreads.values()) if (!directs.some((d) => d.id === kept.id && d.messages.length > 0)) directs.push(kept);
  // The typing sign names the agent, not one chat: it shows in the chat of that agent with the newest
  // message, and stays there between the agent's short first message and the long one that follows.
  const newestOf = (d: LiveDirect): number => Math.max(-Infinity, ...d.messages.map((m) => parse(m.created_at)));
  const typingIn = new Map<string, LiveDirect>();
  for (const d of directs) {
    const was = typingIn.get(d.other);
    if (d.typing && (!was || newestOf(d) > newestOf(was))) typingIn.set(d.other, d);
  }
  for (const d of directs) {
    // A chat that its first message opened with files and no words has no title on the Mac: the files name it.
    // The title comes from the first message while the whole chat is loaded, and the last such title is kept for a newest
    // page that no longer holds the first message. The Mac names a chat by the ID of its first message.
    const opener = [...d.messages].sort((a, b) => a.first - b.first)[0];
    const whole = d.messages.length > 0 && (d.messages.length < SPACE_PAGE || opener.id === d.thread);
    const opened = !whole ? openedTitle.get(d.id) ?? '' : d.thread !== '' && d.thread !== 'main' ? filesTitle((opener?.files ?? []).map((f) => ({ name: f.name, type: f.type ?? '' }))) : '';
    if (whole) openedTitle.set(d.id, opened);
    const label = d.title || opened || d.name;
    outgoing.set(d.id, (outgoing.get(d.id) ?? []).filter((o) => !o.went || !d.messages.some((m) => m.id === o.id)));
    // A space agent of another Mac works while its typing sign shows (`typing`: the seconds left of the sign).
    const newest = [...d.messages].sort((a, b) => b.first - a.first)[0];
    const run = typingIn.get(d.other) === d ? { startedAt: newest ? rel(newest.created_at) : 0, phase: PHASES.working, detail: '' } : null;
    // The reply that the agent writes now is the last row, until its whole message comes. A start of `[SILENT]` shows nothing.
    const draft = liveDrafts.find((w) => w.room === d.space && w.bot === d.other && w.thread === (d.thread || 'main'));
    const coming = draft?.text.trim() ?? '';
    chats.set(d.id, {
      id: d.id, kind: 'direct', agentId: '', agentName: d.name, title: label, label,
      run, unread: d.unread, readMark: '', queue: [], coconut: false,
      messages: [...[...d.messages].sort((a, b) => a.first - b.first).flatMap((m) => directRows(d, m, rel(m.created_at))),
        ...(outgoing.get(d.id) ?? []).flatMap((o) => o.rows.map((row) => ({ ...row, at: row.at - server }))),
        ...(draft && coming !== '' && !'[SILENT]'.startsWith(coming) ? [message(`${d.id}-draft`, 'text', false, rel(draft.created_at), draft.text, { author: d.name, streaming: true })] : [])],
      archived: archivedThreads.has(d.id), directAgent: d.other, thread: d.thread, selfClosed: d.selfClosed,
      ...(d.group ? { group: d.group, groupAgent: groupAgentName(d) } : {}),
    });
  }
  const state: State = { zero: server, chats, agents, spaceName: liveSpaces[0]?.name ?? '', counter: 0, mainId };
  for (const [key, shown] of showing) if (!shown.apply(state) || (shown.left -= 1) <= 0) showing.delete(key);
  return state;
};

// MARK: The pairing

// What this phone keeps of its pairing, in the Keychain (secret.keep): the Mac's route and key, the phone's key, the
// device token of the Mac's Coconuts and the relay's client token.
interface Pairing {
  route: string;
  macKey: string;
  macName: string;
  deviceId: string;
  token: string;
  client: string;
  privateKey: string;
  publicKey: string;
}

// The pairing that a read of the Keychain found, or null once this run forgot it (`forget`). A read that found none or
// failed leaves it undefined, so the next call reads the Keychain again: a Keychain that does not answer at a launch
// answers later.
let pairing: Pairing | null | undefined;
// The last read of the Keychain failed: the phone cannot tell whether it is paired.
let pairingFailed = false;
// What this run of the app last sent to PUT /v1/device/push (registerPhonePush).
let pushedAs = '';
const loadPairing = (store: Store): Pairing | null => {
  if (pairing === undefined) {
    let value: string | null = null;
    try {
      value = store.get(SAVED);
      pairingFailed = false;
    } catch {
      pairingFailed = true;
    }
    try {
      if (value) pairing = JSON.parse(value) as Pairing;
    } catch {
      // A damaged value is no pairing.
    }
  }
  return pairing ?? null;
};
// The relay route of this phone ends with its pairing (dropRoute); a second call finds nothing kept.
const dropPushRoute = (store: Store): Promise<void> => dropRoute({ relay: RELAY, fetch, resetAttestation, get: () => store.get(PUSH) }, () => {
  try {
    store.forget(PUSH);
  } catch {
    // Nothing kept.
  }
});
// A phone that is no longer paired keeps nothing of the Mac: not its keys, its state, its cache or its models.
const forget = (store: Store, storage: Storage): void => {
  pairing = null;
  [rawFile, lastArranged] = [null, null];
  liveState = undefined;
  macNotify = undefined;
  macSchedule = null;
  lastPush = null;
  notifyRead = -1;
  [latest, keptSnap] = [null, null];
  cached = false;
  settingsGot = false;
  openedTitle.clear();
  archivedThreads.clear();
  outgoing.clear();
  unsent.clear();
  pageList = [];
  listedList = [];
  keyedPages.clear();
  pageAgents = [];
  spaceRows = [];
  kitOfMac = '';
  keptAt = undefined;
  listApplied = ++listReads;
  spendOff = false;
  pageEdits.clear();
  showing.clear();
  toSend.clear();
  issueActs.clear();
  issueTicks.clear();
  notifyPending.clear();
  schedulePending.clear();
  pageListOpens = -1;
  liveSpaces = [];
  spacesRead = false;
  directFiles.clear();
  directPaths.clear();
  kept.clear();
  unloadable.clear();
  macSpace = '';
  for (const folder of [FILES, PHOTOS, PAGES]) void storage.fs.readdir(folder).then((names) => Promise.all(names.map((name) => storage.fs.rm(`${folder}/${name}`)))).catch(() => undefined);
  pairs += 1;
  try {
    store.forget(SAVED);
  } catch {
    // Nothing kept.
  }
  void dropPushRoute(store);
  void withCache(storage, (db) => db.execute('DELETE FROM snapshot')).catch(() => undefined);
};

// The code that this phone shows, and the setup that the Mac sealed into its box.
let box: Box | null = null;
let setup: Setup | null = null;
let pairKeys: Keys | null = null;
// Pairings made since launch: the screens read the Keychain again after each.
let pairs = 0;

const boxRequest = (method: string, path = ''): Promise<Response> => fetch(`${RELAY}/v1/rendezvous/${box?.id ?? ''}${path}`, {
  method, headers: { Authorization: `Bearer ${box?.token ?? ''}` },
});

// MARK: The connection

// One socket of the relay, and the bytes it brought that no answer took yet.
interface Conn {
  key: string;
  socket: StreamSocket | null;
  open: boolean;
  ended: string;
  queue: Uint8Array[];
  waiters: Array<{ resolve: (bytes: Uint8Array) => void; reject: (error: Error) => void }>;
  n: number;
}

// The plan of a round: what its socket ticket authorizes, and the handshake that follows.
interface Plan {
  kind: 'pair' | 'token';
  route: string;
  macKey: Uint8Array;
  keys: Keys;
  psk: Uint8Array | null;
}

const tickets = new Map<string, { ticket: string; plan: Plan }>();
let conn: Conn | null = null;
let plan: Plan | null = null;
type Connection = Pick<Tunnel, 'request'>;
const localConnection: Connection = {
  async request(method, path, headers, body, patience) {
    const { Accept, 'Content-Type': contentType, 'Idempotency-Key': key } = headers;
    const response = await localFetch(`/service${path}`, {
      method,
      headers: { ...(Accept ? { Accept } : {}), ...(contentType ? { 'Content-Type': contentType } : {}),
        ...(key ? { 'Idempotency-Key': key } : {}) },
      body: method === 'GET' || !body ? undefined : new Uint8Array(body).buffer, exactTimeout: patience ?? LONG_POLL,
    });
    const result: Record<string, string> = {};
    response.headers.forEach((value, name) => { result[name.toLowerCase()] = value; });
    return { status: response.status, headers: result, body: new Uint8Array(await response.arrayBuffer()) };
  },
};
let tunnel: (Tunnel | Connection) | null = null;
let tunnelKey = '';
let version = 0;
// Each update of the Mac that says a page of the Library changed: the open page and a page tab read it again.
let pagesChanged = 0;
let lastError = '';
// Whether the last error only says that a socket ended after its round read the Mac: no fault that the screens show.
let quiet = false;
// The Mac's state as it came, with every update since merged in: what the screens show, and where the next read of
// updates starts (its cursor). It outlives a round, so a new socket asks only for what changed meanwhile.
let latest: Snapshot | null = null;
// The state that the phone kept (`openKept`), until the Mac answers: the base of a rebuild before `latest` is set.
let keptSnap: Snapshot | null = null;
// The round that read the Mac once: its next reads wait on the Mac for a change.
let polled = '';
// The chat on the screen while the app is in front (`viewChat`), or none: each read of updates names it.
let viewing = '';

// The error of the last try, and whether it is quiet. A change moves the version, so the screens show the banner of the
// error, or drop it.
const settle = (error: string, lost = false): void => {
  if (error === lastError && lost === quiet) return;
  lastError = error;
  quiet = lost;
  version += 1;
};

// A turn of its own for the next step, so long work spreads over turns that each stay inside the budget.
const pause: Pause = () => {
  const scheduler = (globalThis as { scheduler?: { yield(): Promise<void> } }).scheduler;
  return scheduler ? scheduler.yield() : noPause();
};

const RELAY_ERRORS: Record<string, string> = {
  mac_offline: 'Your Mac does not answer. Check that it is awake.',
  host_reconnected: 'Your Mac connected again.',
  revoked: 'This phone is no longer paired with your Mac.',
  closed: 'Your Mac closed the connection.',
};
// Why a socket ended without a word of the relay: it had opened, or the relay refused it before it opened.
const LOST = 'The connection to your Mac ended.';
const REFUSED = 'Coconuts could not connect to your Mac.';

const end = (c: Conn, reason: string): void => {
  if (c.ended !== '') return;
  c.ended = reason;
  for (const w of c.waiters.splice(0)) w.reject(new Error(reason));
};

const linkOf = (c: Conn): Link => ({
  send(bytes: Uint8Array): void {
    if (!c.socket || c.ended !== '') throw new Error(c.ended || 'The connection to your Mac is not open.');
    c.socket.send(bytes);
  },
  async next(patience: number): Promise<Uint8Array> {
    const queued = c.queue.shift();
    if (queued) return queued;
    if (c.ended !== '') throw new Error(c.ended);
    const bytes = await new Promise<Uint8Array>((resolve, reject) => {
      const timer = setTimeout(() => {
        c.waiters = c.waiters.filter((w) => w.reject !== fail);
        reject(new Error('Your Mac did not answer in time.'));
      }, patience);
      const fail = (error: Error): void => {
        clearTimeout(timer);
        reject(error);
      };
      c.waiters.push({ resolve: (b) => { clearTimeout(timer); resolve(b); }, reject: fail });
    });
    // The mapper woke this answer inside another answer's turn: go on in a turn of its own. An answer that was let go
    // meanwhile fails there, and the message stays for the next reader.
    try {
      await pause();
    } catch (error) {
      c.queue.unshift(bytes);
      throw error;
    }
    return bytes;
  },
  unread(bytes: Uint8Array): void {
    c.queue.unshift(bytes);
  },
  open: () => c.ended === '',
  pause,
});

const headers = (method: string, extra: Record<string, string> = {}): Record<string, string> => {
  const out: Record<string, string> = { Accept: 'application/json', ...extra };
  if (!LOCAL && pairing) out.Authorization = `Bearer ${pairing.token}`;
  if (method !== 'GET') {
    out['Content-Type'] = 'application/json';
    out['Idempotency-Key'] ??= crypto.randomUUID();
  }
  return out;
};

const failureOf = (reply: Reply): string => {
  try {
    const body = JSON.parse(text(reply.body)) as { error?: string };
    if (body.error) return body.error;
  } catch {
    // Not JSON.
  }
  return `Your Mac could not do this (error ${reply.status}).`;
};
// The code of a refusal that the phone acts on.
const codeOf = (reply: Reply): string => {
  try {
    const code = (JSON.parse(text(reply.body)) as { code?: unknown }).code;
    return typeof code === 'string' ? code : '';
  } catch {
    return '';
  }
};

// Whether the session of the open socket takes requests. A new round (`prepare`) lets the socket of the last one go at
// once, so a write waits for the new one. `writing`: the writes that wait for their answer (`wakeRound`).
let roundKey = '';
let writing = 0;
const connected = (): boolean => LOCAL ? tunnel === localConnection
  : tunnel !== null && 'session' in tunnel && !tunnel.session.broken && conn !== null && conn.ended === '' && tunnelKey === conn.key && conn.key === roundKey;
// How long a write waits for the connection, and how often it looks.
const CONNECT_WAIT = 25000;
const CONNECT_LOOK = 250;
// True once `ready` holds, false when it did not within that wait.
const until = async (ready: () => boolean): Promise<boolean> => {
  for (let waited = 0; !ready(); waited += CONNECT_LOOK) {
    if (waited >= CONNECT_WAIT) return false;
    await new Promise<void>((resolve) => setTimeout(resolve, CONNECT_LOOK));
  }
  return true;
};

// A write to the Mac on the open connection: a value as JSON, or the bytes of a JSON body made already. It returns the
// answer's JSON, or throws the Mac's reason. A write that comes while there is no connection (a round ended, and the
// next one connects) waits for the next one, and
// says why the Mac cannot be reached only when none comes.
const write = async (method: string, path: string, body: unknown, key?: string): Promise<unknown> => {
  if (!(await until(connected))) throw new Error(lastError || 'Your Mac is not connected.');
  const t = tunnel as Connection;
  const from = pairing;
  const bytes = body instanceof Uint8Array ? body : utf8(JSON.stringify(body ?? {}));
  // A read (GET) is safe to lose with its socket, so it does not hold a new round back.
  const counted = method === 'GET' ? 0 : 1;
  writing += counted;
  let reply: Reply;
  try {
    reply = await t.request(method, path, headers(method, key ? { 'Idempotency-Key': key } : {}), bytes);
  } finally {
    writing -= counted;
  }
  if (reply.status < 200 || reply.status >= 300) throw Object.assign(new Error(failureOf(reply)), { status: reply.status, code: codeOf(reply), from });
  return reply.body.length > 0 ? JSON.parse(text(reply.body)) : {};
};

// Whether the Mac refused a route because it does not know it, as a Mac from before the route does: 404 or 405, or its
// refusal of each unknown route of a phone (503 with the code `team_only`).
const oldMac = (error: unknown): boolean => !cut(error) && ([404, 405].includes((error as { status?: number }).status ?? 0) || (error as { code?: string }).code === 'team_only');
// The members of the fixture's space with what each sees, and who looked at the view of the person (team-preview.json).
// Times are minutes before the launch (`ago`). A chat with no name is a private one.
const fixtureMembers = fixtureSpace.members as { member: string; name: string; layout: string; by: string; text: string; pins: string[]; chats: { kind: string; name?: string; ago: number }[] }[];
const fixtureViews = fixtureSpace.views as { viewer: string; viewer_name: string; ago: number }[];
// A member of the fixture as the Mac lists it (GET /v1/team/rooms/<space>/prefs).
const fixturePrefs = (m: (typeof fixtureMembers)[number], variant = '') => ({
  member: m.member,
  name: m.name,
  layout: { id: m.layout, name: (fixtureSpace.layout.layouts as { id: string; name: string }[]).find((l) => l.id === m.layout)?.name ?? m.layout, by: variant !== FIXTURE_CASES.placed ? m.by : m.member === 'leo' ? 'company' : m.member === 'ines' ? 'later' : m.by },
  text: { value: m.text, by: m.text === 'normal' ? 'default' : 'choice' },
  pins: m.pins,
});
// The space of this phone with the member ID of its person, for the routes of a view: the active space of the Mac's list.
const viewRoom = async (): Promise<LvRoom | undefined> => {
  const rooms = ((await write('GET', '/v1/team/rooms', new Uint8Array())) as { rooms?: LvRoom[] }).rooms ?? [];
  return rooms.find((r) => r.room === liveSpaces[0]?.space) ?? rooms.find((r) => r.state === 'active');
};
// The switches of a space (backend/coconut/space_settings.py).
const SPACE_FEATURES = ['ai_spend', 'group_chats', 'chat_costs'];

// Whether a write failed with no reply of the Mac: the connection ended, was refused or never opened, or the Mac did not
// answer in time. A refusal of the Mac has a `status`. This is the one place that tells the two apart.
const cut = (error: unknown): boolean => error instanceof Error && !('status' in error);

// MARK: The queue of the fixture

// A queued message of a chat, as the screens read it now.
const queuedIn = (chatId: string, id: string): { chat: ChatState | undefined; held: Held | undefined } => {
  const chat = ensure().chats.get(chatId);
  return { chat, held: chat?.queue.find((h) => h.id === id) };
};
// A message that the person can edit or delete: one that no turn has yet.
const changes = (h: Held): boolean => h.state === 'queued' && h.task !== '';
// MARK: Attachments

// The largest file that the Mac takes (`_attachment` in backend/coconut/service.py, FileRules.largest), and the longest
// side of a photo that goes as it is (FileFit.longestSide).
const LARGEST = 4 * 1024 * 1024;
const LONGEST_SIDE = 2400;
const SIZE_TEXT = 'Choose a file between 1 byte and 4 MB.';
const CANNOT_SEND = 'This file cannot be sent.';
// `_validate_attachments`: a message takes at most 20 files.
const MOST_FILES = 20;
// A message of a chat with a space agent takes at most 4 files (MAX_FILES in backend/coconut/team_store.py).
const SPACE_FILES = 4;
// The most files that one message of a chat takes: a chat with a space agent takes them only when its Mac says so
// (`direct_files`), at most SPACE_FILES.
const fileLimit = (chatId: string, kind: string, live: boolean): number =>
  kind !== 'direct' || !live ? MOST_FILES : directOf(chatId)?.files === true ? SPACE_FILES : 0;
// What one answer may send on a socket in all its turns: 1 MiB (Exact, LLP 1016.000 D7, `socket answer exceeds 1 MiB`).
// A message and its files go in one answer (`sendMessage`), so they share it: the files of a message can take about
// 750 KB, as base64 in frames of the tunnel, and a photo becomes a JPEG that fits what is left. Sending files in parts
// over more answers would lift this.
const ANSWER_BYTES = 1024 * 1024;
// What a request costs besides its body: the head with its headers, the end, and space to spare; and what the answer
// keeps aside besides.
const REQUEST_BYTES = 2048;
const SPARE_BYTES = 16 * 1024;
// What a body of `size` bytes costs in frames of the tunnel (a header of 6 bytes and a tag of 16 for each).
const bodyBytes = (size: number): number => size + Math.ceil(size / MAX_PAYLOAD) * 22;
// What the file of `size` bytes named `name` costs as an upload, and the largest file that `left` takes.
const uploadBytes = (name: string, size: number): number => REQUEST_BYTES + bodyBytes(utf8(name).length * 2 + 128 + Math.ceil(size / 3) * 4);
const bytesFor = (name: string, left: number): number => Math.floor(((left - uploadBytes(name, 0)) * 3) / 4 * (MAX_PAYLOAD / (MAX_PAYLOAD + 22)));
const TOO_MUCH = 'The files of one message can take about 750 KB in this app.';

// A file of the pickers, as `change` gives it (`Picked`): `width` and `height` are null when the picker did not read them.
interface PickedFile { path: string; name: string; type: string; size: number; width: number | null; height: number | null; duration: number | null }

// FileFit.jpegName: a photo that becomes a JPEG takes the extension .jpg.
const jpegName = (name: string): string => `${name.replace(/\.[^./]*$/, '') || 'Photo'}.jpg`;

// The file as it goes to the Mac (FileFit.outcome of an agent chat, which keeps the metadata of a photo), within the
// `left` that the message leaves it: a file of the file picker as it is, from 1 byte to 4 MB. A photo of the library goes
// as it is when it fits 2400 pixels and the space and is no HEIC or HEIF image, and a GIF always does, because a JPEG
// loses its frames; any other photo becomes a JPEG of at most 2400 pixels that fits the space.
const fitted = async (storage: Storage, file: PickedFile, photo: boolean, n: number, left: number): Promise<{ path: string; name: string; size: number }> => {
  const type = file.type.toLowerCase();
  const heif = /^image\/hei[cf]/.test(type) || /\.hei[cf]$/i.test(file.name);
  // Unknown sizes (a pasted picture) must be fitted.
  const longest = file.width === null || file.height === null ? Infinity : Math.max(file.width, file.height);
  const fits = Math.min(LARGEST, bytesFor(file.name, left));
  const keep = !photo || !type.startsWith('image/') || type === 'image/gif' || (!heif && longest <= LONGEST_SIDE && file.size <= fits);
  if (keep) {
    if (file.size < 1 || file.size > LARGEST) throw new Error(SIZE_TEXT);
    if (file.size > fits) throw new Error(TOO_MUCH);
    return { path: file.path, name: file.name, size: file.size };
  }
  const name = jpegName(file.name);
  const most = Math.min(LARGEST, bytesFor(name, left));
  if (most < 16 * 1024) throw new Error(TOO_MUCH);
  try {
    await storage.fs.mkdir(UPLOADS);
  } catch (error) {
    if ((error as { code?: string }).code !== 'EEXIST') throw error;
  }
  try {
    const out = await storage.fs.compressImage(file.path, `${UPLOADS}/${crypto.randomUUID()}-${n}.jpg`, { maxDimension: LONGEST_SIDE, maxBytes: most, quality: 0.8 });
    return { path: out.path, name, size: out.size };
  } catch (error) {
    const code = (error as { code?: string }).code;
    throw new Error(code === 'unfit' || code === 'too-large' ? (most < LARGEST ? TOO_MUCH : SIZE_TEXT) : CANNOT_SEND);
  }
};

const BASE64 = Uint8Array.from('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/', (c) => c.charCodeAt(0));
// What POST /v1/team/rooms/<space>/files takes: `fields`, then the bytes in base64 under `key`. The base64 goes straight into the bytes of the body, a part of
// the file in each turn, so a file of 4 MB makes no string of 5.6 MB.
const attachmentBody = async (fields: Record<string, unknown>, key: string, bytes: Uint8Array): Promise<Uint8Array> => {
  const head = utf8(`${JSON.stringify(fields).slice(0, -1)},"${key}":"`);
  const tail = utf8('"}');
  const out = new Uint8Array(head.length + Math.ceil(bytes.length / 3) * 4 + tail.length);
  out.set(head, 0);
  let o = head.length;
  const STEP = 3 * 32768;
  for (let start = 0; start < bytes.length; start += STEP) {
    const end = Math.min(start + STEP, bytes.length);
    let i = start;
    for (; i + 2 < end; i += 3) {
      const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2];
      out[o++] = BASE64[n >>> 18];
      out[o++] = BASE64[(n >>> 12) & 63];
      out[o++] = BASE64[(n >>> 6) & 63];
      out[o++] = BASE64[n & 63];
    }
    // The last one or two bytes of the file, with the padding of base64.
    if (i < end) {
      const two = end - i === 2;
      const n = (bytes[i] << 16) | (two ? bytes[i + 1] << 8 : 0);
      out[o++] = BASE64[n >>> 18];
      out[o++] = BASE64[(n >>> 12) & 63];
      out[o++] = two ? BASE64[(n >>> 6) & 63] : 61;
      out[o++] = 61;
    }
    await pause();
  }
  out.set(tail, o);
  return out;
};

// The rows of the files of a message: the pictures as one row of photos, each other file as a row with its name.
const fileRows = (id: string, at: number, files: PickedFile[]): Msg[] => {
  const pictures = files.filter((f) => f.type.toLowerCase().startsWith('image/') || IMAGE_NAME.test(f.name));
  return [...(pictures.length === 0 ? [] : [message(`${id}-p`, 'photos', true, at, '', {
    photos: pictures.map((f) => ({ key: `url:${f.path}`, file: '', url: f.path, caption: '', width: f.width ?? 0, height: f.height ?? 0 })), from: 'user',
  })]), ...files.filter((f) => !pictures.includes(f)).map((f, i) => message(`${id}-${i}`, 'artifact', true, at, bytesText(f.size), { title: f.name }))];
};

// The files of a message on the Mac, one upload each, in the order of the picks (AppStore.uploadAttachment): the ids
// that `post` gives back, which the message names. Each file is fitted into what the message and the files before it
// leave of the answer's bytes before any goes, so a message whose files do not fit sends none. A copy that a photo
// needed goes away after the uploads.
type Post = (fit: { path: string; name: string; size: number }, bytes: Uint8Array, file: PickedFile) => Promise<string>;
// `ids` keeps the files that the Mac took, so a retry of the same send does not fit or upload them again, and they take
// none of the bytes of its answer.
const upload = async (storage: Storage, words: string, files: PickedFile[], photos: string[], post: Post, ids: string[] = []): Promise<string[]> => {
  const fits: Array<{ path: string; name: string; size: number }> = [];
  try {
    let left = ANSWER_BYTES - SPARE_BYTES - REQUEST_BYTES - bodyBytes(utf8(words).length * 2 + 512);
    for (const [n, file] of files.entries()) {
      if (n < ids.length) continue;
      const fit = await fitted(storage, file, photos.includes(file.path), n, left);
      fits[n] = fit;
      left -= uploadBytes(fit.name, fit.size);
      if (left < 0) throw new Error(TOO_MUCH);
    }
    for (const [n, fit] of fits.entries()) {
      if (!fit) continue;
      const bytes = new Uint8Array(await storage.fs.readFile(fit.path));
      if (bytes.length < 1 || bytes.length > LARGEST) throw new Error(SIZE_TEXT);
      const id = await post(fit, bytes, files[n]);
      if (!id) throw new Error('Your Mac did not keep the file.');
      ids.push(id);
    }
    return ids;
  } finally {
    for (const [n, fit] of fits.entries()) {
      if (fit && fit.path !== files[n].path) await storage.fs.rm(fit.path).catch(() => undefined);
    }
  }
};

// The size of a file as the Mac writes it under the file (`preview` of an attachment).
const bytesText = (size: number): string => `${String(size).replace(/\B(?=(\d{3})+(?!\d))/g, ',')} bytes`;

// One upload of a file to a space of a Mac (the draft that a message with `files` names).
const spaceFile = (spaceBase: string): Post => async (fit, bytes, file) => {
  const type = fit.path !== file.path ? 'image/jpeg' : file.type;
  const made = (await write('POST', `${spaceBase}/files`, await attachmentBody({ name: fit.name, ...(type ? { type } : {}) }, 'content', bytes))) as { file?: { id?: string } };
  return made.file?.id ?? '';
};

const gunzip = async (bytes: Uint8Array): Promise<Uint8Array> => {
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(bytes);
      controller.close();
    },
  }).pipeThrough(new DecompressionStream('gzip') as unknown as ReadableWritablePair<Uint8Array, Uint8Array>);
  const reader = stream.getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    size += value.length;
  }
  const out = new Uint8Array(size);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
};

// The JSON of an answer, which the Mac gzips when the request takes it.
const jsonOf = async (reply: Reply): Promise<unknown> => {
  const encoding = Object.entries(reply.headers).find(([name]) => name.toLowerCase() === 'content-encoding')?.[1] ?? '';
  const body = encoding.toLowerCase() === 'gzip' ? await gunzip(reply.body) : reply.body;
  await pause();
  const value = JSON.parse(text(body)) as unknown;
  await pause();
  return value;
};

// The notification settings of the Mac (GET /v1/state/settings). A read that fails keeps what the app had, and a later
// one tries again.
const readSettings = async (t: Connection, at: number): Promise<void> => {
  settingsAt = at;
  try {
    const reply = await t.request('GET', '/v1/state/settings', headers('GET', { 'Accept-Encoding': 'gzip' }));
    if (reply.status !== 200) return;
    const settings = (await jsonOf(reply)) as { notifications?: NotifySettings | null };
    settingsGot = true;
    macNotify = settings.notifications ?? null;
    version += 1;
  } catch {
    // Kept as it was.
  }
};

// MARK: The cache

// The last state of the Mac on the phone (SQLite), so a launch shows the chats
// before the Mac answers, or without it: one row, for the Mac of the pairing. It is only shown: the first read of a
// launch still takes the whole state, so a state that the phone kept for days never grows with their updates.
const CACHE_EVERY = 10_000;
// The time on the Mac of the last write, whether the state changed since, whether the screens show the cache because
// the Mac has not answered yet, and the reads of it that this launch tried.
let cachedAt = -Infinity;
let unsaved = false;
let cached = false;
let cacheTries = 0;
// An open database locks its file, so one use of the cache at a time, in order.
let cacheTail: Promise<void> = Promise.resolve();
const withCache = async <T>(storage: Storage, work: (db: Database) => Promise<T>): Promise<T> => {
  const previous = cacheTail;
  let release = (): void => undefined;
  cacheTail = new Promise<void>((resolve) => {
    release = resolve;
  });
  try {
    await previous;
    const db = await storage.sqlite.open(CACHE);
    try {
      const table = await db.query("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'snapshot'");
      if (table.rows.length === 0) await db.execute('CREATE TABLE IF NOT EXISTS snapshot (route TEXT PRIMARY KEY, state TEXT NOT NULL)');
      return await work(db);
    } finally {
      await db.close();
    }
  } finally {
    release();
  }
};

// The kept state of the Mac of `route`, or null: none, another Mac's, or one that cannot be read. It throws when the
// storage does not answer.
const readCache = async (storage: Storage, route: string): Promise<Snapshot | null> => {
  const found = await withCache(storage, (db) => db.query('SELECT state FROM snapshot WHERE route = ?', [route]));
  const value = found.rows[0]?.[0];
  if (typeof value !== 'string') return null;
  await pause();
  try {
    return JSON.parse(value) as Snapshot;
  } catch {
    return null;
  } finally {
    await pause();
  }
};

// The state replaces the kept one, and a state of another Mac goes. A write that fails leaves the last one.
const saveCache = async (storage: Storage, route: string, snap: Snapshot): Promise<void> => {
  try {
    await pause();
    // Of the chats with space agents, the 30 with the newest messages keep their messages, so the string stays small.
    const newest = (d: LiveDirect): number => Math.max(0, ...d.messages.map((m) => parse(m.created_at)));
    const kept = new Set((snap.spaces ?? []).flatMap((t) => t.directs).sort((a, b) => newest(b) - newest(a)).slice(0, 30));
    snap = { ...snap, spaces: snap.spaces?.map((t) => ({ ...t, directs: t.directs.map((d) => (kept.has(d) ? d : { ...d, messages: [] })) })) };
    // SQLite takes at most 16 MiB in one value, and a character of JSON is at most 3 bytes: a state over the bound keeps
    // no chats of space agents.
    const whole = JSON.stringify(snap);
    const value = whole.length > 5_000_000 && snap.spaces ? JSON.stringify({ ...snap, spaces: [] }) : whole;
    await pause();
    await withCache(storage, (db) => db.transaction([
      { sql: 'DELETE FROM snapshot WHERE route != ?', params: [route] },
      { sql: 'INSERT INTO snapshot (route, state) VALUES (?, ?) ON CONFLICT(route) DO UPDATE SET state = excluded.state', params: [route, value] },
    ]));
  } catch {
    // Kept as it was.
  }
};

// A launch shows the last state that the phone kept until the Mac answers, also without the Mac. The first screen waits
// for it at most `KEPT_WAIT` (`loadSaved`); `sync` tries again, three reads in all.
const readKept = async (store: Store, storage: Storage): Promise<void> => {
  const paired = loadPairing(store);
  if (liveState || latest || cacheTries >= 3 || !paired) return;
  cacheTries += 1;
  try {
    const snap = await readCache(storage, paired.route);
    cacheTries = 3;
    // A `forget` during the read made the snapshot one of another pairing: it shows nothing.
    if (snap && pairing === paired && !liveState && !latest) {
      for (const [id, title] of Object.entries(snap.titles ?? {})) if (!openedTitle.has(id)) openedTitle.set(id, title);
      takeSpaceName(snap);
      // The chats with space agents as the phone kept them, with no typing sign of the past. A cache of an older build has none.
      // One Mac serves several members: only the pairing that saved them (`device`) gets them.
      liveSpaces = (snap.device === paired.deviceId ? snap.spaces ?? [] : []).map((t) => ({ ...t, directs: t.directs.map((d) => ({ ...d, typing: false })) }));
      liveState = fromSnapshot(snap);
      keptSnap = snap;
      cached = true;
      version += 1;
    }
  } catch {
    // The app's storage did not answer: the next read tries again, three times in all.
  }
};
// One read of the kept state at a time: a second asker waits for the read that runs.
let keptRead: Promise<void> | null = null;
const openKept = (store: Store, storage: Storage): Promise<void> => (keptRead ??= readKept(store, storage).finally(() => {
  keptRead = null;
}));
// A storage that is slow or does not answer holds neither the first screen nor the connection: the kept state then
// shows with the next answer of `sync`, or not at all.
const KEPT_WAIT = 1500;
const within = <T>(work: Promise<T>, otherwise: T): Promise<T> => Promise.race([work, new Promise<T>((resolve) => setTimeout(() => resolve(otherwise), KEPT_WAIT))]);
// Whether the phone keeps a state of a Mac, or cannot tell. Only a paired phone keeps one (`forget` removes it), so with it a Keychain
// that shows no pairing is in doubt: Exact gives a pairing that it could not read at the launch as none, and reads
// again later. The doubt ends after `DOUBTS` answers, so a state that a failed removal left holds the pairing screen
// for less than a minute.
const DOUBTS = 6;
let doubts = 0;
// A storage that is slow or fails did not say that it keeps none: that is a doubt too.
const keepsState = (storage: Storage): Promise<boolean> => within(
  withCache(storage, (db) => db.query('SELECT 1 FROM snapshot LIMIT 1')).then((found) => found.rows.length > 0).catch(() => true), true);

// The answer of `sync` for the round of `key`. A round whose session read the Mac and then ended gives way to the next
// one soon (`quick`), so a connection that drops comes back within seconds; a round that never reached the Mac waits
// the longer time of `retrying`.
const status = (key = ''): Live => ({ version, pairs, error: lastError, quick: key !== '' && polled === key, pages: pagesChanged });

const none: Agent = { id: '', name: '' };
const idle: Turn = { running: false, startedAt: 0, stepAt: 0, phase: '', writing: false, detail: '', model: '' };
const emptyChat: Chat = {
  id: '', kind: 'agent', title: '', agent: '', messages: [], turn: idle, toolbar: false, live: false, missing: 0, muted: false, canDelete: false, canRename: false,
  group: false, canManage: false, members: [], membersLine: '', namedByPeople: false,
  heard: '', heardAt: 0, readTo: 0, files: 0, cost: '', costLine: '', costEstimated: false, costs: [],
};

// MARK: The cost of a chat

// The owner, 2026-12-10: "must have $ as part of chats that's important to encourage token frugality and should be easy
// to debug cost and optimize easily from within". Each reply that ended a turn shows what the turn cost, the chat shows
// its total, and a tap on either opens the cost by kind of token with one line on what would lower it.
type Cost = Chat['costs'][number];
const thousands = (n: number): string => {
  const digits = String(Math.round(n));
  const groups: string[] = [];
  for (let end = digits.length; end > 0; end -= 3) groups.unshift(digits.slice(Math.max(0, end - 3), end));
  return groups.join(',');
};
const money = (usd: number): string => (usd < 0.005 ? '<$0.01' : usd < 100 ? `$${usd.toFixed(2)}` : `$${thousands(usd)}`);
const tokenCount = (n: number): string => (n >= 999500 ? `${(n / 1000000).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : String(n));
const spanOf = (seconds: number): string => (seconds < 60 ? `${seconds} s` : seconds < 3600 ? `${Math.floor(seconds / 60)} min ${seconds % 60} s` : `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} min`);
// The kinds of token of a turn in the order that a person reads them, with the names of the sheet.
const COST_PARTS = [['input_tokens', 'New input'], ['cache_read_tokens', 'Read from the cache'], ['cache_write_tokens', 'Written to the cache'], ['output_tokens', 'Output']] as const;
// What would lower the cost of a turn like this one, by the kind of token that cost the most. Without a price there is
// no largest part, and no line.
const COST_HINTS: Record<string, string> = {
  input_tokens: 'Most of it paid to read text that the model had not seen. Shorter files and a narrower question cost less.',
  cache_read_tokens: 'Most of it paid to read the chat so far. A new chat starts short.',
  cache_write_tokens: 'Most of it paid to keep new context. A message soon after the last one reads it for a small part of this.',
  output_tokens: 'Most of it paid for what the agent wrote and did. A smaller model costs less for work like this.',
};
// Under a reply: the dollars, or the tokens when the Mac has no price for the model.
const costCaption = (t: LvTurnCost): string => {
  const tokens = COST_PARTS.reduce((sum, [field]) => sum + (t[field] ?? 0), 0);
  return t.cost_usd !== null ? money(t.cost_usd) : tokens > 0 ? `${tokenCount(tokens)} tokens` : '';
};
const costOf = (id: string, t: LvTurnCost): Cost => {
  const split = t.split ?? null;
  const most = split ? [...COST_PARTS].sort((a, b) => split[b[0]] - split[a[0]])[0][0] : 'input_tokens';
  return {
    id, cost: costCaption(t), model: t.model === '' ? '' : modelName(t.model), time: spanOf(Math.max(0, Math.round(t.seconds))),
    estimated: t.estimated,
    parts: COST_PARTS.map(([field, name]) => ({ name, tokens: tokenCount(t[field] ?? 0), cost: split ? money(split[field]) : '' })),
    hint: split && split[most] > 0 ? COST_HINTS[most] : '',
  };
};
// The cost of the fixture's main chat: its two replies that ended a turn, a small one and a dear one. The chats of
// the company take their cost from the AI spend (`fixtureUsageOf`).
const fixtureUsage: Record<string, LvUsage> = {
  'fixture-coconut': {
    cost_usd: 0.9615, cost_known: true, cost_estimated: true, tokens: 1586362, turn_count: 2,
    turns: [
      { message: 'fixture-main-2', cost_usd: 0.032, estimated: true, model: 'claude-sonnet-5-5', seconds: 19, input_tokens: 30, output_tokens: 420, cache_read_tokens: 52000, cache_write_tokens: 9000, split: { input_tokens: 0.0001, output_tokens: 0.0042, cache_read_tokens: 0.0052, cache_write_tokens: 0.0225 } },
      { message: 'fixture-main-4', cost_usd: 0.9295, estimated: true, model: 'claude-fable-5-2', seconds: 214, input_tokens: 412, output_tokens: 6120, cache_read_tokens: 1480000, cache_write_tokens: 38200, split: { input_tokens: 0.0033, output_tokens: 0.2448, cache_read_tokens: 0.296, cache_write_tokens: 0.3854 } },
    ],
  },
};
// MARK: The AI spend of the space

// The owner, 2026-12-12: "add daily hourly etc ai spend with some nuance and tap for more details", near the top of
// Finance. The Mac does the sums (`GET /v1/team/rooms/<room>/spend`, backend/coconut/spend.py); here are the words:
// the total against the period before, the bars, two or three lines on what drives the spend, and the breakdowns
// that help a person find waste (the dearest chats and turns, a chat that pays mostly for cache writes, a dear model).
type Spend = Result<'loadSpend'>;
interface LvSpendSum { cost_usd: number; before_usd: number; turns: number; tokens: number; no_price_turns: number; estimated: boolean; share: number | null }
// A row of `chats`: `direct` (a chat of the person: `bot`, `thread`, `title`), `group` (`group`, `title`), `work` (the
// runs of one agent outside a chat), `coconuts` (the model calls of Coconuts) or `private` (the chats of the other
// members, as one row with no name).
interface LvSpendChat extends LvSpendSum { key: string; kind: string; agent: string; title?: string | null; bot?: string; thread?: string; group?: string; chats?: number; split: Record<string, number> }
interface LvSpendTurn extends Omit<LvTurnCost, 'message' | 'cost_usd'> { chat: string; kind: string; agent: string; title?: string | null; bot?: string; thread?: string; group?: string; cost_usd: number; started_at: number }
interface LvSpend {
  room?: string; range: string; bucket: string; utc_offset_minutes: number; start: number; end: number; now: number;
  total: { cost_usd: number; known_usd: number; estimated_usd: number; turns: number; tokens: number; no_price_turns: number; no_price_tokens: number; before_usd: number; before_to_now_usd: number; change: number | null; pace: { usd: number; days: number } | null };
  buckets: { start: number; cost_usd: number; before_usd: number; turns: number; no_price_turns: number }[];
  agents: (LvSpendSum & { id: string; name: string })[];
  chats: LvSpendChat[]; chat_count: number;
  models: (LvSpendSum & { model: string })[];
  kinds: { kind: string; tokens: number; cost_usd: number; share: number | null }[];
  turns: LvSpendTurn[];
}
// A Mac that has no `spend` route answers 404: the phone asks it no more until the app starts again, and Finance
// shows no section (as `usageOff` for the cost of a chat).
let spendOff = false;
const spendNone: Spend = {
  state: '', range: '', error: '', empty: true, total: '', summary: '', change: '', pace: '', estimate: '', noPrice: '', zone: '',
  lines: [], bars: [], axis: [], agents: [], chats: [], moreChats: '', models: [], kinds: [], turns: [],
};
const SPEND_DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const SPEND_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const counted = (n: number, one: string): string => `${n < 10000 ? thousands(n) : tokenCount(n)} ${one}${n === 1 ? '' : 's'}`;
// The clock of the person at a Unix second: the Mac counted the days by `offset` minutes east of UTC.
const spendClock = (seconds: number, offset: number): Date => new Date((seconds + offset * 60) * 1000);
const hourName = (at: Date, minutes: boolean): string => `${at.getUTCHours() % 12 || 12}${minutes ? `:${String(at.getUTCMinutes()).padStart(2, '0')}` : ''} ${at.getUTCHours() < 12 ? 'AM' : 'PM'}`;
const dayName = (at: Date): string => `${SPEND_MONTHS[at.getUTCMonth()]} ${at.getUTCDate()}`;
const zoneName = (offset: number): string => (offset === 0 ? 'UTC' : `UTC${offset < 0 ? '−' : '+'}${Math.floor(Math.abs(offset) / 60)}${Math.abs(offset) % 60 ? `:${String(Math.abs(offset) % 60).padStart(2, '0')}` : ''}`);
// What each kind of token paid for, in the words of a line on what drives the spend, and in a row of a chat.
const SPEND_KINDS: Record<string, [string, string]> = {
  input_tokens: ['went to new text that the models read', 'new input'],
  cache_read_tokens: ['went to reading long chats again', 'cache reads'],
  cache_write_tokens: ['went to writing context to the cache', 'cache writes'],
  output_tokens: ['went to what the agents wrote', 'output'],
};
const spendChatName = (c: { kind: string; agent: string; title?: string | null }): string =>
  c.kind === 'private' ? 'Private chats of other members'
    : c.kind === 'work' ? `${c.agent} · work outside a chat`
      : c.kind === 'coconuts' ? (c.title === 'title' ? 'Titles of chats' : 'Suggestions of the bar')
        : c.title || (c.kind === 'group' ? 'Group chat' : c.agent);
// The chat of the app that a row names, when the phone has it.
const spendChatId = (s: State, c: { kind: string; bot?: string; thread?: string; group?: string }, room: string): string => {
  const id = c.kind === 'direct' && c.bot ? threadChatId(c.bot, c.thread ?? 'main') : c.kind === 'group' && c.group ? `dm-g-${room}-${c.group}` : '';
  return id !== '' && s.chats.has(id) ? id : '';
};
const spendCost = (r: { cost_usd: number; turns: number; no_price_turns: number }): string => (r.turns > 0 && r.no_price_turns >= r.turns ? 'No price' : money(r.cost_usd));
const spendView = (a: LvSpend, s: State, room: string): Spend => {
  const t = a.total, day = a.range === 'day', offset = a.utc_offset_minutes;
  const span = day ? 'yesterday at this time' : `the ${a.range === 'week' ? 7 : 30} days before`;
  const change = t.change === null ? '' : t.change === 0 ? `The same as ${span}` : `${Math.abs(t.change)}% ${t.change < 0 ? 'less' : 'more'} than ${span}`;
  const most = Math.max(0.0001, ...a.buckets.map((b) => Math.max(b.cost_usd, b.before_usd)));
  const bars = a.buckets.map((b) => {
    const at = spendClock(b.start, offset);
    const when = day ? hourName(at, false) : `${SPEND_DAYS[at.getUTCDay()]} ${dayName(at)}`;
    const ahead = b.start > a.now;
    return { key: String(b.start), fraction: b.cost_usd / most, before: b.before_usd / most, ahead, label: ahead ? '' : `${when}: ${money(b.cost_usd)}${b.no_price_turns > 0 ? `, ${counted(b.no_price_turns, 'turn')} with no price` : ''}` };
  });
  const first = spendClock(a.start, offset), last = spendClock(a.end - (day ? 3600 : 86400), offset);
  const axis = day ? ['12 AM', '6 AM', '12 PM', '6 PM', '11 PM'] : [dayName(first), dayName(spendClock((a.start + a.end) / 2, offset)), dayName(last)];
  // What drives the spend, at most three lines: the kind of token that most of it paid for, who or what spent the
  // most, then a model that is dear for its share of the turns, a chat that pays mostly for cache writes, or the pace.
  const lines: string[] = [];
  const kind = [...a.kinds].sort((x, y) => y.cost_usd - x.cost_usd)[0];
  if (kind && (kind.share ?? 0) >= 40) lines.push(`${kind.share}% ${SPEND_KINDS[`${kind.kind}_tokens`]?.[0] ?? `went to ${kind.kind}`}`);
  const agents = a.agents.filter((r) => r.cost_usd > 0), chats = a.chats.filter((c) => c.cost_usd > 0);
  if (agents.length > 1) lines.push(`${agents[0].name} · ${money(agents[0].cost_usd)} · ${counted(agents[0].turns, 'turn')}`);
  else if (chats.length > 1) lines.push(`${spendChatName(chats[0])} · ${money(chats[0].cost_usd)} · ${chats[0].share ?? 0}% of the spend`);
  const dear = a.models.find((m) => (m.share ?? 0) >= 50 && t.turns > 0 && m.turns / t.turns <= 0.25);
  const writes = chats.find((c) => c.kind !== 'private' && c.cost_usd >= t.cost_usd * 0.1 && (c.split.cache_write_tokens ?? 0) >= c.cost_usd * 0.5);
  const pace = t.pace ? `At this pace: ${money(t.pace.usd)} ${t.pace.days === 1 ? 'today' : 'in 30 days'}` : '';
  if (t.no_price_turns > 0) lines.push(`${counted(t.no_price_turns, 'turn')} ${t.no_price_turns === 1 ? 'has' : 'have'} no price`);
  else if (dear) lines.push(`${modelName(dear.model)}: ${dear.share}% of the spend in ${Math.max(1, Math.round((100 * dear.turns) / t.turns))}% of the turns`);
  else if (writes) lines.push(`${spendChatName(writes)}: ${Math.round((100 * writes.split.cache_write_tokens) / writes.cost_usd)}% paid for cache writes`);
  else if (pace !== '') lines.push(pace);
  const row = (key: string, name: string, detail: string, r: { cost_usd: number; turns: number; no_price_turns: number; share: number | null }, chat = ''): Spend['agents'][number] => ({
    key, name, detail: r.no_price_turns > 0 && r.no_price_turns < r.turns ? `${detail} · ${r.no_price_turns} with no price` : detail,
    cost: spendCost(r), share: r.share === null || r.cost_usd <= 0 ? '' : `${r.share}%`, fraction: Math.min(1, Math.max(0, (r.share ?? 0) / 100)), chat,
  });
  // No spend is $0.00, not the "<$0.01" of a small cost.
  const total = t.cost_usd <= 0 ? '$0.00' : money(t.cost_usd);
  return {
    state: 'ready', range: a.range, error: '', empty: t.turns === 0, total,
    summary: `AI spend ${day ? 'today' : a.range === 'week' ? 'in the last 7 days' : 'in the last 30 days'}: ${total}. ${[change, ...lines].filter((x) => x !== '').map((x) => `${x}. `).join('')}Show the details.`,
    change, pace: pace === '' ? '' : `${pace} (a projection)`,
    estimate: t.estimated_usd <= 0 ? '' : t.known_usd > 0 ? `${money(t.estimated_usd)} of it is an estimate from list prices.` : 'An estimate from list prices.',
    noPrice: t.no_price_turns > 0 ? `${counted(t.no_price_turns, 'turn')} (${tokenCount(t.no_price_tokens)} tokens) ${t.no_price_turns === 1 ? 'has' : 'have'} no price and ${t.no_price_turns === 1 ? 'is' : 'are'} not in the sum.` : '',
    zone: `A day starts at midnight, ${zoneName(offset)}.`,
    lines, bars, axis,
    agents: a.agents.map((r) => row(r.id, r.name, `${counted(r.turns, 'turn')} · ${tokenCount(r.tokens)} tokens`, r)),
    chats: a.chats.map((c) => {
      const top = Object.entries(c.split).sort((x, y) => y[1] - x[1])[0];
      const mostly = top && c.cost_usd > 0 && top[1] >= c.cost_usd * 0.5 ? ` · ${Math.round((100 * top[1]) / c.cost_usd)}% ${SPEND_KINDS[top[0]]?.[1] ?? top[0]}` : '';
      return row(c.key, spendChatName(c), `${c.kind === 'work' && (c.chats ?? 0) > 1 ? `${counted(c.chats ?? 0, 'run')} · ` : ''}${counted(c.turns, 'turn')}${mostly}`, c, spendChatId(s, c, room));
    }),
    moreChats: a.chat_count > a.chats.length ? `The ${a.chats.length} dearest of ${thousands(a.chat_count)} chats.` : '',
    models: a.models.map((m) => row(m.model || 'unknown', m.model === '' ? 'Unknown model' : modelName(m.model), `${counted(m.turns, 'turn')}${m.turns > m.no_price_turns && m.cost_usd > 0 ? ` · ${money(m.cost_usd / (m.turns - m.no_price_turns))} a turn` : ''}`, m)),
    kinds: COST_PARTS.flatMap(([field, name]) => a.kinds.filter((k) => `${k.kind}_tokens` === field).map((k) => row(k.kind, name, `${tokenCount(k.tokens)} tokens`, { cost_usd: k.cost_usd, turns: 0, no_price_turns: 0, share: k.share }))),
    turns: a.turns.map((turn, i) => {
      const at = spendClock(turn.started_at, offset);
      const cost = costOf(`${i}`, { ...turn, message: null });
      return {
        key: `${i}`, name: spendChatName(turn), detail: `${[cost.model, cost.time, day ? hourName(at, true) : `${dayName(at)}, ${hourName(at, true)}`].filter((x) => x !== '').join(' · ')}`,
        cost: cost.cost, estimated: turn.estimated, parts: cost.parts, hint: cost.hint, chat: spendChatId(s, turn, room),
      };
    }),
  };
};
// The spend of the fixture: a believable day, week and month of a space with two agents. The day is a Thursday at
// 2:36 PM, whatever the clock of the test says, so a screenshot and a test read the same numbers each time.
const fixtureSpend = (range: string): LvSpend => {
  const day = range === 'day', count = day ? 24 : range === 'week' ? 7 : 30, step = day ? 3600 : 86400;
  const midnight = 1796860800, now = midnight + 14.6 * 3600, end = midnight + 86400, start = end - count * step;
  const hours = [0.04, 0, 0, 0.02, 0, 0.11, 0.38, 0.92, 1.64, 2.31, 1.12, 0.74, 1.86, 2.48, 0.86];
  const yesterday = [0.02, 0, 0.05, 0, 0, 0.08, 0.51, 1.37, 2.26, 2.9, 1.94, 1.21, 1.52, 2.2, 2.74, 1.88, 1.43, 0.97, 0.41, 0.22, 0.3, 0.09, 0.04, 0];
  const today = hours.reduce((sum, x) => sum + x, 0);
  // A day `back` days ago: a weekday spends more than a weekend.
  const dayCost = (back: number): number => (back === 0 ? today : back === 1 ? yesterday.reduce((sum, x) => sum + x, 0) : Math.round(([6, 0].includes((4 - (back % 7) + 7) % 7) ? 3.1 : 14.2) * 100 + ((back * 37) % 11) * 87) / 100);
  const buckets = Array.from({ length: count }, (_, i) => {
    const cost = day ? hours[i] ?? 0 : dayCost(count - 1 - i), before = day ? yesterday[i] : dayCost(2 * count - 1 - i);
    return { start: start + i * step, cost_usd: cost, before_usd: before, turns: Math.round(cost * 9), no_price_turns: !day && i === count - 3 ? 3 : 0 };
  });
  const cost = Math.round(buckets.reduce((sum, b) => sum + b.cost_usd, 0) * 100) / 100, before = buckets.reduce((sum, b) => sum + b.before_usd, 0);
  const toNow = day ? yesterday.slice(0, 14).reduce((sum, x) => sum + x, 0) + yesterday[14] * 0.6 : before * 0.97;
  const turns = buckets.reduce((sum, b) => sum + b.turns, 0), free = buckets.reduce((sum, b) => sum + b.no_price_turns, 0);
  const sum = (share: number, turnShare: number, tokens: number): LvSpendSum => ({ cost_usd: Math.round(cost * share * 100) / 100, before_usd: Math.round(before * share * 100) / 100, turns: Math.max(1, Math.round(turns * turnShare)), tokens: Math.round(tokens * cost), no_price_turns: 0, estimated: true, share: Math.round(share * 100) });
  const split = (c: LvSpendSum, input: number, read: number, write: number): Record<string, number> => ({ input_tokens: c.cost_usd * input, cache_read_tokens: c.cost_usd * read, cache_write_tokens: c.cost_usd * write, output_tokens: c.cost_usd * (1 - input - read - write) });
  // One set of made-up turns for each range. The two chats that the person can open, Launch week and the chat with
  // Juno, began today: each turn of them is of today, so their rows of the week and of the month are their rows of the
  // day (the same sum, turns and tokens, with nothing in the period before), and what a chat says it cost (`spendUsage`)
  // agrees with its row in each range. The work of Juno outside a chat has the rest of what these three had of the day.
  const opened: LvSpendChat[] = day ? [] : fixtureSpend('day').chats.filter((c) => c.kind === 'group' || c.kind === 'direct').map((c) => ({ ...c, before_usd: 0, share: Math.round((100 * c.cost_usd) / cost) }));
  const openedCost = opened.reduce((all, c) => all + c.cost_usd, 0), openedTurns = opened.reduce((all, c) => all + c.turns, 0);
  const listed: LvSpendChat[] = [
    { ...sum(day ? 0.31 : 0.65 - openedCost / cost, day ? 0.52 : 0.71 - openedTurns / turns, 410000), key: 'work:t-acme-juno', kind: 'work', agent: 'Juno', chats: Math.max(2, Math.round(turns / 6)), split: {} },
    { ...sum(0.24, 0.14, 380000), key: 'work:t-acme-scout', kind: 'work', agent: 'Scout', chats: Math.max(2, Math.round(turns / 20)), split: {} },
    ...(day
      ? [
          { ...sum(0.21, 0.08, 520000), key: 'group:launch', kind: 'group', agent: 'Juno', group: 'launch', title: 'Launch week', chats: 1, split: {} },
          { ...sum(0.13, 0.11, 300000), key: 'direct:t-acme-juno:main', kind: 'direct', agent: 'Juno', bot: 't-acme-juno', thread: 'main', title: null, chats: 1, split: {} },
        ]
      : opened),
    { ...sum(0.1, 0.09, 260000), key: 'private', kind: 'private', agent: '', split: {} },
    { ...sum(0.01, 0.06, 40000), key: 'coconuts:title', kind: 'coconuts', agent: 'Coconuts', title: 'title', chats: 1, split: {} },
  ];
  const parts: Record<string, [number, number, number]> = { 'work:t-acme-juno': [0.08, 0.2, 0.22], 'work:t-acme-scout': [0.12, 0.18, 0.16], 'group:launch': [0.04, 0.2, 0.64], 'direct:t-acme-juno:main': [0.06, 0.42, 0.2], private: [0.1, 0.3, 0.2], 'coconuts:title': [0.5, 0, 0] };
  listed.forEach((c) => { if (!opened.includes(c)) c.split = split(c, ...parts[c.key]); });
  // The dearest first, as the Mac lists them.
  const chats = [...listed].sort((x, y) => y.cost_usd - x.cost_usd);
  const chatOf = (key: string): LvSpendChat => chats.find((c) => c.key === key) ?? chats[0];
  const kinds = COST_PARTS.map(([field]) => {
    const paid = chats.reduce((all, c) => all + c.split[field], 0);
    return { kind: field.slice(0, -'_tokens'.length), tokens: Math.round(paid * (field === 'cache_read_tokens' ? 5000000 : field === 'output_tokens' ? 25000 : 110000)), cost_usd: paid, share: cost > 0 ? Math.round((100 * paid) / cost) : null };
  });
  // A dear turn: its cost is its tokens at the list prices of its model, as the Mac estimates it.
  const rates: Record<string, [number, number, number, number]> = { 'claude-fable-5-2': [8, 40, 0.2, 10], 'claude-sonnet-5-5': [2, 10, 0.1, 2.5] };
  const turn = (c: LvSpendChat, model: string, seconds: number, at: number, tokens: [number, number, number, number]): LvSpendTurn => {
    const paid = tokens.map((count, i) => Math.round(count * rates[model][i]) / 1000000);
    return {
      chat: c.key, kind: c.kind, agent: c.agent, title: c.title, bot: c.bot, thread: c.thread, group: c.group, cost_usd: paid.reduce((all, x) => all + x, 0), estimated: true, model, seconds, started_at: at,
      input_tokens: tokens[0], output_tokens: tokens[1], cache_read_tokens: tokens[2], cache_write_tokens: tokens[3],
      split: { input_tokens: paid[0], output_tokens: paid[1], cache_read_tokens: paid[2], cache_write_tokens: paid[3] },
    };
  };
  return {
    room: 'acme', range, bucket: day ? 'hour' : 'day', utc_offset_minutes: 0, start, end, now,
    total: { cost_usd: cost, known_usd: 0, estimated_usd: cost, turns, tokens: Math.round(cost * 380000), no_price_turns: free, no_price_tokens: free * 21000, before_usd: before, before_to_now_usd: toNow, change: Math.round((100 * (cost - toNow)) / toNow), pace: day ? { usd: Math.round((cost / 14.6) * 2400) / 100, days: 1 } : { usd: Math.round((cost / (count - 0.39)) * 3000) / 100, days: 30 } },
    buckets,
    agents: [{ ...sum(0.75, 0.8, 400000), id: 't-acme-juno', name: 'Juno' }, { ...sum(0.24, 0.14, 380000), id: 't-acme-scout', name: 'Scout' }, { ...sum(0.01, 0.06, 40000), id: 'coconuts', name: 'Coconuts' }],
    chats, chat_count: chats.length,
    models: [
      { ...sum(0.58, 0.12, 300000), model: 'claude-fable-5-2' }, { ...sum(0.33, 0.47, 420000), model: 'claude-sonnet-5-5' }, { ...sum(0.09, 0.41, 900000), model: 'claude-haiku-5-5' },
      ...(free > 0 ? [{ cost_usd: 0, before_usd: 0, turns: free, tokens: free * 21000, no_price_turns: free, estimated: false, share: 0, model: 'local-model' }] : []),
    ],
    kinds,
    turns: [
      turn(chatOf('group:launch'), 'claude-fable-5-2', 214, now - 2.1 * 3600, [412, 6120, 1480000, 38200]),
      turn(chatOf('work:t-acme-juno'), 'claude-fable-5-2', 388, now - 5.4 * 3600, [2210, 9480, 910000, 12400]),
      turn(chatOf('private'), 'claude-fable-5-2', 141, now - 1.2 * 3600, [180, 3900, 640000, 21800]),
      turn(chatOf('work:t-acme-scout'), 'claude-sonnet-5-5', 96, now - 6.8 * 3600, [5400, 7700, 1220000, 44100]),
      turn(chatOf('direct:t-acme-juno:main'), 'claude-sonnet-5-5', 62, now - 0.6 * 3600, [90, 2100, 380000, 30200]),
    ],
  };
};
// The same range with no turn of an agent, as a Mac answers for a new company.
const noSpend = (a: LvSpend): LvSpend => ({
  ...a, agents: [], chats: [], chat_count: 0, models: [], kinds: [], turns: [],
  total: { cost_usd: 0, known_usd: 0, estimated_usd: 0, turns: 0, tokens: 0, no_price_turns: 0, no_price_tokens: 0, before_usd: 0, before_to_now_usd: 0, change: null, pace: null },
  buckets: a.buckets.map((b) => ({ start: b.start, cost_usd: 0, before_usd: 0, turns: 0, no_price_turns: 0 })),
});
// The cost of a chat of the company in the fixture, from the AI spend of the day, so that the chat and the spend
// agree: the sum, the tokens and the turns of the row of the chat, which is the same row in the week and in the month
// (`fixtureSpend`), so a person follows each range down to the chat. Its dear turn stands under the reply `message`. The
// other turns share the rest in equal parts, and their replies are older than the messages that the chat shows.
const spendUsage = (key: string, message: string): LvUsage | undefined => {
  const spend = fixtureSpend('day'), row = spend.chats.find((c) => c.key === key), dear = spend.turns.find((t) => t.chat === key);
  if (!row || !dear) return undefined;
  const rest = Math.max(1, row.turns - 1), read = Math.max(0, Math.round((row.tokens - dear.input_tokens - dear.output_tokens - dear.cache_read_tokens - dear.cache_write_tokens) / rest));
  const other: LvTurnCost = { message: null, cost_usd: (row.cost_usd - dear.cost_usd) / rest, estimated: true, model: 'claude-sonnet-5-5', seconds: 40, input_tokens: 0, output_tokens: 0, cache_read_tokens: read, cache_write_tokens: 0 };
  return { cost_usd: row.cost_usd, cost_known: true, cost_estimated: true, tokens: row.tokens, turn_count: row.turns, turns: [{ ...dear, message }, ...Array.from({ length: row.turns - 1 }, () => other)] };
};
const fixtureUsageOf = (chat: string): LvUsage | undefined =>
  chat === FIXTURE_GROUP ? spendUsage('group:launch', `${FIXTURE_GROUP}-3`) : chat === FIXTURE_SPACE_AGENT ? spendUsage(`direct:${FIXTURE_SPACE_AGENT.slice(3)}:main`, `${FIXTURE_SPACE_AGENT}-4`) : fixtureUsage[chat];

const rowDefaults: Message = {
  id: '', kind: 'text', mine: false, author: '', at: 0, title: '', body: '', detail: '', failed: false, startsDay: false, stamped: false, follows: false, tail: true, newLine: false, sender: '',
  quote: '', quoteAuthor: '', photos: [], receipt: '', held: false, reactions: [], chosen: [], react: false, paras: [], bubbles: [],
  quoteRow: '', quotePhotos: [], aboutKey: '', streaming: false, quotable: false, cost: '',
};

// MARK: Markdown in a bubble

// A bubble lays out its Markdown as Messages and Notes do on a phone: a list item's bullet hangs at the edge of its level
// and its words start 18 points in, each level 18 points further, with no margin before the first level; blocks sit 7
// points apart and the items of one list 3. The reader of Exact indents a list 40 points a level (the browser's
// padding of a list), which left a nested list a column under half the width of the screen. Each block is still
// Markdown, so bold, links and code inside it read as before; a code block, a quote and a table stay whole.
type Para = Message['paras'][number];
type Group = Message['bubbles'][number];
const LIST_ITEM = /^( *)([-*+]|\d{1,3}[.)])\s+(.*)$/;
const FENCE = /^\s*(```|~~~)/;
const BULLETS = ['•', '◦', '–'];
const parasKept = new Map<string, Para[]>();
// The runs of a paragraph whose only Markdown is `**bold**`, `[words](https://…)` and bare web addresses (shape Run):
// bold for the 500 weight, a link so that its bubble gives it the ink of its words (ParaText). None for any other mark,
// which Exact's reader draws.
const OTHER_MARK = /[*_`[\]~<>\\]|^\s*#/;
const INLINE = /\*\*|\[([^[\]\n]+)\]\(((?:https?:\/\/|mailto:)[^\s()<>]+)\)|(?:https?:\/\/)[^\s<>()*]+/g;
const strongRuns = (text: string): Para['runs'] => {
  const runs: Para['runs'] = [];
  let strong = false;
  let marked = false;
  let at = 0;
  const words = (x: string, href = ''): boolean => {
    if (x === '') return true;
    if (href === '' && OTHER_MARK.test(x)) return false;
    runs.push({ key: `${runs.length}`, text: x, strong, href });
    return true;
  };
  for (const m of text.matchAll(INLINE)) {
    const index = m.index ?? 0;
    if (!words(text.slice(at, index))) return [];
    at = index + m[0].length;
    marked = true;
    if (m[0] === '**') strong = !strong;
    else if (m[2] !== undefined) {
      if (OTHER_MARK.test(m[1])) return [];
      words(m[1], m[2]);
    } else {
      // A bare address leaves the stop or bracket that ends its sentence outside the link.
      const href = m[0].replace(/[.,;:!?'"]+$/, '');
      at = index + href.length;
      words(href, href);
    }
  }
  if (!words(text.slice(at)) || strong || !marked) return [];
  return runs;
};
// The bubbles of an agent's reply (Grok Bot): paragraphs that follow each other stay together; a list takes the line
// before it when that line ends with ":"; a code block stands alone; the last paragraph of a group, when it is one short
// sentence, stands alone; more than six bubbles go into the sixth.
const MOST_BUBBLES = 6;
const bubblesOf = (paras: Para[]): Group[] => {
  const groups: { kind: string; paras: Para[] }[] = [];
  for (const p of paras) {
    const kind = p.kind === 'item' ? 'list' : p.kind === 'code' || p.kind === 'table' ? 'code' : 'text';
    const last = groups[groups.length - 1];
    const lead = last?.kind === 'text' ? last.paras[last.paras.length - 1] : undefined;
    if (last && last.kind === kind && kind !== 'code') last.paras.push(p);
    else if (kind === 'list' && last && lead && lead.text.trim().endsWith(':') && !lead.text.includes('\n')) {
      last.paras.pop();
      if (last.paras.length === 0) groups.pop();
      groups.push({ kind, paras: [lead, p] });
    } else groups.push({ kind, paras: [p] });
  }
  const end = groups[groups.length - 1];
  const closing = end?.kind === 'text' && end.paras.length > 1 ? end.paras[end.paras.length - 1] : undefined;
  if (end && closing && closing.text.length <= 120 && !closing.text.includes('\n')) {
    end.paras.pop();
    groups.push({ kind: 'text', paras: [closing] });
  }
  const kept = groups.slice(0, MOST_BUBBLES - 1);
  const rest = groups.slice(MOST_BUBBLES - 1).flatMap((g) => g.paras);
  if (rest.length > 0) kept.push({ kind: 'text', paras: rest });
  return kept.map((g, i) => ({ key: `${i}`, paras: g.paras.map((p, j) => (j === 0 ? { ...p, space: 0 } : p)) }));
};
const parasOf = (body: string): Para[] => {
  const known = parasKept.get(body);
  if (known) return known;
  const out: Para[] = [];
  let lines: string[] = [];
  let code: string[] | null = null;
  let levels: number[] = [];
  let blank = false;
  const add = (kind: string, level: number, mark: string, text: string, rows: Para['rows'] = []): void => {
    const last = out[out.length - 1];
    const space = !last ? 0 : kind === 'item' && last.kind === 'item' && !blank ? 3 : kind === 'code' || kind === 'table' || last.kind === 'code' || last.kind === 'table' ? 12 : 7;
    out.push({ key: `${out.length}`, kind, level, mark, text, space, runs: kind === 'code' || kind === 'table' ? [] : strongRuns(text), rows });
    blank = false;
  };
  // A paragraph whose lines all start with "|" and whose second line is a rule of dashes is a table (GitHub's form).
  const cellsOf = (line: string): string[] => line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  const flush = (): void => {
    if (lines.length > 1 && lines.every((l) => l.trim().startsWith('|')) && /^[\s|:-]+$/.test(lines[1])) {
      const lined = [lines[0], ...lines.slice(2)].map(cellsOf);
      const asked = lined[0].map((_, j) => Math.min(200, Math.max(72, 8 * Math.max(...lined.map((cs) => cs[j]?.length ?? 0)) + 24)));
      const spare = Math.max(0, 330 - asked.reduce((a, b) => a + b, 0)) / asked.length;
      const widths = asked.map((w) => w + spare);
      const span = widths.reduce((a, b) => a + b, 0);
      add('table', 0, '', lines.join('\n'), lined.map((cs, i) => ({ key: `${i}`, span, cells: cs.map((c, j) => ({ key: `${j}`, text: c, strong: i === 0, w: widths[j] ?? 72 })) })));
    } else if (lines.length > 0) add('text', 0, '', lines.join('\n'));
    lines = [];
  };
  for (const line of body.replace(/\r\n?/g, '\n').split('\n')) {
    if (code) {
      code.push(line);
      if (FENCE.test(line)) {
        add('code', 0, '', code.slice(1, -1).join('\n'));
        code = null;
      }
      continue;
    }
    if (FENCE.test(line)) {
      flush();
      code = [line];
      continue;
    }
    if (line.trim() === '') {
      flush();
      blank = out.length > 0;
      continue;
    }
    const item = LIST_ITEM.exec(line);
    const last = out[out.length - 1];
    if (item) {
      flush();
      const indent = item[1].length;
      while (levels.length > 0 && levels[levels.length - 1] > indent) levels.pop();
      if (levels.length === 0 || levels[levels.length - 1] < indent) levels.push(indent);
      const level = levels.length - 1;
      const mark = /\d/.test(item[2]) ? `${parseInt(item[2], 10)}.` : BULLETS[Math.min(level, BULLETS.length - 1)];
      // A word that would start a list or a heading again stays a word.
      add('item', level, mark, item[3].replace(/^(\d{1,3}[.)]|[-*+#>])(\s)/, '\\$1$2'));
    } else if (last && last.kind === 'item' && lines.length === 0 && (!blank || /^ {2,}/.test(line))) {
      // The next line of an item, or a lazy one under it.
      last.text = `${last.text} ${line.trim()}`;
      last.runs = strongRuns(last.text);
      blank = false;
    } else {
      // The lines after a blank line make one paragraph (a flush here split off its first line, so a table lost its
      // header row).
      blank = false;
      levels = [];
      if (/^#{1,6}\s/.test(line)) {
        flush();
        add('text', 0, '', line);
      } else {
        lines.push(line);
      }
    }
  }
  if (code) add('code', 0, '', code.slice(1).join('\n'));
  flush();
  if (parasKept.size > 500) parasKept.clear();
  parasKept.set(body, out);
  return out;
};

// The reactions of a message (MessageReactions): the person's own, on a saved message of a
// chat with an agent, Thumbs up and Thumbs down. A change shows at once and stays until the Mac's state has it.
const REACTIONS = ['👍', '👎', '❤️', '😄', '🎉', '👀'];

// The one reaction of the person on a message of a chat with a space agent (docs/team-log.md, "Reactions"): a new
// emoji replaces it, and the same emoji again takes it back (PUT <chat>/messages/<entry>/reaction, as
// AppStore.reactToTeamMessage). A tap on the reaction of another person under the bubble changes nothing.
const SPACE_REACTIONS = ['👍', '❤️', '😂', '😮', '😢', '🙏'];
// The reaction shows at once (the fixture keeps it so), and the Mac's answer replaces it; a refusal puts the old one back.
const reactInDirect = (chat: ChatState, m: Msg, emoji: string, on: boolean): Change => {
  const before = m.chosen?.[0] ?? '';
  const after = on ? emoji : before === emoji ? '' : before;
  if (!SPACE_REACTIONS.includes(emoji) || after === before) return done;
  const direct = useLive ? directOf(chat.id) : undefined;
  const entry = encodeURIComponent(m.entry ?? '');
  if (useLive && (!direct || entry === '')) return refused('');
  const key = showNow((st) => {
    const x = st.chats.get(chat.id)?.messages.find((y) => y.id === m.id);
    const had = x?.chosen?.[0] ?? '';
    if (!x || had === after) return false;
    const all = [...x.reactions.filter((e) => e !== had), after];
    Object.assign(x, { reactions: SPACE_REACTIONS.filter((e) => all.includes(e)), chosen: after === '' ? [] : [after] });
    return true;
  });
  if (!direct) return done;
  const base = chatBase(direct);
  return later('chat', async () => {
    try {
      const answer = (await write('PUT', `${base}/messages/${entry}/reaction`, { emoji: after })) as { message?: { reactions?: LvReaction[] | null } };
      // The Mac's copy of the message takes the reactions that the Mac answered.
      // The held copy now differs from the one that its `changed` names, so the next read gets its page.
      const held = directOf(chat.id);
      const source = held?.messages.find((x) => x.id === m.entry);
      if (source) source.reactions = answer.message?.reactions ?? [];
      if (held) held.changed = undefined;
      took(key);
      rebuild();
      return '';
    } catch (error) {
      putBack(key);
      return `The reaction was not confirmed. ${failed(error)}`;
    }
  });
};

const failed = (error: unknown): string => (error instanceof Error ? error.message : String(error));

// The model and the effort of every chat of the fixture. `pick` makes the choice from the selection on the screen.
const choose = (catalog: Catalog, pick: (s: Selection) => Selection): Change => {
  const selection = pick(catalog.default);
  catalog.default = { ...selection, reasoning_effort: selection.reasoning_effort ?? entryOf(catalog, selection)?.default_reasoning_effort ?? null };
  return done;
};

// MARK: The chat's photos

// The read mark that each chat opened with (UnreadMark): the view counts its openings, and the first source that a new
// opening asks (the chat or its read) takes the mark before the read clears the count.
const newLines = new Map<string, string>();
const opening = new Map<string, number>();
const markOf = (chat: ChatState, opened: number): void => {
  if (opening.get(chat.id) === opened) return;
  opening.set(chat.id, opened);
  newLines.set(chat.id, chat.unread > 0 ? chat.readMark : '');
};

// The files of the Mac that the photos of a chat show, the newest first.
const filesOf = (chat: ChatState): string[] => {
  const files: string[] = [];
  for (let i = chat.messages.length - 1; i >= 0; i--) {
    const m = chat.messages[i];
    for (const p of [...m.photos, ...(m.quotePhoto ? [m.quotePhoto] : [])]) if (p.file !== '' && !files.includes(p.file)) files.push(p.file);
  }
  return files;
};
// The files whose copies this launch looked for, and the photos that it loaded, which the view counts.
const looked = new Set<string>();
let mediaCount = 0;
let tidied = false;

const makeFolder = async (storage: Storage, path: string): Promise<void> => {
  try {
    await storage.fs.mkdir(path);
  } catch (error) {
    if ((error as { code?: string }).code !== 'EEXIST') throw error;
  }
};

// The tile and the viewer's copy of a picture, kept for the file of the Mac that it is.
const keepPhoto = async (storage: Storage, file: string, source: string): Promise<void> => {
  await makeFolder(storage, UPLOADS);
  await makeFolder(storage, PHOTOS);
  const tile = await storage.fs.compressImage(source, `${PHOTOS}/${file}-tile.jpg`, { maxDimension: TILE_SIDE, quality: 0.8 });
  const full = await storage.fs.compressImage(source, `${PHOTOS}/${file}.jpg`, { maxDimension: FULL_SIDE, quality: 0.85 });
  kept.set(file, { tile: tile.path, full: full.path });
};

// The bytes of a file of the Mac (a file of a chat with a space agent), which come as they are, not as JSON.
const download = async (path: string): Promise<Uint8Array> => {
  if (!connected()) throw new Error(lastError || 'Your Mac is not connected.');
  const reply = await (tunnel as Connection).request('GET', path, headers('GET'));
  if (reply.status !== 200) throw new Error(failureOf(reply));
  return reply.body;
};

// One photo from the Mac into the phone's copies. A connection that ends leaves it missing, so a later answer tries
// again; a file that the Mac refuses or that is no image the phone reads shows that it did not load.
const fetchPhoto = async (storage: Storage, file: string): Promise<void> => {
  // Only a chat with a space agent has files of the Mac (`directPaths`).
  const path = directPaths.get(file);
  if (!path) {
    unloadable.add(file);
    return;
  }
  let bytes: Uint8Array;
  try {
    bytes = await download(path);
  } catch {
    if (connected()) unloadable.add(file);
    return;
  }
  const source = `${PHOTOS}/${file}.download`;
  try {
    await makeFolder(storage, UPLOADS);
    await makeFolder(storage, PHOTOS);
    await storage.fs.atomicWriteFile(source, bytes);
    await keepPhoto(storage, file, source);
  } catch {
    unloadable.add(file);
  } finally {
    await storage.fs.rm(source).catch(() => undefined);
  }
};

// The copies of photos stay in the scratch folder, which iOS may empty; past 400 files, the first look of a launch
// keeps only the ones of the open chat.
const tidyPhotos = async (storage: Storage, chat: ChatState): Promise<void> => {
  if (tidied) return;
  tidied = true;
  try {
    const names = await storage.fs.readdir(PHOTOS);
    if (names.length <= 400) return;
    const keep = new Set(filesOf(chat));
    for (const name of names) {
      if (!keep.has(name.replace(/(-tile)?\.jpg$/, ''))) await storage.fs.rm(`${PHOTOS}/${name}`).catch(() => undefined);
    }
  } catch {
    // No folder yet.
  }
};

// MARK: The search of the bar

// The bar finds the names of chats and pages in the view. Here it finds the text messages that the phone holds
// and that have every word of the bar, without case (OmniSearch.localMessages): the newest 3 of each chat, the newest
// 12 in all. The words are the bar's own (findWords of app.contract), so every section matches the same words. A long
// search reads in turns of SEARCH_TURN characters of work, because the harness refuses a turn over 100 ms (#599): each
// message costs its length once to lower its case and once for each word, and its plain text costs that again.
const SEARCH_TURN = 200000;
const HITS_PER_CHAT = 3;
const HITS = 12;

// The words of a message as one line (OmniSearch.plain): Markdown leaves only its words, a link only its text, and a
// table the words of its cells. The search matches this text, so a word only in a link's address finds nothing. Each
// step reads each line once: a long line of marks (----x) takes no backtracking, which cost a second at 50,000 characters.
const plainOf = (body: string): string => body.split('\n')
  .map((line) => (line.includes('-') && /^[\s|:-]*$/.test(line) ? '' : line.replace(/^\s*(?:#{1,6}|[-*+>]|\d+\.)\s+/, '')))
  .join(' ').replace(/!?\[([^[\]]*)\]\([^()]*\)/g, '$1').replace(/\*\*|__|`/g, '').replaceAll('|', ' ')
  .split(/\s+/).filter((w) => w !== '').join(' ');

// The line of a found message, from its plain text (plainOf), around the first match (OmniSearch.snippet): 30 characters
// before it, cut at a space, with "…" where the text goes on before it. The row cuts the end. Each word of the search is strong.
const snippetOf = (plain: string, words: string[]): Snippet => {
  let text = plain;
  const at = text.toLowerCase().indexOf(words[0]);
  if (at > 30) {
    const space = text.indexOf(' ', at - 30);
    text = `…${text.slice(space >= 0 && space < at ? space + 1 : at)}`;
  }
  text = Array.from(text).slice(0, 200).join('');
  const lower = text.toLowerCase();
  // A letter whose lower case has another length (İ) leaves the line without strong words.
  const hit = text.split('').map(() => false);
  if (lower.length === text.length) {
    for (const w of words) for (let i = lower.indexOf(w); i >= 0; i = lower.indexOf(w, i + w.length)) hit.fill(true, i, i + w.length);
  }
  const runs: Snippet = [];
  hit.forEach((strong, i) => {
    const last = runs[runs.length - 1];
    if (last && last.strong === strong) last.text += text[i];
    else runs.push({ key: `${runs.length}`, text: text[i], strong, href: '' });
  });
  return runs;
};

const findMessages = async (s: State, zero: number, query: string, words: string[]): Promise<Found> => {
  const found: Array<{ chat: ChatState; m: Msg; plain: string }> = [];
  let read = 0;
  for (const chat of words.length === 0 ? [] : s.chats.values()) {
    if (chat.archived) continue;
    let kept = 0;
    for (let i = chat.messages.length - 1; i >= 0 && kept < HITS_PER_CHAT; i--) {
      const m = chat.messages[i];
      if (m.kind !== 'text') continue;
      // The raw words first, as they are cheap; then the plain text, which the line shows.
      const lower = m.body.toLowerCase();
      read += m.body.length * (1 + words.length);
      if (words.every((w) => lower.includes(w))) {
        const plain = plainOf(m.body);
        const plainLower = plain.toLowerCase();
        read += m.body.length * (2 + words.length);
        if (words.every((w) => plainLower.includes(w))) {
          found.push({ chat, m, plain });
          kept += 1;
        }
      }
      if (read < SEARCH_TURN) continue;
      read = 0;
      await pause();
    }
  }
  const messages = found.sort((a, b) => b.m.at - a.m.at).slice(0, HITS)
    .map(({ chat, m, plain }) => ({ id: m.id, chat: chat.id, name: chat.label, at: zero + m.at, runs: snippetOf(plain, words) }));
  return { q: query, messages };
};

// MARK: The pages of the Library

// A page of the Library list (GET /v1/documents, BotDocument), without its content.
// `team` is a page that an agent of another Mac shares; `teams` the spaces this Mac shares the page with (an older Mac
// sends none, and then the page has no share items).
interface LvDocument {
  id: string; key?: string; bot_id: string; title: string; summary?: string | null; version: number; updated_at: string; pinned?: boolean | null; public?: boolean | null; public_url?: string | null;
  team?: { room?: string; name?: string } | null; teams?: { room: string; name: string }[] | null;
}
// The pages of the fixture (BotDocument.previews), which page_index.py wrote into assets/fixture/pages.
// Delete and a share change the fixture's list for the launch.
let fixturePages: LvDocument[] = [
  // A page in the newest look (tiles, a chart, a table, a callout), as the one bar's Home pins it.
  { id: 'preview-week', key: 'revenue-week', bot_id: '00000000-0000-4000-8000-000000000003', title: 'Revenue this week', summary: '$95,000, up 6% on last week', version: 1, updated_at: '2026-11-30T12:00:00Z', pinned: true, teams: [] },
  { id: 'preview-revenue', key: 'revenue', bot_id: '00000000-0000-4000-8000-000000000003', title: 'Revenue by category', summary: '$184,700 in 30 days, up 5.9%', version: 14, updated_at: '2026-11-30T12:00:00Z', teams: [] },
  // A page with no key, as an older Mac wrote it: it cannot be a tab.
  { id: 'preview-summary', key: '', bot_id: '00000000-0000-4000-8000-000000000002', title: 'Weekly summary', summary: null, version: 3, updated_at: '2026-09-07T06:00:00Z', pinned: true, teams: [] },
  // The pages of the tabs of the fixture's space file (team-preview.json), by their keys.
  { id: 'preview-grow', key: 'grow', bot_id: '00000000-0000-4000-8000-000000000003', title: 'Grow', summary: null, version: 1, updated_at: '2026-11-30T12:00:00Z', teams: [] },
  { id: 'preview-support', key: 'support', bot_id: '00000000-0000-4000-8000-000000000002', title: 'Support', summary: null, version: 1, updated_at: '2026-11-30T12:00:00Z', teams: [] },
  { id: 'preview-ship', key: 'ship', bot_id: '00000000-0000-4000-8000-000000000004', title: 'Ship', summary: null, version: 1, updated_at: '2026-11-30T12:00:00Z', teams: [] },
];
// The HTML files of the pages that the phone opened, one for each pairing, page and version ( kit is the kit of the Mac that baked the page, a3 is the page file
// that says where its title is, so a copy from an earlier app is read again). Past PAGE_FILES the folder keeps only the page
// that opens.
const PAGES = `${UPLOADS}/pages`;
// The files of chats with space agents that the phone opened (openFile).
const FILES = `${UPLOADS}/files`;
const PAGE_FILES = 20;
// The Library list of the Mac, read again each time the search or Pages opens (`opens`) and for each page that opens.
// Each key of a search and Pages wait for the read of their opening, which they do not start again. The read answers
// why it failed, or nothing.
let pageList: LvDocument[] = [];
// The list as the Mac last sent it. `pageList` is this list with the changes of the person that show at once
// (`pageEdits`): Pin, a share and Delete. A change leaves `pageEdits` when a read that started after the Mac took it
// ends, or at once when the Mac refuses it.
let listedList: LvDocument[] = [];
const pageEdits = new Map<string, { id: string; edit: (d: LvDocument) => LvDocument | null; read: number }>();
let pageEditCount = 0;
// The count of the reads of the list, and the newest read whose answer the list holds: an older answer that ends later
// is not applied.
let listReads = 0;
let listApplied = 0;
const withEdits = (): void => {
  let list = listedList;
  for (const e of pageEdits.values()) list = list.flatMap((d) => (d.id !== e.id ? [d] : [e.edit(d)].filter((x): x is LvDocument => x !== null)));
  pageList = list;
};
// The hash of the page kit of the Mac (`kit` of the list), part of the name of a kept page file. Empty: an older Mac.
let kitOfMac = '';
// The space agents of the list (`team_bots`): the agent of each space page, by its space bot ID.
let pageAgents: { id: string; name: string; team?: { room: string; name: string } | null }[] = [];
// The pages that a link opened by their keys, which the Library does not list (a space page of support-* or todos-*).
const keyedPages = new Map<string, LvDocument>();
const pageOf = (id: string): LvDocument | undefined => (useLive ? pageList : fixturePages).find((d) => d.id === id) ?? keyedPages.get(id);
let pageListOpens = -1;
// The spaces of this Mac (GET /v1/team/rooms), read with the list, for the share items of a page. A Mac without spaces,
// or without the route, has none.
let spaceRows: { room: string; name: string; state: string }[] = [];
let pageListRead: Promise<string> = Promise.resolve('');

// `space_name` of GET /v1/state: the name that the space button shows (empty: the name of the paired Mac). The app
// reads no value of `has`: the service sends a fixed set (Service.has), so each screen shows what that set allows.
let macSpace = '';
const takeSpaceName = (snap: Snapshot): void => {
  macSpace = snap.space_name ?? '';
};
const readPageList = async (): Promise<LvDocument[]> => {
  listReads += 1;
  const started = listReads;
  const reply = await (tunnel as Connection).request('GET', '/v1/documents', headers('GET', { 'Accept-Encoding': 'gzip' }));
  if (reply.status !== 200) throw new Error(failureOf(reply));
  const listed = (await jsonOf(reply)) as { documents?: LvDocument[]; team_bots?: typeof pageAgents; kit?: string };
  if (started < listApplied) return pageList;
  listApplied = started;
  listedList = listed.documents ?? [];
  for (const [key, e] of pageEdits) if (e.read < started) pageEdits.delete(key);
  withEdits();
  kitOfMac = listed.kit ?? '';
  pageAgents = listed.team_bots ?? [];
  const spacesReply = await (tunnel as Connection).request('GET', '/v1/team/rooms', headers('GET')).catch(() => null);
  const rooms = spacesReply && spacesReply.status === 200 ? ((await jsonOf(spacesReply)) as { rooms?: typeof spaceRows }).rooms ?? [] : [];
  if (started === listApplied) spaceRows = rooms;
  return pageList;
};

// The read of the list for this opening. A read that fails is tried again by the next reader.
const pageListFor = (opens: number): Promise<string> => {
  if (opens !== pageListOpens && connected()) {
    pageListOpens = opens;
    pageListRead = readPageList().then(() => '', (error) => {
      if (pageListOpens === opens) pageListOpens = -1;
      return (error as Error).message || 'The pages did not load.';
    });
  }
  return pageListRead;
};

// The page of a search: the agent that wrote it (`writer`, a chat of the phone or a space agent of another Mac, and
// `author`, its name), else the space of a page of another Mac.
const foundPage = (s: State, d: LvDocument, at: number): FoundPage => ({
  id: d.id, key: d.key ?? '', title: d.title, summary: d.summary ?? '', at, author: writerOf(s, d)?.name ?? d.team?.name ?? '', writer: writerOf(s, d)?.id ?? '',
  pinned: d.pinned === true, public: d.public === true, publicUrl: d.public_url ?? '', fromSpace: d.team != null, space: d.team?.room ?? '', shared: !d.team && (d.teams ?? []).length > 0, shares: sharesOf(d),
  sharedWith: d.team ? '' : (d.teams ?? []).map((t) => t.name).join(', '),
});

// The spaces that a page can go to: the Mac's, or in the fixture the Acme space of its space preview.
const spacesNow = (): { room: string; name: string; state: string }[] => (useLive ? spaceRows : [{ room: fixtureSpace.room, name: fixtureSpace.name, state: 'active' }]);

// The share items of a page (PageShareItem.items): one for each active space of this Mac, Stop for a space that has the
// page, in the order of the names. A space page of another Mac has none, and so has a page of an older Mac.
const sharesOf = (d: LvDocument): FoundPage['shares'] => {
  if (d.team || !d.teams) return [];
  const has = new Set(d.teams.map((t) => t.room));
  const items = spacesNow().filter((r) => r.state === 'active').map((r) => ({ space: r.room, name: r.name, shared: has.has(r.room) }));
  const listed = new Set(items.map((i) => i.space));
  items.push(...d.teams.filter((t) => !listed.has(t.room)).map((t) => ({ space: t.room, name: t.name, shared: true })));
  return items.sort((a, b) => a.name.localeCompare(b.name) || a.space.localeCompare(b.space));
};

// MARK: The layout

// The person's layout (skills/coconut/references/layout.md): one file on the Mac, `layout.json` (`arrangement.json`
// before) in the folder of the member, read with GET /v1/arrangement and written whole with PUT; the routes keep
// the old word. The app reads `text`, a step of the text size that a sentence set, and `layout`, the ID of the layout
// of the space that the member chose (space-layouts.ts): the space sets the tabs and the one bar, and the member only
// chooses among its layouts (the owner, 2026-12-13). It also reads `colors`, the color that the person gave a chat
// (Color in the "..." of the chat): an object from the id of a chat to the name of a color; a name that the app does
// not know shows no color and stays in the Mac's file. The app keeps the other fields of the Mac's file as they are.
// The fixture and a Mac without the route keep the layout on the phone.
// `tabs` and `oneBar` are the member's own tabs and one bar of before the layouts. The app changes neither and reads
// no own `tabs`; they stay in the file as they are, because the Mac refuses a file that changes them. `oneBar` of a
// file of `version` 2 still says the one bar where no `layout` is chosen: on a Mac of before the layouts, and in a
// space that has a layout "one-bar" (the service finds that one).
interface RawArrangement { version?: number; oneBar?: boolean; text?: string; layout?: string; tabs?: { name: string; symbol: string; key: string }[]; colors?: Record<string, string> }
// The names of the colors of a chat (`colorNames` of parts.contract).
const CHAT_COLORS = ['yellow', 'green', 'teal', 'blue'];
const VERSION = 2;
const filed = (value: unknown): boolean => typeof value === 'object' && value !== null && !Array.isArray(value);
const arrangementOf = (value: unknown): RawArrangement => {
  const v = filed(value) ? (value as { version?: unknown; oneBar?: unknown; text?: unknown; layout?: unknown; tabs?: unknown; colors?: unknown }) : {};
  const text = String(v.text);
  const tabs = pageTabsOf(v.tabs)?.map(({ name, symbol, key }) => ({ name, symbol, key }));
  const colors = Object.entries(filed(v.colors) ? (v.colors as Record<string, unknown>) : {})
    .filter(([id, color]) => id !== '' && typeof color === 'string' && CHAT_COLORS.includes(color)) as [string, string][];
  return {
    ...(v.version === VERSION && v.oneBar === true ? { version: VERSION, oneBar: true } : {}),
    ...(TEXT_STEPS.includes(text) && text !== 'normal' ? { text } : {}),
    ...(typeof v.layout === 'string' && LAYOUT_ID.test(v.layout) ? { layout: v.layout } : {}),
    ...(tabs ? { tabs } : {}),
    ...(colors.length > 0 ? { colors: Object.fromEntries(colors) } : {}),
  };
};
const parsedOf = (json: string): RawArrangement => {
  try {
    return arrangementOf(json === '' ? null : JSON.parse(json));
  } catch {
    return {};
  }
};
// The layout as the view reads it: the text size, the colors of the chats, the file as JSON (the phone keeps it), and
// what the space gives (`space`, of a read of the Mac or of the fixture): the layouts, the ID of the member's and of the
// default, and of the member's layout the one bar or the tabs of the bar as lines. `read`: they come from such a read.
// With no `space` (the phone's copy alone) the bar is not known here, and the view shows the bar that it kept.
const layoutOf = (a: RawArrangement, space: SpaceLayouts | undefined = undefined, read = false): Layout => {
  const mine = space?.layouts.find((l) => l.id === space.layout);
  return {
    textSize: TEXT_SIZES[a.text ?? 'normal'] ?? 'medium',
    oneBar: mine ? mine.oneBar : a.version === VERSION && a.oneBar === true,
    colors: Object.entries(a.colors ?? {}).map(([id, color]) => ({ id, color })),
    json: JSON.stringify(a),
    read,
    tabs: (mine?.tabs ?? []).map(lineOf),
    layouts: (space?.layouts ?? []).map((l) => ({ id: l.id, name: l.name, oneBar: l.oneBar, words: wordsOf(l), tabs: l.tabs.map(lineOf) })),
    mine: space?.layout ?? '',
    defaultId: space?.default ?? '',
  };
};
// The fixture's space file: its layouts (team-preview.json).
const fixtureLayout = (fixtureSpace as { layout?: unknown }).layout;

// MARK: The one call of the one bar

// The steps of the text size, as shares of the system's size (Exact's setRootFontSize), so Dynamic Type still counts.
const TEXT_STEPS = ['smaller', 'normal', 'bigger', 'biggest'];
const TEXT_SIZES: Record<string, string> = { smaller: '87.5%', normal: 'medium', bigger: '115%', biggest: '130%' };
// How long the bar waits for the Mac's answer before the words go to the agent as they are.
const DECIDE_WAIT = 2500;

// A change of the layout that the answer names, for the one part that the app changes: the text size, and its reset.
// Anything else answers why it cannot change.
const layoutChange = (a: RawArrangement, element: string, operation: string): RawArrangement | string => {
  if (operation === 'reset_all') return arrangementOf({ ...a, text: 'normal' });
  if (element === 'text_size' && (operation === 'bigger' || operation === 'smaller')) {
    const at = TEXT_STEPS.indexOf(a.text ?? 'normal') + (operation === 'bigger' ? 1 : -1);
    if (at < 0 || at >= TEXT_STEPS.length) return `The text is already at its ${operation === 'bigger' ? 'largest' : 'smallest'} size.`;
    return arrangementOf({ ...a, text: TEXT_STEPS[at] });
  }
  const name = (elementOf(element)?.name ?? 'that part').split(/[;:(]/)[0].trim();
  return `The one bar cannot change ${name} yet.`;
};

// Lines of fields apart by tabs, as the view sends the context.
const fieldsOf = (lines: string): string[][] => lines.split('\n').filter((l) => l.trim() !== '').map((l) => l.split('\t'));

// The fixture's answer, with no Mac: the keyword matcher of the layout,
// a place whose name holds a word of the words (not for a question), else work for the agent.
const fixtureAnswer = (sentence: string, go: string): Record<string, unknown> => {
  const layout = matchLocally(sentence, 'fixture');
  if (layout.isLayout) return { action: 'layout', element: layout.element, operation: layout.operation };
  const said = sentence.toLowerCase();
  // A question is work for the agent, even when it names a place ("How many orders did we get this week?").
  if (said.trim().endsWith('?') || /^(how|what|why|when|who|which|where|is|are|do|did|does|can|could|should|will)\b/.test(said.trim())) return { action: 'ask' };
  const place = placeOf(sentence, go);
  if (place) return { action: 'open', target: place[1], targetKind: place[0] };
  return { action: 'ask' };
};
// The place (`kind`, `id`, `name`) whose name holds a word of four letters or more of the sentence, or whose whole name
// is a word of the sentence ("Open QA").
const placeOf = (sentence: string, go: string): string[] | undefined => {
  const all = sentence.toLowerCase().split(/\W+/);
  const words = all.filter((w) => w.length > 3);
  return fieldsOf(go).find(([, , name]) => name?.trim() && (all.includes(name.trim().toLowerCase()) || words.some((w) => name.toLowerCase().includes(w))));
};
// Words that are surely for the agent: no word of the layout, no name of a place, and no verb
// that asks to go somewhere ("Go to R&D"). Only `open` and `layout` can change what the app does with words,
// so these go to the agent with no call.
const surelyAsk = (sentence: string, go: string): boolean => {
  const own = matchLocally(sentence, 'live');
  return !own.isLayout && own.probabilities.element === 0 && own.probabilities.operation === 0 && !placeOf(sentence, go)
    && !/^\s*(open|go to|show)\b/i.test(sentence);
};

// The file that the last change wrote, until the next read of the Mac's file.
let lastArranged: string | null = null;
// The Mac's file as it was read or last written, with every field, and the text size that the last sentence changed,
// with its value before and the value that this phone wrote (for its Undo).
let rawFile: Record<string, unknown> | null = null;
let undoField: { before: string; after: string } | null = null;
const fieldOf = (a: RawArrangement): string => a.text ?? 'normal';
// The Mac's file as it is now, read just before a change of one field. False when the Mac did not answer: then the
// change does not go, so it never writes over a file that the phone did not read.
// The answer is why there is no fresh read, or '' after one. A Mac that cannot read its own file (`error`) gives no read.
const readRaw = async (): Promise<string> => {
  const owner = pairing;
  const silent = 'your Mac did not answer. Try again.';
  if (!connected()) return silent;
  try {
    const reply = await (tunnel as Connection).request('GET', '/v1/arrangement', headers('GET'));
    if (reply.status !== 200) return silent;
    const body = (await jsonOf(reply)) as { arrangement?: unknown; error?: unknown };
    if (pairing !== owner) return silent;
    if (typeof body.error === 'string') return `your Mac could not read its layout file (${body.error})`;
    rawFile = filed(body.arrangement) ? (body.arrangement as Record<string, unknown>) : null;
    return '';
  } catch {
    return silent;
  }
};
// The text size changed in the Mac's file as it is now, so an agent's other edits stay; a relative step counts from
// that file too. The service checks the previous layout when the phone saves the change.
const withField = async (live: boolean, local: string, change: (a: RawArrangement) => RawArrangement | string):
    Promise<{ file: Record<string, unknown>; previous: typeof rawFile; now: RawArrangement; before: string } | string> => {
  const unread = live ? await readRaw() : '';
  if (unread !== '') return `The layout did not change: ${unread}`;
  const current = rawFile ? arrangementOf(rawFile) : parsedOf(local);
  const changed = change(current);
  if (typeof changed === 'string') return changed;
  // Only the text size changes: the colors of the chats are those of the file as it is now.
  const now = arrangementOf({ ...changed, colors: current.colors });
  return { file: { ...(rawFile ?? {}), text: fieldOf(now) }, previous: rawFile, now, before: fieldOf(current) };
};

// What a page asks the app: one JSON object with a `type`. A link is an http(s) address of at most 2,048 characters,
// with a host and no user name, spaces or control characters. The host is a name whose last label starts with a letter,
// or four numbers of 0 to 255, so a browser reads it as the app shows it (it would read 192.0.513 as 192.0.2.1).
const LINK = /^https?:\/\/([a-z0-9.-]+)(:\d{1,5})?(?:[/?#][^\s\u0000-\u001f\u007f]*)?$/i;
const NAME = /(^|\.)[a-z][a-z0-9-]*\.?$/i;
const IPV4 = /^((25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/;
// The host and port of a link that passes these checks, else ''.
const hostOf = (url: string): string => {
  const found = url.length <= 2048 ? LINK.exec(url) : null;
  const name = found ? found[1].toLowerCase() : '';
  return found && (NAME.test(name) || IPV4.test(name)) ? name + (found[2] ?? '') : '';
};
const pageAskOf = (data: string, pageId = ''): PageAsk => {
  const none = { type: '', url: '', host: '', y: 0, line: '', chat: '', page: '' };
  try {
    const ask = JSON.parse(data) as { type?: unknown; url?: unknown; y?: unknown; hidden?: unknown; foot?: unknown };
    // The outer file of the page (page_index.py) says where the person scrolled, and that a new file has its height.
    if (ask.type === 'scroll' && typeof ask.y === 'number' && Number.isFinite(ask.y)) return { ...none, type: 'scroll', y: Math.max(0, Math.round(ask.y)) };
    // `y` is 1 when the file takes the height of the field (`foot`), so the page can run under it.
    if (ask.type === 'ready') return { ...none, type: 'ready', y: ask.foot === true ? 1 : 0, page: pageId };
    // Whether the large title of the page has scrolled out of sight (page.js): `y` is 1 when it has, else 0; `page` is
    // the page of the frame that said it, which can be a kept frame that no longer shows.
    if (ask.type === 'title' && typeof ask.hidden === 'boolean') return { ...none, type: 'title', y: ask.hidden ? 1 : 0, page: pageId };
    if (ask.type === 'ask') return typeof ask.url === 'string' ? appLink(ask.url, pageId) : none;
    const host = ask.type === 'link' && typeof ask.url === 'string' ? hostOf(ask.url) : '';
    return host === '' ? none : { ...none, type: 'link', url: ask.url as string, host };
  } catch {
    return none;
  }
};

// A link of the app on a page (skills/coconut/references/pages.md): `coconut://page/<key>`, `coconut://chat/<agent>`
// and `coconut://ask[/<agent>]?text=<words>`. The agent is a name or an ID. It
// answers what the app does: open a page or a chat at once, or send after the Undo of the line (`line`, and `chat`,
// which a tap on the line opens). Any other link is `unknown`, and the app says so.
const APP_LINK = /^coconut:\/\/(page|chat|ask)(?:\/([^/?#]+))?\/?(?:\?([^#]*))?$/i;
const NOT_KNOWN = 'This page asked for something the app does not know.';
// The agent of a name or an ID: an agent of this Mac (`id`, its chat), or a space agent (`space`, its space ID,
// and its bot ID). None for a name that no agent has.
const agentOf = (s: State, named: string): { id: string; name: string; space: string } | null => {
  const want = named.trim().toLowerCase();
  const own = s.agents.find((p) => p.id === named || p.name.toLowerCase() === want);
  if (own) return { id: own.id, name: own.name, space: '' };
  const pageAgent = pageAgents.find((b) => b.id === named || b.name.toLowerCase() === want);
  if (pageAgent) return { id: pageAgent.id, name: pageAgent.name, space: pageAgent.team?.room ?? '' };
  // A space agent that takes direct messages has its one-to-one chat (`dm-t-<room>-<entry>`), also in the fixture.
  const direct = [...s.chats.values()].find((c) => isAgentMain(c) && (c.id === `dm-${named}` || c.agentName.toLowerCase() === want));
  return direct ? { id: direct.id.slice(3), name: direct.agentName, space: direct.id.split('-')[2] ?? '' } : null;
};
// The one-to-one chat with a space agent, when it takes direct messages.
const directWith = (s: State, agent: { id: string; space: string }): string => (agent.space && s.chats.has(`dm-${agent.id}`) ? `dm-${agent.id}` : '');
// The agent that wrote a page: for a space page its space agent, else the agent of its chat.
const writerOf = (s: State, d: LvDocument): { id: string; name: string; space: string } | null => {
  if (d.team) {
    const pageAgent = pageAgents.find((b) => b.id === d.bot_id);
    return pageAgent ? { id: pageAgent.id, name: pageAgent.name, space: d.team.room ?? pageAgent.team?.room ?? '' } : null;
  }
  const chat = s.chats.get(d.bot_id);
  return chat ? { id: chat.id, name: chat.agentName || chat.label, space: '' } : null;
};
const appLink = (url: string, pageId: string): PageAsk => {
  const none = { type: 'unknown', url: '', host: '', y: 0, line: NOT_KNOWN, chat: '', page: '' };
  const found = url.length <= 4096 ? APP_LINK.exec(url) : null;
  if (!found) return none;
  let target = '';
  let query: URLSearchParams;
  try {
    target = decodeURIComponent(found[2] ?? '');
    query = new URLSearchParams(found[3] ?? '');
  } catch {
    return none;
  }
  const kind = found[1].toLowerCase();
  const s = ensure();
  if (kind === 'page') {
    if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(target)) return none;
    // A key that the Library lists opens that page; another key asks the Mac, which also finds a hidden space page.
    const listed = (useLive ? pageList : fixturePages).find((d) => d.key === target);
    return { ...none, type: 'page', url, line: '', page: listed ? listed.id : useLive ? target : '' };
  }
  if (kind === 'chat') {
    const agent = agentOf(s, target);
    // A space agent opens in its one-to-one chat. One that takes no direct messages opens nothing.
    const chat = !agent ? '' : agent.space ? directWith(s, agent) : agent.id;
    return chat && s.chats.has(chat) ? { ...none, type: 'chat', url, line: '', chat } : none;
  }
  const words = (query.get('text') ?? '').trim();
  const page = pageOf(pageId);
  const agent = target ? agentOf(s, target) : page ? writerOf(s, page) : null;
  if (!agent || words === '' || words.length > 4000) return none;
  return { ...none, type: 'ask', url, line: `Sent to ${agent.name}`, chat: agent.space ? directWith(s, agent) : agent.id };
};

// A page that did not open, and why. `old` is a Mac whose service has no route for pages.
const pageFailed = (id: string, title: string, error: string, old = false, gone = false): PageFile => ({ id, key: '', title, path: '', error, old, gone });
// The open page reads the Mac again when a page changed, at most once in PAGE_EVERY, so a page that its agent saves
// every few seconds does not reload at each save. The last read of a page wins: a change in the wait is not lost.
const PAGE_EVERY = 4000;
let pageGate = { id: '', open: Promise.resolve() };

// The folder of pages holds the newest version of each page, and at most PAGE_FILES files.
// What `live.pages` was when the list was last read in full, for the open of a kept page that skips the read.
let keptAt: unknown = undefined;
// The newest copy of this page for the current pairing, as an opened page, or null.
const keptPage = async (storage: Storage, id: string, prefix: string): Promise<PageFile | null> => {
  const names = (await storage.fs.readdir(PAGES).catch((): string[] => [])).filter((n) => n.startsWith(prefix) && n.endsWith('.html'));
  let best = '';
  let at = -1;
  for (const name of names) {
    const stat = await storage.fs.stat(`${PAGES}/${name}`).catch(() => null) as { mtimeMs?: number; mtime?: Date | number } | null;
    const time = stat?.mtimeMs ?? (stat?.mtime instanceof Date ? stat.mtime.getTime() : Number(stat?.mtime ?? 0));
    if (stat && time >= at) { best = name; at = time; }
  }
  if (!best) return null;
  const known = pageOf(id);
  return { id, key: known?.key ?? '', title: known?.title ?? '', path: `${PAGES}/${best}`, error: '', old: false, gone: false };
};

const tidyPages = async (storage: Storage, prefix: string, keep: string): Promise<void> => {
  const names = await storage.fs.readdir(PAGES).catch((): string[] => []);
  const many = names.length > PAGE_FILES;
  for (const name of names) {
    const path = `${PAGES}/${name}`;
    if (path !== keep && (many || name.startsWith(prefix))) await storage.fs.rm(path).catch(() => undefined);
  }
};

// A key belongs to one pairing. The canonical ID also changes when a space replaces a page under that key.
const openPairedPage = async (storage: Storage, owner: Pairing, id: string, changed: unknown): Promise<PageFile> => {
  const prefix = `${owner.deviceId}~${encodeURIComponent(id)}~`;
  // Not connected: the newest copy that the phone keeps opens, and only a page that it does not keep fails.
  const connection = tunnel;
  if (!connection || !connected()) return (await keptPage(storage, id, prefix)) ?? pageFailed(id, '', lastError || 'Your Mac is not connected.');
  // The list is already here and `live.pages` has not changed since it was read: a page that the phone keeps opens at
  // once, with no wait for the Mac. A change of `live.pages` runs this again and brings a newer version in.
  const known = pageList.find((d) => d.id === id);
  if (known && keptAt === changed) {
    const path = `${PAGES}/${prefix}${known.version}-a3${kitOfMac ? `-${kitOfMac}` : ''}.html`;
    if (await storage.fs.stat(path).then(() => true, () => false)) return { id, key: known.key ?? '', title: known.title, path, error: '', old: false, gone: false };
  }
  if (pageGate.id === id) await pageGate.open;
  pageGate = { id, open: new Promise<void>((resolve) => setTimeout(resolve, PAGE_EVERY)) };
  let title = '';
  try {
    let page: LvDocument | undefined;
    try {
      page = (await readPageList()).find((d) => d.id === id);
      if (pairing === owner) keptAt = changed;
    } catch (error) {
      // The list did not read: a kept copy of the page opens in its place.
      const kept = await keptPage(storage, id, prefix);
      if (kept) return kept;
      throw error;
    }
    // A key that a link names and the Library does not list: the Mac finds the page (GET /v1/documents/<key>).
    if (pairing !== owner) return pageFailed(id, '', 'The pairing changed.');
    if (!page && /^[a-z0-9][a-z0-9-]{0,63}$/.test(id)) {
      const found = await connection.request('GET', `/v1/documents/${id}`, headers('GET', { 'Accept-Encoding': 'gzip' }));
      if (found.status === 200) {
        page = (await jsonOf(found)) as LvDocument;
        if (pairing === owner) keyedPages.set(id, page);
      } else if (found.status !== 404) return pageFailed(id, '', failureOf(found));
    }
    if (!page) {
      await tidyPages(storage, prefix, '');
      return pageFailed(id, '', 'This page is no longer in the Library.', false, true);
    }
    title = page.title;
    const canonical = page.id === id ? '' : encodeURIComponent(page.id) + '~';
    const path = `${PAGES}/${prefix}${canonical}${page.version}-a3${kitOfMac ? `-${kitOfMac}` : ''}.html`;
    const kept = await storage.fs.stat(path).then(() => true, () => false);
    if (!kept) {
      const reply = await connection.request('GET', `/v1/documents/${encodeURIComponent(page.id)}/page`, headers('GET', { 'Accept-Encoding': 'gzip' }));
      if (reply.status !== 200) {
        const why = failureOf(reply);
        return pageFailed(id, title, why, reply.status === 404 && why === 'This route was not found.');
      }
      const gzipped = Object.entries(reply.headers).some(([name, value]) => name.toLowerCase() === 'content-encoding' && value.toLowerCase() === 'gzip');
      await makeFolder(storage, UPLOADS);
      await makeFolder(storage, PAGES);
      await storage.fs.atomicWriteFile(path, gzipped ? await gunzip(reply.body) : reply.body);
      await tidyPages(storage, prefix, path);
    }
    return { id, key: page.key ?? '', title, path, error: '', old: false, gone: false };
  } catch (error) {
    return pageFailed(id, title, (error as Error).message || 'The page did not open.');
  }
};

// A new chat with a space agent (the pencil's menu): its first Send starts it on the Mac (`thread: "new"`), and
// the chat takes the place of the new chat. A Mac without chats gets the words in the one chat
// with the agent, with no error shown, as a Mac that takes no new chat of an agent of its own.
// The send of a new chat that no answer ended: its key and its uploaded files, kept for the retry (startThread).
// The empty chat that a send of the bar made on the Mac before its upload or message failed, for the retry (startChat).
// One record for the send of a new chat, whichever path it takes: its key, its uploaded files and the chat that it made.
// Each send that no answer ended has its own record, so a second send never takes the key of the first.
type StartAgain = { sig: string; key: string; chatKey: string; ids: string[] | null; got: string[]; chat: string };
const startAgain = new Map<string, StartAgain>();
const startOf = (sig: string): StartAgain => {
  const kept = startAgain.get(sig) ?? { sig, key: crypto.randomUUID(), chatKey: crypto.randomUUID(), ids: null, got: [], chat: '' };
  startAgain.set(sig, kept);
  if (startAgain.size > 8) startAgain.delete(startAgain.keys().next().value as string);
  return kept;
};
// A refusal of the Mac ends the send: the next try takes new keys and uploads again, in the chat that it made. A cut keeps all of it.
// The files that the Mac took before a refused upload stay taken; a refused message uploads them all again.
const startRefused = (again: StartAgain, error: unknown): void => {
  if (!cut(error)) Object.assign(again, { key: crypto.randomUUID(), chatKey: crypto.randomUUID(), ids: null, got: again.ids ? [] : again.got });
};
// Whether the Mac of a space agent takes chats of it: 200 yes, 404 no (an older Mac), else it throws, and the send waits.
const takesThreads = async (d: LiveDirect): Promise<boolean> => {
  if (d.thread !== '') return true;
  if (!(await until(connected))) throw new Error(lastError || 'Your Mac is not connected.');
  const path = `/v1/team/rooms/${encodeURIComponent(d.space)}/directs/${encodeURIComponent(d.other)}/threads`;
  const status = (await (tunnel as Connection).request('GET', path, headers('GET'))).status;
  if (status !== 200 && status !== 404) throw new Error('Your Mac did not answer. Try again.');
  return status === 200;
};
const startThread = async (s: State, main: ChatState, words: string, at: number, store: Store, storage: Storage, native: NativeModule | null | undefined, files: PickedFile[], photos: string[], heading: string): Promise<{ id: string }> => {
  const directAgent = main.directAgent ?? main.id.slice(3);
  s.counter += 1;
  let thread = `fixture${s.counter}`;
  if (useLive) {
    const direct = directOf(main.id);
    if (!direct) return { id: '' };
    // A space agent with no chat yet has no thread in the list, so the Mac says whether it takes chats (GET .../threads).
    let threads = true;
    try {
      threads = await takesThreads(direct);
    } catch (error) {
      lastError = failed(error);
      return { id: '' };
    }
    if (!threads) {
      if ((await sources.queueMessage([main.id, words, files, photos, at, ''], store, storage, native)).id === '') return { id: '' };
      return (await sources.sendMessage([main.id], store, storage, native)).ok ? { id: main.id } : { id: '' };
    }
    // Files go up first, one upload each, and only to a Mac that takes them (`direct_files`).
    if (files.length > 0 && direct.files !== true) return { id: '' };
    let again: StartAgain | null = null;
    let first: LvDirectMessage | undefined;
    try {
      const spaceBase = `/v1/team/rooms/${encodeURIComponent(direct.space)}`;
      // A retry of the same send, after an answer that was lost, keeps its key and its uploaded files, so the Mac
      // starts one chat and one run (a key of the Mac saves its reply).
      const sig = `${direct.space}|${directAgent}|${words}|${files.map((f) => f.path).join(',')}`;
      again = startOf(sig);
      again.ids ??= files.length === 0 ? [] : await upload(storage, words, files, photos, spaceFile(spaceBase), again.got);
      const ids = again.ids;
      const made = (await write('POST', `${spaceBase}/directs/${encodeURIComponent(directAgent)}/messages`, {
        text: words, thread: 'new', ...(ids.length > 0 ? { files: ids } : {}),
      }, again.key)) as { thread?: string; message?: LvDirectMessage };
      if (!made.thread) return { id: '' };
      thread = made.thread;
      first = made.message;
      startAgain.delete(sig);
    } catch (error) {
      lastError = failed(error);
      if (again) startRefused(again, error);
      return { id: '' };
    }
    // The Mac has the message and answers it as the chat shows it, so the chat opens with no read of the spaces: the
    // chat is routable from this answer, with the file capability of its agent, until a read of the spaces lists it
    // (`wrote`: a read that started before cannot take it off).
    wrote();
    if (!directOf(threadChatId(directAgent, thread))) {
      liveSpaces.find((t) => t.space === direct.space)?.directs.push({ ...direct, id: threadChatId(directAgent, thread), thread, title: heading, messages: [], unread: 0, typing: false, selfClosed: false });
    }
    if (first) await tookMessage(direct, { thread, message: first });
    if (latest) liveState = fromSnapshot(latest);
    version += 1;
  }
  const id = threadChatId(directAgent, thread);
  const state = ensure();
  // Until the Mac lists it (and always in the fixture), the chat is its first message.
  if (!state.chats.get(id)?.messages.length) {
    const sentAt = localAt(state, at);
    state.chats.set(id, {
      ...main, id, title: heading, label: heading,
      messages: [...(words === '' ? [] : [message(`${id}-1`, 'text', true, sentAt, words, { reads: true, entry: thread })]), ...fileRows(`${id}-f`, sentAt, files)],
      run: null, unread: 0, readMark: '',
      archived: false, directAgent, thread, selfClosed: false,
    });
  }
  return { id };
};

// Delete of a chat with a space agent (PUT <chat>/threads/<id>), and its Restore. The list of the Mac leaves an archived
// chat out, so the phone keeps it under Deleted chats until the list shows it again. A restored chat reads its own
// newest page (one request), not every space. It answers '' when the Mac took it, else why not.
const archiveThread = async (chat: ChatState, on: boolean): Promise<string> => {
  if (useLive) {
    const direct = directOf(chat.id);
    if (!direct) return 'Your Mac did not take it.';
    const base = `/v1/team/rooms/${encodeURIComponent(direct.space)}/directs/${encodeURIComponent(direct.other)}`;
    try {
      await write('PUT', `${base}/threads/${encodeURIComponent(direct.thread)}`, { archived: on });
    } catch (error) {
      return failed(error);
    }
    wrote();
    if (on) archivedThreads.set(chat.id, direct);
    else {
      archivedThreads.delete(chat.id);
      const messages = tunnel ? await threadMessages(askingAtMost(tunnel, 1), base, direct.thread, chat.id).catch((): LvDirectMessage[] => []) : [];
      // A read of the spaces that listed the chat meanwhile has its newer state; a page that failed keeps the old messages.
      const space = liveSpaces.find((t) => t.space === direct.space);
      if (space && !space.directs.some((d) => d.id === chat.id)) space.directs.push({ ...direct, messages: messages.length > 0 ? messages : direct.messages, unread: 0, typing: false });
    }
    rebuild();
  } else {
    chat.archived = on;
  }
  version += 1;
  return '';
};

// MARK: Notifications

// The person's notification settings, the same on each device of the Mac (notification_settings.py), as the last read of
// GET /v1/state/settings or the last answer of PUT /v1/settings/notifications gave them. Undefined: not read yet. Null:
// the Mac sent none, so it is older than them.
// `people` is null in a space with no chat of people (a member of a Mac without a person): the row is not offered.
type NotifySettings = { paused_until: string | null; people: string | null; agents: string; github?: string | null; mail?: string | null };
// The work hours of this iPhone (push_schedule.py), as GET /v1/device/push answers them.
type Schedule = { enabled: boolean; start: string; end: string; timezone: string; weekdays: number[]; outside: string };
let macNotify: NotifySettings | null | undefined;
// GET /v1/device/push and whether the Mac has a GitHub login and a Google connection, read once for each opening of the
// screen (`notifyRound`).
let macSchedule: Schedule | null = null;
// The choices of Notifications that wait for the Mac, over `macNotify` and `macSchedule`.
const notifyPending: Pending<NotifySettings> = new Set();
const schedulePending: Pending<Schedule> = new Set();
// The work hours, as the Mac confirmed them or before it says any, and as the screen shows them.
const hoursOf = (zone: string): Schedule => macSchedule ?? { enabled: false, start: '09:00', end: '18:00', timezone: zone, weekdays: [1, 2, 3, 4, 5, 6, 7], outside: 'urgent' };
let githubConnected: boolean | undefined;
let googleConnected: boolean | undefined;
let notifyRead = -1;
// The last registration of this run (registerPhonePush): a change of the work hours sends it again with them, since
// PUT /v1/device/push needs the token, and the route of the relay when the Mac keeps one (push.py registration).
let lastPush: { subscription: PushSubscription; config: PushConfig; environment: PushEnvironment; route?: RelayRoute } | null = null;
// The fixture's settings, changed in memory.
const fixtureNotify: NotifySettings = { paused_until: null, people: 'all', agents: 'all', github: 'mentions', mail: 'important' };
const fixtureSchedule: Schedule = { enabled: true, start: '09:00', end: '18:00', timezone: '', weekdays: [1, 2, 3, 4, 5, 6, 7], outside: 'urgent' };
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

// "9:00" for "09:00" (NotificationSentence.time).
const clockText = (hhmm: string): string => {
  const [h, m] = hhmm.split(':');
  return `${Number(h)}:${m ?? '00'}`;
};
// "Every day", "Weekdays", "Weekends", "None" or "Mon, Wed" (NotificationSchedule.summary).
const daysSummary = (days: number[]): string => {
  const chosen = [...new Set(days)].filter((d) => d >= 1 && d <= 7).sort();
  if (chosen.length === 7) return 'Every day';
  if (chosen.join() === '1,2,3,4,5') return 'Weekdays';
  if (chosen.join() === '6,7') return 'Weekends';
  if (chosen.length === 0) return 'None';
  return chosen.map((d) => WEEKDAYS[d - 1].slice(0, 3)).join(', ');
};
// "9:00–18:00, every day", with the city of the zone when it is not the phone's (NotificationSentence.workHours).
const hoursText = (s: Schedule, zone: string): string => {
  const summary = daysSummary(s.weekdays);
  const days = summary === 'Every day' ? 'every day' : summary === 'Weekdays' || summary === 'Weekends' ? summary.toLowerCase() : summary;
  let text = `${clockText(s.start)}–${clockText(s.end)}, ${days}`;
  if (s.timezone && s.timezone !== zone) text += `, ${(s.timezone.split('/').pop() ?? s.timezone).replaceAll('_', ' ')} time`;
  return text;
};
// "Paused until 14:30", with the day when the pause ends on another day (NotificationSettings.pauseText).
const pauseTextOf = (end: number, now: number, zone: string, locale: string): string => {
  try {
    const day = (t: number) => new Intl.DateTimeFormat(locale, { timeZone: zone, year: 'numeric', month: 'numeric', day: 'numeric' }).format(t);
    const weekday = day(end) === day(now) ? '' : `${new Intl.DateTimeFormat(locale, { timeZone: zone, weekday: 'long' }).format(end)} `;
    return `Paused until ${weekday}${new Intl.DateTimeFormat(locale, { timeZone: zone, timeStyle: 'short' }).format(end)}`;
  } catch {
    return `Paused until ${new Date(end).toISOString().slice(11, 16)} UTC`;
  }
};
// The end of a pause (NotificationSettings.Pause.end): tomorrow and next week start at 9:00 here, next week on Monday.
const pauseEndOf = (choice: string, now: number, offset: number): number => {
  if (choice === '30m') return now + 30 * MINUTE;
  if (choice === '1h') return now + HOUR;
  if (choice === '2h') return now + 2 * HOUR;
  const local = now + offset * MINUTE;
  const tomorrow = Math.floor(local / DAY) * DAY + DAY;
  const days = choice === 'week' ? (8 - new Date(tomorrow).getUTCDay()) % 7 : 0;
  return tomorrow + days * DAY + 9 * HOUR - offset * MINUTE;
};
// The times that Start and End offer: each half hour, and the one of the Mac when it is another.
const timesOf = (s: Schedule): { value: string; title: string; chosen: boolean }[] => {
  const values = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`);
  for (const v of [s.start, s.end]) if (!values.includes(v)) values.push(v);
  return values.sort().map((value) => ({ value, title: clockText(value), chosen: false }));
};
// A read of the Mac for the screen that keeps what it had when it fails.
const readOr = async <T>(path: string, fallback: T): Promise<T> => {
  try {
    return (await write('GET', path, new Uint8Array())) as T;
  } catch {
    return fallback;
  }
};

// One try of the relay route and, when the route or the token changed, one registration with the Mac. `force` asks the
// relay again after an earlier failure (relayOrDirect).
const pushNow = async (subscription: PushSubscription, environment: PushEnvironment, deviceId: string,
  appId: string, store: Store, force: boolean): Promise<void> => {
  const token = subscription.android?.token ?? subscription.apple?.deviceToken ?? '';
  const config = (await write('GET', '/v1/push/config', new Uint8Array())) as PushConfig;
  const route = await relayOrDirect({
    relay: RELAY, appId, fetch, attest, resetAttestation, keys: () => newKeys(), random,
    get: () => store.get(PUSH), set: (value) => {
      if (loadPairing(store)?.deviceId === deviceId) store.set(PUSH, value);
    },
  }, deviceId, token, environment, config, force || (environment === 'fcm' && token !== lastPush?.subscription.android?.token), launchAt);
  if (loadPairing(store)?.deviceId !== deviceId) return;
  const signed = [deviceId, token, environment, route?.route_id ?? '', route?.send_token ?? ''].join(':');
  lastPush = { subscription, config, environment, route };
  if (environment === 'fcm' && !route) return;
  if (signed === pushedAs) return;
  await registerPush(write, subscription, config, environment, route);
  pushedAs = signed;
  // The Mac knows this phone only now: ask again what it can use to reach it (`route`, `direct`).
  if (!route && lastPush) lastPush.config = (await write('GET', '/v1/push/config', new Uint8Array())) as PushConfig;
};

// MARK: Issues

// The inbox of the person (docs/issues.md): the open issues and pull requests that GitHub has assigned to the person.
// The phone reads and writes GitHub itself, as the person who signed in on this phone. The Mac has no part in it.
type Issues = Result<'loadIssues'>;
type Issue = Issues['items'][number];
type IssueComments = Result<'loadIssueComments'>;
// An item with its time: an ISO time of GitHub (`updated_at`, `created_at`), or in the fixture `at`, milliseconds from the launch.
type IssueRow = LvIssue & { at?: number };
type IssueSaid = LvIssueComment & { at?: number };
// The item of each act that GitHub took (null: closed), until a list of GitHub shows the same, or three lists after
// it: the search of GitHub knows a write only some seconds later.
const issueActs = new Map<string, { item: LvIssue | null; left: number }>();
// A checkbox that the person ticked or cleared, by `<id> <index>`, until GitHub answers each of its acts (`n`).
const issueTicks = new Map<string, { checked: boolean; n: number }>();
// What this phone keeps of the sign-in to GitHub, in the Keychain (secret.keep): the token and the login name. The
// token is in no file, no log and no state of a screen. Its one request to the Mac is the hand-off for the notices
// (handGithub, docs/issues.md "Notices on the phone").
interface GithubKept { token: string; login: string }
// The sign-in that a read of the Keychain found, or null once this run signed out (or GitHub refused the token). A read
// that found none or failed leaves it undefined, so the next call reads the Keychain again, as `pairing`: Exact gives an
// item that it could not read at a launch as none, and the phone then showed Sign in with the token still kept.
let github: GithubKept | null | undefined;
// The last read of the sign-in failed: the phone cannot tell whether it is signed in.
let githubFailed = false;
// The answers of `loadGithub` that could not tell (`GITHUB_DOUBTS` at most, as `DOUBTS` of the pairing).
let githubDoubts = 0;
const GITHUB_DOUBTS = 6;
// Whether this phone was signed in to GitHub, in the cache (SQLite, table `mark`), with no token: only then is a
// Keychain that shows no sign-in in doubt. `githubMarked` is what this run last wrote.
const GITHUB_MARK = 'github';
let githubMarked: boolean | undefined;
// A sign-in that waits for the person on github.com: its device code, which stays in this module, and the seconds
// between two asks.
let githubAsk: { device: string; interval: number } | null = null;
// The last list of GitHub, whether one came since the sign-in, why the last read failed, and the time before which
// GitHub wants no read (a rate limit).
let githubItems: LvIssue[] = [];
let githubRead = false;
let githubFault = '';
let githubWait = 0;
// The top priority (docs/issues.md): the open issue with the label `top priority` that changed last in the repositories
// of the owners of the inbox's items, or none. A read that fails keeps the last one.
let githubTop: LvIssue | null = null;
// The fixture is signed in from the start. `asked` is a sign-in of the fixture that waits: its first ask signs in.
const fixtureGithub = { signedIn: true, asked: false };
const SIGN_IN_AGAIN = 'Sign in to GitHub again.';
const OUT_OF_REACH = 'GitHub was out of reach.';
// A refusal of GitHub, in words for the person. `status` 0 is a request that did not arrive. A rate limit (429) has
// the seconds to wait (`after`) or the time of the next allowance in seconds since 1970 (`reset`), when GitHub gave one.
class GithubError extends Error {
  status: number;
  after: number;
  reset: number;
  constructor(status: number, message: string, after = 0, reset = 0) {
    super(message);
    [this.status, this.after, this.reset] = [status, after, reset];
  }
}
const githubKept = (store: Store): GithubKept | null => {
  if (LOCAL) return github ?? null;
  if (github === undefined) {
    let value: string | null = null;
    try {
      value = store.get(GITHUB);
      githubFailed = false;
    } catch {
      githubFailed = true;
    }
    try {
      const kept = value ? (JSON.parse(value) as Partial<GithubKept>) : null;
      if (kept && typeof kept.token === 'string' && kept.token !== '') github = { token: kept.token, login: typeof kept.login === 'string' ? kept.login : '' };
    } catch {
      // A damaged value is no sign-in.
    }
  }
  return github ?? null;
};
// The mark that this phone is signed in to GitHub, written when it changes. A write that fails is tried again later.
const markGithub = (storage: Storage, on: boolean): void => {
  if (githubMarked === on) return;
  githubMarked = on;
  void withCache(storage, async (db) => {
    await db.execute('CREATE TABLE IF NOT EXISTS mark (name TEXT PRIMARY KEY)');
    await db.execute(on ? 'INSERT OR IGNORE INTO mark (name) VALUES (?)' : 'DELETE FROM mark WHERE name = ?', [GITHUB_MARK]);
  }).catch(() => {
    githubMarked = undefined;
  });
};
// Whether the mark says that this phone was signed in. A storage that is slow or fails could not say no: a doubt.
const markedGithub = (storage: Storage): Promise<boolean> => within(withCache(storage, async (db) => {
  const table = await db.query("SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'mark'");
  return table.rows.length > 0 && (await db.query('SELECT 1 FROM mark WHERE name = ?', [GITHUB_MARK])).rows.length > 0;
}).catch(() => true), true);
// Sign out: the phone forgets the token and the list. `why` shows where the inbox was.
const githubOut = (store: Store, why = ''): void => {
  [github, githubAsk, githubItems, githubTop, githubRead, githubFault, githubWait] = [null, null, [], null, false, why, 0];
  issueActs.clear();
  issueTicks.clear();
  try {
    store.forget(GITHUB);
  } catch {
    // Nothing kept.
  }
};
const githubSaid = (data: unknown): string => {
  const said = data && typeof data === 'object' ? (data as { message?: unknown }).message : '';
  return typeof said === 'string' ? said : '';
};
// One request to the API of GitHub as the person: the JSON of the answer and the address of the next page, if any.
// The token goes only to an address of GITHUB_API. A 401 signs the phone out.
const githubCall = async (store: Store, method: string, path: string, body?: Record<string, unknown>): Promise<{ data: unknown; next: string }> => {
  const kept = githubKept(store);
  if (!kept) throw new GithubError(401, SIGN_IN_AGAIN);
  const url = path.startsWith('/') ? `${GITHUB_API}${path}` : path;
  if (!url.startsWith(`${GITHUB_API}/`)) throw new GithubError(0, OUT_OF_REACH);
  let reply: Response;
  try {
    const request = LOCAL ? localFetch(`/github${url.slice(GITHUB_API.length)}`, {
      method, body: body ? JSON.stringify(body) : undefined,
      headers: body ? { 'Content-Type': 'application/json' } : {},
    }) : fetch(url, {
      method, body: body ? JSON.stringify(body) : undefined, exactTimeout: 20000,
      headers: { Authorization: `Bearer ${kept.token}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28', ...(body ? { 'Content-Type': 'application/json' } : {}) },
    });
    reply = await request;
  } catch {
    throw new GithubError(0, OUT_OF_REACH);
  }
  const data: unknown = await reply.json().catch(() => null);
  if (reply.ok) return { data, next: /<([^>]+)>;\s*rel="next"/.exec(reply.headers.get('link') ?? '')?.[1] ?? '' };
  if (reply.status === 401) {
    if (github === kept) githubOut(store, SIGN_IN_AGAIN);
    throw new GithubError(401, SIGN_IN_AGAIN);
  }
  const said = githubSaid(data);
  const after = Number(reply.headers.get('retry-after') ?? '') || 0;
  const spent = reply.headers.get('x-ratelimit-remaining') === '0';
  if (reply.status === 429 || (reply.status === 403 && (after > 0 || spent || /rate limit/i.test(said)))) {
    throw new GithubError(429, 'GitHub asks for a pause. Try again in a few minutes.', after, spent ? Number(reply.headers.get('x-ratelimit-reset') ?? '') || 0 : 0);
  }
  throw new GithubError(reply.status, said !== '' ? `GitHub says: ${said}` : `GitHub answered ${reply.status}.`);
};
// One step of the sign-in (the device flow of GitHub): a form to github.com, with no token and no secret.
const githubForm = async (path: string, fields: Record<string, string>): Promise<Record<string, unknown>> => {
  const reply = await fetch(`${GITHUB_SITE}${path}`, {
    method: 'POST', headers: { Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded' }, exactTimeout: 20000,
    body: Object.entries(fields).map(([name, value]) => `${encodeURIComponent(name)}=${encodeURIComponent(value)}`).join('&'),
  });
  const data: unknown = await reply.json().catch(() => null);
  if (!data || typeof data !== 'object') throw new GithubError(reply.status, `GitHub answered ${reply.status}.`);
  return data as Record<string, unknown>;
};
// Why GitHub refused a step of the sign-in, from its `error` and `error_description`.
const githubRefusal = (data: Record<string, unknown>): string => {
  const [name, words] = [typeof data.error === 'string' ? data.error : '', typeof data.error_description === 'string' ? data.error_description : ''];
  return words !== '' ? `GitHub says: ${words}` : name !== '' ? `GitHub says: ${name}` : 'GitHub did not answer as expected.';
};
// One issue or pull request as GitHub gives it (a result of the search, or one issue), as the app keeps it.
// The two searches of the inbox: what is assigned to the person, and the pull requests that wait on their review
// (asked of them or of a team of theirs; GitHub drops the ask once they review).
const INBOX_ASKS = ['is:open assignee:@me archived:false', 'is:open is:pr review-requested:@me archived:false'];
// The search of the top priority: only its first result counts, so there is one at most.
const TOP_ASK = 'is:open is:issue label:"top priority" archived:false';
// It asks only among the repositories of the owners (organizations and people) of the inbox's items, of at most this many.
const TOP_OWNERS = 5;
// The items of both searches as one list: each item once, the newest change first, at most 50. An item that only the
// second search found is `review`.
const inboxOf = ([assigned, asked]: unknown[][]): LvIssue[] => {
  const seen = new Set<string>();
  const mine = assigned.flatMap(githubItem);
  const waiting = asked.flatMap(githubItem).map((i) => ({ ...i, review: true }));
  return [...mine, ...waiting]
    .filter((i) => (seen.has(i.id) ? false : (seen.add(i.id), true)))
    .sort((a, b) => parse(b.updated_at || b.created_at) - parse(a.updated_at || a.created_at))
    .slice(0, 50);
};
const githubItem = (raw: unknown): LvIssue[] => {
  const r = (raw && typeof raw === 'object' ? raw : {}) as {
    repository_url?: string; number?: number; html_url?: string; pull_request?: unknown; title?: string; body?: string | null; state?: string;
    labels?: unknown[]; assignees?: unknown[]; user?: { login?: string } | null; comments?: number; created_at?: string; updated_at?: string;
  };
  const repo = /^https:\/\/api\.github\.com\/repos\/([^/]+\/[^/]+)$/.exec(r.repository_url ?? '')?.[1];
  if (!repo || typeof r.number !== 'number') return [];
  const named = (list: unknown[] | undefined, field: 'name' | 'login'): string[] => (list ?? []).flatMap((one) => {
    const name = typeof one === 'string' ? one : one && typeof one === 'object' ? (one as Record<string, unknown>)[field] : '';
    return typeof name === 'string' && name !== '' ? [name] : [];
  });
  const body = r.body ?? '';
  return [{
    id: `${repo}#${r.number}`, repo, number: r.number, url: r.html_url ?? '', pull_request: r.pull_request !== undefined && r.pull_request !== null, title: r.title ?? '', body,
    tasks: issueTasks(body), state: r.state ?? 'open', labels: named(r.labels, 'name'), assignees: named(r.assignees, 'login'), author: r.user?.login ?? '',
    comments: r.comments ?? 0, created_at: r.created_at ?? '', updated_at: r.updated_at ?? '',
  }];
};
// A pull request on its page (docs/issues.md, "A pull request"): what GitHub's GraphQL API says of it, and the words
// of the page. The approvals that this run sent, by `<id> <sha>`, count before GitHub shows them.
const pullApproved = new Set<string>();
interface PullCheck { name?: string; status?: string; conclusion?: string | null; context?: string; state?: string }
interface PullRepo {
  viewerPermission?: string; squashMergeAllowed?: boolean; mergeCommitAllowed?: boolean; rebaseMergeAllowed?: boolean;
  pullRequest?: {
    state?: string; merged?: boolean; isDraft?: boolean; mergeStateStatus?: string; reviewDecision?: string | null; baseRefName?: string; headRefOid?: string;
    viewerDidAuthor?: boolean; viewerLatestReview?: { state?: string; commit?: { oid?: string } | null } | null;
    commits?: { nodes?: Array<{ commit?: { statusCheckRollup?: { contexts?: { nodes?: PullCheck[] } } | null } }> };
  } | null;
}
const pullView = (id: string, repo: PullRepo, approved: Set<string>): Pull => {
  const pr = repo.pullRequest ?? {};
  const [base, sha, number] = [pr.baseRefName ?? 'main', pr.headRefOid ?? '', id.slice(id.indexOf('#'))];
  const checks = (pr.commits?.nodes?.at(-1)?.commit?.statusCheckRollup?.contexts?.nodes ?? []).flatMap((c) => {
    const name = c.name ?? c.context ?? '';
    if (name === '') return [];
    const state = c.context !== undefined
      ? (c.state === 'SUCCESS' ? 'ok' : c.state === 'PENDING' || c.state === 'EXPECTED' ? 'run' : 'bad')
      : c.status !== 'COMPLETED' ? 'run' : ['SUCCESS', 'NEUTRAL', 'SKIPPED'].includes(c.conclusion ?? '') ? 'ok' : 'bad';
    return [{ name, state }];
  });
  const [bad, run, all] = [checks.filter((c) => c.state === 'bad'), checks.filter((c) => c.state === 'run'), checks.length];
  const plural = (n: number): string => (n === 1 ? 'check' : 'checks');
  const named = bad.slice(0, 2).map((c) => c.name).join(', ') + (bad.length > 2 ? ` +${bad.length - 2}` : '');
  const line = all === 0 ? 'No checks'
    : bad.length > 0 ? `${bad.length} of ${all} ${plural(all)} failed: ${named}`
    : run.length > 0 ? `${run.length} of ${all} ${plural(all)} running`
    : `${all} ${plural(all)} passed`;
  const open = pr.state === 'OPEN';
  const mine = pr.viewerLatestReview?.state === 'APPROVED' && (pr.viewerLatestReview.commit?.oid ?? sha) === sha;
  const approve = !open || pr.isDraft || pr.viewerDidAuthor ? '' : mine || approved.has(`${id} ${sha}`) ? 'Approved' : 'Approve';
  const status = pr.mergeStateStatus ?? 'UNKNOWN';
  const blocked = pr.reviewDecision === 'REVIEW_REQUIRED' ? 'Needs an approving review.'
    : pr.reviewDecision === 'CHANGES_REQUESTED' ? 'Changes were requested.'
    : bad.length > 0 ? 'Required checks have not passed.'
    : run.length > 0 ? 'Waiting for required checks.'
    : 'Blocked by a branch rule.';
  const note = pr.merged ? `Merged into ${base}`
    : !open ? 'Closed without merging'
    : pr.isDraft || status === 'DRAFT' ? 'Draft. Mark it ready on GitHub.'
    : status === 'DIRTY' ? `Conflicts with ${base}. Resolve them on GitHub.`
    : status === 'BEHIND' ? `Behind ${base}. Update the branch on GitHub.`
    : status === 'BLOCKED' ? blocked
    : status === 'UNKNOWN' ? 'Checking whether it can merge…'
    : '';
  const method = repo.squashMergeAllowed !== false ? 'squash' : repo.mergeCommitAllowed !== false ? 'merge' : 'rebase';
  const [verb, done] = method === 'squash' ? ['Squash and merge', 'squashed and merged'] : method === 'merge' ? ['Merge', 'merged'] : ['Rebase and merge', 'rebased and merged'];
  const merge = open && ['ADMIN', 'MAINTAIN', 'WRITE'].includes(repo.viewerPermission ?? '');
  const ready = merge && sha !== '' && ['CLEAN', 'UNSTABLE', 'HAS_HOOKS'].includes(status);
  const failed = status === 'UNSTABLE' && bad.length > 0 ? `${bad.length} of ${all} ${plural(all)} failed. ` : '';
  return {
    id, checks: line, failing: bad.length > 0, note, approve, merge, ready, why: ready ? '' : note, sha, method, verb,
    ask: `${failed}${number} will be ${done} into ${base}.`, unsure: open && status === 'UNKNOWN',
  };
};
// GitHub refused an approval or a merge: its own words, or why in the words of the page.
const pullRefusal = (error: unknown, what: 'approval' | 'merge'): GithubError => {
  if (!(error instanceof GithubError) || error.status === 0) return new GithubError(0, what === 'merge' ? 'No connection. Not merged.' : 'No connection. Not approved.');
  if (error.status === 409) return new GithubError(409, 'The branch changed. Look again, then merge.');
  if (error.status === 403) return new GithubError(403, 'Your GitHub account may not do this here.');
  if (error.status === 401 || error.status === 429) return error;
  return new GithubError(error.status, `GitHub did not ${what === 'merge' ? 'merge it' : 'take the approval'}: ${error.message.replace(/^GitHub says: /, '')}`);
};
// The address of a pull request at the API of GitHub, from its `id`.
const pullPath = (id: string): string => issuePath(id).replace(/\/issues\/(\d+)$/, '/pulls/$1');

/// The message of a squash: the title with the number, and the description without its HTML comments.
function squashText(title: string, number: number, body: string): { commit_title: string; commit_message: string } {
  return { commit_title: `${title.trim()} (#${number})`, commit_message: body.replace(/<!--[\s\S]*?-->/g, '').replace(/\r\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim() };
}

async function squashMessage(store: Store, id: string): Promise<{ commit_title?: string; commit_message?: string }> {
  try {
    const pull = (await githubCall(store, 'GET', pullPath(id))).data as { title?: string; number?: number; body?: string | null } | null;
    if (!pull || typeof pull.title !== 'string' || typeof pull.number !== 'number') return {};
    return squashText(pull.title, pull.number, pull.body ?? '');
  } catch {
    return {};
  }
}
// The address of one item at the API of GitHub, from its `id` (`<owner>/<repo>#<number>`), or empty.
const issuePath = (id: string): string => {
  const found = /^([^/#\s]+)\/([^/#\s]+)#(\d+)$/.exec(id);
  return found ? `/repos/${encodeURIComponent(found[1])}/${encodeURIComponent(found[2])}/issues/${found[3]}` : '';
};
// A list of GitHub came: an act whose item the list shows as the act left it is done.
const issuesRead = (): void => {
  for (const [id, act] of issueActs) {
    const now = githubItems.find((i) => i.id === id) ?? (githubTop?.id === id ? githubTop : undefined);
    act.left -= 1;
    if (act.left <= 0 || (act.item === null ? !now : !!now && now.updated_at >= act.item.updated_at)) issueActs.delete(id);
  }
};
// The fixture's inbox: an issue with a task list, a pull request, and an issue with a comment. Its acts change it in memory.
// Its top priority is an issue that is assigned to another member, so it is no item of the inbox.
let fixtureInbox: { items: IssueRow[]; top: IssueRow | null; said: Map<string, IssueSaid[]>; count: number } | null = null;
const fixtureIssues = (): NonNullable<typeof fixtureInbox> => {
  if (fixtureInbox) return fixtureInbox;
  const issue = (number: number, at: number, title: string, body: string, extra: Partial<IssueRow> = {}): IssueRow => ({
    id: `example/shop#${number}`, repo: 'example/shop', number, url: `https://example.com/shop/issues/${number}`, pull_request: false, title, body,
    tasks: issueTasks(body), state: 'open', labels: [], assignees: [], author: 'juno', comments: 0, created_at: '', updated_at: '', at, ...extra,
  });
  const items = [
    issue(412, -40 * MINUTE, 'Choose what goes out with the refund email',
      'Two sellers got the Friday refund twice. I reversed the second refund of each and wrote the email to both.\n\nTick what I should do with it:\n\n'
      + '- [x] Send the email to both sellers\n- [ ] Add the date of the next payout\n- [ ] Post a note on the status page', { labels: ['support'] }),
    issue(408, -3 * HOUR, 'Keep the idempotency key on a payout retry',
      'A retry after a timeout made a new key, so a payout could go twice. This keeps the first key.\n\nAll 212 payout specs pass. Merge it on GitHub when you have read it.',
      { pull_request: true, url: 'https://example.com/shop/pull/408', labels: ['payouts'] }),
    issue(405, -5 * HOUR, 'Show the payout date on the receipt',
      'Buyers ask when the seller gets paid. The receipt now shows the date of the next payout.\n\nThe receipt specs pass.',
      { pull_request: true, url: 'https://example.com/shop/pull/405', author: 'mira', review: true }),
    issue(397, -26 * HOUR, 'Which day should the weekly sales report go out?',
      'The report goes out on **Monday at 09:00 UTC** now.\n\nComment with the day you want, or close this issue to keep Monday.', { comments: 1 }),
  ];
  const said = new Map<string, IssueSaid[]>([['example/shop#397', [
    { id: 'fixture-1', author: 'juno', body: 'Most sellers open the report on Tuesday morning, so Tuesday is my suggestion.', url: '', created_at: '', at: -25 * HOUR },
  ]]]);
  const top = issue(390, -2 * HOUR, 'Checkout fails for cards that need a bank approval',
    'Since the release of Tuesday, a buyer whose bank asks for an approval gets an error after the approval, and the order is not placed.\n\n'
    + 'About one order in twelve is lost. Nothing else ships until this is fixed.', { labels: ['top priority', 'checkout'], author: 'mira' });
  fixtureInbox = { items, top, said, count: 0 };
  return fixtureInbox;
};
// The checkboxes of a body, as GitHub counts them: a checkbox inside a code block is text.
const ISSUE_TASK = /^\s*[-*+] \[([ xX])\] (.*)$/;
const issueLines = (body: string): { line: string; task: RegExpExecArray | null }[] => {
  let fenced = false;
  return body.replace(/\r\n?/g, '\n').split('\n').map((line) => {
    if (/^(```|~~~)/.test(line.trimStart())) {
      fenced = !fenced;
      return { line, task: null };
    }
    return { line, task: fenced ? null : ISSUE_TASK.exec(line) };
  });
};
const issueTasks = (body: string): LvIssueTask[] => issueLines(body).filter((l) => l.task)
  .map((l, index) => ({ index, text: (l.task as RegExpExecArray)[2].trim(), checked: (l.task as RegExpExecArray)[1] !== ' ' }));
// The body without its task list: the page draws the checkboxes themselves, under the words.
const issueWords = (body: string): string => issueLines(body).filter((l) => !l.task).map((l) => l.line).join('\n').trim();
// The body with checkbox `index` (as `issueTasks` counts) ticked or cleared. It refuses a body that has no such
// checkbox or other words in it than `words` (the issue changed since the phone read it), and two checkboxes with the
// same words, since the number alone does not say which one the person saw.
const issueTicked = (body: string, index: number, words: string, on: boolean): string => {
  if (issueTasks(body).filter((t) => t.text === words.trim()).length > 1) throw new GithubError(409, 'Two checkboxes of this issue have the same words. Tick it on GitHub.');
  const lines = body.split('\n');
  let [count, fenced] = [-1, false];
  for (let at = 0; at < lines.length; at += 1) {
    const bare = lines[at].replace(/\r+$/, '');
    if (/^(```|~~~)/.test(bare.trimStart())) {
      fenced = !fenced;
      continue;
    }
    const task = fenced ? null : ISSUE_TASK.exec(bare);
    if (!task) continue;
    count += 1;
    if (count !== index) continue;
    if (task[2].trim() !== words.trim()) break;
    const mark = bare.indexOf('[');
    lines[at] = `${lines[at].slice(0, mark)}${on ? '[x]' : '[ ]'}${lines[at].slice(mark + 3)}`;
    return lines.join('\n');
  }
  throw new GithubError(409, 'This issue changed on GitHub. Read it again.');
};
// The items that the screens show now: the list of GitHub with the acts that it does not show yet, or the fixture's.
const issueRows = (): IssueRow[] => {
  if (!useLive) return fixtureGithub.signedIn ? fixtureIssues().items : [];
  return githubItems.flatMap((i) => {
    const act = issueActs.get(i.id);
    return !act ? [i] : act.item ? [act.item] : [];
  });
};
// The top priority that the screens show now, with an act that GitHub's search does not show yet, or the fixture's.
const topRow = (): IssueRow | null => {
  if (!useLive) return fixtureGithub.signedIn ? fixtureIssues().top : null;
  const act = githubTop ? issueActs.get(githubTop.id) : undefined;
  return act ? act.item : githubTop;
};
// The item of an act: an item of the inbox, or the top priority.
const issueRow = (id: string): IssueRow | undefined => issueRows().find((i) => i.id === id) ?? [topRow()].find((i) => i?.id === id) ?? undefined;
// The name of an item in a route and in a testId: its ID without the `/` and the `#`.
const issueKey = (id: string): string => id.replace(/[/#]/g, '--');
const issueView = (i: IssueRow, zero: number): Issue => {
  const tasks = (i.tasks ?? []).map((t) => ({ index: t.index, text: t.text, label: t.text.replace(/\*\*|__|`/g, ''), checked: issueTicks.get(`${i.id} ${t.index}`)?.checked ?? t.checked }));
  return {
    id: i.id, key: issueKey(i.id), repo: i.repo.slice(i.repo.indexOf('/') + 1), number: i.number, url: i.url, pullRequest: i.pull_request === true, title: i.title,
    body: parasOf(issueWords(i.body ?? '')), tasks, done: tasks.filter((t) => t.checked).length, labels: i.labels ?? [], author: i.author ?? '',
    comments: i.comments ?? 0, at: i.at !== undefined ? zero + i.at : parse(i.updated_at || i.created_at), review: i.review === true,
  };
};

const sources: Sources = {
  // Whether this phone is paired, from the Keychain. `answered` is false while the phone cannot tell: the read failed,
  // or the Keychain shows none and the phone still keeps a state of a Mac (`keepsState`). The screens then wait and ask
  // again, and show no pairing screen. A phone that this run unpaired is not paired, at once.
  // The kept state is read here, before the first screen, so a launch shows the last Home while the Mac connects. The
  // answer waits for it at most `KEPT_WAIT`.
  // In a build for the tests, the case `keychain-unread` is a read that did not tell: the real one answers on real time,
  // which no step of a test holds.
  loadSaved: async ([_pairs, variant], store, storage) => {
    if (LOCAL) {
      try {
        localSession = store.get(LOCAL_SESSION) ?? '';
        if (!localSession) throw new Error('Open the local Coconuts URL printed by the launcher.');
        const response = await localFetch('/session');
        if (!response.ok) throw new Error('Open the local Coconuts URL printed by the launcher.');
        const { id } = await response.json() as { id: string };
        pairing = { route: `local:${id}`, macName: 'this computer', deviceId: id, token: '', client: '',
          macKey: '', privateKey: '', publicKey: '' };
        return { answered: true, paired: true, macName: pairing.macName, deviceId: id, fixture: false, local: true };
      } catch (error) {
        settle(failed(error));
        return { answered: false, paired: false, macName: '', deviceId: '', fixture: false, local: true };
      }
    }
    if (FIXTURE === '1' && variant === FIXTURE_CASES.keychainUnread) return { answered: false, paired: false, macName: '', deviceId: '', fixture: true, local: false };
    if (loadPairing(store)) await within(openKept(store, storage), undefined);
    else if (pairing !== null && (pairingFailed || (doubts < DOUBTS && (await keepsState(storage))))) {
      // The Keychain may have answered while the storage was read.
      if (!loadPairing(store) && pairing !== null) {
        if (!pairingFailed) doubts += 1;
        return { answered: false, paired: false, macName: '', deviceId: '', fixture: FIXTURE === '1', local: false };
      }
    }
    const saved = loadPairing(store);
    return { answered: true, paired: saved !== null, macName: saved?.macName ?? '', deviceId: saved?.deviceId ?? '', fixture: FIXTURE === '1', local: false };
  },

  // A wake can finish after the person unpaired. Check the pairing again before posting.
  openPush: async ([data, now], store) => {
    const device = loadPairing(store)?.deviceId;
    if (!device) return false;
    const alert = await openNotification(data, store.get(PUSH), device, now, pause);
    if (!alert || loadPairing(store)?.deviceId !== device) return false;
    await showNotification(alert);
    return true;
  },

  // Register the installed app on connection and token changes. APNs takes its environment from the
  // provisioning profile via App Attest. Android uses FCM and always requires a verified route.
  registerPhonePush: async ([subscription, status, force], store) => {
    const phone = subscription as PushSubscription | null;
    const saved = loadPairing(store);
    const appId = phone?.android?.appId ?? phone?.apple?.appId;
    if (!saved || !phone || !appId || !(phone.android?.token ?? phone.apple?.deviceToken)) return { ok: false };
    const environment = phone.android ? 'fcm' : status?.apple?.environment === 'development' ? 'development' : 'production';
    // `force` (the Notifications screen opens, Try again) asks again only for a phone that has no route after a failure.
    if (force && !phone.android && (!lastPush || lastPush.route || !pushFault())) return { ok: false };
    await pushNow(phone, environment, saved.deviceId, appId, store, force);
    return { ok: true };
  },

  // The Notifications screen and the row of You that opens it. The settings of the Mac come with its settings
  // (readSettings); the work hours of this iPhone, and whether the Mac has GitHub and Gmail, are read once for each
  // opening (`round`). `minute` is the minute since launch, so a pause that ended shows as ended.
  loadNotify: async ([live, _version, round, minute, zone, locale, zero], store): Promise<Notify> => {
    const now = zero + minute * MINUTE;
    let settings: NotifySettings | null | undefined = fixtureNotify;
    let schedule: Schedule = { ...fixtureSchedule, timezone: fixtureSchedule.timezone || zone };
    let github = true, mail = false, registered = true, error = '', cut = false, why = '', sure = false;
    if (live) {
      if (round !== notifyRead) {
        notifyRead = round;
        // The four reads go side by side.
        const [read, status, github, google] = await Promise.all([
          macNotify === undefined ? readOr<{ notifications?: NotifySettings | null } | null>('/v1/state/settings', null) : null,
          readOr<{ schedule?: Schedule } | null>('/v1/device/push', null),
          readOr<{ connected?: boolean } | null>('/v1/settings/github', null),
          readOr<{ connected?: boolean } | null>('/v1/settings/google', null),
        ]);
        if (read && macNotify === undefined) macNotify = read.notifications ?? null;
        if (status?.schedule) macSchedule = status.schedule;
        githubConnected = github?.connected;
        googleConnected = google?.connected;
      }
      // No path that the app knows of: the phone has no route, the relay route failed (the reason), and the Mac does not
      // say that it sends direct. A Mac that says `route` and `direct` false is sure (noRouteSure); an older Mac says nothing.
      why = pushFault();
      cut = lastPush !== null && !lastPush.route && why !== '' &&
        (lastPush.environment === 'fcm' || (lastPush.config.route !== true && lastPush.config.direct !== true));
      sure = cut && (lastPush?.environment === 'fcm' || lastPush?.config.direct === false);
      settings = macNotify ? withPending(macNotify, notifyPending) : macNotify;
      if (settings === undefined) error = lastError || 'Your Mac is not connected.';
      schedule = withPending(hoursOf(zone), schedulePending);
      github = settings?.github != null && githubConnected !== false;
      mail = settings?.mail != null && googleConnected === true;
      registered = lastPush !== null;
    }
    const pauseEnd = settings?.paused_until ? Date.parse(settings.paused_until) || 0 : 0;
    const outside = schedule.enabled ? schedule.outside : 'same';
    const hours = hoursText(schedule, zone);
    return {
      noRoute: cut, noRouteSure: sure, noRouteReason: cut ? why : '', ready: settings !== undefined, error, known: settings != null, pauseEnd, pauseText: pauseEnd ? pauseTextOf(pauseEnd, now, zone, locale) : '',
      people: settings?.people === null ? '' : settings?.people ?? 'all', agents: settings?.agents ?? 'all',
      github: github ? settings?.github ?? 'mentions' : '', mail: mail ? settings?.mail ?? 'important' : '',
      registered, outside, start: schedule.start, end: schedule.end, hours, times: timesOf(schedule),
      days: WEEKDAYS.map((name, i) => ({ value: String(i + 1), title: name, chosen: schedule.weekdays.includes(i + 1) })),
      detail: outside === 'same' ? 'At any time' : `Work hours ${hours}`,
    };
  },

  // A new pairing code and its box on the relay, which keeps it for 10 minutes.
  pairCode: async ([, , phone]) => {
    box = newBox();
    setup = null;
    try {
      const made = await boxRequest('PUT');
      if (made.status === 201 || made.status === 200) return { code: box.code, id: box.id, error: '' };
      return { code: '', id: '', error: made.status === 429 ? 'Coconuts is busy. Wait one minute, then make a new code.' : `Coconuts could not make a code (error ${made.status}).` };
    } catch {
      return { code: '', id: '', error: `This ${phone} is not online. Check the connection, then make a new code.` };
    }
  },

  // Waits up to 25 seconds for the setup that the Mac seals into the box, then opens it.
  pairWait: async ([id]) => {
    const state = (status: string, macName = '', error = '') => ({ status, id, macName, error });
    if (!box || box.id !== id) return state('expired');
    if (setup) return state('ready', setup.name);
    try {
      const got = await boxRequest('GET', '?wait=25');
      if (got.status === 204) return state('waiting');
      if (got.status === 404) return state('expired');
      if (got.status !== 200) return state('error', '', `Coconuts could not check the code (error ${got.status}).`);
      const opened = await openBox(box, new Uint8Array(await got.arrayBuffer()), pause);
      await boxRequest('DELETE').catch(() => undefined);
      if (!opened) return state('error', '', 'The answer from your Mac did not open. Make a new code.');
      if (opened.relay !== RELAY) return state('error', '', 'This Mac uses another Coconuts server, which this app cannot reach.');
      setup = opened;
      return state('ready', opened.name);
    } catch {
      // A long poll that the network dropped: the next poll asks again.
      return state('waiting');
    }
  },

  // A pairing link of the Mac (`coconuts member invite`), which the person pasted or the camera opened: it is the setup,
  // as the answer in the box is, so `pairWait` says ready for the code that shows. `now` is the phone's clock in ms.
  pairLink: async ([link, now, phone]) => {
    const got = parseSetup(String(link));
    if (!got) return { ok: false, error: 'This is not a pairing link. Copy the whole link from your Mac.' };
    if (got.relay !== RELAY) return { ok: false, error: 'This Mac uses another Coconuts server, which this app cannot reach.' };
    if (got.expires * 1000 < Number(now)) return { ok: false, error: 'This link ended. Make a new one on your Mac.' };
    if (!box) return { ok: false, error: `This ${phone} is not ready to pair. Try again.` };
    setup = got;
    return { ok: true, error: '' };
  },

  // The socket ticket of a round: with the pairing ticket of the setup, or with the client token of the saved pairing.
  prepare: async ([key], store, storage) => {
    roundKey = key;
    if (LOCAL) return key;
    try {
      let next: Plan;
      let authorization: string;
      if (key.startsWith('pair:')) {
        if (!setup) throw new Error('This code no longer works.');
        pairKeys = pairKeys ?? (await newKeys(pause));
        next = { kind: 'pair', route: setup.route, macKey: setup.macKey, keys: pairKeys, psk: pairingPsk(setup.secret) };
        authorization = `Ticket ${relayTicket(setup.secret)}`;
      } else {
        const saved = loadPairing(store);
        const macKey = saved ? fromBase64Url(saved.macKey) : null;
        const privateKey = saved ? fromBase64Url(saved.privateKey) : null;
        const publicKey = saved ? fromBase64Url(saved.publicKey) : null;
        if (!saved || !macKey || !privateKey || !publicKey) throw new Error('Pair this phone with your Mac.');
        next = { kind: 'token', route: saved.route, macKey, keys: { privateKey, publicKey }, psk: null };
        authorization = `Bearer ${saved.client}`;
      }
      const minted = await fetch(`${RELAY}/v1/tunnels/${next.route}/client-ticket`, { method: 'POST', headers: { Authorization: authorization }, exactTimeout: PATIENCE });
      if (minted.status === 401 || minted.status === 404) {
        if (next.kind === 'token') forget(store, storage);
        throw new Error(next.kind === 'token' ? 'This phone is no longer paired with your Mac.' : 'This code no longer works.');
      }
      if (!minted.ok) throw new Error(minted.status === 429 ? 'Coconuts is busy and tries again soon.' : `Coconuts could not connect (error ${minted.status}). It tries again soon.`);
      const { ticket } = (await minted.json()) as { ticket: string };
      tickets.clear();
      tickets.set(key, { ticket, plan: next });
      return key;
    } catch (error) {
      // The next answer of `sync` carries the reason to the screens, which show it over the chats that the phone kept.
      settle(failed(error));
      return '';
    }
  },

  // The socket of a round. It opens synchronously, with the ticket that `prepare` kept, and queues what comes.
  socket: ([key]) => {
    if (LOCAL) return { key, status: 'open', n: 0 };
    const entry = tickets.get(key);
    tickets.delete(key);
    if (!entry) throw new Error('Connect again.');
    if (conn) end(conn, 'A new connection replaced this one.');
    const c: Conn = { key, socket: null, open: false, ended: '', queue: [], waiters: [], n: 0 };
    conn = c;
    plan = entry.plan;
    tunnel = null;
    tunnelKey = '';
    // A socket that hears nothing for 90 seconds ends (`exactIdleTimeout`): one that never opened, or one that died
    // with no close event while the phone slept or lost its network, gave no task a reason to connect again.
    return fetch(`${RELAY_SOCKET}/v1/tunnels/${entry.plan.route}/client?ticket=${entry.ticket}`, {
      exactIdleTimeout: 2 * LONG_POLL,
      exactStream(event: StreamEvent, socket?: StreamSocket): Sock {
        if (socket) c.socket = socket;
        if (event.type === 'open') {
          c.open = true;
        } else if (event.type === 'message') {
          if (typeof event.data === 'string') {
            // The relay's own words: an error before it closes the socket, or a pong.
            try {
              const said = JSON.parse(event.data) as { type?: string; code?: string };
              if (said.type === 'error') end(c, RELAY_ERRORS[said.code ?? ''] ?? 'The connection to your Mac ended.');
            } catch {
              // A pong.
            }
          } else {
            const bytes = new Uint8Array(event.data);
            const waiter = c.waiters.shift();
            if (waiter) waiter.resolve(bytes);
            else c.queue.push(bytes);
          }
        } else if (event.type === 'close' || event.type === 'error') {
          end(c, c.open ? LOST : REFUSED);
          // No read waits on a socket that never opened, so the screens learn why from here.
          if (!c.open && conn === c) settle(REFUSED);
        }
        c.n += 1;
        return { key, status: c.ended !== '' ? 'closed' : c.open ? 'open' : 'connecting', n: c.n };
      },
    });
  },

  // Asked for each event of the socket, so an answer that waits for the socket goes on (see the top of the module).
  deliver: ([n]) => n,

  // The handshake of a round, then its work: a pairing pairs and keeps the keys; a session with the Mac reads its state.
  sync: async ([key, open], store, storage) => {
    if (!LOCAL) await within(openKept(store, storage), undefined);
    const paired = LOCAL ? pairing : loadPairing(store);
    if (!open || (!LOCAL && (!conn || conn.key !== key || !plan))) return status(key);
    try {
      const currentPlan = plan;
      if (LOCAL) {
        tunnel = localConnection;
      } else if (conn && currentPlan && (!tunnel || !('session' in tunnel) || tunnelKey !== key || tunnel.session.broken)) {
        tunnel = null;
        const c = conn;
        const made = await connect(linkOf(c), currentPlan.keys, currentPlan.macKey, currentPlan.psk);
        // A socket of a newer round took the place of this one meanwhile.
        if (conn !== c) throw new Error('A new connection replaced this one.');
        tunnel = made;
        tunnelKey = key;
      }
      // The tunnel of this round, also when a newer round replaces the module's meanwhile.
      const mac = tunnel;
      if (!mac) return status(key);
      if (!LOCAL && currentPlan?.kind === 'pair' && 'session' in mac) {
        if (!setup) throw new Error('This code no longer works.');
        const reply = await mac.request('POST', '/v1/pair', { Accept: 'application/json', 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
          utf8(JSON.stringify({ code: setup.code, device_name: 'Coconuts on Exact' })));
        if (reply.status !== 200) throw new Error(reply.status === 401 ? 'This code no longer works.' : failureOf(reply));
        const made = JSON.parse(text(reply.body)) as { token: string; device_id: string };
        const kept: Pairing = {
          route: currentPlan.route, macKey: toBase64Url(currentPlan.macKey), macName: setup.name, deviceId: made.device_id, token: made.token,
          client: clientToken(mac.session.handshakeHash), privateKey: toBase64Url(currentPlan.keys.privateKey), publicKey: toBase64Url(currentPlan.keys.publicKey),
        };
        store.set(SAVED, JSON.stringify(kept));
        pairing = kept;
        setup = null;
        box = null;
        pairKeys = null;
        pairs += 1;
        lastError = '';
        return status();
      }
      // The first read of the Mac is its whole state. Each read after it asks for what changed after the cursor of the
      // last one (`updates`) and merges it, also on a new socket. In a round it waits up to 20 seconds on the Mac for a
      // change, so the next read starts as soon as it ends; the first read of a round waits for nothing, so a round
      // that follows a failure clears it at once.
      const decoded = async (reply: Reply): Promise<unknown> => {
        if (reply.status === 401) {
          forget(store, storage);
          throw new Error('This phone is no longer paired with your Mac.');
        }
        if (reply.status !== 200) throw new Error(failureOf(reply));
        return jsonOf(reply);
      };
      const read = { 'Accept-Encoding': 'gzip', 'X-Coconut-State': 'recent', 'X-Coconut-Work': 'recent', 'X-Coconut-Updates': '4' };
      const base = latest;
      const started = pairing;
      let next: Snapshot | null;
      let page: Page | null = null;
      if (!base) {
        next = (await decoded(await mac.request('GET', '/v1/state', headers('GET', read)))) as Snapshot;
      } else {
        const wait = polled === key ? 20 : 0;
        // The open chat: the Mac holds the notification of a message that it shows (team_phone_push.py).
        const view = viewing ? `&viewing=${encodeURIComponent(viewing)}` : '';
        page = (await decoded(await mac.request('GET', `/v1/updates?after=${base.cursor}&wait=${wait}${view}${drafting ? '&drafts=1' : ''}`, headers('GET', read), undefined, LONG_POLL))) as Page;
        // A page that does not follow the state drops it, and the next read takes the whole state again.
        next = latest === base ? applying(page, base) : null;
      }
      // A `forget` during the read made the answer one of another pairing: it is dropped.
      if (pairing !== started) return status(key);
      latest = next;
      if (page) liveDrafts = drafting ? page.drafts ?? [] : [];
      if (!base && next) takeSpaceName(next);
      polled = key;
      if (next && page?.documents_changed) pagesChanged += 1;
      const spacesChanged = !spacesRead || !page || !!page.reset || !!page.team_changed || (page.team_messages_changed ?? []).length > 0
        || (page.team_directs_changed ?? []).length > 0 || (page.team_bot_directs_changed ?? []).length > 0
        || (page.team_typing_changed ?? []).length > 0;
      // The models of the Mac come with the first state, again when they changed, and at most once a minute. The read
      // runs with the read of the spaces: neither one needs the other.
      const at = next ? parse(next.server_time) : settingsAt;
      const settingsRead = next && (!settingsGot || page?.settings_changed || page?.reset || at - settingsAt >= MINUTE) ? readSettings(mac, at) : undefined;
      if (next && spacesChanged) await readSpaces(mac).catch(() => undefined);
      if (next && (!page || page.reset || page.cursor !== page.after || spacesChanged)) {
        liveState = fromSnapshot(next);
        cached = false;
        unsaved = true;
        version += 1;
      }
      // The phone keeps the state at most every 10 seconds of the Mac's clock while changes stream, and what is left once
      // a read brings no change.
      if (!LOCAL && next && paired && unsaved && (at - cachedAt >= CACHE_EVERY || (page !== null && page.cursor === page.after))) {
        unsaved = false;
        cachedAt = at;
        await saveCache(storage, paired.route, { ...next, titles: Object.fromEntries(openedTitle), spaces: liveSpaces, device: paired.deviceId });
      }
      await settingsRead;
      settle('');
      return status(key);
    } catch (error) {
      // A socket that ended after its round read the Mac is no fault: iOS ends it while the app is in the background,
      // and the network or the relay can end it at any time. The next round connects at once (`retryingNow`), and the
      // screens keep what they show with no banner. A pairing that the Mac revoked still says so.
      const c = conn;
      // A round that a newer one replaced (`wake`) says nothing: the newer round tells.
      if (c !== null && c.key !== key) return status(key);
      settle(failed(error), polled === key && c !== null && c.key === key && c.ended !== '' && c.ended !== RELAY_ERRORS.revoked);
      return status(key);
    }
  },

  loadHome: ([live, _version, chosenMain, groupsOff, variant, zero]): Home => {
    useLive = live;
    launchAt = zero;
    const s = ensure();
    const at = zeroOf(s, zero);
    // A state from the cache says so until the Mac answers. A quiet error shows nothing while the next round connects.
    const banner = !live ? '' : lastError !== '' && !quiet ? lastError : liveState && !cached ? '' : `Connecting to ${pairing?.macName ?? 'your Mac'}…`;
    // The agents of the person, the main agent first: the pencil of Chats starts a chat with one of them.
    // The person can choose another main agent on this phone (You); else it is the one that the Mac marks.
    const mainId = s.agents.some((p) => p.id === chosenMain) ? chosenMain : s.mainId;
    const coconut = (p: Agent): number => Number(s.chats.get(p.id)?.coconut === true);
    const agents = ordered(s).sort((a, b) => coconut(b) - coconut(a) || Number(b.id === mainId) - Number(a.id === mainId));
    // The space agents, each by its original chat (also before its first message): in the pencil's menu a tap
    // starts a new chat with it. A space has no chat of people.
    const spaceAgents = Array.from(s.chats.values()).filter((c) => c.kind === 'direct' && !isAgentThread(c) && !c.group)
      .map((c): Agent => ({ id: c.id, name: c.agentName }));
    const main = agents.find((p) => p.id === mainId);
    return {
      agents,
      // Without the Coconut agent, `main` is empty.
      main: main ?? none,
      spaceAgents,
      // The bar of the one bar writes to the first space agent: the files that one message to it takes.
      spaceFiles: spaceAgents.length > 0 ? fileLimit(spaceAgents[0].id, 'direct', live) : 0,
      spaceName: live ? macSpace : s.spaceName,
      // The members that the person can put into a group chat, and whether the Mac has group chats at all.
      // A space that turned group chats off has none: no New chat, and no group chat in the lists.
      groups: !groupsOff && (live ? liveSpaces.some((t) => t.people !== undefined) : true),
      groupPeople: (live ? liveSpaces.find((t) => t.people !== undefined)?.people ?? [] : fixtureSpace.people.map((name) => ({ member: name.toLowerCase(), name }))).map((p) => ({ id: p.member, name: p.name })),
      mac: live ? pairing?.macName ?? 'your Mac' : '',
      // A space has no main agent to choose (`main_agent` of `has` is false): only the fixture shows the choice.
      mainAgent: !live,
      connected: live && liveState !== undefined && lastError === '',
      // The Coconut chat is always the first row; then the newest (the owner, 2026-11-30: Chats).
      // A direct chat shows once it holds a message.
      chats: Array.from(s.chats.values()).filter((c) => !(!live && variant === FIXTURE_CASES.empty) && !c.archived && !(groupsOff && c.group !== undefined) && (c.kind !== 'direct' || c.messages.length > 0 || c.group !== undefined)).map((c) => rowOf(s, c, at))
        .sort((a, b) => Number(b.id === s.mainId) - Number(a.id === s.mainId)
          || b.at - a.at || (a.id < b.id ? -1 : 1)),
      // A chat that an earlier version of the app closed by itself (`selfClosed`) is no chat that the person deleted:
      // search finds it, and a new message brings it back.
      deleted: Array.from(s.chats.values()).filter((c) => c.archived && c.selfClosed !== true).map((c) => rowOf(s, c, at)).sort((a, b) => b.at - a.at),
      live,
      banner,
    };
  },

  // The messages that have the words of the bar (findMessages).
  findMessages: ([query, words, live, _version, zero]): Promise<Found> => {
    useLive = live;
    launchAt = zero;
    const s = ensure();
    return findMessages(s, zeroOf(s, zero), query, words);
  },

  // Every page of the Library for All pages (LibraryView), in the order of the Library: pinned first, then the newest.
  // `GET /v1/documents` is older than the pages, so a Mac that cannot open a page still lists it.
  // Before the Mac's connection is ready, it waits for it as a write does.
  loadPages: async ([live, opens, pairs, variant, zero]): Promise<PageList> => {
    useLive = live;
    const s = ensure();
    if (!live) return { pages: (variant === FIXTURE_CASES.empty ? [] : fixturePages).map((d) => foundPage(s, d, parse(d.updated_at) + zero - parse(fx.server_time))), error: '', loaded: true, pairs };
    for (let waited = 0; opens !== pageListOpens && !connected(); waited += CONNECT_LOOK) {
      if (waited >= CONNECT_WAIT) return { pages: [], error: lastError || 'Your Mac is not connected.', loaded: true, pairs };
      await new Promise<void>((resolve) => setTimeout(resolve, CONNECT_LOOK));
    }
    const error = await pageListFor(opens);
    return { pages: error ? [] : pageList.map((d) => foundPage(s, d, parse(d.updated_at))), error, loaded: true, pairs };
  },

  // The AI spend of the space for a range (day, week or month), by the clock of the person (`offset`, the minutes east
  // of UTC). It reads again with each `round`: Finance shows, or the person chose another range. The fixture answers
  // from `fixtureSpend`. A Mac without the route shows no section; an answer that fails says why.
  loadSpend: async ([live, range, _round, offset, variant]): Promise<Spend> => {
    useLive = live;
    if (!live) return spendView(variant === FIXTURE_CASES.empty ? noSpend(fixtureSpend(range)) : fixtureSpend(range), ensure(), fixtureSpace.room);
    if (spendOff) return { ...spendNone, state: 'off', range };
    try {
      let room = liveSpaces[0]?.space ?? spaceRows.find((r) => r.state === 'active')?.room ?? '';
      if (room === '') room = ((await write('GET', '/v1/team/rooms', new Uint8Array())) as { rooms?: { room: string; state: string }[] }).rooms?.find((r) => r.state === 'active')?.room ?? '';
      if (room === '') return { ...spendNone, state: 'off', range };
      const answer = (await write('GET', `/v1/team/rooms/${encodeURIComponent(room)}/spend?range=${encodeURIComponent(range)}&tz=${Math.round(offset)}`, new Uint8Array())) as LvSpend;
      return Array.isArray(answer.buckets) && answer.total ? spendView(answer, ensure(), room) : { ...spendNone, state: 'error', range, error: 'Your Mac gave an answer that this app cannot read.' };
    } catch (error) {
      // A Mac from before this route does not know it: 404 with no room named, or its refusal of a route that it does
      // not know (503 with the code `team_only`). A space that turned the AI spend off answers 404 too.
      if (oldMac(error)) {
        spendOff = true;
        return { ...spendNone, state: 'off', range };
      }
      return { ...spendNone, state: 'error', range, error: error instanceof Error && error.message !== '' ? error.message : 'Your Mac is not connected.' };
    }
  },

  // A message of the open page's web view (`message=` of its iframe): what it asks, or nothing.
  readPageAsk: ([data, pageId]): PageAsk => pageAskOf(data, pageId),

  // What a link of the app on a page asks, once the Undo of its line passed (`appLink`): words for an agent, with the
  // page as context. An agent of this Mac gets the words in its
  // chat through Ask Coconut's path, with the line that names the page. A space agent gets them in its direct
  // chat with the person, with the page (`about_document_id`) when it wrote that page.
  actOnPage: async ([url, pageId], store, storage, native): Promise<{ ok: boolean; error: string }> => {
    const ask = appLink(url, pageId);
    const s = ensure();
    const found = APP_LINK.exec(url) as RegExpExecArray;
    const query = new URLSearchParams(found[3] ?? '');
    try {
      if (ask.type === 'ask') {
        const page = pageOf(pageId);
        const target = decodeURIComponent(found[2] ?? '');
        const agent = (target ? agentOf(s, target) : page ? writerOf(s, page) : null) as { id: string; name: string; space: string };
        const words = (query.get('text') ?? '').trim();
        if (agent.space) {
          const direct = directWith(s, agent);
          if (!useLive) {
            // The fixture's space agent gets the words in its one-to-one chat, as a send there.
            const chat = s.chats.get(direct);
            if (chat) {
              const at = newest(chat) + SECOND - (s.zero === null ? 0 : launchAt - s.zero);
              if ((await sources.queueMessage([direct, words, [], [], at, ''], store, storage, native)).id !== '') await sources.sendMessage([direct], store, storage, native);
            }
            return { ok: true, error: '' };
          }
          const about = page && page.bot_id === agent.id ? { about_document_id: page.id } : {};
          await write('POST', `/v1/team/rooms/${encodeURIComponent(agent.space)}/directs/${encodeURIComponent(agent.id)}/messages`, { text: words, ...about });
          // The send names no thread, so the Mac's answer names none: a read of the spaces brings the message into the
          // chat of the thread that the Mac chose (a page's message goes to the thread of that page).
          await readSpaces(tunnel as Connection).catch(() => undefined);
          if (latest) liveState = fromSnapshot(latest);
          version += 1;
          return { ok: true, error: '' };
        }
        // The words go to the agent's chat, with one line for the agent about the page (`aboutLine`), after
        // its newest row, in the times of the launch.
        const writer = page ? writerOf(s, page) : null;
        const said = page ? `${words}\n\n${aboutLine(page.title, page.key ?? '', writer?.name ?? '')}` : words;
        const main = s.chats.get(agent.id);
        const last = main ? newest(main) : Number.NaN;
        const at = (Number.isFinite(last) ? last : 0) + SECOND - (s.zero === null ? 0 : launchAt - s.zero);
        const sent = !!main && (await sources.queueMessage([agent.id, said, [], [], at, ''], store, storage, native)).id !== ''
          && (await sources.sendMessage([agent.id], store, storage, native)).ok;
        return sent ? { ok: true, error: '' } : { ok: false, error: `Not sent to ${agent.name}. Open the chat to try again.` };
      }
      return { ok: false, error: NOT_KNOWN };
    } catch (error) {
      return { ok: false, error: (error as Error).message || 'Your Mac did not take it.' };
    }
  },

  // The HTML documents of the open chat, each written once as its inline copy (`inlineHtml`), so the row of its message
  // has a file to draw. It answers the count of the copies written so far, which loadChat reads again on. A copy that
  // does not write leaves its row the card that opens the document full screen.
  drawHtml: async ([id, live, _version], _store, storage): Promise<number> => {
    useLive = live;
    for (const m of ensure().chats.get(id)?.messages ?? []) {
      const html = m.kind === 'html' ? directFiles.get(m.id)?.html : undefined;
      if (html === undefined || htmlDrawn.get(m.id)?.html === html) continue;
      const path = `${FILES}/${pairs}-${m.id.replace(/[^A-Za-z0-9-]/g, '')}-${htmlMark(html)}-hi.html`;
      try {
        if (!(await storage.fs.stat(path).then(() => true, () => false))) {
          await makeFolder(storage, UPLOADS);
          await makeFolder(storage, FILES);
          await storage.fs.atomicWriteFile(path, new TextEncoder().encode(inlineHtml(html)));
        }
        htmlDrawn.set(m.id, { path, html });
        htmlCount += 1;
      } catch {
        // The row stays a card.
      }
    }
    return htmlCount;
  },

  // A file of a chat with a space agent, full screen: the phone reads it from the Mac once, keeps it with the extension
  // of its name, so the web view knows its type. A PDF or a picture shows as itself, and an HTML file (or an agent's
  // message that is an HTML document) drawn, with the policy of `safeHtml`, so it loads nothing from the web (but see
  // safeHtml: it can still move its own frame). Every other file shows as its text.
  openFile: async ([id, live], _store, storage): Promise<PageFile> => {
    useLive = live;
    const file = directFiles.get(id);
    // A document that an agent wrote as a message is on the phone already, also in the fixture.
    if (!file || (!live && file.html === undefined)) return pageFailed(id, file?.name ?? '', 'This file is not on this phone.');
    // The name starts with the count of pairings, so a copy of an earlier pairing is never read. A file that the phone
    // keeps opens with no connection; only a file that it does not keep needs the Mac.
    const ext = /\.[A-Za-z0-9]{1,8}$/.exec(file.name)?.[0].toLowerCase() ?? '';
    // A video or a sound keeps its own ending, so the file viewer plays it and does not show its bytes as text.
    const html = file.html !== undefined || HTML_NAME.test(file.name);
    // `-h` names the drawn copy, so a copy that an older build kept as text is never read as HTML.
    // A document that an agent wrote as a message is named by its words too, so an edited message never opens an old copy.
    const path = `${FILES}/${pairs}-${id.replace(/[^A-Za-z0-9-]/g, '')}${file.html !== undefined ? `-${htmlMark(file.html)}` : ''}${html ? '-h.html' : /^\.(pdf|png|jpe?g|gif|heic|webp|mp4|mov|m4v|mp3|m4a|wav|aac)$/.test(ext) ? ext : '.txt'}`;
    try {
      if (!(await storage.fs.stat(path).then(() => true, () => false))) {
        let body: Uint8Array;
        if (file.html !== undefined) body = new TextEncoder().encode(safeHtml(file.html));
        else {
          if (!connected()) return pageFailed(id, file.name, lastError || 'Your Mac is not connected.');
          const reply = await (tunnel as Connection).request('GET', file.path, headers('GET'));
          if (reply.status !== 200) return pageFailed(id, file.name, failureOf(reply));
          body = html ? new TextEncoder().encode(safeHtml(new TextDecoder().decode(reply.body))) : reply.body;
        }
        await makeFolder(storage, UPLOADS);
        await makeFolder(storage, FILES);
        await storage.fs.atomicWriteFile(path, body);
      }
      return { id, key: '', title: file.name, path, error: '', old: false, gone: false };
    } catch (error) {
      return pageFailed(id, file.name, (error as Error).message || 'The file did not open.');
    }
  },

  // A page as one HTML file (DocumentPage): the fixture's from the app's assets, the Mac's from GET /v1/documents/<id>/page
  // into the phone's scratch folder, once for each version. A Mac without that route is older than this app.
  openPage: async ([id, live, _round, changed, variant], _store, storage): Promise<PageFile> => {
    useLive = live;
    if (!live) {
      if (variant === FIXTURE_CASES.pageUnloaded) return pageFailed(id, '', 'Your Mac is not connected.');
      const page = fixturePages.find((d) => d.id === id);
      return page ? { id, key: '', title: page.title, path: `assets/fixture/pages/${id}.html`, error: '', old: false, gone: false } : pageFailed(id, '', 'This page is not in the fixture.');
    }
    const owner = loadPairing(_store);
    if (!owner) return pageFailed(id, '', 'Pair this phone to open the page.');
    const page = await openPairedPage(storage, owner, id, changed);
    return pairing === owner ? page : pageFailed(id, '', 'The pairing changed.');
  },

  // The actions of a page (LibraryDocumentView's menu): Pin and Unpin (PATCH /v1/documents/<id> with `pinned`, a key in
  // `pins` of the member's layout file). The fixture also deletes a page and shares it with its space; a page of a space
  // offers neither (`fromSpace`, no `shares`). Each change shows at once in every list of pages; a refusal puts the page
  // back and says why, in the Mac's words, on the page.
  changePage: ([op, id, space, on]) => {
    const edit = op === 'pin' ? (d: LvDocument): LvDocument | null => ({ ...d, pinned: on })
      : op === 'public' ? (d: LvDocument): LvDocument | null => ({ ...d, public: on, public_url: on ? `https://acme.workcoconut.com/${d.key ?? d.id}` : null })
      : op === 'delete' ? (): LvDocument | null => null
      : op === 'share' ? (d: LvDocument): LvDocument | null => {
        const name = spacesNow().find((r) => r.room === space)?.name ?? space;
        const others = (d.teams ?? []).filter((t) => t.room !== space);
        return { ...d, teams: on ? [...others, { room: space, name }] : others };
      }
      : null;
    if (!edit) return refused('');
    if (!useLive) {
      fixturePages = fixturePages.flatMap((d) => (d.id !== id ? [d] : [edit(d)].filter((x): x is LvDocument => x !== null)));
      return done;
    }
    if (op !== 'pin' && op !== 'public') return refused('');
    // Each request owns its edit, in the order of the taps: a refusal takes back only its own.
    pageEditCount += 1;
    const key = `page-${pageEditCount}`;
    const entry = { id, edit, read: Infinity };
    pageEdits.set(key, entry);
    withEdits();
    return later('page', async () => {
      try {
        await write('PATCH', `/v1/documents/${encodeURIComponent(id)}`, op === 'pin' ? { pinned: on } : { public: on });
        // The next read of the list that starts now has the change, and takes the edit off.
        entry.read = listReads;
        pageListOpens = -1;
        return '';
      } catch (error) {
        pageEdits.delete(key);
        withEdits();
        return (error as Error).message || 'Your Mac did not change the page.';
      }
    });
  },

  // The words of a page for the system share sheet (GET /v1/documents/<id>).
  // The fixture shares the title and the summary.
  pageWords: async ([id]): Promise<{ id: string; title: string; text: string; error: string }> => {
    if (!useLive) {
      const page = fixturePages.find((d) => d.id === id);
      if (!page) return { id, title: '', text: '', error: 'This page is not in the fixture.' };
      return { id, title: page.title, text: [page.title, page.summary ?? ''].filter((t) => t !== '').join('\n\n'), error: '' };
    }
    try {
      const reply = await (tunnel as Connection).request('GET', `/v1/documents/${encodeURIComponent(id)}`, headers('GET', { 'Accept-Encoding': 'gzip' }));
      if (reply.status !== 200) return { id, title: '', text: '', error: failureOf(reply) };
      const pageJson = (await jsonOf(reply)) as { title?: string; content?: string };
      return { id, title: pageJson.title ?? '', text: pageJson.content ?? '', error: '' };
    } catch (error) {
      return { id, title: '', text: '', error: (error as Error).message || 'The page did not load.' };
    }
  },

  // A reaction on a message, or its removal. A chat with a space agent sends it (reactInDirect); a chat of the fixture's
  // agents keeps it in memory. A space has no chat of an agent of this Mac (`bots` of GET /v1/state is empty).
  reactMessage: ([chatId, id, emoji, on]) => {
    const chat = ensure().chats.get(chatId);
    const m = chat?.messages.find((x) => x.id === id);
    if (chat && m && chat.kind !== 'agent') return reactInDirect(chat, m, emoji, on);
    if (!REACTIONS.includes(emoji) || useLive) return done;
    const x = ensure().chats.get(chatId)?.messages.find((y) => y.id === id);
    if (x && x.reactions.includes(emoji) !== on) x.reactions = on ? [...x.reactions, emoji] : x.reactions.filter((e) => e !== emoji);
    return done;
  },

  loadChat: ([zero, id, live, _version, offset, opened, _media, drafts, _drawn]): Chat => {
    useLive = live;
    launchAt = zero;
    const s = ensure();
    const chat = s.chats.get(id);
    if (!chat) return emptyChat;
    markOf(chat, opened);
    const at = zeroOf(s, zero);
    const agent = chat.kind === 'agent';
    // The day of a time in the zone of the person: a row of a new day shows the day above it (DaySeparatorRow).
    const dayOf = (ms: number): number => Math.floor((ms + offset * MINUTE) / DAY);
    const mark = newLines.get(chat.id) ?? '';
    // The messages that a task holds for its next turn, and the ones of them that the person can still edit or delete.
    const held = new Set(chat.queue.map((h) => h.id));
    const editable = new Set(chat.queue.filter(changes).map((h) => h.id));
    const lines: Message[] = [];
    // The message of the Mac that each line shows (`entry`; in the fixture the row itself): the cost of a turn names it.
    const entries: string[] = [];
    let missing = 0;
    let lastDay = Number.NaN;
    let read = false;
    let previous: Msg | null = null;
    const rows = new Set(chat.messages.map((m) => m.id));
    for (const m of chat.messages) {
      // Settings turns the words that an agent still writes off: the chat shows whole messages only.
      if (m.streaming && !drafts) continue;
      const time = at + m.at;
      const day = dayOf(time);
      const photos = m.photos.map(photoOf);
      const quotePhotos = m.quotePhoto ? [photoOf(m.quotePhoto)] : [];
      // A message of photos alone has only its row of photos.
      const quoteRow = !m.quoteRow ? '' : rows.has(m.quoteRow) ? m.quoteRow : rows.has(`${m.quoteRow}-p`) ? `${m.quoteRow}-p` : '';
      missing += [...photos, ...quotePhotos].filter((p) => p.state === 'loading').length;
      // Photos that one agent sent one after another on one day are one row (TranscriptEntry.grouped).
      const last = lines[lines.length - 1];
      if (m.kind === 'photos' && previous?.kind === 'photos' && previous.from === m.from && last && dayOf(last.at) === day && time - (at + previous.at) < 15 * MINUTE) {
        lines[lines.length - 1] = { ...last, photos: [...last.photos, ...photos] };
        entries[entries.length - 1] = m.entry ?? m.id;
      } else {
        // As Messages: a time in the middle above a row of a new day or after a quiet hour, and rows of one side
        // close together until the other side speaks, a notice comes, or a time shows.
        const stamped = day !== lastDay || !previous || time - (at + previous.at) > HOUR;
        const plain = (k: string): boolean => k === 'text' || k === 'photos' || k === 'activity';
        const follows = !stamped && !!last && last.mine === m.mine && plain(last.kind) && plain(m.kind);
        lines.push({
          // An `html` row names the file of its inline copy once the phone wrote it (drawHtml).
          id: m.id, kind: m.kind, mine: m.mine, author: m.author, at: time, title: m.title, body: m.body, detail: m.kind === 'html' ? htmlDrawn.get(m.id)?.path ?? '' : m.detail,
          failed: m.failed, startsDay: day !== lastDay, stamped, follows, tail: true, newLine: read && !m.mine,
          sender: m.sender, quote: m.quote, quoteAuthor: m.quoteAuthor, photos, quoteRow, quotePhotos,
          aboutKey: m.aboutKey ?? '', streaming: m.streaming === true,
          // A row of photos of a chat with a space agent takes a reply: a long press quotes it.
          quotable: m.kind === 'photos' && chat.kind === 'direct' && !m.id.startsWith('out-') && (!useLive || !!m.entry),
          receipt: '', held: editable.has(m.id), reactions: m.reactions, chosen: m.chosen ?? m.reactions,
          // A saved text, whole (not still streaming): in a chat with a space agent one that the Mac has (`entry`), or one of
          // the fixture.
          react: m.kind === 'text' && !m.failed && !m.streaming && !m.fixed && !m.id.startsWith('out-') && (agent ? !editable.has(m.id) : !useLive || !!m.entry),
          paras: m.kind === 'text' ? parasOf(m.body) : [],
          bubbles: m.kind !== 'text' ? [] : m.mine ? [{ key: '0', paras: parasOf(m.body) }] : bubblesOf(parasOf(m.body)),
          cost: '',
        });
        entries.push(m.entry ?? m.id);
        // The person's own rows never take the line, and the person's words read the chat: no later row takes it.
        if (!m.mine || m.reads) read = false;
      }
      // The New line goes above the first row of an agent after the message that the person read last
      // (UnreadMark.firstNewRow).
      if (m.id === mark) read = true;
      lastDay = day;
      previous = m;
    }
    // A row that the next row follows has no small corner: only the last bubble of a group has it.
    for (let i = 0; i + 1 < lines.length; i++) if (lines[i + 1].follows) lines[i] = { ...lines[i], tail: false };
    // Under the newest message of the person, as Messages: Sending… while it goes, Not Delivered when it failed, else
    // Delivered (a chat with a space agent, or the fixture); in an agent's chat the rule below says Read or Delivered.
    const newestMine = lines.map((l) => l.mine && (l.kind === 'text' || l.kind === 'photos')).lastIndexOf(true);
    if (newestMine >= 0) {
      const sends = outgoing.get(chat.id) ?? [];
      const send = sends.find((o) => o.rows.some((r) => r.id === lines[newestMine].id));
      const state = send?.failed ? 'Not Delivered' : send && !send.went ? 'Sending…' : !agent || !useLive ? 'Delivered' : '';
      lines[newestMine] = { ...lines[newestMine], receipt: state };
    }
    // Under the last message of the person that a task held, as Messages: Read once an agent row came after it, else
    // Delivered. A Stop cancels the task that held it, and the Mac's notice of the Stop is an agent row, but no turn
    // took the message: it stays Delivered.
    const lastMine = lines.map((l) => l.mine && l.kind === 'text').lastIndexOf(true);
    const holder = lastMine >= 0 ? everHeld.get(lines[lastMine].id) : undefined;
    if (holder !== undefined && lines[lastMine].receipt === '') {
      const stopped = !taken.has(lines[lastMine].id) && ['cancelled', 'failed'].includes((latest?.tasks ?? []).find((t) => t.id === holder)?.status ?? '');
      const answered = !stopped && lines.slice(lastMine + 1).some((l) => !l.mine);
      lines[lastMine] = { ...lines[lastMine], receipt: answered ? 'Read' : 'Delivered' };
    }
    // The cost of each turn goes under the reply that ended it: the last row of that message.
    const usage = useLive ? directOf(chat.id)?.usage : fixtureUsageOf(chat.id);
    const costs: Cost[] = [];
    for (const t of usage?.turns ?? []) {
      const i = t.message === null ? -1 : entries.lastIndexOf(t.message);
      if (i < 0 || lines[i].mine || costCaption(t) === '') continue;
      lines[i] = { ...lines[i], cost: costCaption(t) };
      costs.push(costOf(lines[i].id, t));
    }
    // The working line is the last row of a chat whose agent works.
    if (chat.run) lines.push({ ...rowDefaults, id: 'working', kind: 'status' });
    const turn: Turn = chat.run
      ? {
        running: true, startedAt: at + (chat.run.turnAt ?? chat.run.startedAt), stepAt: at + chat.run.startedAt, phase: chat.run.phase,
        writing: chat.run.phase === PHASES.writing, detail: chat.run.detail, model: modelOfChat(),
      }
      : idle;
    return {
      id: chat.id, kind: chat.kind, title: chat.label, agent: chat.agentName,
      messages: lines, turn, toolbar: agent, live, missing, muted: chat.muted === true,
      canDelete: chat.kind === 'agent' && chat.id === chat.agentId && !chat.coconut,
      canRename: chat.kind === 'agent' && chat.renamable === true,
      // A group chat: who is in it, and whether the person made it and so changes its name and its members.
      group: chat.group !== undefined, canManage: chat.group?.mine === true,
      members: (chat.group?.members ?? []).filter((m) => !m.you).map((m) => m.member),
      membersLine: chat.group ? membersLine(chat.group, chat.groupAgent ?? '') : '',
      // The made name of its members, with and without the reader (the maker's name is in it only when the app knew it).
      namedByPeople: !!chat.group && [chat.group.members, chat.group.members.filter((m) => !m.you)].some((ms) => madeName('', ms.map((m) => m.name), chat.groupAgent ?? '') === chat.title),
      // The newest message that came from another side and is whole: when it changes in the open chat, the phone taps.
      heard: heardOf(chat.messages)?.id ?? '', heardAt: heardOf(chat.messages)?.at ?? 0,
      readTo: replyRead(chat),
      files: fileLimit(chat.id, chat.kind, live),
      // The total of the chat: dollars, or tokens when the Mac has no price for any of its turns.
      cost: !usage ? '' : usage.cost_known ? money(usage.cost_usd) : usage.tokens > 0 ? `${tokenCount(usage.tokens)} tokens` : '',
      // That the cost is an estimate is a line of its own at the foot of the sheet (`costEstimated`), not a part of this one.
      costLine: !usage ? '' : `${usage.turn_count} ${usage.turn_count === 1 ? 'reply' : 'replies'} · ${tokenCount(usage.tokens)} tokens`,
      costEstimated: !!usage && usage.cost_estimated,
      costs,
    };
  },

  // The photos of the open chat that the phone has yet to keep, one from the Mac in each answer, the newest first, as
  // the chat opens at its newest row. A copy that the phone kept on an earlier launch counts without a download. A file
  // that is no image the phone can read, or that the Mac does not send, shows that it did not load. The view asks again
  // while photos are missing and the Mac is connected.
  loadMedia: async ([id, live], _store, storage) => {
    useLive = live;
    const chat = ensure().chats.get(id);
    if (!chat || !useLive || !connected()) return { n: mediaCount, missing: 0 };
    await tidyPhotos(storage, chat);
    const wanted = filesOf(chat).filter((file) => !kept.has(file) && !unloadable.has(file));
    for (const file of wanted) {
      if (looked.has(file)) continue;
      looked.add(file);
      const tile = `${PHOTOS}/${file}-tile.jpg`;
      const full = `${PHOTOS}/${file}.jpg`;
      try {
        await storage.fs.stat(tile);
        await storage.fs.stat(full);
        kept.set(file, { tile, full });
      } catch {
        // Not kept yet.
      }
    }
    const next = wanted.find((file) => !kept.has(file));
    if (next) await fetchPhoto(storage, next);
    mediaCount += 1;
    return { n: mediaCount, missing: filesOf(chat).filter((file) => !kept.has(file) && !unloadable.has(file)).length };
  },

  // The pictures of a paste (`files` of its ClipboardEvent: `doc:` files, a copied picture as `image.png`), each copied
  // into PASTED as a picked photo, so the field shows it and Send fits it as it fits a photo of the library. Other
  // files stay out, and the names of the pictures that do not copy come back (`failed`). No draft, Send or row outlives
  // a launch, so no copy of an earlier launch is in use.
  pastePhotos: async ([paths, place], _store, storage): Promise<{ files: PickedFile[]; place: string; failed: string[] }> => {
    const files: PickedFile[] = [];
    const failed: string[] = [];
    await makeFolder(storage, UPLOADS).catch(() => undefined);
    if (!pasteSwept) for (const old of await storage.fs.readdir(PASTED).catch((): string[] => [])) await storage.fs.rm(`${PASTED}/${old}`).catch(() => undefined);
    pasteSwept = true;
    await makeFolder(storage, PASTED).catch(() => undefined);
    for (const from of paths.filter((p) => IMAGE_NAME.test(p))) {
      const name = from.split('/').pop() as string;
      const path = `${PASTED}/${crypto.randomUUID()}-${name}`;
      try {
        await storage.fs.copyFile(from, path);
        const ext = name.split('.').pop()?.toLowerCase();
        files.push({ path, name, type: `image/${ext === 'jpg' ? 'jpeg' : ext}`, size: (await storage.fs.stat(path)).size, width: null, height: null, duration: null });
      } catch {
        failed.push(name);
      }
    }
    return { files, place, failed };
  },

  // A tap on a photo that did not load: it counts as missing again, so the open chat asks the Mac for it once more.
  retryPhoto: ([key]) => {
    unloadable.delete(key.replace(/^file:/, ''));
    return { ok: true };
  },

  // Model and Effort in the + menu of a chat (ModelChoice): the models of the Mac by their names, without the provider,
  // and the efforts of the model that every chat runs with. Without a catalog of the Mac yet both are empty.
  modelOptions: ([live]) => {
    useLive = live;
    const catalog = catalogNow();
    if (!catalog) return { models: [], efforts: [] };
    const current = catalog.default;
    const entry = entryOf(catalog, current);
    const effort = current.reasoning_effort ?? entry?.default_reasoning_effort ?? '';
    return {
      models: catalog.models.map((m) => ({ value: keyOf(m), title: m.name, chosen: m.id === current.model && m.provider === current.provider })),
      efforts: (entry?.reasoning_efforts ?? []).map((e) => ({ value: e, title: effortName(e), chosen: e === effort })),
    };
  },

  // Opening a chat reads it: its unread count goes, and the notices of a space are seen. The New line keeps the read mark
  // that the chat opened with.
  // Delete of a chat, and its Undo or Restore. A chat with a space agent goes by the archive of its chat, on this Mac
  // only. The fixture also deletes a chat or an agent of its own, in memory; it keeps the Coconut agent.
  // The row leaves Recent (or Deleted chats) at once, and comes back with the reason when the Mac refuses.
  archiveChat: ([id, on]) => {
    const s = ensure();
    const chat = s.chats.get(id);
    const thread = !!chat && hasThreads(chat);
    if (!chat || (!thread && (chat.kind !== 'agent' || chat.coconut))) return refused('bar');
    const key = showNow((st) => {
      const c = st.chats.get(id);
      if (!c || c.archived === on) return false;
      c.archived = on;
      // An agent that goes leaves the pencil's menu until the next state of the Mac; one that comes back returns to it.
      if (c.id === c.agentId) st.agents = [...st.agents.filter((p) => p.id !== id), ...(on ? [] : [{ id, name: c.label }])];
      return true;
    });
    // A space has no chat of an agent of this Mac (`bots` of GET /v1/state is empty): only a thread goes to the Mac.
    if (!useLive || !thread) return done;
    return later('bar', async () => {
      const error = await archiveThread(chat, on);
      if (error === '') took(key);
      else putBack(key);
      return error;
    });
  },


  // Rename of an agent of the fixture or of a further chat of one ("..." of its chat): the new name shows at once
  // everywhere (`nameChat`). A space has no such chat, so `renameChat` sends nothing.
  nameChat: async ([id, name]): Promise<{ ok: boolean; error: string }> => {
    const s = ensure();
    const chat = s.chats.get(id);
    const to = name.trim().replace(/\s+/g, ' ');
    if (!chat || chat.kind !== 'agent' || chat.renamable !== true || to === '' || to === chat.label) return { ok: false, error: '' };
    relabel(s, chat, to);
    return { ok: true, error: '' };
  },
  renameChat: async (): Promise<{ ok: boolean; error: string }> => ({ ok: true, error: '' }),

  // New group chat: a chat of the person with the chosen members of the space (`members`, their member IDs), and with
  // the space agent of the chat `agentChat`, or with no agent (''). The Mac makes it (POST .../groups), and the answer
  // is the id of its chat, which the view opens.
  makeGroup: async ([name, agentChat, members]): Promise<{ id: string }> => {
    if (members.length === 0) return { id: '' };
    const s = ensure(), space = liveSpaces.find((t) => t.people !== undefined);
    // An empty name becomes the members line of the chat: the person's own name (`member_name` of the room; an older Mac
    // sends none, and then the person is left out), the chosen members, then the agent.
    const me = useLive ? space?.memberName ?? '' : fixtureSpace.me;
    // In the order of `members`, as the Mac keeps them after the maker: the top then knows the made name (namedByPeople).
    const chosen = members.flatMap((id) => (useLive ? (space?.people ?? []).find((p) => p.member === id)?.name : fixtureSpace.people.find((p) => p.toLowerCase() === id)) ?? []);
    const title = name.trim().replace(/\s+/g, ' ') || madeName(me, chosen, s.chats.get(agentChat)?.agentName ?? '');
    if (!useLive) {
      s.counter += 1;
      const id = `dm-g-${fixtureSpace.room}-new${s.counter}`;
      const agent = s.chats.get(agentChat);
      s.chats.set(id, {
        id, kind: 'direct', agentId: '', agentName: title, title, label: title, messages: [], run: null, unread: 0, readMark: '', queue: [], coconut: false,
        directAgent: id.slice(3), thread: '', groupAgent: agent?.agentName ?? '',
        group: { id: `new${s.counter}`, mine: true, agent: agent ? agentChat.slice(3) : '', createdAt: '', members: [{ member: 'you', name: fixtureSpace.me, you: true }, ...chosen.map((p) => ({ member: p.toLowerCase(), name: p }))] },
      });
      return { id };
    }
    if (!space) return { id: '' };
    try {
      const made = (await write('POST', `/v1/team/rooms/${encodeURIComponent(space.space)}/groups`, { name: title, members, ...(agentChat === '' ? {} : { agent: agentChat.slice(3) }) })) as { group?: LvGroup };
      wrote();
      await readSpaces(tunnel as Connection).catch(() => undefined);
      if (latest) liveState = fromSnapshot(latest);
      version += 1;
      return { id: made.group ? threadChatId(`g-${space.space}-${made.group.id}`, '') : '' };
    } catch (error) {
      lastError = failed(error);
      return { id: '' };
    }
  },

  // Members of a group chat that the person made: its name and the whole list of its other members after the change
  // (PATCH .../groups/<group>). A member that the list lacks no longer sees the chat.
  changeGroup: async ([chatId, name, members]): Promise<{ ok: boolean; error: string }> => {
    const title = name.trim().replace(/\s+/g, ' ');
    const chat = ensure().chats.get(chatId);
    if (!chat?.group?.mine || title === '' || members.length === 0) return { ok: false, error: '' };
    if (!useLive) {
      Object.assign(chat, { agentName: title, title, label: title });
      chat.group = { ...chat.group, members: [...chat.group.members.filter((m) => m.you), ...fixtureSpace.people.filter((p) => members.includes(p.toLowerCase())).map((p) => ({ member: p.toLowerCase(), name: p }))] };
      return { ok: true, error: '' };
    }
    const direct = directOf(chatId);
    if (!direct?.group) return { ok: false, error: '' };
    try {
      await write('PATCH', chatBase(direct), { name: title, members });
      wrote();
      await readSpaces(tunnel as Connection).catch(() => undefined);
      if (latest) liveState = fromSnapshot(latest);
      version += 1;
      return { ok: true, error: '' };
    } catch (error) {
      return { ok: false, error: failed(error) };
    }
  },

  // Leave of a group chat: the chat goes from the list of the person (POST .../groups/<group>/leave).
  leaveGroup: async ([chatId]): Promise<{ ok: boolean; error: string }> => {
    const s = ensure();
    if (!s.chats.get(chatId)?.group) return { ok: false, error: '' };
    if (!useLive) {
      s.chats.delete(chatId);
      return { ok: true, error: '' };
    }
    const direct = directOf(chatId);
    if (!direct?.group) return { ok: false, error: '' };
    try {
      await write('POST', `${chatBase(direct)}/leave`, {});
      wrote();
      await readSpaces(tunnel as Connection).catch(() => undefined);
      if (latest) liveState = fromSnapshot(latest);
      version += 1;
      return { ok: true, error: '' };
    } catch (error) {
      return { ok: false, error: failed(error) };
    }
  },

  // The unread mark of the chat goes at once from Home and Recent; one that the Mac did not take comes back.
  markRead: ([id, opened, upTo]) => {
    const s = ensure();
    const chat = s.chats.get(id);
    if (!chat) return done;
    markOf(chat, opened);
    // A photo that did not load gets another try.
    unloadable.clear();
    // The read position is the newest message that the person saw now: a message that comes while the write waits stays
    // unread, so the mark hides only while the chat holds no newer message.
    const direct = useLive ? directOf(id) : undefined;
    // An automatic read names the position that the chat showed (`upTo`); an opening reads up to the newest message.
    const newest = direct ? (upTo > 0 ? upTo : direct.messages.reduce((most, m) => Math.max(most, m.first), 0)) : 0;
    const newer = (): boolean => !!directOf(id)?.messages.some((m) => m.first > newest);
    // A space has only chats with its agents (`bots` of GET /v1/state is empty), so only such a chat reads on the Mac.
    if (useLive && !direct) return done;
    const key = showNow((st) => {
      const c = st.chats.get(id);
      if (!c || c.unread === 0 || (useLive && newer())) return false;
      c.unread = 0;
      return true;
    });
    if (!direct) return done;
    return later('', async () => {
      try {
        const read = newest > 0 ? (await write('POST', `${chatBase(direct)}/read`, { first: newest, ...threadOf(direct) })) as { unread?: number } : {};
        // The Mac counts what stays unread after the position, and the mark shows that count.
        const now = directOf(id);
        if (now) now.unread = read.unread ?? 0;
        if (read.unread) {
          putBack(key);
          return '';
        }
        took(key);
        return '';
      } catch (error) {
        putBack(key);
        return failed(error);
      }
    });
  },

  // A message of the bar starts a new chat with the agent, titled by the first line of its words (a Photo, or the name of
  // the file, when it has files only), and its agent starts a turn. `title` and `key` name the page that the person
  // looked at, as one line after the words (`aboutLine`).
  startChat: async ([agentId, said, at, files, photos, title, key], store, storage, native) => {
    const s = ensure();
    // Files with no words carry no page line: the Mac would take that line as the title of the chat.
    const words = title === '' || said === '' ? said : `${said}\n\n${aboutLine(title, key, '')}`;
    const heading = said.split('\n')[0].trim() || filesTitle(files);
    const agentMain = s.chats.get(agentId);
    if (agentMain && isAgentMain(agentMain)) return startThread(s, agentMain, words, at, store, storage, native, files, photos, heading);
    // Exactly the agent that the bar named at Send: one that is gone since then gets no words that were for another.
    // A space has no agent of this Mac (`bots` of GET /v1/state is empty): only the fixture starts such a chat.
    const agent = s.agents.find((p) => p.id === agentId);
    if (!agent || useLive) return { id: '' };
    s.counter += 1;
    const id = `chat-${s.counter}`;
    const state = s;
    if (state.chats.has(id)) return { id };
    const firstAt = localAt(state, at);
    const shown = heading.length > 48 ? `${heading.slice(0, 47).trimEnd()}…` : heading;
    state.chats.set(id, {
      id, kind: 'agent', agentId: agent.id, agentName: agent.name, title: `${agent.name} · ${shown}`, label: shown,
      messages: [...(words === '' ? [] : [message(`${id}-1`, 'text', true, firstAt, words)]), ...fileRows(`${id}-f`, firstAt, files)],
      run: { startedAt: firstAt, phase: PHASES.thinking, detail: '' }, unread: 0, readMark: '', queue: [], coconut: false, renamable: true,
    });
    return { id };
  },

  // A message of a chat shows at once, with the files that were attached, and `sendMessage` then sends it: the words, a
  // row of the photos, which show from the phone's copies, and a row for each other file (in the fixture their names close
  // the words as a line of code). A chat of the Mac keeps its rows in `outgoing` until the Mac's state has them.
  queueMessage: ([chatId, typed, files, photos, at, replyId]) => {
    const s = ensure();
    const chat = s.chats.get(chatId);
    if (!chat || (typed === '' && files.length === 0) || unsent.has(chatId)) return { id: '' };
    // A reply (a swipe on a message, or Reply in its menu) quotes the first line of the message, as the Mac's
    // `_reply_reference` does, and the Mac gets the message's ID (an agent's chat) or entry (a chat with a space agent).
    // An agent's chat takes only a text message as the target (service.py, _interaction_target).
    const target = replyId ? chat.messages.find((m) => m.id === replyId) : undefined;
    const to = target && (chat.kind !== 'agent' || target.kind === 'text') ? target : undefined;
    const words = typed;
    const reply = !to ? '' : chat.kind === 'agent' ? to.id : to.entry ?? '';
    const quoted = !to ? {} : {
      quote: to.body.split('\n')[0] || (to.kind === 'photos' ? 'Photo' : to.title), quoteAuthor: to.mine ? 'You' : to.author || (chat.kind === 'agent' ? chat.label : ''),
      quoteRow: to.id, ...(to.photos[0] ? { quotePhoto: to.photos[0] } : {}),
    };
    const pictures = files.filter((f) => f.type.toLowerCase().startsWith('image/') || IMAGE_NAME.test(f.name));
    const others = files.filter((f) => !pictures.includes(f));
    const photoRow = (id: string, time: number): Msg[] => (pictures.length === 0 ? [] : [message(id, 'photos', true, time, '', {
      photos: pictures.map((f) => ({ key: `url:${f.path}`, file: '', url: f.path, caption: '', width: f.width ?? 0, height: f.height ?? 0 })),
      from: 'user',
    })]);
    if (!useLive) {
      s.counter += 1;
      unsent.set(chatId, { words, files, photos, at, send: null, reply });
      // A message to an agent that works waits for its next turn, as a bubble with Delivered under it.
      if (chat.run && words !== '') {
        const id = `${chat.id}-q${s.counter}`;
        const task = chat.queue[0]?.task ?? `fixture-task-${chat.id}`;
        chat.queue = [...chat.queue, { id, task, text: words, files: [], state: 'queued' }];
        everHeld.set(id, task);
        chat.messages = [...chat.messages, message(id, 'text', true, at, words, { reads: true, ...quoted })];
        return { id: chatId };
      }
      const names = others.map((f) => f.name).join(', ');
      const body = [words, names === '' ? '' : '`' + names + '`'].filter((part) => part !== '').join('\n\n');
      chat.messages = [...chat.messages, ...(body === '' ? [] : [message(`${chat.id}-m${s.counter}`, 'text', true, at, body, { reads: true, ...quoted })]), ...photoRow(`${chat.id}-p${s.counter}`, at)];
      return { id: chatId };
    }
    if (chat.kind === 'direct') {
      // A chat with a space agent takes files only when its Mac says so (`direct_files`).
      if (files.length > 0 && directOf(chatId)?.files !== true) return { id: '' };
      sends += 1;
      const rows = [...(words === '' ? [] : [message(`out-${sends}`, 'text', true, launchAt + at, words, quoted)]),
        ...photoRow(`out-${sends}-p`, launchAt + at),
        ...others.map((f, i) => message(`out-${sends}-${i}`, 'artifact', true, launchAt + at, bytesText(f.size), { title: f.name }))];
      chat.messages = [...chat.messages, ...rows];
      // Its rows stay in `outgoing` while it waits (so a rebuild keeps them), until a read holds it, or with the reason
      // when it fails; a new send drops the failed ones.
      const send: Outgoing = { id: `out-${sends}`, rows, text: words, files: files.length, before: new Set(), went: false, states: 0, failed: false };
      outgoing.set(chatId, [...accepted(chatId), send]);
      unsent.set(chatId, { words, files, photos, at, send, reply });
      return { id: chatId };
    }
    sends += 1;
    const n = sends;
    const sentAt = launchAt + at;
    const textOf = words || ATTACHMENT_ONLY;
    const send: Outgoing = {
      id: `out-${n}`,
      rows: [
        ...(words === '' ? [] : [message(`out-${n}`, 'text', true, sentAt, words, { reads: true, ...quoted })]),
        ...photoRow(`out-${n}-p`, sentAt),
        ...others.map((f, i) => message(`out-${n}-${i}`, 'artifact', true, sentAt, bytesText(f.size), { title: f.name })),
      ],
      text: textOf,
      files: files.length,
      before: new Set((latest?.messages ?? []).filter((m) => m.bot_id === chatId && m.role === 'user' && m.text.trim() === textOf).map((m) => m.id)),
      went: false, states: 0, failed: false,
    };
    unsent.set(chatId, { words, files, photos, at, send, reply });
    // The next send of a chat takes the place of a failure.
    outgoing.set(chatId, [...(outgoing.get(chatId) ?? []).filter((o) => !o.failed), send]);
    showOutgoing(chatId);
    return { id: chatId };
  },

  // The message that `queueMessage` showed goes. On the Mac its files go up first, and the message names them; files
  // alone go with ATTACHMENT_ONLY. A failure stays under the rows of the message. The agent of the chat starts a turn,
  // or, when one runs, the message waits for the next.
  sendMessage: async ([chatId], _store, storage) => {
    const send = unsent.get(chatId);
    unsent.delete(chatId);
    if (!send) return { ok: false };
    const direct = useLive ? directOf(chatId) : undefined;
    if (direct) {
      // A message to a space agent starts its turn on its Mac. Its files go up first, one upload each, when the Mac
      // takes them (`direct_files`), and the message names them.
      try {
        if (send.files.length > SPACE_FILES) throw new Error(`A message to this agent takes at most ${SPACE_FILES} files.`);
        const spaceBase = `/v1/team/rooms/${encodeURIComponent(direct.space)}`;
        const ids = await upload(storage, send.words, send.files, send.photos, spaceFile(spaceBase));
        const made = (await write('POST', `${chatBase(direct)}/messages`, {
          text: send.words, ...threadOf(direct), ...(send.reply !== '' ? { reply_to: send.reply } : {}), ...(ids.length > 0 ? { files: ids } : {}),
        })) as { thread?: string; message?: LvDirectMessage };
        // The accepted message keeps its rows (`went`, with the Mac's ID) in the chat of its thread until a read of that
        // chat holds that ID.
        const where = made.thread ? threadChatId(direct.other, made.thread) : chatId;
        outgoing.set(chatId, (outgoing.get(chatId) ?? []).filter((o) => o !== send.send));
        if (send.send && made.message?.id) outgoing.set(where, [...accepted(where), { ...send.send, id: made.message.id, went: true }]);
        // The Mac answers the message as the chat of its thread shows it (tookMessage).
        await tookMessage(direct, made);
      } catch (error) {
        lastError = failed(error);
        if (send.send) outgoing.set(chatId, [...accepted(chatId), send.send]);
        notSent(chatId, send.send, send.at, error);
        return { ok: false };
      }
      if (latest) liveState = fromSnapshot(latest);
      version += 1;
      return { ok: true };
    }
    // A space has only chats with its agents (`bots` of GET /v1/state is empty): another chat is the fixture's.
    if (useLive) return { ok: false };
    const s = ensure();
    const chat = s.chats.get(chatId);
    if (chat && chat.kind === 'agent' && !chat.run) chat.run = { startedAt: localAt(s, send.at), phase: PHASES.thinking, detail: '' };
    // A new message shows an archived chat with a space agent again, as the Mac's list does.
    if (chat && hasThreads(chat)) chat.archived = false;
    return { ok: true };
  },

  // Stop of a turn of the fixture: the working line goes. A space has no task of this Mac to stop (`tasks` of GET
  // /v1/state is empty).
  stopTurn: ([chatId]) => {
    const chat = ensure().chats.get(chatId);
    if (!chat || useLive) return refused('');
    chat.run = null;
    return done;
  },

  // Edit and Delete of a message that a task of the fixture holds for its next turn (the long press on its bubble). A
  // space has no such message (`tasks` of GET /v1/state is empty).
  editQueued: ([chatId, id, text]) => {
    const words = text.trim();
    const { chat, held } = queuedIn(chatId, id);
    if (!chat || !held || words === '' || !changes(held) || words === held.text) return done;
    const m = chat.messages.find((x) => x.id === id);
    if (!m || m.body === words) return done;
    chat.queue = chat.queue.map((h) => (h.id === id ? { ...h, text: words } : h));
    chat.messages = chat.messages.map((x) => (x.id === id ? { ...x, body: words } : x));
    return done;
  },

  // The message leaves the chat at once.
  removeQueued: ([chatId, id]) => {
    const { chat, held } = queuedIn(chatId, id);
    if (!chat || !held || !changes(held)) return done;
    chat.queue = chat.queue.filter((h) => h.id !== id);
    chat.messages = chat.messages.filter((m) => m.id !== id);
    return done;
  },

  // The app came back after a time away: a new round replaces the open socket of this round, and only while no write
  // waits for its answer. A round that still connects is left to finish.
  wakeRound: () => ({ ok: writing === 0 && conn !== null && conn.open && conn.ended === '' && conn.key === roundKey }),

  // Unpair this iPhone: the Mac stops its notifications to this phone and the relay erases its registration, each if it
  // answers within 2 seconds (a failure counts for nothing), then the phone keeps nothing of the Mac, as after a revoked
  // pairing. The Mac keeps its row of the phone.
  unpair: async (_args, store, storage) => {
    const relay = dropPushRoute(store);
    await Promise.race([Promise.all([unregisterPush(write).catch(() => undefined), relay]), new Promise((resolve) => setTimeout(resolve, 2000))]);
    forget(store, storage);
    return { ok: true };
  },

  // Whether this phone is signed in to GitHub, and as whom (`login`, empty when GitHub did not say). The fixture is signed in.
  // `answered` is false while the phone cannot tell: the read of the Keychain failed, or it shows no sign-in and the
  // mark says that the phone was signed in. The screens then offer no sign-in and ask again. A phone that this run
  // signed out is not signed in, at once.
  loadGithub: async ([live], store, storage) => {
    if (!live) return { answered: true, signedIn: fixtureGithub.signedIn, login: fixtureGithub.signedIn ? 'fixture' : '' };
    if (LOCAL) {
      const response = await localFetch('/github/user').catch(() => null);
      const user = response?.ok ? await response.json() as { login: string } : null;
      github = user ? { login: user.login, token: '' } : null;
      return { answered: true, signedIn: github !== null, login: user?.login ?? '' };
    }
    // A Keychain that keeps failing counts too: after the last doubt the person can sign in again.
    if (!githubKept(store) && github === undefined && githubDoubts < GITHUB_DOUBTS && (githubFailed || (await markedGithub(storage)))) {
      // The Keychain may have answered while the storage was read.
      if (!githubKept(store) && github === undefined) {
        githubDoubts += 1;
        return { answered: false, signedIn: false, login: '' };
      }
    }
    const kept = githubKept(store);
    if (kept || github === null) markGithub(storage, kept !== null);
    return { answered: true, signedIn: kept !== null, login: kept?.login ?? '' };
  },

  // The start of a sign-in (POST /login/device/code): the code that the person types on github.com, the address of
  // that page and the seconds between two asks. The fixture gives a code that GitHub does not know.
  startGithub: async ([live]) => {
    if (LOCAL) return { ok: false, code: '', address: '', interval: 0, error: 'Sign in with gh auth login in your terminal if needed, then restart the local launcher.' };
    const address = `${GITHUB_SITE}/login/device`;
    if (!live) {
      fixtureGithub.asked = true;
      return { ok: true, code: 'WDJB-MJHT', address, interval: 2, error: '' };
    }
    githubAsk = null;
    try {
      const data = await githubForm('/login/device/code', { client_id: GITHUB_APP, scope: 'repo' });
      if (typeof data.device_code !== 'string' || typeof data.user_code !== 'string') throw new GithubError(400, githubRefusal(data));
      const ask = { device: data.device_code, interval: Math.max(Number(data.interval) || 5, 1) };
      githubAsk = ask;
      const page = typeof data.verification_uri === 'string' && data.verification_uri.startsWith(`${GITHUB_SITE}/`) ? data.verification_uri : address;
      return { ok: true, code: data.user_code, address: page, interval: ask.interval, error: '' };
    } catch (error) {
      return { ok: false, code: '', address: '', interval: 0, error: error instanceof GithubError ? error.message : `${OUT_OF_REACH} Try again.` };
    }
  },

  // One ask whether the person has typed the code (POST /login/oauth/access_token). `status` is `pending` (ask again
  // after `interval` seconds, which grows when GitHub says slow down), `done` (the token is in the Keychain, with the
  // login name of GET /user), `ended` (`error` says why: the code ended, or the person said no) or `idle` (no sign-in waits).
  pollGithub: async ([live], store) => {
    const idle = { status: 'idle', interval: 0, error: '' };
    if (!live) {
      if (!fixtureGithub.asked) return idle;
      [fixtureGithub.asked, fixtureGithub.signedIn] = [false, true];
      return { ...idle, status: 'done' };
    }
    const ask = githubAsk;
    if (!ask) return idle;
    let data: Record<string, unknown>;
    try {
      data = await githubForm('/login/oauth/access_token', { client_id: GITHUB_APP, device_code: ask.device, grant_type: 'urn:ietf:params:oauth:grant-type:device_code' });
    } catch {
      // No answer: the next ask may get one.
      return { status: 'pending', interval: ask.interval, error: '' };
    }
    if (githubAsk !== ask) return idle;
    if (typeof data.access_token === 'string' && data.access_token !== '') {
      githubOut(store);
      const kept: GithubKept = { token: data.access_token, login: '' };
      github = kept;
      try {
        const me = (await githubCall(store, 'GET', '/user')).data as { login?: unknown } | null;
        if (typeof me?.login === 'string') kept.login = me.login;
      } catch (error) {
        if (error instanceof GithubError && error.status === 401) return { status: 'ended', interval: 0, error: 'GitHub did not take the sign-in. Try again.' };
      }
      try {
        store.set(GITHUB, JSON.stringify(kept));
      } catch {
        github = null;
        return { status: 'ended', interval: 0, error: 'This phone could not keep the sign-in. Try again.' };
      }
      return { ...idle, status: 'done' };
    }
    if (data.error === 'authorization_pending') return { status: 'pending', interval: ask.interval, error: '' };
    if (data.error === 'slow_down') {
      ask.interval = Number(data.interval) > ask.interval ? Number(data.interval) : ask.interval + 5;
      return { status: 'pending', interval: ask.interval, error: '' };
    }
    githubAsk = null;
    if (data.error === 'expired_token') return { status: 'ended', interval: 0, error: 'This code ended before GitHub got it. Get a new code.' };
    if (data.error === 'access_denied') return { status: 'ended', interval: 0, error: 'The sign-in was cancelled on GitHub.' };
    return { status: 'ended', interval: 0, error: githubRefusal(data) };
  },

  // Leaving the sign-in screen: the code of a sign-in that waits is dropped.
  dropGithubAsk: () => {
    [githubAsk, fixtureGithub.asked] = [null, false];
    return { ok: true };
  },

  // The sign-in of this phone for the notices of the Mac (docs/issues.md, "Notices on the phone"): signed in, the token
  // and the login go to the Mac through the tunnel; signed out, the Mac forgets them. A Mac from before the notices
  // does not know the route and changes nothing.
  handGithub: async ([live, signedIn], store) => {
    if (!live || LOCAL) return { ok: false };
    const kept = signedIn ? githubKept(store) : null;
    try {
      if (kept) await write('PUT', '/v1/device/github', { token: kept.token, login: kept.login });
      else if (!signedIn) await write('DELETE', '/v1/device/github', {});
      return { ok: true };
    } catch (error) {
      if (!oldMac(error)) throw error;
      return { ok: false };
    }
  },

  // Sign out: the phone forgets the token. GitHub keeps the permission of the app until the person revokes it there.
  signOutGithub: async ([live], store) => {
    if (LOCAL && !(await localFetch('/github/logout', { method: 'POST' })).ok) return { ok: false };
    if (live) githubOut(store);
    else [fixtureGithub.signedIn, fixtureGithub.asked] = [false, false];
    return { ok: true };
  },

  // One read of the inbox from GitHub: the open issues and pull requests assigned to the person, and the open pull
  // requests that wait on their review, the newest change first, at most 50. `at` is the time now. A failed read keeps the last list and says why (`fault` of loadIssues).
  // After a rate limit it asks nothing until GitHub allows it again. The same read asks for the top priority
  // (`TOP_ASK`). That search fails apart: the inbox is read all the same, the last top priority stays, and only a rate
  // limit counts, as the pause before the next read.
  readIssues: async ([live, at], store) => {
    if (!live) return { ok: true };
    const kept = githubKept(store);
    if (!kept) return { ok: false };
    if (at < githubWait) return { ok: false };
    const resume = (fault: GithubError): number => Math.min(fault.after > 0 ? at + fault.after * 1000 : fault.reset > 0 ? fault.reset * 1000 : at + MINUTE, at + HOUR);
    try {
      const found = await Promise.all(INBOX_ASKS.map((q) => githubCall(store, 'GET', `/search/issues?q=${encodeURIComponent(q)}&sort=updated&per_page=50`)));
      if (github !== kept) return { ok: false };
      githubItems = inboxOf(found.map(({ data }) => (data as { items?: unknown[] } | null)?.items ?? []));
      [githubRead, githubFault, githubWait] = [true, '', 0];
      // The search of the top priority names the owners of the inbox's repositories: without them GitHub would search
      // every public repository. An inbox with no item has no owner, and then no top priority.
      const owners = [...new Set(githubItems.map((i) => i.repo.split('/')[0]))].slice(0, TOP_OWNERS);
      const top: LvIssue | null | GithubError = owners.length === 0 ? null : await githubCall(store, 'GET', `/search/issues?q=${encodeURIComponent(`${TOP_ASK} ${owners.map((o) => `user:${o}`).join(' ')}`)}&sort=updated&per_page=1`).then(
        ({ data }) => ((data as { items?: unknown[] } | null)?.items ?? []).slice(0, 1).flatMap(githubItem)[0] ?? null,
        (error: unknown) => (error instanceof GithubError ? error : new GithubError(0, OUT_OF_REACH)));
      if (github !== kept) return { ok: false };
      if (!(top instanceof GithubError)) githubTop = top;
      else if (top.status === 429) githubWait = resume(top);
      issuesRead();
      return { ok: true };
    } catch (error) {
      if (github !== kept) return { ok: false };
      const fault = error instanceof GithubError ? error : new GithubError(0, OUT_OF_REACH);
      if (fault.status === 429) githubWait = resume(fault);
      githubFault = fault.status === 429 ? 'GitHub asks for a pause. The list reads again in a few minutes.' : fault.status === 0 ? `${OUT_OF_REACH} This is the last list.` : fault.message;
      return { ok: false };
    }
  },

  // The inbox of the person: the issues and pull requests of the last read of GitHub (`readIssues`), the newest change
  // first. `signedIn` is whether this phone is signed in to GitHub. `fault` is why the last read failed, or after a 401
  // that the person signs in again. `loaded` is false until the first read after a sign-in ends. `top` is the top
  // priority, one issue at most, and none on a phone that is not signed in.
  loadIssues: ([live, _signedIn, zero], store): Issues => {
    useLive = live;
    const top = (): Issue[] => [topRow()].flatMap((i) => (i ? [issueView(i, zero)] : []));
    if (!live) return { signedIn: fixtureGithub.signedIn, items: issueRows().map((i) => issueView(i, zero)), top: top(), fault: '', loaded: true };
    const kept = githubKept(store);
    return { signedIn: kept !== null, items: kept ? issueRows().map((i) => issueView(i, zero)) : [], top: kept ? top() : [], fault: githubFault, loaded: kept === null || githubRead || githubFault !== '' };
  },

  // The comments of one item, oldest first (GET /repos/<owner>/<repo>/issues/<number>/comments, every page up to
  // 1,000 comments). It reads again when the count of the item changes.
  // A pull request of the inbox as its page shows it (shape Pull): one read of GitHub's GraphQL API for its checks, its
  // merge state, the review of the person and the merge methods of its repository. The fixture has #408 ready to merge.
  loadPull: async ([id, live, _round], store): Promise<Pull> => {
    const empty: Pull = { id, checks: '', failing: false, note: '', approve: '', merge: false, ready: false, why: '', sha: '', method: '', verb: '', ask: '', unsure: false };
    const [, owner, name, number] = /^([^/]+)\/([^#]+)#(\d+)$/.exec(id) ?? [];
    if (!owner) return empty;
    if (!live) {
      const sha = `fixture${number}`;
      return pullView(id, {
        viewerPermission: 'WRITE', squashMergeAllowed: true, mergeCommitAllowed: true, rebaseMergeAllowed: false,
        pullRequest: {
          state: 'OPEN', merged: false, isDraft: false, mergeStateStatus: number === '408' ? 'CLEAN' : 'BLOCKED', reviewDecision: number === '408' ? 'APPROVED' : 'REVIEW_REQUIRED',
          baseRefName: 'main', headRefOid: sha, viewerDidAuthor: false, viewerLatestReview: pullApproved.has(`${id} ${sha}`) ? { state: 'APPROVED', commit: { oid: sha } } : null,
          commits: { nodes: [{ commit: { statusCheckRollup: { contexts: { nodes: [
            { name: 'test', status: 'COMPLETED', conclusion: 'SUCCESS' }, { name: 'lint', status: 'COMPLETED', conclusion: 'SUCCESS' },
            { name: 'build', status: number === '408' ? 'COMPLETED' : 'IN_PROGRESS', conclusion: number === '408' ? 'SUCCESS' : null },
          ] } } } }] },
        },
      }, pullApproved);
    }
    try {
      const { data } = await githubCall(store, 'POST', `${GITHUB_API}/graphql`, { query: PULL_QUERY, variables: { owner, name, number: Number(number) } });
      const repo = (data as { data?: { repository?: PullRepo | null } } | null)?.data?.repository;
      if (!repo?.pullRequest) return { ...empty, checks: 'Could not read the checks' };
      return pullView(id, repo, pullApproved);
    } catch {
      return { ...empty, checks: 'Could not read the checks' };
    }
  },

  loadIssueComments: async ([id, live, _count, _round, zero], store): Promise<IssueComments> => {
    const view = (c: IssueSaid, i: number): IssueComments['comments'][number] => ({
      key: `${c.id ?? i}`, author: c.author, at: c.at !== undefined ? zero + c.at : parse(c.created_at), body: parasOf(c.body ?? ''),
    });
    if (!live) return { id, comments: (fixtureIssues().said.get(id) ?? []).map(view), error: '' };
    try {
      const said: LvIssueComment[] = [];
      let next = issuePath(id) === '' ? '' : `${issuePath(id)}/comments?per_page=100`;
      for (let page = 0; next !== '' && page < 10; page += 1) {
        const answer = await githubCall(store, 'GET', next);
        for (const raw of (Array.isArray(answer.data) ? answer.data : []) as Array<{ id?: number; user?: { login?: string } | null; body?: string | null; html_url?: string; created_at?: string }>) {
          said.push({ id: raw.id ?? said.length, author: raw.user?.login ?? '', body: raw.body ?? '', url: raw.html_url ?? '', created_at: raw.created_at ?? '' });
        }
        next = answer.next;
      }
      return { id, comments: said.map(view), error: '' };
    } catch (error) {
      return { id, comments: [], error: error instanceof GithubError && error.status !== 0 ? error.message : `The comments did not load. ${OUT_OF_REACH}` };
    }
  },

  // A checkbox that the person ticked or cleared shows so at once; `actIssue` then sends it.
  showIssueTick: ([id, index, checked]) => {
    const key = `${id} ${index}`;
    issueTicks.set(key, { checked, n: (issueTicks.get(key)?.n ?? 0) + 1 });
    return { ok: true };
  },

  // One act of the person on an item of the inbox, written to GitHub as the person: `comment` with the words (POST
  // .../comments, the words and nothing more), `tick` with the number of the checkbox, whether it is ticked and its
  // words as the phone showed them (the body is read fresh, that one checkbox changes, PATCH of the body), or `close`
  // (PATCH: closed as completed, an issue only). `at` is the time of the act, for the fixture. The list shows the item of
  // the answer at once. A refusal (the issue changed on GitHub) and a cut say why, and a tick goes back.
  actIssue: async ([id, act, words, index, checked, text, at], store) => {
    const tick = `${id} ${index}`;
    const ended = (): void => {
      const held = issueTicks.get(tick);
      if (act !== 'tick' || !held) return;
      held.n -= 1;
      if (held.n <= 0) issueTicks.delete(tick);
    };
    if (!useLive) {
      ended();
      const kept = fixtureIssues();
      const item = kept.items.find((i) => i.id === id) ?? (kept.top?.id === id ? kept.top : undefined);
      if (!item) return { ok: false, error: 'This issue is not in your inbox.', id, act, closed: false };
      const say = (body: string): void => {
        kept.count += 1;
        kept.said.set(id, [...(kept.said.get(id) ?? []), { id: `fixture-said-${kept.count}`, author: 'you', body, url: '', created_at: '', at: at - launchAt }]);
        item.comments += 1;
      };
      if (act === 'comment') say(words.trim());
      else if (act === 'tick') item.tasks = item.tasks.map((t) => (t.index === index ? { ...t, checked } : t));
      else if (act === 'approve') pullApproved.add(`${id} ${words}`);
      else [kept.items, kept.top] = [kept.items.filter((i) => i.id !== id), kept.top?.id === id ? null : kept.top];
      item.at = at - launchAt;
      return { ok: true, error: '', id, act, closed: act === 'close' || act === 'merge' };
    }
    const [now, where] = [issueRow(id), issuePath(id)];
    if (!now || where === '') {
      ended();
      return { ok: false, error: 'This is no longer in your inbox.', id, act, closed: false };
    }
    try {
      if (act === 'comment') {
        const made = (await githubCall(store, 'POST', `${where}/comments`, { body: words.trim() })).data as { created_at?: string } | null;
        issueActs.set(id, { item: { ...now, comments: now.comments + 1, updated_at: made?.created_at || now.updated_at }, left: 3 });
      } else if (act === 'tick') {
        const fresh = (await githubCall(store, 'GET', where)).data as { body?: string | null } | null;
        const [item] = githubItem((await githubCall(store, 'PATCH', where, { body: issueTicked(fresh?.body ?? '', index, text, checked) })).data);
        if (item) issueActs.set(id, { item, left: 3 });
      } else if (act === 'approve') {
        if (!now.pull_request) throw new GithubError(409, 'Only a pull request takes an approval.');
        await githubCall(store, 'POST', `${pullPath(id)}/reviews`, { event: 'APPROVE', commit_id: words }).catch((error: unknown) => {
          throw pullRefusal(error, 'approval');
        });
        pullApproved.add(`${id} ${words}`);
      } else if (act === 'merge') {
        if (!now.pull_request) throw new GithubError(409, 'Only a pull request merges.');
        // A squash made through the API takes only the title as its message, whatever the repository's setting says.
        // The description of a pull request can end with a paragraph that a check of the repository reads on `main`
        // (which model wrote the change), so a squash carries the title and the description, as GitHub's own button
        // does where the setting is "title and description". A read that fails leaves the message to GitHub.
        const said = text === 'squash' ? await squashMessage(store, id) : {};
        await githubCall(store, 'PUT', `${pullPath(id)}/merge`, { merge_method: text, sha: words, ...said }).catch((error: unknown) => {
          throw pullRefusal(error, 'merge');
        });
        issueActs.set(id, { item: null, left: 3 });
      } else {
        if (now.pull_request) throw new GithubError(409, 'Merge or close a pull request on GitHub.');
        await githubCall(store, 'PATCH', where, { state: 'closed', state_reason: 'completed' });
        issueActs.set(id, { item: null, left: 3 });
      }
      ended();
      return { ok: true, error: '', id, act, closed: act === 'close' || act === 'merge' };
    } catch (error) {
      ended();
      return { ok: false, error: error instanceof GithubError && error.status !== 0 ? error.message : `This did not go. ${OUT_OF_REACH} Try again.`, id, act, closed: false };
    }
  },

  // The chat on the screen, or an empty text: the next read of updates names it (`sync`).
  viewChat: ([id]) => {
    viewing = id;
    return id;
  },

  // Streaming of Settings: on, each read of updates asks for the words that agents write now (`sync`).
  showDrafts: ([on]) => {
    drafting = on;
    if (!on) liveDrafts = [];
    return on;
  },

  // The count of the issues of the inbox (`inboxShared` of app.contract), for the widget.
  shareInbox: ([count], store) => {
    try {
      store.set(INBOX_COUNT, String(count));
    } catch {
      // The widget keeps its last count.
    }
    return count;
  },

  // The one call of the one bar (docs/exact.md, "POST /v1/decide"; backend/coconut/decide.py): one route
  // of the Mac says what the words want. `open` opens a place, `layout` changes the layout here. Any other answer, a Mac without the
  // route (404), one without its settings file (503), any other failure and an answer that takes over DECIDE_WAIT give
  // `agent`: the words go to the agent as they are. The fixture answers with its keyword matcher.
  decideWords: async ([sentence, live, screen, go, json, shown]) => {
    const agent = { sentence, action: 'agent', reason: '', target: '', targetKind: '', json: '', size: '' };
    let d: Record<string, unknown> | null = null;
    if (!live) d = fixtureAnswer(sentence, go);
    // The route takes 1 to 1,000 characters and a context of at most 32 KiB: longer words go to the agent at once. So do
    // words that are surely for the agent (`surelyAsk`): no call waits before their chat starts.
    else if (sentence.length > 1000 || new TextEncoder().encode(screen + go).length > 32 * 1024) return agent;
    else if (surelyAsk(sentence, go)) return agent;
    else {
      try {
        d = (await Promise.race([
          write('POST', '/v1/decide', { sentence, screen, go, peek: false }),
          new Promise<null>((resolve) => setTimeout(() => resolve(null), DECIDE_WAIT)),
        ])) as Record<string, unknown> | null;
      } catch {
        d = null;
      }
    }
    if (!d || typeof d.action !== 'string') return agent;
    // A model that gave nothing (`choose` with `error`): the app's own match, the keyword matcher of the layout.
    if (d.action === 'choose' && d.reason === 'error') {
      const own = matchLocally(sentence, 'live');
      if (!own.isLayout) return agent;
      d = { action: 'layout', element: own.element, operation: own.operation };
    }
    const str = (v: unknown): string => (typeof v === 'string' ? v : '');
    const action = d.action as string;
    if (action === 'open' && str(d.target) !== '') return { ...agent, action, target: str(d.target), targetKind: str(d.targetKind) };
    if (action !== 'layout') return agent;
    // The step counts from the layout and the text size that the phone shows (`shown`, also during an Undo), so the new
    // size shows at once; `saveLayout` then writes it.
    const base = parsedOf(lastArranged ?? json);
    const text = Object.keys(TEXT_SIZES).find((k) => TEXT_SIZES[k] === shown);
    const now = layoutChange(text ? { ...base, text } : base, str(d.element), str(d.operation));
    if (typeof now === 'string') return { ...agent, action, reason: now };
    lastArranged = JSON.stringify(now);
    return { ...agent, action, json: lastArranged, size: layoutOf(now).textSize };
  },

  // The text size that a sentence chose, as a value, into the Mac's file as it is now (or the phone's own file), so an
  // agent's other edits stay. It answers the file that the phone keeps, or why the Mac refused, and the app then puts
  // the size back.
  // `before` is the phone's file before the sentence, which a phone that keeps its own layout changes.
  saveLayout: async ([json, before, live]) => {
    const want = parsedOf(json);
    const changed = await withField(live, before, () => want);
    const refusedWith = (why: string) => {
      lastArranged = null;
      return { json: '', error: why };
    };
    if (typeof changed === 'string') return refusedWith(changed);
    if (live) {
      try {
        await write('PUT', '/v1/arrangement', { arrangement: changed.file, previous: changed.previous });
      } catch (error) {
        return refusedWith(`The layout did not change: ${failed(error)}`);
      }
    }
    undoField = { before: changed.before, after: fieldOf(changed.now) };
    rawFile = changed.file;
    lastArranged = JSON.stringify(changed.now);
    return { json: lastArranged, error: '' };
  },

  // The settings of the space, from the Mac of the space: the parts of the app that it turned off. A Mac from before
  // the route refuses it: none is off, as the app was. The fixture and a read that fails give no answer, so the view
  // keeps what the phone has. A part that is on is asked again, also after this Mac answered that it has none.
  loadSpaceSettings: async ([live, _round]): Promise<SpaceSettings> => {
    useLive = live;
    const none: SpaceSettings = { loaded: false, off: [] };
    if (!live) return none;
    try {
      let room = liveSpaces[0]?.space ?? spaceRows.find((r) => r.state === 'active')?.room ?? '';
      if (room === '') room = ((await write('GET', '/v1/team/rooms', new Uint8Array())) as { rooms?: { room: string; state: string }[] }).rooms?.find((r) => r.state === 'active')?.room ?? '';
      if (room === '') return none;
      const answer = (await write('GET', `/v1/team/rooms/${encodeURIComponent(room)}/settings`, new Uint8Array())) as { settings?: { features?: unknown } };
      const settings = filed(answer) && filed(answer.settings) ? answer.settings : undefined;
      if (settings === undefined) return none;
      const features = filed(settings.features) ? (settings.features as Record<string, unknown>) : {};
      const off = SPACE_FEATURES.filter((f) => features[f] === false);
      if (!off.includes('ai_spend')) spendOff = false;
      if (!off.includes('chat_costs')) usageOff = false;
      return { loaded: true, off };
    } catch (error) {
      return oldMac(error) ? { loaded: true, off: [] } : none;
    }
  },

  // The other members of the space, for People of Settings (GET /v1/team/rooms/<space>/prefs: each member of a space
  // can know what the others see, the owner, 2026-12-13), and who started a view of this member last (GET
  // .../view-as). A Mac from before these routes refuses them, and a read that fails gives none: then `given` is false
  // and Settings has no such section. The reader is in the list of the Mac too: the rooms name its member ID
  // (`member`), or its name from a Mac that gives no ID.
  loadPeople: async ([live, _round, variant, zero]): Promise<People> => {
    useLive = live;
    const none: People = { given: false, members: [], lookedBy: '', lookedAt: 0 };
    if (!live) {
      if (variant === FIXTURE_CASES.noPeople) return none;
      const looked = fixtureViews[0];
      return { given: true, members: peopleOf({ members: fixtureMembers.map((m) => fixturePrefs(m, variant)) }, '', fixtureSpace.me), lookedBy: looked?.viewer_name ?? '', lookedAt: looked ? zero - looked.ago * MINUTE : 0 };
    }
    try {
      const room = await viewRoom();
      if (!room) return none;
      const path = `/v1/team/rooms/${encodeURIComponent(room.room)}`;
      const members = peopleOf(await write('GET', `${path}/prefs`, new Uint8Array()), room.member ?? '', room.member_name ?? '');
      // Who looked is one quiet line: a read of it that fails leaves the line out and keeps the list.
      const views = await write('GET', `${path}/view-as`, new Uint8Array()).then((a) => (a as { views?: { at?: string; viewer_name?: string }[] }).views ?? [], () => []);
      const looked = views.find((v) => typeof v.viewer_name === 'string' && v.viewer_name !== '' && typeof v.at === 'string');
      return { given: true, members, lookedBy: looked?.viewer_name ?? '', lookedAt: looked ? parse(looked.at ?? '') : 0 };
    } catch {
      return none;
    }
  },

  // The view of a member (backend/coconut/view_as.py): the start, which the Mac writes in its log (POST
  // .../view-as), then what that member sees (GET .../view-as/<member>). Both only read what the member has: no route
  // takes the member for a write. A refusal of the Mac (403, 404, 409) is the `error` of the answer, in its words.
  viewMember: async ([id, live, zero, variant]): Promise<MemberView> => {
    useLive = live;
    if (!live) {
      const member = fixtureMembers.find((m) => m.member === id);
      if (!member) return noView(id, '', 'This company has no such phone member.');
      const prefs = fixturePrefs(member, variant);
      const layout = (fixtureSpace.layout.layouts as { id: string; oneBar: boolean; tabs: unknown[] }[]).find((l) => l.id === member.layout);
      const pages = fixturePages.map((d) => ({ id: d.id, key: d.key, title: d.title, pinned: d.key !== '' && member.pins.includes(d.key ?? '') }));
      const chats = member.chats.map((c) => ({ kind: c.kind, private: !('name' in c), at: zero - c.ago * MINUTE, ...('name' in c ? { name: c.name } : {}) }));
      return viewOf({ name: member.name, layout: { ...prefs.layout, oneBar: layout?.oneBar === true, tabs: layout?.tabs ?? [] }, text: prefs.text, pages, chats }, id, (at) => Number(at));
    }
    try {
      const room = await viewRoom();
      if (!room) return noView(id, '', 'Your Mac is in no company.');
      const path = `/v1/team/rooms/${encodeURIComponent(room.room)}/view-as`;
      await write('POST', path, { member: id });
      return viewOf(await write('GET', `${path}/${encodeURIComponent(id)}`, new Uint8Array()), id, (at) => parse(typeof at === 'string' ? at : ''));
    } catch (error) {
      // A Mac from before the routes lists no members, so no eye leads here: its refusal reads as any other.
      return noView(id, '', (error as { code?: string }).code === 'team_only' ? 'Update Coconuts on your Mac to see what another member sees.' : failed(error));
    }
  },

  // The layout: the Mac's file once the connection is ready, else the copy that the phone keeps (`local`). The fixture, a
  // read that fails and a file that the Mac cannot read keep the phone's copy.
  loadArrangement: async ([live, _round, local, variant]): Promise<Layout> => {
    useLive = live;
    const kept = (): Layout => layoutOf(parsedOf(local));
    if (!live) {
      if (variant === FIXTURE_CASES.layoutUnread) return kept();
      const own = parsedOf(local);
      const space = variant === FIXTURE_CASES.oneLayout ? { tabs: (fixtureLayout as { tabs?: unknown }).tabs } : fixtureLayout;
      return layoutOf(own, spaceLayoutsOf(space, own, starterLayout.legacyTabs), true);
    }
    const owner = pairing;
    for (let waited = 0; !connected(); waited += CONNECT_LOOK) {
      if (waited >= CONNECT_WAIT) return kept();
      await new Promise<void>((resolve) => setTimeout(resolve, CONNECT_LOOK));
    }
    try {
      const reply = await (tunnel as Connection).request('GET', '/v1/arrangement', headers('GET'));
      if (reply.status !== 200) return kept();
      const body = (await jsonOf(reply)) as { arrangement?: unknown; error?: unknown; space?: unknown };
      if (pairing !== owner) return layoutOf({});
      if (typeof body.error === 'string') return kept();
      lastArranged = null;
      const file = body.arrangement ?? null;
      rawFile = filed(file) ? (file as Record<string, unknown>) : null;
      const own = arrangementOf(file);
      const space = spaceLayoutsOf(body.space, own, starterLayout.legacyTabs);
      // A Mac with no file yet keeps the phone's text size, and no tabs and no choice of a layout of the copy; the next
      // change writes the file.
      const { tabs: _tabs, layout: _layout, ...mine } = parsedOf(local);
      if (file === null && mine.text) return layoutOf(mine, space, true);
      return layoutOf(own, space, true);
    } catch {
      return kept();
    }
  },

  // The layout of the space that the member chose in Settings: `layout` of the Mac's file as it is now (live: only the
  // fresh read), with each other field as the file has it, also the own `tabs` and `oneBar` of before the layouts,
  // which the Mac lets no phone change. The answer is the new file, which the phone keeps too. The fixture keeps no file
  // of a Mac: it starts from the phone's copy.
  setLayout: async ([id, json, live, variant]) => {
    const base = lastArranged ?? json;
    if (!live && variant === FIXTURE_CASES.layoutRefused) return { json: base, error: 'The layout did not change: your Mac did not answer. Try again.' };
    const unread = live ? await readRaw() : '';
    if (unread !== '') return { json: base, error: `The layout did not change: ${unread}` };
    const file: Record<string, unknown> = { ...(rawFile ?? (live ? {} : parsedOf(base))), layout: id };
    if (live) {
      try {
        await write('PUT', '/v1/arrangement', { arrangement: file, previous: rawFile });
      } catch (error) {
        return { json: base, error: `The layout did not change: ${failed(error)}` };
      }
    }
    rawFile = file;
    undoField = null;
    lastArranged = JSON.stringify(arrangementOf(file));
    return { json: lastArranged, error: '' };
  },

  // The color of a chat (Color in the "..." of the chat), or '' for no color: one key of `colors` set or removed in the
  // Mac's file as it is now, written whole. The other colors stay, also one with a name that the app does not know, and
  // `colors` leaves the file with its last key. The answer is the new file, which the phone keeps too.
  setChatColor: async ([id, color, json, live]) => {
    const base = lastArranged ?? json;
    if (id === '' || (color !== '' && !CHAT_COLORS.includes(color))) return { json: base, error: '' };
    const unread = live ? await readRaw() : '';
    if (unread !== '') return { json: base, error: `The color did not change: ${unread}` };
    // A Mac with no file yet, and a phone that keeps the layout itself, start from the phone's copy.
    const current = rawFile ? arrangementOf(rawFile) : parsedOf(base);
    const { colors: filedColors, ...others } = rawFile ?? (current as Record<string, unknown>);
    const { [id]: _old, ...kept } = (filed(filedColors) ? filedColors : {}) as Record<string, unknown>;
    const colors = color === '' ? kept : { ...kept, [id]: color };
    const file = { ...others, ...(Object.keys(colors).length > 0 ? { colors } : {}) };
    if (live) {
      try {
        await write('PUT', '/v1/arrangement', { arrangement: file, previous: rawFile });
      } catch (error) {
        return { json: base, error: `The color did not change: ${failed(error)}` };
      }
    }
    rawFile = file;
    lastArranged = JSON.stringify(arrangementOf({ ...current, colors }));
    return { json: lastArranged, error: '' };
  },

  // Undo of a sentence that changed the layout: the text size goes back, only while the file holds what this phone
  // wrote. The file goes whole to the Mac, and the answer is the new file, which the phone keeps too. A refusal keeps
  // the file as it was and says why.
  restoreLayout: async ([json, live]) => {
    // Changes go one after another, so each one builds on the file that the last one wrote.
    const base = lastArranged ?? json;
    const undo = undoField;
    const one = await withField(live, base, (a) => (undo && fieldOf(a) === undo.after ? arrangementOf({ ...a, text: undo.before }) : 'Your layout changed since, so nothing was undone.'));
    if (typeof one === 'string') return { json: base, error: one };
    if (live) {
      try {
        await write('PUT', '/v1/arrangement', { arrangement: one.file, previous: one.previous });
      } catch (error) {
        return { json: base, error: failed(error) };
      }
    }
    rawFile = one.file;
    undoField = null;
    lastArranged = JSON.stringify(one.now);
    return { json: lastArranged, error: '' };
  },

  // Model and Effort change the model and the effort of every chat of the fixture, in its catalog. A space has
  // no catalog, so it changes nothing. A new model takes its own default effort.
  setModel: ([_chatId, key]) => {
    const catalog = catalogNow();
    const model = catalog?.models.find((m) => keyOf(m) === key);
    if (!catalog || !model) return refused('');
    return choose(catalog, () => ({ model: model.id, provider: model.provider, reasoning_effort: null }));
  },

  setEffort: ([_chatId, effort]) => {
    const catalog = catalogNow();
    if (!catalog || !(entryOf(catalog, catalog.default)?.reasoning_efforts ?? []).includes(effort)) return refused('');
    return choose(catalog, (s) => ({ model: s.model, provider: s.provider, reasoning_effort: effort }));
  },

  // The request of a change that already shows (`later`). It answers why the Mac refused it, after it put the screen back.
  commitChange: async ([id]) => {
    const change = toSend.get(id);
    toSend.delete(id);
    if (!change) return { id, ok: true, error: '', where: '' };
    let error: string;
    try {
      error = await change.send();
    } catch (e) {
      error = failed(e) || 'Your Mac did not take it.';
    }
    return { id, ok: error === '', error, where: change.where };
  },
};
export const answer: Answer = (source, args, store, storage, native) => sources[source](args, store, storage, native);
