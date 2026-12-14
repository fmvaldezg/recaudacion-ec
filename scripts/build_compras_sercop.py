"""Compras públicas 2025 (SERCOP, OCDS) por cantón, para comparar con la recaudación.

Fuente: OCP Data Registry, publicación 110 (copia del portal de datos abiertos de SERCOP):
  https://data.open-contracting.org/en/publication/110
  descargar {2024,2025,2026}.csv.tar.gz y descomprimir en RAW/{año}/

Uso:
  uv run --no-project --with pandas python -I scripts/build_compras_sercop.py RAW_DIR

Unidad de análisis: proceso de contratación (ocid) publicado en 2025 (archivo 2025 del registro).
Monto: suma de las adjudicaciones del proceso (awards.value). Los montos de contrato (contracts.value)
traen errores de digitación enormes (p. ej. 31.986 M USD en un hospital), por eso no se usan.
Ubicación: dirección de la entidad compradora (parties con rol buyer), no el lugar de la obra.
"""
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = Path(sys.argv[1])
OUT = ROOT / "compras_sercop_canton_2025.csv"
OUT_PROV = ROOT / "compras_sercop_provincia_2025.csv"


def norm(s) -> str:
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z]", "", s.upper())


def up(s) -> str:
    return unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().upper()


def ruc(x) -> str | None:
    m = re.search(r"EC-RUC-(\d{13})", str(x))
    return m.group(1) if m else None


# --- 1. procesos 2025 --------------------------------------------------------
m = pd.read_csv(RAW / "2025/main.csv", dtype=str, usecols=[
    "ocid", "date", "buyer_id", "buyer_name", "tender_procurementMethodDetails",
    "tender_mainProcurementCategory", "tender_title", "tender_description"])
aw = pd.read_csv(RAW / "2025/awards.csv", usecols=["main_ocid", "value_amount"])
m = m.merge(aw.groupby("main_ocid").value_amount.sum().rename("adj"),
            left_on="ocid", right_index=True, how="left")
m["adj"] = m["adj"].fillna(0.0)

ti = pd.read_csv(RAW / "2025/tender_items.csv", dtype=str,
                 usecols=["main_ocid", "classification_description", "unit_value_amount", "quantity"])
ti["v"] = pd.to_numeric(ti.unit_value_amount, errors="coerce") * pd.to_numeric(ti.quantity, errors="coerce")
ti = ti.sort_values("v", ascending=False).drop_duplicates("main_ocid")
m = m.merge(ti.set_index("main_ocid").classification_description.rename("cpc_desc"),
            left_on="ocid", right_index=True, how="left")

catalogo = m.tender_procurementMethodDetails.str.startswith("Catálogo", na=False)
m["tipo"] = m.tender_mainProcurementCategory.map(
    {"works": "obras", "goods": "bienes", "services": "servicios"}).fillna("otros")
m.loc[catalogo, "tipo"] = "catalogo"

# --- 2. ubicación de la entidad compradora -----------------------------------
frames = []
for y in ("2025", "2024", "2026"):  # 2025 primero: manda la dirección del propio año
    p = pd.read_csv(RAW / f"{y}/parties.csv", dtype=str,
                    usecols=["roles", "address_region", "address_locality", "main_ocid", "identifier_id"])
    p = p[p.roles.str.contains("buyer", na=False)]
    frames.append(p)
p = pd.concat(frames)
direct = p[p.main_ocid.isin(m.ocid)].drop_duplicates("main_ocid").set_index("main_ocid")
m["region"] = m.ocid.map(direct.address_region)
m["locality"] = m.ocid.map(direct.address_locality)
# sin dirección en el proceso: usar la dirección más frecuente del mismo RUC en 2024-2026
p["ruc"] = p.identifier_id.map(ruc)
known = (p.dropna(subset=["ruc", "address_region", "address_locality"])
         .groupby(["ruc", "address_region", "address_locality"]).size().reset_index(name="n")
         .sort_values("n", ascending=False).drop_duplicates("ruc").set_index("ruc"))
miss = m.region.isna()
r = m.loc[miss, "buyer_id"].map(ruc)
m.loc[miss, "region"] = r.map(known.address_region)
m.loc[miss, "locality"] = r.map(known.address_locality)

