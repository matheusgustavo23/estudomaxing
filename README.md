# Estudomaxing

App de estudos para Linux com visual inspirado no Minecraft. Tem Pomodoro, checklist do dia, notas, calendário, trilha de curso e conquistas. É feito em Python com GTK 3, sem navegador embutido, e usa cerca de 50 MB de RAM e menos de 0,5% de CPU em uso normal.

| Estudo | Dashboard |
|---|---|
| ![Estudo](docs/screenshots/estudo.png) | ![Dashboard](docs/screenshots/dashboard.png) |
| Calendário | Curso |
| ![Calendário](docs/screenshots/calendario.png) | ![Curso](docs/screenshots/curso.png) |

## O que tem

- Pomodoro com foco, pausa e pausa longa a cada N focos, relógio pixelado, aviso sonoro e notificação do desktop.
- Checklist por dia, com matérias coloridas e o tempo de foco ligado a cada tarefa. O botão "Trazer pendentes" move para hoje o que ficou sem fazer.
- Meta diária de pomodoros, com barra de progresso.
- Dashboard com o tempo por matéria, os últimos 7 dias e a sequência de dias estudando.
- Calendário do mês com a intensidade de estudo de cada dia. Clicar no dia abre o checklist dele.
- Curso: você importa um plano de aulas em JSON, vê a próxima aula, puxa aulas para o checklist do dia e acompanha o ritmo necessário até a data final das férias.
- 18 conquistas, com aviso no canto da tela.
- Backup automático diário (os 14 mais recentes), exportação e importação em JSON e exportação em CSV.

## Instalar

### AppImage

Baixe o `.AppImage` na aba [Releases](../../releases), dê permissão de execução e abra:

```bash
chmod +x Estudomaxing-*-x86_64.AppImage
./Estudomaxing-*-x86_64.AppImage
```

Este AppImage leva o app e a fonte, mas usa o Python 3, o PyGObject, o GTK 3 e o pycairo que já estão no sistema. Se faltar algum, ele avisa e mostra como instalar:

```bash
sudo pacman -S python python-gobject python-cairo gtk3                       # Arch / EndeavourOS
sudo apt install python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0           # Debian / Ubuntu
sudo dnf install python3 python3-gobject python3-cairo gtk3                   # Fedora
```

### A partir do código

```bash
python3 estudomaxing.py
```

### Gerar o AppImage

```bash
packaging/build-appimage.sh      # gera dist/Estudomaxing-<versão>-x86_64.AppImage
```

O script baixa o `appimagetool` na primeira execução.

## Seus dados

Tudo fica em `~/.config/estudomaxing/` (`estudomaxing.json` e a pasta `backups/`). Para usar outra pasta, defina `ESTUDOMAXING_DATA_DIR`. Nada sai do seu computador.

## Minecraft

O projeto não distribui nenhum arquivo do Minecraft. Se o jogo estiver instalado na máquina (`~/.minecraft` ou PrismLauncher), o app lê os sons e as texturas dele localmente (clique, conquista, bloco de terra, molduras e ícones dos avisos) e guarda um cache pequeno em `~/.cache/estudomaxing/`. Sem o jogo, usa sons sintetizados e uma terra própria. Os screenshots acima foram tirados assim.

Projeto de fã, sem relação com a Mojang Studios ou a Microsoft. "Minecraft" é marca registrada da Mojang Studios.

## Licença

O código é distribuído sob a licença [MIT](LICENSE). A fonte Monocraft, em `fonts/`, tem licença própria (SIL OFL 1.1).

## Créditos

- Fonte [Monocraft](https://github.com/IdreesInc/Monocraft), licença SIL OFL 1.1 (em `fonts/LICENSE-Monocraft.txt`).
