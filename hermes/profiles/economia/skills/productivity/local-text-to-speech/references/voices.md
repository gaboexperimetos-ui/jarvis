# Voces en español

## Kokoro v1.0 (`kokoro-tts.py -v <voz>`, `lang="es"`)

| Voz | Género | Carácter |
|---|---|---|
| ef_dora | mujer | suave |
| em_alex | hombre | grave |
| em_santa | hombre | cálido |

Solo tres voces en español; ninguna llega al timbre profundo y sereno que pide el usuario.

## Piper (`piper-tts.py -m <modelo> --length-scale 1.15`)

| Modelo | Género | Carácter |
|---|---|---|
| es_ES-davefx-medium | hombre | media, la más grave y natural |
| es_ES-carlfm-x_low | hombre | baja, rápida |
| es_ES-mls_10246-low | hombre | baja, tono plano |

`--length-scale` >1 ralentiza y agrava; 1.15 funciona bien. Voces CPU, ~0.6 s por frase.

## Si las rechaza

Escalón siguiente: clonación de voz (RVC sobre la salida de Piper) con un `.pth` entrenado. No montarlo sin petición explícita.
