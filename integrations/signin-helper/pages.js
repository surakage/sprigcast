// The public pages at signin.slothbloom.com: the home page, the privacy policy and the terms. Google's
// OAuth verification needs a home page and a privacy policy on SprigCast's own domain, both open without
// signing in. Keep them true to what the app does: the YouTube calls live in
// src/sprigcast/output/service_signin.py and src/sprigcast/output/stream_details.py.

import { LOGO } from "./logo.js";

export const UPDATED = "January 1, 2027";
// People are always sent to the website, never to GitHub (user, 2026-11-25). /source links to the code (GPL).
const SITE = "https://sprigcast.slothbloom.com";
const SOURCE = `${SITE}/source`;
const CONTACT = "https://discord.gg/fgMD33XrhM";

const STYLE = `
:root { color-scheme: dark; --bg: #0c1812; --bg2: #10211a; --card: #142a20; --card2: #183226; --line: #22402f;
  --text: #ecf5ef; --dim: #a7bfb0; --faint: #7d9787; --mint: #4fd88f; --mint-dark: #0c1812; }
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.65 "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, sans-serif;
  -webkit-font-smoothing: antialiased; }
a { color: var(--mint); text-decoration: none; }
a:hover { text-decoration: underline; }
p, li { color: var(--dim); }
strong { color: var(--text); font-weight: 600; }
code { color: var(--text); background: var(--card2); border: 1px solid var(--line); border-radius: 6px;
  padding: 1px 6px; font-size: .88em; overflow-wrap: anywhere; }
.wrap { max-width: 1200px; margin: 0 auto; padding-left: 32px; padding-right: 32px; }

/* Top bar */
.top { position: sticky; top: 0; z-index: 10; background: rgba(12, 24, 18, .86); backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line); }
.top .wrap { display: flex; align-items: center; gap: 24px; height: 64px; }
.brand { display: flex; align-items: center; gap: 10px; color: var(--text); font-weight: 700; font-size: 1.1rem; }
.brand:hover { text-decoration: none; }
.brand svg { width: 32px; height: 32px; }
.top nav { margin-left: auto; display: flex; align-items: center; gap: 24px; }
.top nav a { color: var(--dim); font-size: .95rem; }
.top nav a:hover, .top nav a.on { color: var(--text); text-decoration: none; }

/* Buttons */
.btn { display: inline-flex; align-items: center; gap: 8px; padding: 11px 20px; border-radius: 999px;
  font-weight: 600; font-size: .98rem; border: 1px solid var(--line); color: var(--text); background: var(--card); }
.btn:hover { text-decoration: none; border-color: var(--mint); }
.btn .glyph { width: 18px; height: 18px; flex: none; }
.icon { flex: none; }
.btn.main { background: var(--mint); border-color: var(--mint); color: var(--mint-dark); }
.btn.main:hover { filter: brightness(1.08); }
.top .btn { padding: 7px 16px; font-size: .9rem; }
.top nav a.btn.main { color: var(--mint-dark); }

/* Home */
.hero { background: radial-gradient(900px 420px at 78% 30%, rgba(79, 216, 143, .14), transparent 70%), var(--bg); }
.hero .wrap { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 48px; align-items: center;
  padding-top: 88px; padding-bottom: 88px; }
.eyebrow { display: inline-block; color: var(--mint); font-weight: 600; font-size: .85rem; letter-spacing: .08em;
  text-transform: uppercase; margin: 0 0 16px; }
.hero h1 { font-size: clamp(2.2rem, 4.6vw, 3.6rem); line-height: 1.08; letter-spacing: -.02em; margin: 0 0 20px; }
.hero p.sub { font-size: 1.2rem; max-width: 560px; margin: 0 0 32px; }
.actions { display: flex; flex-wrap: wrap; gap: 12px; }
.meta { margin: 24px 0 0; font-size: .9rem; color: var(--faint); }
.art { display: flex; justify-content: center; }
.art svg { width: min(320px, 100%); height: auto; filter: drop-shadow(0 24px 60px rgba(79, 216, 143, .22)); }
section { padding: 72px 0; border-top: 1px solid var(--line); }
section.alt { background: var(--bg2); }
.head { max-width: 680px; margin-bottom: 36px; }
.head h2 { font-size: 1.9rem; line-height: 1.2; letter-spacing: -.01em; margin: 0 0 12px; }
.head p { font-size: 1.08rem; margin: 0; }
.grid { display: grid; gap: 20px; }
.grid.four { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.grid.two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.tile { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 24px; }
.tile h3 { font-size: 1.08rem; margin: 16px 0 8px; }
.tile p { margin: 0; font-size: .97rem; }
.tile .where, .head .where { margin-top: 14px; font-size: .88rem; color: var(--faint); }
.icon { width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center;
  background: rgba(79, 216, 143, .12); color: var(--mint); }
.icon svg { width: 22px; height: 22px; }
.never { margin-top: 20px; display: flex; gap: 16px; align-items: flex-start; background: var(--card);
  border: 1px solid var(--line); border-radius: 16px; padding: 20px 24px; }
.never p { margin: 0; }

/* Policy pages */
.pagehead { padding: 64px 0 40px; border-bottom: 1px solid var(--line);
  background: radial-gradient(700px 260px at 85% 0%, rgba(79, 216, 143, .10), transparent 70%), var(--bg); }
.pagehead h1 { font-size: clamp(2rem, 4vw, 2.8rem); letter-spacing: -.02em; margin: 0 0 8px; line-height: 1.15; }
.pagehead p { margin: 0; max-width: 720px; font-size: 1.05rem; }
.pagehead .date { display: inline-block; margin-top: 16px; font-size: .85rem; color: var(--faint); }
.doc { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 64px; align-items: start; padding-top: 48px;
  padding-bottom: 72px; }
.doc aside { position: sticky; top: 96px; border-left: 1px solid var(--line); padding-left: 16px; font-size: .92rem; }
.doc aside p { margin: 0 0 10px; color: var(--faint); font-size: .78rem; font-weight: 600; letter-spacing: .08em;
  text-transform: uppercase; }
.doc aside a { display: block; padding: 5px 0; color: var(--dim); }
.doc aside a:hover { color: var(--mint); text-decoration: none; }
.doc article { max-width: 820px; }
.doc article > :first-child { margin-top: 0; }
.doc h2 { font-size: 1.4rem; margin: 48px 0 12px; padding-top: 4px; scroll-margin-top: 88px; }
.doc h3 { font-size: 1.06rem; margin: 28px 0 6px; color: var(--text); }
.doc ul { padding-left: 22px; }
.doc li { margin: 6px 0; }
.summary { background: var(--card); border: 1px solid var(--line); border-radius: 16px; padding: 8px 24px; }

/* Footer */
footer { border-top: 1px solid var(--line); background: var(--bg2); }
footer .wrap { display: grid; grid-template-columns: minmax(0, 2fr) repeat(2, minmax(0, 1fr)); gap: 32px;
  padding-top: 48px; padding-bottom: 32px; }
footer h4 { margin: 0 0 12px; font-size: .8rem; letter-spacing: .08em; text-transform: uppercase; color: var(--faint); }
footer a { display: block; color: var(--dim); padding: 3px 0; font-size: .95rem; }
footer a:hover { color: var(--text); text-decoration: none; }
footer p { margin: 12px 0 0; font-size: .92rem; max-width: 360px; }
.legal { border-top: 1px solid var(--line); }
.legal .wrap { display: block; padding-top: 18px; padding-bottom: 24px; }
.legal p { margin: 0; max-width: none; font-size: .82rem; color: var(--faint); }

@media (max-width: 980px) {
  .grid.four { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .doc { grid-template-columns: 1fr; gap: 24px; }
  .doc aside { position: static; }
}
@media (max-width: 760px) {
  .wrap { padding-left: 16px; padding-right: 16px; }
  .top nav a:not(.btn) { display: none; }
  .hero .wrap { grid-template-columns: 1fr; padding-top: 48px; padding-bottom: 56px; }
  .art { order: -1; justify-content: flex-start; }
  .art svg { width: 120px; }
  section { padding: 48px 0; }
  .grid.four, .grid.two, footer .wrap { grid-template-columns: 1fr; }
}
`;

