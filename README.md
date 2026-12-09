# Estudomaxing

App de estudos para Linux com visual inspirado no Minecraft: **Pomodoro**, **checklist do dia**, **notas**, **calendário**, **trilha de curso** e **conquistas**. GTK 3 nativo em Python, sem navegador embutido: usa uns **50 MB de RAM** e menos de 0,5% de CPU em uso normal.

| Estudo | Dashboard |
|---|---|
| ![Estudo](docs/screenshots/estudo.png) | ![Dashboard](docs/screenshots/dashboard.png) |
| **Calendário** | **Curso** |
| ![Calendário](docs/screenshots/calendario.png) | ![Curso](docs/screenshots/curso.png) |

## O que tem

- **Pomodoro** com foco, pausa e pausa longa a cada N focos, relógio pixelado, aviso sonoro e notificação do desktop.
- **Checklist por dia** com matérias coloridas, "trazer pendentes" do dia anterior e tempo de foco ligado a cada tarefa.
- **Meta diária** de pomodoros com barra de progresso.
- **Dashboard**: tempo por matéria, últimos 7 dias, sequência de dias estudando.
- **Calendário** do mês com a intensidade de estudo de cada dia; clicar no dia abre o checklist dele.
- **Curso**: importe um plano de aulas (JSON), veja a próxima aula, puxe aulas para o checklist do dia e acompanhe o ritmo necessário até a data final das férias.
- **Conquistas** (18) com aviso no canto da tela.
- **Backup**: cópia automática diária (últimos 14 dias), exportar e importar JSON, exportar planilha CSV.

## Instalar

### AppImage

Baixe o `.AppImage` na aba [Releases](../../releases), dê permissão de execução e abra:

```bash
chmod +x Estudomaxing-*-x86_64.AppImage
./Estudomaxing-*-x86_64.AppImage
```

Este AppImage é **"fino"**: leva o app e a fonte, mas usa o **Python 3, PyGObject, GTK 3 e pycairo do sistema**. Se faltar algo, ele avisa como instalar:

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

O projeto **não distribui nenhum arquivo do Minecraft**. Se o jogo estiver instalado na máquina (`~/.minecraft` ou PrismLauncher), o app lê **localmente** sons e texturas dele (clique, conquista, bloco de terra, molduras e ícones dos avisos) e guarda um cache pequeno em `~/.cache/estudomaxing/`. Sem o jogo, usa sons sintetizados e uma terra própria. Os screenshots acima foram tirados nesse modo.

Projeto de fã, sem relação com a Mojang Studios ou a Microsoft. "Minecraft" é marca registrada da Mojang Studios.

## Licença

O código é distribuído sob a licença [MIT](LICENSE). A fonte Monocraft, em `fonts/`, tem licença própria (SIL OFL 1.1).

## Créditos

- Fonte [Monocraft](https://github.com/IdreesInc/Monocraft), licença SIL OFL 1.1 (em `fonts/LICENSE-Monocraft.txt`).
