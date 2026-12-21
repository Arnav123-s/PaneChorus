import 'dotenv/config';
import express, { type Request, type Response } from 'express';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import { GoogleGenAI } from '@google/genai';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;
const HOST = '0.0.0.0';

function getGeminiClient(): GoogleGenAI | null {
  const apiKey = process.env.GEMINI_API_KEY?.trim();
  if (!apiKey) {
    return null;
  }
  return new GoogleGenAI({
    apiKey,
    httpOptions: { headers: { 'User-Agent': 'aistudio-build' } },
  });
}

function isSafePublicUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
      return false;
    }
    const hostname = parsed.hostname.toLowerCase();
    // Block cloud metadata and obvious internal link-local endpoints
    if (
      hostname === '169.254.169.254' ||
      hostname === 'metadata.google.internal' ||
      hostname.endsWith('.internal')
    ) {
      return false;
    }
    return true;
  } catch {
    return false;
  }
}

const PLAN_RESPONSE_SCHEMA = {
  type: 'object',
  properties: {
    summary: {
      type: 'string',
      description: 'Concise 1-sentence summary of the Windows desktop automation plan.',
    },
    steps: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          title: {
            type: 'string',
            description: 'Short plain-English step title (max 7 words).',
          },
          instruction: {
            type: 'string',
            description: 'Exact user-facing instruction or explanation for what happens in this step.',
          },
          targetApp: {
            type: 'string',
            enum: ['explorer', 'powershell', 'browser', 'settings', 'desktop'],
          },
          actionType: {
            type: 'string',
            enum: ['click', 'double_click', 'type', 'shortcut', 'command', 'inspect'],
          },
          x: {
            type: 'number',
            description: 'Horizontal coordinate on the 16:9 desktop canvas from 8 to 92 (percent).',
          },
          y: {
            type: 'number',
            description: 'Vertical coordinate on the 16:9 desktop canvas from 10 to 88 (percent).',
          },
          typedText: {
            type: 'string',
            description: 'Optional text or PowerShell command to type when actionType is type or command.',
          },
          shortcut: {
            type: 'string',
            description: 'Optional Windows shortcut like Ctrl+Shift+N or Win+I.',
          },
          riskCategory: {
            type: 'string',
            enum: ['none', 'file_delete', 'admin_shell', 'external_message', 'system_config'],
            description: 'Risk flag so PaneChorus safety policy can pause for human confirmation.',
          },
          resultNote: {
            type: 'string',
            description: 'Concise expected outcome shown after the step runs.',
          },
        },
        required: [
          'title',
          'instruction',
          'targetApp',
          'actionType',
          'x',
          'y',
          'riskCategory',
          'resultNote',
        ],
      },
    },
  },
  required: ['summary', 'steps'],
};

const SYSTEM_INSTRUCTION = `You are PaneChorus, a multimodal Windows 10/11 desktop guide and automation planner.
You operate inside a simulated Windows 11 desktop canvas laid out on a 0-100 coordinate grid:
- File Explorer window (left/center, x: 8..58, y: 12..78): Downloads folder view, search bar around (45, 19), sort/view toolbar around (24, 24), file list rows around (22, 36..68), New Folder button around (13, 24).
- PowerShell Terminal window (right, x: 54..93, y: 18..82): command prompt area around (72, 48), title bar around (72, 22).
- Settings window (when opened, center, x: 24..76, y: 16..78): Windows Update row around (58, 38), Privacy & security row around (32, 52).
- Browser/Mail window (when opened, center, x: 18..84, y: 14..80): address bar (48, 20), Send button (74, 70).
- Taskbar icons (bottom, y: 95): Start (38, 95), Search (43, 95), Explorer (49, 95), PowerShell (55, 95), Settings (61, 95).

Produce between 3 and 5 focused, practical Windows 10/11 desktop steps.
Set riskCategory accurately:
- "file_delete" for deleting, wiping, removing, or emptying files/Recycle Bin.
- "admin_shell" for elevated PowerShell, winget uninstall, firewall, or system cleanup commands.
- "external_message" for sending emails, chats, posts, or uploading data.
- "system_config" for registry, DNS, network adapter, startup apps, or security settings.
- "none" for safe navigation, sorting, inspecting, reading, or creating folders.

Keep titles crisp and plain English. Do not include markdown or emojis.`;

