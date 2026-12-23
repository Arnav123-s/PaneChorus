# PaneChorus

Several AI agents working on your Windows 10 or 11 PC, Mac or Linux desktop, each with its own model and its own labelled cursor. You approve anything risky.

- **Side by side**: agents work at the same time in their own windows, through the accessibility service of the system (UI Automation on Windows, the Accessibility service on a Mac, AT-SPI on Linux), while you keep working on the same screen. They do not take your focus, mouse or keyboard. Store apps such as Settings are the exception: Windows gives them the focus for a moment while they open, so agents wait for a pause in your typing. A Mac gives a new app the keyboard for a moment; what you type just then waits, mostly for a fraction of a second and at most 2.5 seconds, and goes on into your window in the same order. It is never looked at or kept. On Linux the window manager decides who gets the focus; PaneChorus asks it not to give new windows any, and hands the keyboard back within milliseconds if it does. In normal tests under openbox nothing was taken; with the processor deliberately overloaded twofold, about one typed letter was lost per ten opened windows. Under the window managers of GNOME, KDE and Xfce, a letter you type at the very moment an agent's app opens can still get lost or land in that new window. If an app only accepts real input, the agent asks to borrow it for that one step.
- **Show me how**: the agent points at each step on your screen and you do it.
- **Use my mouse**: one agent uses your real mouse. Move the mouse and it pauses.
- **Pointers**: every agent's pointer shows on your screen with its name and model, like live pointers in Google Slides. It is the agent's pet itself, which runs to where the work is, presses, types with the word above it, thinks, asks, naps and cheers. Or choose a pixel arrow, a hand or a paw. Text itself arrives in the document in one go; the typing is only shown. Switch pointers on or off for one agent or for all; agents work on either way. New styles go into `backend/panechorus/pets.json`, under `cursors`.
- **Permissions that do not interrupt**: a request appears as the agent's pet, which follows your mouse (rest on it to open its card), as a simple pointer that does the same, as a small card in a corner of the screen, or only in the app. You choose which. It never takes your keyboard or focus, you answer when you like, and only the agent that asked waits. "Always, for this task" stops repeated questions about borrowing your mouse and keyboard or changing settings. Deleting, commands and sending things out are asked every time.
- **Aware of each other and of you**: every agent sees who else is working, on what and in which app, and which app you are in, so it can plan around you. It is not told what you have open there or what you type, unless you let agents see a picture of the whole screen (under Usage).
- **See what everyone does**: every agent has its own small pixel pet (cat, dog, bunny, frog, penguin or robot), in the app and as your permission pet. It thinks, types, waves when it has a question, naps when paused and hops when it is done: always what the agent really does. It looks at your mouse, and you can pet it. When you connect an agent it picks its own name and pet, with one short question to its model, and spare names for when it works on several things at once; you can change them. No two agents share a name. Next to it stands which model works and what pays for it, such as “Claude Max plan” or “on this computer”. On the home page they live in a small meadow; click one to give it your task, and rest the mouse on it for a short summary of what it is doing and with whom. You can switch the animations off.
- **Your look**: seven themes with their own meadow, light, dark or like your computer, three text sizes and the time of day, under Settings.
- **A desktop of its own**: choose per agent whether it works on your desktop, on one of its own, or on one that agents share, like the virtual desktops of Windows and the workspaces of Linux. A Mac does not let programs make Spaces, so there agents work on your desktop. Apps it opens go there while you stay where you are. On the home page you go and look with one click, and back with another. Apps you already had open stay on yours. If only your real mouse or keyboard can do a step, and you lend them, the window comes to you for that step. Windows has no official way to do this from a program: where it does not work, as in a Wayland session, agents work on your desktop and the app says so.
- **Work you can follow**: a pet walks to a small menu, types the name of the app, presses it, and then writes bit by bit. PaneChorus does this itself, so it costs no tokens, and it takes neither your mouse nor your keyboard (the Start menu of the system would). If somebody else writes in the same place meanwhile, the agent stops and looks again. Settings, *Work by hand*, switches it off.
- **Bigger tasks**: give several steps in one sentence, such as “Make a folder called Trip, draw a sunset over the sea, set it as my wallpaper, then look up the Eiffel Tower on Wikipedia and write a short summary in Notepad”. You see the parts as a checklist. Besides using windows, agents can tidy, move and save files, draw pictures from simple shapes on a small easel that you can watch, change the wallpaper, look things up on Wikipedia and read public web pages. **Undo changes** on a finished task takes back what it did to your files and the wallpaper; what you changed since then stays.
- **Web pages, next to you**: agents work in a browser window of their own (Chrome, Chromium, Edge or Brave, on a Mac also Safari), also while other windows cover it. Firefox can stay your own browser, but agents cannot work in it yet. On a Mac, a minimized browser comes up in the corner of the screen for a moment if a page needs a real key, and goes down again. They search a site, open results, go back, scroll to what they need, fill in forms and compare pages, for example “Open crates.io and search for game engine, open the second result, then write its name and downloads in Notepad”. Pressing Enter in a search field is fine; sending any other form asks you first. A small local model does the clear steps without thinking and gets one short question about the page for the rest.
- **Quick on small computers**: for a small local model, PaneChorus splits a task itself, does the parts you spelled out without asking the model at all, and asks one short question for a text or a picture instead of showing it the whole screen. Services with an account plan for themselves and get a short description of the same tools.
- **Voice, if you want it**: an extra that you download under Settings (42 MB for English) and can remove again without a trace; without it, nothing listens. Press the microphone and say a task, also with the name of an agent (“Mochi, open Calculator”), or “Pause everyone”. It stops by itself when you do, and a short sentence is text in a fraction of a second on a plain 4-core processor. Your voice stays on your computer, unless you choose your browser or a service with an API key (OpenAI, Gemini, Groq). It can learn your voice and ignore other people: in a test with 40 people it knew the right one 99% of the time and took a stranger for them 0.3% of the time. A recording can fool it, so a risky step can never be allowed by voice. Agents can answer out loud, each in its own tone. One switch turns all of it off for good.
- **Scheduled tasks**: give a task for later, or one that comes back on certain days or every few hours, under **Scheduled** or with **Later or regularly** on the home page. Or just write “Every weekday at 9, tidy my Downloads folder”, and PaneChorus offers to schedule it. PaneChorus has to be running (the cat next to the clock is enough) and the computer awake and unlocked; it cannot wake it. What was missed is done once when it is open again, unless you switch that off for the task. If its agent is busy or paused, it tries for an hour and then tells you. Only you can make these tasks, no agent and no other app, and they get no extra rights: everything risky still waits for your yes. Times follow the clock of your computer, also on a journey.
- **Pause**: stop one agent, or all of them, and let them go on later. The others keep working.
- **In the background**: agents keep working when you cover or minimize their window. Windows itself puts minimized Store apps, such as Settings, to sleep; cover those instead.
- **Solving clashes together**: if two agents need the same window, such as a document you have open, they write to each other and agree on a solution. Usually both work in it at once: each text is added below the other, and nobody's text is lost. Or one of them opens its own window. Only where neither works, such as an app with one window and no text, does the second one wait. You can read what they write in the chat, and choose per agent who may do this.
- **Chats**: talk to all agents, make groups, or open a private chat. Every answer comes from that agent's own model. Agents can offer tasks; nothing starts until you launch it.
- **Split across agents**: one agent divides a goal, and each ready agent does its part.

