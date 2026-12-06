# GEIH_BI

> **EN:** A **Business Intelligence system for Colombia's labor market**, built on DANE's household survey
> (*Gran Encuesta Integrada de Hogares*, 2022–2025).
> - **ETL pipeline** (pandas + PyArrow): reads raw monthly ZIPs, including nested archives, mis-encoded filenames and
>   inconsistent CSV separators. Joins 4 survey modules, types and cleans fields, derives indicators, and checks
>   accounting identities (labor force = employed + unemployed).
> - **Star-schema data warehouse in MongoDB**: a fact table of ~3.4M person-month records, 10 dimensions and a
>   pre-aggregated monthly cube. Loads are idempotent and logged per run.
> - **Dashboard** (Streamlit + Plotly) with **role-based access** (admin / analyst / manager). Unemployment,
>   employment and participation rates are weighted by the official expansion factor (DANE methodology).
>   10 filters, 12 descriptive metrics (income, informality, hours, gender gap…), CSV export and an audit log.
> - **Forecasting**: 6-month unemployment forecast with a 95 % band, picked by walk-forward validation among a
>   seasonal baseline, SARIMA and Gradient Boosting (MAE/RMSE/MAPE), plus a weighted logistic model of
>   unemployment risk by profile (AUC, drop-column importance).
> - **341 automated tests** (unit, logic, integration, functional, mutation) with `pytest --cov` (94 % coverage).
>   MongoDB runs via Docker Compose.
>
> Stack: Python 3.11 · pandas · PyArrow · MongoDB · Streamlit · Plotly · scikit-learn · statsmodels · Docker · pytest
>
> *The rest of this README is in Spanish.*

Sistema de Business Intelligence para el análisis y predicción del mercado laboral en Colombia,
a partir de la Gran Encuesta Integrada de Hogares (GEIH, DANE) 2022–2025.

## Requisitos

- Python 3.11+
- Docker (para MongoDB)
- Los zips originales del DANE en `../GEIH_DATA/<año>/zipfiles/*.zip`
  (ruta configurable con `GEIH_DATA_DIR`)

## Instalación

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
docker compose up -d          # MongoDB en localhost:27017
```

## ETL

```bash
.venv/bin/python -m geih_bi.etl process   # zips -> data/processed/*.parquet + etl_report.json
.venv/bin/python -m geih_bi.etl load      # parquet -> MongoDB
.venv/bin/python -m geih_bi.etl run       # ambas etapas
```

| Etapa | Qué hace |
|---|---|
| Extracción (`etl/extract.py`) | Abre los zips mensuales (incluidos los zips anidados de 2023), identifica los 4 módulos usados aunque sus nombres tengan tildes mal codificadas o espacios no separables, detecta el separador (`,` en enero 2022, `;` en el resto) y lee solo las columnas necesarias por nombre. |
| Transformación (`etl/transform.py`) | Une Características + Fuerza de trabajo + Ocupados + No ocupados por `DIRECTORIO, SECUENCIA_P, ORDEN`; tipa los campos; elimina duplicados y registros sin factor de expansión; anula valores fuera de rango; deriva `condicion`, `rango_edad`, `grupo_educativo`, `rama_seccion` (CIIU) e `informal`. |
| Validación (`etl/validate.py`) | FT = OCI + DSI, ocupados dentro de la PET, un único periodo por archivo, TD en rango plausible. |
| Carga (`etl/load.py`) | Carga idempotente por periodo en MongoDB: hecho `personas_mes`, cubo `cubo_mensual`, dimensiones `dim_*` y bitácora `etl_ejecuciones`. |

Variables de entorno: `GEIH_DATA_DIR`, `GEIH_PROCESSED_DIR`, `MONGO_URI`, `MONGO_DB`, `GEIH_YEARS`.

## Modelo de datos (estrella)

- **Hecho `personas_mes`**: una persona encuestada en un mes (~3,4 M documentos).
- **Dimensiones**: `dim_tiempo`, `dim_departamento`, `dim_sexo`, `dim_clase`, `dim_rango_edad`,
  `dim_nivel_educativo`, `dim_grupo_educativo`, `dim_posicion_ocupacional`, `dim_rama`, `dim_condicion`.
- **Agregado `cubo_mensual`**: sumas ponderadas por periodo × departamento × zona × sexo × edad × educación.

Los indicadores (TD, TO, TGP) siempre se ponderan por `fex` (FEX_C18). Ver `geih_bi/analytics/indicators.py`.

## Aplicación

```bash
.venv/bin/python -m geih_bi.cli create-user admin "Nombre Apellido" administrador
.venv/bin/streamlit run app.py
```

| Rol | Páginas |
|---|---|
| Administrador | Usuarios (crear, cambiar rol, desactivar), Calidad de datos, Bitácora |
| Analista | Tablero (completo + exportación CSV), Pronóstico y modelos, Proyecciones |
| Gerente | Tablero (tasas, población, informalidad, brecha de género, ramas), Proyecciones |

Una página que no corresponde al rol muestra "Acceso denegado" y el intento queda en la bitácora.

- **Fuentes de datos del tablero**: el cubo `cubo_mensual` para las tasas; el hecho `personas_mes` cuando se
  filtra por rama, posición ocupacional o tamaño de empresa, y para la mediana y los cuartiles del ingreso
  (`models/repositories.py`, `FactRepository`: devuelve las mismas medidas que el cubo).
- **Pronóstico** (`analytics/forecasting.py`): línea base estacional, SARIMA(1,0,0)(0,1,1)₁₂ y Gradient Boosting,
  validados *walk-forward* sobre los últimos 12 meses; se pronostica con el de menor MAE.
- **Clasificador** (`analytics/classifier.py`): regresión logística ponderada por FEX_C18 sobre las celdas del
  cubo; se entrena con los meses anteriores a los últimos 12 y se evalúa (AUC) con esos 12.
- Los modelos se entrenan al abrir la página por primera vez (≈ 5 s) y se reutilizan hasta la siguiente carga ETL.

## Pruebas

```bash
.venv/bin/python -m pytest --cov=geih_bi
```
