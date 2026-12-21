import {
  Bot,
  Download,
  History,
  MessageSquare,
  Monitor,
  ShieldCheck,
  X,
} from 'lucide-react';
import type { AgentProfile, NavSection } from '../types';
import { PROVIDER_LABELS } from '../data/defaults';

interface SidebarProps {
  activeSection: NavSection;
  onSelect: (section: NavSection) => void;
  activeAgent: AgentProfile;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  sessionsCount: number;
  agentsCount: number;
  chatCount?: number;
}

const NAV_ITEMS: { id: NavSection; label: string; icon: typeof Monitor }[] = [
  { id: 'studio', label: 'Live Studio', icon: Monitor },
  { id: 'chat', label: 'Group Chat', icon: MessageSquare },
  { id: 'agents', label: 'Agents', icon: Bot },
  { id: 'bridge', label: 'Windows Bridge', icon: Download },
  { id: 'history', label: 'History', icon: History },
  { id: 'safety', label: 'Safety & Usage', icon: ShieldCheck },
];

export function Sidebar({
  activeSection,
  onSelect,
  activeAgent,
  mobileOpen,
  onCloseMobile,
  sessionsCount,
  agentsCount,
  chatCount,
}: SidebarProps) {
  const handleSelect = (id: NavSection) => {
    onSelect(id);
    onCloseMobile();
  };

  const navContent = (
    <div className="flex h-full flex-col bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800">
      <div className="flex h-16 items-center justify-between px-5 border-b border-slate-200 dark:border-slate-800">
        <button
          type="button"
          onClick={() => handleSelect('studio')}
          className="text-lg font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0067C0]"
        >
          PaneChorus
        </button>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close navigation menu"
          className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 px-3 py-4 space-y-1">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeSection === item.id;
          const count =
            item.id === 'agents'
              ? agentsCount
              : item.id === 'history'
                ? sessionsCount
                : item.id === 'chat'
                  ? chatCount
                  : undefined;

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => handleSelect(item.id)}
              aria-current={active ? 'page' : undefined}
              className={`w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-lg text-sm transition-all whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0067C0] ${
                active
                  ? 'bg-[#0067C0]/10 text-[#0067C0] dark:bg-[#0067C0]/20 dark:text-sky-300 font-semibold shadow-[inset_0_0_0_1px_rgba(0,103,192,0.16)] dark:shadow-[inset_0_0_0_1px_rgba(56,189,248,0.22)]'
                  : 'text-slate-600 dark:text-slate-300 font-medium hover:bg-slate-100 dark:hover:bg-slate-800/80 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <span className="flex items-center gap-2.5 min-w-0">
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </span>
              {count !== undefined && (
                <span
                  className={`text-xs font-mono tabular-nums ${
                    active ? 'text-[#0067C0] dark:text-sky-300 font-semibold' : 'text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {count}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="p-4 border-t border-slate-200 dark:border-slate-800">
        <p className="text-xs text-slate-500 dark:text-slate-400 mb-1">Default agent</p>
        <button
          type="button"
          onClick={() => handleSelect('agents')}
          className="w-full text-left group rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0067C0]"
        >
          <p className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate group-hover:text-[#0067C0] dark:group-hover:text-sky-300 transition-colors">
            {activeAgent.name}
          </p>
          <p className="text-xs text-slate-500 dark:text-slate-400 truncate mt-0.5">
            {PROVIDER_LABELS[activeAgent.provider]} · {activeAgent.model}
          </p>
        </button>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden lg:block w-60 shrink-0 h-screen sticky top-0">
        {navContent}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/50"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-64 max-w-[85vw] h-full shadow-xl">
            {navContent}
          </aside>
        </div>
      )}
    </>
  );
}
