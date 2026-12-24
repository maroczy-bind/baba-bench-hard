/** Page settings kept in the address bar, so any view can be shared as a link. */
export interface State<T extends Record<string, string>> {
  readonly value: Readonly<T>;
  /** `visit` adds a step to the browser's history, for a change that feels like opening another page. */
  set(patch: Partial<T>, how?: "replace" | "visit"): void;
  onChange(fn: (value: Readonly<T>) => void): void;
}

type Options = Record<string, readonly string[]>;
/** A setting with a list of options can only have one of them as its value; the others hold any text. */
type Settings<D extends Record<string, string>, O extends Options> = { [K in keyof D]: K extends keyof O ? O[K][number] : string };

/** `options` lists the valid values of a setting; anything else in the address falls back to the default. */
export function createState<D extends Record<string, string>, const O extends Options>(defaults: D & NoInfer<Settings<D, O>>, options: O): State<Settings<D, O>> {
  type T = Settings<D, O>;
  const read = (): T => {
    const params = new URLSearchParams(location.hash.slice(1));
    const known = Object.keys(defaults).flatMap((key) => {
      const v = params.get(key);
      return v !== null && (!options[key] || options[key].includes(v)) ? [[key, v]] : [];
    });
    return { ...defaults, ...Object.fromEntries(known) };
  };
  let value = read();
  const listeners = new Set<(v: Readonly<T>) => void>();
  const notify = () => listeners.forEach((fn) => fn(value));
  const address = () => {
    const changed = Object.entries<string>(value).filter(([k, v]) => v !== defaults[k]);
    return changed.length ? `#${new URLSearchParams(changed)}` : location.pathname + location.search;
  };
  // Links to a place on the page, such as #main, are not settings.
  const follow = () => {
    if (location.hash && !location.hash.includes("=")) return;
    const before = address();
    value = read();
    if (address() !== before) notify();
  };
  addEventListener("hashchange", follow);
  addEventListener("popstate", follow);
  return {
    get value() {
      return value;
    },
    set(patch, how = "replace") {
      value = { ...value, ...patch };
      if (how === "visit") history.pushState(null, "", address());
      else history.replaceState(null, "", address());
      notify();
    },
    onChange(fn) {
      listeners.add(fn);
    },
  };
}
