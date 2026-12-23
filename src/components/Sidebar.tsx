import { Bot, CalendarClock, History, House, LifeBuoy, MessageSquare, Settings, X } from 'lucide-react';
import { originOf } from '../labels';
import type { AgentProfile, NavSection } from '../types';
import { Buddy } from './Buddy';

const NAV_ITEMS: { id: NavSection; label: string; icon: typeof House }[] = [
  { id: 'studio', label: 'Home', icon: House },
  { id: 'chat', label: 'Chat', icon: MessageSquare },
  { id: 'agents', label: 'My agents', icon: Bot },
  { id: 'schedule', label: 'Scheduled', icon: CalendarClock },
  { id: 'history', label: 'History', icon: History },
  { id: 'safety', label: 'Settings', icon: Settings },
  { id: 'system', label: 'Help and status', icon: LifeBuoy },
];

interface SidebarProps {
  active: NavSection;
  onSelect: (section: NavSection) => void;
  defaultAgent?: AgentProfile;
  working: number;
  asking: number;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({ active, onSelect, defaultAgent, working, asking, mobileOpen, onCloseMobile }: SidebarProps) {
  const select = (id: NavSection) => {
    onSelect(id);
    onCloseMobile();
  };

  const content = (
    <div className="dark flex h-full flex-col bg-slate-900 text-slate-100 border-r border-slate-800">
      <div className="flex h-16 items-center justify-between px-5 border-b border-slate-200 dark:border-slate-800">
        <span className="flex items-center gap-2 text-lg font-bold tracking-tight text-slate-900 dark:text-slate-100">
          <Buddy color="#B4532A" size={44} /> PaneChorus
        </span>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close navigation menu"
          className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 px-3 py-4 space-y-1">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => select(id)}
            aria-current={active === id ? 'page' : undefined}
            className={`w-full flex items-center justify-between gap-3 px-3 py-3 rounded-xl text-[15px] transition-colors whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
              active === id
                ? 'bg-brand/10 text-brand dark:bg-brand/20 dark:text-brand-soft font-semibold'
                : 'text-slate-600 dark:text-slate-300 font-medium hover:bg-slate-100 dark:hover:bg-slate-800/80 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            <span className="flex items-center gap-2.5">
              <Icon className="h-5 w-5 shrink-0" />
              {label}
            </span>
            {id === 'studio' && asking > 0 && <span className="pop-in rounded-full bg-amber-400 px-2 py-0.5 text-xs font-bold text-slate-900">{asking === 1 ? 'Needs you' : `${asking} need you`}</span>}
            {id === 'studio' && !asking && working > 0 && <span className="pop-in rounded-full bg-brand/40 px-2 py-0.5 text-xs font-bold text-slate-100">{working} working</span>}
          </button>
        ))}
      </nav>

      {defaultAgent && (
        <button
          type="button"
          onClick={() => select('agents')}
          className="p-4 text-left border-t border-slate-200 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
        >
          <p className="text-sm text-slate-500 dark:text-slate-400 mb-1">Usually works for you</p>
          <p className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">{defaultAgent.name}</p>
          <p className="text-sm text-slate-500 dark:text-slate-400 truncate mt-0.5">
            {originOf(defaultAgent)}
          </p>
        </button>
      )}
    </div>
  );

  return (
    <>
      <aside className="hidden lg:block w-60 shrink-0 h-screen sticky top-0">{content}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-slate-950/50" onClick={onCloseMobile} aria-hidden="true" />
          <aside className="relative z-10 w-64 max-w-[85vw] h-full shadow-xl">{content}</aside>
        </div>
      )}
    </>
  );
}
