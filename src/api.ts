import { useCallback, useEffect, useRef, useState } from 'react';
import type { StudioState } from './types';

/** The service puts a one-time secret in the address. Keep it for this window only. */
function readToken(): string {
  const fromHash = new URLSearchParams(window.location.hash.slice(1)).get('token');
  if (fromHash) {
    sessionStorage.setItem('panechorus.token', fromHash);
    window.history.replaceState(null, '', window.location.pathname);
  }
  return fromHash ?? sessionStorage.getItem('panechorus.token') ?? '';
}

const token = readToken();

export async function send(method: 'GET' | 'POST' | 'PUT' | 'DELETE', path: string, body: unknown = {}): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: method === 'DELETE' || method === 'GET' ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error('PaneChorus is not running. Start it again to continue.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? `The request failed (${response.status}).`);
  return data;
}

export async function fetchScreen(signal: AbortSignal): Promise<Blob> {
  const response = await fetch('/api/screen.jpg', { headers: { Authorization: `Bearer ${token}` }, signal });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error ?? 'The screen is not available.');
  return response.blob();
}

export async function fetchPicture(taskId: string): Promise<Blob> {
  const response = await fetch(`/api/tasks/${taskId}/picture.png`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error('That picture is not there any more.');
  return response.blob();
}

export async function sendSound(sound: Int16Array): Promise<{ text: string; owner: boolean | null }> {
  const response = await fetch('/api/voice/hear', {
    method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/octet-stream' }, body: sound.slice().buffer,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? 'That did not work.');
  return data;
}

export async function fetchSpeech(agentId: string, text: string): Promise<Blob> {
  const response = await fetch('/api/voice/say', {
    method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ agentId, text }),
  });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error ?? 'That did not work.');
  return response.blob();
}

export type Connection = 'connecting' | 'open' | 'closed';

const LOOKS = ['focus', 'blur'];

/** Live state from the service. There is no offline or demo data to fall back to. */
export function useStudio() {
  const [state, setState] = useState<StudioState | null>(null);
  const [connection, setConnection] = useState<Connection>('connecting');
  const [error, setError] = useState<string | null>(null);
  const retry = useRef(0);

  useEffect(() => {
    let socket: WebSocket;
    let timer = 0;
    let ended = false;
    /** Messages of the system are only for a user who looks at something else. */
    const tell = () => {
      if (socket.readyState === WebSocket.OPEN) socket.send(document.hasFocus() && !document.hidden ? 'looking' : 'away');
    };
    const connect = () => {
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
      socket = new WebSocket(`${scheme}://${window.location.host}/api/events?token=${encodeURIComponent(token)}`);
      socket.onmessage = (event) => {
        retry.current = 0;
        setState(JSON.parse(event.data));
        setConnection('open');
      };
      socket.onopen = tell;
      socket.onclose = () => {
        if (ended) return;
        setConnection('closed');
        timer = window.setTimeout(connect, Math.min(1000 * 2 ** retry.current++, 8000));
      };
    };
    connect();
    for (const name of LOOKS) window.addEventListener(name, tell);
    document.addEventListener('visibilitychange', tell);
    return () => {
      ended = true;
      for (const name of LOOKS) window.removeEventListener(name, tell);
      document.removeEventListener('visibilitychange', tell);
      window.clearTimeout(timer);
      socket.close();
    };
  }, []);

  /** Run a request and show its error, if any. Resolves to true on success. */
  const run = useCallback(async (request: Promise<unknown>) => {
    try {
      setError(null);
      await request;
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
      return false;
    }
  }, []);

  return { state, connection, error, clearError: () => setError(null), run };
}

export type Run = ReturnType<typeof useStudio>['run'];