const logo = (size) => LOGO.replace('width="72" height="72"', `width="${size}" height="${size}"`);

const ICONS = {
  scenes: '<path d="M4 5h16v11H4z"/><path d="M8 20h8M12 16v4"/><path d="M8 9h4v3H8z"/>',
  multi: '<circle cx="5" cy="12" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="19" cy="12" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 12h10M7 11l10-5M7 13l10 5"/>',
  canvas: '<rect x="3" y="6" width="11" height="8" rx="1.5"/><rect x="16" y="4" width="5" height="16" rx="1.5"/>',
  light: '<path d="M12 3c-4 4-6 7-6 10a6 6 0 0 0 12 0c0-3-2-6-6-10z"/><path d="M12 21v-7"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3M15 8l2 2"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13 7l4 4"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
};
const icon = (name) => `<span class="icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
  stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name]}</svg></span>`;

const slug = (text) => text.toLowerCase().replace(/<[^>]+>/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

// A policy page: a heading band, then the text with a contents list down the side on wide screens.
function policy(title, intro, body) {
  const heads = [];
  const marked = body.replace(/<h2>(.*?)<\/h2>/g, (_, text) => {
    heads.push([slug(text), text]);
    return `<h2 id="${slug(text)}">${text}</h2>`;
  });
  const links = heads.map(([id, text]) => `<a href="#${id}">${text}</a>`).join("\n");
  return `<div class="pagehead"><div class="wrap"><h1>${title}</h1><p>${intro}</p>
<span class="date">Last updated ${UPDATED}</span></div></div>
<div class="wrap doc"><aside><p>On this page</p>
${links}
</aside><article>${marked}</article></div>`;
}

function page(title, path, body) {
  const on = (href) => (href === path ? ' class="on"' : "");
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title}</title>
<meta name="description" content="SprigCast is a free, open-source streaming and recording app for Windows.">
<meta name="theme-color" content="#0c1812">
<style>${STYLE}</style>
</head>
<body>
<header class="top"><div class="wrap">
  <a class="brand" href="/">${logo(32)}SprigCast</a>
  <nav>
    <a href="/privacy"${on("/privacy")}>Privacy</a>
    <a href="/terms"${on("/terms")}>Terms</a>
    <a href="${SITE}">Website</a>
    <a class="btn main" href="${SITE}">Download</a>
  </nav>
</div></header>
<main>
${body}
</main>
<footer>
  <div class="wrap">
    <div><a class="brand" href="/">${logo(32)}SprigCast</a>
      <p>Free, open-source streaming and recording for Windows. Made by
      <a href="https://slothbloom.com" style="display:inline">Sloth Bloom</a>.</p></div>
    <div><h4>Product</h4><a href="${SITE}">Download</a><a href="${SOURCE}">Source code</a>
      <a href="${CONTACT}">Contact and support</a></div>
    <div><h4>Legal</h4><a href="/privacy">Privacy policy</a><a href="/terms">Terms</a>
      <a href="${SOURCE}">License (GPL-3.0)</a></div>
  </div>
  <div class="legal"><div class="wrap"><p>© 2026 Sloth Bloom. YouTube is a trademark of Google LLC. SprigCast isn't
  made or endorsed by Google, YouTube, Kick or Twitch.</p></div></div>
</footer>
</body>
</html>
`;
}

export const HOME = page("SprigCast: free streaming and recording for Windows", "/", `
<div class="hero"><div class="wrap">
  <div>
    <p class="eyebrow">Free and open source</p>
    <h1>Go live everywhere, light on your PC.</h1>
    <p class="sub">SprigCast puts your camera, game, screen, pictures and sound into scenes, then streams them and
    records them on your PC. Easy to set up, with no accounts and no ads.</p>
    <div class="actions">
      <a class="btn main" href="${SITE}"><svg class="glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS.download}</svg>Download for Windows</a>
      <a class="btn" href="${SOURCE}">View source code</a>
    </div>
    <p class="meta">Windows 10 and 11 · 64-bit · GPL-3.0</p>
  </div>
  <div class="art">${logo(320)}</div>
</div></div>

<section><div class="wrap">
  <div class="head"><h2>Everything a stream needs</h2>
  <p>Built for streamers who want it simple and smooth, from a fast gaming PC to an older laptop.</p></div>
  <div class="grid four">
    <div class="tile">${icon("scenes")}<h3>Scenes and sources</h3><p>Cameras, games, windows, pictures, video,
    sound and overlays, arranged the way you like.</p></div>
    <div class="tile">${icon("multi")}<h3>Stream everywhere</h3><p>YouTube, Twitch, Kick and more at the same time,
    from one app.</p></div>
    <div class="tile">${icon("canvas")}<h3>Horizontal and vertical</h3><p>A wide canvas and a tall one side by
    side, for regular streams and phone viewers.</p></div>
    <div class="tile">${icon("light")}<h3>Light on your PC</h3><p>Uses your graphics card to encode, and anything
    you're not using goes to sleep.</p></div>
  </div>
</div></section>

<section class="alt"><div class="wrap">
  <div class="head"><h2>Signing in with YouTube</h2>
  <p>Signing in is optional. You can always paste your stream key instead. If you sign in with Google, SprigCast
  uses your YouTube account for the features below, and only the ones you turn on.</p></div>
  <div class="grid two">
    <div class="tile">${icon("key")}<h3>Fill in your stream key</h3>
    <p>Sign in reads your channel name and finds your reusable stream key. If you don't have one, SprigCast makes one
    called "SprigCast". The key and the sign-in are kept on your computer, encrypted by your system's keychain.</p>
    <p class="where">In SprigCast: Settings → Stream → YouTube → Sign in</p></div>
    <div class="tile">${icon("edit")}<h3>Set your stream details</h3>
    <p>Set your stream's title, description, privacy, start time, category, tags and thumbnail. SprigCast reads your
    live or upcoming YouTube stream, saves your changes when you press Save, and makes a new upcoming stream on your
    key if there isn't one. It uses the same sign-in, which stays on your computer until you press Sign out.</p>
    <p class="where">In SprigCast: Live → Destinations → Details</p></div>
  </div>
  <p>With the same sign-in, SprigCast can also show and moderate your live chat, send your chat bot's lines, run
  polls, show new subscribers on stream and take viewers' video requests. The <a href="/privacy">privacy policy</a>
  lists each one.</p>
  <div class="never">${icon("shield")}<p><strong>What SprigCast never does.</strong> It never uploads or deletes
  videos, reads your comments under videos or your private messages, or touches other Google services. Your YouTube
  data goes only between your computer or phone and YouTube, unless you link it to a SprigCast account (see SprigCast accounts in the privacy policy). Read the <a href="/privacy">privacy policy</a>.</p></div>
</div></section>

<section><div class="wrap">
  <div class="head"><h2>Signing in with TikTok</h2>
  <p>Signing in is optional. If you sign in with TikTok, SprigCast reads your display name and username to show
  which TikTok account is connected to your TikTok place. The sign-in stays on your computer, encrypted by your system's keychain,
  until you press Sign out.</p>
  <p class="where">In SprigCast: Settings → Stream → TikTok → Sign in</p></div>
  <div class="never">${icon("shield")}<p><strong>What SprigCast never does.</strong> It never posts, reads your
  videos, comments or messages, or sees your TikTok password. Your TikTok data goes only between your computer and TikTok, unless you link it to a SprigCast account (see SprigCast accounts in the privacy policy).
  Read the <a href="/privacy">privacy policy</a>.</p></div>
</div></section>
`);

export const PRIVACY = page("Privacy policy · SprigCast", "/privacy", policy("Privacy policy",
  `This policy covers SprigCast, the streaming and recording app for Windows, Mac and Linux, and its sign-in helper at
  signin.slothbloom.com. SprigCast is made by Sloth Bloom.`, `
<h2>The short version</h2>
<ul class="summary">
  <li>SprigCast runs on your computer. There are no ads, analytics or tracking. A SprigCast account is optional, and
  SprigCast works the same without one.</li>
  <li>We don't sell, rent or share your data, and we don't use it for advertising or to train AI models.</li>
  <li>Your YouTube and TikTok data goes only between your computer (or, for YouTube, your phone) and that service. We don't keep a copy of it, except the sealed account details listed under SprigCast accounts if you make one.</li>
  <li>Your sign-in is encrypted on your computer by your system's keychain and always sent over HTTPS. Sign out
  deletes it.</li>
</ul>

<h2>Signing in with Google (YouTube)</h2>
<p>Signing in with YouTube is optional. SprigCast asks Google for one permission, "Manage your YouTube account"
(<code>https://www.googleapis.com/auth/youtube</code>), and uses it only for what's below. To sign in, open
<strong>Settings → Stream</strong>, pick or add a YouTube place and press <strong>Sign in</strong>.</p>

<h2>Google user data we access</h2>
<p>SprigCast reads or changes these, on your own channel only, and only for the features you turn on:</p>
<ul>
  <li><strong>Your channel name</strong>, to show which account you signed in with.</li>
  <li><strong>Your live stream keys and broadcasts</strong>, to find a reusable stream key. If you have none,
  SprigCast makes one called "SprigCast" (or "SprigCast Vertical" for a vertical destination).</li>
  <li><strong>Your live and upcoming streams</strong>: the title, description, privacy, start time, category, tags
  and thumbnail you set, shown when you open Stream details and saved when you press Save. If you don't have an
  upcoming stream, SprigCast makes one when you press Save and connects it to your stream key. While you're live
  it also reads your stream's viewer count and video details.</li>
  <li><strong>A thumbnail you pick</strong>, uploaded to your stream when you press Save.</li>
  <li><strong>Live chat on your own live streams</strong>: SprigCast reads the chat so you can see it, sends the
  lines you and your chat bot write, deletes chat lines you or your chat bot's rules remove, and runs YouTube polls
  you start. The SprigCast phone app uses the same YouTube sign-in to read your live chat while you go live from your
  phone.</li>
  <li><strong>Chat moderation on your own channel</strong>: timeouts, bans and unbans, and adding or removing
  moderators, when you or your chat bot's rules ask for them.</li>
  <li><strong>Your newest public subscribers</strong>, to show subscriber alerts on stream.</li>
  <li><strong>Video Requests</strong>: when a viewer links a YouTube video, SprigCast looks up its title and
  length, and it reads the backup playlist you choose.</li>
  <li><strong>Sign-in tokens</strong> that Google gives SprigCast, so it can make the calls above.</li>
</ul>
<p>SprigCast doesn't upload or delete videos, read comments under videos, private messages or analytics, see
your Google password or email address, or use any other Google service. It doesn't make aggregated or anonymized
data from your Google data.</p>
<p><strong>Viewers' YouTube details.</strong> For chat bot points, levels and games, SprigCast keeps the YouTube
channel id and display name of viewers who chat, on the streamer's computer only. They're refreshed or deleted
every 30 days, and the streamer can delete a viewer's data at any time. The streamer's own moderation records
(notes, the moderation log, the ignore list) and quotes they save may keep a viewer's name until the streamer
deletes them. They're never sent to us.</p>

<h2>How we use Google user data</h2>
<p>Only to provide the features you can see in SprigCast: showing which channel is signed in, filling in your
stream key, showing and saving your stream's details, showing and moderating your live chat, your chat bot,
polls, subscriber alerts and Video Requests. Changes to your channel are made only by your own action or by chat
bot rules you set. Your Google data is never used for advertising, profiling, analytics, selling, lending
decisions or training AI or machine learning models.</p>

<h2>Sharing and transfer</h2>
<p>We don't sell, rent, share or transfer your Google user data, raw or aggregated, to anyone. It goes only
between your computer or phone and Google's YouTube API. No person at Sloth Bloom can see it.</p>
<p>The one thing that passes through our servers is the last step of signing in. Google gives each app a secret
that mustn't ship inside the app, so that step goes through SprigCast's sign-in helper at signin.slothbloom.com,
which adds the secret and passes Google's answer straight back to your computer. The helper doesn't store or log your
sign-in code, tokens or any YouTube data. It looks at your IP address only to allow at most 10 sign-ins a minute
from one address, and doesn't keep it. It runs on Cloudflare, which carries the connection like any website host
does.</p>

<h2>How we protect your data</h2>
<p>Your Google and TikTok sign-in tokens and stream keys are sensitive, so SprigCast protects them like this:</p>
<ul>
  <li><strong>Encrypted on your computer.</strong> Tokens and stream keys are stored only in your system's
  keychain: Windows Credential Manager (encrypted with Windows Data Protection, DPAPI), the macOS Keychain, or the
  Linux keyring (Secret Service), or your phone's secure storage (the Android Keystore or the iPhone Keychain). Each is
  tied to your own account, so other users and other devices can't read them. They're never written to SprigCast's settings files or logs.</li>
  <li><strong>Encrypted in transit.</strong> Every call to Google, YouTube and the sign-in helper uses HTTPS (TLS).
  Signing in uses OAuth 2.0 with PKCE, and Google's answer comes back to a one-time address on your own computer
  (127.0.0.1) that's open only while you sign in.</li>
  <li><strong>Hidden in logs and reports.</strong> SprigCast's logs and problem reports hide stream keys, tokens
  and passwords before anything is written or sent.</li>
  <li><strong>No copies on our servers</strong> unless you make a SprigCast account (below). The sign-in helper stores
  and logs nothing, and the app's Google client secret is kept as an encrypted secret on the helper, never inside
  the app.</li>
  <li><strong>Least access.</strong> SprigCast asks for one YouTube permission and uses it only for the features
  listed above that you turn on.</li>
</ul>
<p>If you find a security problem, please tell us through the contact below and we'll fix it as fast as we
can.</p>

<h2>Retention and deletion</h2>
<ul>
  <li><strong>On your computer:</strong> sign-in tokens and stream keys are kept until you press <strong>Sign out</strong>
  (Settings → Stream → YouTube or TikTok) or remove the place. The title and other details you type stay in SprigCast's
  settings until you change them or uninstall.</li>
  <li><strong>On our servers:</strong> nothing, unless you make a SprigCast account. Then we keep only what
  "SprigCast accounts" below lists, until you delete the account.</li>
  <li><strong>Sign out</strong> deletes the tokens from your computer or phone. On the computer it also asks Google to
  cancel them, which signs SprigCast out of YouTube on your phone too. Stream keys you've
  already filled in keep working until you remove them.</li>
  <li><strong>Uninstalling</strong> on Windows deletes every key and token SprigCast saved in Credential Manager, and
  "Also delete my SprigCast data" removes the rest.</li>
  <li>On Mac and Linux, press <strong>Sign out</strong> before you remove SprigCast, or delete the "SprigCast"
  entries in Keychain Access or your keyring.</li>
  <li>You can also remove SprigCast at any time from your Google Account's
  <a href="https://myaccount.google.com/connections">third-party connections</a> page
  (<a href="https://security.google.com/settings/security/permissions">security settings</a>).</li>
</ul>

<h2>Google API Services User Data Policy</h2>
<p>SprigCast's use and transfer of information received from Google APIs to any other app will adhere to the
<a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data
Policy</a>, including the Limited Use requirements.</p>
<p>SprigCast uses YouTube API Services. By signing in with YouTube, you agree to the
<a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a>. Google's handling of your data is covered
by the <a href="https://policies.google.com/privacy">Google Privacy Policy</a>.</p>

<h2>Signing in with TikTok</h2>
<p>Signing in with TikTok is optional. SprigCast asks TikTok for two permissions: your basic profile info
(<code>user.info.basic</code>: avatar and display name) and your profile information (<code>user.info.profile</code>:
username, profile link and verified badge). To sign in, open <strong>Settings → Stream</strong>, pick or add a TikTok
place and press <strong>Sign in</strong>.</p>

<h2>TikTok user data we access</h2>
<ul>
  <li><strong>Your display name and username</strong>, to show which TikTok account is connected to your TikTok
  place. SprigCast asks TikTok for these two fields only, plus your profile picture address if you link TikTok to a SprigCast account; never your bio or profile stats.</li>
  <li><strong>The ID TikTok makes for SprigCast</strong> (open ID), to recognize the same account if you sign in
  again.</li>
  <li><strong>Sign-in tokens</strong> that TikTok gives SprigCast, so it can read the details above.</li>
</ul>
<p>SprigCast doesn't post, read or delete videos, read comments, messages, followers or analytics, or see your TikTok
password, email address or phone number.</p>

<h2>How we use and share TikTok user data</h2>
<p>Only to show which TikTok account is connected in SprigCast, and, if you link it, to sign you in to your SprigCast account. It's read when you press Sign in. We don't sell,
rent, share or transfer your TikTok data to anyone, and never use it for advertising, profiling, analytics or
training AI or machine learning models. It goes only between your computer and TikTok, unless you link it to a SprigCast account (see SprigCast accounts below). The last step of signing in goes
through the sign-in helper, which adds SprigCast's TikTok client secret and passes TikTok's answer straight back to
your computer without storing or logging it.</p>
<p>Your TikTok tokens are protected and deleted the same way as your Google ones (see below): stored only in your
system's keychain, sent only over HTTPS, hidden from logs and reports, and kept until you press
<strong>Sign out</strong> (which deletes them and asks TikTok to cancel them), remove the place or uninstall. You can
also remove SprigCast in the TikTok app under Settings and privacy → Security → Manage app permissions. Using TikTok
with SprigCast is also covered by TikTok's <a href="https://www.tiktok.com/legal/terms-of-service">Terms of
Service</a> and <a href="https://www.tiktok.com/legal/privacy-policy">Privacy Policy</a>.</p>

<h2>Other services</h2>
<p>Kick and Twitch sign-ins work the same way: they're optional, the tokens stay on your PC, and they're used only
for the features you sign in for, such as your stream key and stream details, and writing in your chat or timing out
and banning an account there when you choose to. Chat from YouTube and Twitch is read with only your channel
name, with no sign-in. Kick chat comes through Kick's official API by way of SprigCast's chat relay
(kickchat.slothbloom.com): it passes a channel's public chat on as it arrives and keeps none of it.</p>

<h2>Signing in with Discord (paid extras)</h2>
<p>SprigCast is free. A few optional extras cost us money to run (SlothBloom AI and Harvest), so they come with a
monthly SlothBloom membership on Ko-fi. To unlock them, you sign in with Discord in SprigCast. SprigCast asks Discord
for two permissions: who you are (your Discord user ID) and your roles in the SprigCast Discord server, where Ko-fi
gives each membership tier its role. The sign-in helper checks those roles and hands SprigCast a signed pass naming
the extras you have, good for one day. The pass holds only your Discord user ID, the extras and when it runs out:
no name, email or payment details. We don't store your roles or the pass, and payments stay with Ko-fi. The Discord
sign-in stays on your PC like the others, and <strong>Sign out</strong> deletes it.</p>

<h2>Linking a Discord channel (Discord plugin)</h2>
<p>SprigCast's Discord plugin can post your going-live message, chat (chat messages from your stream, with the chatters' names), clips and screenshots in channels of your own
Discord server. Its <strong>Connect</strong> button asks Discord for one permission, <code>webhook.incoming</code>:
Discord shows its own page where you pick the server and channel, and makes a webhook there. The sign-in helper passes
that webhook's address back to SprigCast and keeps nothing; it isn't logged. SprigCast keeps the address encrypted on
your PC (never in a backup) and throws the Discord sign-in away. To stop it, delete the webhook in the channel's
settings (Integrations › Webhooks). What the plugin posts is then on Discord, under Discord's own privacy policy
(<a href="https://discord.com/privacy">https://discord.com/privacy</a>).</p>

<h2>Signing in as a viewer (SprigCast phone app)</h2>
<p>In the SprigCast phone app, viewers can sign in with Twitch or Kick to play a streamer's Critter Catch from their
phone: catch critters, pick a partner, use the shop. The app asks Twitch for no extra permissions (just who you are),
and Kick for <code>user:read</code>. The app sends that sign-in to the sign-in helper once. The helper asks that service
who you are (your user ID and display name), checks the sign-in was made for SprigCast's own app, and hands back a
signed pass good for one day. The pass holds only your place and user ID, your display name and when it runs out. The
sign-in helper stores and logs nothing: not your sign-in, not the pass, not your name. Kick's answer for
<code>user:read</code> can include your email address; the helper ignores it. Signing in with Kick, and each renewal of
that sign-in, also passes through the helper, which stores neither. Your IP address is used only to limit how often
one address can sign in or connect, and is never stored. Your sign-in stays on your phone,
and <strong>Sign Out</strong> in the app deletes it.</p>
<p>When you play, the streamer's channel helper (extension.slothbloom.com) keeps what the game needs, filed under your
place and user ID (for example <code>kick:678</code>), only for streamers who turned on sharing with the app: your
display name, your caught critters and partner, your points and level, your items, and your last few actions until the
streamer's SprigCast takes them (answers are kept 5 minutes). The same data lives in that streamer's SprigCast on their
computer. A channel's data is deleted when its SprigCast sends nothing for 30 days. YouTube and Kick viewers' data is
deleted when the streamer turns sharing off; Twitch viewers' data stays while the streamer's Twitch extension is in
use, because the extension uses the same store. <strong>Delete My Data</strong> in the app deletes yours from a streamer's
channel helper at once, and nothing new is stored there unless you play in that channel again; it also asks that
streamer's SprigCast to delete its copy (your points, level, partner, critters, items and game records). The
streamer's own moderation records, such as bans, warnings and their Ignore List, stay with the streamer, and chat
messages you sent stay on Twitch, YouTube or Kick under those services' own rules. Nothing about you is logged or sold, and it is shared with no one except that streamer's SprigCast.</p>

<h2>SprigCast accounts (optional)</h2>
<p>SprigCast works without an account. If you make one, it lets you sign in on another computer and bring your
settings with you. You must be 13 or older to make an account (or older where your local law requires).</p>
<p><strong>What we keep</strong></p>
<ul>
  <li>A random account ID, the date you made the account, the last day you used it, and the display name you
  choose.</li>
  <li>For each sign-in you link (Twitch, YouTube, Kick, TikTok or Discord): the platform's name for it, your user or
  channel ID on that platform, your display name there, and the address of your public profile picture there. We
  refresh the name and picture address each time you sign in, and we delete them if they haven't been refreshed in 30
  days. We keep the ID while your account exists. For YouTube, this reuses the sign-in you already give SprigCast for
  streaming; no other Google permission is asked for.</li>
  <li>A profile picture, if you upload one. SprigCast resizes it and removes any hidden details such as location
  data before it's sent, and we keep only that copy. It's shown only to you in SprigCast.</li>
  <li>Settings backups, if you turn them on: your blooms, sprig layouts, plugin settings and Look, with the name of
  the computer each backup came from, when it was made and how many blooms and plugins it holds. We keep the last 3
  backups, up to 256 KB each.</li>
  <li>A phone backup, if you turn it on in the SprigCast phone app: the phone app's own setup. It's encrypted like
  your other backups, it's at most 64 KB, and we keep one per account. It never holds keys, sign-ins or pictures.</li>
  <li>Devices and last use: for each place you're signed in, what kind of device it is (PC, Mac, Linux, Android or
  iPhone) and the last day it was used. The device kind is encrypted. We never keep the device's model or name.
  Signing a device out, or Sign Out Everywhere, removes it from your list. A note with no details, saying only that it
  was signed out and when, is kept for up to 30 days so that device can clear its own sign-ins.</li>
  <li>If you turn on two-step sign-in: the authenticator secret, and your recovery codes in a form that can't be
  turned back into the codes.</li>
</ul>
<p><strong>What we never keep:</strong> stream keys, sign-in tokens for any platform, AI keys, recordings or other
media files, chat logs, your email address or your birthday. Your platform sign-ins stay in your computer's system
keychain, as before.</p>
<p><strong>How it's used:</strong> only to run your account: to sign you in, show your name and picture, and restore
your settings. We don't sell it, share it, use it for ads or use it to train AI. Data from YouTube is used under the
<a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a> and the
<a href="https://policies.google.com/privacy">Google Privacy Policy</a>.</p>
<p><strong>How it's protected and where:</strong> on Cloudflare (Workers and D1) at account.slothbloom.com, always
over HTTPS. Everything in your account is encrypted with its own key, and that key is locked with another one that is
kept apart from the database. Sign-ins are found by a one-way code, so your platform IDs aren't stored in readable
form either. We keep no logs of requests or of what you send.</p>
<p><strong>Your choices</strong></p>
<ul>
  <li><strong>Download My Data</strong> gives you a copy of everything in your account as a JSON file.</li>
  <li><strong>Remove Picture</strong> deletes your uploaded picture right away.</li>
  <li><strong>Delete Account</strong> deletes your account, linked sign-ins, picture, backups, phone backup, devices
  list and recovery codes right away when you enter your two-step code or signed in within the last 15 minutes.
  Otherwise it's deleted 24 hours later, and until then any device signed in to it can press <strong>Keep My
  Account</strong> to cancel. After deletion, Cloudflare's database recovery copies are gone within 30 days, and we
  never restore from them for any other reason. An account nobody has used for 2 years is deleted the same way.</li>
  <li>You can also ask us to delete your account without the app, at
  <a href="https://sprigcast.slothbloom.com/delete-account">sprigcast.slothbloom.com/delete-account</a>.</li>
  <li>You can unlink a sign-in, turn two-step sign-in on or off, and Sign Out Everywhere. You can also remove
  SprigCast's Google access at <a href="https://myaccount.google.com/permissions">myaccount.google.com/permissions</a>.</li>
</ul>

<h2>Other things SprigCast sends</h2>
<ul>
  <li><strong>Your streams</strong> go to the services you add, using their stream keys.</li>
  <li><strong>Update check:</strong> SprigCast asks GitHub for the newest version number.</li>
  <li><strong>Problem reports:</strong> only when you press Send report. A report holds your note and, if you
  leave it ticked, SprigCast's logs and PC details with stream keys, tokens, passwords, email addresses, your
  user name and your PC's name hidden, and a random install ID (it isn't tied to you or your PC; Settings shows
  it, so you can ask us to delete your reports). Reports are kept for 30 days to fix bugs and then deleted.</li>
  <li><strong>Automatic logs:</strong> only if you turn on "Share logs automatically" (it's off unless you do).
  SprigCast then sends its log after a crash, after an import where something didn't carry over, and after each
  stream of a minute or more, along with your PC's details (processor, graphics card, memory, screens) and your
  SprigCast version. Stream keys, tokens, passwords, email addresses, your name, your PC's name, file paths with
  your name, and chat messages are removed first, and nothing from your Google, YouTube, TikTok, Twitch or Kick
  accounts is included. Each upload carries a random install ID that isn't linked to you or your PC. Uploads are
  kept for 30 days to fix bugs and then deleted. Nothing is sent while you're live. Turn it off any time in
  Settings → General → Logs. To have your uploads deleted sooner, post the install ID shown there in #help on the
  SprigCast Discord.</li>
</ul>

<h2>Cookies</h2>
<p>SprigCast and these pages don't use cookies or similar tracking.</p>

<h2>Children</h2>
<p>SprigCast isn't aimed at children under 13 and doesn't knowingly collect anything from them.</p>

<h2>Changes</h2>
<p>If this policy changes, the new version will be posted here with a new date.</p>

<h2>Contact</h2>
<p>Questions or requests about your data: ask in #help on <a href="${CONTACT}">the SprigCast Discord</a>, or use
the support email shown on the Google sign-in screen.</p>
`));

export const TERMS = page("Terms · SprigCast", "/terms", policy("Terms",
  "The terms for using SprigCast and its sign-in helper.", `
<h2>License</h2>
<p>SprigCast is free, open-source software under the
<a href="${SOURCE}">GNU General Public License v3</a>. You can use, change and share it under that
license. It comes with no warranty: use it at your own risk.</p>

<h2>Your content</h2>
<p>You're responsible for what you stream and record, and for following the rules of the services you stream to,
including the <a href="https://www.youtube.com/t/terms">YouTube Terms of Service</a> and TikTok's
<a href="https://www.tiktok.com/legal/terms-of-service">Terms of Service</a> and
<a href="https://www.tiktok.com/community-guidelines">Community Guidelines</a>.</p>
<p>SprigCast isn't made, endorsed or sponsored by Google, YouTube or TikTok. Their names are trademarks of their
owners.</p>

<h2>The sign-in helper</h2>
<p>The sign-in helper at signin.slothbloom.com is there only for SprigCast's own sign-ins. Please don't use it for
anything else.</p>

<h2>Privacy</h2>
<p>How SprigCast handles your data is in the <a href="/privacy">privacy policy</a>.</p>
`));

export const PAGES = { "/": HOME, "/privacy": PRIVACY, "/terms": TERMS };

export function servePage(request, path) {
  const html = PAGES[path];
  if (!html) return null;
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method not allowed", { status: 405, headers: { allow: "GET, HEAD" } });
  }
  return new Response(request.method === "HEAD" ? null : html, {
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "public, max-age=3600",
      "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
      "x-content-type-options": "nosniff",
      "referrer-policy": "no-referrer",
    },
  });
}
