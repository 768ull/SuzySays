# SuzySays — análise e reconstrução da televisão

## Estado atual

Os MP4s publicados anteriormente são **compilações preliminares e não devem ser considerados sincronizados com o jogo original**. Eles foram montados com uma associação aproximada entre falas e animações, sem reconstruir integralmente os eventos Construct que controlam a televisão. A publicação automática desses vídeos foi desativada até a reconstrução e validação da sequência oficial.

## Fonte oficial usada

A referência é o `base.apk` anexado à release `SuzySays`. O APK contém o projeto Construct em `assets/www/data.json`, incluindo:

- O objeto `TVScreen`, com 46 animações e os atlas WebP.
- A folha de eventos `Map_Code`, grupo `Suzy_Progressions`, que controla a sequência principal da televisão.
- A folha `SS_Game`, com as condições de vitória e falha dos comandos.
- Os arquivos `assets/www/media/*.webm`, que incluem falas e efeitos de áudio.

Os arquivos `ss_*.webm` são faixas de áudio Opus, não vídeos com imagem. A imagem é produzida pelo objeto `TVScreen` a partir das animações de sprites.

## Tela inicial de DVD restaurada

A animação original `TVScreen > Insert` é a tela azul **INSERT DISC** com o disco no centro. Ela tem 8 quadros a 25 FPS. O evento inicial em `Map_Code` reproduz o efeito `dvd_insert` antes da fala `ss_title` e da animação `Opening`.

O APK original continua contendo essa tela e sua lógica de evento; ela não foi apagada do jogo. A omissão estava na montagem dos vídeos. O script `scripts/build_suzysays_tv_versions.py` agora inclui a animação `Insert` e o áudio `dvd_insert` como primeiro capítulo de Normal e Desobediência.

## O que a análise já confirmou

- A sequência principal contém 24 falas `ss_*`, acionadas por eventos e condições do jogo.
- O evento `ss_sunflower_backtothemat` não troca a animação de `TVScreen`; a animação anterior continua enquanto essa fala toca.
- A sequência também usa camadas de áudio como `tv_bg`, `tv_glitch`, `tv_glitch_2`, `tvhum1`, `command_win`, `command_fail` e efeitos adicionais. Incluir somente os arquivos `ss_*` deixa partes importantes do som de fora.
- Os resultados de comando são ramificações condicionais. `ss_jumpongreen`, `ss_jumponblue`, `ss_oops_yellow` e `ss_playforreal` não devem ser concatenados como se fossem capítulos consecutivos sem avaliar as condições que os acionam.
- As ações de áudio e de animação precisam ser interpretadas na ordem do evento, preservando o instante em que cada condição é satisfeita. Não se deve dividir a duração de uma fala igualmente entre várias animações nem supor que toda ação de troca de animação representa um capítulo separado.

## Análise reproduzível

O script `scripts/analyze_suzysays_tv_playback.py` lê diretamente o APK e exporta `tv_playback_analysis.json`, com:

- Ordem real dos eventos e suas condições.
- Todas as ações do objeto Audio em todas as folhas de eventos.
- Duração, codec, canais, taxa de amostragem, tamanho e SHA-256 dos arquivos de áudio.
- Ações que alteram a animação do objeto `TVScreen`, preservando as referências de expressão originais.
- Todas as animações e todos os frames na ordem do projeto.
- Velocidade, loop, repeat count, repeat-to, ping-pong e multiplicador de duração de cada frame.

O workflow **Analyze original SuzySays TV playback logic** gera o artefato de diagnóstico. A análise não converte referências de expressão em nomes de animação por suposição.

## Regra para a nova montagem

A montagem final deve reproduzir a sequência do runtime Construct, incluindo condições, ramificações, pausas, transições e sons simultâneos. Deve respeitar a ordem e duração dos frames originais, sem esticar animações para preencher uma fala, repetir animações um número arbitrário de vezes ou omitir os efeitos de áudio que pertencem à sequência.

As versões finais serão **Normal** e **Desobediência**, construídas a partir de duas rotas reproduzíveis do jogo e verificadas antes de serem publicadas. Os vídeos anteriores permanecem na release apenas como versões de teste; não são a entrega final.
