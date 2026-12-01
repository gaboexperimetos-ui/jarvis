# Config de TTS en Hermes (`~/.hermes/config.yaml`)

El bloque `tts:` decide qué motor se usa. `provider` es la llave: si no coincide con el bloque
configurado, la voz no se aplica. Valores vistos en `config_defaults.py`: `edge` (gratis),
`elevenlabs`, `openai`, `xai`, `minimax`, `mistral`, `gemini`, `deepinfra`, `neutts` (local),
`kittentts` (local), `piper` (local).

## Piper (local, CPU)

```yaml
tts:
  provider: piper
  keep_warm_seconds: 60      # segundos que el motor sigue cargado tras la última locución
  streaming:
    min_len: 20
  piper:
    voice: es_ES-davefx-medium   # nombre o ruta absoluta a un .onnx
    voices_dir: /home/gabo/.local/share/piper
    length_scale: 1.0            # 2.0 = la mitad de velocidad
    use_cuda: false              # no tocar la GPU del modelo local
    noise_scale: 0.667
    noise_w_scale: 0.8
    volume: 1.0
    normalize_audio: false
```

- `voices_dir` por defecto es `~/.hermes/cache/piper-voices/`. Si los modelos están en otro sitio
  (`~/.local/share/piper`), hay que declararlo o no los encuentra.
- Un modelo Piper necesita el `.onnx` **y** el `.onnx.json` al lado; sin el JSON no carga.
- `voice` acepta ruta absoluta, pero entonces el `.onnx` va completo (sin que el script añada nada).

## Edge (nube, gratis, robotizado)

```yaml
tts:
  provider: edge
  edge:
    voice: es-ES-AlvaroNeural
```

Solo como último recurso si el usuario no acepta ninguna voz local.

## Cambiar de voz sin romper nada

1. `cp ~/.hermes/config.yaml ~/.hermes/config.yaml.bak-$(date +%s)`
2. Edita solo el bloque `tts:` (raíz del YAML, sin sangría).
3. Verifica que el archivo sigue siendo YAML válido antes de reiniciar el gateway.
4. Genera una muestra con el script, conviértela a mp3 y mándala por Telegram; el usuario confirma
   la voz antes de darla por buena.
