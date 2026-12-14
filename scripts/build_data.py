"""Build the web data for the tax-collection map (recaudacion-ec.html).

Input:
  recaudacion_percapita_canton_tipo_2024.csv  (USD per inhabitant by tax type, 221 cantons)
  data/canton_unidades.json, data/provincia_unidades.json
      (DPA 2022 ids, names and bboxes; copied from pop-change-ec/assets/data)

Output (published):
  assets/data/meta.json
  assets/data/{canton,provincia}/unidades.json
  assets/data/{canton,provincia}/recaudacion.json
  assets/descargas/{canton,provincia}_recaudacion_2024.csv

Run: uv run --no-project --with pandas python scripts/build_data.py
"""
import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "recaudacion_percapita_canton_tipo_2024.csv"
OUT = ROOT / "assets"

# (column in the CSV, id, label, short description)
IMPUESTOS = [
    ("TOTAL", "total", "Recaudación total", "Todos los impuestos administrados por el SRI"),
    ("IVA interno", "iva_interno", "IVA interno", "Impuesto al Valor Agregado de operaciones internas"),
    ("IVA importaciones", "iva_importaciones", "IVA importaciones", "IVA cobrado en aduana sobre bienes importados"),
    ("Renta sociedades", "renta_sociedades", "Renta de sociedades", "Impuesto a la renta de empresas y otras sociedades"),
    ("Renta personas", "renta_personas", "Renta de personas", "Impuesto a la renta de personas naturales (con y sin RUC)"),
    ("ISD", "isd", "Salida de divisas (ISD)", "Impuesto a la Salida de Divisas"),
    ("ICE", "ice", "Consumos especiales (ICE)", "Impuesto a los Consumos Especiales, interno e importaciones"),
    ("Vehículos", "vehiculos", "Vehículos", "Impuesto a la propiedad de vehículos motorizados y transferencia de dominio"),
    ("Contribuciones y mineras", "contribuciones", "Contribuciones y regalías mineras",
     "Contribuciones internas y externas registradas por el SRI e impuestos mineros"),
    ("Otros", "otros", "Otros", "Impuestos ambientales, activos en el exterior, intereses y multas tributarias, otros"),
]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z]", "", s.upper())


def main() -> None:
    df = pd.read_csv(SRC)
    can = json.loads((ROOT / "data/canton_unidades.json").read_text())
    prov = json.loads((ROOT / "data/provincia_unidades.json").read_text())

    # --- join the CSV (names) to DPA 2022 ids (codes) ----------------------
    prov_id = {norm(n): i for i, n in zip(prov["ids"], prov["nombres"])}
    prov_id[norm("SANTO DOMINGO DE LOS TSACHILAS")] = "23"
    can_id = {(i[:2], norm(n)): i for i, n in zip(can["ids"], can["nombres"])}
    df["prov_id"] = df["prov"].map(lambda p: prov_id.get(norm(p)))
    df["id"] = [can_id.get((p, norm(c))) for p, c in zip(df["prov_id"], df["canton"])]
    miss = df[df["id"].isna()]
    if len(miss):
        # try a containment match inside the same province (e.g. extra words in one name)
        for k, r in miss.iterrows():
            cands = [i for (p, n), i in can_id.items()
                     if p == r["prov_id"] and (n in norm(r["canton"]) or norm(r["canton"]) in n)]
            if len(cands) == 1:
                df.at[k, "id"] = cands[0]
    miss = df[df["id"].isna()]
    assert miss.empty, f"cantones sin código DPA:\n{miss[['prov', 'canton']]}"
    assert df["id"].is_unique and len(df) == len(can["ids"]), "el cruce no es 1 a 1"

    # --- totals in USD (per capita x population) ---------------------------
    cols = [c for c, *_ in IMPUESTOS]
    tot = df[["id", "prov_id"]].copy()
    tot["pob"] = df["pob"]
    for c in cols:
        tot[c] = df[c] * df["pob"]
    tot = tot.set_index("id").loc[can["ids"]].reset_index()

    ptot = tot.groupby("prov_id")[["pob"] + cols].sum().loc[prov["ids"]].reset_index()
    nat = tot[["pob"] + cols].sum()

    def write_level(nivel: str, units: dict, t: pd.DataFrame) -> None:
        d = OUT / "data" / nivel
        d.mkdir(parents=True, exist_ok=True)
        (d / "unidades.json").write_text(json.dumps(
            {"nivel": nivel, "ids": units["ids"], "nombres": units["nombres"], "bbox": units["bbox"]},
            ensure_ascii=False, separators=(",", ":")))
        (d / "recaudacion.json").write_text(json.dumps({
            "nivel": nivel, "anio": 2024,
            "impuestos": [i for _, i, *_ in IMPUESTOS],
            "poblacion": [int(round(x)) for x in t["pob"]],
            # recaudado[k][i] = USD collected for impuesto k in unit i (rounded to the dollar)
            "recaudado": [[int(round(x)) for x in t[c]] for c in cols],
        }, separators=(",", ":")))

    write_level("canton", can, tot)
    write_level("provincia", prov, ptot)

    # --- meta ----------------------------------------------------------------
    meta = {
        "titulo": "Recaudación tributaria por habitante en Ecuador, 2024",
        "anio": 2024,
        "generado": pd.Timestamp.today().strftime("%Y-%m-%d"),
        "impuestos": [{"id": i, "label": l, "desc": d} for _, i, l, d in IMPUESTOS],
        "nacional": {
            "poblacion": int(round(nat["pob"])),
            "recaudado": {i: int(round(nat[c])) for c, i, *_ in IMPUESTOS},
        },
        "fuentes": [
            "SRI, Estadísticas de recaudación 2024 (por provincia y cantón del domicilio del contribuyente)",
            "INEC, Proyecciones poblacionales cantonales 2010–2035 (revisión 2024)",
            "INEC, Clasificador Geográfico Estadístico 2022 y base cartográfica del CPV 2022",
        ],
    }
    (OUT / "data" / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))

    # --- CSV downloads -----------------------------------------------------
    dl = OUT / "descargas"
    dl.mkdir(parents=True, exist_ok=True)
    for nivel, units, t in [("canton", can, tot), ("provincia", prov, ptot)]:
        o = pd.DataFrame({"codigo": units["ids"], "nombre": units["nombres"]})
        if nivel == "canton":
            pn = dict(zip(prov["ids"], prov["nombres"]))
            o.insert(2, "provincia", [pn[i[:2]] for i in units["ids"]])
        o["poblacion_2024"] = t["pob"].round().astype(int).values
        for c, i, *_ in IMPUESTOS:
            o[f"{i}_usd"] = t[c].round(0).astype("int64").values
        for c, i, *_ in IMPUESTOS:
            o[f"{i}_usd_hab"] = (t[c] / t["pob"]).round(2).values
        o.to_csv(dl / f"{nivel}_recaudacion_2024.csv", index=False, encoding="utf-8")

    print(f"cantones: {len(tot)} · provincias: {len(ptot)}")
    print(f"población 2024: {nat['pob']:,.0f}")
    print(f"recaudación total: {nat['TOTAL'] / 1e6:,.1f} M USD · por habitante {nat['TOTAL'] / nat['pob']:,.0f}")
    print("sum of types == TOTAL:", abs(nat[cols[1:]].sum() - nat["TOTAL"]) < 1)


if __name__ == "__main__":
    main()
