"""The KiLO library: parts = atomic symbols named by IPN, plus footprints/3D models."""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field, asdict
from pathlib import Path

from . import config, courtyard
from .kicad.footprints import Footprint, FootprintInfo, footprint_info, list_pretty
from .kicad.sexpr import Doc
from .kicad.symbols import SymbolInfo, SymbolLib

IPN_RE = re.compile(r"^([A-Z]+)-(\d+)$")


@dataclass
class Part:
    ipn: str
    lib: str
    category: str | None
    fields: dict[str, str]
    pins: list[dict]
    units: int
    footprint_ref: str
    footprint: dict | None = None  # summary of resolved KiLO footprint
    models: list[dict] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    ignored: list[dict] = field(default_factory=list)  # checks this part waives (health.IGNORE_FIELD)
    score: int = 100
    in_bom: bool = True

    def to_dict(self, full: bool = False) -> dict:
        d = asdict(self)
        if not full:
            d.pop("pins")
        return d


class Library:
    """Indexes library files. Re-scans lazily when files change (mtime)."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root or config.LIB_DIR)
        self.symbols_dir = self.root / "symbols"
        self.fp_dir = self.root / "footprints"
        self.models_dir = self.root / "3dmodels" / f"{config.LIB_NAME}.3dshapes"
        self._lock = threading.RLock()
        self._sig: tuple | None = None
        self._parts: dict[str, Part] = {}
        self._generic: list[dict] = []
        self._footprints: dict[str, FootprintInfo] = {}
        self._fp_paths: dict[str, Path] = {}

    # ---------------------------------------------------------------- scan
    def _signature(self) -> tuple:
        files = list(self.symbols_dir.glob("*.kicad_sym")) + list(self.fp_dir.glob("*.pretty/*.kicad_mod")) \
            + list(self.models_dir.glob("*"))
        return tuple(sorted((str(f), f.stat().st_mtime_ns) for f in files))

    def refresh(self, force: bool = False) -> None:
        with self._lock:
            sig = self._signature()
            if not force and sig == self._sig:
                return
            self._scan()
            self._sig = sig

    def _scan(self) -> None:
        from .health import evaluate

        fps: dict[str, FootprintInfo] = {}
        fp_paths: dict[str, Path] = {}
        for pretty in sorted(self.fp_dir.glob("*.pretty")):
            for f in list_pretty(pretty):
                try:
                    root = Doc.load(f).top
                    info = footprint_info(root)
                    info.courtyard_ok = courtyard.encloses(root)
                except Exception:  # noqa: BLE001
                    continue
                key = f"{pretty.stem}:{f.stem}"
                fps[key] = info
                fp_paths[key] = f
        parts: dict[str, Part] = {}
        generic: list[dict] = []
        cats = {c["prefix"]: c for c in config.categories()}
        generic_libs = config.generic_libs()
        for symf in sorted(self.symbols_dir.glob("*.kicad_sym")):
            lib = SymbolLib(symf)
            for info in lib.infos():
                if symf.stem in generic_libs or info.is_power:
                    generic.append({"name": info.name, "lib": symf.stem,
                                    "description": info.properties.get("Description", "")})
                    continue
                parts[info.name] = self._make_part(info, symf.stem, cats, fps)
        self._footprints = fps
        self._fp_paths = fp_paths
        self._generic = generic
        for p in parts.values():
            evaluate(p, self)
        try:
            from .merge import duplicates
            for g in duplicates(parts.values()):
                for ipn in g["ipns"]:
                    others = ", ".join(i for i in g["ipns"] if i != ipn)
                    strong = g["strength"] == "strong"
                    parts[ipn].issues.append({
                        "code": "duplicate", "severity": "error" if strong else "warn", "area": "data",
                        "message": f"{'Duplicate of' if strong else 'Possible duplicate of'} {others} ({'; '.join(g['reasons'])})",
                        "hint": "Same orderable part under two IPNs. Resolve the merge to keep one IPN with the best "
                                "symbol, footprint and data from both, or mark them as different parts.",
                        "action": "merge", "group": g["ipns"]})
                    parts[ipn].score = max(0, parts[ipn].score - (25 if strong else 8))
        except Exception:  # noqa: BLE001 - never let detection break the scan
            pass
        self._parts = parts

    def _make_part(self, info: SymbolInfo, lib: str, cats: dict, fps: dict) -> Part:
        m = IPN_RE.match(info.name)
        prefix = m.group(1) if m else None
        fp_ref = info.properties.get("Footprint", "")
        fpi = fps.get(fp_ref)
        models = []
        if fpi:
            for mo in fpi.models:
                resolved = config.expand_vars(mo.path)
                models.append({"path": mo.path, "exists": Path(resolved).exists(),
                               "file": Path(resolved).name, "in_kpl": mo.path.startswith("${" + config.ENV_VAR + "}"),
                               "offset": mo.offset, "rotate": mo.rotate, "scale": mo.scale})
        return Part(
            ipn=info.name, lib=lib,
            category=prefix if prefix in cats else None,
            fields=dict(info.properties),
            pins=[asdict(p) for p in info.pins],
            units=info.units,
            footprint_ref=fp_ref,
            footprint=({"ref": fp_ref, "pads": len(fpi.pads), "pad_numbers": sorted(fpi.pad_numbers, key=_natkey),
                        "courtyard": fpi.has_courtyard, "courtyard_ok": fpi.courtyard_ok, "fab": fpi.has_fab, "silk": fpi.has_silk,
                        "attr": fpi.attr, "descr": fpi.descr} if fpi else None),
            models=models,
            in_bom=info.in_bom,
        )

    # ---------------------------------------------------------------- queries
    def parts(self) -> list[Part]:
        self.refresh()
        return list(self._parts.values())

    def part(self, ipn: str) -> Part | None:
        self.refresh()
        return self._parts.get(ipn)

    def footprints(self) -> dict[str, FootprintInfo]:
        self.refresh()
        return self._footprints

    def footprint_path(self, ref: str) -> Path | None:
        self.refresh()
        return self._fp_paths.get(ref)

    def generic_symbols(self) -> list[dict]:
        self.refresh()
        return self._generic

    def where_footprint_used(self, ref: str) -> list[str]:
        return [p.ipn for p in self.parts() if p.footprint_ref == ref]

    def find_by(self, key: str, value: str) -> list[Part]:
        v = value.strip().lower()
        return [p for p in self.parts() if p.fields.get(key, "").strip().lower() == v and v]

    # ---------------------------------------------------------------- mutations
    def next_ipn(self, prefix: str, reserved: set[str] | None = None) -> str:
        digits = config.load_config()["library"].get("ipn_digits", 5)
        from .merge import retired
        used = [int(m.group(2)) for ipn in list(self._parts) + list(reserved or []) + list(retired())
                if (m := IPN_RE.match(ipn)) and m.group(1) == prefix]
        self.refresh()
        used += [int(m.group(2)) for ipn in self._parts if (m := IPN_RE.match(ipn)) and m.group(1) == prefix]
        return f"{prefix}-{(max(used) + 1 if used else 1):0{digits}d}"

    def symbol_lib_path(self, lib: str) -> Path:
        return self.symbols_dir / f"{lib}.kicad_sym"

    def lib_for_category(self, prefix: str) -> str:
        c = config.category_by_prefix(prefix)
        if not c:
            raise ValueError(f"unknown category {prefix}")
        return c["lib"]

    def create_part(self, prefix: str, symbol_text: str, symbol_name: str, fields: dict[str, str],
                    ipn: str | None = None) -> str:
        """Add an atomic part. symbol_text is a full (symbol ...) node named symbol_name."""
        from .kicad.symbols import rename_symbol_text
        with self._lock:
            self.refresh()
            ipn = ipn or self.next_ipn(prefix)
            if ipn in self._parts:
                raise ValueError(f"{ipn} already exists")
            lib = SymbolLib(self.symbol_lib_path(self.lib_for_category(prefix)))
            lib.add_symbol_text(rename_symbol_text(symbol_text, symbol_name, ipn))
            cat = config.category_by_prefix(prefix)
            ordered = {"Reference": cat["ref"]} | self._ordered_fields(ipn, fields)
            lib.set_properties(ipn, ordered)
            # Value shown on schematic: keep provided value (e.g. 10k) else MPN
            lib.save()
            self.refresh(force=True)
            return ipn

    def _ordered_fields(self, ipn: str, fields: dict[str, str]) -> dict[str, str]:
        """Standard KiLO field set for a new part: every schema field present (empty slot if
        unknown, so DigiKey_PN / Mouser_PN / LCSC always exist), aliases folded, noise dropped."""
        from .tidy import plan_symbol
        props, _ = plan_symbol({k: (v if v is not None else "") for k, v in fields.items()} | {"IPN": ipn})
        props.pop("Reference", None)
        return props

    def update_fields(self, ipn: str, fields: dict[str, str | None]) -> None:
        with self._lock:
            p = self.part(ipn)
            if not p:
                raise KeyError(ipn)
            lib = SymbolLib(self.symbol_lib_path(p.lib))
            fields = {k: v for k, v in fields.items() if k not in ("IPN",)}
            lib.set_properties(ipn, fields)
            lib.save()
            self.refresh(force=True)

    def delete_part(self, ipn: str) -> None:
        with self._lock:
            p = self.part(ipn)
            if not p:
                raise KeyError(ipn)
            lib = SymbolLib(self.symbol_lib_path(p.lib))
            lib.remove_symbol(ipn)
            lib.save()
            self.refresh(force=True)

    def replace_symbol(self, ipn: str, symbol_text: str, symbol_name: str, keep_fields: bool = True) -> None:
        from .kicad.symbols import rename_symbol_text
        with self._lock:
            p = self.part(ipn)
            if not p:
                raise KeyError(ipn)
            lib = SymbolLib(self.symbol_lib_path(p.lib))
            lib.replace_symbol_text(ipn, rename_symbol_text(symbol_text, symbol_name, ipn))
            if keep_fields:
                lib.set_properties(ipn, {k: v for k, v in p.fields.items()})
            lib.save()
            self.refresh(force=True)

    def add_footprint(self, lib: str, name: str, text: str, overwrite: bool = False) -> str:
        d = self.fp_dir / f"{lib}.pretty"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{name}.kicad_mod"
        if path.exists() and not overwrite:
            return f"{lib}:{name}"
        text, _, _ = courtyard.fix(text)  # nothing enters the library without a proper courtyard
        path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8", newline="")
        self.refresh(force=True)
        return f"{lib}:{name}"

    def fix_courtyard(self, ref: str) -> str | None:
        """Add or regenerate the courtyard of a library footprint. Returns 'added', 'replaced' or None."""
        with self._lock:
            path = self.footprint_path(ref)
            if not path:
                raise KeyError(ref)
            text = path.read_text(encoding="utf-8", newline="")
            out, what, _ = courtyard.fix(text)
            if what:
                path.write_text(out, encoding="utf-8", newline="")
                self.refresh(force=True)
            return what

    def add_model(self, filename: str, data: bytes, overwrite: bool = False) -> str:
        self.models_dir.mkdir(parents=True, exist_ok=True)
        p = self.models_dir / filename
        if overwrite or not p.exists():
            p.write_bytes(data)
        return config.MODEL_PREFIX + filename

    def symbol_libs(self) -> list[str]:
        return sorted(p.stem for p in self.symbols_dir.glob("*.kicad_sym"))

    def footprint_libs(self) -> list[str]:
        return sorted(p.stem for p in self.fp_dir.glob("*.pretty"))


def _natkey(s: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


_LIB: Library | None = None


def get_library() -> Library:
    global _LIB
    if _LIB is None:
        _LIB = Library()
    return _LIB
