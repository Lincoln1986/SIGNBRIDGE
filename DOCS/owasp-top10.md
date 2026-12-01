# OWASP Top 10 — SignBridge

Ficha 3228973 B · Revisión de seguridad antes de la prueba de intrusión del
2 de diciembre de 2026.

Se usa la edición **2021** del OWASP Top 10, que es la que nombran los PR. Por
cada riesgo: qué podía pasar en SignBridge, qué se hizo, dónde quedó y qué
prueba lo demuestra. Al final, lo que **todavía falta**, dicho sin adornos.

## Resumen

| # | Riesgo | Estado |
|---|---|---|
| A01 | Control de acceso roto | ✅ Cubierto |
| A02 | Fallas criptográficas | 🟡 Cubierto en local; falta HTTPS |
| A03 | Inyección (SQL, XSS) | ✅ Cubierto |
| A04 | Diseño inseguro | ✅ Cubierto |
| A05 | Configuración de seguridad incorrecta | ✅ Cubierto |
| A06 | Componentes vulnerables y desactualizados | ✅ Cubierto |
| A07 | Fallas de identificación y autenticación | ✅ Cubierto |
| A08 | Fallas de integridad de software y datos | ✅ Cubierto |
| A09 | Fallas de registro y monitoreo | 🟡 Parcial |
| A10 | Falsificación de solicitudes del lado del servidor (SSRF) | ✅ No aplica |

---

## A01 · Control de acceso roto

**Riesgo:** un usuario cambia un id en la URL y ve, edita o borra datos de otro
(IDOR), o un Cliente entra a rutas de administrador.

**Qué se hizo:**
- Toda consulta de datos propios filtra por el usuario del token, no por lo que llega en la URL.
- Si el dato es de otro, la respuesta es **404**, no 403: el atacante ni siquiera confirma que el id existe.
- Cada ruta de admin o soporte tiene su guardia de rol.
- Registrarse enviando `id_role` o `role` en el cuerpo no da ese rol: el esquema los ignora.

**Pruebas:** `tests/test_owasp_a01_acceso.py` (Ana y Luis: Luis intenta tocar tickets, favoritos, notificaciones, historial, valoraciones y mensajes de Ana), `tests/test_api_seguridad.py`, `tests/test_access_control.py`.

## A02 · Fallas criptográficas

**Riesgo:** robar el token de sesión o las contraseñas.

