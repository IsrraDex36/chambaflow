# ChambaFlow — contexto para IA

Bot de postulación automática a empleos en portales mexicanos (OCC, Computrabajo, Indeed) usando Selenium conectado a un navegador Brave/Chrome ya abierto (modo `--remote-debugging-port`). Uso personal/educativo, no headless por diseño (requiere sesión ya logueada manualmente).

## Idea central

El bot NO abre sesión ni resuelve captchas: el usuario abre Brave/Chrome con `--remote-debugging-port=9222`, inicia sesión a mano en el sitio, y el bot se conecta a esa misma ventana vía `debuggerAddress` de Selenium. A partir de ahí: busca por keyword, filtra vacantes relevantes por reglas de texto/regex en `config.yaml`, abre cada vacante y postula, resolviendo formularios/modales de preguntas cuando aparecen.

## Arquitectura (paquete `chambaflow/`)

El código vivía como scripts sueltos en la raíz (`cv_bot_occ.py`, `cv_bot_computrabajo.py`, `cv_bot_indeed.py`, `utils.py`, `search_session.py`, `main.py`) con ~3600 líneas y enorme duplicación entre los tres bots (17 métodos casi idénticos entre Computrabajo/Indeed, copy-paste). Se reestructuró a paquete:

```
main.py                  # wrapper delgado: from chambaflow.cli import main
chambaflow/
  cli.py                 # antes main.py: menú, argparse, run_once(), scheduler
  config.py              # load_config(), validate_config() (esquema _SCHEMA), ConfigError
  driver.py              # antes utils.py: setup_driver, get_random_delay, log_postulacion, take_screenshot
  state.py               # antes search_session.py: rotación keywords, cuota diaria (sin cambios de lógica)
  filters.py             # RelevanceFilter — filtro de relevancia por título, ÚNICO (antes triplicado)
  answers.py             # QuestionAnswerer — responde preguntas filtro de reclutadores (bloque `answers`)
  analyzer.py            # JobAnalyzer — analiza la DESCRIPCIÓN contra `profile` (skills, años, inglés, modalidad, sueldo)
  ui.py                  # pantallas rich de `run`: menú de sitios, resumen+confirmación, pasos, mensajes de login, resumen final
  login.py               # login_phase()/ensure_logged_in(): abre login del sitio y espera sesión (sondeo pasivo sin navegar, o Enter)
  launcher.py            # launch_debug_browser(): abre Brave/Chrome con --remote-debugging-port si debugger_address es local y no responde
  logs.py                # setup_logging(): copia stdout a logs/chambaflow.log (rotativo) + log_exception()
  diagnose.py            # `chambaflow diagnose`: recorre en solo lectura búsqueda→card→descripción y reporta qué selector falla
  browser_detect.py      # detect_os(), find_browser_path(), detect_available_browsers() (mac/Windows/Linux)
  bots/
    base.py              # BotBase (init común, relevancia, dedupe), PagedSearchMixin (bucle de búsqueda CT/Indeed), WizardApplyMixin (helpers de formulario)
    occ.py               # BotOCC(BotBase)
    computrabajo.py       # BotComputrabajo(PagedSearchMixin, BotBase, WizardApplyMixin)
    indeed.py            # BotIndeed(PagedSearchMixin, BotBase, WizardApplyMixin)
config/
  config.example.yaml    # antes "config.example copy.yaml" (nombre roto, corregido)
scripts/
  run_occ.sh / run_occ.ps1 / run_computrabajo.ps1
docs/
  README_OCC.md / CONTRIBUTING.md / CHANGELOG.md
```

`config.yaml`, `postulaciones.csv`, `chambaflow_state.yaml`, `tu_cv.pdf`, `screenshots/` siguen en la raíz (datos runtime del usuario, gitignored; rutas relativas resueltas desde la carpeta de `config.yaml`, ver Gotchas).

### Por qué `BotBase` / `PagedSearchMixin` / `WizardApplyMixin` y qué NO se unificó

