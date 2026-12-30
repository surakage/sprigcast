---
title: AI for your chat
group: Using SprigCast
order: 6
summary: An AI that answers people who talk to your bot, sums up chat for you and remembers your community. Free on your own computer, with the AI account you already have (OpenAI, Claude, Gemini and more), or with SlothBloom AI, already set up.
keywords: ai, ai replies, chat bot ai, ollama, llama, local ai, free ai, openai, chatgpt, claude, anthropic, gemini, groq, openrouter, mistral, api key, own account, llm, lm studio, llama.cpp, chatbot ai, chat summary, recap, chat memory, slothbloom ai, membership, ko-fi, discord, join in, welcome message, shoutout, thank you, level up, title, unique messages, random replies, engagement
opens: tool:ai
---

**Tools → Chat → AI** gives your chat an AI model. By default it's free and runs on your own computer, or on another computer at home, with no account or key. If you already pay for an AI service such as OpenAI, you can use that account instead (see [Use your own AI account](#use-your-own-ai-account)). If you'd rather not set anything up, there's [SlothBloom AI](#slothbloom-ai-already-set-up) for a monthly fee. It's off until you turn it on.

It does five things:

- **AI Replies:** answers people who talk to your bot, like "@sproutbot what game is this?".
- **Works with your Chat Bot:** hellos, thank-yous, level-ups and shoutouts come out different each time, and answers know a viewer's level, title, points and streak. The AI only sends those if you turn it on, and then the Chat Bot stops sending its own.
- **Join In:** now and then the bot answers a viewer or asks chat a question by itself, to keep the conversation going. Off unless you turn it on.
- **Chat Summary:** sums up what chat said in the last 10, 30 or 60 minutes, just for you. An optional `!recap` lets viewers who just came in ask what's going on.
- **Chat Memory:** learns short notes from your chat, such as running jokes, what your regulars like and facts about your stream, so replies feel like they know your community. Only the bot writes them; you can back them up or clear them.

## Can my computer run it?

