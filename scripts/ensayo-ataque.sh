#!/usr/bin/env bash
# ==============================================================================
# SignBridge — ensayo del ataque (OWASP Top 10)
#
# Hace contra la app corriendo en local los mismos ataques que se esperan el
# día de la prueba de intrusión, y dice si cada defensa aguantó.
#
#   bash start.sh                      # primero, la app levantada
#   bash scripts/ensayo-ataque.sh      # luego, el ensayo
#
# Variables (opcionales):
#   API=http://localhost:8000  WEB=http://localhost:5173
#   ADMIN_EMAIL=... ADMIN_PASSWORD=...   para probar también la subida de videos
#
# Crea dos usuarios de prueba nuevos en cada corrida (ana-XXXX y luis-XXXX).
# Ojo: hace 10 inicios de sesión fallidos a propósito. Si lo corres dos veces
# seguidas, la segunda puede quedar bloqueada por IP (es la defensa A07
# funcionando): espera 15 minutos o reinicia el backend
# (docker compose restart backend).
#
# Necesita: bash, curl y openssl (vienen con Git Bash en Windows).
# ==============================================================================
set -uo pipefail

API="${API:-http://localhost:8000}"
WEB="${WEB:-http://localhost:5173}"
CLAVE="Ensayo2026!"
SUFIJO="$(date +%s)"
ANA="ana-${SUFIJO}@example.com"
LUIS="luis-${SUFIJO}@example.com"

PASA=0
FALLA=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

ok()    { PASA=$((PASA + 1));  printf '  \033[32m✔ AGUANTÓ\033[0m %s\n' "$1"; }
mal()   { FALLA=$((FALLA + 1)); printf '  \033[31m✘ FALLÓ \033[0m %s  (%s)\n' "$1" "$2"; }
titulo(){ printf '\n\033[1m%s\033[0m\n' "$1"; }

# codigo URL [opciones de curl...] → imprime solo el código HTTP
codigo() { local url="$1"; shift; curl -s -o /dev/null -w '%{http_code}' "$@" "$url"; }
# cabeceras URL → imprime las cabeceras de la respuesta
cabeceras() { curl -s -o /dev/null -D - "$1" | tr -d '\r'; }
# esperar NOMBRE ESPERADO OBTENIDO
esperar() { if [ "$3" = "$2" ]; then ok "$1"; else mal "$1" "esperaba $2, llegó $3"; fi; }

base64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

registrar() {
  curl -s -o /dev/null -w '%{http_code}' -X POST "$API/auth/register" \
    -H 'Content-Type: application/json' \
    -d "{\"first_name\":\"$2\",\"last_name\":\"Ensayo\",\"phone\":\"3001234567\",\"city\":\"Bogotá\",\"address\":\"Calle 1\",\"email\":\"$1\",\"password\":\"$CLAVE\"}"
}
token_de() {
  curl -s -X POST "$API/auth/login" -H 'Content-Type: application/json' \
    -d "{\"email\":\"$1\",\"password\":\"$CLAVE\"}" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p'
}

# ── Antes de empezar ─────────────────────────────────────────────────────────
printf 'Ensayo contra API=%s y WEB=%s\n' "$API" "$WEB"
if [ "$(codigo "$API/health")" != "200" ]; then
  echo "El backend no responde en $API/health. Levanta la app con: bash start.sh"
  exit 1
fi

[ "$(registrar "$ANA" Ana)" = "201" ] || { echo "No se pudo registrar a Ana"; exit 1; }
[ "$(registrar "$LUIS" Luis)" = "201" ] || { echo "No se pudo registrar a Luis"; exit 1; }
# Los tokens se piden ANTES de los intentos fallidos, para no quedar
# bloqueados por IP en medio del ensayo.
T_ANA="$(token_de "$ANA")"
T_LUIS="$(token_de "$LUIS")"
[ -n "$T_ANA" ] && [ -n "$T_LUIS" ] || { echo "No se pudo iniciar sesión (¿IP bloqueada? reinicia el backend)"; exit 1; }
H_ANA="Authorization: Bearer $T_ANA"
H_LUIS="Authorization: Bearer $T_LUIS"

