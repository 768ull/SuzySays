# SuzySays — cenas da televisão

O vídeo consolidado é gerado diretamente do APK anexado à release `SuzySays`.

- Arquivo: [SuzySays-TV-Scenes.mp4](https://github.com/768ull/SuzySays/releases/download/SuzySays/SuzySays-TV-Scenes.mp4)
- Manifesto das cenas: [scene_manifest.json](https://github.com/768ull/SuzySays/releases/download/SuzySays/scene_manifest.json)
- Inventário das mídias extraídas: [media_inventory.json](https://github.com/768ull/SuzySays/releases/download/SuzySays/media_inventory.json)

O workflow `.github/workflows/build-suzysays-tv-video.yml` baixa o `base.apk`, extrai as mídias e anexa o MP4 à release. O manifesto registra os arquivos de origem e a ordem usada na montagem.
