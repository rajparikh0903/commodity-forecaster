import { useCallback } from "react";
import { useSearchParams } from "react-router";

/** The option with this id, or the first one when the address holds something unknown. */
export const known = <Id extends string>(options: readonly { id: Id }[], id: string | null): Id => {
  const found = options.find(option => option.id === id) ?? options[0];
  if (!found) throw new Error("A choice needs at least one option.");
  return found.id;
};

/** What is selected, kept in the address so that any view can be shared and Back works. A null value is removed. */
export function useAddress() {
  const [params, setParams] = useSearchParams();
  const changed = useCallback((change: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [name, value] of Object.entries(change)) if (value === null) next.delete(name); else next.set(name, value);
    return next;
  }, [params]);
  const go = (change: Record<string, string | null>) => setParams(changed(change));
  const linkTo = (change: Record<string, string | null>) => `?${changed(change)}`;
  return { params, go, linkTo };
}
