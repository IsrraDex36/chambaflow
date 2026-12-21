# Changelog

## Cambios recientes

- **Retos "no soy un robot"** (`BotBase.wait_if_challenge`): detecta Cloudflare/Turnstile, hCaptcha y reCAPTCHA (título "Un momento…", iframes, textos) al buscar, paginar, revisar sesión y abrir IndeedApply. El bot **no** los resuelve ni intenta evitarlos: avisa y espera hasta `challenge_wait_min` (default 5) a que lo resuelvas en el navegador; sin consola o sin resolver, deja ese sitio por la corrida (`bot.blocked`). Antes dormía 30 s y se rendía. Indeed espera 4–8 s entre vacantes (`JOB_DELAY`).
- **Computrabajo, verificado en vivo**: detecta sesión cerrada por `[data-login-button-desktop]` (el texto "Login" no coincidía y la sesión salía "sin confirmar"); `LOGIN_URL` = `candidato.mx.computrabajo.com/acceso/`; la ubicación ya no toma la calificación de la empresa ("4.0"); las cards marcadas "Postulado" se saltan sin abrirse.

- **Entrada de `chambaflow run` rediseñada** (`chambaflow/ui.py`): menú con los sitios de config ya marcados, panel de resumen (sitios, búsquedas, cuota, modo de análisis, navegador, avisos) con confirmación, pasos numerados (Navegador → Sesiones → Búsqueda) y resumen final por sitio.
- **Espera de inicio de sesión** (`chambaflow/login.py`): si un sitio no tiene sesión, el bot abre su pantalla de login y espera hasta `login_wait_min` (default 10 min). Lo detecta solo leyendo la página actual sin navegar, para no borrar el formulario, o con Enter. Todas las sesiones se resuelven antes de empezar a postular. Antes saltaba el sitio y había que volver a correr el bot.
- **Abre el navegador solo** (`chambaflow/launcher.py`): con `debugger_address` local y sin navegador escuchando, lanza Brave/Chrome con `--remote-debugging-port` y el perfil de `session_dir`, igual que `scripts/run_occ.sh`. `auto_launch_browser: false` vuelve al comportamiento anterior (abortar).

- **Estado sin pérdidas**: `chambaflow_state.yaml` se escribe de forma atómica (temporal + `os.replace`) y se guarda tras cada keyword y en `finally`. Antes solo se guardaba si la corrida terminaba bien: un error o Ctrl+C perdía las firmas de dedupe y el bot podía volver a postular a la misma vacante.
- **No cierra tu navegador**: en modo `debugger_address` el bot ya no llama `driver.quit()` (podía cerrar pestañas o el navegador del usuario); solo detiene chromedriver (`driver.py::release_driver`).
- **Validación de `config.yaml`** (`config.py::validate_config`, comando `chambaflow config check`): errores de tipo, sitios/navegador/`profile.mode`/`english_level` inexistentes, horario del scheduler, `profile.mode: revisar` con scheduler (dejaba colgado el loop). Claves desconocidas avisan con sugerencia (`max_postulacion_dia` → `max_postulaciones_dia`). Un `profile.mode` con typo antes se volvía `auto` en silencio y postulaba. YAML vacío ya no truena.
- **Log persistente**: `logs/chambaflow.log` (2 MB × 5) con todo lo que sale en consola más tracebacks de errores inesperados. Clave opcional `log_dir`.
- **Dedupe en los tres sitios y entre sitios**: la firma título+empresa pasa de `BotOCC` a `BotBase`; postular en OCC evita duplicar la misma vacante en Indeed/Computrabajo. Las firmas viejas se podan al arrancar.
- **`PagedSearchMixin`**: el bucle de búsqueda de Computrabajo e Indeed (copiado en ambos) vive en `bots/base.py` con hooks por sitio. Mismo orden de pasos y selectores.
- **`chambaflow diagnose`**: verifica en solo lectura los selectores de cada sitio contra la sesión real; `--guardar-html` guarda fixtures en `diagnostico/`.
- **Rutas relativas a la carpeta de `config.yaml`**: `run`/`status`/`diagnose` cambian el cwd ahí; lanzar desde otra carpeta ya no dispersa CSV/estado ni reinicia la cuota.
- `except:` pelones en bots → `except Exception` (Ctrl+C ya corta siempre).

