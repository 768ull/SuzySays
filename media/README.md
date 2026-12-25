# SuzySays — análise e reconstrução da televisão

## Estado atual

Os MP4s publicados anteriormente são **compilações preliminares e não devem ser considerados sincronizados com o jogo original**. Eles foram montados com uma associação aproximada entre falas e animações, sem reconstruir integralmente os eventos Construct que controlam a televisão. A publicação automática desses vídeos foi desativada até a reconstrução e validação da sequência oficial.

## Fonte oficial usada

A referência é o `base.apk` anexado à release `SuzySays`. O APK contém o projeto Construct em `assets/www/data.json`, incluindo:

- O objeto `TVScreen`, com 46 animações e os atlas WebP.
- A folha de eventos `Map_Code`, grupo `Suzy_Progressions`, que controla a sequência principal da televisão.
- A folha `SS_Game`, com as ramificações de sucesso e falha dos comandos.
- Os arquivos de áudio `assets/www/media/ss_*.webm`, além dos efeitos `tv_bg`, `tv_glitch`, `tv_glitch_2` e `tvhum1`.

Os arquivos `ss_*.webm` são faixas de áudio Opus, não vídeos com imagem. A imagem é produzida pelo objeto `TVScreen` a partir das animações de sprites.

## Análise reproduzível

O script `scripts/analyze_suzysays_tv_playback.py` lê diretamente o APK e exporta:

- Ordem real dos eventos e suas condições.
- Nome e duração de cada áudio original, codec, canais, taxa de amostragem e SHA-256.
- Ações que alteram a animação do objeto `TVScreen`, preservando as referências de expressão originais.
- Todas as animações e todos os frames na ordem do projeto.
- Velocidade, loop, repeat count, repeat-to, ping-pong e multiplicador de duração de cada frame.

Execute o workflow manual **Analyze original SuzySays TV playback logic** para obter o artefato `suzysays-original-tv-playback-analysis`.

## Regra para a nova montagem

A montagem final não pode esticar animações para preencher a duração de uma fala, repetir todas as animações um número arbitrário de vezes ou adivinhar a animação associada a um nome de áudio. A sequência deve ser derivada dos eventos e das condições originais, incluindo as ramificações Normal e Desobediência. O áudio e os frames devem ser posicionados segundo a mesma linha temporal que o Construct executa.

Os vídeos anteriores permanecem na release apenas como versões de teste; não são a entrega final.