This is only for the free model on your own computer. With [your own AI account](#use-your-own-ai-account) or [SlothBloom AI](#slothbloom-ai-already-set-up) the model runs somewhere else, so any computer can use it.

SprigCast checks when it opens. If this computer can't run a model next to your stream, the free model in **Tools → Chat → AI** is greyed out and says why. You can still use a model on another computer at home. You need at least 8 GB of memory, and either:

- a graphics card (NVIDIA GeForce or RTX, AMD Radeon RX, Intel Arc) or a Mac with an Apple chip, or
- a newer processor with 8 or more threads and 16 GB of memory. The model then runs on the processor, so keep to the smallest model.

## What it answers

- Only lines that talk to the bot: its name with an @ anywhere in the line, or its name as the first word ("sproutbot, are you real?"). Your bot account's name always counts, and you can add other names. With no bot account and no names, it answers to `@bot`.
- One reply at a time. Each viewer gets at most one AI reply per cooldown (30 seconds unless you change it). If the bot is still thinking, new questions are skipped instead of piling up.
- Never for bots, accounts on your Ignore List or your own account. To try it in chat, ask from another account, or use **Test**.
- Replies are one short line, with links removed. They never start with "!" or "/", so the bot can't run a command or a mod action by accident.
- A reply that takes longer than the time limit (30 seconds unless you change it) is dropped quietly.
- The first question after the model has been idle for a few minutes loads it into memory first, which can take up to 2 minutes on a slower computer. That load doesn't count against the time limit. With Ollama, SprigCast asks it to keep the model loaded for 30 minutes after that.

Chat Bot commands, Says phrases and points games still answer first. The AI only answers a line nothing else did, so nobody gets two answers. If someone's first line of the stream is to the bot, their hello and the answer come as one message. It works even with the Chat Bot turned off.

## With your Chat Bot

Open **Tools → Chat → AI → Chat Bot**. Two switches make the AI and the Chat Bot work side by side.

**Take Over From the Chat Bot** makes the AI send these messages, different each time. Each message has one sender: the AI for the ones you pick, the Chat Bot for the rest, never both. Pick which ones:

- **First-Time Hellos** and **Welcome Backs**. The AI sees what the viewer just wrote, so the hello can fit it. If that same line asks the bot something, the hello and the answer come as one message.
- **Thank-Yous** for follows, subs, gifts, raids and cheers.
- **Level-Ups** and new titles.
- **Shoutouts**: `!so` and any other command that gives a shoutout.

Taking a message over also turns it on. For what the AI took over, the Chat Bot window says so under the message. You still turn it off and change the words there: the AI starts from them, and they go out when it can't answer. Where you left a place out under **Places**, the Chat Bot keeps sending its own. Level-ups need **Levels** on in the Chat Bot, and shoutouts need a `!so` command. Timed messages and your other commands always come from the Chat Bot, as you wrote them.

How it does it depends on your AI:

- **Free:** your message goes out as you wrote it, and the model adds a short line of its own after it. Small models mix up names and numbers when they rewrite a whole message, so SprigCast doesn't let them.
- **My Own Account and SlothBloom AI:** the AI says your whole message a new way. SprigCast checks that every name, title and number is still there and that it didn't add numbers of its own.

If the AI is slow, busy or gets something wrong, your message goes out as written, so nobody is left without a hello. In a rush, such as a raid, it words up to 3 messages at once and the rest go out as written. Press **Show an Example** to see one; nothing goes to chat.

**Knows Your Viewers** lets answers use what the Chat Bot knows: the viewer's level, title, points and streak, and your game, stream title, how long you've been live and your commands. It's on unless you turn it off. When a viewer asks for one of those, like "what level am I?", the free model isn't asked at all: the bot gives the plain fact. With the other two choices, SprigCast checks the answer and gives the plain fact if the AI got it wrong. With titles on in **Chat Bot → Levels**, the bot answers with the title too: "Sprout @Fern".

## Join In: the bot talks by itself

Turn on **Join In by Itself** and the bot now and then says something without being asked, while you're live and AI Replies is on.

- **Answers Viewers:** it picks one thing a viewer just said and replies to it, with a real answer or a short question back.
- **Asks Chat Questions:** it asks everyone something easy to answer about what chat is talking about.
- **How Often** sets about how long it waits: 5, 10, 20 or 30 minutes. The exact moment is random, so it doesn't feel like a timer.

It never answers every message. It waits until viewers said at least 3 new lines, so it doesn't talk to an empty chat, and it's told to stay quiet when a line is private, sad or an argument. It never picks bots, accounts on your Ignore List or your own account. It also leaves alone lines the Chat Bot already answered or said hello to, and waits at least 45 seconds after anything else the bot said. With SlothBloom AI, each one counts as a reply, and it stops when a fifth of the month's replies are left, so viewers who ask still get answers.

## Chat Summary and !recap

Press **Sum Up Chat** and pick how far back to look. The summary is a few short points: what chat talked about, questions still waiting for an answer, and the mood. Only you see it.

**Automatic Summary** does this for you every 10, 30 or 60 minutes while AI Replies is on, when chat said at least 5 new lines. Open **Chat Summary** to read the newest one. Turn on **Automatic Recap** to also have the bot post a one-line recap in chat each time, only while you're live. It's off unless you turn it on.

Turn on **!recap** to let viewers ask too. The bot answers in chat with one or two sentences about what's going on, once every 5 minutes for the whole chat. A Chat Bot command of your own named `!recap` wins over this one.

Summaries can miss a joke or get something wrong, so read them as a quick guide.

## Chat Memory

While AI is on, the model reads the newest chat every 150 lines, or every 30 minutes in a quieter chat with at least 20 new lines, and keeps up to 5 short notes worth remembering. Notes about one viewer are only used when that viewer talks to the bot.

- The memory is locked: only the bot writes notes. In **Tools → Chat → AI → Memory** you can see how many notes it has and how much space they take, **Back Up…** a copy, or **Clear Memory**. Notes about YouTube viewers are deleted after 30 days, as YouTube asks.
- Notes are kept one per line in a small text file (`chat-ai-memory.jsonl`). Each new note is added to the end of it. Once the file passes about 5 MB (about 30,000 notes), the oldest notes go.
- It never keeps things that look private, like e-mail addresses, phone numbers, where someone lives, their age or their health.
- Turn **Learn From Chat** off to stop new notes. The ones you have are still used.

The notes and your settings stay in SprigCast's own folder on this computer. Chat itself is only held in memory while SprigCast is open, and is never written to a file or the log.

## Set it up (about 10 minutes)

Open **Tools → Chat → AI**. The steps are listed there and tick off by themselves as you do them.

1. **Install a free AI runner.** The easiest is **Ollama**: press **Get Ollama**, install it, and leave it running (it sits in the tray or menu bar). LM Studio and llama.cpp's server work too.
2. **Download a small model.** Press **Download**. Ollama fetches the model shown under **Model**, which starts as `llama3.2:3b` (about 2 GB, one time). To pick another one, type its name there first. If you stop the download, it goes on from there next time. In other runners, download a model in the runner itself. See **Which model** below.
3. **Check the address** only if you use something else. It starts as `http://127.0.0.1:11434`, which is Ollama on this computer. For LM Studio use `http://127.0.0.1:1234`. For a runner on another computer at home, use that computer's address, such as `http://192.168.1.20:11434`.
4. **Press Test.** The bot asks the model to say hi and shows the answer and how long it took. If something is missing, it says what.
5. **Name it** if you like: type a name like `Sprout` under **Name**. The AI calls itself that and answers to it, and your bot account's name still works. Chat can say `@Sprout`, `Sprout, what game is this?` or `hey Sprout!`. Messages still come from your bot account.
6. **Give it a personality** in the Persona box if you like. `{bot}` is the bot's name and `{channel}` is yours. Say who the bot is and what it's like (cheeky, calm, a pirate). You don't need to say how long its answers are or how chat talks: SprigCast adds that itself.
7. Turn **AI Replies** on. Replies, summaries and memory all need it. The line under the switch shows the name to use in chat, or what's missing.

## Which model

The model decides how lively and how sensible the answers are, more than anything else.

- `llama3.2:3b` (about 2 GB) is the one to start with. It follows the chat around a message, so its answers fit what's going on.
- `gemma3:4b` (about 3.3 GB) is livelier still and a little slower. Good with a graphics card that has room to spare while you play.
- `llama3.2:1b` (about 1.3 GB) is for a computer with no graphics card to run it. It's quick, but it only sees the message it answers, and it gets mixed up more often.

If you set this up before and your answers feel flat or confused, look at **Model**: if it says `llama3.2:1b`, type `llama3.2:3b` there and press **Download**.

Each answer is given the last few chat messages and what the bot last said to that viewer, so "why though?" makes sense to it. Nothing of that is saved.

## Use your own AI account

If you already have an account with an AI service, SprigCast can use it instead of the free model. In **Tools → Chat → AI**, under **Use My Own Account**, pick the service, paste your key, press **Load Models** and pick one, then press **Test**.

| Service | Where to make a key | Starts with |
|---|---|---|
| OpenAI (ChatGPT) | platform.openai.com/api-keys | `gpt-5-mini` |
| Anthropic (Claude) | console.anthropic.com/settings/keys | `claude-haiku-5-5` |
| Google Gemini | aistudio.google.com/apikey | `gemini-2.5-flash` |
| Groq | console.groq.com/keys | `llama-3.1-8b-instant` |
| OpenRouter (many models with one key) | openrouter.ai/keys | `openrouter/auto` |
| Mistral | console.mistral.ai/api-keys | `mistral-small-latest` |

Good to know:

- **It's your account and your bill.** A ChatGPT or Claude subscription is not the same as an API key: most services charge for the API separately, by use. Short chat replies cost very little, but set a spending limit on the service's own site. Gemini, Groq and OpenRouter have free tiers with limits.
- **Chat goes to that service.** The lines that talk to the bot, and for Chat Summary, !recap and Chat Memory the recent chat, are sent (with **Knows Your Viewers** on, also that viewer's level, title, points and streak) to the service you picked under your account and its privacy terms. Nothing goes anywhere else, and Chat Memory still stays on your computer.
- **Your key is kept safe.** It's stored in your system's own password store (Credential Manager on PC, Keychain on Mac, the keyring on Linux), never in a settings file, and it's only ever sent to that service's own address.
- **Model names change.** If Test says your account doesn't have the model, press **Load Models** and pick one from the list.
- If the service says you've reached your limit, the bot just skips replies for a while. A longer cooldown helps.

## SlothBloom AI: already set up

SlothBloom AI is Claude, ready to use on any computer, with no key and nothing to install. It costs $3 a month because it costs money to run. Everything else in SprigCast stays free, and so do the free model and your own account.

1. Join on Ko-fi and connect your Discord account there. Ko-fi gives you a role in the SprigCast Discord.
2. In **Tools → Chat → AI**, pick **SlothBloom AI** and press **Sign In With Discord**. Use the same Discord account.
3. Press **Test**.

Each month includes 5,000 replies, 200 summaries and 400 memory notes. A `!recap`, a Join In message or a message it took over from the Chat Bot counts as a reply. Those last two stop when a fifth of the month's replies are left, so viewers who ask still get answers. **Tools → Chat → AI** shows what's left, and it starts over on the 1st. When something runs out, the bot goes quiet for that part until then. SlothBloom AI can also pause for everyone if it reaches its own monthly spending limit; the window says so, and the other two choices keep working.

What goes where: the lines the AI answers, recent chat for summaries, your Persona, matching memory notes and, with **Knows Your Viewers** on, that viewer's level, title, points and streak go to Anthropic through SlothBloom. SlothBloom keeps your Discord user id and counts of what you used, never chat words or viewers' names. SprigCast only sees which SprigCast Discord roles you have. Your sign-in is kept in your system's password store, and **Sign Out** removes it from this computer.

## Will it slow my stream down?

It can, so here is what to expect.

- **While it answers**, the model uses a lot of the computer for a few seconds. On a PC or Mac with a recent graphics card, or an Apple Silicon Mac, Ollama uses the graphics chip, and a 1B model answers in about a second with little effect on the stream.
- **On older computers without a strong graphics chip**, including Intel Macs, the model runs on the processor. Each answer can take 3 to 10 seconds of heavy processor use. If you stream with the processor's own encoder (x264), that can drop frames while it thinks. Use your graphics card's encoder (NVENC, AMF, Quick Sync or VideoToolbox), pick `qwen2.5:0.5b`, and keep the cooldown long.
- **With your own AI account or SlothBloom AI**, the model runs somewhere else, so your computer does almost no work.
- **Memory:** the model takes about its download size in memory while loaded. Ollama lets it go after a few idle minutes.
- **A runner on another computer at home** works too: put that computer's address in step 3, and your streaming computer does no AI work at all. It works even if this computer doesn't pass the check above.

SprigCast's own work is tiny: one short request per answer, on a helper thread, so the window never waits for it.

## Good to know

- Small models make mistakes, so don't let the bot answer questions where a wrong answer matters, like money, medical questions or your schedule. Commands with **Says** phrases give exact answers to common questions.
- With the free model, everything stays on your computer. Chat goes to your own runner and nowhere else. With your own AI account, it goes to that service only. With SlothBloom AI, it goes to Anthropic through SlothBloom.
- Platforms may ask that AI replies are labelled. The starting persona says it's an AI chat bot, the bot says so when someone asks, and it's good to tell your viewers your bot uses AI.
