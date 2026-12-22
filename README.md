# PaneChorus

Several AI agents working on your Windows 10 or 11 PC or Linux desktop, each with its own model and its own labelled cursor. You approve anything risky.

- **Co-Work**: agents work at the same time in their own windows, through the accessibility service of the system (UI Automation on Windows, AT-SPI on Linux), while you keep working on the same screen. They do not take your focus, mouse or keyboard. Store apps such as Settings are the exception: Windows gives them the focus for a moment while they open, so agents wait for a pause in your typing. On Linux the window manager decides who gets the focus; PaneChorus asks it not to give new windows any, and hands the keyboard back within milliseconds if it does. In tests under openbox nothing was taken. Under the window managers of GNOME, KDE and Xfce, a letter you type at the very moment an agent's app opens can still get lost or land in that new window. If an app only accepts real input, the agent asks to borrow it for that one step.
- **Guide**: the agent points at each step on your screen and you do it.
- **Control**: one agent uses your real mouse. Move the mouse and it pauses.
- **Pointers**: every agent's pointer shows on your screen with its name, like live pointers in Google Slides. Switch them on or off for one agent or for all; agents work on either way.
- **Permissions that do not interrupt**: a request appears as a small card in a corner of the screen. It never takes your keyboard or focus, you answer when you like, and only the agent that asked waits. "Allow for this task" stops repeated questions about borrowing your mouse and keyboard or changing settings. Deleting, commands and sending things out are asked every time.
- **Aware of each other and of you**: every agent sees who else is working, on what and in which app, and which app you are in, so it can plan around you. It is not told what you have open there or what you type, unless you let agents see a picture of the whole screen (under Usage).
- **Pause**: stop one agent, or all of them, and let them go on later. The others keep working.
- **In the background**: agents keep working when you cover or minimize their window. Windows itself puts minimized Store apps, such as Settings, to sleep; cover those instead.
- **Solving clashes together**: if two agents need the same window, such as a document you have open, they write to each other and agree on a solution. Usually both work in it at once: each text is added below the other, and nobody's text is lost. Or one of them opens its own window. Only where neither works, such as an app with one window and no text, does the second one wait. You can read what they write in the chat, and choose per agent who may do this.
- **Chats**: talk to all agents, make groups, or open a private chat. Every answer comes from that agent's own model. Agents can offer tasks; nothing starts until you launch it.
- **Split across agents**: one agent divides a goal, and each ready agent does its part.

## Start

**Packaged app:** get `PaneChorus.exe` from the "PaneChorus-windows" artifact of a [workflow run](../../actions/workflows/windows-demo.yml) and open it. It is not code-signed, so Windows SmartScreen warns the first time.

**From source** (Windows or Linux, Python 3.11+, Node 22+):

```
npm ci
npm run build
pip install -r backend/requirements.txt
cd backend
python -m panechorus
```

**On Linux** agents use the apps you have: for example GNOME Text Editor, gedit, Kate or Mousepad as the text editor, and Files, Dolphin or Thunar for folders. It needs the accessibility service `at-spi2-core`, which GNOME, KDE, Xfce, MATE and Cinnamon normally include. Everything works in an X11 (Xorg) session. In a Wayland session agents can read, click and write, but Wayland does not let any program show other cursors, see where windows are, or lend your mouse and keyboard; the app tells you so. macOS is next.

Then open **Agents** and set up at least one:

| Provider | What it needs |
| --- | --- |
| Local or OpenAI-compatible | [Ollama](https://ollama.com) or LM Studio running, with a model pulled (`ollama pull qwen2.5:7b`), or a service such as OpenAI, OpenRouter, Groq, Mistral, DeepSeek or xAI with its key |
| Google Gemini | API key |
| Anthropic Claude | API key. Claude Opus 5.6 requires 30-day data retention |
| Codex, Claude Code, Gemini or GitHub Copilot CLI | The official CLI, installed and signed in with your subscription. Check that your plan allows this use |

API keys are read from an environment variable or saved in Windows Credential Manager or your Linux keyring, never in PaneChorus files. Small local models make mistakes; larger models follow multi-step tasks much better.

**From other AI apps:** Claude Desktop, and other apps that can start local MCP servers, can hand tasks to your agents. Switch it on under **System** and copy the settings shown there. It is off by default, and these apps can never approve a risky step.

## Safety

The service decides what is risky from what is really on screen. The model's opinion is never used, so text in a window or a web page cannot talk an agent past the rules.

- Deleting, replacing your text, running commands, sending things out and changing system settings wait for your approval, in every mode.
- A command (PowerShell on Windows, bash on Linux) runs without asking only if every part is on a short read-only list.
- If the screen changes while you decide, the approved click is cancelled.
- Agents cannot see or click PaneChorus, and cannot fill in password fields.
- `Ctrl+Alt+Esc` stops every agent.
- To keep the PC responsive, PaneChorus runs below normal priority, limits how many agents work at once (4, adjustable) and starts no new ones when memory is nearly full.
- The service listens on 127.0.0.1 only and needs a secret that changes on every start.

Limits: no access to windows running as administrator, UAC prompts or the lock screen. Risk detection looks at English button names, so on a system in another language, use Guide mode for anything sensitive. What an agent reads is sent to that agent's provider; with a local model it stays on your PC.

## Develop

```
backend/panechorus/   desktop service: engine, safety, providers, Windows and Linux control, overlay, server
src/                  the UI (React), shows only what the service reports
demo/run_demo.py      uses the packaged app on a real desktop, checks the results and records it
```

Run the service with `python -m panechorus --dev --no-window` (in `backend`), then `npm run dev`, and open the address the service prints.

Tests: `npm run lint`, `npm test`, and `python -m pytest` in `backend`. On Windows and on Linux with X11, pytest also runs against real apps; see `.github/workflows/ci.yml` for what the Linux tests need. The "Windows app and demo" workflow uses the built exe with real local models and uploads a screen recording.
