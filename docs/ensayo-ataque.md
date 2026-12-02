# Ensayo del ataque — SignBridge

Ficha 3228973 B · 1 de diciembre de 2026, un día antes de la prueba de intrusión.

Antes de que el instructor ataque la app, el equipo la ataca primero con
`scripts/ensayo-ataque.sh`. El script hace los mismos ataques del
[OWASP Top 10](owasp-top10.md) contra la app corriendo en local y dice, por
cada uno, si la defensa **aguantó** o **falló**.

## Cómo se corre

```bash
bash start.sh                      # la app levantada con Docker
bash scripts/ensayo-ataque.sh      # el ensayo (1 o 2 minutos)
```

Para probar también la subida de un archivo falso como video, hace falta una
cuenta de administrador:

```bash
ADMIN_EMAIL=admin@correo.com ADMIN_PASSWORD='...' bash scripts/ensayo-ataque.sh
```

- Funciona en Linux, Mac y Windows con Git Bash (usa `curl` y `openssl`).
- Crea dos usuarios nuevos en cada corrida: `ana-<número>@example.com` (la víctima) y `luis-<número>@example.com` (el atacante).
- Hace 10 inicios de sesión fallidos **a propósito**. Si se corre dos veces seguidas, la tercera puede quedar bloqueada por IP: es la defensa A07 funcionando. Se espera 15 minutos o se reinicia el backend (`docker compose restart backend`).
- Termina con `Resultado: N aguantaron, M fallaron`. Si algo falla, el script sale con error.

## Qué ataca

| Riesgo | Ataque | Qué debe pasar |
|---|---|---|
| A01 | Luis edita y borra el ticket de Ana cambiando el id en la URL | 404, y el ticket de Ana sigue igual |
| A01 | Luis busca el ticket de Ana en su propia lista | No aparece |
| A01 | Luis (Cliente) entra a `/admin/users` | 403 |
| A01 | Pedir el perfil sin sesión | 401 |
| A02 | Revisar la cookie que deja el login | `HttpOnly` y `SameSite=Lax` |
| A03 | Inyección SQL en el correo del login (`' OR 1=1 --`) | 422 o 401, nunca entra |
| A03 | Buscar `'; DROP TABLE "User";--` en el historial | 200 y no pasa nada |
| A03 | Pedir el PDF del historial buscando `<script>` | 200, el PDF sale bien |
| A03 | Salirse de `/media` con `../.env` | 404 |
| A03 | Subir un HTML con tipo `video/mp4` (solo con cuenta admin) | 415 |
| A05 | Revisar las cabeceras de la página | CSP, `X-Frame-Options`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |
| A05 | Ver la versión de nginx, `/.env` y `/.git/config` | No dice la versión; 404 |
| A05 | Revisar las cabeceras de la API | `X-Frame-Options` y sin cabecera `server` |
| A05 | Abrir Swagger (`/docs`) y `/openapi.json` | 404 |
| A05 | Pedir la API desde otro sitio (CORS) | No le responde a `sitio-malo.com` |
| A07 | 6 contraseñas equivocadas seguidas | 429 al 6.º intento |
| A07 | Con el correo bloqueado, la contraseña correcta | 429: tampoco entra |
| A07 | 6 intentos con un correo que no existe | 429 igual: no delata qué correos existen |
| A07 | Token firmado con otra clave, sin firma (`alg: none`) o cookie inventada | 401 |

## Resultado del ensayo

| Fecha | Quién lo corrió | Versión (commit) | Aguantaron | Fallaron | Observaciones |
|---|---|---|:-:|:-:|---|
| 1 dic 2026 | | | | | |

En el entorno de pruebas de Claude, con el backend y nginx de este commit, el
resultado fue **31 aguantaron, 0 fallaron** (con cuenta de administrador).

## Qué NO cubre el script

- **HTTPS**: todavía no hay servidor; todo va por HTTP en local.
- **XSS en el navegador**: el script no abre un navegador. Lo cubren las pruebas del frontend y la CSP.
- **Ataques que necesitan otra máquina en la red** (sniffing, etc.).