# ── A01 · Control de acceso ──────────────────────────────────────────────────
titulo "A01 · Control de acceso (Luis ataca los datos de Ana)"
TICKET="$(curl -s -X POST "$API/support" -H "$H_ANA" -H 'Content-Type: application/json' \
  -d '{"subject":"Ticket privado de Ana","message":"Esto solo lo ve Ana"}' \
  | sed -n 's/.*"id_support":"\([^"]*\)".*/\1/p')"
esperar "Luis edita el ticket de Ana cambiando el id" 404 \
  "$(codigo "$API/support/$TICKET" -X PUT -H "$H_LUIS" -H 'Content-Type: application/json' -d '{"subject":"Hackeado","message":"x"}')"
esperar "Luis borra el ticket de Ana" 404 "$(codigo "$API/support/$TICKET" -X DELETE -H "$H_LUIS")"
if curl -s "$API/support/my" -H "$H_LUIS" | grep -q "$TICKET"; then
  mal "La lista de tickets de Luis no trae el de Ana" "lo trae"
else
  ok "La lista de tickets de Luis no trae el de Ana"
fi
esperar "Luis (Cliente) entra a /admin/users" 403 "$(codigo "$API/admin/users" -H "$H_LUIS")"
esperar "Sin sesión no se ve el perfil" 401 "$(codigo "$API/auth/me")"

# ── A02 · Sesión en cookie ───────────────────────────────────────────────────
titulo "A02 · Sesión en cookie HttpOnly"
COOKIE="$(curl -s -o /dev/null -D - -X POST "$API/auth/login" -H 'Content-Type: application/json' \
  -d "{\"email\":\"$ANA\",\"password\":\"$CLAVE\"}" | tr -d '\r' | grep -i '^set-cookie: sb_sesion=')"
case "$COOKIE" in *HttpOnly*) ok "La cookie de sesión es HttpOnly" ;; *) mal "La cookie de sesión es HttpOnly" "$COOKIE" ;; esac
case "$COOKIE" in *[Ss]ame[Ss]ite=[Ll]ax*) ok "La cookie de sesión es SameSite=Lax" ;; *) mal "La cookie de sesión es SameSite=Lax" "$COOKIE" ;; esac

# ── A03 · Inyección ──────────────────────────────────────────────────────────
titulo "A03 · Inyección"
R="$(codigo "$API/auth/login" -X POST -H 'Content-Type: application/json' -d "{\"email\":\"' OR 1=1 --\",\"password\":\"x\"}")"
if [ "$R" = "422" ] || [ "$R" = "401" ]; then ok "Inyección SQL en el login ($R, no entra)"; else mal "Inyección SQL en el login" "llegó $R"; fi
esperar "Buscar con comillas y SQL en el historial no rompe nada" 200 \
  "$(codigo "$API/stats/mias/historial?q=%27%3B%20DROP%20TABLE%20%22User%22%3B--" -H "$H_ANA")"
esperar "PDF del historial con etiquetas en la búsqueda" 200 "$(codigo "$API/stats/mias/historial/pdf?q=%3Cscript%3E" -H "$H_ANA")"
esperar "Salirse de /media con ../" 404 "$(codigo "$API/media/../.env" --path-as-is)"