- `BotBase`: constructor común (`driver`, `dry_run`, `controlled_mode`, `max_scan_per_keyword`, `search_url`, `postulaciones_csv`, `state`) + `self.relevance = RelevanceFilter(filter_config)` + `_is_relevant()` delegando ahí + dedupe (`_is_duplicate_recent`, `_mark_applied_signature`, `_skip_if_duplicate`). Lo heredan los tres bots.
- `WizardApplyMixin` (solo `BotComputrabajo`/`BotIndeed`, **no** OCC): helpers del flujo multi-paso tipo wizard — `_get_input_label_or_aria`, `_get_radio_label`, `_has_visible_form_fields`, `_click_continue_button`/`_find_submit_button`/`_click_submit_button` (genéricos, reciben `CONTINUE_XPATHS`/`SUBMIT_XPATHS` como class attrs por subclase), `_capture_apply_failure_debug` (genérico vía `self.sitio.lower()` para nombrar logs/screenshots). OCC no lo usa porque su flujo es un modal de un solo paso con DOM propio (`_handle_knowledge_modal`), no un wizard multi-página.
- `PagedSearchMixin` (solo `BotComputrabajo`/`BotIndeed`): `search_and_apply`, `_wait_for_cards`, `_count_cards` comunes. Cada sitio aporta hooks: `ITEM_ID_KEY` (`"oi"`/`"jk"`), `WAIT_CARD_SEL` (Indeed usa `"div.cardOutline"`, más laxo que su `CARD_SEL`, a propósito), `_build_search_url`, `_on_page_loaded` (Indeed guarda `main_window`), `_page_summary_extra`, `_skip_before_click` (Indeed sin IndeedApply), `_skip_after_click` (Indeed apply externo), `_apply_item`. Orden fijo: skip_before → relevancia → dedupe → click → skip_after → `_review_job` → apply. La MRO pone `PagedSearchMixin` antes de `BotBase`.
- **Deliberadamente NO unificado** (queda por bot, con contenido/selectores propios): `_infer_input_value` (textos de respuesta genérica difieren por sitio), `_handle_questions_step` (orden/detalle de manejo de selects/radios difiere sutilmente), `_click_card`/`_panel_has_content`/paginación (selectores CSS específicos de cada sitio), `_detect_apply_page_type` (señales de texto por sitio). Fusionar esto tenía riesgo de alterar comportamiento de un flujo Selenium ya funcional sin forma de probarlo sin sesión real logueada — se dejó fuera a propósito.

### Efecto colateral relevante del refactor

`RelevanceFilter` usa matching por palabra completa vía regex con lookaround (`(?<![a-z0-9])termino(?![a-z0-9])`) para `exclude_terms`, evitando que `"java"` excluya `"javascript"`. Ese fix (commit `c47fe01`) antes solo estaba en OCC; ahora al ser un módulo único aplica también a Computrabajo e Indeed.

## Flujo de ejecución

```
main.py → chambaflow.cli.main()
  → ui.choose_sitios() (menú questionary, sitios de config preseleccionados; solo con TTY) o --sitio en CLI
  → run_once(config_path, sitios_override, ..., interactive, confirm)
      → load_checked_config(config.yaml)                  # chambaflow/config.py (valida esquema)
      → normalize_keywords()                              # chambaflow/state.py
      → calcula cuota restante del día (lee postulaciones.csv si daily_quota.count_from_csv)
      → carga/rota offset de keywords (chambaflow_state.yaml), poda firmas de dedupe viejas
      → [confirm] ui.show_run_summary() + ui.confirm_start()   # cancelar aquí no abre nada
      → Paso 1: si debugger_address no responde → launcher.launch_debug_browser()
      → setup_driver()                                    # chambaflow/driver.py — conecta a debugger_address o lanza navegador propio
      → instancia BotOCC / BotComputrabajo / BotIndeed según `sitios`
      → Paso 2: login_phase(bots)                         # chambaflow/login.py — abre login y espera si falta sesión
      → Paso 3: por cada bot con sesión, por cada keyword (en orden rotado): bot.search_and_apply(keyword, cv_path, cupo_restante)
      → guarda estado tras cada keyword y en finally (atómico)
      → [confirm] ui.final_summary()
      → release_driver()                                  # quit() solo si el bot lanzó su propio navegador
  → si config.scheduler.enabled: bucle infinito que reintenta run_once() dentro de una ventana horaria, con pausa entre corridas (Ctrl+C para salir)
```