can = pd.read_json(ROOT / "data/canton_unidades.json", typ="series")
prov = pd.read_json(ROOT / "data/provincia_unidades.json", typ="series")
cnames = {i: norm(n) for i, n in zip(can["ids"], can["nombres"])}
prov_id = {norm(n): i for i, n in zip(prov["ids"], prov["nombres"])}
prov_id[norm("SANTO DOMINGO DE LOS TSACHILAS")] = "23"
EXPL = {"QUITO": "1701", "DISTRITOMETROPOLITANODEQUITO": "1701"}  # 'QUITO' también calza con Puerto Quito


def match_loc(region, locality):
    if pd.isna(locality):
        return None
    loc = norm(locality)
    if loc in EXPL:
        return EXPL[loc]
    pid = prov_id.get(norm(region))
    exact = [i for i, n in cnames.items() if n == loc]
    same = [i for i in exact if i[:2] == pid]
    if len(same) == 1:
        return same[0]
    if len(exact) == 1:  # p. ej. Salinas/La Libertad registradas aún como Guayas
        return exact[0]
    cont = [i for i, n in cnames.items() if i[:2] == pid and (n in loc or loc in n)]
    return cont[0] if len(cont) == 1 else None


locs = m[["region", "locality"]].drop_duplicates()
locs["cid"] = [match_loc(a, b) for a, b in zip(locs.region, locs.locality)]
m = m.merge(locs, on=["region", "locality"], how="left")

# último recurso: el nombre de la entidad contiene el nombre de un cantón (el más largo gana)
bn_norm = m.buyer_name.map(norm)
by_len = sorted(cnames.items(), key=lambda kv: -len(kv[1]))
for k in m.index[m.cid.isna()]:
    b = bn_norm[k]
    hit = next((i for i, n in by_len if len(n) >= 5 and n in b), None)
    if hit is None and "TSACHILAS" in b:
        hit = "2301"
    m.at[k, "cid"] = hit

# --- 3. nivel de gobierno de la entidad compradora ---------------------------
bn = m.buyer_name.map(up)
no_gad = bn.str.contains(r"HOSPITAL|DIRECCION DISTRITAL|DIRECCION PROVINCIAL|JEFATURA|COORDINACION ZONAL")
gad_word = bn.str.contains(r"GOBIERNO|\bGAD|CONSEJO PROVINCIAL|PREFECTURA|PATRONATO|JUNTA")
m["nivel"] = np.select(
    [bn.str.contains("PARROQUI") & gad_word & ~no_gad,
     bn.str.contains("PROVINCIA") & gad_word & ~no_gad,
     (bn.str.contains(r"MUNICIPAL|MUNICIPIO|METROPOLITAN|\bGADM|CANTONAL|BOMBEROS|MANCOMUN|ALCALDIA")
      | (bn.str.contains(r"\bCANTON\b") & gad_word)
      | bn.str.contains(r"GOBIERNO AUTONOMO DESCENTRALIZADO|^GAD\b"))
     & ~no_gad & ~bn.str.contains("GALAPAGOS")],
    ["gad_parroquial", "gad_provincial", "gad_municipal"], "central_otros")

# --- 4. área de las obras (palabras clave del título y del CPC) ---------------
txt = (m.tender_title.fillna("") + " " + m.tender_description.fillna("") + " " + m.cpc_desc.fillna("")).map(up)
REGLAS = [  # primera que calza gana
    ("vialidad", r"\bVIA|VIAL|CALLE|ASFALT|CARRETER|ADOQUIN|PUENTE|PAVIMENT|LASTR|CAMINO|BACHE|ACERA|BORDILLO|CARPETA"),
    ("agua_saneamiento_riego", r"AGUA|ALCANTARILL|SANEAMIENTO|POTABLE|RIEGO|PLUVIAL|SANITARI|DRENAJE|RESIDUALES|ACUEDUCTO|TUBERIA"),
    ("electricidad", r"ELECTRI|ALUMBRADO|SUBESTACION|TRANSMISION|ENERG"),
    ("espacio_publico_deporte", r"PARQUE|PLAZA|CANCHA|DEPORTIV|RECREA|REGENERACION|MALECON|ESTADIO|COLISEO"),
    ("edificaciones", r"EDIFIC|ESCUELA|EDUCATIV|HOSPITAL|SALUD|MERCADO|VIVIENDA|CUBIERTA|AULA|BLOQUE"),
]
area = pd.Series("otras_obras", index=m.index)
for name, rx in reversed(REGLAS):
    area[txt.str.contains(rx)] = name
