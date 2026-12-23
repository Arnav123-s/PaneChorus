import { useCallback, useState } from 'react';

const NAME = 'panechorus.kept.';

export const keep = (key: string, value: string) => (value ? sessionStorage.setItem(NAME + key, value) : sessionStorage.removeItem(NAME + key));

/** Text that is still there when the user comes back from another page. It goes with the window. */
export function useKept(key: string, first = ''): [string, (value: string) => void] {
  const [value, setValue] = useState(() => sessionStorage.getItem(NAME + key) ?? first);
  const set = useCallback((next: string) => {
    keep(key, next);
    setValue(next);
  }, [key]);
  return [value, set];
}
