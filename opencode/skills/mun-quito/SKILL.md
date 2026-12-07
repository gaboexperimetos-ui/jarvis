---
name: mun-quito
description: Base de conocimiento MUN Quito (conferencias, comités, temas, agendas de CAMINU XXV/XXIX/XXXI, Escuela Álamos y 54 fuentes ONU/Ecuador/guías/prensa) con recuperación BM25. Úsala cuando el usuario pida preparar un position paper, investigar un comité o tema de MUN, saber a qué conferencias de Quito ir, o citar fuentes oficiales para un modelo de Naciones Unidas.
user-invocable: true
metadata:
  version: "1"
  verified_on:
    - "position-paper-web — 2026-12-06"
---

# /mun-quito — Base MUN Quito + RAG

Corpus curado y recuperador BM25 del proyecto `position-paper-web`. Sirve para preparar position papers y para responder sobre el circuito MUN de Quito/Ecuador con fuentes citables.

## Rutas

- Corpus: `/home/gabo/proyectos/position-paper-web/data/mun_quito.json`
- Recuperador: `/home/gabo/proyectos/position-paper-web/mun_kb.py`
- Pipeline completo: `/home/gabo/proyectos/position-paper-web/pipeline.py`
- Informe de investigación: `/home/gabo/proyectos/position-paper-web/docs/investigacion-mun-quito.md`
- App web (servicio `position-paper-web`): `http://127.0.0.1:3120`

## Contenido del corpus (131 entradas)

- **4 escuela**: Unidad Educativa Álamos (Corporación Arrayanes Álamos), Club de Diplomacia Arrayalamos, modelo propio CAA MNU y participaciones documentadas en CAMINU XXV–XXIX, TOMONU XXI y AIMUN 2023.
- **10 conferencias**: CAMINU (Colegio Americano, THIMUN, desde 1994), SPELLMUN, La Dolorosa, JEZREEL, IMUN Ecuador, AIMUN, NEWTONU, HACIA (Harvard), NMUN Latin America, CAA MNU.
- **15 comités**: Consejo de Seguridad, AG (DISEC, ECOFIN, SOCHUM, SPECPOL), ECOSOC, ONU Mujeres, ACNUR, UNICEF, UNESCO, PNUMA, OMS, OEA, HRC, CIJ, CESCR, OIT, Consejo de Europa.
- **11 temas**: seguridad/desarme, financiamiento climático, género y STEM, migración, salud mental, ciberseguridad, desinformación, ODS, patrimonio/IA, gobernanza de la IA, terrorismo.
- **37 fichas de edición**: los órganos de CAMINU XXV (2019, la edición de Álamos), los 12 comités de CAMINU XXIX (2023) y los 12 de CAMINU XXXI (2025) con temas, presidencias y contacto; más TOMONU XXI (2018) y AIMUN Ibarra 2023.
- **54 fuentes** con URL: sistema ONU, gobierno de Ecuador, guías/conferencias MUN, datos (CIA, Banco Mundial, FMI, SIPRI, IPCC, IDH) y prensa (El Universo, El Comercio, Primicias, BBC, DW, France 24).

## Cómo consultar

CLI (imprime estadísticas + top-k relevante):

```bash
python3 /home/gabo/proyectos/position-paper-web/mun_kb.py "financiamiento climático para países en desarrollo"
```

Desde Python:

```python
import sys
sys.path.insert(0, "/home/gabo/proyectos/position-paper-web")
import mun_kb
print(mun_kb.stats())
print(mun_kb.context("comités de CAMINU y temas de género", limit=8))
```

`context(query, limit=8)` devuelve líneas `- [tipo] título: texto — URL`. Antepone siempre un encabezado con el circuito de Quito y la escuela.

## API de la web

- `GET /api/status` → incluye `runtime.mun_kb` (total y por tipo).
- `POST /api/generate` (JSON) → genera el paper completo.
- `POST /api/position-paper` (SSE) → progreso en streaming.
- `GET /` → interfaz.

## Reglas

- **Cita siempre la URL** de la fuente al dar datos verificables.
- **No inventes** la asignación de comité/país/tema de cada delegado de Álamos: lo confirmado son las ediciones a las que asistió y, en TOMONU XXI, los nombres y menciones. Para el resto, pide los programas/guías o registros internos del club.
- Las agendas de CAMINU XXV (2019), XXIX (2023) y XXXI (2025) sí están publicadas y verificadas; úsalas como tales, sin extrapolarlas a otras ediciones.
- Las fechas de conferencias cambian cada año: verifica antes de afirmar.
- Algunas fuentes devuelven 403 a clientes automáticos pero abren normal en navegador; no las descartes por eso.
- El historial de la escuela no está completo en fuentes públicas; dilo con honestidad.

## Flujo recomendado para un position paper

1. Identifica delegación/país, comité, tema y conferencia.
2. Recupera contexto con `mun_kb.context(...)` y complementa con vault (`~/SegundoCerebro`), styp y búsqueda web.
3. Redacta con estructura americana: encabezado, antecedentes, acciones internacionales, posición del país, propuestas, fuentes.
4. Verifica cada dato y enlaza su fuente.
5. Si el usuario quiere publicarlo, usa la app (`/api/generate`) que genera docx/pdf, nota y recordatorio en styp, y Google Doc + borrador de Gmail (nunca envía).
