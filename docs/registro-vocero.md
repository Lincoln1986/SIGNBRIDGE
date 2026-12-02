# Registro del vocero — SignBridge

Ficha 3228973 B

El **vocero** es la persona que, al azar, responde por el equipo sobre una capa
del proyecto. Cualquiera puede ser elegido, así que todos deben poder explicar
el trabajo de los demás, no solo el propio.

## Cómo se prepara

1. Cada PR trae una sección **"Para el vocero"** con 2 o 3 preguntas y su respuesta corta.
2. Antes de cada revisión, el equipo repasa las de esa semana.
3. Después, se anota aquí quién habló, sobre qué y cómo le fue.

## Registro

Durante las semanas S1 a S7 el equipo no llevó registro de vocero: no hubo una
ronda en la que se eligiera a alguien al azar para responder por el equipo. Desde
el ensayo del 26 de noviembre se registra cada vez.

| Semana | Fecha | Vocero | Capa o tema preguntado | Pregunta principal | Resultado (Alto / Medio / Bajo) | Qué reforzar |
|---|---|---|---|---|---|---|
| S1 | — | No se hizo | — | — | — | — |
| S2 | — | No se hizo | — | — | — | — |
| S3 | — | No se hizo | — | — | — | — |
| S4 | — | No se hizo | — | — | — | — |
| S5 | — | No se hizo | — | — | — | — |
| S6 | — | No se hizo | — | — | — | — |
| S7 | — | No se hizo | — | — | — | — |
| Ensayo (26 nov) | 26 nov | _(se elige al azar)_ | | | | |
| Sustentación (27 nov) | 27 nov | _(lo elige el instructor)_ | | | | |

## Preguntas de repaso para la sustentación

Sacadas de las secciones "Para el vocero" de los PR. Cualquiera debe poder responderlas.

| Tema | Pregunta | Respuesta corta |
|---|---|---|
| Pruebas | ¿Qué es el trinquete de cobertura? | El umbral está en el repo y solo sube: un PR que baja la cobertura falla en el CI |
| Pruebas | ¿Cómo sabemos que un test sirve? | Se rompe el código a propósito (mutante) y el test tiene que fallar |
| Pruebas | ¿Para qué un E2E sin simulación? | Prueba frontend, backend y base juntos; así se encontró el defecto del CORS |
| CI | ¿Qué hace el ruleset de `main`? | No deja fusionar sin 1 aprobación y sin los 7 checks en verde |
| CI | ¿Qué es una corrida cancelada en Actions? | Llegó un commit nuevo al mismo PR y se detuvo la vieja: no es una falla |
| BD | ¿Por qué solo Alembic y no SQL manual? | Alembic sabe qué migraciones se aplicaron; un script manual se puede correr dos veces o en otro orden |
| Defectos | ¿Cómo se cierra un defecto? | Issue con severidad → PR con prueba y `closes #N` → se cierra al llegar a `main` |
| Seguridad | ¿Por qué cambiar las claves si el `.env` se borró? | Borrarlo de la rama no lo borra del historial de git |
| Instalación | ¿Por qué los contenedores no corren como root? | Si alguien aprovecha una falla, no queda con permisos de administrador |
| Producto | ¿Por qué el reconocimiento de señas no es completo? | Se acotó al abecedario; las señas completas necesitan un dataset (HU-28, T7) |

## Preguntas de repaso para la prueba de intrusión (2 de diciembre)

Sacadas de los PR de seguridad y de [`owasp-top10.md`](owasp-top10.md). Si el
instructor encuentra algo, el vocero explica qué defensa había y qué se va a
corregir.

| Riesgo | Pregunta | Respuesta corta |
|---|---|---|
| A01 | ¿Qué es IDOR y cómo lo evitan? | Cambiar un id en la URL para ver datos de otro. El backend siempre busca "este id **y** de este usuario"; si no es tuyo, responde 404 |
| A01 | ¿Por qué 404 y no 403? | Con 403 el atacante confirma que el id existe; con 404 no aprende nada |
| A02 | ¿Dónde está el token de sesión? | En una cookie `HttpOnly`: el navegador la manda sola, pero el JavaScript de la página no la puede leer, así que un XSS no la roba |
| A02 | ¿Para qué `SameSite=Lax`? | Para que otro sitio no pueda mandar peticiones a nuestra API con la cookie del usuario (CSRF) |
| A03 | ¿Cómo evitan la inyección SQL? | Todo va por el ORM o con parámetros; nunca se arma la consulta pegando texto del usuario |
| A03 | ¿Qué pasa si suben un HTML como si fuera video? | Se revisan los primeros bytes: un MP4 dice `ftyp`. Si no, 415. Y la extensión sale del tipo, no del nombre |
| A04 / A07 | ¿Qué pasa con 100 contraseñas seguidas? | A la 6.ª el correo queda bloqueado 15 minutos (429), y a los 20 fallos se bloquea la IP |
| A05 | ¿Qué es la Content-Security-Policy? | Le dice al navegador de dónde puede cargar scripts. Aunque se colara uno, no se ejecuta |
| A05 | ¿Por qué apagaron Swagger? | Es un mapa de todas las rutas de la API: útil en local, peligroso en un servidor público |
| A06 | ¿Cómo saben que las librerías no tienen fallas? | El CI corre `pip-audit` y `pnpm audit` en cada PR, sin avisos ignorados |
| A08 | ¿Por qué revisan la huella del modelo de IA? | Es un pickle, y cargar un pickle ejecuta código: si alguien lo cambia, la huella no coincide y no se carga |
| Ensayo | ¿Atacaron ustedes la app antes? | Sí: `scripts/ensayo-ataque.sh` hace 31 ataques y todos aguantaron (ver `ensayo-ataque.md`) |
| Pendiente | ¿Qué les falta? | HTTPS (cuando el SENA nos dé el servidor), alertas automáticas y segundo factor |

### Registro de la prueba de intrusión

| Fecha | Vocero | Qué atacó el instructor | ¿Aguantó? | Qué se corrige |
|---|---|---|---|---|
| 2 dic 2026 | | | | |
