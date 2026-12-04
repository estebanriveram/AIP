# Diferencias al importar archivos con la biblioteca de valor encendida

Fecha: 2026-12-03. Generado con `compare_import` sobre la versión 1 del marco.

**El ejemplo es inventado** para mostrar el efecto: un proyecto por negocio y columna, CAPEX 5.000 MM COP,
1.000 unidades físicas por año (o 1.000.000.000 COP/año en `delta_opex`). Las cifras no son de ningún
proyecto real. El asistente no cambia: usa los mismos precios con la biblioteca apagada o encendida.

| Negocio | Columna | VNT hoy (MM COP) | VNT con biblioteca (MM COP) | Diferencia (MM COP) | Qué pasa |
|---|---|---|---|---|---|
| TyD | `delta_ens` | -1,991 | -1,991 | 0 | Igual |
| TyD | `delta_saidi` | -4,944 | -4,944 | 0 | Igual |
| TyD | `delta_agua` | -4,972 | -5,000 | -28 | delta_agua: el negocio TyD no tiene la medida VD-1-C; el valor no se importa. |
| TyD | `delta_opex` | 3,981 | 3,981 | 0 | Igual |
| TyD | `delta_conex` | 41,704 | 41,704 | 0 | Igual |
| Generacion | `delta_ens` | -2,327 | -5,000 | -2,673 | delta_ens: el negocio Generacion no tiene la medida VD-1-A; el valor no se importa. |
| Generacion | `delta_saidi` | -4,951 | -5,000 | -49 | delta_saidi: el negocio Generacion no tiene la medida VD-1-B; el valor no se importa. |
| Generacion | `delta_agua` | -4,975 | -5,000 | -25 | delta_agua: el negocio Generacion no tiene la medida VD-1-C; el valor no se importa. |
| Generacion | `delta_opex` | 2,978 | 2,978 | 0 | Igual |
| Generacion | `delta_conex` | -5,000 | -5,000 | 0 | delta_conex: el negocio Generacion no tiene la medida asociada; el valor no se importa. |
| AyA | `delta_ens` | -1,694 | -5,000 | -3,306 | delta_ens: el negocio AyA no tiene la medida VD-1-A; el valor no se importa. |
| AyA | `delta_saidi` | -4,939 | -5,000 | -61 | delta_saidi: el negocio AyA no tiene la medida VD-1-B; el valor no se importa. |
| AyA | `delta_agua` | -4,969 | -4,969 | 0 | Igual |
| AyA | `delta_opex` | 4,869 | 4,869 | 0 | Igual |
| AyA | `delta_conex` | 62,110 | 62,110 | 0 | Igual |
| Gas | `delta_ens` | -2,113 | -5,000 | -2,887 | delta_ens: el negocio Gas no tiene la medida VD-1-A; el valor no se importa. |
| Gas | `delta_saidi` | -4,947 | -5,000 | -53 | delta_saidi: el negocio Gas no tiene la medida VD-1-B; el valor no se importa. |
| Gas | `delta_agua` | -4,973 | -5,000 | -27 | delta_agua: el negocio Gas no tiene la medida VD-1-C; el valor no se importa. |
| Gas | `delta_opex` | 3,619 | 3,619 | 0 | Igual |
| Gas | `delta_conex` | 30,337 | 25,166 | -5,171 | Cambia el precio |
| Todos | `delta_ens` | -3,129 | -5,000 | -1,871 | delta_ens: el negocio Todos no tiene la medida VD-1-A; el valor no se importa. |
| Todos | `delta_saidi` | -4,965 | -5,000 | -35 | delta_saidi: el negocio Todos no tiene la medida VD-1-B; el valor no se importa. |
| Todos | `delta_agua` | -4,983 | -5,000 | -17 | delta_agua: el negocio Todos no tiene la medida VD-1-C; el valor no se importa. |
| Todos | `delta_opex` | 586 | 586 | 0 | Igual |
| Todos | `delta_conex` | -5,000 | -5,000 | 0 | delta_conex: el negocio Todos no tiene la medida asociada; el valor no se importa. |

## Los 12 códigos cuyo precio difiere entre las dos listas

La versión 1 conserva la lista del asistente.

| Negocio | Código | Lista que usa hoy la importación | Lista del asistente (versión 1) |
|---|---|---|---|
| TyD | VD-2-A | OPEX evitado (reducción costos O&M): 1 por COP/año | OPEX evitado (ahorro en O&M): 1,000,000 por MM COP/año |
| TyD | VD-5-B | Paradas PTAR evitadas (horas): 4,500,000 por horas/año | Multas CREG evitadas: 1,000,000 por MM COP/año |
| Generacion | VD-2-A | OPEX evitado (reducción costos O&M): 1 por COP/año | OPEX evitado (mantenimiento correctivo vs. preventivo): 1,000,000 por MM COP/año |
| Generacion | VD-4-B | Protección hídrica (ha ecosistemas): 4,800,000 por ha/año | Multas ANLA evitadas (riesgo ambiental activos hídricos): 3,200,000,000 por eventos/año |
| Generacion | VD-5-A | Ingresos habilitados / multas CREG evitadas: 1 por COP/año | Ingresos contrato generación habilitados (MM COP/año): 1,000,000 por MM COP/año |
| AyA | VD-2-A | OPEX evitado (reducción costos O&M): 1 por COP/año | OPEX evitado (reducción pérdidas técnicas/admin): 1,000,000 por MM COP/año |
| AyA | VD-4-B | Protección hídrica (ha ecosistemas): 4,800,000 por ha/año | Multas ANLA evitadas: 3,200,000,000 por eventos/año |
| Gas | VD-1-E | Disponibilidad hidráulica (MWh): 355,000 por MWh/año | Fugas de gas evitadas: 50,000,000 por eventos/año |
| Gas | VD-2-A | OPEX evitado (reducción costos O&M): 1 por COP/año | OPEX evitado (O&M red, eficiencia operativa): 1,000,000 por MM COP/año |
| Gas | VD-3-C | Nuevas conexiones Gas (LTV cliente): 4,100,000 por conexiones | Nuevas conexiones gas (LTV): 3,500,000 por conexiones |
| Todos | VD-2-A | OPEX evitado (reducción costos O&M): 1 por COP/año | OPEX evitado / ahorro operativo: 1,000,000 por MM COP/año |
| Todos | VD-5-A | Ingresos habilitados / multas CREG evitadas: 1 por COP/año | Ingresos incrementales / multas CREG/CRA evitadas: 1,000,000 por MM COP/año |

En `VD-2-A` y `VD-5-A` la diferencia es de unidad (COP frente a millones de COP). En `TyD VD-5-B`,
`Gas VD-1-E`, `Generacion VD-4-B` y `AyA VD-4-B` el mismo código nombra indicadores distintos.

## Archivos de la carpeta del proyecto

| Archivo | Proyectos | Columnas `delta_*` | Proyectos cuyo VNT cambia |
|---|---|---|---|
| EPM_Plantilla_Beneficios_AIP.xlsx | 54 (50 sin ningún beneficio, con las dos listas) | delta_ens, delta_saidi, delta_opex, delta_conex | 0 |
| EPM_Portafolio_TI_AIP.xlsx | 426 | delta_opex | 0 |
