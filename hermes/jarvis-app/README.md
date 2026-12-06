# JARVIS PTT (app web para Android)

Acceso fijo al puente JARVIS (`https://<IP>:3443`) como PWA.

## Uso en Android (Chrome)
1. Abra la URL que da `phone bridge` (lleva `?k=<token>`).
2. Menú (⋮) → **Añadir a pantalla de inicio** → *Crear*.
3. Pulse el botón grande y mantenga para hablar; suelte para enviar.

## Regenerar con la IP/token actuales
El `index.html` lee `?k=` de la URL, así que basta con abrir la URL nueva.
Si quiere incrustar el token (no recomendado), edite `index.html` y ponga el valor en `const K`.

## Limitaciones
- Certificado autofirmado: el navegador avisará; acepte continuar.
- La IP cambia con DHCP: vuelva a abrir la URL de `phone bridge`.
- Requiere HTTPS y permiso de micrófono en el navegador.