Cada bot comparte la misma interfaz pública: `search_and_apply(keyword, cv_path, max_apps) -> int` (aplicaciones realizadas).

## Esquema de `config.yaml` (claves relevantes)

- `sitios`: lista default si no se elige por menú/CLI (`occ`, `computrabajo`, `indeed`).
- `browser`: `"brave"` o `"chrome"`.
- `debugger_address`: `"127.0.0.1:9222"` para adjuntarse a navegador ya abierto. Vacío `""` → el bot lanza su propio navegador con perfil en `session_dir`.
- `session_dir`: carpeta de perfil persistente si no hay `debugger_address` (default `session_data_chrome`/`session_data_brave` según `browser`).
- `keywords`: lista de strings, o dicts `{query, extra_queries}` (ver `chambaflow.state.normalize_keywords`).
- `cv_path`: ruta al PDF del CV; si no existe, `run_once()` crea un placeholder de texto plano (para dry-run).
- `max_postulaciones_dia`: tope diario absoluto.
- `daily_quota.count_from_csv`: si `true`, resta del tope lo ya postulado hoy según `postulaciones.csv` (o `daily_quota.csv_path` / `postulaciones_csv`).
- `daily_quota.unlimited`: bypassa el tope por completo.
- `search.rotate_keywords` + `search.state_file`: entre corridas no siempre arranca en la primera keyword; guarda offset. `search.reset_keyword_rotation_daily` resetea el offset una vez por día.
- `occ_max_scan_per_keyword`: tope de vacantes escaneadas por keyword (compartido como parámetro para los tres bots).
- `occ_filter`: reglas de relevancia por título — `exclude_terms`, `exclude_regex`, `include_tech_terms`, `keyword_ignore_tokens`, `include_title_must_contain_any` (consumidas por `RelevanceFilter`), más filtros de antigüedad solo-OCC (`min_days_old`, `max_days_old`, `sort_by_date`, `reject_unknown_posting_age`, `max_pages_when_sorted_by_date`, `dedupe_days`).
  - **Importante**: `computrabajo_filter` e `indeed_filter` caen a `occ_filter` si no están definidos explícitamente (ver `chambaflow/cli.py::run_once`). Un solo bloque de filtro puede gobernar los tres sitios.
- `occ_modal.max_attempts` / `occ_modal.preferred_skill_ratings`: solo aplica al modal de conocimientos de OCC.
- `controlled_mode`: flag pasado a los bots (comportamiento más conservador/manual en pasos sensibles).
- `rotate_user_agent` / `stealth_mode`: opcionales en `setup_driver()`; `stealth_mode` inyecta CDP para ocultar `navigator.webdriver` (usarlo puede subir tasa de captchas, por eso off por default).
- `scheduler`: `enabled`, `start_hour`, `end_hour`, `pause_between_runs_min` — corre `run_once()` en loop dentro de ventana horaria.

## Lógica de relevancia de vacantes (`chambaflow/filters.py::RelevanceFilter`)

1. Si `include_title_must_contain_any` no está vacío y el título no contiene ninguno → descartar.
2. Si el título matchea `exclude_terms` (palabra completa) o `exclude_regex` → descartar.
3. Si el título contiene algún `include_tech_terms` → aceptar.
4. Fallback: comparar tokens de la keyword de búsqueda (ignorando `keyword_ignore_tokens`) contra el título.

## Análisis de descripción (`chambaflow/analyzer.py::JobAnalyzer`)