# sin pista en el texto: el giro de la entidad (MTOP = vías, eléctricas, empresas de agua, universidades...)
POR_ENTIDAD = [
    ("vialidad", r"MTOP|OBRAS PUBLICAS|VIALIDAD|MOVILIDAD"),
    ("electricidad", r"ELECTRIC|CELEC|CNEL"),
    ("agua_saneamiento_riego", r"AGUA POTABLE|SANEAMIENTO|ALCANTARILLADO|EPMAPS|ETAPA|RIEGO"),
    ("edificaciones", r"UNIVERSIDAD|ESCUELA POLITECNICA|HOSPITAL|IESS|SEGURIDAD SOCIAL|VIVIENDA|EDUCACION|BOMBEROS"),
]
sin = area == "otras_obras"
for name, rx in reversed(POR_ENTIDAD):
    area[sin & bn.str.contains(rx)] = name
m["area"] = np.where(m.tipo == "obras", area, None)

# --- 5. agregación y cruce con la recaudación 2024 ---------------------------
rec = pd.read_csv(ROOT / "assets/descargas/canton_recaudacion_2024.csv", dtype={"codigo": str})
g = m[m.cid.notna()]
tipo = g.pivot_table(index="cid", columns="tipo", values="adj", aggfunc="sum")
niv = g.pivot_table(index="cid", columns="nivel", values="adj", aggfunc="sum")
are = g[g.tipo == "obras"].pivot_table(index="cid", columns="area", values="adj", aggfunc="sum")
c = (rec[["codigo", "nombre", "provincia", "poblacion_2024", "total_usd", "total_usd_hab"]]
     .rename(columns={"total_usd": "recaudacion_2024_usd", "total_usd_hab": "recaudacion_2024_usd_hab"})
     .set_index("codigo")
     .join(tipo.drop(columns="otros", errors="ignore").add_prefix("tipo_").add_suffix("_usd"))
     .join(niv.add_prefix("nivel_").add_suffix("_usd"))
     .join(are.add_prefix("obras_").add_suffix("_usd"))
     .fillna(0).round(0))
c["adjudicado_usd"] = c.filter(like="tipo_").sum(axis=1)
c["adjudicado_gad_usd"] = c.filter(regex=r"^nivel_gad").sum(axis=1)
pop = c.poblacion_2024
for col in ["adjudicado_usd", "adjudicado_gad_usd", "tipo_obras_usd"]:
    c[col.replace("_usd", "_usd_hab")] = (c[col] / pop).round(2)
c["gad_por_cada_100_recaudados"] = (100 * c.adjudicado_gad_usd / c.recaudacion_2024_usd).round(1)
c.index.name = "codigo"
c.to_csv(OUT)

pv = c.assign(prov=c.index.str[:2]).groupby(["prov", "provincia"]).sum(numeric_only=True)
for col in ["adjudicado_usd", "adjudicado_gad_usd", "tipo_obras_usd", "recaudacion_2024_usd"]:
    pv[col.replace("_usd", "_usd_hab")] = (pv[col] / pv.poblacion_2024).round(2)
pv["gad_por_cada_100_recaudados"] = (100 * pv.adjudicado_gad_usd / pv.recaudacion_2024_usd).round(1)
pv.drop(columns=["gad_por_cada_100_recaudados"]).join(pv[["gad_por_cada_100_recaudados"]], rsuffix="_").to_csv(OUT_PROV)

# --- 6. resumen en consola ----------------------------------------------------
M = 1e6
print(f"procesos 2025: {len(m):,}  adjudicado: {m.adj.sum()/M:,.1f} M USD")
print(f"sin cantón: {m.cid.isna().sum():,} procesos, {m.loc[m.cid.isna(),'adj'].sum()/M:,.1f} M USD")
print((m.pivot_table(index="nivel", columns="tipo", values="adj", aggfunc="sum", margins=True) / M).round(1))
print((m[m.tipo == "obras"].pivot_table(index="area", columns="nivel", values="adj", aggfunc="sum",
                                        margins=True) / M).round(1))
m.drop(columns=["tender_procurementMethodDetails"]).to_csv(RAW / "procesos_2025_clasificados.csv.gz", index=False)
