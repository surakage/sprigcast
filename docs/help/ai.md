---
title: Free AI for your chat
group: Using SprigCast
order: 6
summary: A free AI model on your own computer that answers people who talk to your bot, sums up chat for you and remembers your community. No account, no key, no cost.
keywords: ai, ai replies, chat bot ai, ollama, llama, local ai, free ai, llm, lm studio, llama.cpp, chatbot ai, chat summary, recap, chat memory
opens: tool:ai
---

**Tools → AI** gives your chat a free AI model that runs on your own computer, or on another computer at home. SprigCast never uses a paid AI service, and you never need an account or a key. It's off until you turn it on.

It does three things:

- **AI Replies:** answers people who talk to your bot, like "@sproutbot what game is this?".
- **Chat Summary:** sums up what chat said in the last 10, 30 or 60 minutes, just for you. An optional `!recap` lets viewers who just came in ask what's going on.
- **Chat Memory:** learns short notes from your chat, such as running jokes, what your regulars like and facts about your stream, so replies feel like they know your community. Only the bot writes them; you can back them up or clear them.

## Can my computer run it?

SprigCast checks when it opens. If this computer can't run a model next to your stream, **Tools → AI** is greyed out and says why. You need at least 8 GB of memory, and either:

- a graphics card (NVIDIA GeForce or RTX, AMD Radeon RX, Intel Arc) or a Mac with an Apple chip, or
- a newer processor with 8 or more threads and 16 GB of memory. The model then runs on the processor, so keep to the smallest model.

## What it answers

- Only lines that talk to the bot: its name with an @ anywhere in the line, or its name as the first word ("sproutbot, are you real?"). Your bot account's name always counts, and you can add other names.
- One reply at a time. Each viewer gets at most one AI reply per cooldown (30 seconds unless you change it). If the bot is still thinking, new questions are skipped instead of piling up.
- Never for bots, accounts on your Ignore List or your own lines.
- Replies are one short line, with links removed. They never start with "!" or "/", so the bot can't run a command or a mod action by accident.
- A reply that takes longer than the time limit (12 seconds unless you change it) is dropped quietly.

Chat Bot commands, Says phrases and points games still answer first. The AI only answers a line nothing else did. It works even with the Chat Bot turned off.

## Chat Summary and !recap

Press **Sum Up Chat** and pick how far back to look. The summary is a few short points: what chat talked about, questions still waiting for an answer, and the mood. Only you see it.

Turn on **!recap** to let viewers ask too. The bot answers in chat with one or two sentences about what's going on, once every 5 minutes for the whole chat. A Chat Bot command of your own named `!recap` wins over this one.

Summaries can miss a joke or get something wrong, so read them as a quick guide.

## Chat Memory

While AI is on, the model reads the newest chat every 150 lines or so and keeps up to 5 short notes worth remembering. Notes about one viewer are only used when that viewer talks to the bot.

- The memory is locked: only the bot writes notes. In **Tools → AI → Memory** you can see how many notes it has and how much space they take, **Back Up…** a copy, or **Clear Memory**.
- Notes are kept one per line in a small text file (`chat-ai-memory.jsonl`). Each new note is added to the end of it. Once the file passes about 5 MB (about 30,000 notes), the oldest notes go.
- It never keeps things that look private, like e-mail addresses, phone numbers, where someone lives, their age or their health.
- Turn **Learn From Chat** off to stop new notes. The ones you have are still used.

The notes and your settings stay in SprigCast's own folder on this computer. Chat itself is only held in memory while SprigCast is open, and is never written to a file or the log.

## Set it up (about 10 minutes)

1. **Install a free AI runner.** The easiest is **Ollama**: download it from ollama.com for Windows, Mac or Linux, install it, and leave it running (it sits in the tray or menu bar). LM Studio and llama.cpp's server work too.
2. **Download a small model.** Open a terminal (Command Prompt on PC, Terminal on Mac or Linux) and type:
   `ollama pull llama3.2:1b`
   That's about 1.3 GB, one time. Smaller choices are `qwen2.5:0.5b` (about 0.4 GB, fastest, simplest answers) and `gemma3:1b` (about 0.8 GB).
3. **Point SprigCast at it.** In **Tools → AI**, the address starts as `http://127.0.0.1:11434`, which is Ollama on this computer. For LM Studio use `http://127.0.0.1:1234`. For a runner on another computer at home, use that computer's address, such as `http://192.168.1.20:11434`. Then pick the model.
4. **Press Test.** The bot asks the model to say hi and shows the answer and how long it took. If it says "No AI runner answered", the runner isn't open. If it says to pull the model, go back to step 2.
5. **Give it a personality** in the Persona box if you like. `{bot}` is the bot's name and `{channel}` is yours. Keep it short, and ask for one sentence.
6. Turn **AI** on.

## Will it slow my stream down?

It can, so here is what to expect.

- **While it answers**, the model uses a lot of the computer for a few seconds. On a PC or Mac with a recent graphics card, or an Apple Silicon Mac, Ollama uses the graphics chip, and a 1B model answers in about a second with little effect on the stream.
- **On older computers without a strong graphics chip**, including Intel Macs, the model runs on the processor. Each answer can take 3 to 10 seconds of heavy processor use. If you stream with the processor's own encoder (x264), that can drop frames while it thinks. Use your graphics card's encoder (NVENC, AMF, Quick Sync or VideoToolbox), pick `qwen2.5:0.5b`, and keep the cooldown long.
- **Memory:** the model takes about its download size in memory while loaded. Ollama lets it go after a few idle minutes.
- **A runner on another computer at home** works too: put that computer's address in step 3, and your streaming computer does no AI work at all. Tools → AI still needs this computer to pass the check above.

SprigCast's own work is tiny: one short request per answer, on a helper thread, so the window never waits for it.

## Good to know

- Small models make mistakes, so don't let the bot answer questions where a wrong answer matters, like money, medical questions or your schedule. Commands with **Says** phrases give exact answers to common questions.
- Everything stays on your computer. Chat goes to your own runner and nowhere else.
- Platforms may ask that AI replies are labelled. The starting persona says it's a chat bot, and it's good to tell your viewers your bot uses AI.