## Start

Get the installer for your computer from the [newest release](../../releases/latest):

| | |
| --- | --- |
| Windows 10 or 11 | [PaneChorus-setup.exe](../../releases/latest/download/PaneChorus-setup.exe). It needs no administrator. SmartScreen warns the first time, as the app is not code-signed yet: *More info*, then *Run anyway* |
| Mac with an Apple chip | [PaneChorus.dmg](../../releases/latest/download/PaneChorus.dmg). Open it and drag PaneChorus to Applications. See below for the first start |
| Ubuntu, Debian and relatives | [panechorus.deb](../../releases/latest/download/panechorus.deb), for Ubuntu 22.04, Debian 12 or newer |

**While you do something else**: PaneChorus stays as a small cat next to the clock (on a Mac at the top of the screen). It gets a dot when an agent has a question, and its menu opens the window, pauses or stops all agents, and quits. When an agent is done, or its question waits for a while, your computer shows a message. Under **Settings** you choose which ones you want. Some Linux desktops, such as plain GNOME, show the messages but no icon; there you open PaneChorus again to get its window back.

**New versions**: PaneChorus looks once a day on GitHub and tells you when there is one. Press **Update now** and it fetches it, checks its fingerprint, installs it and starts again; your agents, chats and settings stay. It never installs anything by itself, and not while agents work. You can switch the looking off under **Help and status**, where you also find the version and **Quit**. On a Mac, macOS asks for the Accessibility permission again after each update, until the app is signed by a registered developer.

Removing PaneChorus leaves your settings in the `.panechorus` folder of your user folder. Delete that, too, if you want nothing to stay.

