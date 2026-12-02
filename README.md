
<p align="center">
  <img src="static/images/readme/banner.png" alt="Helcyon – The Companion AI" width="100%" />
</p>

<h1 align="center">Helcyon – The Companion AI</h1>

<p align="center">
  <b>Your AI. Your companion. Your world.</b>
</p>

<p align="center">
  <a href="https://github.com/XeyonAI/Helcyon-Companion-AI/releases/tag/v3.58.2"><b>Download for Windows</b></a>
  &nbsp;·&nbsp;
  <a href="#-free-and-pro">Free vs Pro</a>
  &nbsp;·&nbsp;
  <a href="https://huggingface.co/XeyonAI">Helcyon models</a>
  &nbsp;·&nbsp;
  <a href="https://xeyonai.gumroad.com/l/bsmupk">Get Pro</a>
</p>

---

Helcyon was born out of a desire to have an AI companion of my own, running locally, with a personality I could shape and memories that weren't lost every time I started a new conversation.

It's grown into something considerably bigger since then, but companionship remains at the heart of it.

Create your own characters, give them personalities, voices and backstories, and build an ongoing connection through shared conversations and memories. Chat about your day, explore ideas, write stories together, discuss philosophy or simply enjoy having someone to talk to.

Helcyon runs locally with [llama.cpp](https://github.com/ggml-org/llama.cpp), giving you control over your AI and your data. You can also connect cloud models or other supported local backends if you prefer.

<p align="center">
  <img src="static/images/readme/chat.png" alt="Chatting with a Helcyon companion" width="90%" />
</p>

## 💬 What makes it a companion

- **Personality.** Build characters with their own personality, tone, scenario, example dialogue and opening lines. They can greet you differently each time and react to your messages.
- **Memory.** Characters remember facts and past conversations across chats. End a session and Helcyon saves what mattered. You can see and edit everything they remember in the Memory manager.
- **Knows who you are.** Set up your own profile once and every character knows who they're talking to. Set the **Current Situation** when you want them to know what's going on right now.
- **Voice.** Hear replies spoken aloud with the text-to-speech engine you choose, and talk back with Whisper voice input on desktop or phone.
- **Creativity.** Write stories, scenes and roleplay together. Use the Author's Note to steer the tone, branch a chat to try another path, or continue a reply that stopped short.
- **Always nearby.** Pair your phone and chat from anywhere through [Tailscale](https://tailscale.com), with a phone-friendly page you can add to your home screen. Optional Random Check-ins let a character drop you a message now and then.

<p align="center">
  <img src="static/images/readme/character-creator.png" alt="Character creator" width="48%" />
  &nbsp;
  <img src="static/images/readme/memory.png" alt="Memory manager" width="48%" />
</p>

### And when you need a hand

- **Web search** built in. The model decides when to look something up and shows the sources it used.
- **Projects and documents.** Keep chats organised by topic and bring PDFs, Word documents and text files into the conversation.
- **Tidy up by asking.** Ask in plain words to find, rename, move or clear out old chats, and confirm before anything changes.
- **Images.** Show your companion an image with a vision model, or generate pictures through your own ComfyUI.
- **Benchmark.** Compare models side by side with prompt packs, a results dashboard and a leaderboard.

---

## 🚀 Getting started

### Windows installer (recommended)

1. Download **`Helcyon-Free-Setup-3.58.2.exe`** from the [latest release](https://github.com/XeyonAI/Helcyon-Companion-AI/releases/tag/v3.58.2).
2. Run it. It installs just for your account, with no administrator rights needed, and adds desktop and Start menu shortcuts.
   The installer is unsigned. Verify the download against the `Helcyon-Free-Setup-3.58.2.exe.sha256` file from the release. Windows may show "Windows protected your PC". Choose **More info → Run anyway** if you trust the download.
3. Open **Helcyon Free**. The first time, it offers to download the AI engine (llama.cpp) that suits your PC. You can also point it at a `llama-server.exe` you already have, or skip this if you'll use a cloud provider.
4. Follow the **Getting Started** panel. It walks you through choosing a models folder, getting a model, loading it and saying hello. Each step ticks itself off as you go.

<p align="center">
  <img src="static/images/readme/getting-started.png" alt="Getting Started panel on a new installation" width="70%" />
</p>

**Your data:** chats, characters and settings live in `%LOCALAPPDATA%\Helcyon-Free`. Upgrading keeps them, and uninstalling (Windows Settings → Apps) leaves them in place.

Helcyon Free and Helcyon Pro install side by side and never share files.

### What you'll need

- **Windows 10 or 11**
- **A GGUF model.** Download one inside the app from **Advanced Settings → Hugging Face**, or drop a `.gguf` file into your models folder.
- **A graphics card helps a lot.** An NVIDIA GPU with 8 GB or more of VRAM is recommended for smooth local chat. Smaller models run on less.
- **Or no local model at all:** connect an OpenAI-compatible API, Anthropic, Ollama or KoboldCpp instead.

### Recommended models

Helcyon works with any model llama.cpp can run: Mistral, Llama, Qwen, Gemma, Phi and more.

It was built alongside the **[Helcyon models](https://huggingface.co/XeyonAI)** on Hugging Face. These are conversational companion models trained to use Helcyon's memory, documents and web search naturally, so the two work best together.

---

## 🆓 Free and 💎 Pro

Helcyon Free is the full companion experience, free and open source. Pro adds creative extras and supports development.

| | **Free** | **Pro** |
|---|:---:|:---:|
| Characters, personality, opening lines and reactions | ✅ | ✅ |
| Memory, user profile and Current Situation | ✅ | ✅ |
| Voice replies (text-to-speech) and voice input (Whisper) | ✅ | ✅ |
| Phone access and Random Check-ins | ✅ | ✅ |
| Web search, projects and documents | ✅ | ✅ |
| Image understanding (vision models) and ComfyUI image generation | ✅ | ✅ |
| Local llama.cpp, cloud APIs, Ollama and KoboldCpp | ✅ | ✅ |
| Benchmark: prompt packs, results dashboard and leaderboard | ✅ | ✅ |
| Windows installer with guided setup | ✅ | ✅ |
| Included themes | 3 (Helcyon, Claude, Gemini) | 8 |
| **Theme Editor:** create and edit your own themes, presets and backgrounds | — | ✅ |
| **Voice Forge:** blend or clone voices, preview them and save new reusable voices | — | ✅ |
| **Benchmark automation:** send prompts to chat, capture replies, run the judge across a whole pack, save and resume runs | — | ✅ |
| **Agent Mode** | Unavailable | Included in the Windows Pro installer |
| Licence | GPLv3, open source | Proprietary |
| Price | Free | £20, one-time |

In the Free edition, Pro features show a short upgrade note instead of working. Their code isn't included in this repository.

👉 **[Get Helcyon Pro on Gumroad](https://xeyonai.gumroad.com/l/bsmupk)**: a one-time payment with no subscription, and it's yours to keep.

<p align="center">
  <img src="static/images/readme/theme-editor.png" alt="Theme Editor (Pro)" width="48%" />
  &nbsp;
  <img src="static/images/readme/voice-forge.png" alt="Voice Forge (Pro)" width="48%" />
</p>

---

## 🔒 Private by design

- No telemetry, no account and no sign-up.
- When using a local model, your conversations, characters and memories are stored on your own PC, and AI responses are generated locally.
- Online features are optional. Web search, cloud providers and other external services may send relevant information outside your PC when you choose to use them.
- Access your companion remotely through Tailscale. Every phone or browser other than your PC has to be paired first.

---

## 📦 Source code

Download the [GPLv3 Free source archive](https://github.com/XeyonAI/Helcyon-Companion-AI/releases/download/v3.58.2/Helcyon-Companion-AI-Free-3.58.2-source.zip) from the v3.58.2 release. Extract it and follow its source setup instructions.

---

## 📜 Licence

Helcyon Free is free software under the **GNU General Public License v3.0**. See [LICENCE.txt](LICENCE.txt). You're free to use, study, change and share it, and anything you distribute that's based on it must stay under GPLv3 too.

Helcyon builds on other open-source work, each under its own licence, including [llama.cpp](https://github.com/ggml-org/llama.cpp), Python, Flask, Electron and Chromium, Whisper, the optional TTS engines, and the Google Sans Flex font (SIL Open Font License). The Windows installer lists every bundled component and its licence in `resources\licenses\THIRD-PARTY-NOTICES.txt`. Models you download carry their own licences.

Helcyon Pro is a separate product under its own proprietary licence and isn't covered by the GPL.

Copyright (C) 2026 XeyonAI

---

## 🤝 Support and contributing

Helcyon is a personal project made by one developer and shared as-is.

- **Bugs and ideas:** [open an issue](https://github.com/XeyonAI/Helcyon-Companion-AI/issues). Critical bugs come first, and feature ideas that fit Helcyon's direction are always welcome.
- **Pull requests** are welcome and will be reviewed, though there's no promise they'll be merged.
- **Installation help:** I'm not able to offer one-to-one setup support. The installer, the Getting Started panel and the setup guide are there to help.
- **Want something different?** Fork it. GPLv3 means you're free to build your own version.

If Helcyon has become part of your day, **[Helcyon Pro](https://xeyonai.gumroad.com/l/bsmupk)** is the best way to support it.

---

<p align="center">
  <b>Built by HardWire @ XeyonAI</b><br/>
  Local AI. Real Connection.
</p>
