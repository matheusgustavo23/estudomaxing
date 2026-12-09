#!/usr/bin/env python3
"""Estudomaxing: Pomodoro, checklist do dia e notas. GTK3 nativo, visual Minecraft."""

__version__ = '0.1.0'
import calendar
import csv
import ctypes
import gc
import glob
import json
import math
import os
import platform
import random
import re
import shutil
import struct
import subprocess
import sys
import time
import unicodedata
import wave
import zipfile
from datetime import date, datetime, timedelta

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo

APP_DIR = os.path.dirname(os.path.realpath(__file__))
CONFIG = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
DATA_DIR = os.environ.get('ESTUDOMAXING_DATA_DIR') or os.path.join(CONFIG, 'estudomaxing')
DATA = os.path.join(DATA_DIR, 'estudomaxing.json')
CACHE = os.path.join(os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache'), 'estudomaxing')
DIAS = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
PALETTE = ['#3ab3da', '#f9801d', '#80c71f', '#f38baa', '#8932b8', '#169c9c', '#fed83d', '#b02e26', '#3c44aa', '#5e7c16']  # tintas do jogo
BLUR = 3  # relógio desenhado em 1/BLUR da resolução e ampliado suavemente: pixelado e levemente borrado


# ---------------------------------------------------------------- dados
def iso(d): return d.isoformat()
def today(): return iso(date.today())
def add_days(s, n): return iso(date.fromisoformat(s) + timedelta(days=n))
def br(s): return '/'.join(reversed(s.split('-')))
def esc(s): return GLib.markup_escape_text(s)


def hm(m):
    m = int(round(m or 0))
    return f'{m // 60}h{m % 60:02d}' if m >= 60 and m % 60 else (f'{m // 60}h' if m >= 60 else f'{m}min')


def num(v, d, lo=0, hi=1e6):
    try:
        if isinstance(v, bool) or v is None or v == '':
            return d
        return min(hi, max(lo, float(v)))
    except (TypeError, ValueError):
        return d


def normalize(raw):
    """Aceita só o que tem o formato esperado; o resto de um arquivo estranho é descartado."""
    out = {'checks': {}, 'notes': '', 'goal': 6, 'ach': {}, 'stats': {}, 'course': None, 'subjects': [], 'pomo': {'focus': 25, 'rest': 5, 'long': 20, 'cycle': 4, 'log': {}, 'mins': {}, 'bysubj': {}}}
    if not isinstance(raw, dict):
        return out
    out['goal'] = int(num(raw.get('goal'), 6, 0, 50))
    c = raw.get('course')
    if isinstance(c, dict) and isinstance(c.get('items'), list):
        items, seen = [], set()
        for x in c['items'][:MAX_LESSONS]:
            if not (isinstance(x, dict) and isinstance(x.get('title'), str) and x['title'].strip()):
                continue
            lid = x['id'] if isinstance(x.get('id'), str) and x['id'] not in seen else f'l{len(items) + 1}x{len(seen)}'
            seen.add(lid)
            url = x['url'] if isinstance(x.get('url'), str) and x['url'].startswith('https://') else ''
            items.append({'id': lid, 'section': x['section'] if isinstance(x.get('section'), str) and x['section'] else 'Aulas',
                          'title': x['title'], 'url': url[:500], 'done': bool(x.get('done'))})
        if items:
            end = c.get('end') if isinstance(c.get('end'), str) else ''
            try:
                date.fromisoformat(end)
            except ValueError:
                end = ''
            out['course'] = {'name': (c['name'].strip()[:60] if isinstance(c.get('name'), str) and c['name'].strip() else 'Curso'),
                             'per_day': int(num(c.get('per_day'), 2, 1, 20)), 'end': end, 'items': items}
    if isinstance(raw.get('ach'), dict):
        out['ach'] = {k: v[:10] for k, v in raw['ach'].items() if isinstance(k, str) and isinstance(v, str)}
    if isinstance(raw.get('stats'), dict):
        out['stats'] = {k: int(num(v, 0)) for k, v in raw['stats'].items() if isinstance(k, str) and num(v, None) is not None}
    if isinstance(raw.get('subjects'), list):
        seen = set()
        for sj in raw['subjects']:
            if not (isinstance(sj, dict) and isinstance(sj.get('id'), str) and isinstance(sj.get('name'), str)
                    and sj['name'].strip() and sj['id'] not in seen):
                continue
            col = sj.get('color')
            col = col if isinstance(col, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', col) else PALETTE[len(out['subjects']) % len(PALETTE)]
            out['subjects'].append({'id': sj['id'], 'name': sj['name'].strip()[:30], 'color': col})
            seen.add(sj['id'])
    if isinstance(raw.get('checks'), dict):
        for d, lst in raw['checks'].items():
            try:
                date.fromisoformat(d)
            except (TypeError, ValueError):
                continue
            if not isinstance(lst, list):
                continue
            out['checks'][d] = [
                {'id': t['id'] if isinstance(t.get('id'), str) else f'r{time.time_ns()}{i}', 'text': t['text'],
                 'done': bool(t.get('done')), 'pomos': int(num(t.get('pomos'), 0)),
                 'subj': t['subj'] if isinstance(t.get('subj'), str) else None,
                 'lesson': t['lesson'] if isinstance(t.get('lesson'), str) else None}
                for i, t in enumerate(lst) if isinstance(t, dict) and isinstance(t.get('text'), str)]
    if isinstance(raw.get('notes'), str):
        out['notes'] = raw['notes']
    p = raw.get('pomo')
    if isinstance(p, dict):
        out['pomo']['focus'] = int(num(p.get('focus'), 25, 1, 240))
        out['pomo']['rest'] = int(num(p.get('rest'), 5, 1, 240))
        out['pomo']['long'] = int(num(p.get('long'), 20, 1, 240))
        out['pomo']['cycle'] = int(num(p.get('cycle'), 4, 2, 12))
        for k in ('log', 'mins'):
            if isinstance(p.get(k), dict):
                for d, v in p[k].items():
                    if num(v, None) is not None:
                        out['pomo'][k][d] = num(v, 0)
        if isinstance(p.get('bysubj'), dict):
            for d, m in p['bysubj'].items():
                if isinstance(m, dict):
                    out['pomo']['bysubj'][d] = {k: num(v, 0) for k, v in m.items() if isinstance(k, str) and num(v, None) is not None}
    return out


def read_file(path):
    try:
        with open(path, encoding='utf-8') as f:
            raw = f.read()
    except OSError:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        try:  # corrompido: guarda cópia antes que o próximo salvamento o sobrescreva
            shutil.copyfile(path, path.replace('.json', f'.corrompido-{int(time.time() * 1000)}.json'))
        except OSError:
            pass
        return None


def write_file(data):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = DATA + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, DATA)  # atômico: queda no meio não corrompe o arquivo
        return True
    except (OSError, TypeError, ValueError):
        return False


# ---------------------------------------------------------------- backup
BACKUP_DIR = os.path.join(DATA_DIR, 'backups')
KEEP_DAILY, KEEP_SAFETY = 14, 5
DAILY_RE = re.compile(r'^estudomaxing-(\d{4}-\d{2}-\d{2})\.json$')
SAFE_RE = re.compile(r'^seguranca-\d{8}-\d{6}\.json$')
MAX_IMPORT = 20 * 1024 * 1024
KNOWN_KEYS = ('checks', 'pomo', 'notes', 'subjects', 'goal', 'ach')


def _files(rx):
    try:
        names = sorted((n for n in os.listdir(BACKUP_DIR) if rx.match(n)), reverse=True)
    except OSError:
        return []
    return [os.path.join(BACKUP_DIR, n) for n in names]


def list_backups():
    """Backups automáticos diários, do mais novo para o mais antigo."""
    return _files(DAILY_RE)


def prune_backups():
    for rx, keep in ((DAILY_RE, KEEP_DAILY), (SAFE_RE, KEEP_SAFETY)):
        for old in _files(rx)[keep:]:
            try:
                os.remove(old)
            except OSError:
                pass


def auto_backup():
    """Uma cópia por dia do arquivo de dados (guarda o estado do fim do dia anterior)."""
    target = os.path.join(BACKUP_DIR, f'estudomaxing-{today()}.json')
    try:
        if os.path.exists(DATA) and not os.path.exists(target):
            os.makedirs(BACKUP_DIR, exist_ok=True)
            shutil.copyfile(DATA, target)
        prune_backups()
        return target if os.path.exists(target) else None
    except OSError:
        return None


def make_safety_backup():
    """Cópia de segurança antes de importar/restaurar, para nunca perder o que existia."""
    if not os.path.exists(DATA):
        return None
    path = os.path.join(BACKUP_DIR, f'seguranca-{datetime.now().strftime("%Y%m%d-%H%M%S")}.json')
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        shutil.copyfile(DATA, path)
        prune_backups()
        return path
    except OSError:
        return None


def parse_backup(path):
    """Lê e valida um arquivo de backup. Devolve (estado_normalizado, None) ou (None, mensagem de erro)."""
    try:
        if os.path.getsize(path) > MAX_IMPORT:
            return None, 'Arquivo grande demais (limite de 20 MB).'
        with open(path, encoding='utf-8-sig') as f:
            raw = json.load(f)
    except OSError as e:
        return None, f'Não consegui ler o arquivo: {e.strerror or e}.'
    except (ValueError, UnicodeDecodeError):
        return None, 'O arquivo não é um JSON válido.'
    if not isinstance(raw, dict) or not any(k in raw for k in KNOWN_KEYS):
        return None, 'Isso não parece um backup do Estudomaxing.'
    return normalize(raw), None


MAX_LESSONS = 2000


def clean_text(s, limit=160):
    """Tira emojis e símbolos (a fonte do app não os tem) e espaços sobrando."""
    out = ''.join(ch for ch in str(s) if unicodedata.category(ch) not in ('So', 'Sk', 'Cs', 'Cn', 'Cf', 'Me')
                  and ch != '\ufe0f' and ord(ch) < 0x1F000)
    return re.sub(r'\s+', ' ', out).strip(' -–—')[:limit]


def parse_plan(path, name=None, group=None):
    """Lê um plano de curso (lista de {title, section, url}, na ordem). Devolve (curso, None) ou (None, erro).
    Só título, seção e link da aula são guardados; qualquer outro campo (como links de vídeo) é descartado."""
    try:
        if os.path.getsize(path) > MAX_IMPORT:
            return None, 'Arquivo grande demais (limite de 20 MB).'
        with open(path, encoding='utf-8-sig') as f:
            raw = json.load(f)
    except OSError as e:
        return None, f'Não consegui ler o arquivo: {e.strerror or e}.'
    except (ValueError, UnicodeDecodeError):
        return None, 'O arquivo não é um JSON válido.'
    if isinstance(raw, dict):
        name = name or (raw.get('name') if isinstance(raw.get('name'), str) else None)
        raw = raw.get('items') or raw.get('aulas') or raw.get('lessons')
    if not isinstance(raw, list):
        return None, 'Não encontrei uma lista de aulas nesse arquivo.'
    items = []
    for x in raw[:MAX_LESSONS]:
        if not isinstance(x, dict):
            continue
        title = re.sub(r'^\d+\s*-\s*', '', clean_text(x.get('title') or x.get('titulo') or x.get('name') or ''))  # o app numera por posição
        if not title:
            continue
        sec = clean_text(x.get('section') or x.get('secao') or x.get('modulo') or '', 100) or 'Aulas'
        if group and group.lower() not in sec.lower() and sec.lower() not in group.lower():
            sec = f'{group} - {sec}'  # várias coisas na mesma trilha: a seção diz de qual curso é
        url = x.get('url') if isinstance(x.get('url'), str) and x['url'].startswith('https://') else ''
        items.append({'id': f'l{len(items) + 1}', 'section': sec, 'title': title, 'url': url[:500], 'done': False})
    if not items:
        return None, 'Nenhuma aula encontrada (cada item precisa de "title").'
    return {'name': clean_text(name or 'Curso', 60) or 'Curso', 'per_day': 2, 'end': '', 'items': items}, None


def parse_date_text(t):
    """'dd/mm/aaaa' ou 'aaaa-mm-dd' -> 'aaaa-mm-dd'; None se não for uma data válida."""
    t = t.strip()
    m = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{4})', t)
    try:
        if m:
            d, mo, y = map(int, m.groups())
        else:
            m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', t)
            if not m:
                return None
            y, mo, d = map(int, m.groups())
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def append_items(course, new_items):
    """Soma aulas novas ao fim da trilha (ids novos; pula as que já existem). Devolve quantas entraram."""
    key = lambda x: x['url'] or (x['section'], x['title'])
    have = {key(x) for x in course['items']}
    top = max((int(m.group(1)) for x in course['items'] if (m := re.match(r'^l(\d+)', x['id']))), default=0)
    added = 0
    for x in new_items:
        if key(x) in have or len(course['items']) >= MAX_LESSONS:
            continue
        top += 1
        course['items'].append({**x, 'id': f'l{top}', 'done': False})
        have.add(key(x))
        added += 1
    return added


def merge_progress(old, new):
    """Ao reimportar um plano, mantém como feitas as aulas que já estavam (pelo link, ou título+seção)."""
    key = lambda x: x['url'] or (x['section'], x['title'])
    done = {key(x) for x in old['items'] if x['done']}
    for x in new['items']:
        x['done'] = key(x) in done
    new['per_day'], new['end'] = old['per_day'], old.get('end', '')
    return new


def pl(n, um, varios):
    return f'{n} {um if n == 1 else varios}'


def summarize(state):
    return sum(len(l) for l in state['checks'].values()), int(sum(state['pomo']['log'].values()))


def csv_safe(v):
    """Evita que uma célula comece com = + - @ (o Excel/LibreOffice a executaria como fórmula)."""
    v = str(v)
    return "'" + v if v[:1] in ('=', '+', '-', '@', '\t', '\r') else v


# ---------------------------------------------------------------- sons (sintetizados)
def _wav(path, samples, rate=22050):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b''.join(struct.pack('<h', int(max(-1, min(1, s)) * 32000)) for s in samples))


def minecraft_sound(key):
    """Acha um som original na instalação do Minecraft deste usuário (uso local; nada é copiado)."""
    home = os.path.expanduser('~')
    for assets in (os.path.join(home, '.minecraft', 'assets'), os.path.join(home, '.local/share/PrismLauncher/assets')):
        try:
            indexes = sorted(os.listdir(os.path.join(assets, 'indexes')), reverse=True)
        except OSError:
            continue
        for idx in indexes:
            try:
                with open(os.path.join(assets, 'indexes', idx), encoding='utf-8') as f:
                    h = json.load(f)['objects'][key]['hash']
            except (OSError, ValueError, KeyError):
                continue
            path = os.path.join(assets, 'objects', h[:2], h)
            if os.path.exists(path):
                return path
    return None


