---
name: local-text-to-speech
description: "Voz neuronal local para Hermes (Kokoro), sin nube."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [tts, voz, kokoro, local, neural, edge, telegram]
    category: productivity
    requires_toolsets: [terminal]
---

# Texto a voz local (Kokoro) para Hermes

Sustituye el TTS Edge (robótico por diseño) por una voz neuronal local y gratuita que corre en CPU sin salir del equipo. El usuario elige la voz escuchando, no por suponer.

Dos motores, ambos en CPU: **Kokoro** (82M, la mejor calidad por tamaño) y **Piper** (ONNX, voces masculinas españolas que Kokoro no tiene). Empieza por Kokoro; si el usuario rechaza sus voces, pasa a Piper sin discutir.

## Preferencias del usuario para la voz

- Nada de voz femenina: pide voz masculina, grave y tranquila, estilo JARVIS de Iron Man.
- La GPU no se toca: el modelo local vive en la RTX y la VRAM es el recurso escaso. TTS siempre en CPU; mide `nvidia-smi` antes y después para confirmarlo.
- Si Kokoro y Piper no le convencen, el siguiente escalón es clonar voz (RVC sobre Piper), que exige un `.pth` entrenado; no lo montes sin que lo pida.

## When to Use (cuándo usarlo)

- El usuario dice que la voz actual suena robotizada o quiere otra voz.
- Se va a cambiar la voz por defecto de Hermes (`tts.edge.voice` en `config.yaml`).
- Se quiere probar una voz nueva antes de dejarla activa.

## Regla de oro

Nunca dejes una voz activa sin que el usuario la haya escuchado. Genera un WAV de prueba, envíalo por Telegram (`hermes send -t telegram -q "MEDIA:<ruta>"`) y confirma con el usuario antes de escribir el config.

Manda **máximo 3 candidatas por ronda** y pregúntale cuál prefiere. Con seis o más muestras seguidas se pierde: no distingue y las rechaza todas. Si rechaza la ronda, cambia de motor (Kokoro → Piper) en vez de insistir con más voces del mismo.

## Procedimiento

1. **Entorno.** Crea un venv de Python 3.12 con `uv` y instala `kokoro-onnx` y `soundfile`. No uses `torch` (no hace falta y pesa VRAM que necesita el modelo local).
   ```
   uv venv --python 3.12 ~/.venvs/tts
   uv pip install --python ~/.venvs/tts/bin/python kokoro-onnx soundfile
   ```
2. **Modelos.** Descarga `kokoro-v1.0.onnx` y `voices-v1.0.bin` a `~/.local/share/kokoro/`. Son ~325 MB y ~28 MB; descárdalos una vez.
3. **Voces disponibles.** Ejecuta `kokoro-tts.py --list` para ver las voces en español (ef_dora, em_alex, em_santa...).
4. **Muestras.** Genera un WAV por voz candidata:
   ```
   ~/.venvs/tts/bin/python ~/.hermes/scripts/kokoro-tts.py "<texto de prueba>" -o ~/voice-memos/kokoro-<voz>.wav -v <voz>
   ```
5. **Envía en formato reproducible.** Telegram muestra el `.wav` como archivo adjunto, no como audio: el usuario lo abre y oye ruido o nada. Convierte antes a mp3/ogg y manda eso:
   ```
   ffmpeg -y -i muestra.wav -c:a libmp3lame -b:a 96k muestra.mp3
   hermes send -t telegram -q "MEDIA:<ruta>/muestra.mp3"
   ```
6. **Activar.** Una vez el usuario elige, deja esa voz como la que usará Hermes para sus respuestas de voz en `~/.hermes/config.yaml`. Antes de tocar el config, copia un backup (`cp config.yaml config.yaml.bak-$(date +%s)`) — el archivo es grande y no hay vuelta atrás sin él. Para Piper el bloque es:
   ```yaml
   tts:
     provider: piper
     keep_warm_seconds: 60
     piper:
       voice: es_ES-davefx-medium
       voices_dir: /home/gabo/.local/share/piper
       length_scale: 1.0
   ```
   `provider: piper` es lo que hace que Hermes use el motor local; dejar `provider: edge` con una voz Piper configurada no cambia nada. `voices_dir` apunta a donde estén los `.onnx` (el valor por defecto de Hermes es `~/.hermes/cache/piper-voices/`, que no es donde están los del usuario).

## Voz elegida por el usuario

