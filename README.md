# Recaudación tributaria y compras públicas en Ecuador

Mapa interactivo (`recaudacion-ec.html`) por provincia y cantón con tres temas: recaudación del SRI en 2024 por tipo de impuesto, compras públicas adjudicadas en 2025 (SERCOP) por tipo, nivel de gobierno y área de obra, y compras por cada $100 recaudados. Sigue el estilo y la configuración de [pop-change-ec](https://github.com/fmvaldezg/pop-change-ec): MapLibre GL 4.7.1 + PMTiles 3.2.1, mapa base OpenFreeMap Positron, datos JSON columnares unidos a las teselas por `feature-state`, sin paso de compilación.

## Estructura

```
recaudacion-ec.html                          mapa
index.html                                   redirige a recaudacion-ec.html
recaudacion_percapita_canton_tipo_2024.csv   tabla de entrada (USD por habitante, 221 cantones)
scripts/build_data.py                        genera assets/data y assets/descargas a partir de la tabla
scripts/build_compras_sercop.py              compras SERCOP 2025 por cantón (desde los datos OCDS crudos)
scripts/build_compras_map.py                 genera los JSON y CSV de compras para el mapa
compras_sercop_{canton,provincia}_2025.csv   compras 2025 por unidad, junto a la recaudación
data/                                        nombres, códigos y bbox DPA 2022 (copiados de pop-change-ec)
assets/tiles/{canton,provincia}.pmtiles      límites CPV 2022 (copiados de pop-change-ec)
assets/data/meta.json                        etiquetas de impuestos y totales nacionales
assets/data/{nivel}/unidades.json            ids, nombres, bbox
assets/data/{nivel}/recaudacion.json         poblacion[i], recaudado[impuesto][i] en USD
assets/data/compras_meta.json                variables de compras y totales nacionales
assets/data/{nivel}/compras.json             adjudicado[variable][i] en USD
assets/descargas/*.csv                       descargas
```

## Uso

Regenerar los datos después de cambiar la tabla:

    uv run --no-project --with pandas python scripts/build_data.py
    uv run --no-project --with pandas python scripts/build_compras_map.py   # después de build_data.py

Ver el mapa en local. PMTiles necesita peticiones HTTP Range, así que `python -m http.server` no sirve:

    npx http-server -p 8791 -s .
    # abrir http://localhost:8791/recaudacion-ec.html

## Medidas

- **USD por habitante**: recaudación / población proyectada 2024 (INEC, rev. 2024).
- **Recaudación (USD)**: monto total.
- **% de la recaudación**: peso del impuesto dentro de la recaudación total de la unidad.
- **% del total nacional**: parte de la recaudación nacional de ese impuesto.

Colores: hasta 6 clases por cuantiles. La recaudación usa la rampa azul de pop-change-ec y las compras una rampa naranja; los ceros se muestran aparte en gris. «Compras ÷ recaudación» usa una escala divergente con cortes fijos, simétricos alrededor de $100 (10, 33, 90, 110, 300 y 1.000): azul si la unidad recauda más de lo que contrata, naranja si contrata más.

## Compras públicas 2025 (SERCOP) por cantón

`compras_sercop_canton_2025.csv` y `compras_sercop_provincia_2025.csv`: monto adjudicado en los procesos de contratación publicados en 2025, por cantón de la entidad compradora, con la recaudación 2024 al lado. Se generan con `scripts/build_compras_sercop.py` a partir de la copia OCDS de SERCOP en el [OCP Data Registry](https://data.open-contracting.org/en/publication/110). Se usa esa copia porque el portal de SERCOP no responde fuera de Latinoamérica.

    # descargar 2024, 2025 y 2026 .csv.tar.gz de la publicación 110 y descomprimir en RAW/
    uv run --no-project --with pandas python -I scripts/build_compras_sercop.py RAW

Límites:
- Es monto adjudicado, no presupuesto ejecutado.
- La ubicación es la sede de la entidad compradora, no el lugar de la obra. Las prefecturas quedan en la capital provincial.
- Faltan 6 meses de órdenes de catálogo electrónico de 2025: enero, abril, mayo, julio, octubre y diciembre.
- No se usan los montos de contrato porque tienen errores de digitación de miles de millones.