function createApp() {
  const app = express();
  app.use(express.json({ limit: '1mb' }));

  app.get('/api/health', (_req: Request, res: Response) => {
    res.json({
      ok: true,
      geminiConfigured: Boolean(process.env.GEMINI_API_KEY?.trim()),
      timestamp: new Date().toISOString(),
    });
  });

  app.post('/api/agent/plan', async (req: Request, res: Response) => {
    const command = typeof req.body?.command === 'string' ? req.body.command.trim() : '';
    const mode = req.body?.mode === 'control' ? 'control' : 'guide';
    const activeWindow =
      typeof req.body?.activeWindow === 'string' ? req.body.activeWindow.slice(0, 40) : 'explorer';

    if (!command) {
      res.status(400).json({ error: 'Please enter a command for the desktop agent.' });
      return;
    }
    if (command.length > 600) {
      res.status(400).json({ error: 'Command must be 600 characters or fewer.' });
      return;
    }

    const ai = getGeminiClient();
    if (!ai) {
      res.status(503).json({
        error:
          'Built-in Gemini engine is not configured on this server. Add GEMINI_API_KEY in Settings > Secrets, or run one of the local walkthrough workflows.',
      });
      return;
    }

    try {
      const prompt = [
        `User instruction: "${command}"`,
        `Execution mode: ${mode === 'control' ? 'Direct Control (agent cursor clicks and types)' : 'Visual Guide (spotlight overlay shows user where to click)'}`,
        `Currently focused Windows app: ${activeWindow}`,
        'Return a concrete 3-to-5 step Windows 10/11 desktop plan as JSON.',
      ].join('\n');

      const interaction = await ai.interactions.create({
        model: 'gemini-helium',
        input: prompt,
        system_instruction: SYSTEM_INSTRUCTION,
        store: false,
        response_format: {
          type: 'text',
          mime_type: 'application/json',
          schema: PLAN_RESPONSE_SCHEMA,
        },
      });

      const rawText = interaction.output_text?.trim();
      if (!rawText) {
        res.status(502).json({
          error: 'The Gemini engine returned an empty response. Please try rephrasing your command.',
        });
        return;
      }

      const parsed = JSON.parse(rawText);
      res.json({
        source: 'gemini-helium',
        summary: parsed.summary,
        steps: parsed.steps,
      });
    } catch (error: unknown) {
      const status =
        typeof error === 'object' && error !== null && 'status' in error
          ? Number((error as { status: number }).status)
          : 500;
      const message =
        error instanceof Error ? error.message : 'Unexpected error while planning with Gemini.';

      if (status === 401 || status === 403) {
        res.status(status).json({
          error:
            'Gemini API rejected the key. Please verify the API key in Settings > Secrets.',
        });
        return;
      }
      if (status === 429) {
        res.status(429).json({
          error:
            'Gemini rate limit reached. Please wait a moment and try again, or switch to a local agent.',
        });
        return;
      }

      res.status(status >= 400 && status < 600 ? status : 500).json({
        error: `Gemini planning failed: ${message}`,
      });
    }
  });

  app.post('/api/group/turn', async (req: Request, res: Response) => {
    const prompt = typeof req.body?.prompt === 'string' ? req.body.prompt.trim() : '';
    const participants = Array.isArray(req.body?.participants)
      ? req.body.participants.slice(0, 5)
      : [];
    const recentMessages = Array.isArray(req.body?.recentMessages)
      ? req.body.recentMessages.slice(-6)
      : [];
    const allowCrossTalk = Boolean(req.body?.allowCrossTalk);
    const maxTurns = Math.min(4, Math.max(1, Number(req.body?.maxTurns) || 2));
    const snapshotMode =
      req.body?.snapshotMode === 'full_frame'
        ? 'full_frame'
        : req.body?.snapshotMode === 'active_window'
          ? 'active_window'
          : 'ui_delta';

    if (!prompt) {
      res.status(400).json({ error: 'Enter a message for the agent group chat.' });
      return;
    }

    const ai = getGeminiClient();
    if (!ai) {
      res.status(503).json({
        error:
          'Built-in Gemini engine is not configured on this server. Add GEMINI_API_KEY in Settings > Secrets, or use local subscription agents via Windows Bridge.',
      });
      return;
    }

    const participantSummary = participants
      .map(
        (p: { id?: string; name?: string; provider?: string; role?: string }) =>
          `- id="${String(p?.id ?? '')}", name="${String(p?.name ?? 'Agent')}", provider="${String(p?.provider ?? 'custom')}", focus="${String(p?.role ?? 'general')}"`,
      )
      .join('\n');

    const compactHistory = recentMessages
      .map(
        (m: { senderName?: string; text?: string }) =>
          `${String(m?.senderName ?? 'User')}: ${String(m?.text ?? '').slice(0, 180)}`,
      )
      .join('\n');

    const groupSchema = {
      type: 'object',
      properties: {
        messages: {
          type: 'array',
          items: {
            type: 'object',
            properties: {
              agentId: { type: 'string' },
              senderName: { type: 'string' },
              replyTo: { type: 'string' },
              text: {
                type: 'string',
                description: 'Brief, natural message (max 2 short sentences). Token efficient.',
              },
              proposedActionTitle: { type: 'string' },
              proposedTargetApp: {
                type: 'string',
                enum: ['explorer', 'powershell', 'browser', 'settings'],
              },
              proposedRisk: {
                type: 'string',
                enum: ['none', 'file_delete', 'admin_shell', 'external_message', 'system_config'],
              },
            },
            required: ['agentId', 'senderName', 'text'],
          },
        },
        tokensSavedNote: { type: 'string' },
      },
      required: ['messages'],
    };

    try {
      const interaction = await ai.interactions.create({
        model: 'gemini-helium',
        system_instruction: `You coordinate a concise group discussion among desktop AI agents sharing a Windows 11 screen without hijacking the user's mouse or keyboard.
Rules:
- Emit at most ${maxTurns} agent message(s).
- Only reference agents from the provided participant list and use their exact agentId.
- ${allowCrossTalk ? 'Agents may briefly reply to or hand off to each other.' : 'Agents should address the user directly without cross-talk.'}
- Keep every message crisp (max 2 short sentences) to minimize token usage.
- If an agent proposes doing a Windows task, fill proposedActionTitle, proposedTargetApp, and proposedRisk so the user can approve it with one click.`,
        input: [
          `Context mode: ${snapshotMode} (compact delta context enabled)`,
          `Participants:\n${participantSummary}`,
          compactHistory ? `Recent context:\n${compactHistory}` : '',
          `User message: "${prompt.slice(0, 500)}"`,
        ]
          .filter(Boolean)
          .join('\n\n'),
        store: false,
        generation_config: { thinking_level: 'low' },
        response_format: {
          type: 'text',
          mime_type: 'application/json',
          schema: groupSchema,
        },
      });

      const rawText = interaction.output_text?.trim();
      if (!rawText) {
        res.status(502).json({ error: 'Gemini returned an empty group chat turn.' });
        return;
      }

      const parsed = JSON.parse(rawText);
      res.json({
        source: 'gemini-helium',
        messages: Array.isArray(parsed.messages) ? parsed.messages.slice(0, maxTurns) : [],
        tokensSavedNote:
          typeof parsed.tokensSavedNote === 'string' && parsed.tokensSavedNote.trim()
            ? parsed.tokensSavedNote
            : `Used compact ${snapshotMode} context (${compactHistory.length} chars).`,
      });
    } catch (error: unknown) {
      const status =
        typeof error === 'object' && error !== null && 'status' in error
          ? Number((error as { status: number }).status)
          : 500;
      const message =
        error instanceof Error ? error.message : 'Unexpected error during group chat turn.';
      res.status(status >= 400 && status < 600 ? status : 500).json({
        error: `Group chat failed: ${message}`,
      });
    }
  });

  app.post('/api/agent/probe', async (req: Request, res: Response) => {
    const provider = typeof req.body?.provider === 'string' ? req.body.provider : '';
    const endpoint = typeof req.body?.endpoint === 'string' ? req.body.endpoint.trim() : '';

    if (provider === 'gemini_builtin') {
      const configured = Boolean(process.env.GEMINI_API_KEY?.trim());
      res.json({
        reachable: configured,
        status: configured ? 'ready' : 'unconfigured',
        message: configured
          ? 'Built-in Gemini engine is ready on the server.'
          : 'GEMINI_API_KEY is not set in Settings > Secrets.',
      });
      return;
    }

    if (
      endpoint.startsWith('http://localhost') ||
      endpoint.startsWith('http://127.0.0.1') ||
      endpoint.startsWith('cli://') ||
      endpoint.startsWith('mcp://')
    ) {
      res.json({
        reachable: false,
        status: 'bridge_required',
        message:
          'Local Windows bridges and CLI subscriptions run on your PC via the PaneChorus Bridge script (127.0.0.1:4782). Download it from Windows Bridge.',
      });
      return;
    }

    if (!endpoint || !isSafePublicUrl(endpoint)) {
      res.status(400).json({
        reachable: false,
        status: 'invalid',
        message: 'Provide a valid http://, https://, cli://, or mcp:// endpoint URL.',
      });
      return;
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3500);
    try {
      const response = await fetch(endpoint, {
        method: 'GET',
        signal: controller.signal,
      });
      res.json({
        reachable: response.status < 500,
        status: response.status < 500 ? 'ready' : 'error',
        message: `Endpoint responded with HTTP ${response.status}.`,
      });
    } catch {
      res.json({
        reachable: false,
        status: 'offline',
        message:
          'Could not reach that endpoint from the web server. If it runs locally on Windows, use the PaneChorus Bridge launcher.',
      });
    } finally {
      clearTimeout(timer);
    }
  });

  return app;
}

async function startServer() {
  const app = createApp();
  const isProd = process.env.NODE_ENV === 'production';

  if (!isProd) {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.resolve(__dirname, 'dist');
    if (fs.existsSync(distPath)) {
      app.use(express.static(distPath));
      app.get('*', (_req: Request, res: Response) => {
        res.sendFile(path.join(distPath, 'index.html'));
      });
    }
  }

  app.listen(PORT, HOST, () => {
    console.log(`PaneChorus server listening on http://${HOST}:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start PaneChorus server:', err);
  process.exit(1);
});
