export type Severity = "error" | "warn" | "info";
export type Issue = { code: string; severity: Severity; area: string; message: string; hint?: string; action?: string; group?: string[]; mpn?: string; manufacturer?: string; supplier?: string; suggest?: string };

export type Model = { path: string; exists: boolean; file: string; in_kpl: boolean; offset: number[]; rotate: number[]; scale: number[] };

export type Part = {
  ipn: string;
  lib: string;
  category: string | null;
  fields: Record<string, string>;
  units: number;
  footprint_ref: string;
  footprint: null | { ref: string; pads: number; pad_numbers: string[]; courtyard: boolean; courtyard_ok?: boolean | null; fab: boolean; silk: boolean; attr: string[]; descr: string };
  models: Model[];
  issues: Issue[];
  /** checks this part waives (e.g. no_3d on a mounting hole): no penalty, no badge */
  ignored?: Issue[];
  score: number;
  in_bom: boolean;
  missing: Record<string, Severity>;
  has_3d?: boolean;
  pins?: { number: string; name: string; etype: string; unit: number; hidden: boolean }[];
  footprint_used_by?: string[];
  where_used?: { project: string; refs: string[] }[];
};

export type Category = { prefix: string; name: string; lib: string; ref: string; count: number };

export type Summary = {
  library: { name: string; version: string };
  lib_dir: string;
  health: {
    parts: number; score: number; clean: number; with_errors: number;
    issue_counts: Record<string, number>;
    missing: Record<string, number>;
  };
  categories: Category[];
  symbol_libs: string[];
  footprint_libs: string[];
  footprints: number;
  models: number;
  generic_symbols: number;
  suppliers: Record<string, boolean>;
  kicad_cli: boolean;
  kicad_version: string;
};

export type SupplierPart = {
  provider: string; pn: string; mpn: string; manufacturer: string; description: string; datasheet: string;
  image: string; url: string; stock: number | null; price_breaks: { qty: number; price: number; currency: string }[];
  lifecycle: string; package: string; category: string; params: Record<string, string>; rohs: string;
  moq: number | null; extra: Record<string, any>;
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = j.detail ?? JSON.stringify(j);
    } catch {
      /* ignore */
    }
    throw new ApiError(r.status, msg);
  }
  const ct = r.headers.get("content-type") || "";
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>;
}

export const api = {
  get: <T,>(u: string) => req<T>("GET", u),
  post: <T,>(u: string, b: unknown = {}) => req<T>("POST", u, b),
  put: <T,>(u: string, b: unknown) => req<T>("PUT", u, b),
  del: <T,>(u: string) => req<T>("DELETE", u),
};

export const enc = encodeURIComponent;

export const urls = {
  symbolSvg: (ipn: string, unit = 1) => `/api/render/symbol/${enc(ipn)}.svg?unit=${unit}`,
  footprintSvg: (ref: string) => `/api/render/footprint.svg?ref=${enc(ref)}`,
  footprint3d: (ref: string, side = "iso", v = "") => `/api/render/footprint3d.png?ref=${enc(ref)}&side=${side}&v=${enc(v)}`,
  model: (name: string) => `/api/models/${enc(name)}`,
  stockFootprintSvg: (lib: string, name: string) => `/api/stock/footprint.svg?lib=${enc(lib)}&name=${enc(name)}`,
  stockSymbolSvg: (lib: string, name: string) => `/api/stock/symbol.svg?lib=${enc(lib)}&name=${enc(name)}`,
  lcsc3d: (code: string, side = "iso") => `/api/lcsc/${enc(code)}/preview3d.png?side=${side}`,
};
