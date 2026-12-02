# Syncronify

Panel interno para gestionar playlists de Spotify: agregar canciones en una posición exacta, reposicionar, programar tareas y revisar logs. Backend en FastAPI, base de datos PostgreSQL, despliegue en Vercel.

## Puesta en marcha en Vercel (paso a paso)

### 1. Base de datos

Crea una base PostgreSQL. La forma más simple es desde Vercel: **Storage → Create Database → Neon (Postgres)** y conéctala al proyecto. Vercel agrega la variable `DATABASE_URL` (o `POSTGRES_URL`) automáticamente.

Si la variable se llama `POSTGRES_URL` y no `DATABASE_URL`, crea `DATABASE_URL` con el mismo valor.

No necesitas crear tablas: la app las crea sola la primera vez.

### 2. Variables de entorno

En Vercel: **Settings → Environment Variables**. Agrega:

| Variable | Valor |
|---|---|
| `DATABASE_URL` | Cadena de conexión de PostgreSQL |
| `SECRET_KEY` | Cadena larga aleatoria (ver abajo) |
| `SPOTIFY_CLIENT_ID` | De tu app en el dashboard de Spotify |
| `SPOTIFY_CLIENT_SECRET` | De tu app en el dashboard de Spotify |
| `CRON_SECRET` | Otra cadena larga aleatoria |

Para generar las cadenas aleatorias:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

El resto de variables son opcionales (ver `.env.example`).

### 3. Desplegar

Sube la carpeta completa a GitHub e impórtala en Vercel, o vuelve a desplegar si ya estaba conectada. Vercel lee `vercel.json` y `api/index.py`; no hace falta configurar nada más.

### 4. Comprobar

Abre `https://TU-APP.vercel.app/api/health`. Debes ver algo así:

```json
{"ok": true, "database": "ok", "spotify_configurado": true, "registro_abierto": true, "cron_configurado": true}
```

Si `database` muestra un error, revisa `DATABASE_URL`.

### 5. Crear tu cuenta

Entra a `https://TU-APP.vercel.app/registro`. **El primer usuario que se registra queda como administrador**; los siguientes entran como usuarios normales. También hay un enlace "Regístrate" en la pantalla de inicio de sesión.

### 6. Vincular Spotify

1. En la app, ve a **Configuración** (engranaje). Ahí aparece la URL de redirección exacta, por ejemplo `https://TU-APP.vercel.app/api/spotify/callback`.
2. En https://developer.spotify.com/dashboard → tu app → **Settings → Redirect URIs**, pega esa URL y guarda.
3. Vuelve a la app y pulsa **Vincular Spotify**.
4. Ve a **Importar playlists desde Spotify**.

## Tareas programadas

- `vercel.json` define un cron que llama a `/api/cron/run-tasks` una vez al día (12:00 UTC, 8:00 en Caracas). Vercel envía `CRON_SECRET` automáticamente; sin esa variable el cron no se ejecuta.
- En el plan Hobby de Vercel los crons solo pueden correr una vez al día. Si tienes plan Pro y quieres más frecuencia, cambia `schedule` en `vercel.json` (por ejemplo `0 * * * *` para cada hora). La app igualmente respeta el intervalo configurado en Configuración.
- En cualquier momento puedes pulsar **Sincronizar ahora** en la pantalla de tareas.
- Cada ejecución procesa hasta 50 tareas (`TASKS_PER_RUN`) para no superar el tiempo máximo de Vercel. Si quedan más, se procesan en la siguiente ejecución o con otro clic.

## Funciones

- **Lista de playlists** con filtro por género y búsqueda.
- **Editar playlist:** ver canciones en orden, asignar géneros, sincronizar con Spotify.
- **Agregar múltiple:** arma un lote de canciones buscando en el catálogo, pegando una URL o con **Agregar desde links** (acepta enlaces de canciones y de playlists, uno por línea).
- **Playlists de destino con posición:** para cada playlist de destino ves sus canciones y eliges dónde entra el lote (al final o antes de una canción concreta).
- **Posicionar múltiple:** mueve canciones a una posición nueva.
- **Tareas:** pendientes, ejecutadas y con error, con reintentos automáticos (hasta 3).
- **Logs:** todo queda registrado, filtrable por mes y nivel.
- **Configuración:** usuarios (solo administradores), intervalo de sincronización y vinculación de Spotify.

## Estructura

```
syncronify/
├── api/index.py             # Entrada para Vercel
├── vercel.json              # Rutas, cron y empaquetado para Vercel
├── app/
│   ├── main.py              # App FastAPI
│   ├── config.py            # Variables de entorno
│   ├── db.py / models.py    # Base de datos y tablas
│   ├── urls.py              # URL pública y redirección de Spotify
│   ├── spotify.py           # Cliente de la API de Spotify
│   ├── routers/             # Endpoints (auth, playlists, tareas, logs, cron...)
│   ├── services/            # Lógica (importación, tareas, programador, links)
│   └── static/              # index.html (app) y registro.html
├── worker.py                # Ejecución de tareas desde terminal o Render
├── create_user.py           # Crear usuarios desde terminal (opcional)
├── init_db.py               # Crear tablas manualmente (opcional)
├── render.yaml              # Despliegue alternativo en Render
└── requirements.txt
```

## Ejecutar en local (opcional)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # y completa los valores
uvicorn app.main:app --reload
```

Abre http://localhost:8000/registro. Para Spotify en local, registra también `http://127.0.0.1:8000/api/spotify/callback` en el dashboard y entra por `http://127.0.0.1:8000` (Spotify ya no acepta `localhost` en las URLs de redirección).

## Problemas frecuentes

- **Página en blanco o 404:** confirma que `vercel.json` y `api/index.py` están en la raíz del repositorio y revisa los logs de la función en Vercel.
- **"Error de base de datos":** `DATABASE_URL` falta o es incorrecta. Revisa `/api/health`.
- **Spotify dice "INVALID_CLIENT: Invalid redirect URI":** la URL en el dashboard no coincide exactamente con la que muestra Configuración.
- **Spotify da 404 al leer playlists:** define `SPOTIFY_ITEMS_SEGMENT=tracks`.
- **Se cierra la sesión al cambiar de despliegue:** cada despliegue de prueba de Vercel tiene su propia dirección; usa siempre el dominio de producción.

## Seguridad

- El registro está abierto mientras `ALLOW_REGISTRATION=true`. Cualquier persona registrada puede ver el catálogo y los logs y crear tareas. Cuando ya tengas a tu equipo, ponlo en `false`; el administrador puede seguir creando usuarios desde Configuración.
- No subas `.env` a GitHub (ya está en `.gitignore`).
