import { Crown } from 'lucide-react';
import { RANK_LABELS } from '../labels';
import type { Rank } from '../types';

export function RankTag({ rank }: { rank: Rank }) {
  return (
    <span className="ml-1.5 inline-flex items-center gap-1 rounded-full bg-amber-100 dark:bg-amber-900/50 px-2 py-px align-middle text-xs font-semibold text-amber-900 dark:text-amber-200">
      <Crown className="h-3 w-3" /> {RANK_LABELS[rank]}
    </span>
  );
}