**Qué se hizo:**
- Contraseñas con **bcrypt**; nunca se guardan ni se devuelven en claro.
- El token (JWT) viaja en una cookie **`HttpOnly`** y **`SameSite=Lax`**: el JavaScript de la página no la puede leer. Ya no se guarda en `localStorage`. (PR #82)
- Cada instalación genera su propia `SECRET_KEY` (`start.sh`) y el `.env` nunca se sube. (PR #81)
- La cookie se marca `Secure` con `COOKIE_SECURE=true` cuando haya HTTPS.

**Pruebas:** `tests/test_sesion_cookie.py`, `src/context/AuthContext.test.tsx`, E2E real `e2e/real/flujo-real.spec.ts` (la cookie es `HttpOnly` y `document.cookie` no la ve).

**Falta:** HTTPS. Hoy todo corre en local por HTTP; queda para el despliegue en el servidor del SENA.

## A03 · Inyección

**Riesgo:** inyección SQL, scripts en la página (XSS) o archivos maliciosos.

**Qué se hizo:**
- SQL siempre con el ORM o con parámetros (`:texto`), nunca armando el texto de la consulta.
- React escapa el texto que muestra; no se usa HTML del usuario.
- `Content-Security-Policy` en nginx: aunque se colara un `<script>`, el navegador no lo ejecuta. (PR #80)
- El PDF del historial escapa la búsqueda y el nombre: `?q=<b>` daba error 500 y ya no. (PR #79)
- Subida de videos: solo MP4, WebM y MOV; la extensión sale del tipo, no del nombre; se revisan los primeros bytes; nombre en disco UUID; máximo 100 MB. (PR #83)

**Pruebas:** `tests/test_videos_locales.py` (un HTML disfrazado de MP4 da 415), `tests/test_historial_completo.py` (PDF con `<b>`).

## A04 · Diseño inseguro

**Riesgo:** reglas del negocio que un atacante puede aprovechar aunque el código no tenga errores.

**Qué se hizo:**
- Límite de intentos de inicio de sesión: 5 fallos por correo y 20 por IP bloquean 15 minutos, con `429` y `Retry-After`. (PR #78)
- Eliminar la cuenta pide la contraseña, cuenta en el mismo límite y no deja eliminar al **último administrador**. (rama `feature/eliminar-cuenta`)
- Un voto por usuario y palabra, también en la base con un índice único. (#45)

**Pruebas:** `tests/test_limite_intentos_login.py`, `tests/test_eliminar_cuenta.py`, `tests/test_voto_unico_palabra.py`.

## A05 · Configuración de seguridad incorrecta

**Riesgo:** dejar abierto lo que en producción debe estar cerrado.

**Qué se hizo:** (PR #80)
- Cabeceras en nginx y en la API: `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`.
- Swagger (`/docs`, `/redoc`, `/openapi.json`) apagado en Docker (`DOCS_HABILITADOS=false`).
- nginx no dice su versión y no sirve archivos ocultos (`/.env`, `/.git` → 404); uvicorn no manda la cabecera `server`.
- Contenedores sin usuario root; la base de datos en una red interna sin salida a internet.

**Pruebas:** `tests/test_cabeceras_seguridad.py`.

## A06 · Componentes vulnerables y desactualizados

**Riesgo:** usar librerías con fallas conocidas.

**Qué se hizo:**
- El CI corre `pnpm audit` y `pip-audit` en cada PR.
- `python-jose` se cambió por `PyJWT`. (#20)
- MediaPipe pasó a la versión 1.x, que ya no depende de protobuf: **`pip-audit` queda sin ningún aviso ignorado**. (rama `feature/mediapipe-1x`)

**Pruebas:** job *Security Audit* del CI; `tests/test_mediapipe_manos.py`.

## A07 · Fallas de identificación y autenticación

**Riesgo:** adivinar contraseñas, reutilizar tokens o entrar con cuentas desactivadas.

**Qué se hizo:**
- Contraseñas fuertes (8 caracteres, mayúscula, minúscula, número y símbolo).
- Límite de intentos en el login y al eliminar la cuenta. (PR #78)
- El token vence en 60 minutos; `POST /auth/logout` borra la cookie. (PR #82)
- Un token firmado con otra clave, sin firma (`alg: none`), modificado o vencido da 401.
- El token de recuperar contraseña no sirve para entrar.
- Una cuenta desactivada o eliminada no puede usar la API.

**Pruebas:** `tests/test_owasp_a01_acceso.py` (tokens falsificados), `tests/test_sesion_cookie.py`, `tests/test_security.py`.

## A08 · Fallas de integridad de software y datos

**Riesgo:** ejecutar código o datos que alguien cambió.

**Qué se hizo:**
- El modelo de IA del abecedario es un *pickle*, y cargar un pickle ejecuta código: solo se carga si su **SHA-256** es el esperado. (PR #84)
- Las dependencias se instalan con versiones exactas (`uv.lock` y `pnpm-lock.yaml`, con `--frozen`).
- Nada entra a `develop` o `main` sin PR, revisión y los 7 checks en verde.

**Pruebas:** `tests/test_abecedario_modelo.py` (un modelo cambiado no se carga).

## A09 · Fallas de registro y monitoreo

**Riesgo:** que pase un ataque y nadie se entere.

**Qué se hizo:**
- Cada inicio de sesión exitoso, con contraseña equivocada o de una cuenta desactivada queda en `AccessLog`.
- Los errores internos quedan en `SystemErrorLog` y en el log del servidor; al usuario solo le llega "Error interno del servidor", sin detalles.

**Falta:** alertas automáticas (por ejemplo, avisar cuando hay muchos bloqueos seguidos) y guardar los logs fuera del contenedor.

## A10 · SSRF

**Riesgo:** que el servidor haga peticiones a direcciones que elige el atacante.

**Por qué no aplica:** el backend nunca descarga nada de una URL que mande un usuario. Los enlaces de video (YouTube) solo se guardan, y quien los abre es el navegador.

---

## Lo que falta (conocido)

| Pendiente | Por qué | Cuándo |
|---|---|---|
| HTTPS | Sin él, la cookie y las contraseñas viajan sin cifrar en la red | Al desplegar en el servidor del SENA |
| Contadores del límite en memoria | Se reinician si se reinicia el backend; con varios servidores harían falta en Redis | Si se escala |
| Alertas de seguridad | Hoy hay registros, pero nadie recibe un aviso | T7 |
| Segundo factor (2FA) | Una contraseña robada basta para entrar | T7 |
