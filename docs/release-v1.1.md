# Versión v1.1 — SignBridge

Ficha 3228973 B · Release `develop → main` del 1 de diciembre de 2026.

La v1.0-t6 (25 de noviembre) cerró el trimestre. La v1.1 hace dos cosas:

1. **Pone el repositorio al día con el proyecto local**, que tenía funciones
   que nunca se habían subido.
2. **Prepara la app para la prueba de intrusión** del 2 de diciembre, riesgo
   por riesgo del OWASP Top 10.

## Funciones nuevas

| Función | Qué hace | PR |
|---|---|---|
| Historial de traducciones | Ya carga (llamaba rutas que no existían). Buscar por palabra, borrar, exportar a PDF y la palabra deletreada en Seña a Texto | #79 |
| Modelo de IA del abecedario | SVM entrenado con el dataset LSC70 (91.5 % con personas nuevas). Si no se puede usar, vuelve a las reglas | #84 |
| Videos en el contenedor | 25 videos en la imagen y el vocabulario cargado por migración. El admin sube videos (volumen de Docker) | #83 |
| Eliminar cuenta (HU-21) | Desde *Mi panel*, con contraseña y la palabra ELIMINAR | #85 |
| `start.sh` | Levanta todo con un comando y genera la `SECRET_KEY` | #81 |

## Seguridad (OWASP Top 10)

| Riesgo | Qué se hizo | PR |
|---|---|---|
| A01 | 24 pruebas de que ningún usuario llega a datos de otro | #86 |
| A02 | Sesión en cookie `HttpOnly` y `SameSite=Lax`; el token ya no va en `localStorage` | #82 |
| A03 | Subida de videos segura (tipo, primeros bytes, UUID, 100 MB); PDF escapado | #83, #79 |
| A04 / A07 | Límite de intentos en el login y al eliminar la cuenta | #78, #85 |
| A05 | Cabeceras de seguridad en nginx y en la API; Swagger apagado en Docker | #80 |
| A06 | MediaPipe 1.x: `pip-audit` sin avisos ignorados | `feature/mediapipe-1x` |
| A08 | El modelo de IA solo se carga si su SHA-256 coincide | #84 |

Resumen completo: [`owasp-top10.md`](owasp-top10.md). Ensayo del ataque:
[`ensayo-ataque.md`](ensayo-ataque.md).

## Cambios que afectan la instalación

- **Base de datos:** hay una migración nueva (`c4f1a8e2d930`) que carga el vocabulario. En una instalación que ya existía se aplica sola al arrancar; para empezar de cero: `bash start.sh --limpio`.
- **`.env`:** variables nuevas, todas con valor por defecto (`LOGIN_*`, `COOKIE_*`, `DOCS_HABILITADOS`). No hace falta tocar el `.env` que ya existe.
- **Swagger:** apagado en Docker. Para verlo en local: `DOCS_HABILITADOS=true` en el `.env`.
- **Sesiones:** quien tenía la sesión abierta con la versión anterior tiene que volver a iniciar sesión (el token ya no está en el navegador).
- **Modelo de manos:** `Backend-SignBridge/app/ml/hand_landmarker.task` debe estar en el repositorio para que Seña a Texto detecte manos.

## Pruebas al cerrar la versión

| Qué | Resultado |
|---|---|
| Backend (pytest) | Cobertura ≥ 90 % (umbral 88 %) |
| Frontend (Vitest) | 357 pruebas; umbrales del trinquete cumplidos |
| E2E simulados / reales | 18 / 2 |
| Newman | 28 validaciones, 0 fallidas |
| `pip-audit` / `pnpm audit` | Sin avisos, sin ignores |
| Ensayo del ataque | Ver [`ensayo-ataque.md`](ensayo-ataque.md) |

## Lo que queda para después del ataque

- Juego del abecedario (`/juego`) del proyecto local.
- Despliegue con HTTPS en el servidor del SENA (pedido, en espera).