def make_sounds():
    """Clique e fim de pomodoro: sons do Minecraft instalado; se não houver, versões sintetizadas."""
    click = minecraft_sound('minecraft/sounds/random/click.ogg')
    done = minecraft_sound('minecraft/sounds/random/levelup.ogg')
    goal = minecraft_sound('minecraft/sounds/ui/toast/challenge_complete.ogg')  # som de conquista
    if click and done:
        return click, done, goal or done
    os.makedirs(CACHE, exist_ok=True)
    rate = 22050
    sclick, sdone = os.path.join(CACHE, 'click.wav'), os.path.join(CACHE, 'done.wav')
    if not os.path.exists(sclick):  # "tock" curto
        rnd = random.Random(1)
        n = int(rate * .07)
        _wav(sclick, [(0.55 * math.sin(2 * math.pi * (520 - 2800 * (i / rate)) * i / rate) * math.exp(-i / rate * 70)
                       + 0.25 * (rnd.random() * 2 - 1) * math.exp(-i / rate * 260)) for i in range(n)], rate)
    if not os.path.exists(sdone):  # três notas subindo
        s = []
        for f in (660, 880, 1320):
            for i in range(int(rate * .22)):
                t = i / rate
                s.append(0.4 * (math.sin(2 * math.pi * f * t) + .3 * math.sin(4 * math.pi * f * t)) * math.exp(-t * 7))
        _wav(sdone, s, rate)
    return click or sclick, done or sdone, goal or done or sdone


TOAST_MS = 5000      # tempo parado na tela
TOAST_SLIDE = 0.6    # segundos para entrar e para sair deslizando
TOAST_SCALE = 2      # o toast do jogo é 160x32; aqui 320x64
TOAST_W, TOAST_H = 160 * TOAST_SCALE, 32 * TOAST_SCALE
# conquista -> (item do jogo no ícone, tipo). Tipo manda no título, na moldura e no som, como no jogo.
ACH_META = {
    'first_pomo': ('wooden_pickaxe', 'task'), 'pomo_10': ('iron_pickaxe', 'task'), 'pomo_50': ('diamond', 'goal'),
    'pomo_100': ('nether_star', 'challenge'), 'hours_10': ('clock_00', 'challenge'), 'day_2h': ('diamond_pickaxe', 'goal'),
    'task_1': ('book', 'task'), 'task_10': ('brick', 'task'), 'task_50': ('painting', 'challenge'),
    'goal_1': ('experience_bottle', 'task'), 'goal_5': ('golden_apple', 'challenge'), 'streak_3': ('emerald', 'task'),
    'streak_7': ('netherite_ingot', 'challenge'), 'subj_3': ('item_frame', 'goal'), 'long_1': ('cake', 'goal'),
    'night': ('feather', 'task'), 'early': ('bread', 'task'), 'notes_500': ('writable_book', 'task'),
}
TOAST_TITLES = {'task': ('Conquista feita!', (1, 1, 0)), 'goal': ('Objetivo alcançado!', (1, 1, 0)),
                'challenge': ('Desafio completo!', (1, .33, 1))}
MESES = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']


def now_hour():
    return datetime.now().hour


