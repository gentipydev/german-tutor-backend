// Shows a watched call as it runs (app/watch/). The server sends small records, each with
// an id: a turn, something the app did, a check, a mark, a stretch of voice. They are kept
// here by id, and only what changed is drawn again. All text goes in as text, never as HTML.

const $ = (id) => document.getElementById(id)
const SVG = 'http://www.w3.org/2000/svg'

function el(tag, name = '', text = null, ...inside) {
  const node = document.createElement(tag)
  if (name) node.className = name
  if (text !== null) node.textContent = text
  node.append(...inside)
  return node
}

const PATHS = {
  ok: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM8 12.4l2.7 2.6L16 9.6',
  look: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7.6v5M12 16.2v.1',
  bad: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9 9l6 6M15 9l-6 6',
  blind: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.6 9.6a2.5 2.5 0 1 1 3.5 2.3c-.8.4-1.1.9-1.1 1.6M12 16.4v.1',
  open: 'M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16Z',
  unused: 'M8 12h8',
  secret: 'M4 12s3-5.5 8-5.5 8 5.5 8 5.5-3 5.5-8 5.5S4 12 4 12ZM5 4l14 16',
  order: 'M5 12h13M13 7l5 5-5 5',
  note: 'M7 4h7l4 4v12H7zM10 12h5M10 15.5h5',
  search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13ZM15.5 15.5 20 20',
  check: 'M4 17l4.5-11L13 17M5.6 13.2h5.8M14.5 14.6l2.3 2.4 4-5',
  card: 'M4.5 6.5h15v11h-15zM8 14h5',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM9.6 9.6a2.5 2.5 0 1 1 3.5 2.3c-.8.4-1.1.9-1.1 1.6M12 16.4v.1',
  call: 'M6 4h3l1.5 4-2 1.6a11 11 0 0 0 5.9 5.9l1.6-2 4 1.5v3a2 2 0 0 1-2.2 2A16 16 0 0 1 4 6.2 2 2 0 0 1 6 4Z',
  end: 'M4 14c4-4.6 12-4.6 16 0l-2 2.6-3.4-1.4v-2.4a9 9 0 0 0-5.2 0v2.4L6 16.6Z',
  phone: 'M8 3.5h8v17H8zM11 17.6h2',
  tap: 'M12 13V5.5a1.6 1.6 0 0 1 3.2 0V12l3.3.9c1 .3 1.6 1.2 1.4 2.2l-.9 5.4h-6.7L8.6 16c-.9-1.4.7-2.8 1.9-1.8z',
  trouble: 'M12 4.5 21 20H3ZM12 10v4.6M12 17.2v.1',
  face: 'M12 20.5a8.5 8.5 0 1 0 0-17 8.5 8.5 0 0 0 0 17ZM9 9.8v.1M15 9.8v.1M8.4 14c1.9 2.5 5.3 2.5 7.2 0',
  mic: 'M12 14.5a3 3 0 0 0 3-3v-5a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3ZM6 11.5a6 6 0 0 0 12 0M12 17.5V21',
}
PATHS.lookup = PATHS.search

