---
title: Chat
group: Using SprigCast
order: 6
summary: Twitch, YouTube and Kick chat in one panel, and on your stream.
keywords: twitch chat, youtube chat, kick chat, chat overlay
opens: screen:live
---

The **Chat** panel mixes Twitch, YouTube and Kick in one place. Twitch and Kick need only the channel name.

YouTube chat is read with YouTube's own API, so it needs your YouTube sign-in (Settings › Going Live › Destinations), and it is read only while you're live. Every SprigCast shares one daily YouTube limit. When it runs out, the panel says so and YouTube chat comes back at midnight Pacific time. A quiet chat is read a little less often, so a line there can show up to 20 seconds late.

![The Chat panel with messages from several platforms](placeholder)

## Reply

You can reply on Twitch right from the panel.

## Slash commands

Type a mod command in the send box, such as `/clear`, `/ban name`, `/timeout name 10m` or `/slow 30`. SprigCast runs it with each site's own moderation tools, so it never shows up in chat as words. Each site allows different commands:

- **Twitch:** /ban, /unban, /timeout, /untimeout, /clear, /slow, /slowoff, /followers, /followersoff, /subscribers, /subscribersoff, /emoteonly, /emoteonlyoff, /shield, /shieldoff, /announce, /shoutout, /mod, /unmod, /vip, /unvip, /raid, /marker
- **Kick:** /ban, /unban, /timeout, /untimeout
- **YouTube:** /ban, /timeout, /mod, /unmod (unban in YouTube Studio)

When you send to all chats, a site that can't run a command says so at the top of the panel. To send words that start with a slash, type two slashes: `//shrug` sends `/shrug`. On Twitch, /announce, /mod and /vip need you to sign in to Twitch once more.

## Hide an account

Hide an account, such as a bot, and its messages stay out of the panel and out of chat on your stream.

## Chat on stream

Add a **chat** source to a bloom (or better, to a sprig you reuse) to show chat on your stream.

## Gifts, follows and alerts

SprigCast shows chat messages. For alerts, redeems and gifts, let a tool such as Streamer.bot handle them and call SprigCast's [API](https://sprigcast.slothbloom.com/api/streamerbot).

## Auto Mod's ladder and moderator commands

With **Warn First, Then Time Out** on (Auto Mod → Repeat Offenders), a chatter's first match is warned, the next is timed out for 1 minute, then 10 minutes, then banned, and the line is deleted each time. A day without a match starts them over. Spam bots are still banned at once.

**Scam Links** checks every link in chat against a free list of phishing sites (Phishing.Database). SprigCast downloads the list about once a day, only while this filter is on, and checks links on your computer, so nothing from your chat is sent anywhere. Big everyday sites such as YouTube, Twitch and Discord are never flagged.

A filter can have its own action instead (Hide on Stream, Warn, Delete, Timeout or Ban) and its own warning words. A filter with its own action always does that, and its matches don't climb the ladder.

Your moderators can type these in chat on any place SprigCast reads:

- `!permit name` lets that chatter past every Auto Mod rule for 60 seconds, so they can post a link.
- `!nuke word` counts the lines of the last few minutes with that word and asks the moderator to type it once more. Then everyone who typed it is timed out for 1 minute and those lines leave chat.
- `!warn name reason` warns that chatter.
- `!lock` makes Twitch chat followers-only for 10 minutes. `!unlock` ends it early.

Every action by SprigCast, you or a moderator is kept in the moderation log on your computer.

## Hate raids, Offline Lock and Mod Notes

**Hate Raids** (off until you turn it on): when the same line comes from 5 different first-time chatters within a minute, SprigCast turns Twitch's Shield Mode on, keeps those lines off your stream and bans the accounts the platform says are new. Older accounts are left alone, and so is everyone on Kick, which doesn't say how old an account is. Shield Mode goes off again 10 minutes after the last one. Each ban can be undone in Recent Bans. Real newcomers typing together are left alone: nothing counts for 5 minutes after a raid lands, a `!command` never counts, and neither does a line you or a moderator just said.

**Offline Lock** (off until you turn it on): 5 minutes after your stream ends, SprigCast turns Twitch's Shield Mode on, and off again when you go live. It works while SprigCast is open.

**Mod Notes** are your own notes on a chatter, one per place. They stay on your computer.

## Follow floods

Follow bots sometimes follow a channel by the dozen in a few seconds. SprigCast spots this on its own: when 15 follows come from one place within 30 seconds, the follows after that play no alerts, add nothing to follow goals and get no Chat Bot thank-you. The few that came before the flood was spotted still go through. A flood ends after 5 minutes with no more fast follows. Follows that come one at a time in between are real viewers, so they go through as usual.

For 3 minutes after a raid, a burst of follows never counts as a flood, because raiders often follow together.

In **Auto Mod → Follow Floods** you can change the numbers and turn on two more steps for Twitch (both off unless you turn them on):

- **Shield Mode while it lasts:** SprigCast turns Twitch's Shield Mode on when a flood starts and off again when it ends. It only turns it off if SprigCast turned it on.
- **Remove the new accounts:** each flood account made in the last 30 days is blocked, which also takes it off your followers. Older accounts are left alone, since they're likely real viewers who followed at the same moment.