- **`pyproject.toml` como única fuente de versiones pineadas**: `requirements.txt` se elimina (duplicaba las mismas versiones a mano). CI (`.github/workflows/tests.yml`) y docs (`CONTRIBUTING.md`, `README_OCC.md`) ahora instalan con `pip install -e ".[dev]"` (el extra `dev` trae `pytest`).

- **CLI instalable con Typer** (`chambaflow/cli.py`, reemplaza `argparse`): entry point `chambaflow` vía `pyproject.toml` (`pip install -e .`). Comandos `run` (`--sitio` repetible, `--dry-run`, `--keyword` para forzar una búsqueda puntual sin tocar la rotación), `status` (cuota + última postulación), `config show`/`config edit`. `--dry-run` usa `postulaciones_dryrun.csv` en vez del CSV real por default (salvo `--config` explícito), y avisa en consola si de todos modos va a usar un navegador real ya conectado por `debugger_address`.

- **`requirements.txt` con versiones fijadas** (`==`): antes sin pines, un update de Selenium/rich/etc podía romper algo sin aviso. Fijado a las versiones probadas contra la suite de tests en un venv limpio (`selenium==4.36.0`, `webdriver-manager==4.1.2`, `pyyaml==6.0.3`, `fake-useragent==2.2.0`, `questionary==2.1.1`, `pyfiglet==1.0.4`, `rich==15.0.0`, `pytest==8.4.2`).

- **Limpieza automática de `screenshots/`**: `chambaflow/driver.py::cleanup_old_screenshots()` borra las capturas `.png` de más de `screenshots_retention_days` días (default 30) al arrancar cada corrida; nunca toca los `.log` de fallos. Antes crecía sin límite en corridas largas con scheduler.
- **`config/config.example.yaml`**: agrega bloque `indeed_filter` de ejemplo (comentado, con el sub-bloque `contact` de Indeed) y documenta `screenshots_retention_days`.
- **`docs/README_OCC.md`**: el comando de "detener procesos" tenía una ruta hardcodeada de otro usuario (`PRUEBAS-PY\bot`) que no aplicaba a nadie más — ahora es genérico.

- **CI con GitHub Actions** (`.github/workflows/tests.yml`): corre `pyflakes` y la suite de `pytest` en cada push/PR a `main`, en Python 3.9 y 3.12. Badge de estado en el README.

- **`config.yaml` se autogenera desde la plantilla si falta.** `chambaflow/config.py::ensure_config_exists()` copia `config/config.example.yaml` a `config.yaml` (o a `--config` que se haya pasado) la primera vez que no existe, y avisa en consola. No pisa nunca un `config.yaml` ya existente.

- **Fix: ya no se genera un `tu_cv.pdf` falso.** `run_once()` creaba en silencio un archivo de texto plano ("Fake CV content") si `cv_path` no existía, y en una corrida real ese texto se hubiera subido como CV a vacantes reales. Ahora solo advierte en consola que falta el CV y que ese paso va a fallar; no crea nada.

- **Suite de tests (`tests/`, pytest)**: 38 tests sobre la lógica pura del proyecto — `RelevanceFilter`, rotación de keywords y cuota diaria (`state.py`), detección de SO/navegador (`browser_detect.py`), migración de `postulaciones.csv` y `BotBase.is_logged_in()` (con un `FakeDriver`, sin navegador real). Los bots por sitio quedan sin test: dependen de DOM real logueado. `pytest` agregado a `requirements.txt`; sección de tests en `docs/CONTRIBUTING.md`.

