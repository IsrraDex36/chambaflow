# Cómo ejecutar ChambaFlow (Windows y macOS)

Guía paso a paso para correr el bot en cada sistema operativo. Para referencia rápida de comandos ver [`README.md`](../README.md); para el standalone sin Python ver [`BUILD.md`](BUILD.md).

## Requisitos previos (ambos SO)

- Python 3.9+
- Brave o Chrome instalado
- Sesión ya iniciada (a mano, en el navegador normal) en OCC, Computrabajo y/o Indeed

## 1. Instalación

### macOS

```bash
cd chambaflow
python3 -m venv venv
source venv/bin/activate
pip install -e .
```

### Windows (PowerShell)

```powershell
cd chambaflow
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -e .
```

> Si PowerShell bloquea el script de activación (`... no se puede cargar porque la ejecución de scripts está deshabilitada`), corre una vez:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

Ambos casos dejan el comando `chambaflow` disponible dentro del venv (`chambaflow --help`).

## 2. Generar config.yaml

```bash
chambaflow status
```

Crea `config.yaml` en la raíz si no existe (copia de `config/config.example.yaml`). Edítalo: `debugger_address`, `sitios`, `keywords`, `cv_path`.

## 3. Abrir el navegador en modo depuración (CDP)

ChambaFlow **no inicia sesión por ti**: necesita un Brave/Chrome ya abierto con `--remote-debugging-port` y con tu sesión logueada a mano en ese mismo perfil. El puerto debe coincidir con `debugger_address` en `config.yaml` (default `"127.0.0.1:9222"`).

### macOS

```bash
"/Applications/Brave Browser.app/Contents/MacOS/Brave Browser" \
  --remote-debugging-port=9222 \
  --user-data-dir="$(pwd)/session_data_brave" &
```

O usando el script incluido (mismo efecto, además arranca el bot en OCC):

```bash
./scripts/run_occ.sh
```

Para Chrome en vez de Brave, cambia el binario a `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome` y pon `browser: "chrome"` en `config.yaml`.

### Windows (PowerShell)

```powershell
Start-Process -FilePath "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe" `
  -ArgumentList '--remote-debugging-port=9222', "--user-data-dir=$PWD\session_data_brave"
```

Para Chrome: cambia la ruta a `C:\Program Files\Google\Chrome\Application\chrome.exe` y pon `browser: "chrome"` en `config.yaml`.

O usando los scripts incluidos (activan el venv, abren Brave con perfil propio en `session_data_brave_<sitio>/` dentro del proyecto, y corren el bot):

```powershell
.\scripts\run_occ.ps1            # solo OCC
.\scripts\run_computrabajo.ps1   # solo Computrabajo
```

Una vez abierta la ventana: **inicia sesión a mano** en OCC/Computrabajo/Indeed dentro de esa misma ventana, y déjala abierta.

## 4. Correr el bot

Con el venv activado y el navegador de depuración abierto y logueado:

```bash
chambaflow run --dry-run          # corrida de prueba, no postula real (loguea "Simulado" en el CSV)
chambaflow run                    # corrida real
```

Comandos puntuales:

```bash
chambaflow run --sitio occ --dry-run               # un solo sitio
chambaflow run --sitio occ --sitio indeed           # varios sitios (repetible)
chambaflow run --keyword "desarrollador python"     # fuerza keyword, ignora rotación
chambaflow run --config otra_config.yaml            # otro archivo de config
chambaflow status                                   # cuota de hoy vs máxima
chambaflow config show                              # imprime config.yaml
chambaflow config edit                              # abre config.yaml en $EDITOR
```

Sin `--sitio`, aparece un menú interactivo (Espacio para elegir, Enter para confirmar) salvo que `sitios` en `config.yaml` ya defina la lista.

## 5. Detener el bot

`Ctrl+C` en la terminal donde corre `chambaflow run`, y cierra la ventana del navegador de depuración.

Si quedó un proceso colgado:

```bash
pkill -f "chambaflow"       # macOS
taskkill /IM python.exe /F  # Windows (PowerShell) — cuidado: mata TODOS los procesos python.exe
```

## Problemas comunes

| Síntoma | Causa probable |
|---|---|
| `run_once()` aborta antes de crear el driver | `debugger_address` seteado en `config.yaml` pero no hay navegador escuchando en ese puerto — ábrelo primero (paso 3) |
| El bot dice que te desconectaste / salta el sitio | La sesión del sitio expiró en esa ventana; vuelve a loguearte a mano ahí mismo |
| `activate` falla en PowerShell | Política de ejecución de scripts — ver nota en el paso 1 |
| El CV no sube | `cv_path` solo es respaldo; si el sitio reusa el CV ya cargado en tu perfil no hace falta tenerlo en disco |

## Uso responsable

Postular de forma automatizada puede ir contra los Términos de Servicio de OCC, Computrabajo e Indeed. Úsalo bajo tu propio criterio, con tu propia cuenta, y con cuotas razonables (`max_postulaciones_dia`).
