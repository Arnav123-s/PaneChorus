import { Component, type ReactNode } from 'react';
import { keep } from '../kept';
import { Button } from './ui';

/** A mistake in one page must never leave the user with an empty window. The agents work on, and "Stop all" stays where it is. */
export class Oops extends Component<{ children: ReactNode; onHome?: () => void }, { problem: string }> {
  state = { problem: '' };

  static getDerivedStateFromError(cause: unknown) {
    return { problem: cause instanceof Error ? cause.message : String(cause) };
  }

  render() {
    if (!this.state.problem) return this.props.children;
    return (
      <section role="alert" className="mx-auto max-w-lg rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 p-8 text-center shadow-sm">
        <h2 className="text-xl font-bold">This page has a problem</h2>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">Your agents go on, and nothing is lost. Going back to Home usually helps.</p>
        <p className="mt-3 text-xs text-slate-500 dark:text-slate-400 break-words">What went wrong: {this.state.problem}</p>
        <Button
          variant="primary" className="mt-5"
          onClick={() => {
            keep('page', '');
            if (this.props.onHome) this.props.onHome();
            else window.location.reload();
          }}
        >
          Back to Home
        </Button>
      </section>
    );
  }
}