# id, título, descrição, progresso (atual, alvo), unidade
ACHIEVEMENTS = [
    ('first_pomo', 'Mãos à Obra', 'Complete seu primeiro pomodoro.', lambda a: (a.total_pomos(), 1), ''),
    ('pomo_10', 'Minerador', 'Complete 10 pomodoros.', lambda a: (a.total_pomos(), 10), ''),
    ('pomo_50', 'Veio de Diamante', 'Complete 50 pomodoros.', lambda a: (a.total_pomos(), 50), ''),
    ('pomo_100', 'Sinalizador Ativado', 'Complete 100 pomodoros.', lambda a: (a.total_pomos(), 100), ''),
    ('hours_10', 'Maratonista', 'Acumule 10 horas de foco.', lambda a: (int(a.total_mins() // 60), 10), 'h'),
    ('day_2h', 'Mineração Intensa', 'Foque por 2 horas em um único dia.', lambda a: (int(max(a.S['pomo']['mins'].values(), default=0)), 120), 'min'),
    ('task_1', 'Lista de Crafting', 'Conclua sua primeira tarefa.', lambda a: (a.tasks_done(), 1), ''),
    ('task_10', 'Construtor', 'Conclua 10 tarefas.', lambda a: (a.tasks_done(), 10), ''),
    ('task_50', 'Arquiteto', 'Conclua 50 tarefas.', lambda a: (a.tasks_done(), 50), ''),
    ('goal_1', 'Meta Batida', 'Bata a meta diária de pomodoros.', lambda a: (a.goal_days(), 1), ''),
    ('goal_5', 'Sem Falhar', 'Bata a meta diária em 5 dias.', lambda a: (a.goal_days(), 5), 'dias'),
    ('streak_3', 'Rotina de Aldeão', 'Estude 3 dias seguidos.', lambda a: (a.streak(), 3), 'dias'),
    ('streak_7', 'Semana de Netherita', 'Estude 7 dias seguidos.', lambda a: (a.streak(), 7), 'dias'),
    ('subj_3', 'Colecionador', 'Crie 3 matérias.', lambda a: (len(a.S['subjects']), 3), ''),
    ('long_1', 'Descanso do Guerreiro', 'Complete uma pausa longa.', lambda a: (a.stat('longs'), 1), ''),
    ('night', 'Coruja', 'Complete um pomodoro depois das 22h.', lambda a: (a.stat('night'), 1), ''),
    ('early', 'Madrugador', 'Complete um pomodoro entre 5h e 7h.', lambda a: (a.stat('early'), 1), ''),
    ('notes_500', 'Escriba', 'Escreva 500 caracteres nas notas.', lambda a: (len(a.S['notes']), 500), ''),
]

DIRT_TILE = 64   # tamanho de cada bloco na tela (a textura é 16x16, então 64 = 4x)
DIRT_DIM = .40   # 1 = cor original do jogo; menor escurece, para o texto das janelas ler bem


TEX_CACHE = os.path.join(CACHE, 'tex')


def _tex_file(name):
    return os.path.join(TEX_CACHE, name.replace('/', '__'))


def minecraft_textures(names):
    """Lê texturas do Minecraft instalado (uso local; nada vai para o projeto). Cada uma é guardada no cache do usuário
    na primeira vez, então depois não é preciso abrir o jar de dezenas de MB (que custa RAM e tempo)."""
    out, missing = {}, []
    for n in names:
        try:
            with open(_tex_file(n), 'rb') as f:
                out[n] = f.read()
        except OSError:
            missing.append(n)
    if not missing:
        return out
    home = os.path.expanduser('~')
    jars = glob.glob(os.path.join(home, '.minecraft/versions/*/*.jar')) + \
        glob.glob(os.path.join(home, '.local/share/PrismLauncher/libraries/com/mojang/minecraft/*/minecraft-*-client.jar'))
    for jar in sorted(jars, key=os.path.getmtime, reverse=True):
        if not missing:
            break
        try:
            with zipfile.ZipFile(jar) as z:
                have = set(z.namelist())
                for n in [m for m in missing if m in have]:
                    out[n] = z.read(n)
                    missing.remove(n)
                    try:
                        os.makedirs(TEX_CACHE, exist_ok=True)
                        with open(_tex_file(n), 'wb') as f:
                            f.write(out[n])
                    except OSError:
                        pass
        except (OSError, zipfile.BadZipFile):
            continue
    try:  # o índice do jar (34 mil entradas) ocupa MBs de heap; devolve ao sistema
        gc.collect()
        ctypes.CDLL('libc.so.6').malloc_trim(0)
    except (OSError, AttributeError):
        pass
    return out


def minecraft_texture(name):
    return minecraft_textures([name]).get(name)


def make_dirt():
    """Bloco de terra do jogo, ampliado sem suavização (pixelado) e levemente escurecido; cai para a terra própria."""
    fallback = os.path.join(APP_DIR, 'dirt.png')
    out = os.path.join(CACHE, f'dirt-{DIRT_TILE}-{int(DIRT_DIM * 100)}.png')
    if os.path.exists(out):
        return out
    data = minecraft_texture('assets/minecraft/textures/block/dirt.png')
    if not data:
        return fallback
    try:
        os.makedirs(CACHE, exist_ok=True)
        loader = GdkPixbuf.PixbufLoader.new_with_type('png')
        loader.write(data); loader.close()
        pb = loader.get_pixbuf()
        surf = cairo.ImageSurface(cairo.FORMAT_RGB24, DIRT_TILE, DIRT_TILE)
        cr = cairo.Context(surf)
        cr.scale(DIRT_TILE / pb.get_width(), DIRT_TILE / pb.get_height())
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()
        cr.identity_matrix()
        cr.set_source_rgba(0, 0, 0, 1 - DIRT_DIM)
        cr.paint()
        surf.write_to_png(out)
        return out
    except (GLib.Error, OSError, cairo.Error):
        return fallback


def play(path):
    for p in (['paplay'], ['pw-play'], ['aplay', '-q']):
        if shutil.which(p[0]):
            subprocess.Popen(p + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return


def register_fonts():
    """Usa a Monocraft da pasta do app, sem instalar nada no sistema."""
    try:
        fc = ctypes.CDLL('libfontconfig.so.1')
        fc.FcInit()
        for f in ('Monocraft.ttf', 'Monocraft-Bold.ttf'):
            fc.FcConfigAppFontAddFile(None, os.path.join(APP_DIR, 'fonts', f).encode())
    except OSError:
        pass


CSS = f"""
* {{ font-family: Monocraft, monospace; font-size: 14px; color: #3f3f3f; transition: none; }}
window.main {{ background-color: #2a1d12; background-image: url("@DIRT@"); }}
.title {{ color: #fff; font-size: 24px; font-weight: bold; text-shadow: 2px 2px 0 #3f3f3f; }}
.pane {{ background: #c6c6c6; border: 2px solid #000;
         box-shadow: inset 4px 4px 0 #fff, inset -4px -4px 0 #555; }}
.ptitle {{ font-weight: bold; font-size: 16px; }}
.mut {{ color: #666; }}
.dark {{ color: #111; }}
button.mc {{ background-color: #6f6f6f; background-image: none; border: 2px solid #000; border-radius: 0;
             box-shadow: inset 2px 2px 0 #bcbcbc, inset -2px -2px 0 #373737; padding: 6px 14px; outline: none; }}
button.mc label {{ color: #fff; text-shadow: 2px 2px 0 #3f3f3f; }}
button.mc:hover {{ background-color: #6b7bb0; }}
button.mc:hover label {{ color: #ffffa0; }}
button.mc:active {{ box-shadow: inset 2px 2px 0 #373737, inset -2px -2px 0 #bcbcbc; }}
button.del {{ background-color: #8b8b8b; background-image: none; border: 2px solid #000; border-radius: 0; padding: 2px 8px; min-height: 0; min-width: 0;
              box-shadow: inset 2px 2px 0 #c6c6c6, inset -2px -2px 0 #555; outline: none; }}
button.del label {{ color: #a00; font-weight: bold; }}
button.del:hover {{ background-color: #b03030; }}
button.del:hover label {{ color: #fff; text-shadow: 2px 2px 0 #3f3f3f; }}
button.del:active {{ box-shadow: inset 2px 2px 0 #555, inset -2px -2px 0 #c6c6c6; }}
button.tag {{ background: none; border: 0; box-shadow: none; padding: 0 2px; min-height: 0; min-width: 0; outline: none; }}
combobox.mc button {{ background-color: #6f6f6f; background-image: none; border: 2px solid #000; border-radius: 0; padding: 4px 10px;
                      box-shadow: inset 2px 2px 0 #bcbcbc, inset -2px -2px 0 #373737; outline: none; }}
combobox.mc button label, combobox.mc button * {{ color: #fff; text-shadow: 2px 2px 0 #3f3f3f; }}
menu, .menu {{ background: #c6c6c6; border: 2px solid #000; border-radius: 0; padding: 2px; }}
menuitem {{ padding: 6px 12px; border-radius: 0; }}
menuitem label {{ color: #111; }}
menuitem:hover {{ background: #6b7bb0; }}
menuitem:hover label {{ color: #fff; }}

button.calday {{ background-color: #8b8b8b; background-image: none; border: 2px solid #000; border-radius: 0; padding: 4px 6px; min-height: 78px;
                 box-shadow: inset 2px 2px 0 #b4b4b4, inset -2px -2px 0 #555; outline: none; }}
button.calday label {{ color: #1a1a1a; }}
button.calday.l1 {{ background-color: #a9d97a; }}
button.calday.l2 {{ background-color: #7ee02d; }}
button.calday.l3 {{ background-color: #3f9d12; }}
button.calday.l3 label {{ color: #ffffff; }}
button.calday.gold {{ background-color: #ffaa00; box-shadow: inset 2px 2px 0 #ffe080, inset -2px -2px 0 #a56a00; }}
button.calday:hover {{ border-color: #ffffff; }}
button.calday.today {{ border-color: #ffffff; box-shadow: 0 0 0 3px #ffff55; }}
.achrow {{ background: #a8a8a8; border: 2px solid; border-color: #fff #555 #555 #fff; padding: 8px 12px; }}
.achrow.locked {{ background: #8b8b8b; }}
.achrow.locked label {{ color: #555; }}
button.tab {{ background-color: #6f6f6f; background-image: none; border: 2px solid #000; border-bottom: 0;
              border-radius: 0; box-shadow: inset 2px 2px 0 #bcbcbc; padding: 8px 18px; outline: none; }}
button.tab label {{ color: #e0e0e0; text-shadow: 2px 2px 0 #3f3f3f; }}
button.tab:hover {{ background-color: #6b7bb0; }}
button.tab.on {{ background-color: #c6c6c6; box-shadow: inset 2px 2px 0 #fff; }}
button.tab.on label {{ color: #3f3f3f; text-shadow: none; font-weight: bold; }}
entry.mc, textview.mc text, textview.mc {{ background-color: #000; color: #fff; caret-color: #fff; }}
entry.mc {{ border: 2px solid #a0a0a0; border-radius: 0; box-shadow: none; padding: 7px 8px; min-height: 0; }}
entry.mc:focus {{ border-color: #fff; }}
textview.mc {{ padding: 8px; }}
spinbutton.mc {{ color: #fff; background-color: #000; background-image: none; border: 2px solid #a0a0a0; border-radius: 0; box-shadow: none; }}
spinbutton.mc text, spinbutton.mc entry, spinbutton.mc > * {{ color: #fff; background-color: #000; background-image: none; box-shadow: none; }}
spinbutton.mc button {{ color: #fff; }}
spinbutton.mc button {{ background-color: #6f6f6f; background-image: none; border-radius: 0; border: 0; box-shadow: none; }}
spinbutton.mc button image {{ color: #fff; }}
.slot {{ background: #8b8b8b; border: 2px solid; border-color: #373737 #fff #fff #373737; }}
list.slot {{ background: #8b8b8b; }}
row.item {{ background: #a8a8a8; border: 2px solid; border-color: #fff #555 #555 #fff; margin: 2px 4px; padding: 6px 8px; }}
row.item:hover {{ background: #b8b8c8; }}
row.item:selected {{ background: #6b7bb0; border-color: #fff; }}
row.item:selected label {{ color: #fff; }}
check {{ background: #000; border: 2px solid #a0a0a0; border-radius: 0; min-width: 18px; min-height: 18px; -gtk-icon-source: none; }}
check:checked {{ background: #7ee02d; box-shadow: inset 0 0 0 3px #000; }}
progressbar trough {{ background: #000; border: 2px solid #373737; border-radius: 0; min-height: 14px; }}
progressbar progress {{ background: #7ee02d; border-radius: 0; border: 0; min-height: 14px; box-shadow: inset 0 3px 0 #b8ff7a; }}
.modeon {{ background: #7ee02d; border: 2px solid #000; padding: 4px 14px; }}
.modeon label {{ color: #fff; text-shadow: 2px 2px 0 #3f3f3f; }}
.modeoff {{ background: #8b8b8b; border: 2px solid #000; padding: 4px 14px; }}
.modeoff label {{ color: #444; }}
.kpi {{ background: #8b8b8b; border: 2px solid; border-color: #373737 #fff #fff #373737; padding: 10px 14px; }}
.kpibig {{ font-size: 28px; font-weight: bold; color: #111; }}
frame.group {{ border: 2px solid #555; border-radius: 0; box-shadow: 2px 2px 0 #fff; }}
frame.group > label {{ font-weight: bold; background: #c6c6c6; padding: 0 6px; margin-left: 10px; }}
.status {{ background: rgba(0,0,0,.7); border-top: 2px solid #000; padding: 6px 12px; }}
.status label {{ color: #fff; }}
.cell {{ border: 2px solid #555; background: rgba(0,0,0,.4); padding: 2px 10px; }}
scrollbar slider {{ background: #6f6f6f; border-radius: 0; min-width: 12px; }}
scrollbar trough {{ background: #444; }}
tooltip, tooltip * {{ background: #100010; color: #fff; border-radius: 0; }}
"""


# ---------------------------------------------------------------- app
class Estudomaxing(Gtk.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.NON_UNIQUE if os.environ.get('ESTUDOMAXING_DATA_DIR') else Gio.ApplicationFlags.FLAGS_NONE
        super().__init__(application_id='local.estudomaxing', flags=flags)
        GLib.set_prgname('estudomaxing')
        GLib.set_application_name('Estudomaxing')
        self.win = None
        self.S = normalize(None)
        self.view_date = today()
        self.sel = None
        self.cur_subj = None
        self.cycle_n = 0  # focos concluídos desde a última pausa longa
        self._tick_s, self._frac = None, -1.0
        self.toast_q, self.toast_on, self.last_snd = [], False, 0.0
        self.toast_cur, self.toast_p, self.toast_t0, self.toast_anim, self._tick = None, 0.0, 0.0, None, True
        self._spr = {}  # texturas do jogo já carregadas
        self.toast_snd = None
        self.cal_month = date.today().replace(day=1)
        self.course_open = None  # seções abertas na aba Curso (None = abre a da próxima aula)
        self.subj_win = None
        self.tab = 'estudo'
        self.P = {'mode': 'foco', 'end': None, 'left': None}
        self.pomo_timer = None
        self.save_timer = None
        self.last_day = today()
        self.cpu_last = None
        self.click_snd = self.done_snd = self.goal_snd = None

    # ---- ciclo de vida
    def do_startup(self):
        Gtk.Application.do_startup(self)
        register_fonts()
        css = Gtk.CssProvider()
        css.load_from_data(CSS.replace('@DIRT@', make_dirt()).encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        try:
            self.click_snd, self.done_snd, self.goal_snd = make_sounds()
            self.toast_snd = minecraft_sound('minecraft/sounds/ui/toast/in.ogg') or self.goal_snd  # toast comum; o desafio usa o goal_snd
        except OSError:
            pass
        raw = read_file(DATA)
        self.S = normalize(raw)
        if raw is not None:  # não faz backup de um arquivo corrompido
            auto_backup()

    def do_activate(self):
        if self.win:
            self.win.present()
            return
        self.build()
        self.win.show_all()
        self.show_tab('estudo', sound=False)
        self.refresh_all()
        self.check_ach(silent=True)  # o que já foi conquistado antes não vira uma enxurrada de avisos
        GLib.timeout_add_seconds(1, self.on_clock)
        GLib.timeout_add_seconds(3, self.on_sys)
        self.on_sys()

    def do_shutdown(self):
        self.flush()
        Gtk.Application.do_shutdown(self)

    # ---- persistência (com atraso curto para não gravar a cada tecla)
    def save(self):
        if self.save_timer is None:
            self.save_timer = GLib.timeout_add(200, self._save_now)

    def _save_now(self):
        self.save_timer = None
        write_file(self.S)
        return False

    def flush(self):
        if self.save_timer is not None:
            GLib.source_remove(self.save_timer)
            self.save_timer = None
            write_file(self.S)

    # ---- construção da interface
    def build(self):
        self.win = Gtk.ApplicationWindow(application=self, title='Estudomaxing')
        self.win.get_style_context().add_class('main')
        self.win.set_default_size(1280, 800)
        self.win.set_size_request(820, 560)
        try:
            self.win.set_icon_from_file(os.path.join(APP_DIR, 'icon.png'))
        except GLib.Error:
            pass
        self.win.connect('focus-in-event', lambda *_: self.win.set_urgency_hint(False))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        overlay = Gtk.Overlay()
        self.win.add(overlay)
        overlay.add(root)

        head = Gtk.Box(spacing=12, margin_top=12, margin_start=16, margin_bottom=4)
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(os.path.join(APP_DIR, 'icon.png'), 40, 40, True)
        head.add(Gtk.Image.new_from_pixbuf(pb.scale_simple(40, 40, GdkPixbuf.InterpType.NEAREST)))
        t = Gtk.Label(label='Estudomaxing')
        t.get_style_context().add_class('title')
        head.add(t)
        head.pack_end(self.mcbutton('Backup', self.open_backup), False, False, 16)
        root.pack_start(head, False, False, 0)

        tabs = Gtk.Box(spacing=6, margin_start=16, margin_top=6)
        self.tab_btn = {}
        for key, label in (('estudo', 'Estudo'), ('curso', 'Curso'), ('dash', 'Dashboard'), ('cal', 'Calendário'), ('conq', 'Conquistas')):
            b = Gtk.Button(label=label)
            b.get_style_context().add_class('tab')
            b.connect('clicked', lambda _b, k=key: self.show_tab(k))
            tabs.add(b)
            self.tab_btn[key] = b
        root.pack_start(tabs, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_margin_start(16); self.stack.set_margin_end(16); self.stack.set_margin_top(12); self.stack.set_margin_bottom(14)
        self.stack.add_named(self.build_estudo(), 'estudo')
        self.stack.add_named(self.build_course(), 'curso')
        self.stack.add_named(self.build_dash(), 'dash')
        self.stack.add_named(self.build_cal(), 'cal')
        self.stack.add_named(self.build_conq(), 'conq')
        root.pack_start(self.stack, True, True, 0)
        root.pack_start(self.build_status(), False, False, 0)

        # aviso de conquista como o do Minecraft: desliza pelo canto superior direito; não bloqueia cliques
        self.overlay = overlay
        self.toast_box = Gtk.DrawingArea()
        self.toast_box.set_size_request(TOAST_W, TOAST_H)
        self.toast_box.connect('draw', self.draw_toast)
        self.toast_box.set_no_show_all(True)
        overlay.add_overlay(self.toast_box)
        overlay.set_overlay_pass_through(self.toast_box, True)
        overlay.connect('get-child-position', self.on_child_pos)

    def pane(self, title, child, vexpand=True):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=vexpand)
        box.get_style_context().add_class('pane')
        lab = Gtk.Label(label=title, xalign=0, margin_top=14, margin_start=18)
        lab.get_style_context().add_class('ptitle')
        box.pack_start(lab, False, False, 0)
        child.set_margin_start(18); child.set_margin_end(18); child.set_margin_top(8); child.set_margin_bottom(18)
        box.pack_start(child, True, True, 0)
        return box

    def mcbutton(self, label, cb):
        b = Gtk.Button(label=label)
        b.get_style_context().add_class('mc')
        b.connect('clicked', cb)
        return b

    def build_estudo(self):
        grid = Gtk.Box(spacing=14, homogeneous=False)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        left.set_size_request(380, -1)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, hexpand=True)
        grid.pack_start(left, False, False, 0)
        grid.pack_start(right, True, True, 0)

        # --- pomodoro
        pm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        modes = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.m_foco, self.m_pausa, self.m_longa = Gtk.Label(label='FOCO'), Gtk.Label(label='PAUSA'), Gtk.Label(label='LONGA')
        for m in (self.m_foco, self.m_pausa, self.m_longa):
            modes.add(m)
        pm.add(modes)
        self.clock = Gtk.DrawingArea()
        self.clock.set_size_request(-1, 130)
        self.clock.connect('draw', self.draw_clock)
        pm.add(self.clock)
        self.prog = Gtk.ProgressBar()
        pm.add(self.prog)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.b_go = self.mcbutton('Iniciar', self.on_go)
        btns.add(self.b_go); btns.add(self.mcbutton('Zerar', self.on_reset)); btns.add(self.mcbutton('Pular', self.on_skip))
        pm.add(btns)
        self.task_lbl = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.task_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        pm.add(self.task_lbl)
        self.cycle_lbl = Gtk.Label()
        self.cycle_lbl.get_style_context().add_class('mut')
        pm.add(self.cycle_lbl)
        self.tomatoes = Gtk.Label()
        pm.add(self.tomatoes)
        self.goal_lbl = Gtk.Label()
        pm.add(self.goal_lbl)
        self.goal_bar = Gtk.ProgressBar()
        pm.add(self.goal_bar)
        cfg = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.sp_focus = Gtk.SpinButton.new_with_range(1, 240, 1)
        self.sp_rest = Gtk.SpinButton.new_with_range(1, 240, 1)
        for sp in (self.sp_focus, self.sp_rest):
            sp.get_style_context().add_class('mc'); sp.set_width_chars(3)
        self.sp_focus.set_value(self.S['pomo']['focus']); self.sp_rest.set_value(self.S['pomo']['rest'])
        self.sp_focus.connect('value-changed', self.on_cfg); self.sp_rest.connect('value-changed', self.on_cfg)
        for w in (Gtk.Label(label='Foco'), self.sp_focus, Gtk.Label(label='Pausa'), self.sp_rest, Gtk.Label(label='min')):
            cfg.add(w)
        pm.add(cfg)
        cfg3 = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.sp_long = Gtk.SpinButton.new_with_range(1, 240, 1)
        self.sp_cycle = Gtk.SpinButton.new_with_range(2, 12, 1)
        self.sp_long.set_value(self.S['pomo']['long']); self.sp_cycle.set_value(self.S['pomo']['cycle'])
        for sp in (self.sp_long, self.sp_cycle):  # eventos só depois dos valores, senão um sobrescreve o outro
            sp.get_style_context().add_class('mc'); sp.set_width_chars(3); sp.connect('value-changed', self.on_cfg)
        self.sp_cycle.set_tooltip_text('Quantos focos seguidos até a pausa longa.')
        self.sp_long.set_tooltip_text('Duração da pausa longa, em minutos.')
        for w in (Gtk.Label(label='Longa'), self.sp_long, Gtk.Label(label='a cada'), self.sp_cycle):
            cfg3.add(w)
        pm.add(cfg3)
        cfg2 = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.sp_goal = Gtk.SpinButton.new_with_range(0, 50, 1)
        self.sp_goal.get_style_context().add_class('mc'); self.sp_goal.set_width_chars(3)
        self.sp_goal.set_value(self.S['goal'])
        self.sp_goal.set_tooltip_text('Pomodoros que você quer fazer por dia. 0 desliga a meta.')
        self.sp_goal.connect('value-changed', self.on_goal)
        for w in (Gtk.Label(label='Meta'), self.sp_goal, Gtk.Label(label='pomodoros/dia')):
            cfg2.add(w)
        pm.add(cfg2)
        left.pack_start(self.pane('Pomodoro', pm, vexpand=False), False, False, 0)

        # --- sistema
        sy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.s_kernel, self.s_cpu, self.s_mem, self.s_up = (Gtk.Label(xalign=1) for _ in range(4))
        self.cpu_bar, self.mem_bar = Gtk.ProgressBar(), Gtk.ProgressBar()
        for name, val, bar in (('Kernel', self.s_kernel, None), ('CPU', self.s_cpu, self.cpu_bar),
                               ('Memória', self.s_mem, self.mem_bar), ('Ligado há', self.s_up, None)):
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            line = Gtk.Box()
            line.pack_start(Gtk.Label(label=name, xalign=0), True, True, 0)
            line.pack_end(val, False, False, 0)
            row.add(line)
            if bar:
                row.add(bar)
            sy.add(row)
        left.pack_start(self.pane('Sistema', sy), True, True, 0)

        # --- checklist
        ck = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        nav = Gtk.Box(spacing=8)
        nav.pack_start(self.mcbutton('◀', lambda *_: self.go_day(-1)), False, False, 0)
        self.day_lbl = Gtk.Label(xalign=.5)
        nav.pack_start(self.day_lbl, True, True, 0)
        nav.pack_end(self.mcbutton('▶', lambda *_: self.go_day(1)), False, False, 0)
        ck.add(nav)
        add = Gtk.Box(spacing=8)
        self.entry = Gtk.Entry(placeholder_text='O que vou estudar?', hexpand=True)
        self.entry.get_style_context().add_class('mc')
        self.entry.connect('activate', self.on_add)
        add.pack_start(self.entry, True, True, 0)
        add.pack_end(self.mcbutton('Adicionar', self.on_add), False, False, 0)
        ck.add(add)
        srow = Gtk.Box(spacing=8)
        srow.add(Gtk.Label(label='Matéria:'))
        self.subj_combo = Gtk.ComboBoxText()
        self.subj_combo.get_style_context().add_class('mc')
        self.subj_combo.connect('changed', self.on_combo)
        srow.add(self.subj_combo)
        srow.pack_end(self.mcbutton('Gerenciar matérias', self.open_subjects), False, False, 0)
        ck.add(srow)
        self.refresh_combo()
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.get_style_context().add_class('slot')
        self.listbox = Gtk.ListBox()
        self.listbox.get_style_context().add_class('slot')
        self.listbox.connect('row-selected', self.on_row_selected)
        sw.add(self.listbox)
        self.list_sw = sw
        ck.pack_start(sw, True, True, 0)
        foot = Gtk.Box(spacing=8)
        self.count_lbl = Gtk.Label(xalign=0, wrap=True)
        self.count_lbl.get_style_context().add_class('mut')
        foot.pack_start(self.count_lbl, True, True, 0)
        foot.pack_end(self.mcbutton('Trazer pendentes', self.on_carry), False, False, 0)
        ck.add(foot)
        right.pack_start(self.pane('Checklist do dia', ck), True, True, 0)

        # --- notas
        self.notes = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.notes.get_style_context().add_class('mc')
        self.notes.get_buffer().set_text(self.S['notes'])
        self.notes.get_buffer().connect('changed', self.on_notes)
        nsw = Gtk.ScrolledWindow(vexpand=True)
        nsw.add(self.notes)
        right.pack_start(self.pane('Notas', nsw), True, True, 0)
        right.get_children()[0].set_vexpand(True)
        return grid

    def build_dash(self):
        self.dash_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.add(self.dash_box)
        self.dash_sw = sw
        return self.pane('Dashboard', sw)

    def build_status(self):
        bar = Gtk.Box(spacing=8)
        bar.get_style_context().add_class('status')
        self.st_pomo, self.st_tasks, self.st_clock = Gtk.Label(), Gtk.Label(), Gtk.Label()
        self.st_bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        self.st_bar.set_size_request(90, -1)
        for w in (self.st_pomo, self.st_tasks, self.st_clock):
            w.get_style_context().add_class('cell')
        bar.add(self.st_pomo)
        tb = Gtk.Box(spacing=10)
        tb.get_style_context().add_class('cell')
        tb.add(Gtk.Label(label='Tarefas:'))
        tb.add(self.st_tasks)
        tb.add(self.st_bar)
        bar.add(tb)
        bar.pack_end(self.st_clock, False, False, 0)
        return bar

    # ---- abas
    def release_tab(self, key):
        """Ao sair de uma aba pesada, descarta os widgets dela (são refeitos ao voltar) e devolve a memória ao sistema."""
        boxes = {'curso': [self.course_box], 'dash': [self.dash_box], 'conq': [self.ach_box], 'cal': [self.cal_grid, self.cal_sum]}.get(key)
        if not boxes:
            return
        for b in boxes:
            for c in b.get_children():
                b.remove(c)
        gc.collect()
        try:
            ctypes.CDLL('libc.so.6').malloc_trim(0)
        except (OSError, AttributeError):
            pass

    def show_tab(self, key, sound=True):
        if sound and key != self.tab and self.click_snd:
            play(self.click_snd)
        if key != self.tab:
            self.release_tab(self.tab)
        self.tab = key
        self.stack.set_visible_child_name(key)
        for k, b in self.tab_btn.items():
            ctx = b.get_style_context()
            ctx.add_class('on') if k == key else ctx.remove_class('on')
        if key == 'dash':
            self.render_dash()
        elif key == 'curso':
            self.render_course()
        elif key == 'cal':
            self.render_cal()
        elif key == 'conq':
            self.render_ach()

    # ---- backup e exportação
    def pick_file(self, title, save, name, pattern):
        dlg = Gtk.FileChooserDialog(title=title, transient_for=self.win,
                                    action=Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
        dlg.add_buttons('Cancelar', Gtk.ResponseType.CANCEL, 'Salvar' if save else 'Abrir', Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name(pattern[0]); flt.add_pattern(pattern[1])
        dlg.add_filter(flt)
        dlg.set_current_folder(os.path.expanduser('~'))
        if save:
            dlg.set_current_name(name)
            dlg.set_do_overwrite_confirmation(True)
        path = dlg.get_filename() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        return path

    def confirm(self, text):
        dlg = Gtk.MessageDialog(transient_for=self.win, modal=True, message_type=Gtk.MessageType.QUESTION,
                                buttons=Gtk.ButtonsType.NONE, text=text)
        dlg.add_buttons('Cancelar', Gtk.ResponseType.CANCEL, 'Substituir', Gtk.ResponseType.OK)
        ok = dlg.run() == Gtk.ResponseType.OK
        dlg.destroy()
        return ok

    def export_json(self, path):
        self.flush()
        data = {'_app': 'Estudomaxing', '_exportado_em': datetime.now().isoformat(timespec='seconds'), **self.S}
        try:
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except (OSError, TypeError, ValueError) as e:
            return False, f'Não consegui salvar: {getattr(e, "strerror", None) or e}.'
        t, p = summarize(self.S)
        return True, f'Backup salvo: {pl(t, "tarefa", "tarefas")} e {pl(p, "pomodoro", "pomodoros")}.'

    def export_csv(self, path):
        S = self.S
        days = sorted(set(S['pomo']['log']) | set(S['pomo']['mins']) | set(S['pomo']['bysubj']) | {d for d, l in S['checks'].items() if l})
        subs = S['subjects']
        known = {x['id'] for x in subs}
        try:
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:  # BOM + ';' abrem direto no Excel/LibreOffice em pt-BR
                w = csv.writer(f, delimiter=';')
                w.writerow(['Data', 'Pomodoros', 'Foco (min)', 'Tarefas concluídas', 'Tarefas total']
                           + [csv_safe(f'{x["name"]} (min)') for x in subs] + ['Sem matéria (min)'])
                for d in days:
                    st = self.day_stats(d)
                    by = S['pomo']['bysubj'].get(d, {})
                    w.writerow([d, int(st['pomos']), round(st['mins']), st['done'], st['total']]
                               + [round(by.get(x['id'], 0)) for x in subs]
                               + [round(sum(m for k, m in by.items() if k == '' or k not in known))])
            os.replace(tmp, path)
        except (OSError, ValueError) as e:
            return False, f'Não consegui salvar: {getattr(e, "strerror", None) or e}.'
        return True, f'Planilha salva: {pl(len(days), "dia", "dias")}.'

    def import_state(self, path, label='Importado'):
        state, err = parse_backup(path)
        if err:
            return False, err
        self.flush()
        make_safety_backup()  # antes de substituir qualquer coisa
        self.S = state
        write_file(self.S)
        self.apply_state()
        t, p = summarize(state)
        return True, f'{label}: {pl(t, "tarefa", "tarefas")} e {pl(p, "pomodoro", "pomodoros")}. Uma cópia do que existia antes foi guardada.'

    def apply_state(self):
        """Atualiza toda a interface depois de trocar os dados (sem os campos se sobrescreverem)."""
        p = self.S['pomo']
        for sp, val, fn in ((self.sp_focus, p['focus'], self.on_cfg), (self.sp_rest, p['rest'], self.on_cfg),
                            (self.sp_long, p['long'], self.on_cfg), (self.sp_cycle, p['cycle'], self.on_cfg),
                            (self.sp_goal, self.S['goal'], self.on_goal)):
            sp.handler_block_by_func(fn); sp.set_value(val); sp.handler_unblock_by_func(fn)
        buf = self.notes.get_buffer()
        buf.handler_block_by_func(self.on_notes); buf.set_text(self.S['notes']); buf.handler_unblock_by_func(self.on_notes)
        self.sel, self.cur_subj, self.cycle_n = None, None, 0
        self.view_date, self.cal_month = today(), date.today().replace(day=1)
        if not self.P['end']:
            self.P['left'] = None
        self.refresh_combo(); self.refresh_all()
        {'dash': self.render_dash, 'cal': self.render_cal, 'conq': self.render_ach, 'curso': self.render_course}.get(self.tab, lambda: None)()
        self.check_ach(silent=True)

    def open_backup(self, *_):
        if getattr(self, 'bk_win', None):
            self.bk_win.present()
            return
        w = Gtk.Window(title='Backup', transient_for=self.win, modal=True, window_position=Gtk.WindowPosition.CENTER_ON_PARENT)
        w.get_style_context().add_class('main')
        w.set_default_size(560, 560)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        info = Gtk.Label(label=f'Seus dados: {DATA}', xalign=0, wrap=True)
        info.get_style_context().add_class('mut')
        body.add(info)
        row = Gtk.Box(spacing=8)
        row.add(self.mcbutton('Exportar backup', self.on_export_json))
        row.add(self.mcbutton('Exportar planilha', self.on_export_csv))
        row.add(self.mcbutton('Importar...', self.on_import))
        body.add(row)
        self.bk_msg = Gtk.Label(xalign=0, wrap=True)
        body.add(self.bk_msg)
        body.add(Gtk.Label(label='Backups automáticos (um por dia, os 14 mais recentes):', xalign=0, wrap=True))
        self.bk_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.get_style_context().add_class('slot')
        sw.add(self.bk_list)
        body.pack_start(sw, True, True, 0)
        foot = Gtk.Box(spacing=8)
        foot.add(self.mcbutton('Abrir pasta', lambda *_: subprocess.Popen(['xdg-open', BACKUP_DIR if os.path.isdir(BACKUP_DIR) else DATA_DIR],
                                                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if shutil.which('xdg-open') else None))
        foot.pack_end(self.mcbutton('Fechar', lambda *_: w.destroy()), False, False, 0)
        body.add(foot)
        outer = self.pane('Backup e dados', body)
        outer.set_margin_start(14); outer.set_margin_end(14); outer.set_margin_top(14); outer.set_margin_bottom(14)
        w.add(outer)
        w.connect('destroy', lambda *_: setattr(self, 'bk_win', None))
        self.bk_win = w
        self.fill_backups()
        w.show_all()

    def bk_say(self, ok, msg):
        self.bk_msg.set_markup(f'<span foreground="{"#1b6e0a" if ok else "#a00000"}">{esc(msg)}</span>')

    def fill_backups(self):
        for c in self.bk_list.get_children():
            self.bk_list.remove(c)
        files = list_backups()
        if not files:
            ph = Gtk.Label(label='Nenhum ainda. O primeiro é criado na próxima vez que o app abrir.', margin=12, wrap=True, xalign=0)
            ph.get_style_context().add_class('mut')
            self.bk_list.add(ph)
        for path in files:
            day = DAILY_RE.match(os.path.basename(path)).group(1)
            state, _err = parse_backup(path)
            row = Gtk.Box(spacing=10, margin=6)
            if state:
                t, p = summarize(state)
                row.pack_start(Gtk.Label(label=f'{br(day)}  ·  {pl(t, "tarefa", "tarefas")}  ·  {pl(p, "pomodoro", "pomodoros")}', xalign=0), True, True, 0)
                row.add(self.mcbutton('Restaurar', lambda _b, path=path: self.on_restore(path)))
            else:
                row.pack_start(Gtk.Label(label=f'{br(day)}  ·  ilegível', xalign=0), True, True, 0)
            self.bk_list.add(row)
        self.bk_list.show_all()

    def on_export_json(self, *_):
        path = self.pick_file('Exportar backup', True, f'estudomaxing-backup-{today()}.json', ('Backup JSON', '*.json'))
        if path:
            self.bk_say(*self.export_json(path))

    def on_export_csv(self, *_):
        path = self.pick_file('Exportar planilha', True, f'estudomaxing-historico-{today()}.csv', ('Planilha CSV', '*.csv'))
        if path:
            self.bk_say(*self.export_csv(path))

    def on_import(self, *_):
        path = self.pick_file('Importar backup', False, '', ('Backup JSON', '*.json'))
        if not path:
            return
        state, err = parse_backup(path)
        if err:
            self.bk_say(False, err)
            return
        t, p = summarize(state)
        if self.confirm(f'Substituir TODOS os dados atuais pelo backup ({pl(t, "tarefa", "tarefas")}, {pl(p, "pomodoro", "pomodoros")})? '
                        'Uma cópia do que existe agora é guardada antes.'):
            self.bk_say(*self.import_state(path))
            self.fill_backups()

    def on_restore(self, path):
        if self.confirm('Substituir TODOS os dados atuais por este backup? Uma cópia do que existe agora é guardada antes.'):
            self.bk_say(*self.import_state(path, 'Restaurado'))
            self.fill_backups()

    # ---- curso
    def course(self):
        return self.S['course']

    def lesson(self, lid):
        c = self.S['course']
        return next((x for x in c['items'] if x['id'] == lid), None) if c else None

    def next_lesson(self):
        c = self.S['course']
        return next((x for x in c['items'] if not x['done']), None) if c else None

    def sync_lesson(self, t):
        """Marcar a tarefa de uma aula como feita (ou desmarcar) acompanha a aula na trilha."""
        ls = self.lesson(t.get('lesson'))
        if ls and ls['done'] != t['done']:
            ls['done'] = t['done']
            self.save()
            if self.tab == 'curso':
                self.render_course()

    def pending_lessons(self):
        return {t['lesson'] for t in self.all_tasks() if t.get('lesson') and not t['done']}

    def course_subject(self):
        name = self.S['course']['name']
        sj = next((x for x in self.S['subjects'] if x['name'].lower() == name.lower()), None)
        return (sj or self.add_subject(name) or {'id': None})['id']

    def course_pull(self, *_):
        """Põe as próximas aulas (na ordem, sem repetir as que já estão no checklist) nas tarefas de hoje."""
        c = self.S['course']
        if not c:
            return 0
        pend = self.pending_lessons()
        take = [x for x in c['items'] if not x['done'] and x['id'] not in pend][:c['per_day']]
        if not take:
            self.say_course('Nada novo para puxar: as próximas aulas já estão no checklist.' if c['items'] and any(not x['done'] for x in c['items'])
                                     else 'Curso concluído. Parabéns!')
            return 0
        sid = self.course_subject()
        lst = self.S['checks'].setdefault(today(), [])
        for x in take:
            lst.append({'id': f't{time.time_ns()}', 'text': x['title'], 'done': False, 'pomos': 0, 'subj': sid, 'lesson': x['id']})
        self.save(); self.render_check(); self.refresh()
        self.say_course(f'{pl(len(take), "aula adicionada", "aulas adicionadas")} ao checklist de hoje.')
        return len(take)

    def say_course(self, msg):
        self.course_msg_text = msg
        self.course_msg.set_text(msg)

    def course_open_url(self, url):
        if url.startswith('https://') and shutil.which('xdg-open'):
            subprocess.Popen(['xdg-open', url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def course_set_done(self, ls, done):
        ls['done'] = done
        for t in self.all_tasks():  # a tarefa pendente dessa aula acompanha
            if t.get('lesson') == ls['id'] and t['done'] != done:
                t['done'] = done
        self.save(); self.render_check(); self.refresh()  # refresh() já redesenha a aba Curso

    def course_rename(self, entry):
        c = self.S['course']
        if c and entry.get_text().strip():
            c['name'] = clean_text(entry.get_text(), 60) or c['name']
            self.save()

    def course_pace(self, sp):
        if self.S['course']:
            self.S['course']['per_day'] = int(sp.get_value())
            self.save(); self.render_course()

    def course_import(self, *_):
        path = self.pick_file('Importar plano do curso', False, '', ('Plano JSON', '*.json'))
        if not path:
            return
        new, err = parse_plan(path, name=self.S['course']['name'] if self.S['course'] else None)
        if err:
            self.say_course(err)
            return
        old = self.S['course']
        if old and not self.confirm(f'Substituir o curso atual ({len(old["items"])} aulas) por este plano ({len(new["items"])} aulas)? '
                                    'As aulas já feitas continuam marcadas.'):
            return
        self.S['course'] = merge_progress(old, new) if old else new
        self.course_open = None
        self.save(); self.render_course()
        self.say_course(f'Plano importado: {pl(len(new["items"]), "aula", "aulas")}.')

    def ask_text(self, title, default=''):
        dlg = Gtk.Dialog(title=title, transient_for=self.win, modal=True)
        dlg.add_buttons('Cancelar', Gtk.ResponseType.CANCEL, 'OK', Gtk.ResponseType.OK)
        ent = Gtk.Entry(text=default, activates_default=True, margin=12, width_chars=36)
        dlg.get_content_area().add(Gtk.Label(label=title, margin_top=12, margin_start=12, xalign=0))
        dlg.get_content_area().add(ent)
        dlg.set_default_response(Gtk.ResponseType.OK)
        dlg.show_all()
        out = ent.get_text() if dlg.run() == Gtk.ResponseType.OK else None
        dlg.destroy()
        return out

    def course_add(self, *_):
        """Soma outro plano ao fim da trilha (os que já existem não repetem)."""
        path = self.pick_file('Adicionar plano de curso', False, '', ('Plano JSON', '*.json'))
        if not path:
            return
        group = self.ask_text('Nome deste curso na trilha:', os.path.basename(os.path.dirname(os.path.abspath(path))))
        if group is None:
            return
        group = clean_text(group, 60)
        new, err = parse_plan(path, group=group or None)
        if err:
            self.say_course(err)
            return
        c = self.S['course']
        if not c:
            c = self.S['course'] = {'name': group or 'Curso', 'per_day': 2, 'end': '', 'items': []}
        added = append_items(c, new['items'])
        self.save(); self.render_course()
        dup = len(new['items']) - added
        self.say_course(f'{pl(added, "aula adicionada", "aulas adicionadas")}' + (f' ({dup} já estavam na trilha).' if dup else '.'))

    def course_end_changed(self, entry):
        c = self.S['course']
        txt = entry.get_text().strip()
        if not c:
            return
        if not txt:
            c['end'] = ''
        else:
            iso_d = parse_date_text(txt)
            if not iso_d:
                if len(txt) >= 10:
                    self.say_course('Data inválida: use dd/mm/aaaa.')
                return
            c['end'] = iso_d
        self.save()
        self.update_pace()

    def pace_info(self):
        """(texto, aulas por dia necessárias ou None) para terminar até o fim das férias."""
        c = self.S['course']
        left = sum(1 for x in c['items'] if not x['done'])
        if not left:
            return '', None
        if not c.get('end'):
            return 'Defina o fim das férias para calcular o ritmo necessário.', None
        days = (date.fromisoformat(c['end']) - date.today()).days + 1
        if days < 1:
            return f'O fim das férias ({br(c["end"])}) já passou.', None
        need = -(-left // days)
        txt = f'Até {br(c["end"])}: {pl(left, "aula", "aulas")} em {pl(days, "dia", "dias")} = {need} por dia.'
        cur = c['per_day']
        if cur < need:
            fin = add_days(today(), -(-left // cur) - 1)
            txt += f' No ritmo de {cur}/dia termina só em {br(fin)}.'
        return txt, need

    def update_pace(self):
        if getattr(self, 'pace_lbl', None) is None or not self.S['course']:
            return
        txt, need = self.pace_info()
        self.pace_lbl.set_text(txt)
        if getattr(self, 'pace_btn', None) is not None:
            self.pace_btn.set_visible(bool(need and need != self.S['course']['per_day'] and need <= 20))
            if need:
                self.pace_btn.set_label(f'Usar {need} por dia')

    def course_use_need(self, *_):
        _txt, need = self.pace_info()
        if need and self.S['course']:
            self.S['course']['per_day'] = min(20, need)
            self.save(); self.render_course()

    def course_remove(self, *_):
        if self.S['course'] and self.confirm('Remover o curso da trilha? As tarefas já criadas no checklist continuam.'):
            self.S['course'] = None
            self.save(); self.render_course()

    def build_course(self):
        self.course_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.add(self.course_box)
        self.course_sw = sw
        self.course_msg_text = ''
        return self.pane('Curso', sw)

    def render_course(self):
        va = self.course_sw.get_vadjustment()
        keep = va.get_value() if va else 0
        for c in self.course_box.get_children():
            self.course_box.remove(c)
        self.course_msg = Gtk.Label(xalign=0, wrap=True)
        self.course_msg.set_text(self.course_msg_text)
        self.pace_lbl = self.pace_btn = None
        c = self.S['course']
        if not c:
            ph = Gtk.Label(label='Nenhum curso na trilha ainda.\nImporte um plano (JSON com a lista de aulas na ordem: title, section, url).', xalign=0, wrap=True)
            ph.get_style_context().add_class('mut')
            self.course_box.add(ph)
            self.course_box.add(self.mcbutton('Importar plano...', self.course_import))
            self.course_box.add(self.course_msg)
            self.course_box.show_all()
            return
        items = c['items']
        done = sum(1 for x in items if x['done'])
        nxt = self.next_lesson()
        # --- topo: nome, importar/remover
        top = Gtk.Box(spacing=8)
        nm = Gtk.Entry(text=c['name'], hexpand=True, max_length=60)
        nm.get_style_context().add_class('mc')
        nm.connect('changed', self.course_rename)
        top.pack_start(nm, True, True, 0)
        top.add(self.mcbutton('Importar plano...', self.course_import))
        top.add(self.mcbutton('Adicionar plano...', self.course_add))
        top.add(self.mcbutton('Remover', self.course_remove))
        self.course_box.add(top)
        # --- progresso
        pg = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pg.add(Gtk.Label(label=f'Progresso: {done}/{len(items)} aulas ({round(100 * done / len(items))}%)', xalign=0))
        bar = Gtk.ProgressBar(); bar.set_fraction(done / len(items)); pg.add(bar)
        self.course_box.add(pg)
        # --- próxima aula
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class('kpi')
        if nxt:
            idx = items.index(nxt) + 1
            card.add(Gtk.Label(label=f'Próxima aula ({idx}/{len(items)}) - {nxt["section"]}', xalign=0, wrap=True))
            tl = Gtk.Label(xalign=0, wrap=True)
            tl.set_markup(f'<b>{esc(nxt["title"])}</b>')
            card.add(tl)
            row = Gtk.Box(spacing=8)
            row.add(self.mcbutton(f'Puxar {pl(c["per_day"], "aula", "aulas")} para hoje', self.course_pull))
            if nxt['url']:
                row.add(self.mcbutton('Abrir aula', lambda *_: self.course_open_url(nxt['url'])))
            card.add(row)
            left = len(items) - done
            days = -(-left // c['per_day'])
            pace = Gtk.Box(spacing=8)
            sp = Gtk.SpinButton.new_with_range(1, 20, 1)
            sp.get_style_context().add_class('mc'); sp.set_width_chars(2); sp.set_value(c['per_day'])
            sp.connect('value-changed', self.course_pace)
            for w in (Gtk.Label(label='Ritmo:'), sp, Gtk.Label(label=f'aulas por dia - termina em {pl(days, "dia", "dias")} (até {br(add_days(today(), days - 1))})')):
                pace.add(w)
            card.add(pace)
            dl = Gtk.Box(spacing=8)
            end_e = Gtk.Entry(text=br(c['end']) if c.get('end') else '', placeholder_text='dd/mm/aaaa', max_length=10, width_chars=11)
            end_e.get_style_context().add_class('mc')
            end_e.connect('changed', self.course_end_changed)
            dl.add(Gtk.Label(label='Fim das férias:'))
            dl.add(end_e)
            self.pace_btn = self.mcbutton('', self.course_use_need)
            dl.add(self.pace_btn)
            card.add(dl)
            self.pace_lbl = Gtk.Label(xalign=0, wrap=True)
            card.add(self.pace_lbl)
            self.update_pace()
        else:
            card.add(Gtk.Label(label='Curso concluído. Parabéns!', xalign=0))
        card.add(self.course_msg)
        self.course_box.add(card)
        # --- trilha por seção
        pend = self.pending_lessons()
        secs = {}
        for i, x in enumerate(items):
            secs.setdefault(x['section'], []).append((i, x))
        open_set = self.course_open if self.course_open is not None else ({nxt['section']} if nxt else set())
        for sec, lst in secs.items():
            sd = sum(1 for _i, x in lst if x['done'])
            ex = Gtk.Expander()
            ex.set_label(f'{sec}  ({sd}/{len(lst)})')
            ex.set_expanded(sec in open_set)
            ex.connect('notify::expanded', lambda e, _pspec, sec=sec: self.on_course_expand(sec, e.get_expanded()))
            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=6)
            self.fill_section(body, lst, nxt, pend, built=sec in open_set)
            ex.add(body)
            self.course_box.add(ex)
        self.course_box.show_all()
        self.update_pace()  # depois do show_all, que reexibiria o botão de ritmo
        GLib.idle_add(lambda: (self.course_sw.get_vadjustment() or Gtk.Adjustment()).set_value(keep) and False)

    def fill_section(self, body, lst, nxt, pend, built):
        """Linhas das aulas de uma seção. Seção fechada só é montada quando alguém a abre (poupa RAM e tempo)."""
        def build(*_):
            if body.get_children():
                return
            self._fill_rows(body, lst, nxt, pend)
            body.show_all()
        if built:
            self._fill_rows(body, lst, nxt, pend)
        else:
            body.connect('map', build)

    def _fill_rows(self, body, lst, nxt, pend):
        for n, (_i, x) in enumerate(lst, 1):
            r = Gtk.Box(spacing=8)
            r.get_style_context().add_class('achrow')
            if x['done']:
                r.get_style_context().add_class('locked')
            chk = Gtk.CheckButton()
            chk.set_active(x['done'])
            chk.connect('toggled', lambda b, x=x: self.course_set_done(x, b.get_active()))
            r.pack_start(chk, False, False, 0)
            lab = Gtk.Label(xalign=0, wrap=True, hexpand=True)
            lab.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            mark = '-> ' if x is nxt else ''
            txt = esc(f'{n:02d}  {x["title"]}')
            lab.set_markup(f'<b>{mark}{txt}</b>' if x is nxt else (f'<s>{txt}</s>' if x['done'] else txt))
            r.pack_start(lab, True, True, 0)
            if x['id'] in pend:
                tag = Gtk.Label(label='no checklist')
                tag.get_style_context().add_class('mut')
                r.pack_start(tag, False, False, 0)
            if x['url']:
                r.pack_end(self.mcbutton('Abrir', lambda _b, u=x['url']: self.course_open_url(u)), False, False, 0)
            body.add(r)

    def on_course_expand(self, sec, expanded):
        c = self.S['course']
        if self.course_open is None:
            nxt = self.next_lesson()
            self.course_open = {nxt['section']} if nxt else set()
        (self.course_open.add if expanded else self.course_open.discard)(sec)

    # ---- calendário
    def build_cal(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        nav = Gtk.Box(spacing=8)
        nav.pack_start(self.mcbutton('◀', lambda *_: self.cal_go(-1)), False, False, 0)
        self.cal_title = Gtk.Label()
        self.cal_title.get_style_context().add_class('ptitle')
        nav.pack_start(self.cal_title, True, True, 0)
        nav.pack_end(self.mcbutton('▶', lambda *_: self.cal_go(1)), False, False, 0)
        nav.pack_end(self.mcbutton('Hoje', self.cal_today), False, False, 0)
        box.add(nav)
        self.cal_sum = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1,
                                   max_children_per_line=4, column_spacing=10, row_spacing=10)
        box.add(self.cal_sum)
        self.cal_grid = Gtk.Grid(row_spacing=6, column_spacing=6, column_homogeneous=True, row_homogeneous=False)
        box.pack_start(self.cal_grid, True, True, 0)
        self.cal_legend = Gtk.Label(xalign=0)
        box.add(self.cal_legend)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.add(box)
        return self.pane('Calendário', sw)

    def cal_go(self, n):
        t = self.cal_month.year * 12 + self.cal_month.month - 1 + n
        y, m = divmod(t, 12)
        if 1 <= y <= 9999:
            self.cal_month = date(y, m + 1, 1)
            self.render_cal()

    def cal_today(self, *_):
        self.cal_month = date.today().replace(day=1)
        self.render_cal()

    def cal_level(self, p, done):
        g = self.S['goal']
        if g and p >= g:
            return 'gold'
        if p == 0:
            return 'l1' if done else 'l0'
        if g:
            f = p / g
            return 'l1' if f <= 1 / 3 else 'l2' if f <= 2 / 3 else 'l3'
        return 'l1' if p <= 2 else 'l2' if p <= 4 else 'l3'

    def cal_open(self, ds):
        self.view_date = ds
        self.show_tab('estudo')
        self.render_check()

    def render_cal(self):
        y, m = self.cal_month.year, self.cal_month.month
        first = date(y, m, 1)
        ndays = calendar.monthrange(y, m)[1]
        self.cal_title.set_text(f'{MESES[m - 1]} de {y}')
        for c in self.cal_grid.get_children():
            self.cal_grid.remove(c)
        for i, nm in enumerate(DIAS):
            lab = Gtk.Label(label=nm)
            lab.get_style_context().add_class('mut')
            self.cal_grid.attach(lab, i, 0, 1, 1)
        td, by = today(), self.S['pomo']['bysubj']
        tot_p = tot_m = active = goal_days = 0
        best = (0, None)
        for i in range(ndays):
            d = date(y, m, i + 1)
            ds = iso(d)
            st = self.day_stats(ds)
            p = int(st['pomos'])
            tot_p += p; tot_m += st['mins']
            if p or st['done']:
                active += 1
            if self.S['goal'] and p >= self.S['goal']:
                goal_days += 1
            if p > best[0]:
                best = (p, ds)
            col, row = d.weekday(), 1 + (first.weekday() + i) // 7
            btn = Gtk.Button()
            ctx = btn.get_style_context()
            ctx.add_class('calday'); ctx.add_class(self.cal_level(p, st['done']))
            if ds == td:
                ctx.add_class('today')
            lines = [f'<b>{i + 1}</b>']
            if p:
                lines.append(f'x{p}')
            if st['total']:
                lines.append(f'{st["done"]}/{st["total"]}')
            subs = [(sid, mm) for sid, mm in by.get(ds, {}).items() if mm > 0]
            if subs:
                sw = ''
                for sid, mm in sorted(subs, key=lambda x: -x[1])[:5]:
                    sj = self.subj(sid)
                    sw += f'<span background="{sj["color"] if sj else "#555555"}">  </span> '
                lines.append(sw)
            lab = Gtk.Label(xalign=0, yalign=0)
            lab.set_markup('\n'.join(lines))
            btn.add(lab)
            tip = [f'{br(ds)}: {p} {"pomodoro" if p == 1 else "pomodoros"}, {hm(st["mins"])} de foco', f'{st["done"]}/{st["total"]} tarefas']
            for sid, mm in sorted(subs, key=lambda x: -x[1]):
                tip.append(f'{(self.subj(sid) or {"name": "Sem matéria"})["name"]}: {hm(mm)}')
            btn.set_tooltip_text('\n'.join(tip))
            btn.connect('clicked', lambda _b, ds=ds: self.cal_open(ds))
            self.cal_grid.attach(btn, col, row, 1, 1)
        for c in self.cal_sum.get_children():
            self.cal_sum.remove(c)
        g = self.S['goal']
        for title, big, sub in (('Foco no mês', hm(tot_m), f'{tot_p} {"pomodoro" if tot_p == 1 else "pomodoros"}'), ('Dias estudados', f'{active}/{ndays}', 'com pomodoro ou tarefa feita'),
                                ('Meta batida', f'{goal_days} {"dia" if goal_days == 1 else "dias"}' if g else '--', f'meta de {g} por dia' if g else 'defina a meta no Pomodoro'),
                                ('Melhor dia', f'{best[0]} {"pomodoro" if best[0] == 1 else "pomodoros"}' if best[1] else '--', br(best[1]) if best[1] else 'sem registro')):
            k = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            k.get_style_context().add_class('kpi')
            k.add(Gtk.Label(label=title, xalign=0))
            big_l = Gtk.Label(label=big, xalign=0)
            big_l.get_style_context().add_class('kpibig')
            k.add(big_l)
            k.add(Gtk.Label(label=sub, xalign=0, wrap=True))
            self.cal_sum.add(k)
        sw = lambda c: f'<span background="{c}">   </span>'
        self.cal_legend.set_markup(f'{sw("#8b8b8b")} sem estudo   {sw("#a9d97a")} pouco   {sw("#7ee02d")} médio   {sw("#3f9d12")} quase na meta   {sw("#ffaa00")} meta batida')
        self.cal_grid.show_all(); self.cal_sum.show_all()

    # ---- conquistas
    def total_pomos(self): return int(sum(self.S['pomo']['log'].values()))
    def total_mins(self): return sum(self.S['pomo']['mins'].values())
    def tasks_done(self): return sum(1 for t in self.all_tasks() if t['done'])
    def stat(self, k): return int(self.S['stats'].get(k, 0))

    def goal_days(self):
        g = self.S['goal']
        return sum(1 for v in self.S['pomo']['log'].values() if g and v >= g)

    def check_ach(self, ids=None, silent=False):
        new = []
        for aid, title, _desc, fn, _unit in ACHIEVEMENTS:
            if aid in self.S['ach'] or (ids and aid not in ids):
                continue
            cur, tgt = fn(self)
            if cur >= tgt:
                self.S['ach'][aid] = today()
                new.append((aid, title))
        if new:
            self.save()
            if not silent:
                for aid, title in new:
                    self.toast(title, aid)
            if self.tab == 'conq':
                self.render_ach()

    def toast(self, name, aid=None):
        self.toast_q.append((name, aid))
        if not self.toast_on:
            self.next_toast()

    def load_sprites(self, rels):
        """Carrega texturas do jogo (caminhos relativos a textures/) numa leitura só; None se o jogo não estiver lá."""
        need = [r for r in rels if r not in self._spr]
        if not need:
            return
        data = minecraft_textures([f'assets/minecraft/textures/{r}.png' for r in need])
        for r in need:
            surf, raw = None, data.get(f'assets/minecraft/textures/{r}.png')
            if raw:
                try:
                    ld = GdkPixbuf.PixbufLoader.new_with_type('png')
                    ld.write(raw); ld.close()
                    surf = Gdk.cairo_surface_create_from_pixbuf(ld.get_pixbuf(), 1, None)
                except GLib.Error:
                    surf = None
            self._spr[r] = surf

    @staticmethod
    def blit(cr, surf, x, y, scale):
        cr.save()
        cr.translate(x, y); cr.scale(scale, scale)
        cr.set_source_surface(surf, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)  # pixels nítidos, como no jogo
        cr.paint()
        cr.restore()

    def next_toast(self):
        if not self.toast_q:
            self.toast_on = False
            return False
        self.toast_on = True
        name, aid = self.toast_q.pop(0)
        item, kind = ACH_META.get(aid, ('book', 'task'))
        self.toast_cur = {'name': name, 'item': item, 'kind': kind}
        self.load_sprites(['gui/sprites/toast/advancement', f'gui/sprites/advancements/{kind}_frame_obtained', f'item/{item}'])
        self.toast_p, self.toast_t0 = 0.0, time.monotonic()
        self.toast_box.show()
        self.toast_box.queue_draw(); self.overlay.queue_resize()
        # se outro som acabou de tocar, espera um pouco para não encavalar
        snd = self.goal_snd if kind == 'challenge' else self.toast_snd
        GLib.timeout_add(int(max(0, self.last_snd + 1.4 - time.time()) * 1000) + 10, self.toast_sound, snd)
        self._tick = True
        self.toast_anim = GLib.timeout_add(16, self.toast_step)
        return False

    def toast_step(self):
        """Entra deslizando, fica parado e sai deslizando (como o toast do jogo).
        Só há temporizador de 16 ms enquanto desliza; parado na tela, dorme até a hora de sair."""
        t, hold = time.monotonic() - self.toast_t0, TOAST_MS / 1000
        slide = max(TOAST_SLIDE, 1e-3)
        if t < slide:
            p = 1 - (1 - t / slide) ** 3
        elif t < slide + hold:
            self.toast_p = 1.0
            self.overlay.queue_allocate()
            self._tick = False
            self.toast_anim = GLib.timeout_add(int((slide + hold - t) * 1000) + 5, self.toast_step)
            return False
        elif t < 2 * slide + hold:
            p = 1 - ((t - slide - hold) / slide) ** 3
        else:
            self.toast_anim = None
            self.toast_p = 0.0
            self.toast_box.hide()
            GLib.timeout_add(250, self.next_toast)
            return False
        self.toast_p = p
        self.overlay.queue_allocate()  # só reposiciona; não refaz a medição da janela inteira
        if self._tick:
            return True
        self._tick = True  # veio de um despertar único: volta ao ritmo de animação
        self.toast_anim = GLib.timeout_add(16, self.toast_step)
        return False

    def on_child_pos(self, overlay, widget, alloc):
        if widget is not self.toast_box:
            return False
        alloc.x = int(overlay.get_allocated_width() - (TOAST_W + 12) * self.toast_p)
        alloc.y, alloc.width, alloc.height = 12, TOAST_W, TOAST_H
        return True

    def draw_toast(self, _area, cr):
        cur = self.toast_cur
        if not cur:
            return
        S, kind = TOAST_SCALE, cur['kind']
        bg = self._spr.get('gui/sprites/toast/advancement')
        frame = self._spr.get(f'gui/sprites/advancements/{kind}_frame_obtained')
        icon = self._spr.get(f'item/{cur["item"]}')
        if bg:
            self.blit(cr, bg, 0, 0, S)
        else:  # sem o jogo instalado: painel escuro simples
            cr.set_source_rgb(.12, .12, .12); cr.rectangle(0, 0, TOAST_W, TOAST_H); cr.fill()
            cr.set_source_rgb(0, 0, 0); cr.set_line_width(2); cr.rectangle(1, 1, TOAST_W - 2, TOAST_H - 2); cr.stroke()
        if frame:
            self.blit(cr, frame, 3 * S, 3 * S, S)
        if icon:
            self.blit(cr, icon, 8 * S, 8 * S, S)

        def text(s, x, y, rgb):
            lay = PangoCairo.create_layout(cr)
            fd = Pango.FontDescription('Monocraft')
            fd.set_absolute_size(8 * S * Pango.SCALE)
            lay.set_font_description(fd)
            lay.set_text(s, -1)
            lay.set_width((160 - 30 - 6) * S * Pango.SCALE)
            lay.set_ellipsize(Pango.EllipsizeMode.END)
            cr.set_source_rgba(0, 0, 0, .75); cr.move_to(x + S / 2, y + S / 2)  # sombra do texto
            PangoCairo.show_layout(cr, lay)
            cr.set_source_rgb(*rgb); cr.move_to(x, y)
            PangoCairo.show_layout(cr, lay)

        title, color = TOAST_TITLES[kind]
        text(title, 30 * S, 5 * S, color)
        text(cur['name'], 30 * S, 17 * S, (1, 1, 1))

    def toast_sound(self, snd):
        if snd:
            self.last_snd = time.time()
            play(snd)
        return False

    def build_conq(self):
        self.ach_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.add(self.ach_box)
        return self.pane('Conquistas', sw)

    def ach_icon(self, aid, got, i):
        """Moldura + item do jogo (bloqueada: moldura escura e item apagado); sem o jogo, um quadrado colorido."""
        item, kind = ACH_META.get(aid, ('book', 'task'))
        fr = f'gui/sprites/advancements/{kind}_frame_{"obtained" if got else "unobtained"}'
        frame, icon = self._spr.get(fr), self._spr.get(f'item/{item}')
        if not frame:
            lab = Gtk.Label()
            lab.set_markup(f'<span background="{PALETTE[i % len(PALETTE)] if got else "#555555"}" size="xx-large">    </span>')
            return lab
        area = Gtk.DrawingArea()
        area.set_size_request(26 * 2, 26 * 2)
        area.set_valign(Gtk.Align.CENTER)

        def draw(_a, cr):
            self.blit(cr, frame, 0, 0, 2)
            if icon:
                cr.push_group()
                self.blit(cr, icon, 5 * 2, 5 * 2, 2)
                cr.pop_group_to_source()
                cr.paint_with_alpha(1 if got else .3)
        area.connect('draw', draw)
        return area

    def render_ach(self):
        for c in self.ach_box.get_children():
            self.ach_box.remove(c)
        got = sum(1 for a in ACHIEVEMENTS if a[0] in self.S['ach'])
        self.load_sprites([f'gui/sprites/advancements/{k}_frame_{st}' for k in ('task', 'goal', 'challenge') for st in ('obtained', 'unobtained')]
                          + [f'item/{ACH_META[a[0]][0]}' for a in ACHIEVEMENTS if a[0] in ACH_META])
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        head.add(Gtk.Label(label=f'Conquistas: {got}/{len(ACHIEVEMENTS)}', xalign=0))
        bar = Gtk.ProgressBar()
        bar.set_fraction(got / len(ACHIEVEMENTS))
        head.add(bar)
        self.ach_box.add(head)
        for i, (aid, title, desc, fn, unit) in enumerate(ACHIEVEMENTS):
            when = self.S['ach'].get(aid)
            row = Gtk.Box(spacing=14)
            ctx = row.get_style_context()
            ctx.add_class('achrow')
            if not when:
                ctx.add_class('locked')
            row.pack_start(self.ach_icon(aid, bool(when), i), False, False, 0)
            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            t = Gtk.Label(xalign=0)
            t.set_markup(f'<b>{esc(title)}</b>')
            txt.add(t)
            txt.add(Gtk.Label(label=desc, xalign=0, wrap=True))
            row.pack_start(txt, True, True, 0)
            if when:
                row.pack_end(Gtk.Label(label=f'Em {br(when)}', xalign=1), False, False, 0)
            else:
                cur, tgt = fn(self)
                side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
                pb = Gtk.ProgressBar()
                pb.set_fraction(min(1, cur / tgt))
                pb.set_size_request(120, -1)
                side.add(pb)
                side.add(Gtk.Label(label=f'{min(cur, tgt)}/{tgt}' + (f' {unit}' if unit else ''), xalign=1))
                row.pack_end(side, False, False, 0)
            self.ach_box.add(row)
        self.ach_box.show_all()

    # ---- helpers de dados
    def all_tasks(self):
        return [t for l in self.S['checks'].values() for t in l]

    def day_stats(self, d):
        l = self.S['checks'].get(d, [])
        return {'pomos': int(self.S['pomo']['log'].get(d, 0)), 'mins': self.S['pomo']['mins'].get(d, 0),
                'done': sum(1 for t in l if t['done']), 'total': len(l)}

    def refresh_all(self):
        self.render_check()
        self.render_pomo()
        self.update_stats()

    def refresh(self):
        self.update_stats()
        if self.tab == 'dash':
            self.render_dash()
        elif self.tab == 'cal':
            self.render_cal()
        elif self.tab == 'curso':
            self.render_course()
        self.check_ach()

    # ---- matérias
    def subj(self, sid):
        return next((x for x in self.S['subjects'] if x['id'] == sid), None) if sid else None

    def subj_markup(self, sj):
        r, g, b = (int(sj['color'][i:i + 2], 16) for i in (1, 3, 5))
        fg = '#000000' if 0.299 * r + 0.587 * g + 0.114 * b > 150 else '#ffffff'
        return f'<span background="{sj["color"]}" foreground="{fg}"> {esc(sj["name"])} </span>'

    def refresh_combo(self):
        c = self.subj_combo
        c.handler_block_by_func(self.on_combo)
        c.remove_all()
        c.append('', 'Sem matéria')
        for x in self.S['subjects']:
            c.append(x['id'], x['name'])
        if self.cur_subj and not self.subj(self.cur_subj):
            self.cur_subj = None
        c.set_active_id(self.cur_subj or '')
        c.handler_unblock_by_func(self.on_combo)

    def on_combo(self, combo):
        self.cur_subj = combo.get_active_id() or None

    def on_tag(self, btn, t):
        menu = Gtk.Menu()
        for sid, name in [(None, 'Sem matéria')] + [(x['id'], x['name']) for x in self.S['subjects']]:
            it = Gtk.MenuItem(label=name)
            it.connect('activate', lambda _i, sid=sid: self.set_task_subj(t, sid))
            menu.add(it)
        menu.show_all()
        menu.popup_at_widget(btn, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, Gtk.get_current_event())

    def set_task_subj(self, t, sid):
        t['subj'] = sid
        self.save(); self.render_check(); self.render_pomo_task(); self.refresh()

    def add_subject(self, name):
        name = name.strip()[:30]
        if not name:
            return None
        sj = {'id': f's{time.time_ns()}', 'name': name, 'color': PALETTE[len(self.S['subjects']) % len(PALETTE)]}
        self.S['subjects'].append(sj)
        self.save()
        self.check_ach(ids={'subj_3'})
        return sj

    def remove_subject(self, sid):
        self.S['subjects'] = [x for x in self.S['subjects'] if x['id'] != sid]
        for t in self.all_tasks():
            if t.get('subj') == sid:
                t['subj'] = None
        if self.cur_subj == sid:
            self.cur_subj = None
        self.save()

    def open_subjects(self, *_):
        if self.subj_win:
            self.subj_win.present()
            return
        w = Gtk.Window(title='Matérias', transient_for=self.win, modal=True, window_position=Gtk.WindowPosition.CENTER_ON_PARENT)
        w.get_style_context().add_class('main')
        w.set_default_size(440, 480)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.subj_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sw = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.get_style_context().add_class('slot')
        sw.add(self.subj_list)
        body.pack_start(sw, True, True, 0)
        add = Gtk.Box(spacing=8)
        ent = Gtk.Entry(placeholder_text='Nova matéria (ex.: Java)', hexpand=True)
        ent.get_style_context().add_class('mc')

        def do_add(*_):
            if self.add_subject(ent.get_text()):
                ent.set_text('')
                self.fill_subj_list()
            ent.grab_focus()
        ent.connect('activate', do_add)
        add.pack_start(ent, True, True, 0)
        add.pack_end(self.mcbutton('Adicionar', do_add), False, False, 0)
        body.add(add)
        body.add(self.mcbutton('Fechar', lambda *_: w.destroy()))
        outer = self.pane('Matérias', body)
        outer.set_margin_start(14); outer.set_margin_end(14); outer.set_margin_top(14); outer.set_margin_bottom(14)
        w.add(outer)
        w.connect('destroy', self.on_subj_closed)
        self.subj_win = w
        self.fill_subj_list()
        w.show_all()

    def fill_subj_list(self):
        for c in self.subj_list.get_children():
            self.subj_list.remove(c)
        if not self.S['subjects']:
            ph = Gtk.Label(label='Nenhuma matéria ainda.', margin=12)
            ph.get_style_context().add_class('mut')
            self.subj_list.add(ph)
        for sj in self.S['subjects']:
            row = Gtk.Box(spacing=8, margin=6)
            sw = Gtk.Label()
            sw.set_markup(f'<span background="{sj["color"]}">     </span>')
            row.add(sw)
            e = Gtk.Entry(text=sj['name'], hexpand=True, max_length=30)
            e.get_style_context().add_class('mc')
            e.connect('changed', lambda ent, sj=sj: (sj.__setitem__('name', ent.get_text().strip() or sj['name']), self.save()))
            row.pack_start(e, True, True, 0)
            n = sum(1 for t in self.all_tasks() if t.get('subj') == sj['id'])
            rm = Gtk.Button(label='X')
            rm.get_style_context().add_class('del')
            rm.set_tooltip_text(f'Excluir ({n} tarefa(s) ficam sem matéria)')
            rm.connect('clicked', lambda _b, sid=sj['id']: (self.remove_subject(sid), self.fill_subj_list()))
            row.add(rm)
            self.subj_list.add(row)
        self.subj_list.show_all()

    def on_subj_closed(self, *_):
        self.subj_win = None
        self.refresh_combo(); self.render_check(); self.render_pomo_task(); self.refresh()

    # ---- checklist
    def render_check(self):
        lst = self.S['checks'].get(self.view_date, [])
        self.day_lbl.set_text(('Hoje · ' if self.view_date == today() else '') + br(self.view_date))
        va = self.list_sw.get_vadjustment()
        adj = va.get_value() if va else 0
        for row in self.listbox.get_children():
            self.listbox.remove(row)
        self._building = True
        sel_row = None
        for t in lst:
            row = Gtk.ListBoxRow()
            row.get_style_context().add_class('item')
            row.task_id = t['id']
            box = Gtk.Box(spacing=10)
            chk = Gtk.CheckButton()
            chk.set_active(t['done'])
            chk.connect('toggled', self.on_toggle, t)
            lab = Gtk.Label(xalign=0, wrap=True, hexpand=True)
            lab.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lab.set_markup(f'<s>{esc(t["text"])}</s>' if t['done'] else esc(t['text']))
            if t['done']:
                lab.get_style_context().add_class('mut')
            box.pack_start(chk, False, False, 0)
            box.pack_start(lab, True, True, 0)
            sj = self.subj(t.get('subj'))
            tag = Gtk.Button()
            tag.set_relief(Gtk.ReliefStyle.NONE)
            tag.get_style_context().add_class('tag')
            tl = Gtk.Label()
            tl.set_markup(self.subj_markup(sj) if sj else '<span foreground="#666666"> + </span>')
            tag.add(tl)
            tag.set_tooltip_text('Trocar matéria' if sj else 'Definir matéria')
            tag.connect('clicked', self.on_tag, t)
            box.pack_start(tag, False, False, 0)
            if t['pomos']:
                pl = Gtk.Label(label=f'x{t["pomos"]}')
                pl.get_style_context().add_class('mut')
                box.pack_start(pl, False, False, 0)
            rm = Gtk.Button(label='X')
            rm.get_style_context().add_class('del')
            rm.set_tooltip_text('Excluir')
            rm.connect('clicked', self.on_remove, t)
            box.pack_start(rm, False, False, 0)
            row.add(box)
            self.listbox.add(row)
            if t['id'] == self.sel:
                sel_row = row
        if not lst:
            ph = Gtk.Label(label='Nada por aqui.', margin=10)
            ph.get_style_context().add_class('mut')
            self.listbox.set_placeholder(ph)
            ph.show()
        self.listbox.show_all()
        if sel_row:
            self.listbox.select_row(sel_row)
        self._building = False
        GLib.idle_add(lambda: (self.list_sw.get_vadjustment() or Gtk.Adjustment()).set_value(adj) and False)
        done = sum(1 for t in lst if t['done'])
        self.count_lbl.set_text(f'{done}/{len(lst)} concluídas · clique numa tarefa para ligar ao Pomodoro')

    def go_day(self, n):
        self.view_date = add_days(self.view_date, n)
        self.render_check()

    def on_add(self, *_):
        text = self.entry.get_text().strip()
        if not text:
            return
        self.S['checks'].setdefault(self.view_date, []).append(
            {'id': f't{time.time_ns()}', 'text': text, 'done': False, 'pomos': 0, 'subj': self.cur_subj})
        self.entry.set_text('')
        self.entry.grab_focus()
        self.save(); self.render_check(); self.refresh()

    def on_toggle(self, chk, t):
        t['done'] = chk.get_active()
        self.sync_lesson(t)
        self.save(); self.render_check(); self.refresh()

    def on_remove(self, _b, t):
        self.S['checks'][self.view_date] = [x for x in self.S['checks'][self.view_date] if x is not t]
        if self.sel == t['id']:
            self.sel = None
        self.save(); self.render_check(); self.refresh(); self.render_pomo_task()

    def on_row_selected(self, _lb, row):
        if getattr(self, '_building', False):
            return
        self.sel = row.task_id if row else None
        self.render_pomo_task()

    def on_carry(self, *_):
        days = sorted(d for d, l in self.S['checks'].items() if d < self.view_date and any(not t['done'] for t in l))
        if not days:
            return
        prev = days[-1]
        cur = self.S['checks'].setdefault(self.view_date, [])
        for t in [x for x in self.S['checks'][prev] if not x['done']]:
            cur.append({**t, 'id': f't{time.time_ns()}'})
        self.S['checks'][prev] = [x for x in self.S['checks'][prev] if x['done']]
        self.save(); self.render_check(); self.refresh()

    def on_notes(self, buf):
        self.S['notes'] = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        self.save()
        self.check_ach(ids={'notes_500'})

    # ---- pomodoro
    def dur(self):
        p = self.S['pomo']
        return {'foco': p['focus'], 'pausa': p['rest'], 'longa': p['long']}[self.P['mode']] * 60

    def p_left(self):
        if self.P['end']:
            return max(0, round(self.P['end'] - time.time()))
        return self.P['left'] if self.P['left'] is not None else self.dur()

    def on_go(self, *_):
        if self.P['end']:
            self.P['left'] = self.p_left()
            self.P['end'] = None
        else:
            self.P['end'] = time.time() + self.p_left()
        self.sync_timer(); self.render_pomo()

    def on_reset(self, *_):
        self.P['end'] = self.P['left'] = None
        self.sync_timer(); self.render_pomo()

    def on_skip(self, *_):
        self.switch_mode(False)

    def on_cfg(self, _sp):
        self.S['pomo']['focus'] = int(self.sp_focus.get_value())
        self.S['pomo']['rest'] = int(self.sp_rest.get_value())
        self.S['pomo']['long'] = int(self.sp_long.get_value())
        self.S['pomo']['cycle'] = int(self.sp_cycle.get_value())
        if not self.P['end']:
            self.P['left'] = None
        self.save(); self.render_pomo()

    def sync_timer(self):
        """O temporizador só existe enquanto o Pomodoro roda: parado, o app não acorda a CPU."""
        if self.P['end'] and self.pomo_timer is None:
            self.pomo_timer = GLib.timeout_add(250, self.on_pomo_tick)
        elif not self.P['end'] and self.pomo_timer is not None:
            GLib.source_remove(self.pomo_timer)
            self.pomo_timer = None

    def today_pomos(self):
        return int(self.S['pomo']['log'].get(today(), 0))

    def on_goal(self, sp):
        self.S['goal'] = int(sp.get_value())
        self.save(); self.render_pomo_task(); self.refresh()

    def on_pomo_tick(self):
        if self.p_left() == 0 and self.P['end']:
            self.pomo_timer = None  # esta fonte se encerra ao retornar False
            mode, g, p = self.P['mode'], self.S['goal'], self.S['pomo']
            if mode == 'foco':
                leads_long = self.cycle_n + 1 >= p['cycle']
                tail = f'Pausa longa de {p["long"]} min.' if leads_long else 'Hora de descansar.'
                if g and self.today_pomos() + 1 == g:  # este foco bate a meta do dia
                    self.notify('Meta do dia batida!', f'{g} pomodoros concluídos hoje. {tail}', self.goal_snd)
                else:
                    self.notify('Foco concluído', tail)
            else:
                self.notify('Pausa longa acabou' if mode == 'longa' else 'Pausa acabou', 'Bora voltar ao foco.')
            self.switch_mode(True)
            return False
        sec = self.p_left()
        if sec != self._tick_s:  # o temporizador acorda 4x/s, mas a tela só muda 1x/s
            self._tick_s = sec
            self.clock.queue_draw()
            frac = min(1, max(0, 1 - sec / self.dur()))
            if abs(frac - self._frac) >= .004:  # a barra anima; não vale redesenhar por frações mínimas
                self._frac = frac
                self.prog.set_fraction(frac)
            self.win.set_title(f'{sec // 60:02d}:{sec % 60:02d} · {self.P["mode"]}')
        return True

    def switch_mode(self, completed):
        if completed and self.P['mode'] == 'foco':
            d = today()
            p = self.S['pomo']
            p['log'][d] = p['log'].get(d, 0) + 1
            p['mins'][d] = p['mins'].get(d, 0) + p['focus']
            sid = ''
            for t in self.all_tasks():
                if t['id'] == self.sel:
                    t['pomos'] += 1
                    sid = t.get('subj') or ''
            day = p['bysubj'].setdefault(d, {})
            day[sid] = day.get(sid, 0) + p['focus']
            self.cycle_n += 1
            h, st = now_hour(), self.S['stats']
            if h >= 22 or h < 5:
                st['night'] = st.get('night', 0) + 1
            elif 5 <= h < 7:
                st['early'] = st.get('early', 0) + 1
            self.save(); self.render_check(); self.refresh()
        if self.P['mode'] == 'foco':
            if completed and self.cycle_n >= self.S['pomo']['cycle']:
                nxt, self.cycle_n = 'longa', 0  # ciclo completo: pausa longa
            else:
                nxt = 'pausa'
        else:
            if completed and self.P['mode'] == 'longa':
                self.S['stats']['longs'] = self.S['stats'].get('longs', 0) + 1
                self.save(); self.check_ach()
            nxt = 'foco'
        self.P['mode'] = nxt
        self.P['left'] = self.P['end'] = None
        self.sync_timer(); self.render_pomo()

    def notify(self, title, body, snd=None):
        if self.win and not self.win.is_active():
            self.win.set_urgency_hint(True)  # destaca o workspace no i3
        if shutil.which('notify-send'):
            subprocess.Popen(['notify-send', '-a', 'Estudomaxing', '-i', os.path.join(APP_DIR, 'icon.png'), title, body],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if snd or self.done_snd:
            self.last_snd = time.time()
            play(snd or self.done_snd)

    def render_pomo_task(self):
        t = next((x for x in self.all_tasks() if x['id'] == self.sel), None)
        sj = self.subj(t.get('subj')) if t else None
        self.task_lbl.set_markup('Tarefa: <b>' + esc(t['text']) + '</b>' + (' ' + self.subj_markup(sj) if sj else '') if t else
                                 '<span foreground="#666">Tarefa: clique numa tarefa do checklist</span>')
        n = self.today_pomos()
        self.tomatoes.set_text(f'{n} {"pomodoro" if n == 1 else "pomodoros"} hoje')
        g = self.S['goal']
        if g:
            self.goal_lbl.set_markup(f'Meta do dia: {n}/{g}' + (' <b><span foreground="#2a8a10">META BATIDA</span></b>' if n >= g else ''))
            self.goal_bar.set_fraction(min(1, n / g))
        else:
            self.goal_lbl.set_text('Meta do dia desligada')
        self.goal_bar.set_visible(bool(g))

    def render_pomo(self):
        mode = self.P['mode']
        for lab, on in ((self.m_foco, mode == 'foco'), (self.m_pausa, mode == 'pausa'), (self.m_longa, mode == 'longa')):
            ctx = lab.get_style_context()
            ctx.remove_class('modeon'); ctx.remove_class('modeoff')
            ctx.add_class('modeon' if on else 'modeoff')
        self.cycle_lbl.set_text('Pausa longa: aproveite' if mode == 'longa' else f'Ciclo: {self.cycle_n}/{self.S["pomo"]["cycle"]} focos')
        self.b_go.set_label('Pausar' if self.P['end'] else 'Iniciar')
        self._frac = min(1, max(0, 1 - self.p_left() / self.dur()))
        self.prog.set_fraction(self._frac)
        self._tick_s = self.p_left()
        self.clock.queue_draw()
        self.render_pomo_task()
        s = self.p_left()
        self.win.set_title(f'{s // 60:02d}:{s % 60:02d} · {self.P["mode"]}' if self.P['end'] else 'Estudomaxing')

    def draw_clock(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        s = self.p_left()
        text = f'{s // 60:02d}:{s % 60:02d}'
        mode = self.P['mode']
        main, shadow = {'foco': ((.33, 1, .33), (.08, .25, .08)), 'pausa': ((.33, 1, 1), (.08, .25, .25)),
                        'longa': ((.75, .6, 1), (.2, .12, .3))}[mode]
        sw, sh = max(1, w // BLUR), max(1, h // BLUR)
        small = cairo.ImageSurface(cairo.FORMAT_ARGB32, sw, sh)
        sc = cairo.Context(small)
        layout = PangoCairo.create_layout(sc)
        fo = cairo.FontOptions()
        fo.set_antialias(cairo.ANTIALIAS_NONE)  # bordas duras: cada pixel da fonte vira um bloco
        PangoCairo.context_set_font_options(layout.get_context(), fo)
        layout.set_text(text, -1)
        # maior tamanho múltiplo de 8 (grade da fonte) que cabe, para os blocos saírem nítidos
        for size in (96, 80, 64, 56, 48, 40, 32, 24, 16, 8):
            fd = Pango.FontDescription('Monocraft Bold')
            fd.set_absolute_size(size * Pango.SCALE)
            layout.set_font_description(fd)
            tw, th = layout.get_pixel_size()
            if tw <= sw * .94 and th <= sh * .94:
                break
        x, y = round((sw - tw) / 2), round((sh - th) / 2)
        sc.move_to(x + 1, y + 1); sc.set_source_rgb(*shadow)
        PangoCairo.show_layout(sc, layout)
        sc.move_to(x, y); sc.set_source_rgb(*main)
        PangoCairo.show_layout(sc, layout)
        cr.scale(w / sw, h / sh)
        # 1) halo: ampliação suave (borrado leve)
        cr.set_source_surface(small, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.paint_with_alpha(.5)
        # 2) por cima: ampliação sem suavização (blocos de pixel)
        cr.set_source_surface(small, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint_with_alpha(.8)

    # ---- barra de status, relógio e sistema
    def update_stats(self):
        s = self.day_stats(today())
        self.st_pomo.set_text(f'Pomodoros hoje: {s["pomos"]}' + (f'/{self.S["goal"]}' if self.S['goal'] else ''))
        self.st_tasks.set_text(f'{s["done"]}/{s["total"]}')
        self.st_bar.set_fraction(s['done'] / s['total'] if s['total'] else 0)

    def on_clock(self):
        if today() != self.last_day:  # virou o dia com o app aberto
            if self.view_date == self.last_day:
                self.view_date = today()
            self.last_day = today()
            auto_backup()
            self.render_check(); self.update_stats(); self.render_pomo_task()
            if self.tab == 'dash':
                self.render_dash()
            elif self.tab == 'cal':
                self.render_cal()
        self.st_clock.set_text(datetime.now().strftime('%H:%M:%S'))
        return True

    def on_sys(self):
        if self.tab != 'estudo' or not self.win.get_visible():
            return True
        try:
            with open('/proc/stat') as f:
                v = [int(x) for x in f.readline().split()[1:]]
            idle, total = v[3] + v[4], sum(v)
            if self.cpu_last:
                di, dt = idle - self.cpu_last[0], total - self.cpu_last[1]
                cpu = round(100 * (1 - di / dt)) if dt else 0
            else:
                cpu = 0
            self.cpu_last = (idle, total)
            mem = {}
            with open('/proc/meminfo') as f:
                for line in f:
                    k, _, rest = line.partition(':')
                    mem[k] = int(rest.split()[0])
            with open('/proc/uptime') as f:
                up = float(f.read().split()[0])
        except (OSError, ValueError, IndexError):
            return True
        used, tot = (mem['MemTotal'] - mem['MemAvailable']) // 1024, mem['MemTotal'] // 1024
        self.s_kernel.set_text(platform.release())
        self.s_cpu.set_text(f'{cpu}%'); self.cpu_bar.set_fraction(cpu / 100)
        self.s_mem.set_text(f'{used}/{tot} MB'); self.mem_bar.set_fraction(used / tot if tot else 0)
        self.s_up.set_text(f'{int(up // 86400)}d {int(up % 86400 // 3600)}h {int(up % 3600 // 60)}m')
        return True

    # ---- dashboard
    def streak(self):
        def active(d):
            s = self.day_stats(d)
            return s['pomos'] > 0 or s['done'] > 0
        d, n = today(), 0
        if not active(d):
            d = add_days(d, -1)
        while active(d):
            n += 1
            d = add_days(d, -1)
        return n

    def render_dash(self):
        for c in self.dash_box.get_children():
            self.dash_box.remove(c)
        td = today()
        h = self.day_stats(td)
        week = [add_days(td, i - 6) for i in range(7)]
        ws = [self.day_stats(d) for d in week]
        alltasks = self.all_tasks()
        pomo = self.S['pomo']
        tot_p = int(sum(pomo['log'].values())); tot_m = sum(pomo['mins'].values())
        days_studied = len({d for d, v in pomo['log'].items() if v} | {d for d, l in self.S['checks'].items() if any(t['done'] for t in l)})
        top = sorted((t for t in alltasks if t['pomos']), key=lambda t: -t['pomos'])[:5]
        pend = [t for t in self.S['checks'].get(td, []) if not t['done']]
        st = self.streak()

        def label(text, cls=None, markup=False, xalign=0):
            l = Gtk.Label(xalign=xalign, wrap=True)
            l.set_markup(text) if markup else l.set_text(text)
            if cls:
                l.get_style_context().add_class(cls)
            return l

        def kpi(title, big, sub, frac=None):
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            b.get_style_context().add_class('kpi')
            b.add(label(title)); b.add(label(big, 'kpibig'))
            if frac is not None:
                pbar = Gtk.ProgressBar(); pbar.set_fraction(frac); b.add(pbar)
            if sub:
                b.add(label(sub))
            return b

        row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1, max_children_per_line=5, column_spacing=12, row_spacing=12)
        row.add(kpi('Tarefas de hoje', f'{h["done"]}/{h["total"]}', '', h['done'] / h['total'] if h['total'] else 0))
        g = self.S['goal']
        hit = sum(1 for x in ws if g and x['pomos'] >= g)
        row.add(kpi('Pomodoros hoje', str(h['pomos']), f'meta {g} · {hm(h["mins"])} de foco' if g else f'{hm(h["mins"])} de foco',
                    min(1, h['pomos'] / g) if g else None))
        row.add(kpi('Últimos 7 dias', hm(sum(s['mins'] for s in ws)), f'{int(sum(s["pomos"] for s in ws))} pomodoros · {sum(s["done"] for s in ws)} tarefas'))
        row.add(kpi('Meta (7 dias)', f'{hit}/7' if g else '--', 'dias com a meta batida' if g else 'defina a meta no Pomodoro'))
        row.add(kpi('Sequência', f'{st} {"dia" if st == 1 else "dias"}', 'dias seguidos estudando'))
        self.dash_box.add(row)

        def group(title, widget):
            f = Gtk.Frame(label=title)
            f.get_style_context().add_class('group')
            widget.set_margin_start(12); widget.set_margin_end(12); widget.set_margin_top(10); widget.set_margin_bottom(12)
            f.add(widget)
            return f

        def items(pairs, empty):
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            if not pairs:
                b.add(label(empty, 'mut'))
            for a, c in pairs:
                line = Gtk.Box()
                line.pack_start(label(a), True, True, 0)
                line.pack_end(label(c, xalign=1), False, False, 0)
                b.add(line)
            return b

        cols = Gtk.Box(spacing=16, homogeneous=True)
        l, r = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14), Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        cols.add(l); cols.add(r)
        chart = Gtk.DrawingArea()
        chart.set_size_request(-1, 220)
        data = [(DIAS[date.fromisoformat(d).weekday()], s['pomos'], s['done'], s['total'], d == td) for d, s in zip(week, ws)]
        chart.connect('draw', self.draw_chart, data, g)
        chart.set_tooltip_text('\n'.join(f'{br(d)}: {int(s["pomos"])} pomodoros, {hm(s["mins"])} de foco, {s["done"]}/{s["total"]} tarefas' for d, s in zip(week, ws)))
        l.add(group('Pomodoros nos últimos 7 dias', chart))
        l.add(group(f'Pendentes hoje ({len(pend)})', items([(t['text'], f'x{t["pomos"]}' if t['pomos'] else '') for t in pend], 'Tudo feito por hoje.')))
        r.add(group('Tempo por matéria (7 dias)', self.subject_chart(week)))
        r.add(group('Totais', items([('Tempo de foco', hm(tot_m)), ('Pomodoros', str(tot_p)),
                                      ('Tarefas concluídas', f'{sum(1 for t in alltasks if t["done"])}/{len(alltasks)}'), ('Dias estudados', str(days_studied))], '')))
        r.add(group('Mais tempo dedicado', items([(t['text'], f'x{t["pomos"]}') for t in top], 'Ligue uma tarefa ao Pomodoro para aparecer aqui.')))
        self.dash_box.add(cols)
        self.dash_box.show_all()

    def subject_chart(self, week):
        by = self.S['pomo']['bysubj']
        rows = []
        for sj in self.S['subjects'] + [None]:
            sid = sj['id'] if sj else ''
            known = {x['id'] for x in self.S['subjects']}
            def mins(days):  # matéria removida ou sem matéria entram em "Sem matéria"
                return sum(m for d in days for k, m in by.get(d, {}).items() if (k == sid if sj else (k == '' or k not in known)))
            w7, tot = mins(week), mins(list(by))
            if tot > 0:
                rows.append((sj['name'] if sj else 'Sem matéria', sj['color'] if sj else '#8b8b8b', w7, tot))
        rows.sort(key=lambda r: (-r[2], -r[3]))
        if not rows:
            lab = Gtk.Label(label='Sem tempo registrado. Selecione uma tarefa com matéria antes de iniciar o Pomodoro.', xalign=0, wrap=True)
            lab.get_style_context().add_class('mut')
            return lab
        area = Gtk.DrawingArea()
        area.set_size_request(-1, 34 * len(rows))
        area.connect('draw', self.draw_subjects, rows)
        area.set_tooltip_text('\n'.join(f'{n}: {hm(w)} nos últimos 7 dias · {hm(t)} no total' for n, _c, w, t in rows))
        return area

    def draw_subjects(self, area, cr, rows):
        w = area.get_allocated_width()
        mx = max(1, max(r[2] for r in rows))
        name_w, val_w = 130, 150
        bar_w = max(20, w - name_w - val_w)

        def text(s, x, y, size=12, rgb=(.25, .25, .25), right=False):
            lay = PangoCairo.create_layout(cr)
            fd = Pango.FontDescription('Monocraft'); fd.set_absolute_size(size * Pango.SCALE)
            lay.set_font_description(fd); lay.set_text(s, -1)
            lay.set_width(int((name_w - 8) * Pango.SCALE)) if not right else None
            lay.set_ellipsize(Pango.EllipsizeMode.END) if not right else None
            tw, _ = lay.get_pixel_size()
            cr.set_source_rgb(*rgb); cr.move_to(x - tw if right else x, y)
            PangoCairo.show_layout(cr, lay)

        for i, (name, col, w7, tot) in enumerate(rows):
            y = i * 34
            rgb = tuple(int(col[j:j + 2], 16) / 255 for j in (1, 3, 5))
            text(name, 0, y + 6)
            cr.set_source_rgb(0, 0, 0); cr.rectangle(name_w, y + 3, bar_w, 22); cr.fill()
            bw = max(3, bar_w * w7 / mx) if w7 else 3
            cr.set_source_rgb(*rgb); cr.rectangle(name_w, y + 3, bw, 22); cr.fill()
            cr.set_source_rgba(1, 1, 1, .35); cr.rectangle(name_w, y + 3, bw, 3); cr.fill()
            text(f'{hm(w7)} ({hm(tot)})', w, y + 6, 12, (.25, .25, .25), right=True)

    def draw_chart(self, area, cr, data, goal=0):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cr.set_source_rgb(0, 0, 0)
        cr.rectangle(0, 0, w, 170); cr.fill()
        mx = max(1, goal, max(d[1] for d in data))
        slot = w / len(data)
        bw = min(40, slot * .6)

        def text(s, x, y, size=12, rgb=(0, 0, 0)):
            lay = PangoCairo.create_layout(cr)
            fd = Pango.FontDescription('Monocraft'); fd.set_absolute_size(size * Pango.SCALE)
            lay.set_font_description(fd); lay.set_text(s, -1)
            tw, _th = lay.get_pixel_size()
            cr.set_source_rgb(*rgb); cr.move_to(x - tw / 2, y)
            PangoCairo.show_layout(cr, lay)

        for i, (lab, p, done, tot, is_today) in enumerate(data):
            cx = slot * i + slot / 2
            bh = max(3, (p / mx) * 130) if p else 3
            top = 160 - bh
            main, hi, lo = ((1, .67, 0), (1, .88, .5), (.65, .42, 0)) if is_today else ((.49, .88, .18), (.72, 1, .48), (.23, .54, .06))
            cr.set_source_rgb(*main); cr.rectangle(cx - bw / 2, top, bw, bh); cr.fill()
            cr.set_source_rgb(*hi); cr.rectangle(cx - bw / 2, top, bw, 3); cr.fill(); cr.rectangle(cx - bw / 2, top, 3, bh); cr.fill()
            cr.set_source_rgb(*lo); cr.rectangle(cx + bw / 2 - 3, top, 3, bh); cr.fill()
            if p:
                text(str(int(p)), cx, top - 16, 12, (1, 1, 1))
            text(lab, cx, 174, 12, (.25, .25, .25))
            text(f'{done}/{tot}', cx, 192, 11, (.35, .35, .35))
        if goal:  # linha tracejada da meta
            y = 160 - goal / mx * 130
            cr.set_source_rgba(1, 1, 1, .75); cr.set_line_width(2); cr.set_dash([6, 4])
            cr.move_to(0, y); cr.line_to(w, y); cr.stroke(); cr.set_dash([])
            lay = PangoCairo.create_layout(cr)
            fd = Pango.FontDescription('Monocraft'); fd.set_absolute_size(11 * Pango.SCALE)
            lay.set_font_description(fd); lay.set_text(f'meta {goal}', -1)
            tw, _th = lay.get_pixel_size()
            cr.set_source_rgb(1, 1, 1); cr.move_to(w - tw - 4, y - 15)
            PangoCairo.show_layout(cr, lay)


if __name__ == '__main__':
    sys.exit(Estudomaxing().run(sys.argv))