function icon(name, colour = null) {
  const svg = document.createElementNS(SVG, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('fill', 'none')
  svg.setAttribute('stroke-width', '1.8')
  svg.setAttribute('stroke-linecap', 'round')
  svg.setAttribute('stroke-linejoin', 'round')
  svg.setAttribute('aria-hidden', 'true')
  if (colour) svg.style.stroke = `var(--${colour})`
  const path = document.createElementNS(SVG, 'path')
  path.setAttribute('d', PATHS[name] ?? PATHS.note)
  svg.append(path)
  return svg
}

const clock = (s) => {
  const whole = Math.max(0, Math.floor(s))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
const many = (n, one, more = one + 's') => `${n} ${n === 1 ? one : more}`
const cents = (usd) => usd < 1 ? many(Math.round(usd * 100), 'cent') : `$${usd.toFixed(2)}`
const ago = (s) => s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`

// ---- What is known ---------------------------------------------------------------------

const items = new Map()
let shown = null // the id of the call that is shown
let running = false
let about = null
let lost = false
let clockAt = { t: 0, at: 0 } // the call's own time, and when we heard it

const head = () => items.get('call')
const start = () => head()?.start ?? 0
function now() {
  if (!running) return clockAt.t
  return clockAt.t + Math.min(2, (performance.now() - clockAt.at) / 1000)
}
const ofType = (type) => [...items.values()].filter((i) => i.type === type)
const tutor = () => head()?.tutor ?? 'The tutor'

// ---- The connection -----------------------------------------------------------------------

let source = null
let quiet = 0

const wanted = () => new URLSearchParams(location.hash.slice(1)).get('call')

function connect() {
  source?.close()
  const call = wanted()
  source = new EventSource('/watch/stream' + (call ? `?call=${encodeURIComponent(call)}` : ''))
  for (const name of ['call', 'more', 'beat']) {
    source.addEventListener(name, (m) => {
      alive()
      take(name, JSON.parse(m.data))
    })
  }
  source.onerror = () => {
    setLost(true)
    if (source.readyState === EventSource.CLOSED) setTimeout(again, 1500)
  }
  alive()
}

// The server says something at least every two seconds.
function alive() {
  clearTimeout(quiet)
  quiet = setTimeout(() => { setLost(true); again() }, 7000)
}

async function again() {
  source?.close()
  try {
    const r = await fetch('/watch/calls')
    if (r.status === 401) return door()
    if (r.ok) return connect()
  } catch { /* the server is away */ }
  clearTimeout(quiet)
  quiet = setTimeout(again, 1500)
}

function setLost(is) {
  if (lost === is) return
  lost = is
  drawState()
}

function take(name, m) {
  if (m.about) about = m.about
  setLost(false)
  if (name === 'call') {
    if (!m.id && running && !wanted()) return stoppedIn()
    clear()
    shown = m.id
  }
  const was = running
  running = m.running
  const follows = name === 'more' && atNewest()
  const changed = new Set()
  for (const i of m.items ?? []) {
    if (i.gone) {
      const old = items.get(i.id)
      items.delete(i.id)
      if (old) note(old, changed)
      continue
    }
    if (i.type === 'call') clockAt = { t: i.now, at: performance.now() }
    const old = items.get(i.id)
    items.set(i.id, i)
    note(i, changed)
    if (old && old.turn !== i.turn) note(old, changed)
  }
  draw(changed)
  if (name === 'call' || was !== running) drawPage()
  if (name === 'call') toNewest(running)
  else if (follows) toNewest(true)
}

// The server was stopped in the middle of this call, and the new one knows nothing of it: what
// is here stays, until the next call.
function stoppedIn() {
  running = false
  items.set('call', { ...head(), state: 'cut', long: head().now - start() })
  drawPage()
}

function note(i, changed) {
  if (i.type === 'turn') changed.add(`turn:${i.n}`)
  if (i.type === 'did' || i.type === 'mark') changed.add(`turn:${i.turn}`)
  if (i.type === 'mark') changed.add('marks')
  if (i.type === 'check') changed.add('checks')
}

function clear() {
  items.clear()
  turns.clear()
  parts.clear()
  $('turns').replaceChildren()
  $('marks').replaceChildren()
  $('groups').replaceChildren()
  groups.clear()
  checks.clear()
  stopSound()
}

function draw(changed) {
  for (const what of changed) {
    if (what.startsWith('turn:')) drawTurn(Number(what.slice(5)))
  }
  if (changed.has('marks')) drawMarks()
  if (changed.has('checks')) drawChecks()
  drawState()
}

// ---- How it goes, in one sentence -------------------------------------------------------------

function drawState() {
  const c = head()
  let tone = 'off'
  let text = 'Ready for a call'
  let more = ''
  if (lost) {
    text = 'No connection to the server'
    more = 'It is tried again every few seconds.'
  } else if (page() === 'list') {
    text = 'Earlier calls'
  } else if (!c) {
    const missing = (ready ?? []).filter((r) => r.state === 'bad').length
    if (missing) {
      tone = 'bad'
      text = `Not ready: ${many(missing, 'thing')} ${missing === 1 ? 'does' : 'do'} not work`
    }
    more = lastSeen()
  } else {
    const found = [c.bad ? many(c.bad, 'problem') : '', c.look ? `${c.look} to look at` : '']
      .filter(Boolean).join(', ')
    tone = c.bad ? 'bad' : c.look ? 'look' : 'ok'
    if (c.state === 'refused') {
      tone = 'off'
      text = 'The call was not started'
    } else if (c.state === 'starting') {
      text = 'The call is starting'
      tone = c.bad ? 'bad' : 'off'
    } else if (c.state === 'cut') {
      tone = 'bad'
      text = 'The server was stopped during this call'
    } else if (c.state === 'over') {
      text = `The call is over: ${found || 'everything was right'}`
    } else {
      text = found || 'Everything is right so far'
    }
    if (c.state === 'away') {
      tone = 'look'
      text = c.left ? `You left the app: ${c.tutor} waits` : 'Your phone has lost the connection'
    }
  }
  $('state').dataset.tone = tone
  $('state').dataset.live = String(running && !lost && c?.state === 'live')
  if ($('headline').textContent !== text) $('headline').textContent = text
  if (c && !lost && page() !== 'list') more = facts(c)
  if ($('subline').textContent !== more) $('subline').textContent = more
  document.title = lost ? 'No connection · Call log' : c?.bad ? `${c.bad} ! · Call log` : 'Call log'
  $('server').textContent = about?.server ? `on ${about.server}` : ''
}

function facts(c) {
  const live = !['over', 'refused', 'cut'].includes(c.state)
  const long = live ? Math.max(0, now() - c.start) : c.long
  return [
    c.tutor && `${c.tutor}, level ${c.level}`,
    c.state === 'refused' ? 'this week’s minutes are used up'
      : clock(long) + (live && c.limit ? ` of ${clock(c.limit)}` : ' min'),
    c.usd ? `about ${cents(c.usd)}` : '',
    c.good ? `${many(c.good, 'thing')} right` : '',
    live ? '' : c.why,
  ].filter(Boolean).join(' · ')
}

function lastSeen() {
  if (!about) return ''
  if (!about.last) return `No app has spoken to this server yet (it runs since ${ago(about.up)}).`
  return `The app last spoke to this server ${ago(about.last.ago)} ago.`
}

// ---- The conversation -----------------------------------------------------------------------------

const turns = new Map() // n -> its nodes
const parts = new Map() // id of what the app did -> its node and what it shows

function drawTurn(n) {
  let t = turns.get(n)
  if (!t) {
    t = n < 0 ? beforeNode() : turnNode(n)
    turns.set(n, t)
    const later = [...turns.keys()].filter((k) => k > n).sort((a, b) => a - b)[0]
    $('turns').insertBefore(t.root, later === undefined ? null : turns.get(later).root)
  }
  const i = items.get(`turn:${n}`)
  if (i) {
    t.root.className = `turn ${i.who}${i.open && running ? ' now' : ''}`
    t.time.textContent = clock(i.t - start())
    t.name.textContent = i.who === 'tutor' ? tutor() : 'You'
    t.wait.textContent = i.wait === null ? '' : i.wait < 0.25 ? 'at once' : `after ${i.wait.toFixed(1)} s`
    if (t.said.textContent !== i.text) t.said.textContent = i.text
    t.play.hidden = running || !head()?.sound
  }
  const inside = [...items.values()]
    .filter((x) => (x.type === 'did' || x.type === 'mark') && x.turn === n)
    .sort((a, b) => (a.type === b.type ? a.t - b.t : a.type === 'did' ? -1 : 1))
  const nodes = inside.map((x) => partNode(x))
  const same = nodes.length === t.did.children.length && nodes.every((x, k) => t.did.children[k] === x)
  if (!same) t.did.replaceChildren(...nodes)
}

function beforeNode() {
  const did = el('ul', 'did')
  const root = el('div', 'before', null, did)
  return { root, did }
}

function turnNode(n) {
  const time = el('time')
  const name = el('b')
  const wait = el('span', 'quiet')
  const play = el('button', 'play', 'Listen')
  play.type = 'button'
  play.hidden = true
  play.onclick = () => listen(n, play)
  const said = el('p', 'said')
  said.lang = 'de'
  const did = el('ul', 'did')
  const root = el('article', 'turn', null, time,
    el('div', '', null, el('p', 'who', null, name, wait, play), said, did))
  root.id = `turn-${n}`
  return { root, time, name, wait, play, said, did }
}

const ICONS = { look: 'search' }

function partNode(i) {
  const old = parts.get(i.id)
  if (old?.of === i) return old.node
  const node = old?.node ?? el('li')
  const wasOpen = node.querySelector('details')?.open
  if (i.type === 'mark') {
    node.className = `mark ${i.level}`
    node.replaceChildren(el('b', '', i.title), ...(i.detail ? [el('span', '', i.detail)] : []))
  } else {
    node.className = i.state
    const what = el('span', 'what', i.title)
    const why = [i.why, i.silent ? `no note to ${tutor()}: ${i.silent.replaceAll('{tutor}', tutor())}` : '']
      .filter(Boolean).join(' · ')
    const line = [what, ...(why ? [el('span', 'why', `  ${why}`)] : [])]
    if (i.text) {
      const box = el('details', '', null, el('summary', '', null, ...line), el('pre', '', i.text))
      box.open = Boolean(wasOpen)
      node.replaceChildren(icon(ICONS[i.icon] ?? i.icon), box)
    } else {
      node.replaceChildren(icon(ICONS[i.icon] ?? i.icon), el('span', '', null, ...line))
    }
  }
  parts.set(i.id, { of: i, node })
  return node
}

// Follows the newest words, unless the reader has scrolled away from them.
function lastTurn() {
  const n = Math.max(...turns.keys())
  return turns.get(n)?.root
}
function atNewest() {
  if (page() !== 'call' || $('call').dataset.tab === 'checks') return false
  const last = turns.size ? lastTurn() : null
  return !last || last.getBoundingClientRect().top < innerHeight
}
function toNewest(follow) {
  $('newest').hidden = true
  if (!follow) return scrollTo(0, 0)
  const last = turns.size ? lastTurn() : null
  if (!last) return
  const below = last.getBoundingClientRect().bottom - (innerHeight - Math.min(140, innerHeight / 5))
  if (below > 0) scrollBy(0, below)
}
$('newest').onclick = () => toNewest(true)
addEventListener('scroll', () => {
  $('newest').hidden = !running || atNewest()
}, { passive: true })

function goTo(n) {
  if ($('call').dataset.tab === 'checks') setTab('talk')
  const node = (turns.get(n) ?? turns.get(-1))?.root
  if (!node) return
  node.scrollIntoView({ block: 'center' })
  node.classList.remove('found')
  void node.offsetWidth
  node.classList.add('found')
}

// ---- What needs a look -----------------------------------------------------------------------------

function drawMarks() {
  const marks = ofType('mark').sort((a, b) => (running ? b.t - a.t : a.t - b.t))
  $('look').hidden = marks.length === 0
  $('marks').replaceChildren(...marks.map((m) => {
    const button = el('button', m.level, null, el('time', '', clock(m.t - start())),
      el('span', '', null, el('b', '', m.title), ...(m.detail ? [el('span', '', m.detail)] : [])))
    button.type = 'button'
    button.onclick = () => goTo(m.turn)
    const li = el('li', '', null, button)
    return li
  }))
  $('tab-count').textContent = marks.length ? `(${marks.length})` : ''
}

// ---- The checks --------------------------------------------------------------------------------------

const GROUPS = [
  ['Right choices?', [['talk', 'Taking turns'], ['teach', 'Teaching'],
    ['rules', 'Following the rules'], ['opinion', 'Second opinion']]],
  ['Does everything work?', [['line', 'Connection'], ['sound', 'Sound and face'],
    ['inside', 'Behind the scenes']]],
]
const SAID = { ok: 'Right', look: 'To look at', bad: 'Wrong', blind: 'Not checked', broken: 'Not checked',
  open: 'Nothing yet', unused: 'Not needed' }
const COLOUR = { ok: 'ok', look: 'look-mark', bad: 'bad', blind: 'faint', broken: 'bad', open: 'edge',
  unused: 'edge' }
const groups = new Map() // group -> its nodes
const checks = new Map() // check -> its node and what it shows

function drawChecks() {
  if (!groups.size) {
    for (const [title, inside] of GROUPS) {
      $('groups').append(el('h2', '', title))
      for (const [id, name] of inside) {
        const result = el('span')
        const list = el('ul')
        const root = el('details', 'group', null, el('summary', '', null, el('b', '', name), result), list)
        const g = { root, result, list }
        groups.set(id, g)
        $('groups').append(root)
      }
    }
  }
  const all = ofType('check')
  for (const [id, g] of groups) {
    const mine = all.filter((c) => c.group === id)
    g.list.replaceChildren(...mine.map(checkNode))
    const count = (state) => mine.filter((c) => c.state === state).length
    const bad = count('bad') + count('broken')
    const look = count('look')
    const blind = count('blind')
    const right = count('ok')
    g.result.className = bad ? 'is-bad' : look ? 'is-look' : right ? 'is-ok' : ''
    g.result.textContent = bad ? `${bad} wrong${look ? `, ${look} to look at` : ''}`
      : look ? `${look} to look at`
        : right ? (blind ? `${right} right, ${blind} not checked` : 'all right')
          : blind ? 'not checked'
            : mine.every((c) => c.state === 'unused') ? (mine[0]?.says ?? '').toLowerCase() : 'nothing yet'
  }
}

function checkNode(c) {
  const old = checks.get(c.check)
  if (old?.of === c) return old.node
  const node = old?.node ?? el('li')
  const open = Boolean(node.querySelector('.about'))
  node.className = `check ${c.state}`
  const name = el('button', '', c.title)
  name.type = 'button'
  name.title = 'What is checked?'
  const box = el('div', '', null, el('p', '', null, name, el('span', 'sr', `: ${SAID[c.state]}`)))
  if (c.says) box.append(el('p', 'says', c.says))
  const explain = () => box.append(el('p', 'about', c.about))
  if (open) explain()
  name.onclick = () => {
    const there = box.querySelector('.about')
    if (there) there.remove()
    else explain()
  }
  node.replaceChildren(icon(c.state === 'broken' ? 'blind' : c.state, COLOUR[c.state]), box)
  checks.set(c.check, { of: c, node })
  return node
}

$('judge').onchange = async (e) => {
  const r = await fetch('/watch/judge', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ on: e.target.checked }) }).catch(() => null)
  if (r?.ok) about = await r.json()
  e.target.checked = Boolean(about?.judge)
}

// ---- Who spoke when --------------------------------------------------------------------------------------

const WINDOW = 60 // seconds, while the call runs
const canvas = $('lanes')
const pen = canvas.getContext('2d')
let colours = {}
let hits = []

function readColours() {
  const style = getComputedStyle(document.documentElement)
  colours = Object.fromEntries(['ink', 'soft', 'faint', 'line', 'paper', 'tutor', 'you', 'look-mark', 'bad']
    .map((k) => [k, style.getPropertyValue(`--${k}`).trim()]))
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { readColours(); drawLanes() })

function drawLanes() {
  const width = canvas.clientWidth
  const height = canvas.clientHeight
  if (!width || !head()) return
  const dense = devicePixelRatio || 1
  if (canvas.width !== Math.round(width * dense)) {
    canvas.width = Math.round(width * dense)
    canvas.height = Math.round(height * dense)
  }
  pen.setTransform(dense, 0, 0, dense, 0, 0)
  pen.clearRect(0, 0, width, height)
  const c = head()
  const t = now()
  const live = running && c.state !== 'over'
  const left = 58
  const from = live ? Math.max(c.start, t - WINDOW) : c.start
  const to = live ? from + WINDOW : Math.max(c.start + 1, c.start + c.long)
  const x = (at) => left + (width - left - 8) * (at - from) / (to - from)
  hits = []

  pen.font = '12px system-ui, sans-serif'
  pen.textBaseline = 'middle'
  // The time, in steps that leave room.
  const step = [10, 30, 60, 120, 300, 600].find((s) => (width - left) * s / (to - from) > 56) ?? 1200
  pen.textAlign = 'center'
  for (let at = Math.ceil((from - c.start) / step) * step; at <= to - c.start; at += step) {
    const px = x(c.start + at)
    pen.fillStyle = colours.line
    pen.fillRect(Math.round(px), 18, 1, 46)
    pen.fillStyle = colours.faint
    if (px < width - 14) pen.fillText(clock(at), px, 76)
  }
  // Two rows with their names.
  pen.textAlign = 'left'
  const rows = { tutor: 30, learner: 53 }
  pen.fillStyle = colours.soft
  pen.fillText(c.tutor ?? 'Tutor', 0, rows.tutor)
  pen.fillText('You', 0, rows.learner)
  const spoken = { tutor: 0, learner: 0 }
  for (const v of ofType('voice')) {
    const end = v.to ?? t
    spoken[v.who] += end - v.at
    if (end < from || v.at > to) continue
    const a = Math.max(left, x(v.at))
    const w = Math.max(3, x(end) - a)
    pen.fillStyle = v.who === 'tutor' ? colours.tutor : colours.you
    pen.beginPath()
    pen.roundRect(a, rows[v.who] - 7, w, 14, Math.min(4, w / 2))
    pen.fill()
    hits.push({ a, b: a + w, y: rows[v.who], at: v.at,
      says: `${v.who === 'tutor' ? tutor() : 'You'}: ${clock(v.at - c.start)}, ${(end - v.at).toFixed(1)} s` })
  }
  // And above them what needs a look: a diamond is wrong, a dot to be looked at.
  for (const m of ofType('mark')) {
    if (m.t < from || m.t > to) continue
    const px = Math.max(left + 5, x(m.t))
    pen.save()
    pen.translate(px, 8)
    pen.fillStyle = m.level === 'bad' ? colours.bad : colours['look-mark']
    pen.strokeStyle = colours.paper
    pen.lineWidth = 2
    pen.beginPath()
    if (m.level === 'bad') { pen.rotate(Math.PI / 4); pen.rect(-4, -4, 8, 8) } else pen.arc(0, 0, 4.5, 0, 7)
    pen.stroke()
    pen.fill()
    pen.restore()
    hits.push({ a: px - 7, b: px + 7, y: 8, turn: m.turn, says: m.title })
  }
  const sum = Math.max(1, spoken.tutor + spoken.learner)
  const label = `Who spoke when. ${tutor()}: ${Math.round(100 * spoken.tutor / sum)} percent of the talking, you: ${Math.round(100 * spoken.learner / sum)} percent.`
  if (canvas.getAttribute('aria-label') !== label) canvas.setAttribute('aria-label', label)
}

function under(e) {
  const box = canvas.getBoundingClientRect()
  const px = e.clientX - box.left
  const py = e.clientY - box.top
  return hits.filter((h) => px >= h.a - 3 && px <= h.b + 3 && Math.abs(py - h.y) < 13).at(-1)
}
canvas.addEventListener('pointermove', (e) => {
  const h = under(e)
  const tip = $('tip')
  tip.hidden = !h
  canvas.style.cursor = h ? 'pointer' : 'default'
  if (!h) return
  tip.textContent = h.says
  const half = tip.offsetWidth / 2
  tip.style.left = `${Math.min(canvas.clientWidth - half, Math.max(half, (h.a + h.b) / 2))}px`
})
canvas.addEventListener('pointerleave', () => { $('tip').hidden = true })
canvas.addEventListener('click', (e) => {
  const h = under(e)
  if (!h) return
  if (h.turn !== undefined) return goTo(h.turn)
  const near = ofType('turn').filter((t) => t.t <= h.at + 2).at(-1)
  if (near) goTo(near.n)
})

// ---- To listen to it again ----------------------------------------------------------------------------------

let sound = null
let playing = null

function stopSound() {
  sound?.pause()
  sound = null
  if (playing) playing.textContent = 'Listen'
  playing = null
}

function listen(n, button) {
  const again = playing === button
  stopSound()
  if (again) return
  const turn = items.get(`turn:${n}`)
  const next = items.get(`turn:${n + 1}`)
  // His words come ahead of his voice, the learner's some time after it.
  const from = turn.who === 'tutor' ? turn.t - 0.3 : turn.t - 2.5
  const to = turn.who === 'tutor' ? Math.max(turn.last + 3, next ? next.t - 1 : 0) : turn.last + 0.7
  sound = new Audio(`/watch/calls/${shown}/sound?start=${from.toFixed(2)}&end=${to.toFixed(2)}`)
  playing = button
  button.textContent = 'Stop'
  sound.onended = sound.onerror = stopSound
  sound.play().catch(stopSound)
}

// ---- Which page -------------------------------------------------------------------------------------------------

function page() {
  if (location.hash === '#list') return 'list'
  return shown || wanted() ? 'call' : 'idle'
}

function drawPage() {
  const which = page()
  for (const id of ['call', 'idle', 'list']) $(id).hidden = id !== which
  $('strip').hidden = $('tabs').hidden = which !== 'call'
  $('to-now').setAttribute('aria-current', String(which !== 'list' && !wanted()))
  $('to-list').setAttribute('aria-current', String(which === 'list' || Boolean(wanted())))
  $('to-now').textContent = running && !wanted() ? 'This call' : 'Now'
  $('judge').checked = Boolean(about?.judge)
  const tools = $('tools')
  tools.replaceChildren()
  if (which === 'call' && shown) {
    const report = el('a', '', 'Report')
    report.href = `/watch/calls/${shown}/summary`
    const raw = el('a', '', 'Raw log')
    raw.href = `/watch/calls/${shown}/events`
    report.target = raw.target = '_blank'
    const copy = el('button', '', 'Copy report')
    copy.type = 'button'
    copy.onclick = async () => {
      const text = await (await fetch(report.href)).text()
      await navigator.clipboard.writeText(text)
      copy.textContent = 'Copied'
      setTimeout(() => { copy.textContent = 'Copy report' }, 1500)
    }
    tools.append(copy, report, raw)
  }
  for (const n of turns.keys()) drawTurn(n)
  drawMarks()
  if (which === 'idle') drawIdle()
  if (which === 'list') drawList()
  drawState()
  fitTop()
}

function setTab(tab) {
  $('call').dataset.tab = tab
  $('tab-talk').setAttribute('aria-selected', String(tab === 'talk'))
  $('tab-checks').setAttribute('aria-selected', String(tab === 'checks'))
}
$('tab-talk').onclick = () => { setTab('talk'); toNewest(running) }
$('tab-checks').onclick = () => { setTab('checks'); scrollTo(0, 0) }
$('to-now').onclick = () => {
  if (location.hash) location.hash = ''
  else if (head()?.state === 'cut') { shown = null; clear(); drawPage() }
}
$('to-list').onclick = () => { location.hash = 'list' }
addEventListener('hashchange', () => {
  if (location.hash === '#list') return drawPage()
  if (wanted() !== shown || !wanted()) { shown = null; clear(); connect() }
  drawPage()
})

function fitTop() {
  document.documentElement.style.setProperty('--top', `${document.querySelector('.top').offsetHeight}px`)
}
addEventListener('resize', () => { fitTop(); drawLanes() })

// ---- Before a call: is everything ready? ----------------------------------------------------------------------------

let ready = null
let asking = false

async function askReady() {
  if (asking) return
  asking = true
  ready = null
  drawIdle()
  try {
    ready = await (await fetch('/watch/ready')).json()
  } catch { ready = [] }
  asking = false
  if (page() === 'idle') { drawIdle(); drawState() }
}

function drawIdle() {
  if (ready === null && !asking) return void askReady()
  const inside = []
  if (about?.missed) {
    const note = el('p', 'note', `A call started ${ago(about.missed.ago)} ago, but it is not watched: its account is not in ADMIN_USER_IDS. The account: `)
    note.append(el('code', '', about.missed.account))
    inside.push(note)
  }
  inside.push(el('h2', '', 'Is everything ready?'))
  const list = el('ul', 'ready')
  for (const r of ready ?? []) {
    list.append(el('li', '', null, icon(r.state, COLOUR[r.state]),
      el('div', '', null, el('p', '', r.title), el('p', '', r.says))))
  }
  if (about) {
    const here = about.last !== null
    list.append(el('li', '', null, icon(here ? 'ok' : 'blind', here ? 'ok' : 'faint'), el('div', '', null,
      el('p', '', 'The app talks to this server'),
      el('p', '', here ? `Last ${ago(about.last.ago)} ago`
        : 'Not yet. Open the app: it asks its server at the start. If nothing changes here, it uses another server.'))))
  }
  if (ready === null) list.replaceChildren(el('li', 'quiet', 'Looking …'))
  inside.push(list, el('h2', '', 'How it works'), el('p', '',
    'Start a call in the app. This page shows it by itself: what is said, what the app does in between and why, and whether each choice was right.'))
  $('idle').replaceChildren(...inside)
}

// ---- Earlier calls ---------------------------------------------------------------------------------------------------------

async function drawList() {
  let calls = []
  try {
    calls = (await (await fetch('/watch/calls')).json()).calls
  } catch { /* the state line says so */ }
  if (page() !== 'list') return
  if (!calls.length) return $('list').replaceChildren(el('p', 'quiet', 'No calls yet.'))
  const body = el('tbody')
  const today = new Date().toDateString()
  for (const c of calls) {
    const at = c.began ? new Date(c.began) : null
    const day = !at ? c.call.slice(0, 10) : at.toDateString() === today ? 'Today'
      : at.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
    const time = at ? at.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : ''
    const result = el('td')
    if (c.bad) result.append(el('span', 'bad', many(c.bad, 'problem')))
    if (c.bad && c.look) result.append(', ')
    if (c.look) result.append(el('span', 'look', `${c.look} to look at`))
    if (c.state === 'cut' && !c.running) result.replaceChildren(el('span', 'bad', 'server stopped'))
    else if (!c.bad && !c.look) result.append(c.running ? 'running' : c.state === 'refused' ? 'not started' : 'all right')
    const open = el('a', '', `${day}, ${time}`)
    open.href = `#call=${c.call}`
    const row = el('tr', 'row', null, el('td', '', null, open), el('td', '', c.tutor ?? ''),
      el('td', 'less', c.level ?? ''), el('td', '', c.long ? `${clock(c.long)} min` : ''), result,
      el('td', 'less', c.usd ? cents(c.usd) : ''))
    row.onclick = () => { location.hash = `call=${c.call}` }
    body.append(row)
  }
  const names = el('tr')
  for (const [name, less] of [['When'], ['Tutor'], ['Level', 1], ['Length'], ['Result'], ['Cost', 1]]) {
    names.append(el('th', less ? 'less' : '', name))
  }
  $('list').replaceChildren(el('table', '', null, el('thead', '', null, names), body))
}

