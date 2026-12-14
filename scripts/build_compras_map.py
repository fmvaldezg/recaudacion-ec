"""Datos de compras públicas 2025 (SERCOP) para el mapa.

Lee compras_sercop_canton_2025.csv (generado por build_compras_sercop.py) y escribe:
  assets/data/compras_meta.json                variables, totales nacionales, fuentes
  assets/data/{canton,provincia}/compras.json   adjudicado[variable][i], alineado con unidades.json
  assets/descargas/{canton,provincia}_compras_2025.csv

Correr después de build_data.py (usa sus unidades.json):
  uv run --no-project --with pandas python scripts/build_compras_map.py
"""
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "compras_sercop_canton_2025.csv"
OUT = ROOT / "assets"

# (columna del CSV, id, etiqueta, grupo, descripción)
VARIABLES = [
    ("adjudicado_usd", "total", "Compras totales", "Total",
     "Todo lo adjudicado en procesos de contratación publicados en 2025, por cualquier entidad pública con sede en la unidad"),
    ("adjudicado_gad_usd", "gad", "Gobiernos locales", "Total",
     "Municipios (con sus empresas y bomberos), prefecturas y juntas parroquiales"),
    ("tipo_obras_usd", "obras", "Obras", "Por tipo de compra", "Procesos de obra: construcción, vías, redes, edificios"),
    ("tipo_bienes_usd", "bienes", "Bienes", "Por tipo de compra", "Compra de bienes fuera del catálogo electrónico"),
    ("tipo_servicios_usd", "servicios", "Servicios", "Por tipo de compra", "Servicios y consultorías"),
    ("tipo_catalogo_usd", "catalogo", "Catálogo electrónico", "Por tipo de compra",
     "Órdenes de compra del catálogo electrónico. Incompleto: faltan 6 meses de 2025 en la fuente"),
    ("nivel_gad_municipal_usd", "municipal", "Municipios", "Por quién compra",
     "GAD municipales y metropolitanos, sus empresas públicas, cuerpos de bomberos y mancomunidades"),
    ("nivel_gad_provincial_usd", "provincial", "Prefecturas", "Por quién compra",
     "GAD provinciales. Se ubican en la capital de la provincia aunque la obra sea en otro cantón"),
    ("nivel_gad_parroquial_usd", "parroquial", "Juntas parroquiales", "Por quién compra", "GAD parroquiales rurales"),
    ("nivel_central_otros_usd", "central", "Gobierno central y otros", "Por quién compra",
     "Ministerios, hospitales, universidades, IESS, empresas públicas nacionales (CELEC, CNEL, Petroecuador) y demás"),
    ("obras_vialidad_usd", "ob_vialidad", "Obras: vías", "Obras por área", "Vías, calles, puentes, asfaltado, lastrado, aceras"),
    ("obras_agua_saneamiento_riego_usd", "ob_agua", "Obras: agua, alcantarillado y riego", "Obras por área",
     "Agua potable, alcantarillado, drenaje pluvial, riego"),
    ("obras_edificaciones_usd", "ob_edif", "Obras: edificios", "Obras por área", "Escuelas, centros de salud, mercados, vivienda"),
    ("obras_electricidad_usd", "ob_elec", "Obras: electricidad", "Obras por área", "Redes eléctricas, alumbrado, centrales"),
    ("obras_espacio_publico_deporte_usd", "ob_espacio", "Obras: espacio público y deporte", "Obras por área",
     "Parques, plazas, canchas, regeneración urbana"),
    ("obras_otras_obras_usd", "ob_otras", "Obras: otras", "Obras por área", "Obras sin área identificable en su descripción"),
]


def main() -> None:
    df = pd.read_csv(SRC, dtype={"codigo": str}).set_index("codigo")
    cols = [c for c, *_ in VARIABLES]
    ids = [i for _, i, *_ in VARIABLES]

    can = json.loads((OUT / "data/canton/unidades.json").read_text())
    prov = json.loads((OUT / "data/provincia/unidades.json").read_text())
    assert set(df.index) == set(can["ids"]), "los cantones del CSV no calzan con unidades.json"

    tc = df.loc[can["ids"], ["poblacion_2024"] + cols]
    tp = tc.groupby(tc.index.str[:2]).sum().loc[prov["ids"]]
    for nivel, t in [("canton", tc), ("provincia", tp)]:
        (OUT / "data" / nivel / "compras.json").write_text(json.dumps({
            "nivel": nivel, "anio": 2025, "variables": ids,
            # adjudicado[k][i] = USD adjudicados de la variable k en la unidad i
            "adjudicado": [[int(round(x)) for x in t[c]] for c in cols],
        }, separators=(",", ":")))

    nat = tc[cols].sum()
    meta = {
        "anio": 2025,
        "variables": [{"id": i, "label": l, "grupo": g, "desc": d} for _, i, l, g, d in VARIABLES],
        "nacional": {i: int(round(nat[c])) for c, i, *_ in VARIABLES},
        "fuentes": [
            "SERCOP, datos abiertos de contratación pública (OCDS), vía OCP Data Registry, publicación 110 (corte 10-nov-2026)",
            "INEC, Proyecciones poblacionales cantonales (revisión 2024), población a 2024",
        ],
    }
    (OUT / "data/compras_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))

    # descargas
    dl = OUT / "descargas"
    pn = dict(zip(prov["ids"], prov["nombres"]))
    for nivel, units, t in [("canton", can, tc), ("provincia", prov, tp)]:
        o = pd.DataFrame({"codigo": units["ids"], "nombre": units["nombres"]})
        if nivel == "canton":
            o.insert(2, "provincia", [pn[i[:2]] for i in units["ids"]])
        o["poblacion_2024"] = t["poblacion_2024"].astype(int).values
        for c, i, *_ in VARIABLES:
            o[f"{i}_usd"] = t[c].round(0).astype("int64").values
        for c, i, *_ in VARIABLES:
            o[f"{i}_usd_hab"] = (t[c] / t["poblacion_2024"]).round(2).values
        o.to_csv(dl / f"{nivel}_compras_2025.csv", index=False)

    print(f"compras 2025: {nat['adjudicado_usd']/1e6:,.1f} M USD; GAD {nat['adjudicado_gad_usd']/1e6:,.1f} M; "
          f"población {int(tc.poblacion_2024.sum()):,}")


if __name__ == "__main__":
    main()
