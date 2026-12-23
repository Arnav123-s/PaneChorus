import { CornerUpLeft, Play, Plus, Send, Trash2, X } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { send, type Run } from '../api';
import { AGENT_STATUS, completeMention, formatTime, handleOf, mentionMatches, moodOf, originOf } from '../labels';
import type { Chat, ChatMessage, StudioState } from '../types';
import { Buddy } from './Buddy';
import { RankTag } from './RankTag';
import { useKept } from '../kept';
import { Button, Card, Empty, Field, IconButton, INPUT, Toggle, Twice } from './ui';

export function GroupChatView({ state, run, onOpenStudio }: { state: StudioState; run: Run; onOpenStudio: () => void }) {
  const [text, setText] = useKept('chat');
  const [replyTo, setReplyTo] = useState<ChatMessage | null>(null);
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const [chatId, setChatId] = useState('all');
  const [creating, setCreating] = useState(false);
  const chat = state.chats.find((c) => c.id === chatId) ?? state.chats[0];
  const messages = state.messages.filter((m) => (m.chatId ?? 'all') === chat.id);
  const answering = state.chatBusy[chat.id] ?? [];
  const inChat = state.agents.filter((a) => chat.members.length === 0 || chat.members.includes(a.id));
  const members = inChat.filter((a) => a.permissions.groupDiscuss && !a.paused);
  const able = members.filter((a) => a.lastStatus === 'ready');
  const matches = mentionMatches(text, members);
  const busy = answering.length > 0;

  useEffect(() => {
    // Braces matter: newer browsers return a promise here, which React would treat as a cleanup function.
    end.current?.scrollIntoView({ block: 'nearest' });
  }, [chat.id, messages.length, answering.length]);

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!text.trim() || busy || sending) return;
    setSending(true);
    if (await run(send('POST', '/chat', { text, replyTo: replyTo?.id ?? '', chatId: chat.id }))) {
      setText('');
      setReplyTo(null);
    }
    setSending(false);
  };

  const keys = (event: KeyboardEvent) => {
    if (event.key === 'Tab' && matches.length) {
      event.preventDefault();
      setText(completeMention(text, matches[0]));
    } else if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 lg:h-full lg:min-h-[380px]">
      <div className="lg:col-span-8 flex flex-col min-h-[560px] lg:min-h-0 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
        <ChatTabs
          chats={state.chats}
          active={chat.id}
          onSelect={(id) => {
            setChatId(id);
            setReplyTo(null);
          }}
          onNew={() => setCreating(true)}
        />
        <div className="flex-1 overflow-y-auto p-5 space-y-5 bg-page dark:bg-slate-950">
          {messages.length === 0 && !busy && (
            <div className="!m-0 grid h-full place-items-center"><Empty
              pet={<span className="flex items-end -space-x-2">{(able.length ? able : inChat).slice(0, 4).map((a) => <Buddy key={a.id} agentId={a.id} color={a.cursorColor} size={56} mood={moodOf(undefined, a)} />)}</span>}
              title={able.length === 1 ? `Say hello to ${able[0].name}` : 'Talk to your agents together'}
            >
              <p>
                {able.length > 1 && 'Type @ to choose who answers. '}Agents can offer to do something for you, and nothing runs until you launch it.
              </p>
              {able.length > 0 && (
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  {['What can you do for me?', 'Help me plan my day', 'What do you need from me to start?'].map((line) => (
                    <Button key={line} onClick={() => {
                      setText(line);
                      input.current?.focus();
                    }}>{line}</Button>
                  ))}
                </div>
              )}
            </Empty></div>
          )}
          {messages.map((message) => (
            <Message key={message.id} message={message} state={state} run={run} onOpenStudio={onOpenStudio} onReply={() => {
              setReplyTo(message);
              const agent = state.agents.find((a) => a.id === message.senderId);
              if (agent && !text) setText(`@${handleOf(agent)} `);
              input.current?.focus();
            }} />
          ))}
          {answering.map((id) => {
            const agent = state.agents.find((a) => a.id === id);
            return (
              agent && (
                <p key={id} className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400">
                  <Buddy agentId={agent.id} color={agent.cursorColor} size={30} mood="talking" />
                  {agent.name} is thinking
                  {[0, 1, 2].map((i) => (
                    <span key={i} className="typing-dot h-1 w-1 rounded-full bg-slate-400" style={{ animationDelay: `${i * 150}ms` }} />
                  ))}
                </p>
              )
            );
          })}
          <div ref={end} className="!m-0" />
        </div>

        <form onSubmit={submit} className="relative p-3 border-t border-slate-200 dark:border-slate-800">
          {matches.length > 0 && (
            <ul className="absolute bottom-full left-3 mb-1 w-64 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg overflow-hidden">
              {matches.map((agent) => (
                <li key={agent.id}>
                  <button
                    type="button"
                    onClick={() => {
                      setText(completeMention(text, agent));
                      input.current?.focus();
                    }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-sm text-left hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    <Buddy agentId={agent.id} color={agent.cursorColor} size={30} />
                    <span className="font-mono">@{handleOf(agent)}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {replyTo && (
            <p className="flex items-center justify-between gap-2 mb-2 text-sm text-slate-500 dark:text-slate-400">
              <span className="truncate">
                Replying to {replyTo.senderName}: {replyTo.text}
              </span>
              <IconButton label="Cancel reply" onClick={() => setReplyTo(null)}>
                <X className="h-3.5 w-3.5" />
              </IconButton>
            </p>
          )}
          <div className="flex items-end gap-2">
            <textarea
              ref={input}
              aria-label="Message"
              rows={2}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={keys}
              placeholder={members.length > 1 ? 'Message your agents. Type @ to pick who answers.' : `Message ${members[0]?.name ?? 'your agents'}`}
              title="Enter sends, Shift and Enter starts a new line"
              className={`${INPUT} !h-auto py-2 !text-sm resize-none`}
            />
            <Button type="submit" variant="primary" disabled={!text.trim() || busy || sending}>
              <Send className="h-3.5 w-3.5" /> Send
            </Button>
          </div>
        </form>
      </div>

      <aside className="lg:col-span-4 space-y-5 overflow-y-auto pb-1">
        {creating && (
          <NewChat
            state={state}
            onClose={() => setCreating(false)}
            onCreate={async (name, ids) => {
              const request = send('PUT', '/chats', { name, members: ids });
              if (await run(request)) {
                setChatId(((await request) as Chat).id);
                setCreating(false);
              }
            }}
          />
        )}
        <Card title="Members" hint="Turn off agents that should not speak in chats.">
          {inChat.length === 0 && <p className="text-sm text-slate-500 dark:text-slate-400">Nobody yet. Set up your first agent under Home.</p>}
          <ul className="space-y-3">
            {inChat.map((agent) => (
              <li key={agent.id} className="flex items-center gap-3">
                <Buddy agentId={agent.id} color={agent.cursorColor} size={34} mood={moodOf(undefined, agent)} />
                <div className="min-w-0 flex-1 text-sm">
                  <p className="font-semibold truncate">{agent.name}{agent.rank && agent.rank !== 'helper' && <RankTag rank={agent.rank} />}</p>
                  <p className={AGENT_STATUS[agent.lastStatus].tone}>{AGENT_STATUS[agent.lastStatus].label}</p>
                </div>
                <Toggle
                  label={`${agent.name} may speak in chats`}
                  checked={agent.permissions.groupDiscuss}
                  onChange={(groupDiscuss) => run(send('PUT', '/agents', { ...agent, permissions: { ...agent.permissions, groupDiscuss } }))}
                />
              </li>
            ))}
          </ul>
        </Card>
        <Card title="This chat">
          <div className="space-y-4">
            {inChat.length > 1 && <><div className="flex items-center justify-between gap-3 text-sm">
              <div>
                <p className="font-medium">Agents see each other&apos;s answers</p>
                <p className="text-slate-500 dark:text-slate-400">Off: they answer at the same time, independently.</p>
              </div>
              <Toggle
                label="Agents see each other's answers"
                checked={state.settings.allowAgentCrossTalk}
                onChange={(allowAgentCrossTalk) => run(send('PUT', '/settings', { settings: { allowAgentCrossTalk } }))}
              />
            </div>
            <Field label="Most agents answering one message">
              <select
                value={state.settings.maxGroupAutoTurns}
                onChange={(e) => run(send('PUT', '/settings', { settings: { maxGroupAutoTurns: Number(e.target.value) } }))}
                className={INPUT}
              >
                {[1, 2, 3, 4].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </Field></>}
            <div className="flex gap-2">
              <Twice disabled={!messages.length || busy} sure="Delete all messages" onYes={() => void run(send('DELETE', `/chat?id=${chat.id}`))}>
                <Trash2 className="h-3.5 w-3.5" /> Clear chat
              </Twice>
              {chat.id !== 'all' && (
                <Twice disabled={busy} sure="Delete this chat" onYes={() => void run(send('DELETE', `/chats/${chat.id}`))}>
                  Delete chat
                </Twice>
              )}
            </div>
          </div>
        </Card>
      </aside>
    </div>
  );
}

function ChatTabs({ chats, active, onSelect, onNew }: { chats: Chat[]; active: string; onSelect: (id: string) => void; onNew: () => void }) {
  return (
    <div className="flex items-center gap-1 px-3 h-12 shrink-0 border-b border-slate-200 dark:border-slate-800 overflow-x-auto">
      {chats.map((chat) => (
        <button
          key={chat.id}
          type="button"
          aria-pressed={chat.id === active}
          onClick={() => onSelect(chat.id)}
          className={`h-8 px-3 rounded-lg text-sm font-medium whitespace-nowrap ${
            chat.id === active ? 'bg-brand/10 text-brand dark:text-brand-soft' : 'hover:bg-slate-100 dark:hover:bg-slate-800'
          }`}
        >
          {chat.name}
        </button>
      ))}
      <IconButton label="New chat" onClick={onNew}>
        <Plus className="h-4 w-4" />
      </IconButton>
    </div>
  );
}

function NewChat({ state, onClose, onCreate }: { state: StudioState; onClose: () => void; onCreate: (name: string, members: string[]) => Promise<void> }) {
  const [name, setName] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const names = state.agents.filter((a) => picked.includes(a.id)).map((a) => a.name);
  return (
    <Card title="New chat" hint="Pick one agent for a private chat, or several for a group.">
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          void onCreate(name.trim() || names.join(', ').slice(0, 48), picked);
        }}
      >
        <Field label="Chat name">
          <input value={name} maxLength={48} onChange={(e) => setName(e.target.value)} placeholder={names.join(', ') || 'Optional'} className={INPUT} />
        </Field>
        <ul className="space-y-1.5 max-h-56 overflow-y-auto">
          {state.agents.map((agent) => (
            <li key={agent.id}>
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={picked.includes(agent.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, agent.id] : picked.filter((id) => id !== agent.id))}
                />
                {agent.name}
              </label>
            </li>
          ))}
        </ul>
        <div className="flex gap-2">
          <Button type="submit" variant="primary" disabled={!picked.length}>
            Create chat
          </Button>
          <Button onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Card>
  );
}

function Message({ message, state, run, onReply, onOpenStudio }: {
  message: ChatMessage;
  state: StudioState;
  run: Run;
  onReply: () => void;
  onOpenStudio: () => void;
}) {
  if (message.senderType === 'system') {
    return <p className="text-sm text-center text-amber-700 dark:text-amber-400">{message.text}</p>;
  }
  const mine = message.senderType === 'user';
  const original = message.replyTo ? state.messages.find((m) => m.id === message.replyTo) : undefined;
  const agent = state.agents.find((a) => a.id === message.senderId);
  const doer = state.agents.find((a) => a.id === message.proposal?.agentId);
  return (
    <div className={`chat-msg-in group flex gap-3 ${mine ? 'flex-row-reverse' : ''}`}>
      {!mine && <Buddy agentId={message.senderId} color={message.color ?? '#64748B'} size={40} />}
      <div className="max-w-[85%] min-w-0">
        <p className={`text-xs text-slate-500 dark:text-slate-400 ${mine ? 'text-right' : ''}`}>
          <span className="font-semibold text-slate-700 dark:text-slate-200">
            {message.senderName}
            {agent?.rank && agent.rank !== 'helper' && <RankTag rank={agent.rank} />}
            {message.to && ` to ${message.to}`}
          </span>
          {message.model && <span> {agent ? originOf({ ...agent, lastModel: message.model === 'default' ? '' : message.model }) : message.model}</span>} {formatTime(message.timestamp)}
          {message.tokens !== undefined && ` · ${message.tokens.toLocaleString()} tokens`}
        </p>
        <div
          className={`mt-1 rounded-2xl px-3.5 py-2.5 text-sm whitespace-pre-wrap break-words ${
            mine ? 'bg-brand text-white' : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700'
          }`}
        >
          {original && <p className="mb-1.5 text-sm opacity-75 truncate">Reply to {original.senderName}: {original.text}</p>}
          {message.text}
        </div>
        {message.proposal && (
          <div className="mt-2 rounded-2xl border border-brand/40 bg-brand/5 px-3.5 py-3 text-sm">
            <p className="font-semibold">{doer && doer.id !== message.senderId ? `Wants ${doer.name} to do this` : 'Offers to do this on your computer'}</p>
            <p className="mt-1 break-words">{message.proposal.task}</p>
            {message.proposal.launched ? (
              <button type="button" onClick={onOpenStudio} className="mt-2 font-semibold text-brand dark:text-brand-soft hover:underline">
                Launched. Watch it on Home
              </button>
            ) : (
              <Button variant="primary" className="mt-2.5" onClick={() => run(send('POST', `/chat/${message.id}/launch`))}>
                <Play className="h-3.5 w-3.5" /> Launch
              </Button>
            )}
          </div>
        )}
      </div>
      {!mine && (
        <IconButton label={`Reply to ${message.senderName}`} onClick={onReply} className="opacity-0 group-hover:opacity-100 focus:opacity-100 self-center">
          <CornerUpLeft className="h-3.5 w-3.5" />
        </IconButton>
      )}
    </div>
  );
}
