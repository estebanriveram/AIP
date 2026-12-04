# Biblioteca de valor (como Copperleaf) y roles Analista / Admin

Fecha: 2026-12-03 · Estado: **borrador para aprobación**

## 1. Intención
La interfaz actual tiene controles que no hacen nada, funciones duplicadas y mala legibilidad
(`AUDITORIA_UX.md`). El usuario quiere dos roles, analista y admin, y que el marco de valor de cada
negocio se administre como en Copperleaf: crear y modificar fórmulas y precios sombra sin tocar código.

## 2. Decidido por el usuario
- Roles: Analista y Admin. No hay vista de jefe o comité.
- Cada reto tiene fórmula de cálculo por negocio y debe poderse cambiar.
- «Como Copperleaf»: biblioteca de modelos de valor.
- Ajustes aprobados para alinearse: aprobación de cambios, pesos editables y modelos de riesgo en la biblioteca.

## 3. Referencia (lo publicado por el proveedor)
Objetivos → medidas de valor → modelos de valor; escala económica común; biblioteca de modelos que se
toman, ajustan o crean; editor para el cliente (Framework Designer, opcional) con preguntas y fórmulas;
todas las versiones del marco se guardan; las medidas se ponderan; los modelos incluyen riesgo, desde
probabilidad × consecuencia hasta fallas múltiples. El folleto de Copperleaf Next (2026) describe gobierno del
marco: borrador, propuesta, aprobación y reversión, con rastro de cada cambio, y experiencia según el rol
(planificador, revisor, aprobador). Un cliente (Essential Energy) opera dos versiones del marco en paralelo.
Fuentes: copperleaf.com (Framework Designer, Copperleaf Value, Value Model Library, «From Clarity to
Confidence», Essential Energy), folleto Next 08/2026 y ficha G-Cloud 14. **No publicado en lo revisado:**
lenguaje de fórmulas, variación por negocio, definición de permisos. En esos temas todo es propuesta nuestra.

## 4. Enfoques considerados
| Enfoque | Compromiso | Resultado |
|---|---|---|
| A. Una fórmula libre por reto y negocio | Simple; fórmulas largas, repetidas, poco auditables | Descartado |
| B. Biblioteca de modelos asignados a reto y negocio | Más trabajo; reutilizable y desglosado | **Elegido** |

## 5. Modelo de datos (propuesta)
- **Reto**: los seis actuales (`value_drivers`).
- **Medida**: código único, nombre, reto, unidad.
- **Modelo de valor**: medida, preguntas, fórmula, precios usados, fuente, versión, estado
  (borrador / propuesto / publicado / retirado), autor, fecha, motivo del cambio.
- **Pregunta**: nombre de variable, texto, unidad, tipo (número, escala 0-10, lista), obligatoria,
  mínimo y máximo. Sin valor por defecto silencioso.
- **Precio sombra**: código, nombre, valor, unidad, fuente, vigencia. Una sola lista.
- **Asignación**: modelo → negocio (un modelo puede servir a varios).
- **Pesos**: peso del reto por negocio y peso de cada modelo asignado. Son parte de la versión del marco.
  Inician con los valores que hoy aplica el motor.
- Valor del reto en un negocio = peso del reto × suma de (peso del modelo × valor del modelo).
- **Versión del marco**: conjunto publicado de modelos, asignaciones, pesos y precios.

## 6. Fórmulas
- Devuelven el **beneficio anual en COP** de la medida. Pueden usar `anio` (1..H) para rampas.
- Permitido: `+ - * / **`, paréntesis, `min`, `max`, `abs`, `si(cond, a, b)`, comparaciones, la función
  de valor actual (lineal y curva S), variables declaradas y precios por código.
- Se evalúan con un intérprete propio sobre el árbol sintáctico; **nunca `eval`**.
- Error en publicación si: variable no declarada, unidad o precio faltante, división por cero posible con
  los límites declarados, resultado no finito.
- **Fijo en el motor:** forma de la ecuación VNT, descuento, rezago, CAPEX, OPEX y costo de aplazamiento.

### Modelos de riesgo
- Viven en la misma biblioteca, con preguntas, versión y aprobación; se asignan por negocio y familia de activo.
- El admin define la **consecuencia** (fórmula en COP por evento, con precios y preguntas) y elige la
  **probabilidad**: matriz de niveles, curva de falla (β, η editables) o fórmula anual según edad.
- Varios modos o activos: se suman los componentes, como hoy (`risk_components`).
- El motor conserva el cálculo de ΔR: base menos residual, crecimiento, descuento, rezago y renovación.
- La probabilidad debe quedar entre 0 y 1 en los límites declarados; si no, no se publica.