- **Rediseño de `postulaciones.csv`**: header nuevo `Fecha, Hora, Sitio, Keyword, Vacante, Empresa, Status` (antes `Fecha` mezclaba fecha+hora y no existía `Keyword`). El keyword de búsqueda que produjo cada postulación ahora queda registrado. `log_postulacion()` migra automáticamente cualquier CSV con el header viejo (deja un `.bak` antes de tocarlo); `count_postulaciones_hoy()` sigue funcionando igual.

- **README reescrito**: mecanismo interno explicado con detalle real (por qué se conecta al navegador en vez de headless, algoritmo exacto del filtro de relevancia, dedupe, cuota, para qué sirve `screenshots/`, scheduler). Incluye Indeed (antes ausente del título y de la tabla de sitios soportados). Badge de Python corregido a 3.9+ (antes decía 3.10+, incorrecto tras el fix de `Optional[]`).

- **Reestructura a paquete `chambaflow/`**: los `cv_bot_*.py` sueltos en la raíz pasan a `chambaflow/bots/`; `utils.py`/`search_session.py` a `chambaflow/driver.py`/`chambaflow/state.py`; scripts a `scripts/`; docs a `docs/`; `config.example copy.yaml` renombrado a `config/config.example.yaml`. `main.py` queda como wrapper delgado.
  - Nuevo `chambaflow/filters.py` (`RelevanceFilter`): el filtro de relevancia por título (antes triplicado en cada `cv_bot_*.py`) ahora vive en un solo lugar. Efecto colateral: el fix de exclusión por palabra completa (evita que `java` excluya `javascript`, ya aplicado solo a OCC) ahora también cubre Computrabajo e Indeed.
  - Nuevo `chambaflow/bots/base.py` (`BotBase` + `WizardApplyMixin`): elimina ~17 métodos casi idénticos duplicados entre `BotComputrabajo` y `BotIndeed` (helpers de formulario, botones continuar/enviar, captura de debug en fallos).
  - Nuevo `chambaflow/browser_detect.py`: detecta SO (mac/Windows/Linux) y rutas de Brave/Chrome instaladas, agregando soporte real para Chrome en mac y para Linux (antes ausente en ambos). La pantalla de bienvenida muestra "Sistema: X | Navegadores detectados: ..." sin tocar `config.yaml`.
  - `BotBase.is_logged_in()`: heurística de texto de página por sitio (`LOGGED_IN_SIGNALS`/`LOGGED_OUT_SIGNALS`). `run_once()` salta un sitio completo si detecta que no hay sesión iniciada, en vez de scrapear una pantalla de login en bucle.
  - Banner de bienvenida rediseñado: wordmark con fondo de estrellas blancas (`_render_on_starfield()`), con fallback a título compacto en terminales angostas (~80 cols) donde antes se rompía carácter por carácter. Versión a v2.0, tagline con los 3 sitios soportados.
  - Menú de sitios: se quitó el listado numerado manual que duplicaba lo que ya renderiza `questionary.checkbox`; instrucciones más claras sobre el fallback a `config.yaml`.

- **Filtro de relevancia desde `config.yaml`**: El bloque `occ_filter` permite definir sin tocar código qué vacantes se aceptan o descartan.
  - `exclude_terms`: textos que excluyen el título (ej. Java, Spring Boot).
  - `exclude_regex`: patrones regex para exclusiones.
  - `include_tech_terms`: tecnologías que sí te interesan (React, TypeScript, etc.).
  - `keyword_ignore_tokens`: palabras que se ignoran al comparar con la keyword.
- **Paginación OCC**: El bot recorre todas las páginas de resultados por keyword (no solo la primera).
- **Modal de conocimientos**: Espera explícita a que el modal se cierre, re-llenado si el botón no se habilita, fallback para cerrar con X/overlay, y consideración de éxito si la vacante ya figura como postulada aunque el modal no desaparezca.
- **Documentación**: README y README_OCC actualizados con instrucciones y uso de `occ_filter`.