Segunda capa tras `RelevanceFilter`: con la vacante ya abierta, `BotBase._review_job()` lee el texto del panel (`_get_detail_text()`, sobreescrito por cada bot) y lo pasa a `JobAnalyzer.analyze()`. Decide por: score = skills del perfil encontradas − 2×dealbreakers ≥ `min_score`; años pedidos (solo números junto a "experiencia", ≤12, rango toma el mínimo) ≤ `years_experience + years_tolerance`; nivel de inglés; modalidad; ciudad (ignorada si la vacante es remota y el perfil acepta remoto); sueldo máximo ≥ `min_salary`. Sin descripción legible (<80 chars) decide solo por título salvo `require_description: true`.

- `profile.mode`: `analizar` (nunca postula, solo registra), `revisar` (pregunta s/N en consola — no usar con `scheduler`), `auto`.
- Cada decisión se escribe en `analisis.csv` (gitignored), excepto en dry-run.
- `profile.enabled: false` o sin bloque `profile` = comportamiento anterior (solo título).
- OCC: el texto sale de `#job-detail-container .box_detail` visible (el primer `[apply-btn]` del DOM es el del panel móvil, no sirve para ubicar el panel). Selectores de Computrabajo (`DETAIL_SEL`) e Indeed (`#jobDescriptionText`) sin verificar en sesión real.
- `dry_run` de OCC retorna antes de escanear: para calibrar el análisis usar `mode: analizar`, no `--dry-run`.

## Preguntas filtro de OCC (`chambaflow/answers.py` + `BotOCC._handle_conversational_kq`)

Algunas vacantes abren tras "Postularme" un modal conversacional (`#kq-conversational[data-kq-variant=conversational]`, HTML servido por `candidato.occ.com.mx/apply/killerquestionsrequirement`). Cada pregunta es `[data-kq-question-id]` con `data-kq-type` `open` (textarea `#user_answer` + `[data-kq-send]`) o `closed` (clic en `[data-kq-option]`); el texto se "teclea" animado (comparar `innerText` con `data-full-text`). Las mismas preguntas vienen en JSON en `#hd_killerquestions` del panel (`t`, `lt` 1=abierta/2=cerrada, `cql[].an`).

- `QuestionAnswerer.answer(pregunta, opciones)` decide con el bloque `answers` de config.yaml: salario, inglés, título/cédula, disponibilidad, años y nivel por skill (con varias skills usa el MÍNIMO de años; nunca elige "experto"), `lacks` (tecnologías que no maneja → "No"/mínimo), `custom` (regex → respuesta, gana a todo).
- Se calculan TODAS las respuestas antes de contestar la primera; si alguna da `None` se cierra el modal sin enviar, se omite la vacante y la pregunta va a `preguntas_pendientes.csv`. Respuestas enviadas → `respuestas_kq.csv`.
- Opciones descriptivas largas sin años ("Optimización avanzada mediante...") devuelven `None` a propósito: no hay forma honesta de elegir sin inflar.
- Tras contestar, OCC envía la postulación solo; `apply_to_job` confirma con `_wait_applied()` antes de buscar botón de envío.

## Dedupe / anti-doble-postulación

`BotBase` normaliza título+empresa (`bots/base.py::normalize_signature`, quita acentos/espacios) y guarda firmas en `state["seen_applications"]` (persistido en `chambaflow_state.yaml`). El mismo dict `run_state` se pasa a los tres bots, así que el dedupe es **entre sitios**: postular en OCC salta la misma vacante en Indeed. Ventana: `dedupe_days` del bloque de filtro de cada sitio (default 30). `run_once()` poda firmas más viejas que el mayor `dedupe_days` configurado (`state.py::prune_seen_applications`). Computrabajo/Indeed además siguen detectando "ya aplicado" leyendo el panel. `failed_jobs` (bloqueo por modal fallido) sigue siendo solo OCC.

El estado se guarda tras cada keyword y en el `finally` de `run_once()`, con escritura atómica (`save_run_state`: temporal + `os.replace`).

## Gotchas no obvios

