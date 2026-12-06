# telegram-commands

Comandos de diagnóstico para el gateway de Hermes (Telegram). **Solo lectura**:
no envían mensajes, no corren en segundo plano y no tocan `~/.hermes/config.yaml`.

| Comando      | Qué muestra                                                        |
|--------------|--------------------------------------------------------------------|
| `/status`    | Estado de los servicios systemd del usuario + modelo configurado.  |
| `/modelo`    | Modelo activo (config) y modelo vivo del router local (`:8004`).   |
| `/telefono`  | Estado de ADB: dispositivos conectados (o ninguno).                |

## Por qué existe

El gateway atiende Telegram y conviene tener comandos útiles sin tocar la
configuración raíz. Sigue el mismo patrón que `free-rotator`
(`ctx.register_command(name, handler, description, args_hint)`), sin
dependencias nuevas: solo stdlib y binarios ya presentes (`systemctl`, `adb`).

## Archivos

- `__init__.py` — handlers + `register(ctx)`.
- `plugin.yaml` — metadatos y `provides_commands`.

## Activación

Este plugin **no** se activa solo: hay que añadirlo a `plugins.enabled` en
`~/.hermes/config.yaml`. Snippet exacto (añadir la entrada `telegram-commands`
a la lista existente, sin borrar las demás):

```yaml
plugins:
  enabled:
    # ... plugins que ya tengas ...
    - telegram-commands
```

Si `plugins.enabled` ya existe con otros nombres, solo agrega la línea
`- telegram-commands`. Si no existe el bloque, créalo con esas dos líneas.

> No se ha editado `config.yaml` a propósito: el cambio queda a tu decisión.

## Cómo probarlo (después de activar)

1. Reinicia el gateway (tú, no este plugin):
   `systemctl --user restart hermes-gateway`
2. En Telegram, al bot, envía:
   - `/status`
   - `/modelo`
   - `/telefono`

Cada uno responde con el texto de diagnóstico. `/telefono` con un Android
conectado por USB (depuración USB activada y autorizada) listará el serial y
`device`; sin nada conectado dirá "ningun dispositivo ADB conectado".

## Prueba local sin gateway (opcional)

Los handlers son funciones puras que reciben `raw_args` y devuelven un string,
así que se pueden invocar sin Hermes:

```bash
cd ~/.hermes/plugins/telegram-commands
python3 -c "import __init__ as p; print(p.handle_status()); print(); print(p.handle_modelo()); print(); print(p.handle_telefono())"
```

## Límites

- `/status` asume servicios systemd `--user` con esos nombres; si un servicio no
  existe, aparece como `desconocido`/`inactive`.
- `/modelo` lee `model.default`, `model.provider` y `model.base_url` del bloque
  `model:` de `config.yaml` con un parser mínimo (no PyYAML).
- El "modelo vivo" sale del router local abierto en `:8004`; si no responde, se
  indica y el resto del comando sigue funcionando.