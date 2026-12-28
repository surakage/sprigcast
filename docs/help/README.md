# SprigCast help

One Markdown file per help topic. These files are the single source for:

- the in-app help (Help → Search Help, F1: the files ship inside SprigCast and are searched offline), and
- the guide and help search on https://sprigcast.slothbloom.com (the website syncs this folder).

The file name is the page's address: `sound.md` is https://sprigcast.slothbloom.com/guide/sound.

## Front matter

```
---
title: Sound                      # page title
group: Using SprigCast            # Start here, Using SprigCast or Help
order: 5                          # place in the guide
summary: One plain sentence.      # under 140 characters; search results show it
keywords: audio, mic, mixer       # extra words people search for, comma-separated
opens: settings:Stream            # optional: where the app's Go There button jumps
---
```

`opens` is one of `settings:<Settings tab>` (General, Look, Stream, Video, Recording,
Connections), `tool:rewards`, `tool:chat-bot`, `tool:ai`, `tool:sound`, `tool:audio-split`, `tool:optimize`, `tool:garden-check`, `tool:loudness`,
`screen:live` or `screen:build`.

Links to other help pages and the website use full `https://sprigcast.slothbloom.com/...` addresses.
Pictures marked `(placeholder)` aren't shown yet.

`terms.json` maps words from other apps (scene, source, remux) to SprigCast's names (bloom, sprig, repot),
so a search for either finds the same page.
