"""Find a part at the suppliers and propose field values ("Find & fill").

Every clue the part carries is looked up: the MPN field, a Value that looks like
an MPN, and the LCSC / DigiKey / Mouser numbers.  Hits are grouped by MPN into
candidates; each candidate is cross-looked-up at the suppliers it wasn't found
at yet.  When the clues disagree (e.g. the LCSC number is one connector and the
Value another) several candidates come back and the user picks one.

For each candidate, `fields` lists proposed changes:
  {field, current, value, kind: fill|replace|clear, checked, why}
`checked` is the default selection: blanks are filled, values that belong to a
*different* candidate are replaced, everything else is left for the user."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from . import suppliers
from .suppliers.base import SupplierPart

# best source first, per kind of field
DESC_ORDER = ("digikey", "mouser", "lcsc", "easyeda")
SUPPLIER_FIELD = {"lcsc": "LCSC", "digikey": "DigiKey_PN", "mouser": "Mouser_PN"}
GENERIC_DESC = re.compile(r"generic|script generated|^\s*$", re.I)
_CJK_PAREN = re.compile(r"\s*[(（][^)）]*[　-鿿][^)）]*[)）]")
_PASSIVE_VALUE = re.compile(r"^[\d.,]+\s*[pnuµmkKMG]?\s*(F|H|Ω|R|ohm|V|A|W)?\d*\s*(%.*)?$", re.I)


def norm(mpn: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (mpn or "").upper())


def clean_manufacturer(m: str | None) -> str:
    return _CJK_PAREN.sub("", m or "").strip()


def looks_like_mpn(v: str | None) -> bool:
    v = (v or "").strip()
    return (len(v) >= 5 and any(c.isdigit() for c in v) and " " not in v
            and not _PASSIVE_VALUE.match(v))


def _easyeda(code: str) -> SupplierPart | None:
    """LCSC numbers LCSC no longer sells often still have EasyEDA CAD data naming the MPN."""
    try:
        from .lcsc_cad import api
        d = api.component(code)
    except Exception:  # noqa: BLE001
        return None
    r = d.get("result", d) if isinstance(d, dict) else {}
    cp = ((r.get("dataStr") or {}).get("head") or {}).get("c_para") or {}
    mpn = cp.get("Manufacturer Part") or cp.get("name")
    if not mpn:
        return None
    return SupplierPart(provider="easyeda", pn=code, mpn=mpn, manufacturer=clean_manufacturer(cp.get("Manufacturer")),
                        package=cp.get("package", ""), stock=0,
                        url=f"https://www.lcsc.com/product-detail/{code}.html",
                        extra={"jlc_type": (cp.get("JLCPCB Part Class") or "").replace(" Part", ""), "not_sold": True})


class _Finder:
    def __init__(self):
        self.p = suppliers.providers()
        self.notes: list[str] = []
        self.errors: dict[str, str] = {}

    def _call(self, prov: str, fn, *a):
        if prov in self.errors:
            return None
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001
            self.errors[prov] = str(e)
            return None

    def by_pn(self, prov: str, pn: str) -> SupplierPart | None:
        if prov != "lcsc" and not self.p[prov].available():
            return None
        if prov == "lcsc":                       # LCSC answers HTTP 500 for codes it dropped
            try:
                r = self.p[prov].get(pn)
            except Exception:  # noqa: BLE001
                r = None
        else:
            r = self._call(prov, self.p[prov].get, pn)
        if r is None and prov == "lcsc":
            r = _easyeda(pn)
            if r:
                self.notes.append(f"LCSC no longer sells {pn} ({r.manufacturer} {r.mpn}); "
                                  f"only its EasyEDA CAD data is left.")
            else:
                self.notes.append(f"LCSC {pn} doesn't exist - the LCSC field is probably wrong.")
        return r

    def by_mpn(self, prov: str, mpn: str) -> SupplierPart | None:
        if prov == "lcsc":
            hits = self._call(prov, self.p[prov].search, mpn, 5) or []
            return next((h for h in hits if norm(h.mpn) == norm(mpn)), None)
        if not self.p[prov].available():
            return None
        r = self._call(prov, self.p[prov].get, mpn)
        return r if r and norm(r.mpn) == norm(mpn) else None


def find(fields: dict, footprint_ref: str | None = None) -> dict:
    f = _Finder()
    seeds: list[tuple[str, str, str]] = []          # (kind, value, evidence label)
    mpn_field = (fields.get("MPN") or "").strip()
    if mpn_field:
        seeds.append(("mpn", mpn_field, "MPN field"))
    val = (fields.get("Value") or "").strip()
    if looks_like_mpn(val) and norm(val) != norm(mpn_field):
        seeds.append(("mpn", val, "Value field"))
    for prov, key in SUPPLIER_FIELD.items():
        if (fields.get(key) or "").strip():
            seeds.append((prov, fields[key].strip(), f"{key} field"))
    if not seeds:
        return {"candidates": [], "notes": ["Nothing to search with yet. Type the MPN, or an LCSC / DigiKey / "
                                            "Mouser number, into its field and click Find again."], "errors": {}}

    # 1. resolve every clue
    def resolve(seed):
        kind, v, label = seed
        if kind == "mpn":
            return [(prov, f.by_mpn(prov, v), label) for prov in ("lcsc", "digikey", "mouser")]
        return [(kind, f.by_pn(kind, v), label)]

    hits: list[tuple[str, SupplierPart, str]] = []
    with ThreadPoolExecutor(6) as ex:
        for res in ex.map(resolve, seeds):
            hits += [(prov, r, label) for prov, r, label in res if r]

    # 2. group by MPN
    groups: dict[str, dict] = {}
    for prov, r, label in hits:
        g = groups.setdefault(norm(r.mpn), {"mpn": r.mpn, "sources": {}, "evidence": []})
        g["sources"].setdefault(r.provider, r)
        if label not in g["evidence"]:
            g["evidence"].append(label)

    # 3. cross-look-up each candidate where it wasn't found yet
    jobs = [(k, prov) for k, g in groups.items() for prov in ("lcsc", "digikey", "mouser")
            if prov not in g["sources"] and not (prov == "lcsc" and "easyeda" in g["sources"])]
    with ThreadPoolExecutor(6) as ex:
        for (k, prov), r in zip(jobs, ex.map(lambda j: f.by_mpn(j[1], groups[j[0]]["mpn"]), jobs)):
            if r:
                groups[k]["sources"][prov] = r

    fp_name = (footprint_ref or "").split(":")[-1]
    for g in groups.values():
        ee = g["sources"].get("easyeda")
        if ee and fp_name and ee.package == fp_name:
            g["evidence"].append("footprint + 3D were built from it")

    cands = [_candidate(g, fields, groups) for g in groups.values()]
    cands.sort(key=lambda c: (-len(c["evidence"]), -c["stock"]))
    if len(cands) > 1:
        f.notes.insert(0, "This part's fields point to different parts. Pick the one it really is.")
    return {"candidates": cands, "notes": f.notes, "errors": f.errors}


def _first(srcs: dict, attr: str, order=DESC_ORDER) -> str:
    for p in order:
        if p in srcs and getattr(srcs[p], attr, ""):
            return getattr(srcs[p], attr)
    return ""


def _candidate(g: dict, fields: dict, groups: dict) -> dict:
    srcs: dict[str, SupplierPart] = g["sources"]
    others = {k: o for k, o in groups.items() if o is not g}
    other_pns = {(p, norm(r.pn)) for o in others.values() for p, r in o["sources"].items()}
    other_mpns = set(others)

    want: list[tuple[str, str, str]] = [            # (field, value, why)
        ("MPN", g["mpn"], ""),
        ("Manufacturer", clean_manufacturer(_first(srcs, "manufacturer")), ""),
        ("Description", _first(srcs, "description"), ""),
        ("Datasheet", _first(srcs, "datasheet"), ""),
        ("Lifecycle", _first(srcs, "lifecycle", ("digikey", "mouser", "lcsc")), ""),
        ("RoHS", _first(srcs, "rohs"), ""),
    ]
    lc = srcs.get("lcsc")
    if lc:
        from .specs import line
        want += [("LCSC", lc.pn, ""), ("JLC_Type", lc.extra.get("jlc_type", ""), ""), ("Specs", line(lc.params), "")]
    for prov in ("digikey", "mouser"):
        if prov in srcs:
            want.append((SUPPLIER_FIELD[prov], srcs[prov].pn, ""))
    val = (fields.get("Value") or "").strip()
    if not val or norm(val) in other_mpns or (norm(val) == norm(fields.get("MPN")) and norm(val) != norm(g["mpn"])):
        want.append(("Value", g["mpn"], "Value names a different part" if val else ""))

    rows, seen = [], set()
    for k, v, why in want:
        cur = (fields.get(k) or "").strip()
        if not v or k in seen or norm(v) == norm(cur):
            continue
        seen.add(k)
        if not cur:
            rows.append({"field": k, "current": cur, "value": v, "kind": "fill", "checked": True, "why": why})
            continue
        belongs_elsewhere = (k == "MPN" and norm(cur) in other_mpns) or \
            any((p, norm(cur)) in other_pns for p, fk in SUPPLIER_FIELD.items() if fk == k) or \
            (k == "LCSC" and ("easyeda", norm(cur)) in other_pns)
        checked = belongs_elsewhere or why != "" or (k == "Description" and bool(GENERIC_DESC.search(cur)))
        rows.append({"field": k, "current": cur, "value": v, "kind": "replace", "checked": checked,
                     "why": why or ("belongs to the other part" if belongs_elsewhere else
                                    "generic text" if k == "Description" and checked else "")})
    # supplier numbers that point at the other part, with no replacement here: clear them
    for p, fk in SUPPLIER_FIELD.items():
        cur = (fields.get(fk) or "").strip()
        if cur and fk not in seen and p not in srcs and \
                ((p, norm(cur)) in other_pns or (p == "lcsc" and ("easyeda", norm(cur)) in other_pns)):
            rows.append({"field": fk, "current": cur, "value": "", "kind": "clear", "checked": True,
                         "why": "belongs to the other part"})

    stock = sum((r.stock or 0) for p, r in srcs.items() if p != "easyeda")
    return {
        "mpn": g["mpn"], "manufacturer": clean_manufacturer(_first(srcs, "manufacturer")),
        "description": _first(srcs, "description"), "evidence": g["evidence"], "stock": stock,
        "sources": {p: {"pn": r.pn, "stock": r.stock, "url": r.url, "lifecycle": r.lifecycle,
                        "sold": not r.extra.get("not_sold")} for p, r in srcs.items()},
        "fields": rows,
    }
