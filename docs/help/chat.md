---
title: Chat
group: Using SprigCast
order: 6
summary: Twitch, YouTube and Kick chat in one panel, and on your stream.
keywords: twitch chat, youtube chat, kick chat, chat overlay
opens: screen:live
---

The **Chat** panel mixes Twitch, YouTube and Kick in one place. The channel name is all it needs: reading chat doesn't need a sign-in.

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

## Follow floods

Follow bots sometimes follow a channel by the dozen in a few seconds. SprigCast spots this on its own: when 15 follows come from one place within 30 seconds, the follows after that play no alerts, add nothing to follow goals and get no Chat Bot thank-you. The few that came before the flood was spotted still go through. A flood ends after 5 minutes with no more fast follows. Follows that come one at a time in between are real viewers, so they go through as usual.

For 3 minutes after a raid, a burst of follows never counts as a flood, because raiders often follow together.

In **Auto Mod → Follow Floods** you can change the numbers and turn on two more steps for Twitch (both off unless you turn them on):

- **Shield Mode while it lasts:** SprigCast turns Twitch's Shield Mode on when a flood starts and off again when it ends. It only turns it off if SprigCast turned it on.
- **Remove the new accounts:** each flood account made in the last 30 days is blocked, which also takes it off your followers. Older accounts are left alone, since they're likely real viewers who followed at the same moment.