if [ -n "${ADMIN_EMAIL:-}" ] && [ -n "${ADMIN_PASSWORD:-}" ]; then
  T_ADMIN="$(curl -s -X POST "$API/auth/login" -H 'Content-Type: application/json' \
    -d "{\"email\":\"$ADMIN_EMAIL\",\"password\":\"$ADMIN_PASSWORD\"}" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')"
  PALABRA="$(curl -s "$API/dashboard/lexical-units" -H "Authorization: Bearer $T_ADMIN" | sed -n 's/^\[{"id_lexicalunit":"\([^"]*\)".*/\1/p')"
  printf '<html><script>alert(1)</script></html>' > "$TMP/ataque.mp4"
  esperar "Subir un HTML disfrazado de video" 415 \
    "$(codigo "$API/dashboard/lexical-units/$PALABRA/video-file" -X POST -H "Authorization: Bearer $T_ADMIN" -F "file=@$TMP/ataque.mp4;type=video/mp4")"
else
  echo "  (sin ADMIN_EMAIL/ADMIN_PASSWORD: se salta la prueba de subir un HTML disfrazado de video)"
fi

# ── A05 · Configuración ──────────────────────────────────────────────────────
titulo "A05 · Configuración de seguridad"
C_WEB="$(cabeceras "$WEB/")"
for h in Content-Security-Policy X-Frame-Options X-Content-Type-Options Referrer-Policy Permissions-Policy; do
  if printf '%s' "$C_WEB" | grep -qi "^$h:"; then ok "La página manda $h"; else mal "La página manda $h" "no está"; fi
done
if printf '%s' "$C_WEB" | grep -qiE '^server: nginx/[0-9]'; then mal "nginx no dice su versión" "la dice"; else ok "nginx no dice su versión"; fi
esperar "La página no sirve /.env" 404 "$(codigo "$WEB/.env")"
esperar "La página no sirve /.git/config" 404 "$(codigo "$WEB/.git/config")"
C_API="$(cabeceras "$API/health")"
if printf '%s' "$C_API" | grep -qi '^x-frame-options: DENY'; then ok "La API manda X-Frame-Options"; else mal "La API manda X-Frame-Options" "no está"; fi
if printf '%s' "$C_API" | grep -qi '^server:'; then mal "La API no dice qué servidor es" "manda server"; else ok "La API no dice qué servidor es"; fi
esperar "Swagger /docs apagado" 404 "$(codigo "$API/docs")"
esperar "/openapi.json apagado" 404 "$(codigo "$API/openapi.json")"
if curl -s -o /dev/null -D - -H 'Origin: https://sitio-malo.com' "$API/health" | grep -qi '^access-control-allow-origin: https://sitio-malo.com'; then
  mal "CORS no le abre la API a otro sitio" "le responde a sitio-malo.com"
else
  ok "CORS no le abre la API a otro sitio"
fi

# ── A07 · Autenticación ──────────────────────────────────────────────────────
titulo "A07 · Fuerza bruta y tokens falsos"
for _ in 1 2 3 4 5; do codigo "$API/auth/login" -X POST -H 'Content-Type: application/json' \
  -d "{\"email\":\"$ANA\",\"password\":\"Equivocada1!\"}" >/dev/null; done
esperar "6.º intento con contraseña equivocada queda bloqueado" 429 \
  "$(codigo "$API/auth/login" -X POST -H 'Content-Type: application/json' -d "{\"email\":\"$ANA\",\"password\":\"Equivocada1!\"}")"
esperar "Bloqueado, ni la contraseña correcta entra" 429 \
  "$(codigo "$API/auth/login" -X POST -H 'Content-Type: application/json' -d "{\"email\":\"$ANA\",\"password\":\"$CLAVE\"}")"
NADIE="nadie-${SUFIJO}@example.com"
for _ in 1 2 3 4 5; do codigo "$API/auth/login" -X POST -H 'Content-Type: application/json' \
  -d "{\"email\":\"$NADIE\",\"password\":\"Equivocada1!\"}" >/dev/null; done
esperar "Un correo que no existe se bloquea igual (no delata cuáles existen)" 429 \
  "$(codigo "$API/auth/login" -X POST -H 'Content-Type: application/json' -d "{\"email\":\"$NADIE\",\"password\":\"Equivocada1!\"}")"

CAB="$(printf '{"alg":"HS256","typ":"JWT"}' | base64url)"
CUERPO="$(printf '{"sub":"cualquiera","exp":4102444800}' | base64url)"
FIRMA="$(printf '%s.%s' "$CAB" "$CUERPO" | openssl dgst -sha256 -hmac "clave-adivinada" -binary | base64url)"
esperar "Token firmado con otra clave" 401 "$(codigo "$API/auth/me" -H "Authorization: Bearer $CAB.$CUERPO.$FIRMA")"
NONE="$(printf '{"alg":"none","typ":"JWT"}' | base64url)"
esperar "Token sin firma (alg: none)" 401 "$(codigo "$API/auth/me" -H "Authorization: Bearer $NONE.$CUERPO.")"
esperar "Cookie de sesión inventada" 401 "$(codigo "$API/auth/me" -H 'Cookie: sb_sesion=inventada')"

# ── Resultado ────────────────────────────────────────────────────────────────
printf '\n\033[1mResultado: %d aguantaron, %d fallaron\033[0m\n' "$PASA" "$FALLA"
[ "$FALLA" -eq 0 ]