// ---- The key ------------------------------------------------------------------------------------------------------------------

function door(says = '') {
  source?.close()
  clearTimeout(quiet)
  $('app').hidden = true
  $('door').hidden = false
  $('door-says').textContent = says
  $('key').focus()
}

async function open(key) {
  const r = await fetch('/watch/key', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key }) }).catch(() => null)
  if (r?.ok) return begin()
  door(r?.status === 429 ? 'Too many tries. Please wait a minute.'
    : r?.status === 401 ? 'This key is not right.' : 'The server does not answer.')
}
$('door').onsubmit = (e) => { e.preventDefault(); open($('key').value) }

async function begin() {
  const r = await fetch('/watch/calls').catch(() => null)
  if (!r || r.status === 401) return door(r ? '' : 'The server does not answer.')
  about = (await r.json()).about
  $('door').hidden = true
  $('app').hidden = false
  readColours()
  setTab('talk')
  connect()
  drawPage()
}

// The time runs on between two messages.
let drawn = 0
function tick(at) {
  if (running && at - drawn > 66 && !$('app').hidden) {
    drawn = at
    drawLanes()
    if (head()) $('subline').textContent = lost ? $('subline').textContent : facts(head())
  } else if (!running && at - drawn > 1000) {
    drawn = at
    drawLanes()
  }
  requestAnimationFrame(tick)
}
requestAnimationFrame(tick)

// The local starter opens the page with the key behind the #, which no server sees.
const given = new URLSearchParams(location.hash.slice(1)).get('key')
if (given) {
  history.replaceState(null, '', '/watch')
  open(given)
} else {
  begin()
}