## 7. Roles
| | Analista | Admin |
|---|---|---|
| Proyectos, evaluar, optimizar, analizar, seguimiento | Sí | Sí |
| Ver modelos, pesos y precios | Solo lectura | Edita borradores y propone |
| Aprobar, publicar y revertir versiones | No | Solo con permiso de aprobar |
| Tasas, horizontes y cupos | No | Sí |

Quien propone no aprueba: se necesitan al menos dos personas admin, una con permiso de aprobar. Aprobar es un
permiso dentro del admin, no un rol ni una vista aparte.

Propuesta: el rol se asigna en un archivo de usuarios fuera del repositorio. **Esto separa pantallas pero no
es seguridad**: la autenticación real depende de dónde se publique (inicio de sesión corporativo) y queda
fuera de esta entrega.

## 8. Ciclo de un modelo
**Borrador** (copiar o crear) → **probar** con respuestas de ejemplo y con el portafolio cargado (valor antes
y después, por proyecto) → **proponer** con motivo → **aprobar** o devolver con comentario → **publicado** →
**revertir** a una versión anterior (crea una versión nueva; nada se borra). Cada paso deja quién, cuándo, qué
cambió y por qué. Una propuesta modificada vuelve a borrador.

Cada evaluación y cada plan guardan la versión del marco usada. Un plan guardado no cambia al publicar;
recalcularlo es una acción explícita. Pueden convivir varias versiones publicadas: el admin marca la vigente
para evaluaciones nuevas y se puede elegir otra para comparar. Un portafolio que se optimiza usa una sola
versión; si hay proyectos evaluados con otra, se recalculan o la optimización se detiene.

## 9. Migración
- Los 36 indicadores actuales de `bu_driver_config` pasan a modelos versión 1.
- **Criterio:** mismas respuestas ⇒ mismo VNT que hoy, probado por indicador y por negocio.
- Las dos listas de precios no coinciden en 12 casos bajo el mismo código; en varios son indicadores
  distintos (p. ej. `Gas VD-1-E`: «Fugas de gas evitadas» frente a «Disponibilidad hidráulica»). La
  versión 1 toma la lista del asistente, que es la que hoy evalúa; los casos se listan para que el admin
  los revise. La importación de archivos debe usar los códigos nuevos; las diferencias de resultado que
  eso cause se informan antes de activar.
- `shadow_prices_indicators` (nadie la lee) se ofrece como insumo para revisar, sin cargarla.
- Matriz de riesgo, curvas por familia y tasas actuales pasan a modelos de riesgo versión 1, con el mismo
  criterio: mismas respuestas ⇒ mismo ΔR y VNT.
- Los métodos actuales por activo (`asset_aware`) y calificación (`concept_rating`) deben seguir dando lo
  mismo; las preguntas ligadas a activos conservan su comportamiento.

## 10. Pantallas
```
ANALISTA                     ADMIN (además)
1. Proyectos                 5. Biblioteca de valor
2. Optimizar                 6. Precios sombra
3. Analizar resultado        7. Aprobaciones
4. Seguimiento y registros      8. Parámetros
```
Se eliminan: inicio actual, controles sin efecto, textos a pestañas inexistentes, información técnica
lateral, repeticiones de WACC y horizonte, modo experto duplicado. Se unen: fronteras de eficiencia;
borradores, versiones y escenarios en «Planes guardados». Barra lateral: archivo cargado y filtro de
negocio que filtre. Tema nativo de Streamlit, contraste mínimo 4,5:1, texto mínimo 12 px.

## 11. Entregas, en orden
1. Motor de modelos de valor, intérprete de fórmulas, pesos, lista única de precios, versiones y migración
   (sin cambio visible).
2. Modelos de riesgo en la biblioteca, con su migración.
3. Pantallas del admin, incluidas aprobación, historial y reversión.
4. Reorganización y limpieza de la interfaz del analista.

Cada una en rama, con pruebas que fallen antes; la versión actual funciona hasta que se apruebe.

## 12. No objetivos y restricciones
- No: autenticación corporativa, creación del marco asistida por IA, cambio de tecnología, copiar modelos o
  textos de Copperleaf.
- Sin autenticación, la regla «quien propone no aprueba» se apoya en la identidad declarada: ordena el
  proceso, no impide la suplantación.
- Fracaso: que cambie un resultado actual sin aviso, o que una fórmula permita ejecutar código.
- Repositorio público: no subir precios reservados sin decisión expresa.
- Actualizar el principio A2 de `EPM_Value_Formula_v1.0` («motor invariable»).
- Actualizar Streamlit (1.56 → versión con la guía incorporada) requiere permiso y repetir pruebas.

## 13. A criterio de quien construye
Formato de almacenamiento (JSON junto a `config.json` es suficiente), nombres internos, distribución de
archivos de la interfaz y componentes visuales.
