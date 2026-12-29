import { useEffect, useState } from "react";
import { getSetting, setSetting } from "../utils/backendApi";

export interface SettingsStore<T> {
  get(): T;
  change(change: Partial<T>): Promise<void>;
  load(): Promise<void>;
  /** The settings in a component, which follows their changes. */
  use(): T;
  subscribe(listener: () => void): () => void;
  /** Tell the listeners about a change of something else that they show. */
  notify(): void;
  clear(): void;
}

/**
 * Settings that are kept in memory, so that they can be used without waiting
 * for the backend. names: under which name the backend stores each of them.
 */
export function createSettings<T extends object>(names: Record<keyof T, string>, initial: T): SettingsStore<T> {
  let settings = initial;
  const listeners = new Set<() => void>();
  const keys = Object.keys(names) as (keyof T)[];

  const store: SettingsStore<T> = {
    get: () => settings,
    change: async (change) => {
      settings = { ...settings, ...change };
      store.notify();
      await Promise.all(keys.map((key) => setSetting(names[key], JSON.stringify(settings[key]))));
    },
    load: async () => {
      const stored = await Promise.all(
        keys.map(async (key) => [key, JSON.parse(await getSetting(names[key], JSON.stringify(initial[key])))]),
      );
      settings = Object.fromEntries(stored) as T;
      store.notify();
    },
    use: () => {
      const [value, setValue] = useState(settings);
      useEffect(() => {
        const update = () => setValue(settings);
        update();
        return store.subscribe(update);
      }, []);
      return value;
    },
    subscribe: (listener) => {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    notify: () => listeners.forEach((listener) => listener()),
    clear: () => listeners.clear(),
  };
  return store;
}