**From source** (Windows, Mac or Linux, Python 3.11+, Node 22+):

```
npm ci
npm run build
pip install -r backend/requirements.txt
cd backend
python -m panechorus
```

**On Linux** agents use the apps you have: for example GNOME Text Editor, gedit, Kate or Mousepad as the text editor, and Files, Dolphin or Thunar for folders. It needs the accessibility service `at-spi2-core`, which GNOME, KDE, Xfce, MATE and Cinnamon normally include. Everything works in an X11 (Xorg) session. In a Wayland session agents can read, click and write, but Wayland does not let any program show other cursors, see where windows are, or lend your mouse and keyboard; the app tells you so.

**On a Mac** the app is not signed by a registered developer, so the first time macOS refuses to open it: go to System Settings, *Privacy & Security*, and press **Open Anyway**. PaneChorus then asks for **Accessibility**, which it needs to see and use other apps for you. **Screen Recording** is only for pictures of the screen and can stay off. You find PaneChorus at the top of the screen, not in the Dock. Agents write in TextEdit and use the browser that you have.

On the first start, PaneChorus walks you through connecting one: an account you already have, a free model on your computer, or an API key. More are added under **My agents**:

| Provider | What it needs |
| --- | --- |
| Local or other service | [Ollama](https://ollama.com) or LM Studio running, with a model pulled (PaneChorus can download one, see below), or a service such as OpenAI, OpenRouter, Groq, Mistral, DeepSeek or xAI with its key |
| Google Gemini | API key |
| Anthropic Claude | API key. Claude Opus 5.6 requires 30-day data retention |
| Codex, Claude Code, Gemini or GitHub Copilot CLI | The official program of your subscription, signed in with the **Sign in** button. PaneChorus also looks for the copy that the Claude or Codex desktop app may bring along, and uses the newest one, so updates of the app count here too. It shows whether you are signed in, and with what, without using up any of your plan. Only the first hello, when the agent picks its name, is one short question. Check that your plan allows this use |
| OpenCode or Hermes Agent | The program itself, with the services you connected to it. Both can run commands without asking by default; PaneChorus starts them without any tools of their own, so they can only answer |

API keys are read from an environment variable or saved in Windows Credential Manager, the keychain of your Mac or your Linux keyring, never in PaneChorus files. Small local models make mistakes; larger models follow multi-step tasks much better.

PaneChorus offers three local models and downloads the one you choose: Light (`qwen2.5:1.5b`), Balanced (`granite4:3b`) and Strong (`gemma4:e2b`). They did all tasks of `demo/model_check.py` on a plain 4-core processor without a graphics card. That is a small check of 23 tasks, some of them with several steps or on web pages, and 14 questions about whether a task is done, so treat it as a first impression. The times are short because PaneChorus does the clear steps itself and only asks the model for what needs one, such as the words of a letter:

| Model | Tasks done | Questions right | A usual task | Size | License |
| --- | --- | --- | --- | --- | --- |
| `qwen2.5:1.5b` | 23 of 23 | 14 of 14 | 1 s | 1.0 GB | Apache 2.0 |
| `granite4:3b` | 23 of 23 | 14 of 14 | 2 s | 2.1 GB | Apache 2.0 |
| `gemma4:e2b` | 23 of 23 | 14 of 14 | 2 s | 4.6 GB | Apache 2.0 |
| `qwen3:4b` | 23 of 23 | 14 of 14 | 3 s | 2.5 GB | Apache 2.0 |
| `nemotron-3-nano:4b` | 23 of 23 | 14 of 14 | 4 s | 2.8 GB | NVIDIA license |
| `qwen2.5:7b` | 23 of 23 | 14 of 14 | 5 s | 4.7 GB | Apache 2.0 |
| `qwen2.5:3b` | 23 of 23 | 13 of 14 | 2 s | 1.9 GB | Research only |
| `llama3.2:3b` | 23 of 23 | 12 of 14 | 2 s | 2.0 GB | Llama license |
| `ministral-3:3b` | 23 of 23 | 12 of 14 | 2 s | 3.0 GB | Apache 2.0 |
| `phi4-mini` | 23 of 23 | 12 of 14 | 3 s | 2.5 GB | MIT |
| `qwen3.5:2b` | 23 of 23 | 12 of 14 | 3 s | 2.7 GB | Apache 2.0 |
| `granite4:1b` | 23 of 23 | 12 of 14 | 3 s | 3.3 GB | Apache 2.0 |
| `qwen3:1.7b` | 23 of 23 | 11 of 14 | 1 s | 1.4 GB | Apache 2.0 |
| `smollm2:1.7b` | 23 of 23 | 10 of 14 | 1 s | 1.8 GB | Apache 2.0 |
| `gemma3:4b` | 23 of 23 | 10 of 14 | 4 s | 3.4 GB | Gemma terms |
| `qwen3.5:4b` | 22 of 23 | 14 of 14 | 5 s | 3.3 GB | Apache 2.0 |
| `llama3.2:1b` | 22 of 23 | 8 of 14 | 1 s | 1.3 GB | Llama license |

New models need no update of PaneChorus: “default” follows your plan, and the model field lists what your API service offers at that moment. If a new version of one of these programs drops an option that keeps it from acting by itself, PaneChorus says so and does not use it without that option.

**From other AI apps:** Codex, Claude Desktop, Claude Code, Cursor, Gemini CLI, Copilot CLI and other apps that can start local MCP servers can hand tasks to your agents. Switch it on under **Help and status** and copy the line shown there. It is off by default, and these apps can never approve a risky step.

## Safety

The service decides what is risky from what is really on screen. The model's opinion is never used, so text in a window or a web page cannot talk an agent past the rules.

- Deleting, replacing your text, running commands, sending things out and changing system settings wait for your approval, in every mode.
- You can rank your agents (head agent, manager, sub-manager, helper), also across subscriptions. A higher one leads lower ones, and may answer the kinds of requests that you tick for its rank under Settings. At first that is only system settings, for managers and head agents. What it does not know, payments, passwords, sign-ins, long texts and the app's own files still come to you. Every answer is in the chat. A model can be wrong or be tricked, so only hand over what you can undo.
- Files: agents only reach Desktop, Documents, Downloads, Pictures, Music and Videos, without hidden files. Nothing is ever replaced, programs and scripts cannot be saved, and deleting asks first and goes to the recycle bin. Moving files or changing the wallpaper without being asked to needs your OK, and so does reading a file you did not mention if its text would leave your computer.
- Web pages are read without your cookies or sign-ins, only from the public internet, and only from sites that you named or links on those pages. Anything else asks first.
- A command (PowerShell on Windows, bash on a Mac and on Linux) runs without asking only if every part is on a short read-only list.
- If the screen changes while you decide, the approved click is cancelled.
- Agents cannot see or click PaneChorus, and cannot fill in password fields.
- `Ctrl+Alt+Esc` (on a Mac `Ctrl+Option+Esc`) stops every agent.
- To keep the PC responsive, PaneChorus runs below normal priority, limits how many agents work at once (4, adjustable) and starts no new ones when memory is nearly full.
- The service listens on 127.0.0.1 only and needs a secret that changes on every start.

Limits: no access to windows running as administrator, UAC prompts or the lock screen. Risk detection looks at English button names, so on a system in another language, use “Show me how” for anything sensitive. What an agent reads is sent to that agent's provider; with a local model it stays on your PC.

## Going back

If a newer version works worse for you, the version of [53c35cd](https://github.com/Arnav123-s/PaneChorus/tree/53c35cd) passed every check on Windows and Linux: `git switch --detach 53c35cd`, then start it from source.

## Develop

**Publish a version:** on GitHub, open *Actions*, *Installers and release*, press *Run workflow* on `main`, and type a number such as `1.1.0` and what is new. It builds the three installers, tries each one and makes the release; from then on every installed PaneChorus offers it. When GitHub has no Mac free, it asks again by itself, up to three times. Whoever can do this decides what runs on the computers of your users, so protect that GitHub account with two-factor sign-in.

```
backend/panechorus/   desktop service: engine, safety, providers, Windows, Mac and Linux control, overlay, server
src/                  the UI (React), shows only what the service reports
installer/            builds the installers, and checks on a real system that an older version updates itself
demo/                 uses the installed app on a real Windows, Mac or Linux desktop, checks the results and records it
```

Run the service with `python -m panechorus --dev --no-window` (in `backend`), then `npm run dev`, and open the address the service prints.

Tests: `npm run lint`, `npm test`, and `python -m pytest` in `backend`. On Windows, on a Mac and on Linux with X11, pytest also runs against real apps; see `.github/workflows/ci.yml` for what the Linux tests need. The "Windows app and demo", "Mac app and demo" and "Linux app and demo" workflows use the built app with real local models and upload a screen recording. “Subscriptions” runs `demo/cli_check.py` on every change and every week: the newest command-line programs and the API connections, against a stand-in instead of a paid account. It checks that nothing runs before the user's yes, and that a CLI told to use its own shell does not.
