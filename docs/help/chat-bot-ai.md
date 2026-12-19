---
title: Free AI replies for the chat bot
group: Using SprigCast
order: 6
summary: Let the chat bot answer people who talk to it, using a free AI model on your own computer. No account, no key, no cost.
keywords: ai, ai replies, chat bot ai, ollama, llama, local ai, free ai, llm, lm studio, llama.cpp, chatbot ai
opens: tool:chat-bot
---

**Tools → Chat Bot → AI Replies** lets the bot answer people who talk to it, like "@sproutbot what game is this?". The reply comes from a free AI model running on your own computer, or on another computer at home. SprigCast never uses a paid AI service, and you never need an account or a key.

AI Replies is off until you turn it on.

## What it answers

- Only lines that talk to the bot: its name with an @ anywhere in the line, or its name as the first word ("sproutbot, are you real?"). Your bot account's name always counts, and you can add other names.
- One reply at a time. Each viewer gets at most one AI reply per cooldown (30 seconds unless you change it). If the bot is still thinking, new questions are skipped instead of piling up.
- Never for bots, accounts on your Ignore List or your own lines.
- Replies are one short line, with links removed. They never start with "!" or "/", so the bot can't run a command or a mod action by accident.
- A reply that takes longer than the time limit (12 seconds unless you change it) is dropped quietly.

Commands, Says phrases and points games still answer first. The AI only answers a line nothing else did.

## Set it up (about 10 minutes)

1. **Install a free AI runner.** The easiest is **Ollama**: download it from ollama.com for Windows, Mac or Linux, install it, and leave it running (it sits in the tray or menu bar). LM Studio and llama.cpp's server work too.
2. **Download a small model.** Open a terminal (Command Prompt on PC, Terminal on Mac or Linux) and type:
   `ollama pull llama3.2:1b`
   That's about 1.3 GB, one time. Smaller choices are `qwen2.5:0.5b` (about 0.4 GB, fastest, simplest answers) and `gemma3:1b` (about 0.8 GB).
3. **Point SprigCast at it.** In **AI Replies**, the address starts as `http://127.0.0.1:11434`, which is Ollama on this computer. For LM Studio use `http://127.0.0.1:1234`. For a runner on another computer at home, use that computer's address, such as `http://192.168.1.20:11434`. Then pick the model.
4. **Press Test.** The bot asks the model to say hi and shows the answer and how long it took. If it says "No AI runner answered", the runner isn't open. If it says to pull the model, go back to step 2.
5. **Give it a personality** in the Persona box if you like. `{bot}` is the bot's name and `{channel}` is yours. Keep it short, and ask for one sentence.
6. Turn **AI Replies** on.

## Will it slow my stream down?

It can, so here is what to expect.

- **While it answers**, the model uses a lot of the computer for a few seconds. On a PC or Mac with a recent graphics card, or an Apple Silicon Mac, Ollama uses the graphics chip, and a 1B model answers in about a second with little effect on the stream.
- **On older computers without a strong graphics chip**, including Intel Macs, the model runs on the processor. Each answer can take 3 to 10 seconds of heavy processor use. If you stream with the processor's own encoder (x264), that can drop frames while it thinks. Use your graphics card's encoder (NVENC, AMF, Quick Sync or VideoToolbox), pick `qwen2.5:0.5b`, and keep the cooldown long.
- **Memory:** the model takes about its download size in memory while loaded. Ollama lets it go after a few idle minutes.
- **Best option on an older PC:** run the model on another computer at home and put that computer's address in step 3. Your streaming PC then does no AI work at all.

SprigCast's own work is tiny: one short request per answer, on a helper thread, so the window never waits for it.

## Good to know

- Small models make mistakes, so don't let the bot answer questions where a wrong answer matters, like money, medical questions or your schedule. Commands with **Says** phrases give exact answers to common questions.
- Everything stays on your computer. The chat line goes to your own runner and nowhere else.
