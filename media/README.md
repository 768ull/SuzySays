# SuzySays — vídeos da televisão

A compilação da televisão agora tem duas versões independentes, montadas com os arquivos originais do APK:

- [**SuzySays-TV-Normal.mp4** — percurso com respostas corretas](https://github.com/768ull/SuzySays/releases/download/SuzySays/SuzySays-TV-Normal.mp4)
- [**SuzySays-TV-Desobediencia.mp4** — percurso com a resposta incorreta / desobediência](https://github.com/768ull/SuzySays/releases/download/SuzySays/SuzySays-TV-Desobediencia.mp4)

Os manifestos de cada versão e o resumo da montagem também ficam anexados à [publicação SuzySays](https://github.com/768ull/SuzySays/releases/tag/SuzySays).

## Correções de reprodução

- O áudio original das falas `ss_*.webm` é incluído no vídeo correspondente à cena, em vez de ser removido.
- Cada capítulo começa com o áudio e a animação associados; os capítulos são unidos depois de codificados com a mesma taxa de quadros, resolução e parâmetros de áudio.
- A sincronização dos pacotes de áudio é rebaseada e reamostrada, com preenchimento apenas de pequenas lacunas no final de cada fala.
- Os quadros respeitam a duração individual declarada pelo Construct.
- As animações respeitam o ponto `repeat_to`: depois da primeira passagem, repetem o trecho final correto, em vez de reiniciar indevidamente desde o primeiro quadro.
- Sprites girados nos atlas são restaurados à orientação correta.

## Como as versões são separadas

A versão normal inclui as respostas de sucesso registradas no evento da televisão (`ss_jumpongreen`, `ss_jumponblue` e `ss_playforreal`). A versão de desobediência usa a resposta de falha (`ss_oops_yellow`). O restante das falas da sequência da televisão é compartilhado.

O workflow `.github/workflows/build-suzysays-tv-video.yml` baixa o `base.apk`, recria as imagens a partir dos atlas WebP e publica os dois MP4s na release `SuzySays`.

**Nota de sincronização:** cada fala original é alinhada ao seu capítulo e à sequência de animações correspondente. Isso corrige a dessincronização entre capítulos; não é uma edição manual de boca/fonema quadro a quadro.