- **Por defecto: Piper `es_ES-davefx-medium`** (hombre, grave, CPU). Ya está en `~/.hermes/config.yaml` (`tts.provider: piper`, `tts.piper.voice`).
- Kokoro queda como alternativa CPU; Chatterbox solo si sobra VRAM (pide ~5 GB).
- No existe una copia descargable de la voz de JARVIS; las voces JARVIS de GitHub son Piper/Kokoro genéricas o clonación RVC.

## Pitfalls

- **No existe el comando `hermes tts`.** Sintetiza siempre con los scripts de `scripts/` (`piper-tts.py` / `kokoro-tts.py`); el CLI de Hermes no expone TTS como subcomando y devuelve `'tts' is not a hermes command`.
- **`piper-tts.py` toma `-m <nombre-de-voz>`, no `-v` ni una ruta.** El script añade `.onnx` por su cuenta: pasarle la ruta completa produce `...medium.onnx.onnx` y falla. Pasa el nombre pelado (`es_ES-davefx-medium`) y deja que resuelva contra `voices_dir`.
- **Edge TTS es robotizado por diseño.** No insistas en seguir usándolo si el usuario se queja; cambia a una neuronal local en vez de buscar otra voz de Edge.
- **`lang` del fonemizador debe ser `"es"`, no el prefijo de la voz (`"ef"`/`"em"` falla).** phonemizer no reconoce códigos de voz como idioma.
- **Kokoro devuelve muestras float32, no PCM 16-bit.** Escríbelas tal cual al WAV y el archivo suena a ruido puro: convierte a int16 con normalización antes de `writeframes`.
- **`synthesize_wav` de Piper no acepta `length_scale` directo.** Pásalo envuelto: `SynthesisConfig(length_scale=...)` como `syn_config`; si no, revienta con `# channels not specified`.
- **Algunos `.onnx.json` de Piper traen `"phoneme_type": "PhonemeType.ESPEAK"` y el loader lo rechaza** (`'PhonemeType.ESPEAK' is not a valid PhonemeType`). Reescribe el campo a `"espeak"` cargando y volviendo a volcar el JSON; un reemplazo de texto en el archivo no siempre sobrevive a la reescritura.
- **Chatterbox no es opción aquí.** Pide ~5 GB de VRAM y en CPU es impracticable; no lo instales ni lo propongas mientras el modelo local ocupe la RTX.
- **Kokoro devuelve WAV mono a 24 000 Hz.** Eso es correcto; no lo conviertas a estéreo salvo que el destino lo exija.
- **El modelo pesa ~325 MB.** Descárgalo con conexión estable y no lo borres tras usarlo; se reusa en cada prueba.
- **No instales `torch` solo para TTS.** Kokoro-ONNX corre sin él y ahorra VRAM al modelo local de Hermes.
- **Descarga de modelos Piper.** (`PerthImplicitWatermarker` no existe): se parchea con un stub que tenga `apply`, `apply_watermark` y `get_watermark`.
- **Chatterbox falla con `perth==1.0.0`** (`PerthImplicitWatermarker` no existe): se parchea con un stub que tenga `apply`, `apply_watermark` y `get_watermark`.
- **Las claves de proveedor no se aceptan por el chat.** Si el usuario pega una, no la escribas a disco ni la repitas: avísale que quedó expuesta, que la regenere y que la guarde él mismo en el archivo de entorno de Hermes. Comprueba solo si la línea ya existe, sin imprimir su valor.
- **1-bit no aplica a TTS**: los modelos ya pesan 20-80 MB; no hay nada que cuantizar.

## Soporte

- `scripts/kokoro-tts.py` — generador de WAV reutilizable (texto, voz, velocidad, salida).
- `scripts/piper-tts.py` — mismo contrato con Piper: `-m <voz>` (nombre, no ruta) y `--length-scale` (>1 = más lento y grave).
- `references/voices.md` — tablas de voces en español de Kokoro y Piper con género y carácter.
- `references/hermes-config.md` — bloque `tts:` completo por motor y cómo activarlo sin romper el config.

## Verificación

- [ ] El venv importa `kokoro_onnx` y `soundfile` sin error.
- [ ] `kokoro-tts.py --list` imprime las voces en español.
- [ ] Se generó al menos un WAV, se convirtió a mp3 y se escuchó por Telegram antes de activar la voz.
- [ ] `nvidia-smi` marca la misma VRAM antes y después de sintetizar (TTS en CPU).
- [ ] El usuario confirmó cuál voz queda por defecto.
