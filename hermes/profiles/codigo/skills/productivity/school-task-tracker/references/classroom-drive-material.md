# Extraer materiales de Drive de un courseWork de Classroom

Cuando Classroom tiene `materials` con `driveFile`, baja el archivo directamente con la API de Drive en vez de depender del MCP de gdrive (que puede caer sin aviso).

## Pasos

1. Lista el courseWork: `classroom.py coursework <courseId>`. Cada entrada trae `materials[].driveFile.id` y `.title`.
2. Renueva el token OAuth: POST `https://oauth2.googleapis.com/token` con `grant_type=refresh_token`, `client_id`, `client_secret`, `refresh_token` de `~/.config/mcp-google-gmail/credentials.json`.
3. Descarga cada archivo: `GET https://www.googleapis.com/drive/v3/files/<id>?alt=media` con header `Authorization: Bearer <access_token>`. Guarda con extensión `.docx`.
4. Extrae texto: `read_file` lee `.docx` automáticamente; usa `genoffice`/`microsoft-office` para otros formatos.
5. No adivines el enunciado por el título: lee el `description` y los materiales adjuntos del courseWork.

## Pitfalls

- **MCP de gdrive caído:** si `mcp__gdrive__get_file` falla 3 veces, no reintentes; usa el token OAuth + `urllib.request` directo como se muestra arriba.
- **Estado CREATED ≠ entregado:** en `studentSubmissions`, solo `TURNED_IN` cuenta como hecha. `CREATED` está pendiente aunque el alumno crea que lo subió.
- **Nunca entregues sin pedido explícito:** no toques `studentSubmissions` a menos que el usuario diga «entrega».