- En modo `debugger_address` el bot **no** llama `driver.quit()` (podía cerrar el navegador/pestañas del usuario): `driver.py::release_driver(attached=True)` solo detiene chromedriver.
- `run`/`status`/`diagnose` hacen `chdir` a la carpeta de `config.yaml` (`cli.py::enter_project_dir`): todas las rutas relativas (CSV, estado, CV, `screenshots/`, `logs/`, `analisis.csv`...) se resuelven desde ahí, no desde el cwd de lanzamiento.
- `config.py::validate_config()` corre al arrancar y en cada `run_once()` (el scheduler revalida si editas el config entre corridas). Errores abortan; claves desconocidas solo avisan. Si agregas una clave nueva de config, agrégala a `_SCHEMA` o saldrá como "desconocida". `profile.mode: revisar` + `scheduler.enabled` es error.
- `logs.py::setup_logging()` reemplaza `sys.stdout` por un tee (consola + archivo). Se activa después del menú de questionary. `log_exception()` escribe tracebacks solo al archivo.
- Si `debugger_address` es local (`127.0.0.1`/`localhost`) y no responde, `run_once()` lanza el navegador con `launcher.launch_debug_browser()` usando `session_dir` como perfil (`auto_launch_browser`, default `true`). Si la dirección no es local, el lanzamiento falla, o `auto_launch_browser: false`, aborta antes de crear el driver.
- `run_once(interactive, confirm)`: `interactive` = `sys.stdin.isatty()`. Con `interactive`, un sitio sin sesión abre su login y se espera (`login.py`); sin él, se salta como antes. `confirm` muestra el resumen y pregunta "¿Arranco?"; en el scheduler solo en la ejecución #1. Todas las sesiones se resuelven ANTES del bucle de keywords (`login_phase`), ya no dentro de él.
- La espera de login sondea con `BotBase.current_page_login_state()` (lee `innerText` de la página actual, **no navega**: navegar borraría lo que el usuario escribe). Solo tras Enter se confirma con `is_logged_in()`, que sí navega al home. La tecla Enter se lee con `select` (POSIX) / `msvcrt` (Windows), sin hilos: un hilo colgado en `input()` se robaría el s/N de `profile.mode: revisar`.
- `BotBase.open_login_page()`: usa `LOGIN_URL` si la subclase lo define; si no, abre `LOGIN_CHECK_URL` y hace clic en el primer link/botón visible con texto de `LOGIN_LINK_TEXTS` ("iniciar sesión", "ingresar"...). Si el link abre pestaña nueva, cambia a ella. Ningún bot define `LOGIN_URL` hoy: las URLs de login no están verificadas.
- Retos anti-bot (`bots/base.py`: `CHALLENGE_TEXTS`/`CHALLENGE_TITLES`/`CHALLENGE_CSS`, `wait_if_challenge`, `ChallengeBlocked`): se detectan y se espera a que el usuario los resuelva a mano; el bot **nunca** hace clic en el reto ni oculta la automatización (decisión explícita). Sin `bot.interactive` o tras `challenge_wait_min` lanza `ChallengeBlocked` y pone `bot.blocked = True`; `search_and_apply` lo atrapa y el bucle de keywords de `run_once` salta el sitio. Verificado 2026-12-21: Indeed muestra Cloudflare "Verificación adicional requerida" incluso en Chrome normal sin automatizar, así que los selectores de Indeed siguen **sin verificar**.
- Computrabajo verificado en vivo (2026-12-21, sin sesión): `CARD_SEL`, título `h2 a.js-o-link`, empresa `[offer-grid-article-company-url]`, `DETAIL_SEL` (≈4 k caracteres de descripción), `[data-apply-link][data-href-offer-apply]`, paginación `span.buildLink[data-path][title=Siguiente]`. El flujo de postulación (`candidato.mx.computrabajo.com/candidate/apply/`) no se pudo ver sin sesión.
- Los prompts de questionary corren dentro de `logs.pause_capture()` para no meter redibujados de pantalla al log.
- `session_dir` solo se usa cuando NO hay `debugger_address` (perfiles persistentes y modo "adjuntarse a navegador abierto" son mutuamente excluyentes).
- `config.yaml` local: límites bajados el 2026-12-20 de 999/999 a `max_postulaciones_dia: 40`, `occ_max_scan_per_keyword: 60`, `controlled_mode: true` (respaldo en `config.yaml.bak-2026-12-20`, gitignored). `controlled_mode` solo decide el tope de escaneo: `true` usa `occ_max_scan_per_keyword`; `false` usa `max(25|30, max_apps*8)`. `validate_config` avisa si algún límite pasa de 100.
- El CSV de postulaciones (`postulaciones.csv`) es la fuente de verdad para la cuota diaria entre corridas del scheduler; si se borra o cambia de ruta, la cuota se resetea de facto.
- `chambaflow/driver.py::log_postulacion()` escribe con header `Fecha, Hora, Sitio, Keyword, Vacante, Empresa, Status` (`Fecha`/`Hora` separados; antes era una sola columna `Fecha` con fecha+hora). Si detecta el header viejo (`Fecha, Sitio, Vacante, Empresa, Status`) migra el archivo in-place (deja `.bak` antes de tocarlo) — `_migrate_legacy_csv()`, se dispara en cada llamada a `log_postulacion()` pero es no-op una vez migrado. `count_postulaciones_hoy()` sigue funcionando igual porque `Fecha` ahora es exactamente `%Y-%m-%d` (antes bastaba con el prefijo).
- `tu_cv.pdf` puede ser un archivo placeholder de texto plano generado automáticamente si no existe — no asumir que siempre es un PDF real al depurar el flujo de subida de CV.
- Mensajes de consola y nombres de variables están en español; identificadores de clase/función en inglés — mantener ese mix (así lo pide `docs/CONTRIBUTING.md`).
- `chambaflow/bots/base.py::WizardApplyMixin._capture_apply_failure_debug` nombra logs/screenshots vía `self.sitio.lower()` (`"computrabajo_apply_failures.log"`, `"indeed_apply_failures.log"`) — si se cambia `sitio` en una subclase, cambian esos nombres de archivo.
- `chambaflow/browser_detect.py` solo detecta binarios instalados (para informar en pantalla vía `print_browser_status()`); NO cambia `config.yaml` ni fuerza el `browser` a usar — es meramente informativo por decisión explícita.
- `chambaflow/cli.py::print_welcome_banner()` elige entre wordmark ASCII completo (86 cols, con fondo de estrellas blancas vía `_render_on_starfield()`) o título compacto "ChambaFlow" según `console.size.width`, porque en terminales angostas (~80 cols, default en muchas consolas Windows) rich envolvía el wordmark carácter por carácter y salía ilegible. Si se edita el ASCII art, revalidar ambos anchos.
- `tests/` (pytest) cubre lógica sin Selenium/red: `RelevanceFilter`, `JobAnalyzer`, `QuestionAnswerer`, `state.py` (incl. escritura atómica y poda), `browser_detect.py`, CSV/`release_driver` en `driver.py`, `validate_config`, `logs.py`, dedupe entre sitios, `PagedSearchMixin` y `diagnose` (con sitios falsos), y `BotBase.is_logged_in()`. Los selectores de cada bot siguen sin test: dependen de DOM real. Para verificarlos usar `chambaflow diagnose` con sesión abierta; `--guardar-html` deja HTML en `diagnostico/` que puede convertirse en fixture (revisar datos personales antes de commitear).

## Comandos útiles

```bash
python -u main.py                          # menú interactivo
python -u main.py --sitios occ,computrabajo # sin menú
python -u main.py --dry-run                 # simula sin postular real (loguea "Simulado" en CSV)
chambaflow config check                     # valida config.yaml
chambaflow diagnose --sitio indeed          # verifica selectores contra la sesión real, sin postular
./scripts/run_occ.sh                        # mac: abre Brave debug + corre OCC
```

## Advertencia

Automatizar postulaciones puede violar Términos de Servicio de estos portales. Proyecto de uso personal/educativo — no diseñado para operación a escala ni evasión activa de detección.
