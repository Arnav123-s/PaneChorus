import { Ellipsis, X } from 'lucide-react';
import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react';

const FOCUS = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand';
const VARIANTS = {
  primary: 'bg-brand text-white shadow-[0_3px_0_var(--color-brand-dark)] hover:brightness-110 active:translate-y-0.5 active:shadow-none',
  dark: 'bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 hover:opacity-90',
  outline:
    'border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 shadow-[0_2px_0_var(--color-slate-200)] dark:shadow-none active:translate-y-0.5 active:shadow-none hover:bg-slate-50 dark:hover:bg-slate-800',
  danger: 'bg-rose-600 text-white shadow-[0_3px_0_var(--color-rose-800)] hover:brightness-110 active:translate-y-0.5 active:shadow-none',
};

export function Button({
  variant = 'outline',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof VARIANTS }) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex h-10 items-center justify-center gap-2 px-4 rounded-xl text-sm font-bold transition whitespace-nowrap shrink-0 disabled:opacity-45 disabled:cursor-not-allowed ${FOCUS} ${VARIANTS[variant]} ${className}`}
    />
  );
}

export function IconButton({ label, className = '', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...props}
      className={`inline-flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors shrink-0 ${FOCUS} ${className}`}
    />
  );
}

export function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (next: boolean) => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors ${FOCUS} ${
        checked ? 'bg-brand' : 'bg-slate-300 dark:bg-slate-700'
      }`}
    >
      <span
        aria-hidden="true"
        className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? 'translate-x-5' : 'translate-x-0'}`}
      />
    </button>
  );
}

export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex items-center p-1 rounded-xl bg-slate-200/70 dark:bg-slate-800 max-w-full overflow-x-auto">
      {options.map(([id, text]) => (
        <button
          key={id}
          type="button"
          aria-pressed={value === id}
          onClick={() => onChange(id)}
          className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors whitespace-nowrap shrink-0 ${FOCUS} ${
            value === id
              ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm'
              : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
          }`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

export function Card({ id, title, hint, action, children, className = '' }: {
  id?: string;
  title?: string;
  hint?: string;
  action?: ReactNode;
  children?: ReactNode;
  className?: string;
}) {
  return (
    <section id={id} className={`scroll-mt-20 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm ${className}`}>
      {title && (
        <div className={`flex items-start justify-between gap-3 ${children ? 'mb-3' : ''}`}>
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">{title}</h2>
            {hint && <p className="text-sm text-slate-500 dark:text-slate-400 mt-0.5">{hint}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export const INPUT = `w-full h-11 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 px-3 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 ${FOCUS}`;

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block space-y-1.5 text-sm">
      <span className="mb-1.5 block font-medium text-slate-700 dark:text-slate-300">{label}</span>
      {children}
      {hint && <span className="block text-xs text-slate-500 dark:text-slate-400">{hint}</span>}
    </label>
  );
}

/** What is needed less often, in words, behind three dots. */
export function More({ label, items }: { label: string; items: { icon: ReactNode; text: string; onClick: () => void; disabled?: boolean; danger?: boolean }[] }) {
  const [open, setOpen] = useState(false);
  const place = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    place.current?.querySelector<HTMLButtonElement>('[role=menuitem]:not(:disabled)')?.focus();
    const away = (event: PointerEvent) => !place.current?.contains(event.target as Node) && setOpen(false);
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open]);
  const close = () => {
    setOpen(false);
    button.current?.focus();
  };
  return (
    <div
      ref={place} className="relative"
      onKeyDown={(event) => {
        if (!open) return;
        if (event.key === 'Escape') close();
        const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
        if (!step) return;
        event.preventDefault();
        const all = [...place.current!.querySelectorAll<HTMLButtonElement>('[role=menuitem]:not(:disabled)')];
        all[(all.indexOf(document.activeElement as HTMLButtonElement) + step + all.length) % all.length]?.focus();
      }}
      onBlur={(event) => event.relatedTarget && !event.currentTarget.contains(event.relatedTarget) && setOpen(false)}
    >
      <button
        ref={button} type="button" aria-label={label} title="More" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}
        className={`inline-flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors ${FOCUS} ${open ? 'bg-slate-100 dark:bg-slate-800' : ''}`}
      >
        <Ellipsis className="h-5 w-5" />
      </button>
      {open && (
        <div role="menu" aria-label={label} className="pop-in absolute right-0 top-full z-20 mt-1 w-64 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-1.5 shadow-xl">
          {items.map((item) => (
            <button
              key={item.text} type="button" role="menuitem" disabled={item.disabled}
              onClick={() => {
                close();
                item.onClick();
              }}
              className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-sm font-medium disabled:opacity-45 hover:bg-slate-100 dark:hover:bg-slate-800 focus-visible:bg-slate-100 dark:focus-visible:bg-slate-800 outline-none ${item.danger ? 'text-rose-700 dark:text-rose-400' : ''}`}
            >
              {item.icon} {item.text}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Something that cannot be taken back is asked a second time, in the same place. It calms down again by itself. */
export function Twice({ children, sure, onYes, ...props }: Omit<Parameters<typeof Button>[0], 'onClick'> & { sure: string; onYes: () => void }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <Button {...props} onClick={() => setAsking(true)}>{children}</Button>;
  return (
    <Button
      variant="danger" autoFocus onBlur={() => setAsking(false)} onKeyDown={(e) => e.key === 'Escape' && setAsking(false)}
      onClick={() => {
        setAsking(false);
        onYes();
      }}
    >
      {sure}
    </Button>
  );
}

/** A panel from the side. Escape or a click next to it closes it. */
export function Drawer({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const key = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
    document.addEventListener('keydown', key);
    return () => {
      document.removeEventListener('keydown', key);
      before?.focus();
    };
  }, []);
  return (
    <div className="fixed inset-0 z-50 !m-0 flex justify-end">
      <div className="fade-in absolute inset-0 bg-slate-950/40" onClick={onClose} aria-hidden="true" />
      <div role="dialog" aria-modal="true" aria-labelledby="drawer-title" className="slide-in relative w-full max-w-md h-full overflow-y-auto bg-white dark:bg-slate-900 p-5 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <h2 id="drawer-title" className="pt-1.5 text-base font-semibold break-words min-w-0">{title}</h2>
          <IconButton label="Close" autoFocus onClick={onClose}><X className="h-4 w-4" /></IconButton>
        </div>
        {children}
      </div>
    </div>
  );
}

/** Nothing here yet, said by a pet and not by an empty box. */
export function Empty({ pet, title, children }: { pet: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="fade-in flex flex-col items-center gap-1 px-6 py-10 text-center">
      {pet}
      <p className="mt-2 text-base font-semibold">{title}</p>
      {children && <div className="max-w-md text-sm text-slate-600 dark:text-slate-300">{children}</div>}
    </div>
  );
}
