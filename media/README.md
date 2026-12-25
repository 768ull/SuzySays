# SuzySays — cenas da televisão

O vídeo consolidado é reconstruído diretamente dos quadros das 46 animações do objeto `TVScreen` no `data.json` do APK.

## Vídeo

- [**SuzySays-TV-Scenes.mp4** — 4 min 12 s, 1280 × 960](https://github.com/768ull/SuzySays/releases/download/SuzySays/SuzySays-TV-Scenes.mp4)
- [Manifesto das cenas — sequência, quadros e duração](https://github.com/768ull/SuzySays/releases/download/SuzySays/scene_manifest.json)
- [Inventário das mídias do APK](https://github.com/768ull/SuzySays/releases/download/SuzySays/media_inventory.json)

## Como a montagem foi feita

- 46 animações e 1.036 quadros originais extraídos dos 12 atlas WebP da televisão.
- Ordem das animações e dos quadros preservada conforme a declaração do objeto `TVScreen` em `assets/www/data.json`.
- Animações configuradas em loop no jogo repetidas seis vezes para formar uma compilação longa.
- Sprites empacotados girados restaurados para a orientação correta.
- Vídeo 4:3, 1280 × 960, 25 fps, duração validada de 252,4 segundos.

**Áudio:** o MP4 é visual e sem áudio. O APK guarda as falas e músicas em arquivos WebM de áudio separados; eles não foram misturados porque o código não forneceu uma sincronização de tempo confiável para todas as cenas.

O workflow `.github/workflows/build-suzysays-tv-video.yml` baixa o `base.apk`, extrai os atlas e monta o vídeo. O manifesto registra cada animação, seus quadros, repetições e duração.
