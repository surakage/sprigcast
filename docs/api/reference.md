# SprigCast API reference

<!-- Written by `python -m sprigcast.control.spec` from the actions in the code. Don't edit by hand:
     tests/test_control_spec.py fails when this page is behind. -->

Every action, field, answer, event and error, as SprigCast itself describes them. The same description, for programs, is [protocol.json](protocol.json); a running SprigCast also answers it as `app.protocol` and at `http://127.0.0.1:<port>/api/protocol.json`. How to connect and how messages look: [the control API](../control-api.md). Naming, versions and errors: [conventions](conventions.md).

API version 0 (preview).

Each action lists its fields (what you send) and, where it looks something up, its answer (what comes back in `result`). An action that changes something answers with what it changed. Field names are shown as SprigCast declares them; a snake_case field also takes its camelCase spelling.

## Contents

- [Actions](#actions)
  - **app**: [`app.actions`](#appactions), [`app.broadcast`](#appbroadcast), [`app.checkUpdates`](#appcheckupdates), [`app.info`](#appinfo), [`app.optimize`](#appoptimize), [`app.protocol`](#appprotocol), [`app.stats`](#appstats), [`plugins.list`](#pluginslist), [`plugins.simulate`](#pluginssimulate), [`plugins.simulations`](#pluginssimulations)
  - **audioSplit**: [`audioSplit.addApp`](#audiosplitaddapp), [`audioSplit.get`](#audiosplitget), [`audioSplit.removeApp`](#audiosplitremoveapp), [`audioSplit.set`](#audiosplitset), [`audioSplit.setChannel`](#audiosplitsetchannel), [`audioSplit.toggle`](#audiosplittoggle)
  - **automod**: [`automod.addDefaults`](#automodadddefaults), [`automod.bans`](#automodbans), [`automod.get`](#automodget), [`automod.set`](#automodset), [`automod.test`](#automodtest), [`automod.unban`](#automodunban)
  - **bet**: [`bet.cancel`](#betcancel), [`bet.get`](#betget), [`bet.lock`](#betlock), [`bet.open`](#betopen), [`bet.settle`](#betsettle)
  - **blockedWord**: [`blockedWords.sync`](#blockedwordssync)
  - **bloom**: [`bloom.current`](#bloomcurrent), [`bloom.new`](#bloomnew), [`bloom.quickLayout`](#bloomquicklayout), [`bloom.remove`](#bloomremove), [`bloom.rename`](#bloomrename), [`bloom.show`](#bloomshow), [`bloom.startFromCanvas`](#bloomstartfromcanvas), [`blooms.list`](#bloomslist)
  - **camera**: [`camera.set`](#cameraset), [`camera.status`](#camerastatus), [`camera.toggle`](#cameratoggle)
  - **chat**: [`chat.announce`](#chatannounce), [`chat.ban`](#chatban), [`chat.checkNow`](#chatchecknow), [`chat.clear`](#chatclear), [`chat.delete`](#chatdelete), [`chat.modes.get`](#chatmodesget), [`chat.modes.set`](#chatmodesset), [`chat.pin`](#chatpin), [`chat.recent`](#chatrecent), [`chat.send`](#chatsend), [`chat.status`](#chatstatus), [`chat.timeout`](#chattimeout), [`chat.unban`](#chatunban), [`chat.unpin`](#chatunpin)
  - **chatbot**: [`chatbot.games`](#chatbotgames), [`chatbot.list`](#chatbotlist), [`chatbot.quotes`](#chatbotquotes), [`chatbot.raffle`](#chatbotraffle), [`chatbot.run`](#chatbotrun), [`chatbot.sap`](#chatbotsap), [`chatbot.saps`](#chatbotsaps), [`chatbot.stats`](#chatbotstats), [`chatbot.timers`](#chatbottimers), [`chatbot.try`](#chatbottry), [`chatbot.unfollows`](#chatbotunfollows)
  - **clip**: [`clip.save`](#clipsave), [`clips.set`](#clipsset), [`clips.status`](#clipsstatus)
  - **detail**: [`details.categories`](#detailscategories), [`details.get`](#detailsget), [`details.set`](#detailsset)
  - **edit**: [`edit.redo`](#editredo), [`edit.undo`](#editundo)
  - **filter**: [`filter.add`](#filteradd), [`filter.move`](#filtermove), [`filter.remove`](#filterremove), [`filter.set`](#filterset), [`filter.toggle`](#filtertoggle), [`filters.kinds`](#filterskinds), [`filters.list`](#filterslist), [`filters.share`](#filtersshare)
  - **freeze**: [`freeze.start`](#freezestart), [`freeze.stop`](#freezestop), [`freeze.toggle`](#freezetoggle)
  - **garden**: [`garden.new`](#gardennew), [`garden.switch`](#gardenswitch), [`gardens.list`](#gardenslist)
  - **giveaway**: [`giveaway.close`](#giveawayclose), [`giveaway.draw`](#giveawaydraw), [`giveaway.end`](#giveawayend), [`giveaway.get`](#giveawayget), [`giveaway.open`](#giveawayopen)
  - **group**: [`group.make`](#groupmake), [`group.ungroup`](#groupungroup)
  - **hang**: [`hang.start`](#hangstart), [`hang.stop`](#hangstop), [`hang.toggle`](#hangtoggle)
  - **hide**: [`hide.blackout`](#hideblackout), [`hide.pixelate`](#hidepixelate), [`hide.show`](#hideshow), [`hide.toggle`](#hidetoggle)
  - **hotkey**: [`hotkey.list`](#hotkeylist), [`hotkey.run`](#hotkeyrun)
  - **item**: [`item.add`](#itemadd), [`item.duplicate`](#itemduplicate), [`item.hide`](#itemhide), [`item.lock`](#itemlock), [`item.order`](#itemorder), [`item.place`](#itemplace), [`item.remove`](#itemremove), [`item.show`](#itemshow), [`item.status`](#itemstatus), [`item.swap`](#itemswap), [`item.toggle`](#itemtoggle), [`item.toggleLock`](#itemtogglelock), [`item.transition`](#itemtransition), [`items.list`](#itemslist)
  - **layout**: [`layout.get`](#layoutget)
  - **leafRecord**: [`leafRecord.list`](#leafrecordlist), [`leafRecord.sendSound`](#leafrecordsendsound), [`leafRecord.set`](#leafrecordset)
  - **media**: [`media.list`](#medialist), [`media.loop`](#medialoop), [`media.next`](#medianext), [`media.pause`](#mediapause), [`media.play`](#mediaplay), [`media.previous`](#mediaprevious), [`media.restart`](#mediarestart), [`media.seek`](#mediaseek), [`media.set`](#mediaset), [`media.shuffle`](#mediashuffle), [`media.status`](#mediastatus), [`media.stop`](#mediastop), [`media.toggle`](#mediatoggle), [`media.toggleLoop`](#mediatoggleloop)
  - **moderation**: [`moderation.channels`](#moderationchannels), [`moderation.held`](#moderationheld), [`moderation.needs`](#moderationneeds), [`moderation.suspicious`](#moderationsuspicious), [`moderation.unban`](#moderationunban), [`moderation.warn`](#moderationwarn)
  - **move**: [`move.camera`](#movecamera), [`move.play`](#moveplay), [`move.toggle`](#movetoggle), [`move.value`](#movevalue)
  - **path**: [`path.new`](#pathnew), [`path.switch`](#pathswitch), [`paths.list`](#pathslist)
  - **phone**: [`phone.addLeaf`](#phoneaddleaf), [`phone.away`](#phoneaway), [`phone.cameraKey`](#phonecamerakey), [`phone.cameras`](#phonecameras), [`phone.log`](#phonelog), [`phone.streamKeys`](#phonestreamkeys), [`phone.thumb`](#phonethumb), [`phone.update`](#phoneupdate)
  - **place**: [`place.set`](#placeset), [`place.start`](#placestart), [`place.stop`](#placestop), [`places.list`](#placeslist)
  - **point**: [`points.bigWins`](#pointsbigwins), [`points.games`](#pointsgames), [`points.get`](#pointsget), [`points.give`](#pointsgive), [`points.top`](#pointstop)
  - **poll**: [`poll.end`](#pollend), [`poll.start`](#pollstart), [`poll.status`](#pollstatus)
  - **prediction**: [`prediction.settle`](#predictionsettle), [`prediction.start`](#predictionstart)
  - **record**: [`record.chapter`](#recordchapter), [`record.pause`](#recordpause), [`record.resume`](#recordresume), [`record.start`](#recordstart), [`record.status`](#recordstatus), [`record.stop`](#recordstop), [`record.toggle`](#recordtoggle), [`record.toggle_pause`](#recordtoggle_pause)
  - **reward**: [`reward.pause`](#rewardpause), [`reward.resume`](#rewardresume), [`reward.toggle`](#rewardtoggle), [`rewards.list`](#rewardslist)
  - **roll**: [`roll.spin`](#rollspin)
  - **screenshot**: [`screenshot.take`](#screenshottake)
  - **shop**: [`shop.answer`](#shopanswer), [`shop.get`](#shopget), [`shop.set`](#shopset)
  - **sound**: [`sound.balance`](#soundbalance), [`sound.micFirst`](#soundmicfirst), [`sound.monitor`](#soundmonitor), [`sound.musicMode`](#soundmusicmode), [`sound.mute`](#soundmute), [`sound.toggle`](#soundtoggle), [`sound.type`](#soundtype), [`sound.vodSafe`](#soundvodsafe), [`sound.volume`](#soundvolume), [`sounds.list`](#soundslist)
  - **source**: [`source.get`](#sourceget), [`source.new`](#sourcenew), [`source.refresh`](#sourcerefresh), [`source.remove`](#sourceremove), [`source.rename`](#sourcerename), [`source.rotate`](#sourcerotate), [`source.set`](#sourceset), [`source.standBy`](#sourcestandby), [`sources.list`](#sourceslist)
  - **sprig**: [`sprig.addToBlooms`](#sprigaddtoblooms), [`sprig.copyForBloom`](#sprigcopyforbloom), [`sprig.join`](#sprigjoin), [`sprig.link`](#spriglink), [`sprig.remove`](#sprigremove), [`sprig.rename`](#sprigrename), [`sprig.state`](#sprigstate), [`sprig.unlink`](#sprigunlink), [`sprigs.list`](#sprigslist)
  - **sprout**: [`sprouts.list`](#sproutslist), [`sprouts.run`](#sproutsrun), [`sprouts.setValue`](#sproutssetvalue), [`sprouts.signal`](#sproutssignal), [`sprouts.stop`](#sproutsstop), [`sprouts.values`](#sproutsvalues)
  - **stream**: [`stream.marker`](#streammarker), [`stream.start`](#streamstart), [`stream.status`](#streamstatus), [`stream.stop`](#streamstop), [`stream.toggle`](#streamtoggle)
  - **transition**: [`transition.get`](#transitionget), [`transition.set`](#transitionset)
  - **twitch**: [`twitch.pin`](#twitchpin), [`twitch.unpin`](#twitchunpin)
  - **viewers**: [`viewers.counts`](#viewerscounts)
  - **youtube**: [`youtube.viewers`](#youtubeviewers)
- [Store plugin actions](#store-plugin-actions)
  - **[Acorn Toss](#acorn-toss)**: [`acorns.clear`](#acornsclear), [`acorns.get`](#acornsget), [`acorns.pause`](#acornspause), [`acorns.resume`](#acornsresume), [`acorns.special`](#acornsspecial), [`acorns.throw`](#acornsthrow), [`acorns.togglePause`](#acornstogglepause)
  - **[Ad Break Countdown](#ad-break-countdown)**: [`adbreak.get`](#adbreakget), [`adbreak.snooze`](#adbreaksnooze)
  - **[Alerts](#alerts)**: [`alerts.get`](#alertsget), [`alerts.pause`](#alertspause), [`alerts.play`](#alertsplay), [`alerts.resume`](#alertsresume), [`alerts.skip`](#alertsskip), [`alerts.test`](#alertstest)
  - **[Audio Visualizer](#audio-visualizer)**: [`visualizer.set`](#visualizerset)
  - **[Break & End Guard](#break--end-guard)**: [`break.end`](#breakend), [`break.get`](#breakget), [`break.later`](#breaklater), [`break.pause`](#breakpause), [`break.start`](#breakstart), [`end.in`](#endin), [`end.later`](#endlater), [`end.stop`](#endstop)
  - **[Canopy Quiz](#canopy-quiz)**: [`quiz.accept`](#quizaccept), [`quiz.answers`](#quizanswers), [`quiz.close`](#quizclose), [`quiz.end`](#quizend), [`quiz.get`](#quizget), [`quiz.nextRound`](#quiznextround), [`quiz.open`](#quizopen), [`quiz.pause`](#quizpause), [`quiz.reject`](#quizreject), [`quiz.resume`](#quizresume), [`quiz.skip`](#quizskip), [`quiz.start`](#quizstart), [`quiz.undo`](#quizundo)
  - **[Chat Walkers](#chat-walkers)**: [`walkers.clear`](#walkersclear), [`walkers.get`](#walkersget), [`walkers.house`](#walkershouse), [`walkers.royale`](#walkersroyale), [`walkers.teams`](#walkersteams), [`walkers.test`](#walkerstest), [`walkers.tourney`](#walkerstourney)
  - **[Chat Word Counter](#chat-word-counter)**: [`wordcount.add`](#wordcountadd), [`wordcount.get`](#wordcountget), [`wordcount.reset`](#wordcountreset)
  - **[Countdown](#countdown)**: [`countdown.add`](#countdownadd), [`countdown.get`](#countdownget), [`countdown.pause`](#countdownpause), [`countdown.reset`](#countdownreset), [`countdown.start`](#countdownstart), [`countdown.toggle`](#countdowntoggle)
  - **[Critter Battles](#critter-battles)**: [`battles.clear`](#battlesclear), [`battles.get`](#battlesget), [`battles.test`](#battlestest)
  - **[Critter Bingo](#critter-bingo)**: [`bingo.call`](#bingocall), [`bingo.get`](#bingoget), [`bingo.mark`](#bingomark), [`bingo.start`](#bingostart), [`bingo.stop`](#bingostop)
  - **[Critter Catch](#critter-catch)**: [`crittercatch.critter`](#crittercatchcritter), [`crittercatch.end`](#crittercatchend), [`crittercatch.get`](#crittercatchget), [`crittercatch.guide`](#crittercatchguide), [`crittercatch.keeper`](#crittercatchkeeper), [`crittercatch.keepers`](#crittercatchkeepers), [`crittercatch.pause`](#crittercatchpause), [`crittercatch.picture`](#crittercatchpicture), [`crittercatch.recap`](#crittercatchrecap), [`crittercatch.resetMonth`](#crittercatchresetmonth), [`crittercatch.resume`](#crittercatchresume), [`crittercatch.shop`](#crittercatchshop), [`crittercatch.spawn`](#crittercatchspawn)
  - **[Critter Faces](#critter-faces)**: [`faces.off`](#facesoff), [`faces.wear`](#faceswear)
  - **[Critter Memes](#critter-memes)**: [`memes.show`](#memesshow), [`memes.skip`](#memesskip)
  - **[Death Count](#death-count)**: [`deaths.add`](#deathsadd), [`deaths.get`](#deathsget), [`deaths.remove`](#deathsremove), [`deaths.reset`](#deathsreset), [`deaths.set`](#deathsset), [`deaths.show`](#deathsshow)
  - **[Discord](#discord)**: [`discord.get`](#discordget), [`discord.post`](#discordpost)
  - **[Doodle Patch](#doodle-patch)**: [`doodles.take_down`](#doodlestake_down)
  - **[Emote Wall](#emote-wall)**: [`emotes.burst`](#emotesburst), [`emotes.clear`](#emotesclear)
  - **[Fan Crown](#fan-crown)**: [`fancrown.get`](#fancrownget), [`fancrown.reset`](#fancrownreset), [`fancrown.resetMonth`](#fancrownresetmonth)
  - **[First Five](#first-five)**: [`firstfive.get`](#firstfiveget), [`firstfive.reset`](#firstfivereset), [`firstfive.resetMonth`](#firstfiveresetmonth)
  - **[Goal Tracker](#goal-tracker)**: [`goal.add`](#goaladd), [`goal.get`](#goalget), [`goal.set`](#goalset)
  - **[Hydration](#hydration)**: [`hydrate.get`](#hydrateget), [`hydrate.show`](#hydrateshow), [`hydrate.snooze`](#hydratesnooze)
  - **[Instant Replay](#instant-replay)**: [`replay.play`](#replayplay), [`replay.save`](#replaysave), [`replay.status`](#replaystatus), [`replay.stop`](#replaystop)
  - **[Letter Race](#letter-race)**: [`letterrace.get`](#letterraceget), [`letterrace.next`](#letterracenext), [`letterrace.start`](#letterracestart), [`letterrace.stop`](#letterracestop)
  - **[Live Count](#live-count)**: [`livecount.get`](#livecountget), [`livecount.set`](#livecountset)
  - **[Lucky Leaf Wheel](#lucky-leaf-wheel)**: [`wheel.get`](#wheelget)
  - **[Name Tag](#name-tag)**: [`nametag.show`](#nametagshow)
  - **[News Ticker](#news-ticker)**: [`ticker.add`](#tickeradd), [`ticker.get`](#tickerget), [`ticker.hide`](#tickerhide), [`ticker.remove`](#tickerremove), [`ticker.set`](#tickerset), [`ticker.show`](#tickershow), [`ticker.toggle`](#tickertoggle)
  - **[PNGtuber](#pngtuber)**: [`pngtuber.expression`](#pngtuberexpression), [`pngtuber.expressions`](#pngtuberexpressions), [`pngtuber.next`](#pngtubernext), [`pngtuber.outfit`](#pngtuberoutfit), [`pngtuber.outfits`](#pngtuberoutfits), [`pngtuber.react`](#pngtuberreact), [`pngtuber.reset`](#pngtuberreset)
  - **[Picture Peek](#picture-peek)**: [`picturepeek.get`](#picturepeekget), [`picturepeek.next`](#picturepeeknext), [`picturepeek.reveal`](#picturepeekreveal), [`picturepeek.start`](#picturepeekstart), [`picturepeek.stop`](#picturepeekstop)
  - **[Pinned Message](#pinned-message)**: [`pin.clear`](#pinclear), [`pin.get`](#pinget), [`pin.set`](#pinset)
  - **[Pond Cast](#pond-cast)**: [`pondcast.book`](#pondcastbook), [`pondcast.clear`](#pondcastclear), [`pondcast.get`](#pondcastget), [`pondcast.move`](#pondcastmove), [`pondcast.pause`](#pondcastpause), [`pondcast.resume`](#pondcastresume), [`pondcast.skip`](#pondcastskip), [`pondcast.tournament`](#pondcasttournament)
  - **[Random Clip Player](#random-clip-player)**: [`clips.get`](#clipsget), [`clips.next`](#clipsnext)
  - **[Roll Call](#roll-call)**: [`rollcall.get`](#rollcallget), [`rollcall.resetMonth`](#rollcallresetmonth)
  - **[Stream Timer](#stream-timer)**: [`timer.add`](#timeradd), [`timer.get`](#timerget), [`timer.pause`](#timerpause), [`timer.reset`](#timerreset), [`timer.start`](#timerstart), [`timer.toggle`](#timertoggle)
  - **[Streamer Punishments](#streamer-punishments)**: [`punish.add`](#punishadd), [`punish.clear`](#punishclear), [`punish.done`](#punishdone), [`punish.get`](#punishget), [`punish.next`](#punishnext), [`punish.off`](#punishoff), [`punish.resetMonth`](#punishresetmonth)
  - **[Text to Speech](#text-to-speech)**: [`tts.clear`](#ttsclear), [`tts.pause`](#ttspause), [`tts.resume`](#ttsresume), [`tts.say`](#ttssay), [`tts.skip`](#ttsskip)
  - **[Tier Vote](#tier-vote)**: [`tiervote.approve`](#tiervoteapprove), [`tiervote.ask`](#tiervoteask), [`tiervote.finish`](#tiervotefinish), [`tiervote.get`](#tiervoteget), [`tiervote.move`](#tiervotemove), [`tiervote.next`](#tiervotenext), [`tiervote.pause`](#tiervotepause), [`tiervote.pick`](#tiervotepick), [`tiervote.resume`](#tiervoteresume), [`tiervote.skip`](#tiervoteskip), [`tiervote.start`](#tiervotestart), [`tiervote.stop`](#tiervotestop)
  - **[Video Requests](#video-requests)**: [`vr.add`](#vradd), [`vr.clear`](#vrclear), [`vr.list`](#vrlist), [`vr.move`](#vrmove), [`vr.pause`](#vrpause), [`vr.playNow`](#vrplaynow), [`vr.remove`](#vrremove), [`vr.resume`](#vrresume), [`vr.skip`](#vrskip)
  - **[Voice Changer](#voice-changer)**: [`voice_changer.get`](#voice_changerget), [`voice_changer.switch`](#voice_changerswitch)
  - **[Word Bloom](#word-bloom)**: [`wordbloom.end`](#wordbloomend), [`wordbloom.get`](#wordbloomget), [`wordbloom.next`](#wordbloomnext), [`wordbloom.pause`](#wordbloompause), [`wordbloom.practice`](#wordbloompractice), [`wordbloom.restart`](#wordbloomrestart), [`wordbloom.resume`](#wordbloomresume), [`wordbloom.shuffle`](#wordbloomshuffle), [`wordbloom.start`](#wordbloomstart), [`wordbloom.startOver`](#wordbloomstartover)
  - **[community](#community)**: [`ignore.add`](#ignoreadd), [`ignore.get`](#ignoreget), [`ignore.remove`](#ignoreremove), [`ignore.set`](#ignoreset), [`queue.list`](#queuelist), [`queue.pause`](#queuepause), [`queue.resume`](#queueresume)
  - **[events](#events)**: [`events.test`](#eventstest)
  - **[now_playing](#now_playing)**: [`nowplaying.get`](#nowplayingget)
  - **[quick_looks](#quick_looks)**: [`look.blur`](#lookblur), [`look.flash`](#lookflash), [`look.shake`](#lookshake), [`look.stop`](#lookstop), [`look.tint`](#looktint)
  - **[voice_actions](#voice_actions)**: [`voice.list`](#voicelist), [`voice.set`](#voiceset), [`voice.stop`](#voicestop)
  - **[wheel_puzzle](#wheel_puzzle)**: [`wheel.call`](#wheelcall), [`wheel.end`](#wheelend), [`wheel.pause`](#wheelpause), [`wheel.resume`](#wheelresume), [`wheel.skip`](#wheelskip), [`wheel.spin`](#wheelspin), [`wheel.start`](#wheelstart)
- [Other names](#other-names)
- [Events](#events)
  - [every app](#every-app-events)
  - [bloom](#bloom-events)
  - [item](#item-events)
  - [sprig](#sprig-events)
  - [sound](#sound-events)
  - [filter](#filter-events)
  - [source](#source-events)
  - [output](#output-events)
  - [transition](#transition-events)
  - [media](#media-events)
  - [custom](#custom-events)
  - [plugin](#plugin-events)
  - [garden](#garden-events)
  - [path](#path-events)
  - [alert](#alert-events)
  - [meters](#meters-events)
  - [chat](#chat-events)
  - [phone](#phone-events)
- [Error codes](#error-codes)
- [Error reasons](#error-reasons)
- [Close codes](#close-codes)

## Actions

### app

#### `app.actions`

Every action with what it does and its fields (fields starting with ? are optional). *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `actions` | array | {do, about, fields} for every action, plugins' too |

```json
{"id": "1", "do": "app.actions"}
```

#### `app.broadcast`

Send your own event to every connected app.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `data` | yes | object | any object |

```json
{"id": "1", "do": "app.broadcast", "data": {}}
```

#### `app.checkUpdates`

Look for a newer SprigCast now, as Check for updates does. Answers available, version (the newer one, else null) and current. When one is out SprigCast shows its update pop-up too (while live or recording it waits until both are off).

```json
{"id": "1", "do": "app.checkUpdates"}
```

#### `app.info`

Version, API version, the shapes that are on, each canvas's size, event groups, features, and whether SprigCast itself is streaming or recording. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `app` | string | SprigCast |
| `version` | string | e.g. 0.5.0 |
| `build` | string | the name people see, e.g. Beta 0.5 test build 42 |
| `api` | integer | the API version |
| `preview` | boolean | true until the API settles |
| `shapes` | array | the shapes that are on: horizontal, vertical |
| `canvases` | array | {id, width, height, fps, enabled} for each shape |
| `events` | array | the event groups |
| `features` | array | every feature name (see Features) |
| `streaming` | boolean | SprigCast itself is sending a stream (not the channel live from a phone or another program) |
| `recording` | boolean | SprigCast is recording |

```json
{"id": "1", "do": "app.info"}
```

#### `app.optimize`

Open Optimize for this PC, as its button does: it checks the PC, then you pick what to apply. Answers at once (opened, or note why not); optimize.finished says what was applied when it closes. Not while live, recording or keeping clips.

```json
{"id": "1", "do": "app.optimize"}
```

#### `app.protocol`

The whole API described for programs: every action with typed fields (type, needed, default, range, words it takes), every event, error code, error reason and close code. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `app` | string | SprigCast |
| `actions` | array | this page, for programs (and more keys: see protocol.json) |

```json
{"id": "1", "do": "app.protocol"}
```

#### `app.stats`

Frames per second, render time and memory. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `activeFps` | number | frames per second now |
| `averageFrameRenderTime` | number | ms to draw a frame |
| `renderSkippedFrames` | integer | frames the drawing missed |
| `memoryUsage` | number | MB SprigCast uses |
| `cpuUsage` | number | % of the whole PC |
| `availableDiskSpace` | number | MB free where recordings go |
| `recordDirectory` | string | where recordings go |
| `helperRestarts` | integer | times SprigCast's helper programs restarted since it opened |

```json
{"id": "1", "do": "app.stats"}
```

#### `plugins.list`

The plugins that are added (enabled) and the store's others (not enabled), each with the actions it brings. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `plugins` | array | {id, plugin, name, version, enabled, actions} |

```json
{"id": "1", "do": "plugins.list"}
```

#### `plugins.simulate`

Show a made-up event on a plugin leaf, as right-click › Preview does: {"source", "simulation": "twitch:follow"}. Nothing is sent to a platform or chat and no count changes. A leaf no bloom on screen shows is refused (not_allowed, reason not_on_screen).

```json
{"id": "1", "do": "plugins.simulate"}
```

#### `plugins.simulations`

The made-up Twitch, YouTube and Kick events a plugin leaf's right-click › Preview offers: {"source"} answers {"simulations": [{"id", "label", "platform"}]}.

```json
{"id": "1", "do": "plugins.simulations"}
```

### audioSplit

#### `audioSplit.addApp`

Put an app in an App Split channel (out of any other): its sound plays there and only there. app is the program's name, e.g. Spotify.exe or Spotify.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `channel` | yes | `Music` \| `SFX` \| `TTS` \| `Voice` | Music, SFX, TTS or Voice |
| `app` | yes | string | the app's name (the app's name, e.g. Spotify.exe) |

```json
{"id": "1", "do": "audioSplit.addApp", "channel": "Music", "app": "Name"}
```

#### `audioSplit.get`

App Split (Tools › Sound › App Split): whether it's on, and each channel (Music, SFX, TTS, Voice) with on, mode (stream, me or both), streamDb, headphoneDb, its apps and its devices. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | App Split is on |
| `channels` | array | {name, on, mode, mixed, streamDb, headphoneDb, apps, devices [{device, soundId}], soundIds}: Music, SFX, TTS, Voice |
| `modes` | array | stream, me, both |

```json
{"id": "1", "do": "audioSplit.get"}
```

#### `audioSplit.removeApp`

Take an app out of every App Split channel: desktop sound has it again.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `app` | yes | string | the app's name (the app's name, e.g. Spotify.exe) |

```json
{"id": "1", "do": "audioSplit.removeApp", "app": "Name"}
```

#### `audioSplit.set`

Turn App Split on or off as a whole (no on: toggle). Off: its sounds go silent and desktop sound has their apps again; on: each comes back as it was.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "audioSplit.set"}
```

#### `audioSplit.setChannel`

Change one App Split channel: on or off, who hears it (stream, me or both), its stream volume (its sounds move together) and its headphone volume. Send only what changes.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `channel` | yes | `Music` \| `SFX` \| `TTS` \| `Voice` | Music, SFX, TTS or Voice |
| `on` | no | boolean | true or false |
| `mode` | no | `stream` \| `me` \| `both` | stream, me or both |
| `streamDb` | no | number, -60.0 to 26.0 | -60 to 26 |
| `headphoneDb` | no | number, -60.0 to 0.0 | -60 to 0, on top of the stream volume |

```json
{"id": "1", "do": "audioSplit.setChannel", "channel": "Music"}
```

#### `audioSplit.toggle`

Turn App Split off if it's on, on if it's off.

```json
{"id": "1", "do": "audioSplit.toggle"}
```

### automod

#### `automod.addDefaults`

Put back SprigCast's own entries missing from one of Auto Mod's lists (the tab's Add Missing Defaults). Answers what was added.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `list` | yes | `bot_phrases` \| `bot_sales` \| `words` \| `sites` | bot_phrases, bot_sales, words or sites |

```json
{"id": "1", "do": "automod.addDefaults", "list": "bot_phrases"}
```

#### `automod.bans`

Auto Mod's ban log, newest first (kept across restarts): id, when (seconds since 1970), platform, user, rule, text, places and undone.

| Answer | Type | About |
| --- | --- | --- |
| `bans` | array | {id, when, platform, user, rule, text, places, undone}, newest first |

```json
{"id": "1", "do": "automod.bans"}
```

#### `automod.get`

Auto Mod's settings (Tools › Chat › Chat Bot › Auto Mod) and what it has done since SprigCast opened: matched, acted, failed and held back, and matches by rule. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `settings` | object | Auto Mod's settings: on, act, places, level (light, balanced, strict or custom; setting one of the first three sets every rule and its numbers), action, timeout_s, warning, rules, rule_actions (a filter's own action: {rule: {action, seconds}}; action "default" takes it out), rule_warnings ({rule: text}), ladder, ladder_steps, bot_ban, bot_phrases, words, sites and the limits |
| `done` | object | since SprigCast opened: matched, acted, failed, held_back, warn, delete, timeout, ban (how many of each), rules (by rule) |
| `rules` | array | the rule keys, in the order they're checked |
| `actions` | array | observe, warn, delete, timeout, ban |

```json
{"id": "1", "do": "automod.get"}
```

#### `automod.set`

Change some of Auto Mod's settings (others stay; rules merge one by one). Turning act on lets it warn, delete, time out or ban on the platform as your account.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `settings` | yes | object | any object: keys as automod.get gives them |

```json
{"id": "1", "do": "automod.set", "settings": {}}
```

#### `automod.test`

Which Auto Mod rules a line of chat would break (nothing is done to anyone).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | the words to try |

```json
{"id": "1", "do": "automod.test", "text": "Name"}
```

#### `automod.unban`

Undo one of Auto Mod's bans everywhere it was made, as the Recent Bans list's Undo.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `ban` | yes | string | the ban's id (automod.bans) (ban id (automod.bans)) |

```json
{"id": "1", "do": "automod.unban", "ban": "Name"}
```

### bet

#### `bet.cancel`

Cancel the bet, as !bet cancel: every bet given back. Answers how many.

| Answer | Type | About |
| --- | --- | --- |
| `returned` | integer | how many bets were given back |

```json
{"id": "1", "do": "bet.cancel"}
```

#### `bet.get`

The Chat Bot's bet (!bet): title, locked, and choices [{name, points, people}], or null when none runs. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `bet` | object | {title, locked, choices: [{name, points, people}]}, or null when none runs |

```json
{"id": "1", "do": "bet.get"}
```

#### `bet.lock`

Stop new bets, as !bet lock (it still waits to be settled).

| Answer | Type | About |
| --- | --- | --- |
| `bet` | object | {title, locked, choices: [{name, points, people}]}, or null when none runs |

```json
{"id": "1", "do": "bet.lock"}
```

#### `bet.open`

Open a bet, as !bet open: viewers type !bet 1 100 to put 100 points on the first choice.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `title` | yes | string | the question, e.g. Will we win? |
| `choices` | yes | array | 2 to 5 choices, e.g. ["Yes", "No"] |

| Answer | Type | About |
| --- | --- | --- |
| `bet` | object | {title, locked, choices: [{name, points, people}]}, or null when none runs |

```json
{"id": "1", "do": "bet.open", "title": "Name", "choices": []}
```

#### `bet.settle`

Say which choice won, as !bet win: the pool is split by what each winner put in (nobody on it: every bet given back). Answers choice (its name), pool, winners, top {user, points} or null, and returned.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `choice` | yes | integer | 1 for the first choice |

| Answer | Type | About |
| --- | --- | --- |
| `choice` | string | the winning choice's name |
| `pool` | integer | points put in, in all |
| `winners` | integer | how many were on it |
| `top` | object | {user, points}: the biggest winner, or null |
| `returned` | boolean | nobody was on it: every bet given back |

```json
{"id": "1", "do": "bet.settle", "choice": 1}
```

### blockedWord

#### `blockedWords.sync`

Make Auto Mod's Blocked Words and Twitch's own blocked terms hold the same words (nothing is removed from either). Answers toTwitch, fromTwitch and failed (counts).

| Answer | Type | About |
| --- | --- | --- |
| `toTwitch` | integer | words added to Twitch |
| `fromTwitch` | integer | words added to Auto Mod |
| `failed` | integer | words Twitch turned down |

```json
{"id": "1", "do": "blockedWords.sync"}
```

### bloom

#### `bloom.current`

The bloom on air in each shape. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `onAir` | object | for each shape, {id, name} of the bloom on air, or null |

```json
{"id": "1", "do": "bloom.current"}
```

#### `bloom.new`

Make an empty bloom (with its own sprig, where what you add goes).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | name |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default: every canvas), horizontal or vertical |

```json
{"id": "1", "do": "bloom.new", "name": "Name"}
```

#### `bloom.quickLayout`

Lay a bloom (or sprig) out in one click, as Build's Quick Layout: its camera and its game, screen or page put in a common place made for each canvas's shape. Everything else stays; edit.undo puts it back.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `layout` | yes | `camCorner` \| `gameCam` \| `justChatting` | camCorner, gameCam or justChatting |
| `bloom` | no | string | bloom to lay out (name or id) |
| `sprig` | no | string | sprig to lay out (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "bloom.quickLayout", "layout": "camCorner"}
```

#### `bloom.remove`

Remove a bloom (in every shape). A sprig no other bloom holds goes with it, unless it's filed in a folder, has Live states or is named elsewhere; sprigsRemoved names those that went. Sources stay while other blooms use them.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `bloom` | yes | string | name or id |

```json
{"id": "1", "do": "bloom.remove", "bloom": "Name"}
```

#### `bloom.rename`

Give a bloom a new name, as renaming it in Build: its twins on the other canvases that carried its name follow ("Main (Vertical)" becomes "Stream (Vertical)"), and so does its own sprig. A name already taken gets a number. Answers the names it has now.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `bloom` | yes | string | name or id |
| `name` | yes | string | new name |

```json
{"id": "1", "do": "bloom.rename", "bloom": "Name", "name": "Name"}
```

#### `bloom.show`

Put a bloom on air.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `bloom` | yes | string | name or id |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "bloom.show", "bloom": "Name"}
```

#### `bloom.startFromCanvas`

Every leaf in one shape of a bloom (or sprig) takes its place from the other canvas, scaled to fit: a draft to adjust (Build's Start From Other Canvas). edit.undo puts it back.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `shape` | yes | `horizontal` \| `vertical` | horizontal or vertical: the shape to change |
| `bloom` | no | string | bloom (name or id) |
| `sprig` | no | string | sprig (name or id) |

```json
{"id": "1", "do": "bloom.startFromCanvas", "shape": "horizontal"}
```

#### `blooms.list`

Every bloom, its shapes and which shapes it's on air in. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `blooms` | array | {id, name, shapes: {horizontal: id, vertical: id}, onAir, folder (always null), live (Show on Live)} |
| `onAir` | object | for each shape, the id of the bloom on air |

```json
{"id": "1", "do": "blooms.list"}
```

### camera

#### `camera.set`

Turn SprigCast Camera on or off (no on: toggle).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "camera.set"}
```

#### `camera.status`

Whether SprigCast Camera (the virtual camera) is on. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | SprigCast Camera is on |

```json
{"id": "1", "do": "camera.status"}
```

#### `camera.toggle`

Turn SprigCast Camera on if it's off, off if it's on.

```json
{"id": "1", "do": "camera.toggle"}
```

### chat

#### `chat.announce`

A Twitch announcement (a highlighted line) in your chat. YouTube and Kick have none.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | what to announce (500 at most) |
| `color` | yes | string | optional: primary, blue, green, orange or purple |

```json
{"id": "1", "do": "chat.announce", "text": "Name", "color": "Name"}
```

#### `chat.ban`

Ban a chatter (Twitch, YouTube, Kick), as the Chat panel does.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |
| `userId` | yes | string | the chatter's id (chat.received) |

| Answer | Type | About |
| --- | --- | --- |
| `done` | string | ban: the place did it |
| `banId` | string | YouTube only: the ban's id, for chat.unban |
| `queued` | string | ban: sent on (in a batch, where the answer can't wait) |

```json
{"id": "1", "do": "chat.ban", "platform": "Name", "userId": "Name"}
```

#### `chat.checkNow`

You went live from somewhere else (a phone): chats still waiting for a stream to start look again now instead of at their next check. Ask again 15 to 45 s later too, as SprigCast does after its own Go Live, since the places take a moment to notice the stream.

| Answer | Type | About |
| --- | --- | --- |
| `checking` | array | the chats being read (twitch, youtube, kick); only those waiting for a stream look again |

```json
{"id": "1", "do": "chat.checkNow"}
```

#### `chat.clear`

Clear the whole chat where an app may (Twitch).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `place` | no | string | twitch (default) (id, name or service) |

```json
{"id": "1", "do": "chat.clear"}
```

#### `chat.delete`

Delete a chat line, where the place lets SprigCast (Twitch, YouTube).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |
| `id` | yes | string | the line's id (chat.received) (chat line id (chat.received)) |

| Answer | Type | About |
| --- | --- | --- |
| `done` | string | delete: the place did it |
| `queued` | string | delete: sent on (in a batch, where the answer can't wait) |

```json
{"id": "Name", "do": "chat.delete", "platform": "Name"}
```

#### `chat.modes.get`

Chat modes where an app may set them (Twitch): slow (seconds, 0 off), followersOnly (minutes, -1 off), subsOnly, emoteOnly, shield. A place or key that's missing can't be set. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `places` | object | {twitch: {slow, followersOnly, subsOnly, emoteOnly, shield}}: only places an app may set |

```json
{"id": "1", "do": "chat.modes.get"}
```

#### `chat.modes.set`

Change chat modes (others stay). Answers the modes as chat.modes.get.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `place` | no | string | twitch (default: every place that can) (id, name or service) |
| `slow` | no | integer | seconds, 0 off |
| `followersOnly` | no | integer | minutes, -1 off |
| `subsOnly` | no | boolean | true or false |
| `emoteOnly` | no | boolean | true or false |
| `shield` | no | boolean | true or false |

```json
{"id": "1", "do": "chat.modes.set"}
```

#### `chat.pin`

Pin a chat line on stream with the Pinned message plugin (its card on your bloom), for some seconds or until chat.unpin.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |
| `id` | yes | string | the line's id (chat line id (chat.received)) |
| `seconds` | no | number, 1.0 to 3600.0 | how long, 1 to 3600 (default: until unpinned or the plugin's own Unpin after) |

| Answer | Type | About |
| --- | --- | --- |
| `platform` | string | the line's platform |
| `id` | string | the line's id |
| `until` | number | when it comes down (seconds since 1970), or null until unpinned |

```json
{"id": "Name", "do": "chat.pin", "platform": "Name"}
```

#### `chat.recent`

The last chat lines (up to 50, oldest first) and how each chat's reading is going. Lines are kept only while an app asks for chat (events ["chat"]).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `count` | no | integer, 1 to 50 | how many, 1 to 50 (default 50) |

| Answer | Type | About |
| --- | --- | --- |
| `lines` | array | chat.received's fields for each line, oldest first |
| `reading` | object | twitch, youtube, kick: live, connecting, waiting: <why> or offline: <why> |

```json
{"id": "1", "do": "chat.recent"}
```

#### `chat.send`

Say something in chat. It goes out on a helper thread; sent lists where it's going (only places with a chat connected; none is not_allowed).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | what to say |
| `platform` | no | string | twitch, youtube, kick, tiktok or all (default all; all has TikTok while Tools › Chat › TikFinity sends TikTok chat) |
| `room` | no | string | YouTube: one live stream's chat (a chat.received line's room); without it each live stream's (a YouTube video id (chat.received's room)) |
| `as` | no | `me` \| `bot`, default `"me"` | me (default) or bot: the Chat bot account where one is signed in there |

```json
{"id": "1", "do": "chat.send", "text": "Name"}
```

#### `chat.status`

How reading each chat is going: connected, connecting, failed (why) or off. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `places` | array | {platform, state, why?} for twitch, youtube, kick; state: connected, connecting, failed or off. tiktok too while TikFinity is linked, with send: true when chat.send takes tiktok |

```json
{"id": "1", "do": "chat.status"}
```

#### `chat.timeout`

Time a chatter out (Twitch, YouTube, Kick), as the Chat panel does.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |
| `userId` | yes | string | the chatter's id (chat.received) |
| `seconds` | yes | number, 1.0 to 1209600.0 | how long, 1 to 1209600 (two weeks) |

| Answer | Type | About |
| --- | --- | --- |
| `done` | string | timeout: the place did it |
| `queued` | string | timeout: sent on (in a batch, where the answer can't wait) |

```json
{"id": "1", "do": "chat.timeout", "platform": "Name", "userId": "Name", "seconds": 1.0}
```

#### `chat.unban`

Undo a chat.ban (the phone's Undo after "{name} Banned"). YouTube needs the banId that chat.ban answered.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |
| `userId` | yes | string | the chatter's id |
| `banId` | no | string | YouTube: chat.ban's banId (chat.ban's banId (YouTube)) |

| Answer | Type | About |
| --- | --- | --- |
| `undone` | boolean | the place lifted the ban |
| `queued` | boolean | sent on (in a batch, where the answer can't wait) |

```json
{"id": "1", "do": "chat.unban", "platform": "Name", "userId": "Name"}
```

#### `chat.unpin`

Take the pinned chat line down.

| Answer | Type | About |
| --- | --- | --- |
| `platform` | string | the line that was pinned (empty if none) |
| `id` | string | its id (empty if none) |

```json
{"id": "1", "do": "chat.unpin"}
```

### chatbot

#### `chatbot.games`

Turn the Chat Bot's points games (!roulette, !slots, !coinflip, !duel, !pot, !bigwins) on or off, or leave on out to read whether they're on.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | no | boolean | true to turn them on, false off |

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | the points games are on |
| `pointsOn` | boolean | Points are on (the games need them) |

```json
{"id": "1", "do": "chatbot.games"}
```

#### `chatbot.list`

The Chat Bot's commands (name with "!", about, level everyone/subs/mods, alsoDoes, on, group, asks user/words), its timed messages (id, name, everyMin, on), timersPaused and Auto Mod's on. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `commands` | array | {name, about?, level, alsoDoes?, on, places, group?, asks?, refused?} |
| `timers` | array | {id, name, everyMin, on, places, refused?} (refused: {place: why} for a line a place turned down last time) |
| `timersPaused` | boolean | timed messages paused |
| `youtubeLines` | object | today's bot lines on YouTube (its chat costs quota): {day, sent, games, limit, gameLimit, quotaGone} |
| `automod` | object | {on} |
| `games` | object | {on}: the points games |

```json
{"id": "1", "do": "chatbot.list"}
```

#### `chatbot.quotes`

The quote book (!quote, !addquote): a page of quotes newest first, or those with search's words (#n: that one). add saves a new one; number with text or game changes that quote; number with delete true deletes it. Numbers never shift after a delete.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `search` | no | string | words, or #n (words, or #n for one quote) |
| `offset` | no | integer | skip this many |
| `limit` | no | integer, default `50` | at most this many (50; up to 200) |
| `add` | no | string | a new quote's words |
| `number` | no | integer | the quote to change or delete |
| `text` | no | string | its new words |
| `game` | no | string | its game |
| `delete` | no | boolean | true to delete number |

| Answer | Type | About |
| --- | --- | --- |
| `quotes` | array | {id, text, addedBy, platform, game, at} newest first (id = the quote's number, kept for good) |
| `total` | integer | quotes matching search |
| `all` | integer | quotes in the book |
| `changed` | ['object', 'null'] | the quote added or changed; null when none |

```json
{"id": "1", "do": "chatbot.quotes"}
```

#### `chatbot.raffle`

The Chat Bot's raffle (viewers type !join): how many are in, and with draw true a winner from them, which empties the raffle as !raffle does. Nothing is said in chat.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `draw` | no | boolean | true to pick a winner |

| Answer | Type | About |
| --- | --- | --- |
| `entries` | integer | how many joined |
| `winner` | ['object', 'null'] | {user, platform} with draw true; null when nobody joined |

```json
{"id": "1", "do": "chatbot.raffle"}
```

#### `chatbot.run`

Run a Chat Bot command as you: Mod level, no cooldown, on each place it's on.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `command` | yes | string | the command, with or without ! |
| `args` | no | string | the words after it (a name, a question) |

```json
{"id": "1", "do": "chatbot.run", "command": "Name"}
```

#### `chatbot.sap`

One Sap field's value as chat would show it, e.g. {sap: "apex", field: "rp.gained"}. Answers the last value read at once (never waits on the site) and reads it again in the background when it's old, so ask again for the newest.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sap` | yes | string | the Sap's name (a Sap's name (chatbot.saps)) |
| `field` | no | string | a field, e.g. rp or rp.high |

```json
{"id": "1", "do": "chatbot.sap", "sap": "Name"}
```

#### `chatbot.saps`

The Chat Bot's Saps (live data from a website, Chat Bot › Sap): name, site, style, cacheS, hasKey and preset. Keys and links are never sent.

| Answer | Type | About |
| --- | --- | --- |
| `saps` | array | {name, site, style, cacheS, hasKey, preset}; never keys or links |

```json
{"id": "1", "do": "chatbot.saps"}
```

#### `chatbot.stats`

Command Stats for this stream (or the last one, until you go live again): commands {name: {used, top}}, timers {id: times sent}, never (turned-on commands nobody used) and last (the stream before's). *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `commands` | object | {name: {used, top}} this stream |
| `timers` | object | {id: times sent} |
| `never` | array | turned-on commands nobody used |
| `last` | object | the stream before's |

```json
{"id": "1", "do": "chatbot.stats"}
```

#### `chatbot.timers`

Pause or resume every timed message.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `paused` | yes | boolean | true to pause, false to resume |

```json
{"id": "1", "do": "chatbot.timers", "paused": true}
```

#### `chatbot.try`

Test Chat: what the Chat Bot would answer if someone typed this line. Sends nothing, starts no cooldown, counts nothing. Answers reply, does (what Also Does would do) and why there's no reply. A reply with a Sap in it reads the site, at most 3 seconds.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | the chat line, e.g. !uptime |
| `platform` | no | string | twitch (default), youtube or kick |
| `who` | no | `everyone` \| `subscribers` \| `vips` \| `moderators` | everyone (default), subscribers, vips or moderators |
| `user` | no | string | the name it's from |

| Answer | Type | About |
| --- | --- | --- |
| `reply` | string | what the bot would say (empty: nothing) |
| `does` | array | what Also Does would do |
| `why` | string | why there's no reply |

```json
{"id": "1", "do": "chatbot.try", "text": "Name"}
```

#### `chatbot.unfollows`

Unfollows (Twitch only, private): who stopped following your Twitch channel and when, from a look at your follower list every 30 minutes while tracking is on. track turns tracking on or off, checkNow looks again within a second, forget clears one viewer's line (their id) or all.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `track` | no | boolean | true to track, false to stop |
| `checkNow` | no | boolean | true to look again now |
| `forget` | no | string | a viewer id from unfollows, or all |

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | tracking unfollows |
| `login` | string | the Twitch account |
| `checked` | integer | last look, Unix seconds (0: not yet) |
| `followers` | integer | followers at the last look |
| `problem` | string | why the last look didn't work (empty when it did) |
| `unfollows` | array | {id, name, left, back} newest first; left/back Unix seconds, back 0 until they follow again |

```json
{"id": "1", "do": "chatbot.unfollows"}
```

### clip

#### `clip.save`

Save the last seconds as a clip (gets clips ready first if they're off). Answers with the file names at once; the clip.saved event says when they are written. clip is true when a clip is being saved; when it is false, note says why and when one can be.

```json
{"id": "1", "do": "clip.save"}
```

#### `clips.set`

Keep clips ready (on) or stop (off), and how long a clip is and which sound tracks it keeps (Settings › Recording › Clips). Clips that are ready start again with the new length or tracks.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | no | boolean | true or false |
| `seconds` | no | number, 5.0 to 600.0 | 5 to 600 |
| `tracks` | no | array | 0 (the Clips mix) and tracks 1-5 to keep, e.g. [1, 3] |

```json
{"id": "1", "do": "clips.set"}
```

#### `clips.status`

Whether clips are ready and how long a clip is. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | clips are kept ready |
| `seconds` | integer | how long a clip is (5-600) |
| `shapes` | string | which shapes clips take |
| `tracks` | array | the sound tracks a clip keeps: 0 the Clips mix, 1-5 the tracks |
| `trackNames` | array | names for 0-5, as Settings shows them |
| `last` | array | the last clip's files |

```json
{"id": "1", "do": "clips.status"}
```

### detail

#### `details.categories`

Categories on Twitch or Kick matching what was typed (2 letters or more), for details.set's categoryId.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch or kick |
| `query` | yes | string | what was typed |

| Answer | Type | About |
| --- | --- | --- |
| `categories` | array | {id, name} for each match, at most 12 |

```json
{"id": "1", "do": "details.categories", "platform": "Name", "query": "Name"}
```

#### `details.get`

Your stream's title, category and tags on Twitch, YouTube or Kick, as the Stream Details card shows them (read from the platform with SprigCast's sign-in, Settings › Going Live › Destinations). *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |

| Answer | Type | About |
| --- | --- | --- |
| `platform` | string | twitch, youtube or kick |
| `title` | string | the title |
| `category` | object | {id, name}, or null when none (Twitch, Kick) |
| `tags` | array | the tags (Twitch, YouTube) |
| `canCategory` | boolean | details.categories works here (Twitch, Kick) |
| `canTags` | boolean | tags can be set here (Twitch, YouTube and Kick) |
| `limits` | object | {title, tags, tagLength, tagLetters}: most letters in a title, most tags and letters per tag (Twitch), letters of all tags together (YouTube); null where none |
| `description` | string | YouTube |
| `privacy` | string | YouTube: public, unlisted, private |
| `latency` | string | YouTube: normal, low, ultraLow (the stream's latency, your last pick) |
| `videoCategoryId` | string | YouTube: its category id ("" = left as it is) |
| `videoCategories` | array | YouTube: {id, name} for each category |
| `waiting` | boolean | YouTube: a stream is waiting (false: Save makes one) |
| `youtubePrivacy` | string | YouTube: the privacy the waiting stream really has there (privacy is your choice for it); null with nothing waiting |
| `note` | string | what didn't go through, or where the details came from (when any) |

```json
{"id": "1", "do": "details.get", "platform": "Name"}
```

#### `details.set`

Change your stream's details on Twitch, YouTube or Kick, as the Stream Details card's Save does. Only the fields sent change. Answers the details as saved.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | twitch, youtube or kick |
| `title` | no | string | the title (not empty) |
| `categoryId` | no | string | Twitch, Kick: the category's id (details.categories), "" for none |
| `tags` | no | array | Twitch (up to 10, 25 letters each), YouTube (500 letters in all), Kick (up to 10) |
| `description` | no | string | YouTube |
| `privacy` | no | `public` \| `unlisted` \| `private` | YouTube: public, unlisted or private |
| `latency` | no | `normal` \| `low` \| `ultraLow` | YouTube: normal, low or ultraLow (set before the stream starts) |
| `videoCategoryId` | no | string | YouTube: one of details.get's videoCategories (id (details.get videoCategories)) |

```json
{"id": "1", "do": "details.set", "platform": "Name"}
```

### edit

#### `edit.redo`

Put back the change that was just undone (as Ctrl+Y in SprigCast).

```json
{"id": "1", "do": "edit.redo"}
```

#### `edit.undo`

Undo the last change to the garden (as Ctrl+Z in SprigCast).

```json
{"id": "1", "do": "edit.undo"}
```

### filter

#### `filter.add`

Add a filter to a source or a placed sprig. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `kind` | yes | string | kind from filters.kinds |
| `name` | no | string | its name |
| `settings` | no | object | {key: value} |
| `on` | no | boolean, default `true` | true (default) or false |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

```json
{"id": "1", "do": "filter.add", "kind": "Name"}
```

#### `filter.move`

Move a filter to a new place in the list (0 = top). *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `filter` | yes | string | name, id or kind (name or id) |
| `index` | yes | integer | new position |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

```json
{"id": "1", "do": "filter.move", "filter": "Name", "index": 1}
```

#### `filter.remove`

Remove a filter from a source or a placed sprig. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `filter` | yes | string | name, id or kind (name or id) |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

```json
{"id": "1", "do": "filter.remove", "filter": "Name"}
```

#### `filter.set`

Turn a filter on or off and/or change some of its settings (others stay). *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `filter` | yes | string | filter name, id or kind (name or id) |
| `on` | no | boolean | true or false |
| `settings` | no | object | {key: value} |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

```json
{"id": "1", "do": "filter.set", "filter": "Name"}
```

#### `filter.toggle`

Turn a filter on if off, off if on.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `filter` | yes | string | name, id or kind (name or id) |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

```json
{"id": "1", "do": "filter.toggle", "filter": "Name"}
```

#### `filters.kinds`

Filter kinds you can add, with their settings and limits. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `kinds` | array | {kind, label, media, settings: [{key, label, type, default, min, max}]} |

```json
{"id": "1", "do": "filters.kinds"}
```

#### `filters.list`

A source's or a placed sprig's filters, top to bottom. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

| Answer | Type | About |
| --- | --- | --- |
| `filters` | array | {id, name, kind, on, settings}, in order |

```json
{"id": "1", "do": "filters.list"}
```

#### `filters.share`

A placed sprig: the same filters on both canvases (the usual), or its own on each.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | yes | boolean | true or false |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig instead: its filters where it's placed (name or id) |
| `in` | no | string | with sprig: only where it's placed in this bloom or sprig (both canvases) (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | with sprig: both (default), horizontal or vertical: only its placements on that canvas (while it keeps the same filters on both, filters.share, the other canvas follows) |

```json
{"id": "1", "do": "filters.share", "on": true}
```

### freeze

#### `freeze.start`

Freeze a sprig (every place it's shown) or one thing in a bloom on its current frame for a while (no seconds: its usual time; 0: until freeze.stop).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number | how long |
| `added` | no | boolean | true: only where it has a Freeze filter already |

```json
{"id": "1", "do": "freeze.start"}
```

#### `freeze.stop`

Let a frozen sprig or source move again.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |

```json
{"id": "1", "do": "freeze.stop"}
```

#### `freeze.toggle`

Freeze a sprig or source until toggled again, or let it go if it's frozen.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |

```json
{"id": "1", "do": "freeze.toggle"}
```

### garden

#### `garden.new`

Make a garden and switch to it: empty, or a copy of one.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | name for it |
| `copy` | no | string | garden to copy (name) |

```json
{"id": "1", "do": "garden.new", "name": "Name"}
```

#### `garden.switch`

Switch to another garden.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `garden` | yes | string | name |

```json
{"id": "1", "do": "garden.switch", "garden": "Name"}
```

#### `gardens.list`

Every garden (a whole set of blooms) A-Z, and the one in use. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `garden` | string | the one in use |
| `gardens` | array | every garden's name |

```json
{"id": "1", "do": "gardens.list"}
```

### giveaway

#### `giveaway.close`

Close the giveaway to new tickets, as !giveaway close (draw still works).

| Answer | Type | About |
| --- | --- | --- |
| `giveaway` | object | {open, cost, most, tickets, people}, or null when none runs |

```json
{"id": "1", "do": "giveaway.close"}
```

#### `giveaway.draw`

Pick a winner, as !giveaway draw: each ticket one chance (times Sub and VIP luck); their tickets leave, so drawing again picks another. Answers winner {user, platform, tickets}, or null when nobody holds a ticket.

| Answer | Type | About |
| --- | --- | --- |
| `winner` | object | {user, platform, tickets}, or null when nobody holds a ticket |
| `giveaway` | object | {open, cost, most, tickets, people}, or null when none runs |

```json
{"id": "1", "do": "giveaway.draw"}
```

#### `giveaway.end`

End the giveaway, as !giveaway end (points spent on tickets stay spent), or with refund true as !giveaway cancel (every ticket paid back). Answers how many people were still in.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `refund` | no | boolean, default `false` | true: give the points back |

| Answer | Type | About |
| --- | --- | --- |
| `people` | integer | how many were still in |
| `refunded` | boolean | points given back |

```json
{"id": "1", "do": "giveaway.end"}
```

#### `giveaway.get`

The Chat Bot's ticket giveaway (!giveaway, !ticket): open, cost, most (per viewer), tickets and people, or null when none runs. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `giveaway` | object | {open, cost, most, tickets, people}, or null when none runs |

```json
{"id": "1", "do": "giveaway.get"}
```

#### `giveaway.open`

Open a ticket giveaway, as !giveaway open (a closed one opens again, keeping its tickets).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `cost` | no | integer | points a ticket (0: free; default the Chat Bot's) |
| `most` | no | integer, 1 to 1000 | most tickets one viewer holds, 1 to 1000 (default the Chat Bot's) |

| Answer | Type | About |
| --- | --- | --- |
| `giveaway` | object | {open, cost, most, tickets, people}, or null when none runs |

```json
{"id": "1", "do": "giveaway.open"}
```

### group

#### `group.make`

Put some things of a bloom (or of a sprig) in a new group, placed where they were, so nothing moves on screen (Build's Group). A group is a sprig; group.* and sprig.* act on it alike. Answers the group's name and id.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `items` | yes | array | the things' names or ids, two or more |
| `name` | yes | string | the group's name |
| `bloom` | no | string | bloom they're in (name or id) |
| `sprig` | no | string | sprig they're in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | horizontal or vertical (default: the first canvas they're on) |

```json
{"id": "1", "do": "group.make", "items": [], "name": "Name"}
```

#### `group.ungroup`

Take a group apart where it's placed: its things go straight into the bloom (or sprig) and its twins, where the group was, looking the same (Build's Ungroup). Other blooms that use the group keep it; a group nothing uses any more goes. Refused while the group is turned, mirrored, cropped, in a box, or has its own filters, effects, transitions or Live states.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `group` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | horizontal or vertical (default: the first canvas it's on) |

```json
{"id": "1", "do": "group.ungroup", "group": "Name"}
```

### hang

#### `hang.start`

Flip a sprig (every place it's shown) or one thing in a bloom sideways or upside down for a while (no seconds: its usual time; 0: until hang.stop).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `how` | no | `sideways` \| `upside_down` \| `both` | sideways, upside_down or both (no how: its usual) |
| `seconds` | no | number | how long |
| `added` | no | boolean | true: only where it has a Flip filter already |

```json
{"id": "1", "do": "hang.start"}
```

#### `hang.stop`

Flip a hanging sprig or source back.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |

```json
{"id": "1", "do": "hang.stop"}
```

#### `hang.toggle`

Flip a sprig or source until toggled again, or flip it back if it's hanging.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `how` | no | `sideways` \| `upside_down` \| `both` | sideways, upside_down or both |

```json
{"id": "1", "do": "hang.toggle"}
```

### hide

#### `hide.blackout`

Black out a source for a while (no seconds: its usual time; 0: until hide.show).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number | how long |

```json
{"id": "1", "do": "hide.blackout"}
```

#### `hide.pixelate`

Pixelate a source for a while (no seconds: its usual time; 0: until hide.show).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number | how long |
| `size` | no | integer | block size in pixels |

```json
{"id": "1", "do": "hide.pixelate"}
```

#### `hide.show`

Show a hidden source again.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |

```json
{"id": "1", "do": "hide.show"}
```

#### `hide.toggle`

Hide a source until toggled again, or show it if it's hidden.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `how` | no | `pixelate` \| `blackout`, default `"pixelate"` | pixelate (default) or blackout |

```json
{"id": "1", "do": "hide.toggle"}
```

### hotkey

#### `hotkey.list`

Hotkey actions and what they do. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `hotkeys` | array | {id, about}: ids for hotkey.run |

```json
{"id": "1", "do": "hotkey.list"}
```

#### `hotkey.run`

Do what a hotkey does (hotkey.list shows them). note says why when it couldn't.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `hotkey` | yes | string | hotkey action id |

```json
{"id": "1", "do": "hotkey.run", "hotkey": "Name"}
```

### item

#### `item.add`

Put a source in a bloom (in its own sprig, as Build's + does: not a group or a plugin's sprig) or a sprig, on top (a plugin starts readable, in a free corner). Answers the item's id. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |
| `bloom` | no | string | bloom to add to (name or id) |
| `sprig` | no | string | sprig to add to (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `visible` | no | boolean, default `true` | true (default) or false |

```json
{"id": "1", "do": "item.add", "source": "Name"}
```

#### `item.duplicate`

Copy something in a bloom or sprig: a new source with the same settings and filters, placed the same way, on top. Sprigs can't be copied this way. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `name` | no | string | the copy's name (default: its name and a number) |

```json
{"id": "1", "do": "item.duplicate", "item": "Name"}
```

#### `item.hide`

Hide something inside a bloom or sprig. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "item.hide", "item": "Name"}
```

#### `item.lock`

Lock something in place in Build, or unlock it (no locked: toggle). *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `locked` | no | boolean | true or false |

```json
{"id": "1", "do": "item.lock", "item": "Name"}
```

#### `item.order`

Bring something forward or send it back. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `to` | yes | `top` \| `bottom` \| `up` \| `down` | top, bottom, up (one step) or down (one step) |

```json
{"id": "1", "do": "item.order", "item": "Name", "to": "top"}
```

#### `item.place`

Move, size or turn something inside a bloom or sprig (only the fields you give change). *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `x` | no | number | left edge, canvas pixels |
| `y` | no | number | top edge |
| `scale` | no | number | size, 1 = as big as the source |
| `scale_x` or `scaleX` | no | number | width only, 1 = as wide as the source |
| `scale_y` or `scaleY` | no | number | height only, 1 = as tall as the source |
| `rotation` | no | number | degrees clockwise |
| `dx` | no | number | pixels to move right (negative: left) |
| `dy` | no | number | pixels to move down (negative: up) |
| `crop` | no | object | {left, top, right, bottom} in source pixels (the sides you give change) |
| `bounds` | no | `off` \| `fit` \| `fill` \| `stretch` | off, fit, fill or stretch: squeeze it into a box |
| `bounds_width` or `boundsWidth` | no | number | the box's width, canvas pixels |
| `bounds_height` or `boundsHeight` | no | number | the box's height |
| `bounds_align` or `boundsAlign` | no | `top_left` \| `top` \| `top_right` \| `left` \| `center` \| `right` \| `bottom_left` \| `bottom` \| `bottom_right` | where the picture sits in its box (top_left ... center ... bottom_right) |
| `align` | no | `top_left` \| `top` \| `top_right` \| `left` \| `center` \| `right` \| `bottom_left` \| `bottom` \| `bottom_right` | the point it turns around (top_left ... center ... bottom_right); the picture stays where it is |

```json
{"id": "1", "do": "item.place", "item": "Name"}
```

#### `item.remove`

Take something out of a bloom or sprig. Its source stays (source.remove removes that). A sprig taken out of its last bloom goes too, with what only it used, unless it's filed in a folder, has Live states or is named elsewhere; sprigsRemoved names those that went. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "item.remove", "item": "Name"}
```

#### `item.show`

Show something inside a bloom or sprig. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "item.show", "item": "Name"}
```

#### `item.status`

Whether something inside a bloom or sprig is shown. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

| Answer | Type | About |
| --- | --- | --- |
| `visible` | boolean | shown |

```json
{"id": "1", "do": "item.status", "item": "Name"}
```

#### `item.swap`

Show another source in a leaf's place, keeping its place, size, turn and its own effects (Build's Swap With). Both sources stay in the garden.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `source` | yes | string | the source to show (name or id) |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "item.swap", "item": "Name", "source": "Name"}
```

#### `item.toggle`

Show it if hidden, hide it if shown. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "item.toggle", "item": "Name"}
```

#### `item.toggleLock`

Lock it if unlocked, unlock it if locked. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |

```json
{"id": "1", "do": "item.toggleLock", "item": "Name"}
```

#### `item.transition`

How something inside a bloom or sprig shows or hides: none (it pops), fade, slide or swipe, from a side, over some ms. Played whenever its eye, a hotkey, a Seed, an app or a sprig's state shows or hides it. Only the fields you give change.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | name or id |
| `bloom` | no | string | bloom it's in (name or id) |
| `sprig` | no | string | sprig it's in (name or id) |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `onShow` | no | object | {kind: none/fade/slide/swipe, direction: left/right/up/down, ms} |
| `onHide` | no | object | the same, for hiding |

```json
{"id": "1", "do": "item.transition", "item": "Name"}
```

#### `items.list`

What's inside a bloom or sprig, per shape. *(looks only, can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `bloom` | no | string | name or id |
| `sprig` | no | string | name or id |

| Answer | Type | About |
| --- | --- | --- |
| `shapes` | object | for each shape, [{id, name, visible, locked, sprig}], top first |

```json
{"id": "1", "do": "items.list"}
```

### layout

#### `layout.get`

Where everything in a bloom or sprig sits, per shape, top of the stack first: each item's place, crop, bounds, its source's own size and its box on the canvas. Sprigs carry what's inside them. *(looks only, can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `bloom` | no | string | name or id |
| `sprig` | no | string | name or id |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `flat` | no | boolean | true: only the things themselves (no sprigs), as they end up on the canvas |
| `overlaps` | no | boolean | true: also the pairs of shown things whose boxes overlap |

| Answer | Type | About |
| --- | --- | --- |
| `bloom` | string | its name |
| `id` | string | its id |
| `shapes` | object | for each shape, {canvas: {width, height}, items: [{id, name, kind, sprig, visible, shown, locked, x, y, scale_x, scale_y, rotation, align, crop, bounds, source_size, size, corners, box}]} |

```json
{"id": "1", "do": "layout.get"}
```

### leafRecord

#### `leafRecord.list`

The leaves that record a file of their own next to the recording (Leaf Record), with the sounds in each file, and how many can at once here (most: 3 with a graphics card's encoder, 1 on the CPU). *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `leaves` | array | {leafId, leaf, sounds [{soundId, sound}]}: leaves with a file of their own |
| `most` | integer | how many can at once here (3, or 1 on the CPU) |
| `recording` | boolean | recording now (changes wait until it stops) |

```json
{"id": "1", "do": "leafRecord.list"}
```

#### `leafRecord.sendSound`

Put a sound in a recorded leaf's file, or take it out (no on: toggle). With none sent, a leaf's file has its own sound (a capture card's).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `leaf` | yes | string | name or id |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "leafRecord.sendSound", "sound": "Name", "leaf": "Name"}
```

#### `leafRecord.set`

Turn a leaf's own file on or off (no on: toggle). Cameras, capture cards, screens, windows, games and phones only; not while recording.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `leaf` | yes | string | name or id |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "leafRecord.set", "leaf": "Name"}
```

### media

#### `media.list`

Every video and sound file, with what it's doing (playing, paused, stopped, ended). *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `media` | array | what media.status says, for every video or sound file |

```json
{"id": "1", "do": "media.list"}
```

#### `media.loop`

Loop it or not (no on: toggle).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "media.loop", "media": "Name"}
```

#### `media.next`

A playlist's next file (a single file: nothing).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.next", "media": "Name"}
```

#### `media.pause`

Pause where it is.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.pause", "media": "Name"}
```

#### `media.play`

Play (from the start if it ended or was stopped).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.play", "media": "Name"}
```

#### `media.previous`

A playlist's file before, or this one from the start when it's a few seconds in.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.previous", "media": "Name"}
```

#### `media.restart`

Play from the start.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.restart", "media": "Name"}
```

#### `media.seek`

Jump to a time.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |
| `seconds` | no | number | time from the start |
| `change` | no | number | seconds to move (negative: back) |

```json
{"id": "1", "do": "media.seek", "media": "Name"}
```

#### `media.set`

Change how a sound file plays, as its settings window does: only the fields sent change.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |
| `plays` | no | `bloom` \| `hand` \| `open` | bloom (while a bloom it's in is on air), hand (Play or its key) or open (from when SprigCast opens) |
| `backOnAir` | no | `restart` \| `resume` | restart or resume |
| `fadeIn` | no | number, 0.0 to 10.0 | seconds (0 to 10) |
| `fadeOut` | no | number, 0.0 to 10.0 | seconds (0 to 10) |
| `crossfade` | no | number, 0.0 to 12.0 | a playlist's crossfade, seconds (0 to 12, 0 off) |
| `loopList` | no | boolean | a playlist starts over after its last file |

```json
{"id": "1", "do": "media.set", "media": "Name"}
```

#### `media.shuffle`

Play a playlist in a mixed order or as listed (no on: toggle).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "media.shuffle", "media": "Name"}
```

#### `media.status`

What a video or sound file is doing, where it is and how long it is. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

| Answer | Type | About |
| --- | --- | --- |
| `media` | string | its name |
| `id` | string | its id |
| `file` | string | the file |
| `loop` | boolean | loops |
| `state` | string | playing, paused, stopped, ended, or unloaded (its bloom hasn't been on screen yet) |
| `position` | number | seconds in (when loaded) |
| `duration` | number | seconds long (when loaded) |
| `video` | boolean | has pictures |
| `playlist` | array | a sound file's playlist: its files in order (only when it has one) |
| `shuffle` | boolean | the playlist plays in a mixed order (only with a playlist) |
| `track` | string | the playlist's file now, as "Name (2 of 5)" (loaded, with a playlist) |
| `tracks` | number | how many files the playlist has (loaded, with a playlist) |
| `loopList` | boolean | the playlist starts over after its last file (only with a playlist) |
| `crossfade` | number | seconds the next file fades in over the last one, 0 off (only with a playlist) |
| `plays` | string | a sound file: bloom (while a bloom it's in is on air), hand (Play or its key) or open (from when SprigCast opens) |
| `backOnAir` | string | a sound file: restart or resume when its bloom is back on air |
| `fadeIn` | number | a sound file: seconds it fades in on play |
| `fadeOut` | number | a sound file: seconds it fades out on pause or stop |

```json
{"id": "1", "do": "media.status", "media": "Name"}
```

#### `media.stop`

Stop and show nothing (play starts from the beginning).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.stop", "media": "Name"}
```

#### `media.toggle`

Pause if playing, else play.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.toggle", "media": "Name"}
```

#### `media.toggleLoop`

Loop it if it doesn't, stop looping if it does.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `media` | yes | string | name or id |

```json
{"id": "1", "do": "media.toggleLoop", "media": "Name"}
```

### moderation

#### `moderation.channels`

The Twitch channels your account moderates (not your own), by name.

| Answer | Type | About |
| --- | --- | --- |
| `channels` | array | {id, login, name}: channels your Twitch account moderates |

```json
{"id": "1", "do": "moderation.channels"}
```

#### `moderation.held`

Allow or deny a line Twitch's AutoMod held in your chat.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `held` | yes | string | the held line's id (moderation.needs) (held line id (moderation.needs)) |
| `allow` | yes | boolean | true shows it in chat, false keeps it out |

```json
{"id": "1", "do": "moderation.held", "held": "Name", "allow": true}
```

#### `moderation.needs`

What waits on you as a Twitch moderator: held lines, unban requests and suspicious users (ban evaders, Shared Ban Info), oldest first.

| Answer | Type | About |
| --- | --- | --- |
| `held` | array | {id, userId, user, text, why, at}: lines Twitch's AutoMod held |
| `unban` | array | {id, userId, user, text, at}: unban requests |
| `suspicious` | array | {userId, user, status, why, evader, sharedBans, lines, at} |
| `warned` | integer | how many still have to accept a warning |

```json
{"id": "1", "do": "moderation.needs"}
```

#### `moderation.suspicious`

Mark a Twitch chatter monitored or restricted in your chat, or clear the mark.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `userId` | yes | string | the chatter's Twitch id |
| `status` | yes | `monitored` \| `restricted` \| `none` | monitored, restricted or none |

```json
{"id": "1", "do": "moderation.suspicious", "userId": "Name", "status": "monitored"}
```

#### `moderation.unban`

Approve (unbans them) or deny an unban request on Twitch.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `request` | yes | string | the request's id (moderation.needs) (unban request id (moderation.needs)) |
| `approve` | yes | boolean | true unbans them |
| `note` | yes | string | optional words they see (500 at most) |

```json
{"id": "1", "do": "moderation.unban", "request": "Name", "approve": true, "note": "Name"}
```

#### `moderation.warn`

Send a Twitch chatter a warning in your chat: they can't chat again until they accept it.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `userId` | yes | string | the chatter's Twitch id |
| `reason` | yes | string | what they see (500 at most) |

```json
{"id": "1", "do": "moderation.warn", "userId": "Name", "reason": "Name"}
```

### move

#### `move.camera`

Turn a webcam's pan, tilt and zoom the way its Pan & Zoom filter says (or back).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (name or id) |
| `back` | no | boolean | true: back to where it was before it moved |

```json
{"id": "1", "do": "move.camera"}
```

#### `move.play`

Move something in a bloom the way its Glide filter says (or back where it was).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (name or id) |
| `back` | no | boolean | true: back to where it was before it moved |

```json
{"id": "1", "do": "move.play"}
```

#### `move.toggle`

Move something there if it's home, or back home if it's there (one key for both). Answers at: moved or home.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (name or id) |

```json
{"id": "1", "do": "move.toggle"}
```

#### `move.value`

Slide a setting the way the thing's Slide filter says (or back).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | a sprig's name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (name or id) |
| `back` | no | boolean | true: back to where it was before it moved |

```json
{"id": "1", "do": "move.value"}
```

### path

#### `path.new`

Make a path and switch to it: empty, or a copy of one.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | name for it |
| `copy` | no | string | path to copy (name) |

```json
{"id": "1", "do": "path.new", "name": "Name"}
```

#### `path.switch`

Switch to another path (not while live or recording).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `path` | yes | string | name |

```json
{"id": "1", "do": "path.switch", "path": "Name"}
```

#### `paths.list`

Every path (where and how you go out: places, encoder, recording) A-Z, and the one in use. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `path` | string | the one in use |
| `paths` | array | every path's name |

```json
{"id": "1", "do": "paths.list"}
```

### phone

#### `phone.addLeaf`

Add a Phone Camera or Phone Screen leaf to the bloom on air (or the one named), as + Add does, for a companion app whose garden has none yet. While live or recording it's added hidden, so viewers don't see it before you do.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `kind` | no | string | camera (default) or screen |
| `bloom` | no | string | bloom to add to (name or id) |

| Answer | Type | About |
| --- | --- | --- |
| `source` | string | the new leaf's name |
| `sourceId` | string | its id, for phone.cameraKey |
| `name` | string | the new leaf's name |
| `kind` | string | camera or screen |
| `code` | string | the leaf's code |
| `bloom` | string | the bloom it went in |
| `visible` | boolean | false when it was added hidden, because SprigCast is live or recording |

```json
{"id": "1", "do": "phone.addLeaf"}
```

#### `phone.away`

Camera From Anywhere for one Phone Camera leaf: the phone sends its camera through the guest link when it's away from home. Answered only on this PC and the home network. on true answers the secret both sides make the room's names from (the same one while the switch stays on); on false forgets it and ends the room.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `code` | yes | string | the leaf's code (phone.cameras) |
| `on` | yes | boolean | true to switch it on, false to switch it off |

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | the switch is on |
| `secret` | string | on: 32 bytes, base64url without padding; room = first 16 letters of b64u(HMAC-SHA256(secret, "room")), pass = b64u(HMAC(secret, "pass")) |
| `room` | string | on: the guest link room the phone joins as its guest |

```json
{"id": "1", "do": "phone.away", "code": "Name", "on": true}
```

#### `phone.cameraKey`

A new phone key for a Phone Camera leaf, as typing its pairing code gives: an app already paired with SprigCast (the companion app) sends its phone's camera without pairing again. The leaf's Forget phones still cuts it off.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id of a Phone Camera leaf |

| Answer | Type | About |
| --- | --- | --- |
| `url` | string | the phone's page for this leaf (https; empty without a home network) |
| `key` | string | send it as X-Key, as a phone that typed the pairing code would |
| `fingerprint` | string | SHA-256 of the page's certificate (DER, hex): trust only that one |
| `pcId` | string | this PC's id |

```json
{"id": "1", "do": "phone.cameraKey", "source": "Name"}
```

#### `phone.cameras`

The garden's Phone Camera and Phone Screen leaves (kind camera or screen): where a phone sends its picture (url, empty without a home network), whether a phone is sending now (live) and whether one has paired (paired), and the bloom it shows in (bloom: the one on air, else the first holding it).

| Answer | Type | About |
| --- | --- | --- |
| `cameras` | array | {source, sourceId, name, kind (camera or screen), url (the phone's page, https; empty without a home network), code (the leaf's code: phone.keyframe and phone.health name it), fingerprint (SHA-256 of the page's certificate, hex: pin it), live (a phone is sending now), state, paired, streamCaps (what /stream takes, as /caps; rotation sprg1 when SprigCast reads turn notes), battery ({pct, charging} as phone.update last said, or null), onAir (showing in a bloom on air while live or recording), away (Phone Camera leaves: {on, room, state} of Camera From Anywhere, state as event phone.away)} |
| `pcId` | string | this PC's id (16 hex; mDNS _sprigcast._tcp says it as id=) |
| `usb` | boolean | an Android phone reaches this PC by cable (adb reverse of the page's and the API's ports): the app can try 127.0.0.1 first |

```json
{"id": "1", "do": "phone.cameras"}
```

#### `phone.log`

Save the companion app's log lines on this PC (one rolling file per paired device, about 1 MB, in SprigCast's logs folder), so they go into reports and opt-in log sharing with the PC's logs. Lines are cleaned again with the PC's privacy rules.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `lines` | yes | array | up to 500 lines, each up to 2000 characters |
| `all` | no | boolean | true: a whole Send Logs Now batch (lines may repeat) |

| Answer | Type | About |
| --- | --- | --- |
| `saved` | integer | how many lines were kept |

```json
{"id": "1", "do": "phone.log", "lines": []}
```

#### `phone.streamKeys`

The companion app asks for the stream keys saved in SprigCast (Twitch, YouTube, Kick, TikTok with its server URL), to go live from the phone. Only a paired device can ask, and the PC asks the person first: the first call shows Send / Don't Send and answers waiting; ask again every 2 s until it answers places, or declined (Don't Send, or no answer in 60 s).

| Answer | Type | About |
| --- | --- | --- |
| `waiting` | boolean | the PC is still asking the person: ask again in 2 s |
| `places` | array | after Send: {place, service (twitch, youtube or kick), name, shape, server, key} for each place with a saved key |

```json
{"id": "1", "do": "phone.streamKeys"}
```

#### `phone.thumb`

A small picture of a Phone leaf as SprigCast shows it now, for the companion app's leaf cards (JPEG, base64). Ask while the card is on screen, at most every 10 s.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `code` | yes | string | the leaf's code (phone.cameras) |
| `maxSide` | no | integer | its longer side at most this many pixels (default 160, 32-480) |

| Answer | Type | About |
| --- | --- | --- |
| `jpeg` | string | the picture, JPEG as base64 |
| `width` | integer | its width |
| `height` | integer | its height |

```json
{"id": "1", "do": "phone.thumb", "code": "Name"}
```

#### `phone.update`

The companion app says how its phone is doing, when it changes (at most every 30 s): its battery, shown on the Phone leaf's pop-up.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `code` | yes | string | the leaf's code (phone.cameras) |
| `battery` | no | object | {pct: 0-100, charging: true/false} |
| `paused` | no | boolean | true while the app's Privacy Pause is on: the leaf shows its Stand By card |

```json
{"id": "1", "do": "phone.update", "code": "Name"}
```

### place

#### `place.set`

Switch a place on or off for the next Go live, and/or its test mode (Twitch: the stream reaches Twitch but viewers never see it).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `place` | yes | string | id from places.list (id, name or service) |
| `on` | no | boolean | true or false |
| `bandwidth_test` or `bandwidthTest` | no | boolean | true or false (only places whose service has a test mode) |
| `bitrateKbps` | no | integer, 500 to 50000 | 500 to 50000: its bitrate for the next Go live |
| `audio` | no | `stream` \| `vod` | stream (everything) or vod (VOD-safe: less the sounds kept out of VODs) |
| `enhanced` | no | boolean | Twitch: Enhanced Broadcasting on or off (true or false), where this computer has it |
| `enhancedMaxKbps` | no | integer, 0 to 100000 | Twitch, with Enhanced: 0 to 100000, the most bandwidth for all qualities (0: Twitch decides) |
| `enhancedMaxTracks` | no | integer, 0 to 5 | Twitch, with Enhanced: 0 to 5, the most qualities to send (0: Twitch decides) |

```json
{"id": "1", "do": "place.set", "place": "Name"}
```

#### `place.start`

While live: start sending to one more place (switched on for next time too).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `place` | yes | string | id from places.list (id, name or service) |

```json
{"id": "1", "do": "place.start", "place": "Name"}
```

#### `place.stop`

While live: stop sending to one place (the others keep going; the last one ends the stream).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `place` | yes | string | id from places.list (id, name or service) |

```json
{"id": "1", "do": "place.stop", "place": "Name"}
```

#### `places.list`

Where the stream goes (Twitch, YouTube...), each one's shape and if it's on. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `places` | array | {id, service, shape, on, bitrateKbps, name, fullName, ready, problem, size, fps}, plus enhanced, enhancedMaxKbps, enhancedMaxTracks (0: Twitch decides) and bandwidth_test where the service has them |

```json
{"id": "1", "do": "places.list"}
```

### point

#### `points.bigWins`

The points games' board, as !bigwins: this month's biggest single wins and the longest win streak.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `count` | no | integer, 1 to 10, default `10` | 1 to 10 (10) |

| Answer | Type | About |
| --- | --- | --- |
| `wins` | array | {user, platform, best}: this month's biggest single wins, biggest first |
| `streak` | ['object', 'null'] | {user, best}: the longest win streak; null when none |

```json
{"id": "1", "do": "points.bigWins"}
```

#### `points.games`

Turn the points games on or off (no on: toggle): all of them, or one game. Answers whether the games are on and each game's own on.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `game` | no | `roulette` \| `slots` \| `coinflip` \| `duel` \| `pot` | roulette, slots, coinflip, duel or pot (none: every game) |
| `on` | no | boolean | true or false |

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | the points games are on |
| `games` | object | {roulette, slots, coinflip, duel, pot}: each game's own on |

```json
{"id": "1", "do": "points.games"}
```

#### `points.get`

One viewer's Chat Bot Points: what they have, earned this month and all time, and their place on this month's board. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | `twitch` \| `youtube` \| `kick` \| `tiktok` | twitch, youtube, kick or tiktok |
| `user` | yes | string | their name |

| Answer | Type | About |
| --- | --- | --- |
| `user` | string | their name |
| `platform` | string | where they chat |
| `points` | integer | to spend now |
| `month` | integer | earned this month |
| `earned` | integer | earned all time |
| `rank` | integer | place on this month's board (0: none) |

```json
{"id": "1", "do": "points.get", "platform": "twitch", "user": "Name"}
```

#### `points.give`

Give a viewer points, or take some with a negative amount, as a moderator's !givepoints. Answers their new balance.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | `twitch` \| `youtube` \| `kick` \| `tiktok` | twitch, youtube, kick or tiktok |
| `user` | yes | string | their name |
| `amount` | yes | integer, -1000000 to 1000000 | -1000000 to 1000000 |

```json
{"id": "1", "do": "points.give", "platform": "twitch", "user": "Name", "amount": 1}
```

#### `points.top`

The points board, as !top: earned this month (default), all time, or what viewers have to spend now.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `period` | no | `month` \| `all` \| `points`, default `"month"` | month (default), all or points |
| `count` | no | integer, 1 to 50, default `10` | 1 to 50 (10) |

| Answer | Type | About |
| --- | --- | --- |
| `period` | string | as asked |
| `top` | array | {user, platform, score, points}, highest first: score is for the period |

```json
{"id": "1", "do": "points.top"}
```

### poll

#### `poll.end`

End the running poll everywhere and count it.

```json
{"id": "1", "do": "poll.end"}
```

#### `poll.start`

Start one poll everywhere you're live: Twitch's and YouTube's own polls, and on Kick and TikTok chatters type the choice's number. Votes add up into one result.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `title` | yes | string | the question (60 at most) |
| `choices` | yes | array | 2 to 5 choices (25 characters each; YouTube takes 4) |
| `seconds` | yes | number, 15.0 to 1800.0 | how long, 15 to 1800 (default 120) |
| `places` | yes | array | optional: twitch, youtube, kick, tiktok |
| `pointsPerVote` | yes | integer | optional: Twitch channel points for each extra vote (0 off) |

```json
{"id": "1", "do": "poll.start", "title": "Name", "choices": [], "seconds": 15.0, "places": [], "pointsPerVote": 1}
```

#### `poll.status`

The running (or last) poll and Twitch prediction: poll {title, choices, totals, byPlace, winners, open, ends...}, prediction {id, title, outcomes, state, winner}. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `poll` | object | {title, choices, seconds, places, started, ends, open, totals, byPlace, failed, winners} or null |
| `prediction` | object | {id, title, outcomes [{id, title, users, points}], window, started, state, winner} or null |

```json
{"id": "1", "do": "poll.status"}
```

### prediction

#### `prediction.settle`

Lock the running Twitch prediction (no more guesses), pay out the outcome that won, or cancel it (points go back).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `settle` | yes | `lock` \| `resolve` \| `cancel` | lock, resolve or cancel |
| `outcome` | yes | string | resolve: the winning outcome's id or title (name or id) |

```json
{"id": "1", "do": "prediction.settle", "settle": "lock", "outcome": "Name"}
```

#### `prediction.start`

Start a Twitch prediction (channel points).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `title` | yes | string | the question (45 at most) |
| `outcomes` | yes | array | 2 to 10 outcomes (25 characters each) |
| `seconds` | yes | number, 30.0 to 1800.0 | how long guesses are taken, 30 to 1800 |

```json
{"id": "1", "do": "prediction.start", "title": "Name", "outcomes": [], "seconds": 30.0}
```

### record

#### `record.chapter`

Add a chapter mark to the recording at this moment (editors and players list them).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | no | string | the chapter's name (default: Chapter 1, 2...) |

```json
{"id": "1", "do": "record.chapter"}
```

#### `record.pause`

Pause the recording. The file stays open; record.resume carries on in it.

```json
{"id": "1", "do": "record.pause"}
```

#### `record.resume`

Carry on recording in the same file after record.pause.

```json
{"id": "1", "do": "record.resume"}
```

#### `record.start`

Start recording. If the drive is nearly full, nothing starts: doctor_warnings says so.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `force` | no | boolean | true: record anyway |

```json
{"id": "1", "do": "record.start"}
```

#### `record.status`

Recording or not, for how long, the file, and whether it's paused. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | recording |
| `seconds` | number | for how long (when on) |
| `path` | string | the file (when on) |
| `files` | array | every file being written, one per canvas (when on) |
| `paused` | boolean | paused (when on) |

```json
{"id": "1", "do": "record.status"}
```

#### `record.stop`

Stop recording. Answers the files as they are being written (one per canvas); record.saved names them once they are closed and finished (with Save as MP4 on, the .mp4s).

| Answer | Type | About |
| --- | --- | --- |
| `file` | string | the first file, as it is being written |
| `files` | array | every file, one per canvas (record.saved gives their last names) |

```json
{"id": "1", "do": "record.stop"}
```

#### `record.toggle`

Start or stop recording (starting answers like record.start).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `force` | no | boolean | true: record anyway |

```json
{"id": "1", "do": "record.toggle"}
```

#### `record.toggle_pause`

Pause, or carry on after a pause.

```json
{"id": "1", "do": "record.toggle_pause"}
```

### reward

#### `reward.pause`

Pause one of SprigCast's rewards: viewers see it but can't redeem it.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `reward` | yes | string | name or id |
| `platform` | no | string | twitch (default) or kick |

```json
{"id": "1", "do": "reward.pause", "reward": "Name"}
```

#### `reward.resume`

Let viewers redeem a paused reward again.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `reward` | yes | string | name or id |
| `platform` | no | string | twitch (default) or kick |

```json
{"id": "1", "do": "reward.resume", "reward": "Name"}
```

#### `reward.toggle`

Pause a reward if it's open, open it if it's paused.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `reward` | yes | string | name or id |
| `platform` | no | string | twitch (default) or kick |

```json
{"id": "1", "do": "reward.toggle", "reward": "Name"}
```

#### `rewards.list`

Your channel point rewards on Twitch or Kick, SprigCast's own (mine) first. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | no | string | twitch (default) or kick |

| Answer | Type | About |
| --- | --- | --- |
| `rewards` | array | {reward, rewardId, platform, cost, on, paused, mine, prompt, needsInput, cooldownSeconds, maxPerStream, maxPerViewer, skipQueue, color}, SprigCast's own first |

```json
{"id": "1", "do": "rewards.list"}
```

### roll

#### `roll.spin`

Spin a sprig (every place it's shown) or one thing in a bloom.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | no | string | name or id |
| `source` | no | string | name or id (instead of sprig) |
| `in` | no | string | a bloom or sprig: only the one in there (name or id) |
| `seconds` | no | number | how long |
| `turns` | no | integer | whole turns (default: from the speed) |
| `speed` | no | number | turns a second (default: the filter's Speed, 0.5) |
| `direction` | no | string | clockwise, anticlockwise or either (one at random) |
| `added` | no | boolean | true: only where it has a Spin filter already |

```json
{"id": "1", "do": "roll.spin"}
```

### screenshot

#### `screenshot.take`

A picture of what's on air in each shape, or of one source or bloom.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `shape` | no | `both` \| `horizontal` \| `vertical`, default `"both"` | both (default), horizontal or vertical |
| `source` | no | string | just this source (a camera...), name or id |
| `bloom` | no | string | just this bloom, name or id |
| `width` | no | integer | shrink to this width in pixels (keeps the shape) |
| `save` | no | boolean, default `true` | true (default): save PNGs in the recordings folder, under Screenshots |
| `data` | no | boolean | true: send the picture back as base64 PNG (for bots and pages; large) |

```json
{"id": "1", "do": "screenshot.take"}
```

### shop

#### `shop.answer`

Say yes or no to a bought item waiting for your OK (a no gives the points back).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `waitingId` | yes | integer | its n from shop.get's waiting |
| `yes` | yes | boolean | true: yes |

```json
{"id": "1", "do": "shop.answer", "waitingId": 1, "yes": true}
```

#### `shop.get`

The Points Shop: on, sayInChat, items (each: id, name, cost, about, ok ask|now, also, stock (-1 no limit), each, cooldown_s, level, places, on) and waiting (bought items waiting for your OK). *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | the shop is open |
| `sayInChat` | boolean | yes and no are said in chat |
| `items` | array | {id, name, cost, about, ok, also, stock, each, cooldown_s, level, places, on} |
| `waiting` | array | {n, kind, key, name, what, cost, at, id, note}: waiting for your OK |

```json
{"id": "1", "do": "shop.get"}
```

#### `shop.set`

Change the Points Shop: on, sayInChat and/or its whole item list (as shop.get gives it).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | yes | boolean | optional: the shop is open |
| `sayInChat` | yes | boolean | optional: yes and no are said in chat |
| `shopItems` | yes | array | optional: every item (replaces the list) |

```json
{"id": "1", "do": "shop.set", "on": true, "sayInChat": true, "shopItems": []}
```

### sound

#### `sound.balance`

Left/right: -1 left, 0 middle, 1 right. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `balance` | yes | number, -1.0 to 1.0 | -1 to 1 |

```json
{"id": "1", "do": "sound.balance", "sound": "Name", "balance": 1}
```

#### `sound.micFirst`

Lower everything else while your mic talks (ducking).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | yes | boolean | true or false |

```json
{"id": "1", "do": "sound.micFirst", "on": true}
```

#### `sound.monitor`

Who hears a sound: off (the stream only), on (the stream and your headphones) or only (your headphones, never the stream). Monitor Off / On / Only in SprigCast.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `mode` | yes | `off` \| `on` \| `only` | off, on or only |

```json
{"id": "1", "do": "sound.monitor", "sound": "Name", "mode": "off"}
```

#### `sound.musicMode`

Music Mode for one sound (music, instruments): it stays stereo, skips the filters made for speech, never lowers other sounds (ducking), and recordings carry it at 320 kbps.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `on` | yes | boolean | true or false |

```json
{"id": "1", "do": "sound.musicMode", "sound": "Name", "on": true}
```

#### `sound.mute`

Mute or unmute a sound (no muted: toggle). *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `muted` | no | boolean | true or false |

```json
{"id": "1", "do": "sound.mute", "sound": "Name"}
```

#### `sound.toggle`

Mute it if it's on, unmute it if it's muted. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |

```json
{"id": "1", "do": "sound.toggle", "sound": "Name"}
```

#### `sound.type`

Put a sound in one of your Sound types, as the Sound card's Type does (App Split's channels and Live's main types follow it). The old name Browser means Web Pages.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `type` | yes | string | a type's name (sounds.list soundTypes) (a sound type's name (sounds.list soundTypes); Browser means Web Pages) |

```json
{"id": "1", "do": "sound.type", "sound": "Name", "type": "Name"}
```

#### `sound.vodSafe`

Put a sound in or out of the VOD-safe mix (no on: toggle). Places set to VOD-safe sound (place.set audio vod) hear it only while it's on: mute the show's music on YouTube while Twitch keeps it.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `on` | no | boolean | true or false |

```json
{"id": "1", "do": "sound.vodSafe", "sound": "Name"}
```

#### `sound.volume`

Set a sound's volume in dB, or change it by some dB. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sound` | yes | string | name or id |
| `db` | no | number, -100.0 to 26.0 | new volume, -100 to 26 |
| `change` | no | number | dB to add (negative to lower) |

```json
{"id": "1", "do": "sound.volume", "sound": "Name"}
```

#### `sounds.list`

Every sound in the mixer with its volume, mute and monitor, and whether ducking is on. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `sounds` | array | {id, name, kind, muted, volumeDb, balance, monitor, vodSafe, musicMode, type} |
| `ducking` | boolean | Ducking is on |
| `soundTypes` | array | your Sound types in order: {name, color} |

```json
{"id": "1", "do": "sounds.list"}
```

### source

#### `source.get`

A source's settings. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |

| Answer | Type | About |
| --- | --- | --- |
| `id` | string | its id |
| `name` | string | its name |
| `kind` | string | its kind |
| `settings` | object | its settings, as source.set takes them |
| `loaded` | boolean | running now |
| `state` | string | what it's doing, e.g. capturing 1920x1080 (when loaded) |
| `size` | array | [width, height] it draws at (when loaded) |
| `cameraSize` | array | [width, height] the camera sends (a camera, when loaded) |
| `asleep` | boolean | resting while off screen (when loaded) |

```json
{"id": "1", "do": "source.get", "source": "Name"}
```

#### `source.new`

Make a source (a browser page, text, image...). Put it in a bloom with item.add. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | name |
| `kind` | yes | string | browser, text, image, color, media... |
| `settings` | no | object | {key: value}, e.g. url, width, height |

```json
{"id": "1", "do": "source.new", "name": "Name", "kind": "Name"}
```

#### `source.refresh`

Load a web page source again, now.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |

```json
{"id": "1", "do": "source.refresh", "source": "Name"}
```

#### `source.remove`

Remove a source, taking it out of every bloom and sprig it's in. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |

```json
{"id": "1", "do": "source.remove", "source": "Name"}
```

#### `source.rename`

Give a source a new name. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |
| `name` | yes | string | new name |

```json
{"id": "1", "do": "source.rename", "source": "Name", "name": "Name"}
```

#### `source.rotate`

Turn a source to an angle wherever it's shown (0: upright again). *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |
| `degrees` | yes | number, -3600.0 to 3600.0 | clockwise, -3600 to 3600 |

```json
{"id": "1", "do": "source.rotate", "source": "Name", "degrees": 1}
```

#### `source.set`

Change some of a source's settings: text, a browser page's url, an image file, a color... *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |
| `settings` | yes | object | {key: value} |

```json
{"id": "1", "do": "source.set", "source": "Name", "settings": {}}
```

#### `source.standBy`

Show the joke "Please Stand By" card in place of a camera, capture card or phone leaf, or take it down. The stream goes on; the camera stays open (its light stays on) so it comes back at once. source.changed says when it changes (settings.stand_by).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | yes | string | name or id |
| `on` | no | boolean | true or false (default: switch it) |

```json
{"id": "1", "do": "source.standBy", "source": "Name"}
```

#### `sources.list`

Every source (cameras, text, browser pages, images, sounds...). *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `sources` | array | {id, name, kind, filters (how many)} |

```json
{"id": "1", "do": "sources.list"}
```

### sprig

#### `sprig.addToBlooms`

Put a sprig in several blooms at once (Build's Add to Blooms), each on every canvas it has. A bloom that already shows it, or is inside it, is skipped.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id |
| `blooms` | yes | array | the blooms' names or ids |

```json
{"id": "1", "do": "sprig.addToBlooms", "sprig": "Name", "blooms": []}
```

#### `sprig.copyForBloom`

Give one bloom (and its twins) its own copy of a sprig, so changing it there leaves the other blooms that use it alone (Build's edit-once line). Answers the copy's name and id.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id |
| `bloom` | yes | string | the bloom that gets the copy (name or id) |

```json
{"id": "1", "do": "sprig.copyForBloom", "sprig": "Name", "bloom": "Name"}
```

#### `sprig.join`

Make one sprig of two (Garden Check's Make One): every bloom that showed `sprig` shows `into` there instead, each where it was; `into`'s settings win and `sprig` goes.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id (goes) |
| `into` | yes | string | name or id (stays) |

```json
{"id": "1", "do": "sprig.join", "sprig": "Name", "into": "Name"}
```

#### `sprig.link`

Make a vertical sprig the vertical layout of a horizontal one: it takes the horizontal sprig's things and settings, keeps where and how big each thing is, and is called "<name> (Vertical)". Only sprigs or groups holding the same kinds of things, in the same order, can be linked.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id (vertical) |
| `horizontal` | yes | string | name or id |

```json
{"id": "1", "do": "sprig.link", "sprig": "Name", "horizontal": "Name"}
```

#### `sprig.remove`

Remove a sprig in every shape, and take it out of every bloom. Sources only it used go too, except sounds (mics, desktop and app sounds), which always stay. *(can be in one_step)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id |

```json
{"id": "1", "do": "sprig.remove", "sprig": "Name"}
```

#### `sprig.rename`

Give a sprig a new name, in every shape and every bloom it's in. A name already taken gets a number.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id |
| `name` | yes | string | new name |

```json
{"id": "1", "do": "sprig.rename", "sprig": "Name", "name": "Name"}
```

#### `sprig.state`

Switch a sprig to one of its Live states (null: as built).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id |
| `state` | yes | string or null | state name or null |

```json
{"id": "1", "do": "sprig.state", "sprig": "Name", "state": "Name"}
```

#### `sprig.unlink`

A linked vertical sprig becomes its own again, with its own copy of each thing (same settings, same place).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprig` | yes | string | name or id of the vertical one |

```json
{"id": "1", "do": "sprig.unlink", "sprig": "Name"}
```

#### `sprigs.list`

Every sprig, its Live states and the state showing. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `sprigs` | array | {id, name, state, states, shapes} |

```json
{"id": "1", "do": "sprigs.list"}
```

### sprout

#### `sprouts.list`

Your Sprouts (when this happens, do these things): id, name and on; what's running and who's waiting in line. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `sprouts` | array | {id, name, on} |
| `running` | array | {id, sprout, name, user, platform, step, skipped, trying} |
| `waiting` | array | the same, the next first |

```json
{"id": "1", "do": "sprouts.list"}
```

#### `sprouts.run`

Start a Sprout, or put it in the line. values: what its {value:name} fill-ins say this time.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprout` | yes | string | name or id |
| `values` | no | object | an object, like {"color": "red"} |

| Answer | Type | About |
| --- | --- | --- |
| `running` | array | as sprouts.list |
| `waiting` | array | as sprouts.list |

```json
{"id": "1", "do": "sprouts.run", "sprout": "Name"}
```

#### `sprouts.setValue`

Set a value your Sprouts keep. Sprouts that wait for it to change start.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | the value's name |
| `words` | yes | string | what it is now |

| Answer | Type | About |
| --- | --- | --- |
| `now` | string | what it is now, as its kind holds it |

```json
{"id": "1", "do": "sprouts.setValue", "name": "Name", "words": "Name"}
```

#### `sprouts.signal`

Send a signal: every Sprout that waits for it starts (or goes on), with words as its {message}.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | the signal's name |
| `words` | no | string | what it says |

| Answer | Type | About |
| --- | --- | --- |
| `started` | integer | how many it started |

```json
{"id": "1", "do": "sprouts.signal", "name": "Name"}
```

#### `sprouts.stop`

Stop a Sprout (none named: all of them): what it changed goes back at once.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `sprout` | no | string | name or id |
| `waiting` | no | boolean | true: the ones waiting in line too (their points go back) |

| Answer | Type | About |
| --- | --- | --- |
| `stopped` | integer | how many were running |

```json
{"id": "1", "do": "sprouts.stop"}
```

#### `sprouts.values`

The values your Sprouts keep: name, kind (text, whole, decimal, yesno or list), start, each (every viewer has their own), lasts (always, stream or run), now, and how many viewers have one.

| Answer | Type | About |
| --- | --- | --- |
| `values` | array | {name, kind, start, each, lasts, now (null when each viewer has one), viewers} |

```json
{"id": "1", "do": "sprouts.values"}
```

### stream

#### `stream.marker`

Mark this moment: a Twitch stream marker while live on Twitch, and a chapter in the recording while recording. where says which got it.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `label` | no | string | the mark's name (default: Chapter 1, 2...) |

| Answer | Type | About |
| --- | --- | --- |
| `ok` | boolean | marked |
| `where` | array | what got it: recording, twitch |

```json
{"id": "1", "do": "stream.marker"}
```

#### `stream.start`

Go live to every place that's switched on; the answer lists them (places). If the Stream doctor would warn first, nothing starts: doctor_warnings lists them. places: the ids you expect to go live; if the places switched on differ, nothing starts (places_differ lists them).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `force` | no | boolean | true: go live past the doctor's warnings |
| `places` | no | array | list of place ids from places.list: go live only if exactly these are switched on |

```json
{"id": "1", "do": "stream.start"}
```

#### `stream.status`

Live or not, for how long, dropped frames, and each place on its own. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `on` | boolean | live |
| `seconds` | number | for how long (when on) |
| `frames` | integer | frames sent (when on) |
| `skipped` | integer | frames skipped (when on) |
| `bytes` | integer | bytes sent (when on) |
| `reconnecting` | boolean | a place is trying again (when on) |
| `places` | array | each place on its own: {place, name, service, shape, state, ...} |

```json
{"id": "1", "do": "stream.status"}
```

#### `stream.stop`

End the stream.

```json
{"id": "1", "do": "stream.stop"}
```

#### `stream.toggle`

Go live, or end the stream (going live answers like stream.start).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `force` | no | boolean | true: go live past the doctor's warnings |

```json
{"id": "1", "do": "stream.toggle"}
```

### transition

#### `transition.get`

The usual transition, its length and (Move) how it moves. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `kind` | string | the usual transition |
| `ms` | integer | how long |
| `easing` | string | its easing |
| `unmatched` | string | what a Move does with something only one bloom has |
| `kinds` | array | every kind |
| `easings` | array | every easing |
| `unmatched_choices` | array | every unmatched word |

```json
{"id": "1", "do": "transition.get"}
```

#### `transition.set`

Change the usual transition, its length and (Move) how it moves.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `kind` | no | `cut` \| `fade` \| `move` \| `slide` \| `swipe` \| `wipe` \| `leaf` \| `bloom` \| `stinger` | cut, fade, move, slide, swipe, wipe, leaf, bloom, stinger |
| `ms` | no | integer, 50 to 20000 | length in milliseconds, 50 to 20000 |
| `easing` | no | `smooth` \| `ease_out` \| `ease_in` \| `linear` \| `spring` | Move only: smooth, ease_out, ease_in, linear, spring |
| `unmatched` | no | `fade` \| `scale` \| `slide` | Move only, what only one bloom shows: fade, scale, slide |

```json
{"id": "1", "do": "transition.set"}
```

### twitch

#### `twitch.pin`

Pin a line in your Twitch chat (chat.recent's id), for some seconds or until the stream ends. Pinning on your stream is chat.pin.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `id` | yes | string | the Twitch line's id (a Twitch chat line's id (chat.recent)) |
| `seconds` | yes | number, 30.0 to 1800.0 | optional: 30 to 1800; leave out for until the stream ends |

```json
{"id": "Name", "do": "twitch.pin", "seconds": 30.0}
```

#### `twitch.unpin`

Unpin the line pinned in your Twitch chat.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `id` | yes | string | the pinned line's id |

```json
{"id": "Name", "do": "twitch.unpin"}
```

### viewers

#### `viewers.counts`

While live: how many watch on each platform (YouTube, Twitch, Kick), read at most once a minute; never waits. A platform not live: live false; viewers null: no number yet.

```json
{"id": "1", "do": "viewers.counts"}
```

### youtube

#### `youtube.viewers`

While live on YouTube: how many watch, in all and on each YouTube stream (read from YouTube at most once a minute; never waits). Not live there or not signed in: live false.

```json
{"id": "1", "do": "youtube.viewers"}
```

## Store plugin actions

These come with a store plugin. While it isn't added, the action answers `plugin_missing` naming the plugin to add. `plugins.list` says which are added.

### Acorn Toss

#### `acorns.clear`

Wipe every splat and sticky mess off the stream.

```json
{"id": "1", "do": "acorns.clear"}
```

#### `acorns.get`

Acorn Toss now: {paused, onStream, onScreen}. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `paused` | boolean | viewers' throws are paused |
| `onStream` | boolean | Acorn Toss is on stream now |
| `onScreen` | integer | throws flying or splatted now |

```json
{"id": "1", "do": "acorns.get"}
```

#### `acorns.pause`

Pause viewers' throws and clean the screen: nothing is taken from anyone meanwhile.

| Answer | Type | About |
| --- | --- | --- |
| `paused` | boolean | true |

```json
{"id": "1", "do": "acorns.pause"}
```

#### `acorns.resume`

Take viewers' throws again.

| Answer | Type | About |
| --- | --- | --- |
| `paused` | boolean | false |

```json
{"id": "1", "do": "acorns.resume"}
```

#### `acorns.special`

Play one of Acorn Toss's specials on the stream, as a test (nothing is paid).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `special` | yes | string | owl, rain, tar, barrage, quake and the rest (an Acorn Toss special's id (acorns.special)) |
| `x` | no | number, 0.0 to 1.0 | 0 to 1 across |
| `y` | no | number, 0.0 to 1.0 | 0 to 1 down |
| `name` | no | string | who threw it |
| `note` | no | string | its message, where it has one |

| Answer | Type | About |
| --- | --- | --- |
| `played` | string | the special's id |

```json
{"id": "1", "do": "acorns.special", "special": "Name"}
```

#### `acorns.throw`

Throw something at the stream with Acorn Toss.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | no | string | acorn, berry, pinecone, leaves, mud (default acorn) (name or id) |
| `x` | no | number, 0.0 to 1.0 | 0 to 1 across |
| `y` | no | number, 0.0 to 1.0 | 0 to 1 down |

```json
{"id": "1", "do": "acorns.throw"}
```

#### `acorns.togglePause`

Pause viewers' throws, or take them again.

| Answer | Type | About |
| --- | --- | --- |
| `paused` | boolean | paused now |

```json
{"id": "1", "do": "acorns.togglePause"}
```

### Ad Break Countdown

#### `adbreak.get`

When the next Twitch ad break comes, how long one playing has left (seconds) and the snoozes left. *(looks only)*

```json
{"id": "1", "do": "adbreak.get"}
```

#### `adbreak.snooze`

Push Twitch's next ad break back 5 minutes (while you have snoozes left).

```json
{"id": "1", "do": "adbreak.snooze"}
```

### Alerts

#### `alerts.get`

My Alerts: each one's name and whether it's on, and whether the queue is paused. *(looks only)*

```json
{"id": "1", "do": "alerts.get"}
```

#### `alerts.pause`

Hold the alerts waiting (the one showing finishes).

```json
{"id": "1", "do": "alerts.pause"}
```

#### `alerts.play`

Play one of My Alerts, by its name.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | the alert's name |
| `viewer` | no | string | who started it, shown on the alert |
| `text` | no | string | their message |

```json
{"id": "1", "do": "alerts.play", "name": "Name"}
```

#### `alerts.resume`

Let the waiting alerts show again.

```json
{"id": "1", "do": "alerts.resume"}
```

#### `alerts.skip`

End the alert showing now.

```json
{"id": "1", "do": "alerts.skip"}
```

#### `alerts.test`

Show a made-up alert (follow, sub, resub, gift, cheer, raid, redeem, hype).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `kind` | yes | string | string |

```json
{"id": "1", "do": "alerts.test", "kind": "Name"}
```

### Audio Visualizer

#### `visualizer.set`

Change an audio visualizer's look (no source: every one).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Audio visualizer (default: all of them) (name or id) |
| `style` | no | `bars` \| `wave` \| `circle` \| `line` | bars, wave, circle or line |
| `color` | no | string | color like #4fd88f |
| `peak_color` or `peakColor` | no | string | color the tips light up to |
| `sensitivity` | no | number, 0.05 to 10.0 | 0.05 to 10 (1 is normal) |

```json
{"id": "1", "do": "visualizer.set"}
```

### Break & End Guard

#### `break.end`

End the break now and put back what was on air.

```json
{"id": "1", "do": "break.end"}
```

#### `break.get`

Whether you're on a break, and when the next break and the limit come (seconds). *(looks only)*

```json
{"id": "1", "do": "break.get"}
```

#### `break.later`

Put the next break off.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `minutes` | no | number | how many minutes (default 30) |

```json
{"id": "1", "do": "break.later"}
```

#### `break.pause`

Pause Break & End Guard (breaks and the stream limit hold still) or resume it.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | no | boolean | true pauses, false resumes (default: switch) |

```json
{"id": "1", "do": "break.pause"}
```

#### `break.start`

Start a break now: your Break bloom goes on air.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `minutes` | no | number | how long (default: Break minutes) |

```json
{"id": "1", "do": "break.start"}
```

#### `end.in`

The stream limit comes this many minutes from now (sooner or later).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `minutes` | no | number | how many minutes from now (default 15; 0.5 is 30 seconds) |

```json
{"id": "1", "do": "end.in"}
```

#### `end.later`

Move the stream limit later.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `minutes` | no | number | how many minutes (default 60) |

```json
{"id": "1", "do": "end.later"}
```

#### `end.stop`

Stop the ending (ad, raid, offline): stay live.

```json
{"id": "1", "do": "end.stop"}
```

### Canopy Quiz

#### `quiz.accept`

Canopy Quiz: count an answer right after all (everyone who typed it).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `answer` | yes | string | the answer as typed (what a viewer typed (Canopy Quiz)) |

```json
{"id": "1", "do": "quiz.accept", "answer": "Name"}
```

#### `quiz.answers`

Canopy Quiz: every different answer to the clue on now (or the last one), how many typed it and whether it counts, with the right answer (for the host only).

```json
{"id": "1", "do": "quiz.answers"}
```

#### `quiz.close`

Canopy Quiz: open answers now (while the clue is read), or close them and show the answer.

```json
{"id": "1", "do": "quiz.close"}
```

#### `quiz.end`

Canopy Quiz: end the game now; Leaves are paid for the scores so far.

```json
{"id": "1", "do": "quiz.end"}
```

#### `quiz.get`

Canopy Quiz: the game on now, its board, the clue and the scores. *(looks only)*

```json
{"id": "1", "do": "quiz.get"}
```

#### `quiz.nextRound`

Canopy Quiz: go to the next round now (or the end, in the last round).

```json
{"id": "1", "do": "quiz.nextRound"}
```

#### `quiz.open`

Canopy Quiz: open a tile (column and row from 1, top left first); none for SprigCast's pick.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `column` | no | integer | category from 1, left to right (1 = the first column) |
| `row` | no | integer | row from 1, top down (1 = the cheapest tile) |

```json
{"id": "1", "do": "quiz.open"}
```

#### `quiz.pause`

Canopy Quiz: pause the game (the clock stops).

```json
{"id": "1", "do": "quiz.pause"}
```

#### `quiz.reject`

Canopy Quiz: count an answer wrong after all (everyone who typed it).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `answer` | yes | string | the answer as typed (what a viewer typed (Canopy Quiz)) |

```json
{"id": "1", "do": "quiz.reject", "answer": "Name"}
```

#### `quiz.resume`

Canopy Quiz: carry on after a pause.

```json
{"id": "1", "do": "quiz.resume"}
```

#### `quiz.skip`

Canopy Quiz: drop the clue on now (nobody scores) and go back to the board.

```json
{"id": "1", "do": "quiz.skip"}
```

#### `quiz.start`

Canopy Quiz: start a new game (a paused one carries on).

```json
{"id": "1", "do": "quiz.start"}
```

#### `quiz.undo`

Canopy Quiz: take back the last right-or-wrong ruling.

```json
{"id": "1", "do": "quiz.undo"}
```

### Chat Walkers

#### `walkers.clear`

Every walker walks off.

```json
{"id": "1", "do": "walkers.clear"}
```

#### `walkers.get`

Who's walking now, and as which critter. *(looks only)*

```json
{"id": "1", "do": "walkers.get"}
```

#### `walkers.house`

Keep this many house walkers on the hill (the garden's own, marked "(house)"; 0 for none), until SprigCast closes. The House Walkers setting is the saved one.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `count` | yes | integer, 0 to 30 | how many (0 to 30) |

```json
{"id": "1", "do": "walkers.house", "count": 1}
```

#### `walkers.royale`

Open a Battle Royale now. House walkers join when the join time is up, so it runs even if no viewer joins.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `entry` | no | integer | points to get in (default 0) |

```json
{"id": "1", "do": "walkers.royale"}
```

#### `walkers.teams`

Open a Team Battle now: viewers !join (or !join acorn / !join dew), Acorn vs Dew.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `entry` | no | integer | points to get in (default 0) |

```json
{"id": "1", "do": "walkers.teams"}
```

#### `walkers.test`

Made-up walkers come in (even off air), to see how it looks.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `count` | no | integer | how many (default 10) |

```json
{"id": "1", "do": "walkers.test"}
```

#### `walkers.tourney`

Open a Tournament now: up to 16 viewers !join a bracket, one match at a time.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `entry` | no | integer | points to get in (default 0) |

```json
{"id": "1", "do": "walkers.tourney"}
```

### Chat Word Counter

#### `wordcount.add`

Add to the chat word count (negative takes some off).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `amount` | no | integer | how many (default 1) |

```json
{"id": "1", "do": "wordcount.add"}
```

#### `wordcount.get`

How many times chat said the word this stream. *(looks only)*

```json
{"id": "1", "do": "wordcount.get"}
```

#### `wordcount.reset`

The chat word count back to 0.

```json
{"id": "1", "do": "wordcount.reset"}
```

### Countdown

#### `countdown.add`

Add seconds to the countdown; negative takes time off.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `seconds` | yes | number | how many seconds |
| `source` | no | string | which Countdown (default: the ones on air; with none on air, every one) (name or id) |

```json
{"id": "1", "do": "countdown.add", "seconds": 1}
```

#### `countdown.get`

Where the countdown is, without changing it. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Countdown (default: the one on air, else the first) (name or id) |

```json
{"id": "1", "do": "countdown.get"}
```

#### `countdown.pause`

Pause the countdown.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Countdown (default: the ones on air; with none on air, every one) (name or id) |

```json
{"id": "1", "do": "countdown.pause"}
```

#### `countdown.reset`

The countdown back to the start, stopped.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Countdown (default: the ones on air; with none on air, every one) (name or id) |

```json
{"id": "1", "do": "countdown.reset"}
```

#### `countdown.start`

Start the countdown, or carry on after a pause. seconds or minutes starts a fresh one.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `seconds` | no | number | a countdown of this many seconds, from the start |
| `minutes` | no | number | the same in minutes |
| `source` | no | string | which Countdown (default: the ones on air; with none on air, every one) (name or id) |

```json
{"id": "1", "do": "countdown.start"}
```

#### `countdown.toggle`

Start the countdown, or pause it if it's going.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Countdown (default: the ones on air; with none on air, every one) (name or id) |

```json
{"id": "1", "do": "countdown.toggle"}
```

### Critter Battles

#### `battles.clear`

End the Critter Battle on now and drop the ones waiting and the open challenges (nobody wins; nothing is said in chat).

```json
{"id": "1", "do": "battles.clear"}
```

#### `battles.get`

The Critter Battle on now, and how many wait. *(looks only)*

```json
{"id": "1", "do": "battles.get"}
```

#### `battles.test`

A made-up Critter Battle now (even off air), to see how it looks.

```json
{"id": "1", "do": "battles.test"}
```

### Critter Bingo

#### `bingo.call`

Call the next critter now.

```json
{"id": "1", "do": "bingo.call"}
```

#### `bingo.get`

The game of Critter Bingo now. *(looks only)*

```json
{"id": "1", "do": "bingo.get"}
```

#### `bingo.mark`

Tick one of Your Squares off: it happened on stream.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | the square: its number on your list (1, 2 ...), its words, or a part of them |

```json
{"id": "1", "do": "bingo.mark", "name": "Name"}
```

#### `bingo.start`

Start a game of Critter Bingo.

```json
{"id": "1", "do": "bingo.start"}
```

#### `bingo.stop`

End the game of Critter Bingo.

```json
{"id": "1", "do": "bingo.stop"}
```

### Critter Catch

#### `crittercatch.critter`

How many Keepers have caught a critter, and the first few of them.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `num` | yes | integer, 1 to 151 | the critter's number, 1 to 151 |

| Answer | Type | About |
| --- | --- | --- |
| `number` | integer | as asked |
| `count` | integer | how many Keepers have it |
| `keepers` | array | the first six, as crittercatch.keepers, with caughtLevel (0: not known) |

```json
{"id": "1", "do": "crittercatch.critter", "num": 1}
```

#### `crittercatch.end`

The critter on screen wanders off.

```json
{"id": "1", "do": "crittercatch.end"}
```

#### `crittercatch.get`

The critter on screen, when the next one comes and this month's top Keepers. *(looks only)*

| Answer | Type | About |
| --- | --- | --- |
| `critter` | ['object', 'null'] | {name, number, rarity, glimmer, level, secondsLeft, caughtBy, types, health}: health 0 to 1; null when none is on screen |
| `paused` | boolean | no visits until resumed |
| `nextInSeconds` | ['integer', 'null'] | until the next visit; null when none is planned |
| `top` | array | {name, caught}: this month's top three Keepers |
| `keepers` | integer | how many Keepers have a Field Journal |
| `live` | boolean | visits come by themselves |
| `visits` | integer | critters that visited this stream |
| `caught` | integer | catches this stream |
| `glimmers` | integer | Glimmers caught this stream |

```json
{"id": "1", "do": "crittercatch.get"}
```

#### `crittercatch.guide`

The critter guide: all 151 with their facts. It never changes while SprigCast is open, so ask once and keep it.

| Answer | Type | About |
| --- | --- | --- |
| `critters` | array | {number, name, rarity, types, stage, entry, kind, home, snack, strong, weak, growsFrom, growsInto, growsAt}, in number order |
| `pictures` | string | changes when any crittercatch.picture does |

```json
{"id": "1", "do": "crittercatch.guide"}
```

#### `crittercatch.keeper`

One Keeper's Field Journal and partner critter.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `keeperId` | yes | string | from crittercatch.keepers |

| Answer | Type | About |
| --- | --- | --- |
| `keeperId` | string | as asked |
| `keeper` | string | the viewer's name |
| `place` | string | twitch, youtube, kick or tiktok |
| `caught` | integer | different critters caught |
| `glimmers` | integer | different Glimmers caught |
| `month` | integer | catches this month |
| `title` | string | their Keeper title (empty: none yet) |
| `partner` | ['object', 'null'] | {number, glimmer, level, xp, xpNeeded, growsAt, health, fullHealth, effect}: growsAt is null when it's full grown, health is 0 to 1 of fullHealth, effect is its status effect (empty: none); null when they have no partner |
| `items` | array | {id, name, kind, count}: what they carry; every Basket is listed, count 0 or more |
| `numbers` | array | the numbers of the critters caught |
| `glimmerNumbers` | array | the numbers caught as a Glimmer |
| `levels` | object | number: the highest level they caught it at |

```json
{"id": "1", "do": "crittercatch.keeper", "keeperId": "Name"}
```

#### `crittercatch.keepers`

Everyone with a catch or a partner critter, for a list in an app.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `search` | no | string | part of a name |
| `offset` | no | integer | skip this many (0) |
| `limit` | no | integer, 1 to 50, default `50` | 1 to 50 (50) |
| `sort` | no | `caught` \| `month` \| `name`, default `"caught"` | caught (default), month (only who caught one this month) or name |

| Answer | Type | About |
| --- | --- | --- |
| `keepers` | array | {keeperId, keeper, place, caught, glimmers, month, title, partner}: keeper is the viewer's name, caught and glimmers count different critters, partner is {number, glimmer, level} or null |
| `total` | integer | Keepers matching search |

```json
{"id": "1", "do": "crittercatch.keepers"}
```

#### `crittercatch.pause`

No more visits until resumed.

```json
{"id": "1", "do": "crittercatch.pause"}
```

#### `crittercatch.picture`

A critter's picture: WebP, 256 x 256, in base64. Keep it until the guide's pictures mark changes.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `num` | yes | integer, 1 to 151 | the critter's number, 1 to 151 |
| `glimmer` | no | boolean | true for its Glimmer colors |

| Answer | Type | About |
| --- | --- | --- |
| `webp` | string | the picture in base64 |

```json
{"id": "1", "do": "crittercatch.picture", "num": 1}
```

#### `crittercatch.recap`

Show this stream's Stream Recap card on the stage for 20 seconds.

```json
{"id": "1", "do": "crittercatch.recap"}
```

#### `crittercatch.resetMonth`

Start this month's catches again (Field Journals stay).

```json
{"id": "1", "do": "crittercatch.resetMonth"}
```

#### `crittercatch.resume`

Visits start again.

```json
{"id": "1", "do": "crittercatch.resume"}
```

#### `crittercatch.shop`

What viewers can buy for Critter Catch with Chat Bot Points, and whether the shop is open.

| Answer | Type | About |
| --- | --- | --- |
| `open` | boolean | viewers can buy now |
| `items` | array | {id, name, kind, does, points}: kind is basket, healing, energy or cure, points is the price of one in Chat Bot Points |

```json
{"id": "1", "do": "crittercatch.shop"}
```

#### `crittercatch.spawn`

Send a critter now (a random one, or the one named).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `critter` | no | string | a critter's name or number (default: a random one) |

```json
{"id": "1", "do": "crittercatch.spawn"}
```

### Critter Faces

#### `faces.off`

Take a viewer's Critter Faces pick off now (your own filter comes back).

```json
{"id": "1", "do": "faces.off"}
```

#### `faces.wear`

Put on a Critter Faces filter for a while.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `face` | yes | string | a face (sloth, bunny, bear, fox, cat, lion, skull, butterfly, love, sparkle, shades, glasses, hearts, stache, crown, flowers, horns, mask, beard, wigpink, wigcurly, astronaut, santa, reindeer, witch, mushroom, banana, apple, lemon, lime, pear, pomegranate, kiwi, onion, tomato, strawberry, carrot, broccoli, pineapple, bigeyes, tiny, grin, rainbow, sparks, blinks, pumpkin, snowman, potato, egg) (a Critter Faces filter (faces.wear)) |
| `seconds` | no | number | how long (30) |
| `name` | no | string | who picked it |

```json
{"id": "1", "do": "faces.wear", "face": "Name"}
```

### Critter Memes

#### `memes.show`

Show a meme with Critter Memes.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `picture` | no | string | c:<critter> or my:<your picture> |
| `top` | no | string | top line |
| `bottom` | no | string | bottom line |
| `name` | no | string | who made it |
| `mood` | no | `random` \| `shocked` \| `angry` \| `crying` \| `dizzy` \| `hyped` \| `love` \| `sleepy` \| `confused` \| `dancing` \| `nervous` | random, shocked, angry, crying, dizzy, hyped, love, sleepy, confused, dancing or nervous |
| `look` | no | `classic` \| `bubble` \| `polaroid` | classic, bubble or polaroid |

```json
{"id": "1", "do": "memes.show"}
```

#### `memes.skip`

Take the meme on screen off now.

```json
{"id": "1", "do": "memes.skip"}
```

### Death Count

#### `deaths.add`

One more death (or amount more). The gravestone pops up with the new count.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `amount` | no | integer | how many (default 1) |
| `source` | no | string | which Death Count (default: all of them) (name or id) |

```json
{"id": "1", "do": "deaths.add"}
```

#### `deaths.get`

The death count, without showing it. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Death Count (default: all of them) (name or id) |

```json
{"id": "1", "do": "deaths.get"}
```

#### `deaths.remove`

One less death (or amount less), never below 0.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `amount` | no | integer | how many (default 1) |
| `source` | no | string | which Death Count (default: all of them) (name or id) |

```json
{"id": "1", "do": "deaths.remove"}
```

#### `deaths.reset`

Back to 0 deaths.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Death Count (default: all of them) (name or id) |

```json
{"id": "1", "do": "deaths.reset"}
```

#### `deaths.set`

Set the death count to a number.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `count` | yes | integer | the new count |
| `source` | no | string | which Death Count (default: all of them) (name or id) |

```json
{"id": "1", "do": "deaths.set", "count": 1}
```

#### `deaths.show`

Pop the gravestone up with the count as it is.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Death Count (default: all of them) (name or id) |

```json
{"id": "1", "do": "deaths.show"}
```

### Discord

#### `discord.get`

What the Discord plugin sends: on, and each of live, chat, clips, screenshots, alerts, recap and mod_log (switched on and linked to a channel). *(looks only)*

```json
{"id": "1", "do": "discord.get"}
```

#### `discord.post`

Post a message in the Discord plugin's Going Live channel.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | the message |

```json
{"id": "1", "do": "discord.post", "text": "Name"}
```

### Doodle Patch

#### `doodles.take_down`

Take the viewer's drawing on screen off now (Doodle Patch).

```json
{"id": "1", "do": "doodles.take_down"}
```

### Emote Wall

#### `emotes.burst`

Send a shower of one emote across the Emote Wall.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `emote` | yes | string | a picture link (https) (https picture link) |
| `count` | no | integer | how many (default 40) |

```json
{"id": "1", "do": "emotes.burst", "emote": "Name"}
```

#### `emotes.clear`

Take every emote off the Emote Wall.

```json
{"id": "1", "do": "emotes.clear"}
```

### Fan Crown

#### `fancrown.get`

Who holds the Fan Crown, its price, and this month's leaderboard. *(looks only)*

```json
{"id": "1", "do": "fancrown.get"}
```

#### `fancrown.reset`

Take the Fan Crown back and start the price again (scores stay).

```json
{"id": "1", "do": "fancrown.reset"}
```

#### `fancrown.resetMonth`

Start the Fan Crown and this month's scores again.

```json
{"id": "1", "do": "fancrown.resetMonth"}
```

### First Five

#### `firstfive.get`

This stream's First Five places, the month's leaderboard and past winners. *(looks only)*

```json
{"id": "1", "do": "firstfive.get"}
```

#### `firstfive.reset`

Clear this stream's First Five places (1st opens again while live).

```json
{"id": "1", "do": "firstfive.reset"}
```

#### `firstfive.resetMonth`

Start this month's First Five scores again (no winner is said).

```json
{"id": "1", "do": "firstfive.resetMonth"}
```

### Goal Tracker

#### `goal.add`

Add to a goal (amount, default 1; below 0 takes off).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `goal` | yes | `1` \| `2` \| `3` | 1, 2 or 3 |
| `amount` | no | integer | how much (default 1) |

```json
{"id": "1", "do": "goal.add", "goal": 1}
```

#### `goal.get`

Every goal's name, count and target. *(looks only)*

```json
{"id": "1", "do": "goal.get"}
```

#### `goal.set`

Set a goal's count, target and Raise Target By (a met goal moves on by this much; 0: it stays).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `goal` | yes | `1` \| `2` \| `3` | 1, 2 or 3 |
| `count` | no | integer | the count |
| `target` | no | integer | the target |
| `raiseBy` | no | integer | how much the target goes up when met, 0 for never |

```json
{"id": "1", "do": "goal.set", "goal": 1}
```

### Hydration

#### `hydrate.get`

How many sips this stream, whether it's showing, and when the next one is. *(looks only)*

```json
{"id": "1", "do": "hydrate.get"}
```

#### `hydrate.show`

Show the Hydration card now (and count a sip).

```json
{"id": "1", "do": "hydrate.show"}
```

#### `hydrate.snooze`

Put the next Hydration reminder off (10 minutes, or minutes).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `minutes` | no | number | how many minutes (default 10) |

```json
{"id": "1", "do": "hydrate.snooze"}
```

### Instant Replay

#### `replay.play`

Play the last seconds back on stream (every Instant Replay, or one).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id of an Instant Replay (default: all) |
| `seconds` | no | number | how far back, 1-120 |
| `speed` | no | number | 1 normal, 0.5 slow motion (0.25-1) |

```json
{"id": "1", "do": "replay.play"}
```

#### `replay.save`

Save This Replay: the replay that just played (or the last seconds) as a file in the recordings folder's Clips. Answers with the file names; replay.saved says when each is written.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id of an Instant Replay (default: all) |

```json
{"id": "1", "do": "replay.save"}
```

#### `replay.status`

Each Instant Replay: on air, seconds ready, playing, and chat's cooldown left. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id of an Instant Replay (default: all) |

```json
{"id": "1", "do": "replay.status"}
```

#### `replay.stop`

End a replay that's playing (it wipes out).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id of an Instant Replay (default: all) |

```json
{"id": "1", "do": "replay.stop"}
```

### Letter Race

#### `letterrace.get`

Letter Race: the round on now and this month's board. *(looks only)*

```json
{"id": "1", "do": "letterrace.get"}
```

#### `letterrace.next`

Letter Race: score this round now and start the next.

```json
{"id": "1", "do": "letterrace.next"}
```

#### `letterrace.start`

Letter Race: start a round now, also before you go live.

```json
{"id": "1", "do": "letterrace.start"}
```

#### `letterrace.stop`

Letter Race: stop (the card waits).

```json
{"id": "1", "do": "letterrace.stop"}
```

### Live Count

#### `livecount.get`

The Live count: the total, each platform's number, and whether you're live. *(looks only)*

```json
{"id": "1", "do": "livecount.get"}
```

#### `livecount.set`

Add a platform SprigCast doesn't read itself to the Live count (Facebook...). Send it again at least every 3 minutes; viewers below 0 takes it off.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `platform` | yes | string | the platform's name, e.g. Facebook |
| `viewers` | yes | integer | how many watch there now |

```json
{"id": "1", "do": "livecount.set", "platform": "Name", "viewers": 1}
```

### Lucky Leaf Wheel

#### `wheel.get`

Lucky Leaf Wheel: the game on now, its board, the letters called and the scores. *(looks only)*

```json
{"id": "1", "do": "wheel.get"}
```

### Name Tag

#### `nametag.show`

Slide the name tag in again.

```json
{"id": "1", "do": "nametag.show"}
```

### News Ticker

#### `ticker.add`

Add a message to the end of the News ticker.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | the message |
| `source` | no | string | which News ticker (default: every one) (name or id) |

```json
{"id": "1", "do": "ticker.add", "text": "Name"}
```

#### `ticker.get`

Every News ticker message, its number and whether it's on. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which News ticker (default: the first) (name or id) |

```json
{"id": "1", "do": "ticker.get"}
```

#### `ticker.hide`

Stop showing a News ticker message (it stays in Messages).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `number` | no | integer | which message: 1 is the first |
| `text` | no | string | or its words |
| `source` | no | string | which News ticker (default: every one) (name or id) |

```json
{"id": "1", "do": "ticker.hide"}
```

#### `ticker.remove`

Take a message out of the News ticker.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `number` | no | integer | which message: 1 is the first |
| `text` | no | string | or its words |
| `source` | no | string | which News ticker (default: every one) (name or id) |

```json
{"id": "1", "do": "ticker.remove"}
```

#### `ticker.set`

Every News ticker message at once.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `messages` | yes | array or string | the messages, one a line (or a list) |
| `source` | no | string | which News ticker (default: every one) (name or id) |

```json
{"id": "1", "do": "ticker.set", "messages": []}
```

#### `ticker.show`

Show a News ticker message again.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `number` | no | integer | which message: 1 is the first |
| `text` | no | string | or its words |
| `source` | no | string | which News ticker (default: every one) (name or id) |

```json
{"id": "1", "do": "ticker.show"}
```

#### `ticker.toggle`

Show a News ticker message if it's off, hide it if it's on.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `number` | no | integer | which message: 1 is the first |
| `text` | no | string | or its words |
| `source` | no | string | which News ticker (default: every one) (name or id) |

```json
{"id": "1", "do": "ticker.toggle"}
```

### PNGtuber

#### `pngtuber.expression`

Show one of the PNGtuber's expressions.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `expression` | yes | string | the expression's name |
| `seconds` | no | number | only for this many seconds, then back (default: until changed) |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.expression", "expression": "Name"}
```

#### `pngtuber.expressions`

The PNGtuber's expressions and the one showing.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.expressions"}
```

#### `pngtuber.next`

The PNGtuber's next expression (A-Z, after default).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `seconds` | no | number | only for this many seconds, then back (default: until changed) |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.next"}
```

#### `pngtuber.outfit`

Put on one of the PNGtuber's saved outfits.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `outfit` | yes | string | the outfit's name |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.outfit", "outfit": "Name"}
```

#### `pngtuber.outfits`

The PNGtuber's saved outfits and the one it's wearing.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.outfits"}
```

#### `pngtuber.react`

A quick PNGtuber reaction, for a follow, a sub or a raid: hop, sparkle or shake.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `reaction` | yes | `hop` \| `sparkle` \| `shake` | hop, sparkle or shake |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.react", "reaction": "hop"}
```

#### `pngtuber.reset`

Back to the PNGtuber's default expression.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which PNGtuber (default: all of them) (name or id) |

```json
{"id": "1", "do": "pngtuber.reset"}
```

### Picture Peek

#### `picturepeek.get`

Picture Peek: the round on now and this month's board. *(looks only)*

```json
{"id": "1", "do": "picturepeek.get"}
```

#### `picturepeek.next`

Picture Peek: the next picture now.

```json
{"id": "1", "do": "picturepeek.next"}
```

#### `picturepeek.reveal`

Picture Peek: show the answer now.

```json
{"id": "1", "do": "picturepeek.reveal"}
```

#### `picturepeek.start`

Picture Peek: start a round now, also before you go live.

```json
{"id": "1", "do": "picturepeek.start"}
```

#### `picturepeek.stop`

Picture Peek: stop (the card waits).

```json
{"id": "1", "do": "picturepeek.stop"}
```

### Pinned Message

#### `pin.clear`

Take the pinned message down.

```json
{"id": "1", "do": "pin.clear"}
```

#### `pin.get`

The pinned message, if any. *(looks only)*

```json
{"id": "1", "do": "pin.get"}
```

#### `pin.set`

Pin a message on stream (Pinned message).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | the message |
| `user` | no | string | who said it |

```json
{"id": "1", "do": "pin.set", "text": "Name"}
```

### Pond Cast

#### `pondcast.book`

Pond Cast: a viewer's Fishing Book, and the size boards.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `viewer` | no | string | the viewer's name (left out: only the boards). |
| `what` | no | string | a type (shark, ray, crustacean, shellfish, squid, fish) or a fish's name, for the boards. (a type of fish or a fish's name) |

```json
{"id": "1", "do": "pondcast.book"}
```

#### `pondcast.clear`

Pond Cast: empty the line of waiting casts.

```json
{"id": "1", "do": "pondcast.clear"}
```

#### `pondcast.get`

Pond Cast: who's casting, the line, the spot, the tournament and this month's board. *(looks only)*

```json
{"id": "1", "do": "pondcast.get"}
```

#### `pondcast.move`

Pond Cast: move to the next fishing spot.

```json
{"id": "1", "do": "pondcast.move"}
```

#### `pondcast.pause`

Pond Cast: pause the pond.

```json
{"id": "1", "do": "pondcast.pause"}
```

#### `pondcast.resume`

Pond Cast: carry on after a pause.

```json
{"id": "1", "do": "pondcast.resume"}
```

#### `pondcast.skip`

Pond Cast: end the cast on the pond now.

```json
{"id": "1", "do": "pondcast.skip"}
```

#### `pondcast.tournament`

Pond Cast: start a tournament, or end the one on now.

```json
{"id": "1", "do": "pondcast.tournament"}
```

### Random Clip Player

#### `clips.get`

The clip playing: its title, who clipped it and its game. *(looks only)*

```json
{"id": "1", "do": "clips.get"}
```

#### `clips.next`

Skip to the next clip.

```json
{"id": "1", "do": "clips.next"}
```

### Roll Call

#### `rollcall.get`

This month's Roll Call check-ins, most first. *(looks only)*

```json
{"id": "1", "do": "rollcall.get"}
```

#### `rollcall.resetMonth`

Start this month's Roll Call counts again.

```json
{"id": "1", "do": "rollcall.resetMonth"}
```

### Stream Timer

#### `timer.add`

Add seconds to a countdown (or a stopwatch); negative takes time off.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `seconds` | yes | number | how many seconds |
| `source` | no | string | which Stream timer (default: every stopwatch and countdown) (name or id) |

```json
{"id": "1", "do": "timer.add", "seconds": 1}
```

#### `timer.get`

Where the stream timer is, without changing it. *(looks only)*

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Stream timer (default: the first) (name or id) |

```json
{"id": "1", "do": "timer.get"}
```

#### `timer.pause`

Pause the stream timer.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Stream timer (default: every stopwatch and countdown) (name or id) |

```json
{"id": "1", "do": "timer.pause"}
```

#### `timer.reset`

The stream timer back to the start, stopped.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Stream timer (default: every stopwatch and countdown) (name or id) |

```json
{"id": "1", "do": "timer.reset"}
```

#### `timer.start`

Start the stream timer, or carry on after a pause. minutes starts a fresh countdown.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `minutes` | no | number | a countdown of this many minutes, from the start |
| `source` | no | string | which Stream timer (default: every stopwatch and countdown) (name or id) |

```json
{"id": "1", "do": "timer.start"}
```

#### `timer.toggle`

Start the stream timer, or pause it if it's going.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | which Stream timer (default: every stopwatch and countdown) (name or id) |

```json
{"id": "1", "do": "timer.toggle"}
```

### Streamer Punishments

#### `punish.add`

Put an exercise on the owed list, as its reward does.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | an exercise of yours |
| `viewer` | no | string | who it's from |

```json
{"id": "1", "do": "punish.add", "name": "Name"}
```

#### `punish.clear`

Clear the owed list.

```json
{"id": "1", "do": "punish.clear"}
```

#### `punish.done`

The exercise in progress is done (switches back to the bloom you were on).

```json
{"id": "1", "do": "punish.done"}
```

#### `punish.get`

The exercise in progress, what's owed and this month's totals. *(looks only)*

```json
{"id": "1", "do": "punish.get"}
```

#### `punish.next`

Start the next owed exercise.

```json
{"id": "1", "do": "punish.next"}
```

#### `punish.off`

Put the exercise in progress back on the owed list.

```json
{"id": "1", "do": "punish.off"}
```

#### `punish.resetMonth`

Start this month's exercise totals again.

```json
{"id": "1", "do": "punish.resetMonth"}
```

### Text to Speech

#### `tts.clear`

Drop every line waiting to be said.

```json
{"id": "1", "do": "tts.clear"}
```

#### `tts.pause`

Hold the lines waiting (the one speaking finishes).

```json
{"id": "1", "do": "tts.pause"}
```

#### `tts.resume`

Let the waiting lines be said again.

```json
{"id": "1", "do": "tts.resume"}
```

#### `tts.say`

Say something out loud with Text to Speech.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `text` | yes | string | string |

```json
{"id": "1", "do": "tts.say", "text": "Name"}
```

#### `tts.skip`

Stop the line being said now.

```json
{"id": "1", "do": "tts.skip"}
```

### Tier Vote

#### `tiervote.approve`

Tier Vote: let one of chat's ideas in, or all of them with no item.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | str? (one idea's words; every idea when left out) |

```json
{"id": "1", "do": "tiervote.approve", "item": "Name"}
```

#### `tiervote.ask`

Tier Vote: ask chat for ideas for a list on this topic.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `topic` | yes | string | str? (what the ideas are for) |

```json
{"id": "1", "do": "tiervote.ask", "topic": "Name"}
```

#### `tiervote.finish`

Tier Vote: my own list is done.

```json
{"id": "1", "do": "tiervote.finish"}
```

#### `tiervote.get`

Tier Vote: the list, the item being voted on, the votes so far and chat's ideas. *(looks only)*

```json
{"id": "1", "do": "tiervote.get"}
```

#### `tiervote.move`

Tier Vote, I Rank It Myself: put an item in a tier (at a place in it), or back in the tray with no tier.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `item` | yes | string | str (one item's name) |
| `tier` | yes | string | str? (S, A, B, C, D or F; left out, the item goes back to the tray) |
| `at` | yes | integer | int? (its place in the tier, counted from 0; the end when left out) |

```json
{"id": "1", "do": "tiervote.move", "item": "Name", "tier": "Name", "at": 1}
```

#### `tiervote.next`

Tier Vote: place this item now.

```json
{"id": "1", "do": "tiervote.next"}
```

#### `tiervote.pause`

Tier Vote: pause this item's clock.

```json
{"id": "1", "do": "tiervote.pause"}
```

#### `tiervote.pick`

Tier Vote: your own tier for this item (its name or its row's number), beside chat's.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `tier` | yes | `S` \| `A` \| `B` \| `C` \| `D` \| `F` | str |

```json
{"id": "1", "do": "tiervote.pick", "tier": "S"}
```

#### `tiervote.resume`

Tier Vote: the clock goes on.

```json
{"id": "1", "do": "tiervote.resume"}
```

#### `tiervote.skip`

Tier Vote: leave this item off the list.

```json
{"id": "1", "do": "tiervote.skip"}
```

#### `tiervote.start`

Tier Vote: the next list now, or the one named.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `list` | yes | string | str? (a list's topic, or its number) |

```json
{"id": "1", "do": "tiervote.start", "list": "Name"}
```

#### `tiervote.stop`

Tier Vote: stop (the card waits).

```json
{"id": "1", "do": "tiervote.stop"}
```

### Video Requests

#### `vr.add`

Add a YouTube video to the Video Requests list (checked first).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `link` | yes | string | string (YouTube video link) |
| `user` | no | string | string |

```json
{"id": "1", "do": "vr.add", "link": "Name"}
```

#### `vr.clear`

Empty the list (the video playing goes on; points go back).

```json
{"id": "1", "do": "vr.clear"}
```

#### `vr.list`

Video Requests: the one playing and the list, next first. *(looks only)*

```json
{"id": "1", "do": "vr.list"}
```

#### `vr.move`

Move a request to a place in the list (0 = next).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `entry` | yes | string | string (request id (from vr.list)) |
| `index` | yes | integer | integer |

```json
{"id": "1", "do": "vr.move", "entry": "Name", "index": 1}
```

#### `vr.pause`

Pause Video Requests (the video holds; none starts).

```json
{"id": "1", "do": "vr.pause"}
```

#### `vr.playNow`

Play this request now.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `entry` | yes | string | string (request id (from vr.list)) |

```json
{"id": "1", "do": "vr.playNow", "entry": "Name"}
```

#### `vr.remove`

Take a request off the list (its points go back).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `entry` | yes | string | string (request id (from vr.list)) |

```json
{"id": "1", "do": "vr.remove", "entry": "Name"}
```

#### `vr.resume`

Play Video Requests again.

```json
{"id": "1", "do": "vr.resume"}
```

#### `vr.skip`

Skip the video playing; the next one starts.

```json
{"id": "1", "do": "vr.skip"}
```

### Voice Changer

#### `voice_changer.get`

Whether the voice changer is on, the voice picked and the mic it is linked to. *(looks only)*

```json
{"id": "1", "do": "voice_changer.get"}
```

#### `voice_changer.switch`

Switch the voice changer on or off (on: true or false; left out, it flips). The voice picked is kept.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `on` | no | boolean | true or false (left out: the other way) |

```json
{"id": "1", "do": "voice_changer.switch"}
```

### Word Bloom

#### `wordbloom.end`

Word Bloom: end the game now (its finds count); nothing starts until Start.

```json
{"id": "1", "do": "wordbloom.end"}
```

#### `wordbloom.get`

Word Bloom: the level on now, this month's board and the best rounds. *(looks only)*

```json
{"id": "1", "do": "wordbloom.get"}
```

#### `wordbloom.next`

Word Bloom: next level now (this level's finds count).

```json
{"id": "1", "do": "wordbloom.next"}
```

#### `wordbloom.pause`

Word Bloom: pause the game (the card waits).

```json
{"id": "1", "do": "wordbloom.pause"}
```

#### `wordbloom.practice`

Word Bloom: a practice round while not live (nothing is saved or said in chat).

```json
{"id": "1", "do": "wordbloom.practice"}
```

#### `wordbloom.restart`

Word Bloom: this level again with new letters.

```json
{"id": "1", "do": "wordbloom.restart"}
```

#### `wordbloom.resume`

Word Bloom: carry on after a pause.

```json
{"id": "1", "do": "wordbloom.resume"}
```

#### `wordbloom.shuffle`

Word Bloom: shuffle the petals.

```json
{"id": "1", "do": "wordbloom.shuffle"}
```

#### `wordbloom.start`

Word Bloom: start a game (a new one from level 1 after one ended; a paused one carries on).

```json
{"id": "1", "do": "wordbloom.start"}
```

#### `wordbloom.startOver`

Word Bloom: start over at level 1.

```json
{"id": "1", "do": "wordbloom.startOver"}
```

### community

#### `ignore.add`

Add a name to the Ignore List (place: twitch, youtube or kick; none: every place).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | string |
| `place` | yes | string | string (id, name or service) |

```json
{"id": "1", "do": "ignore.add", "name": "Name", "place": "Name"}
```

#### `ignore.get`

The Ignore List: known bots on or off, your own account on or off, the names you added and your Chat Bot accounts (always ignored). *(looks only)*

```json
{"id": "1", "do": "ignore.get"}
```

#### `ignore.remove`

Take a name off the Ignore List (with the place it was added for).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `name` | yes | string | string |
| `place` | yes | string | string (id, name or service) |

```json
{"id": "1", "do": "ignore.remove", "name": "Name", "place": "Name"}
```

#### `ignore.set`

Change the Ignore List: knownBots, ownAccount, names (every name, replacing the list). What isn't given stays.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `knownBots` | yes | boolean | boolean |
| `ownAccount` | yes | boolean | boolean |
| `names` | yes | array | array |

```json
{"id": "1", "do": "ignore.set", "knownBots": true, "ownAccount": true, "names": []}
```

#### `queue.list`

Every queue: blocking, paused, what's on screen, how many wait. *(looks only)*

```json
{"id": "1", "do": "queue.list"}
```

#### `queue.pause`

Pause a queue by name (none given: every queue): its redemptions wait.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `queue` | yes | string | string (queue name) |

```json
{"id": "1", "do": "queue.pause", "queue": "Name"}
```

#### `queue.resume`

Resume a queue by name (none given: every queue).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `queue` | yes | string | string (queue name) |

```json
{"id": "1", "do": "queue.resume", "queue": "Name"}
```

### events

#### `events.test`

Send a made-up stream event to every plugin and app, to try alerts without waiting for a real one. Apps hear it as alert.<kind> with test true. Nothing is said in chat.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `kind` | no | string | follow (default), sub, resub, gift, cheer, raid, redeem, share, likes, online, offline, ad or hype |
| `platform` | no | string | twitch (default), youtube, kick or tiktok |

```json
{"id": "1", "do": "events.test"}
```

### now_playing

#### `nowplaying.get`

The song Now playing shows (while its card is on screen). *(looks only)*

```json
{"id": "1", "do": "nowplaying.get"}
```

### quick_looks

#### `look.blur`

Blur something for a while.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number, 0.5 to 600.0 | 0.5 to 600 (10) |
| `size` | no | integer, 1 to 64 | 1 to 64 pixels (16) |

```json
{"id": "1", "do": "look.blur"}
```

#### `look.flash`

Brighten something to white for a moment, then fade back. One at a time over everything: one asked for too soon waits (startsIn).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number, 0.5 to 10.0 | 0.5 to 10 (3) |
| `soft` | no | boolean, default `true` | true (default): slower fades, 80% white at most |

```json
{"id": "1", "do": "look.flash"}
```

#### `look.shake`

Shake something for a moment.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number, 0.5 to 600.0 | 0.5 to 600 (1) |
| `strength` | no | `light` \| `medium` \| `strong`, default `"medium"` | light, medium (default) or strong |

```json
{"id": "1", "do": "look.shake"}
```

#### `look.stop`

Take these looks off early.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `look` | no | `flash` \| `shake` \| `blur` \| `tint` | flash, shake, blur or tint (without it: all four) |

```json
{"id": "1", "do": "look.stop"}
```

#### `look.tint`

Color something for a while.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | name or id |
| `sprig` | no | string | name or id (instead of source) |
| `in` | no | string | a bloom or sprig: only the one in there (without it: everywhere it shows) (name or id) |
| `seconds` | no | number, 0.5 to 600.0 | 0.5 to 600 (10) |
| `color` | no | string | like #ff4040 |
| `strength` | no | integer, 0 to 100, default `100` | 0 to 100 (100) |

```json
{"id": "1", "do": "look.tint"}
```

### voice_actions

#### `voice.list`

The voices voice.set knows. *(looks only)*

```json
{"id": "1", "do": "voice.list"}
```

#### `voice.set`

Change the streamer's voice for a while. One at a time: one asked for while another plays waits its turn (startsIn).

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `voice` | yes | string | a voice's id or name, or Surprise |
| `seconds` | no | number, 3.0 to 600.0, default `30` | 3 to 600 (30) |
| `source` | no | string | a sound's name or id (without it: the mics) |
| `by` | no | string | who asked for it (a viewer's name) |

```json
{"id": "1", "do": "voice.set", "voice": "Name"}
```

#### `voice.stop`

Back to the normal voice now, and none waiting.

| Field | Needed | Type | About |
| --- | --- | --- | --- |
| `source` | no | string | a sound's name or id (without it: every one) |

```json
{"id": "1", "do": "voice.stop"}
```

### wheel_puzzle

#### `wheel.call`

Lucky Leaf Wheel: play chat's letter now, without waiting for the clock.

```json
{"id": "1", "do": "wheel.call"}
```

#### `wheel.end`

Lucky Leaf Wheel: end the game now; Leaves are paid for the scores so far.

```json
{"id": "1", "do": "wheel.end"}
```

#### `wheel.pause`

Lucky Leaf Wheel: pause the game (the clock stops).

```json
{"id": "1", "do": "wheel.pause"}
```

#### `wheel.resume`

Lucky Leaf Wheel: carry on after a pause.

```json
{"id": "1", "do": "wheel.resume"}
```

#### `wheel.skip`

Lucky Leaf Wheel: show this puzzle's answer and go to the next one.

```json
{"id": "1", "do": "wheel.skip"}
```

#### `wheel.spin`

Lucky Leaf Wheel: spin the wheel (when it waits for a spin).

```json
{"id": "1", "do": "wheel.spin"}
```

#### `wheel.start`

Lucky Leaf Wheel: start a new game (a paused one carries on).

```json
{"id": "1", "do": "wheel.start"}
```

## Other names

Newer names for older actions (both work):

- `doodles.takeDown` is `doodles.take_down`
- `filter.share` is `filters.share`
- `group.addToBlooms` is `sprig.addToBlooms`
- `group.copyForBloom` is `sprig.copyForBloom`
- `group.remove` is `sprig.remove`
- `group.rename` is `sprig.rename`
- `group.state` is `sprig.state`
- `groups.list` is `sprigs.list`
- `record.togglePause` is `record.toggle_pause`
- `voiceChanger.get` is `voice_changer.get`
- `voiceChanger.switch` is `voice_changer.switch`

Fields that name exactly one thing by its id, never by a name:

- `bloomId` in place of `bloom`
- `sprigId` in place of `sprig`
- `sourceId` in place of `source`
- `itemId` in place of `item`
- `soundId` in place of `sound`
- `mediaId` in place of `media`
- `filterId` in place of `filter`
- `placeId` in place of `place`
- `rewardId` in place of `reward`
- `groupId` in place of `group`

## Events

Ask for groups (`"bloom"`) or single events by name (`"place.changed"`) in `events`. With API 0 an event comes as `{"event": name, ...fields}`; with API 1 as `{"event", "group", "data", "at"}`, its fields under `data` in camelCase. High-volume groups come only when asked for by name.

### every app events

| Event | Fields | About |
| --- | --- | --- |
| `app.closing` | none | SprigCast is closing or turning its API off; every app gets it. The connection closes next: look again in a second or two, it's often a restart. |

### bloom events

| Event | Fields | About |
| --- | --- | --- |
| `bloom.shown` | `bloom` string, `bloomId` string, `shape` string | A bloom went on air. |
| `blooms.changed` | `blooms` array | Blooms were added, removed or renamed. |

### item events

| Event | Fields | About |
| --- | --- | --- |
| `item.changed` | `bloom` string, `sprig` string, `shape` string, `item` string, `itemId` string, `visible` boolean, `blooms` array | Something in a bloom or sprig was shown or hidden. |
| `item.moved` | `bloom` string, `sprig` string, `shape` string, `item` string, `itemId` string, `x` number, `y` number, `scale_x` number, `scale_y` number, `rotation` number, `align` string, `crop` object, `bounds` string | Something was moved, sized, cropped or turned, by hand or by an app. |
| `items.changed` | `bloom` string, `sprig` string, `shape` string, `items` array | Something was added to or taken out of a bloom or sprig. |

### sprig events

| Event | Fields | About |
| --- | --- | --- |
| `sprig.state` | `sprig` string, `sprigId` string, `state` string | A sprig switched Live state. |

### sound events

| Event | Fields | About |
| --- | --- | --- |
| `sound.changed` | `id` string, `name` string, `muted` boolean, `volumeDb` number, `balance` number, `monitor` string, `vodSafe` boolean, `musicMode` boolean, `type` string | A sound's mute, volume, balance, monitor (off, on, only) or VOD-safe mix changed. |
| `sound.ducking` | `on` boolean | Ducking (lower everything else while your mic talks) was turned on or off. |

### filter events

| Event | Fields | About |
| --- | --- | --- |
| `effect.ended` | `source` string, `sourceId` string, `effect` string, `reason` string | A timed effect (Hide it, Barrel Roll, Freeze) ended. |
| `filter.changed` | `source` string, `id` string, `name` string, `kind` string, `on` boolean, `settings` object, `added` array | A filter was added, switched or changed. |
| `filter.removed` | `source` string, `id` string, `name` string | A filter was removed. |

### source events

| Event | Fields | About |
| --- | --- | --- |
| `source.changed` | `source` string, `sourceId` string, `settings` object | A source's settings changed. |
| `sources.changed` | `sources` array, `added` array, `removed` boolean, `renamed` array | Sources were added, removed or renamed. |

### output events

| Event | Fields | About |
| --- | --- | --- |
| `camera.changed` | `on` boolean | SprigCast Camera was turned on or off. |
| `clip.saved` | `files` array | A clip's files are written. |
| `clips.changed` | `on` boolean | Clips were made ready or stopped. |
| `optimize.finished` | `applied` boolean, `changes` array, `restart` boolean | Optimize for this PC closed: applied says if anything was, changes names each change, restart says the canvas waits for the next start. |
| `place.changed` | `place` string, `name` string, `service` string, `shape` string, `state` string, `was` string, `reconnects` integer, `dropped` boolean | One place started, dropped, is trying again, came back or stopped. |
| `record.changed` | `on` boolean | Recording started or stopped. |
| `record.paused` | `paused` boolean | The recording was paused or carried on. |
| `record.saved` | `files` array | A stopped recording's files are closed and finished, under their last names (with Save as MP4 on, the .mp4s). |
| `stream.changed` | `on` boolean | The stream started or ended. |

### transition events

| Event | Fields | About |
| --- | --- | --- |
| `transition.changed` | `kind` string, `ms` integer | The usual transition changed. |

### media events

| Event | Fields | About |
| --- | --- | --- |
| `media.changed` | `media` string, `id` string, `file` string, `loop` boolean, `state` string, `position` number, `duration` number | A video or sound file played, paused, stopped or ended. |

### custom events

| Event | Fields | About |
| --- | --- | --- |
| `custom` | `data` boolean | Sent by another app with app.broadcast. |

### plugin events

| Event | Fields | About |
| --- | --- | --- |
| `ad.ended` | `seconds` number, `during` string | The Twitch ad finished. (Break & End Guard plugin) |
| `ad.started` | `seconds` number, `during` string | A Twitch ad started, during a break or the end. (Break & End Guard plugin) |
| `break.ended` | `onBreak` boolean, `breakLeft` number, `nextBreakIn` number, `endIn` number | A break ended. (Break & End Guard plugin) |
| `break.started` | `onBreak` boolean, `breakLeft` number, `nextBreakIn` number, `endIn` number | A break started. (Break & End Guard plugin) |
| `countdown.changed` | `source` string, `seconds` number, `running` boolean, `done` boolean, `text` string | A countdown changed. (Countdown plugin) |
| `countdown.done` | `source` string | A countdown reached 0 on screen. (Countdown plugin) |
| `crittercatch.changed` | `what` array | Something to read again, at most once a second: game (crittercatch.get) and/or keepers (crittercatch.keepers, .keeper, .critter and .shop). (Critter Catch plugin) |
| `deaths.changed` | `count` integer | The death count changed. (Death count plugin) |
| `end.changed` | `step` string, `seconds` number, `raid` string, `raidLogin` string, `list` string | The ending moved on a step: ad, wait, raid, offline or stopped. (Break & End Guard plugin) |
| `goal.changed` | `goals` array | A goal's count or target changed (a sub, follow or cheer, a hotkey or an app). (Goal tracker plugin) |
| `move.changed` | `source` string, `in` string, `at` string, `sprig` string | Something's Move played: it's away (moved) or home. (Move plugin) |
| `nowplaying.changed` | `playing` boolean, `title` string, `artist` string, `album` string, `app` string, `length` number, `position` number | The song changed, paused or jumped while the card is on screen. (Now playing plugin) |
| `plugins.changed` | `plugins` array, `added` array, `removed` boolean | A plugin was added or removed. |
| `pngtuber.expression` | `expression` string | The expression changed. (PNGtuber plugin) |
| `replay.ended` | `source` string, `sourceId` string, `reason` string | A replay ended. (Instant replay plugin) |
| `replay.saved` | `source` string, `sourceId` string, `file` string | Save This Replay wrote its file (file is empty, with error, when it couldn't). (Instant replay plugin) |
| `replay.started` | `source` string, `sourceId` string, `seconds` number, `speed` number | A replay started playing. (Instant replay plugin) |
| `snap.taken` | none | A screenshot became a polaroid on stream. (Snap plugin) |
| `sprouts.changed` | none | A Sprout started, ended or joined the line, or your Sprouts changed: read sprouts.list again. |
| `stream.limit` | none | The stream limit is close. (Break & End Guard plugin) |
| `timer.changed` | `source` string, `mode` string, `seconds` number, `running` boolean, `done` boolean, `text` string | A stream timer changed. (Stream timer plugin) |
| `timer.done` | `source` string | A countdown reached 0 on screen. (Stream timer plugin) |

### garden events

| Event | Fields | About |
| --- | --- | --- |
| `garden.changed` | `garden` string | Another garden is in use. |
| `gardens.changed` | `gardens` array | Gardens were added, removed or renamed. |

### path events

| Event | Fields | About |
| --- | --- | --- |
| `path.changed` | `path` string | Another path is in use. |
| `paths.changed` | `paths` array | Paths were added, removed or renamed. |

### alert events

| Event | Fields | About |
| --- | --- | --- |
| `alert.ad` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | An ad break started on Twitch; amount is its seconds. |
| `alert.cheer` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone cheered: Twitch bits (amount), a YouTube Super Chat, Kick's Kicks or a TikTok gift (money says what was paid, as the platform shows it; TikTok: coins in amount, the gift in reward). |
| `alert.follow` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone followed. |
| `alert.gift` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone gifted subs; amount says how many (user empty: anonymous). |
| `alert.hype` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | A Hype Train started on Twitch; amount is its level. |
| `alert.likes` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Your TikTok LIVE reached a like milestone; amount is the likes so far, user who reached it. |
| `alert.offline` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | The channel went offline there. |
| `alert.online` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | The channel went live on that platform. |
| `alert.raid` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone raided in; amount is how many viewers came. |
| `alert.redeem` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | A viewer redeemed a channel point reward: reward, reward_id, amount (points), text (what they typed); ref is the redemption's id. |
| `alert.resub` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone subscribed again; amount is their months in all, text their message. |
| `alert.share` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone shared your TikTok LIVE (once a viewer a session). |
| `alert.sub` | `platform` string, `kind` string, `user` string, `user_id` string, `amount` number, `text` string, `reward` string, `reward_id` string, `tier` string, `money` string, `test` boolean, `id` string, `ref` string, `picture` string | Someone subscribed (tier says which; YouTube: a new member). |

### meters events

High volume: only when asked for by name.

| Event | Fields | About |
| --- | --- | --- |
| `meters` | `levels` object | Sound levels, about 15 a second; only when asked for by name. |

### chat events

High volume: only when asked for by name.

| Event | Fields | About |
| --- | --- | --- |
| `chat.batch` | `events` array, `skipped` integer | A phone linked from away from home gets every chat event in these, never one by one: events is the events in order, each just as it would have come alone; skipped is how many older lines a flood left out. At most one about every 1.5 seconds. |
| `chat.cleared` | `platform` string, `userId` string | A chatter's lines were removed (a timeout or ban), or the whole chat when userId is empty. |
| `chat.deleted` | `platform` string, `id` string | A moderator deleted one line. |
| `chat.modes.changed` | `places` array | Chat modes changed (chat.modes.set): places as chat.modes.get. |
| `chat.pinned` | `platform` string, `id` string, `until` ['number', 'null'] | A chat line was pinned on stream (chat.pin). until: when it comes down, in seconds since 1970, or null until unpinned. |
| `chat.received` | `platform` string, `id` string, `user` string, `userId` string, `text` string, `color` string, `badges` array, `action` boolean, `notice` boolean, `kind` string, `amountText` string, `time` number, `first` boolean, `parts` array, `badgeInfo` array, `room` string, `who` string | A chat line from Twitch, YouTube, Kick or TikTok, as the Chat panel shows it (parts: the words in order, {text} or an emote picture {emote, url, w, h}, w and h at 28 tall). badgeInfo: {id, title, url} for each badge (url empty for now; badges keeps the plain names). first: their first line in this channel (Twitch). notice: an event the platform announced (sub, raid); kind and amountText say which. time: when it came, in seconds since 1970. room: on YouTube, the live video it was written in (a channel live twice, horizontal and vertical, has a chat for each; empty elsewhere). who: you, bot (yours or a well-known one), listed (on your Ignore List) or viewer. |
| `chat.status` | `places` array | How reading chat is going changed: places has {platform, state, why?} for twitch, youtube and kick; state is connected, connecting, failed or off. |
| `chat.unpinned` | `platform` string, `id` string | The pinned chat line came down (chat.unpin or its seconds ran out). |
| `chatbot.changed` | `timersPaused` boolean, `automod` boolean, `games` boolean | The Chat Bot changed: timersPaused (chatbot.timers), automod (Auto Mod on or off), games (chatbot.games: the points games on or off), or neither when commands were added, removed or renamed (read chatbot.list again). |
| `chatbot.unfollows.changed` | none | The Unfollows list changed (a look found who left or came back): read chatbot.unfollows again. |
| `moderation.needs` | `kind` string, `count` integer | What waits on you as a Twitch moderator changed (moderation.needs has the list): kind is held, unban, suspicious or warned. |
| `poll.changed` | `title` string, `choices` array, `totals` array, `byPlace` object, `open` boolean, `winners` array | The poll started, got votes or ended: as poll.status's poll. |
| `prediction.changed` | `id` string, `title` string, `outcomes` array, `state` string, `winner` string | The Twitch prediction changed: as poll.status's prediction. |

### phone events

High volume: only when asked for by name.

| Event | Fields | About |
| --- | --- | --- |
| `phone.away` | `code` string, `on` boolean, `room` string, `state` string | Camera From Anywhere's state changed for a Phone Camera leaf: off, connecting, watching (ready for the phone), in use (the leaf shows the call), no internet, taken over (another SprigCast with this phone's key) or pair again. |
| `phone.health` | `code` string, `behindMs` integer, `soundBehindMs` integer | How far behind this PC is taking a phone's stream, about once a second while behind, then once with 0: the phone eases its bitrate off (it needn't poll /health). soundBehindMs: how much later its sound arrives than its picture of the same moment (null: not known); also sent while that is 200 ms or more either way. |
| `phone.keyframe` | `code` string | The engine just opened this Phone leaf's stream: the phone sends a keyframe now (at most once a second per leaf). |
| `phone.tally` | `code` string, `onAir` boolean | A Phone leaf went on or off air (showing in a bloom on air while live or recording): the phone shows its On Air dot. |
| `phone.usb` | `usb` boolean, `model` string | A phone plugged in by cable now reaches this PC at 127.0.0.1 (adb reverse of the page's and the API's ports), or no longer does (unplugged, adb stopped): the app can move over to the cable without waiting for its next look. |

## Error codes

| Code | About |
| --- | --- |
| `bad_request` | A field is missing or has the wrong type or value; field and reason say which and why. |
| `not_found` | No such bloom, sprig, item, sound, source, filter or place; what and name say what was asked for. |
| `not_allowed` | It can't be done here, e.g. putting a sprig on air. |
| `busy` | Already doing it (already live), or the name is taken (reason already_exists). |
| `unknown_action` | No such action. |
| `doctor_warnings` | Going live or recording would have asked first: nothing started; warnings lists why, force: true goes ahead. |
| `places_differ` | stream.start was given places and the places switched on aren't exactly those: nothing started; places lists the ones switched on. |
| `plugin_missing` | The action comes with a store plugin that isn't added; the message names it. |
| `declined` | The person at the PC said no (Don't Send), or no one answered in time: nothing was sent. |
| `failed` | Something went wrong inside SprigCast. |

## Error reasons

| Reason | About |
| --- | --- |
| `missing` | A field that's needed wasn't sent. |
| `empty` | A field was sent empty. |
| `wrong_type` | A field has the wrong type (text where a number goes...). |
| `out_of_range` | A number is outside what the field takes. |
| `not_one_of` | A word the field doesn't take. |
| `already_exists` | Something already has that name. |
| `already_running` | It's already going (live, recording). |
| `conflict` | Two spellings of one field (bloom and bloomId) name different things. |
| `not_mine` | Twitch and Kick let only the app that made a reward change it, and SprigCast didn't make this one. |
| `needs_affiliate` | The channel needs Twitch Affiliate or Partner for this (channel points, polls, predictions). |
| `missing_scope` | The sign-in is missing a permission; scope names it, and Settings › Going Live › Destinations reconnects. |
| `not_paired` | Only a paired device (Settings › Connections) may ask this, not a web link or password sign-in. |

## Close codes

| Code | About |
| --- | --- |
| `1001` | SprigCast closed, or its API was turned off (app.closing came first). |
| `4002` | A message wasn't a JSON object. |
| `4009` | Wrong password or key. |
| `4010` | The app asked for an API version SprigCast doesn't speak (hello's apis lists them). |
| `4011` | Wrong or expired pairing code, or too many wrong codes (pairing locks for a minute). |
