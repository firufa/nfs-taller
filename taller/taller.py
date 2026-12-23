#!/usr/bin/env python3
"""Taller de estadísticas de NFS Most Wanted: servidor local (127.0.0.1:8790) + página web.
Lee la lista de coches del juego cada vez (coches añadidos o quitados salen solos), fotos sacadas del propio juego
con el coche EN USO leído de la memoria, y guarda cambios con Attribulator (copia antes, comprobación después).
Configuración: ../config.ini (ver ../config.ejemplo.ini). Detalles del juego: ../docs/COMO-FUNCIONA.md"""
import configparser, json, math, os, re, shutil, subprocess, sys, tempfile, threading, time, hashlib, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import yaml
sys.path.insert(0, str(Path(__file__).parent))
import leer_juego as L

AQUI = Path(__file__).resolve().parent
_cfg = configparser.ConfigParser(); _cfg.read(AQUI.parent / 'config.ini', encoding='utf-8-sig')  # -sig: el Bloc de notas puede guardar con BOM
conf = lambda k, defecto: os.environ.get('NFS_' + k.upper()) or _cfg.get('taller', k, fallback=defecto)
JUEGO = Path(conf('juego', '~/Juegos/Need For Speed Most Wanted')).expanduser()  # se cambia en config.ini
GLOBAL = JUEGO / 'GLOBAL'
DATOS = AQUI.parent / 'datos'
FABRICA_SRC = DATOS / 'original'  # attributes.bin y gameplay.bin del juego SIN tocar (se crea al primer arranque)
AÑADIDOS = sorted((FABRICA_SRC / 'añadidos').glob('*.nfsms'))  # guiones de coches de mod añadidos después de esa copia, en orden
FOTOS, HIST, DESC, COPIAS = DATOS / 'fotos', DATOS / 'fotos/historial', DATOS / 'fotos/descartadas', DATOS / 'copias'
CACHE = Path(conf('cache', '~/.cache/nfs-taller')).expanduser()
ATTR = conf('attribulator', '~/Herramientas/Attribulator/Attribulator.CLI.exe')  # ruta de Wine (C:\…) o de Linux
WINDOWS = os.name == 'nt'  # en Windows todo va directo; en Linux, con Wine
if not WINDOWS and (ATTR.startswith('/') or ATTR.startswith('~')): ATTR = 'Z:' + str(Path(ATTR).expanduser())
if WINDOWS: ATTR = str(Path(ATTR).expanduser())
PUERTO = int(conf('puerto', '8790'))
ARCHIVOS = ['attributes.bin', 'gameplay.bin', 'gameplay.lzc']  # lo que cambia Attribulator al guardar estadísticas
CARRERAS = '0x79602673'
CLASES = ('pvehicle', 'engine', 'tires', 'brakes', 'nos', 'chassis', 'transmission')
cerrojo = threading.Lock()  # una sola escritura o foto a la vez


def wine(*args, timeout=300):
    """Ejecuta un programa de Windows: con Wine en Linux, directo en Windows."""
    env = dict(os.environ, WINEDEBUG='-all')
    return subprocess.run(list(args) if WINDOWS else ['wine', *args], capture_output=True, text=True, timeout=timeout, env=env,
                          encoding='utf-8', errors='replace')


def z(p):  # ruta para un programa de Windows (con Wine, la unidad Z: es la raíz de Linux)
    return str(p) if WINDOWS else 'Z:' + str(p)


def escribir_atomico(dest, datos_bytes):
    tmp = Path(str(dest) + '.nuevo')
    tmp.write_bytes(datos_bytes); os.replace(tmp, dest)


# ---------- leer datos (Attribulator unpack, con caché por fecha de archivos) ----------
def unpack(carpeta, clave):
    out = CACHE / clave
    if (out / 'listo').exists() and all((out / 'main/attributes/db' / (c + '.yml')).exists() for c in CLASES):  # si falta algo, se vuelve a leer
        return out
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    r = wine(ATTR, 'unpack', '-i', z(carpeta), '-o', z(out), '-p', 'MOST_WANTED', '-f', 'yml')
    if 'Done' not in r.stdout:
        raise RuntimeError('No pude leer los datos del juego: ' + (r.stdout + r.stderr)[-400:])
    (out / 'listo').write_text('ok')
    return out


def clase(out, nombre):
    p = out / 'main/attributes/db' / (nombre + '.yml')
    return {x['Name']: x for x in yaml.load(p.read_text(), Loader=yaml.BaseLoader)}


_bd = {}
_leyendo = threading.RLock()
def bd_actual():
    """Datos del juego tal como están ahora (se vuelven a leer si cambian los archivos)."""
    with _leyendo:  # dos peticiones a la vez no deben leer el juego a la vez (chocaban: «File exists»)
        firma = hashlib.md5(''.join(f'{f}:{(GLOBAL / f).stat().st_mtime_ns}' for f in ARCHIVOS + ['FE_ATTRIB.bin']).encode()).hexdigest()[:12]
        if _bd.get('firma') != firma:
            out = unpack(GLOBAL, 'actual-' + firma)
            nuevo = {c: clase(out, c) for c in CLASES}
            _bd.clear(); _bd.update(firma=firma, **nuevo)
            for viejo in CACHE.glob('actual-*'):
                if viejo.name != 'actual-' + firma: shutil.rmtree(viejo, ignore_errors=True)
        return _bd


def juego_original(tmp):
    """Monta en tmp/G los datos del juego como vienen (REDUX + mods, antes de todos mis cambios) y la devuelve."""
    shutil.copytree(GLOBAL, tmp / 'G', ignore=shutil.ignore_patterns('*.BUN', '*.bun', '*.LZC', '*.bak', '*.bacc'))
    for f in ('attributes.bin', 'gameplay.bin'):  # FE_ATTRIB se queda el actual: lleva el precio del AE86
        shutil.copy2(FABRICA_SRC / f, tmp / 'G' / f)
    # coches añadidos DESPUÉS de esa copia: su «fábrica» son los números de su mod (AE86 del 21-dic, no el corolla de REDUX)
    for guion in AÑADIDOS:
        nuevos = aplicar(guion.read_text().splitlines(), tmp / 'G', tmp / ('S-' + guion.stem))
        for f in ARCHIVOS: shutil.copy2(nuevos / f, tmp / 'G' / f)
    return tmp / 'G'


_fab = {}
def bd_fabrica():
    """Valores de antes de mis cambios de manejo (REDUX + mods). Coche que no esté ahí: se usa su primer valor visto."""
    if not _fab and FABRICA_SRC.exists():
        tmp = Path(tempfile.mkdtemp(prefix='fab-', dir=CACHE.parent if CACHE.parent.exists() else None))
        try:
            out = unpack(juego_original(tmp), 'fabrica-' + '-'.join(g.stem for g in AÑADIDOS))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        _fab.update({c: clase(out, c) for c in CLASES})
    return _fab


def campo(b, coche, nombre):
    """Campo de un pvehicle, buscando en los padres si no lo tiene."""
    n = coche
    while n in b['pvehicle']:
        d = b['pvehicle'][n]['Data']
        if nombre in d: return d[nombre], n
        n = b['pvehicle'][n]['ParentName']
    return None, None


def hereda(b, coche, padre):
    n, pasos = b['pvehicle'][coche]['ParentName'], 0
    while n in b['pvehicle'] and pasos < 20:  # límite por si hubiera un ciclo
        if n == padre: return True
        n, pasos = b['pvehicle'][n]['ParentName'], pasos + 1
    return n == padre


def refs(b, coche, cl):
    f, _ = campo(b, coche, cl)
    return [r['CollectionKey'] for r in f['Data']] if f else []


def num(x): return float(x)


def nodo(b, cl, nombre):
    """Colección por su nombre o, si Attribulator no guardó el nombre, por su hash (0xABCD1234)."""
    if nombre in b[cl]: return b[cl][nombre]
    return b[cl].get('0x%08X' % L.vlt(nombre)) or b[cl][nombre]  # KeyError si no está de ninguna forma


# Ajustes sencillos (además de potencia, rpm y peso, que son especiales): clave, pieza, campos, lados, cómo cambia.
# «ratio» = se multiplica en todas las mejoras (de serie y al máximo); «fijo» = mismo valor en todas.
FR = ('Front', 'Rear')
AJUSTES = [
    ('agarre', 'tires', ('DYNAMIC_GRIP', 'STATIC_GRIP'), FR, 'ratio'),
    ('frenos', 'brakes', ('BRAKES',), FR, 'ratio'),
    ('nitro', 'nos', ('TORQUE_BOOST',), None, 'ratio'),
    ('freno_mano', 'brakes', ('EBRAKE',), None, 'ratio'),
    ('direccion', 'tires', ('STEERING',), None, 'ratio'),
    ('aire', 'chassis', ('DRAG_COEFFICIENT',), None, 'ratio'),
    ('carga', 'chassis', ('AERO_COEFFICIENT',), None, 'ratio'),
    ('marcha_final', 'transmission', ('FINAL_GEAR',), None, 'ratio'),
    ('traccion', 'transmission', ('TORQUE_SPLIT',), None, 'fijo'),
    ('cambio', 'transmission', ('SHIFT_SPEED',), None, 'ratio'),
    ('altura', 'chassis', ('RIDE_HEIGHT',), FR, 'ratio'),
    ('muelles', 'chassis', ('SPRING_STIFFNESS',), FR, 'ratio'),
]
OBLIGATORIOS = ('potencia', 'rpm', 'agarre', 'frenos', 'nitro', 'peso')  # sin estos el coche no sale en la lista
RANGOS = dict(potencia=(10, 20000), rpm=(3000, 20000), agarre=(0.2, 10), frenos=(50, 10000), nitro=(0, 10), peso=(300, 5000),
              freno_mano=(0, 5000), direccion=(0.1, 5), aire=(0, 3), carga=(0, 5), marcha_final=(1, 10), traccion=(0, 1),
              cambio=(0.01, 2), altura=(1, 40), muelles=(10, 5000))
LIMITES = DATOS / 'limites.json'  # tope que aguanta el juego (probado en el juego); si falta, se usa RANGOS


def limites():
    guardado = json.loads(LIMITES.read_text()) if LIMITES.exists() else {}
    return {k: dict(lo=guardado.get(k, {}).get('lo', lo), hi=guardado.get(k, {}).get('hi', hi), probado=guardado.get(k, {}).get('probado', False),
                    seguro=guardado.get(k, {}).get('seguro')) for k, (lo, hi) in RANGOS.items()}


def tope_serie(k, ahora, top, hi=None):
    """Lo más alto que puede ir el nivel de serie sin que el nivel mejorado (que sube en proporción) pase del límite."""
    hi = limites()[k]['hi'] if hi is None else hi
    if k in ('peso', 'traccion') or not ahora.get(k) or not top.get(k): return hi  # sin mejoras o mismo valor en todos los niveles
    return hi / max(1.0, top[k] / ahora[k])


def ref_ajuste(clave, rs, top=False):
    return rs[-1] if top or clave == 'nitro' else rs[0]  # nitro: el del último nivel (el que se usa); el resto: de serie


def leer_campo(d, campo_, lados):
    return num(d[campo_][lados[0]] if lados else d[campo_])


def valores(b, coche, top=False):
    """Valores de la pantalla, del nivel de serie (las mejoras al máximo se cambian en proporción).
    Los ajustes que un coche no tenga quedan en None (la pantalla los oculta)."""
    if coche not in b['pvehicle']: return None
    try:
        e = refs(b, coche, 'engine')
        eng = nodo(b, 'engine', e[-1 if top else 0])['Data']; torque = [num(v) for v in eng['TORQUE']['Data']]
        mx = num(eng['MAX_RPM'])
        cv = max(tq * mx * i / (len(torque) - 1) for i, tq in enumerate(torque)) / 7023  # shortcut: rpm de cada punto supuesta repartida de 0 a MAX_RPM
        v = dict(potencia=max(torque), rpm=mx, cv=cv, curva=torque, peso=num(campo(b, coche, 'MASS')[0]))
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
        return None
    for clave, cl, campos, lados, _ in AJUSTES:
        try:
            v[clave] = leer_campo(nodo(b, cl, ref_ajuste(clave, refs(b, coche, cl), top))['Data'], campos[0], lados)
        except (KeyError, IndexError, TypeError, ValueError):
            v[clave] = None
    if any(v[k] is None for k in OBLIGATORIOS): return None
    return v


def fabrica(coche):
    p = DATOS / 'fabrica.json'
    guardado = json.loads(p.read_text()) if p.exists() else {}
    if coche not in guardado or any(k not in guardado[coche] for k, *_ in AJUSTES):  # nuevo, o guardado antes de añadir ajustes
        v = valores(bd_fabrica(), coche) if bd_fabrica() else None
        v = v or valores(bd_actual(), coche)
        if v is None: return guardado.get(coche)
        guardado[coche] = {**v, **guardado.get(coche, {})}
        escribir_atomico(p, json.dumps(guardado, indent=1).encode())
    return guardado[coche]


# ---------- «Mejor versión»: cada coche a ~500 km/h y manejable ----------
# Resistencia del aire del juego ≈ K_AIRE · DRAG_COEFFICIENT · v² (N, v en m/s): mediana de 136 coches de fábrica suponiendo que
# en la última marcha llegan al corte justo a su velocidad punta (cuartiles 0,74–1,09).
K_AIRE = 0.86
META = 500 / 3.6        # m/s
# Referencia probada: el GTI «más rápido» del 20-dic (≈495 km/h, 1328 kg): carga 0,5, aire 0,15, agarre 2,2, frenos 1553, dirección 1,5, cambio 0,1
REF = dict(peso=1328, carga=0.5, aire=0.15, agarre=2.2, frenos=1553, direccion=1.5, cambio=0.1)


def fisica(b, coche, nivel):
    """Datos para el cálculo: curva del motor, radio de rueda, última marcha y marcha final del nivel (0 = serie, -1 = mejorado)."""
    e = nodo(b, 'engine', refs(b, coche, 'engine')[nivel])['Data']
    t = nodo(b, 'tires', refs(b, coche, 'tires')[nivel])['Data']
    tr = nodo(b, 'transmission', refs(b, coche, 'transmission')[nivel])['Data']
    radio = (num(t['RIM_SIZE']['Rear']) * 25.4 / 2 + num(t['SECTION_WIDTH']['Rear']) * num(t['ASPECT_RATIO']['Rear']) / 100) / 1000
    marchas = [num(x) for x in tr['GEAR_RATIO']['Data'] if num(x) > 0]
    return dict(par=[num(x) for x in e['TORQUE']['Data']], max_rpm=num(e['MAX_RPM']), radio=radio, ultima=marchas[-1], final=num(tr['FINAL_GEAR']))


def ideal(coche):
    """«Mejor versión»: velocidad y manejo a lo más alto seguro, aire y carga aerodinámica a lo mínimo,
    marcha final para la punta que da el motor; peso 1100-1450, muelles y altura con sentido. Valores de serie, como la pantalla.
    Lo que sube en proporción con las mejoras se calcula en el nivel mejorado y se pasa a serie con la misma proporción."""
    b = bd_actual(); v = valores(b, coche); top = valores(b, coche, top=True) or v; f = fisica(b, coche, -1)
    lim = limites()
    # TODO se calcula desde fábrica: lo que el coche tenga cambiado ahora no cuenta (ni se acumula al pulsar varias veces)
    fab = fabrica(coche) or v
    ftop = (valores(bd_fabrica(), coche, top=True) if bd_fabrica() else None) or {}
    base = lambda k: ftop.get(k) if ftop.get(k) is not None else (fab[k] * r(k) if fab.get(k) is not None else None)
    # mejorado / serie; si el mejorado es MENOR (p. ej. frenos que el guion de manejo subió solo en serie), la meta va al de serie
    r = lambda k: max(1.0, top[k] / v[k]) if v.get(k) and top.get(k) and k not in ('peso', 'traccion') else 1.0
    a_serie = lambda k, x: x / r(k)
    def pon(k, x):  # dentro de lo que aguanta el juego: en peso, aire y cambio «seguro» es el mínimo; en lo demás, el máximo
        l = lim[k]; seg = l['seguro']
        if k in ('peso', 'aire', 'cambio'): return min(l['hi'], max(x, l['lo'], seg if seg is not None else l['lo']))
        return max(l['lo'], min(x, seg if seg is not None else l['hi']))
    n = {}
    alto = lambda k: tope_serie(k, v, top, lim[k]['seguro'] if lim[k]['seguro'] is not None else lim[k]['hi'])  # lo más alto seguro, en serie
    peso = min(max(fab['peso'], 1100), 1450)          # sin carga aerodinámica, uno muy ligero saldría volando
    n['peso'] = pon('peso', peso)
    # aire y carga aerodinámica: lo más bajo que deje la barra
    if top.get('aire') is not None: n['aire'] = lim['aire']['lo']
    # carga aerodinámica 0,08 (valor de la pantalla): la que mejor resultado dio en las pruebas
    if top.get('carga') is not None: n['carga'] = min(max(0.08, lim['carga']['lo']), tope_serie('carga', v, top))
    if top.get('cambio') is not None: n['cambio'] = lim['cambio']['lo']
    # velocidad al máximo: motor, rpm y nitro a lo más alto seguro
    n['rpm'] = alto('rpm')
    f['max_rpm'] = n['rpm'] * r('rpm')
    rpms = [f['max_rpm'] * i / (len(f['par']) - 1) for i in range(len(f['par']))]
    pot = [t * w * 2 * math.pi / 60 for t, w in zip(f['par'], rpms)]
    i_max = max(range(len(pot)), key=pot.__getitem__)
    n['potencia'] = alto('potencia')
    escala = n['potencia'] * r('potencia') / max(f['par'])
    if v.get('nitro') is not None: n['nitro'] = alto('nitro')
    aire = n.get('aire', v.get('aire') or REF['aire']) * r('aire')
    meta = (pot[i_max] * escala / (K_AIRE * max(aire, 1e-3))) ** (1 / 3)  # velocidad punta que permite el aire
    # marcha final: llegar a esa punta en la última marcha justo a las rpm de máxima potencia
    if top.get('marcha_final'):
        fin = rpms[i_max] * 2 * math.pi / 60 * f['radio'] / (f['ultima'] * meta)
        n['marcha_final'] = a_serie('marcha_final', pon('marcha_final', fin))
    # manejo al máximo: agarre, dirección y frenos a lo más alto seguro
    n['agarre'] = alto('agarre')
    n['frenos'] = alto('frenos')
    if top.get('direccion') is not None: n['direccion'] = alto('direccion')
    if top.get('muelles') is not None: n['muelles'] = a_serie('muelles', pon('muelles', base('muelles') * peso / fab['peso'] * 1.3))  # más duros a 500 km/h
    if top.get('altura') is not None: n['altura'] = a_serie('altura', pon('altura', min(base('altura'), max(base('altura') * 0.9, 7))))  # algo más bajo, nunca rozando
    for k2 in ('freno_mano',):                       # no influye en la velocidad: de fábrica
        if fab.get(k2) is not None and v.get(k2) is not None: n[k2] = fab[k2]
    if v.get('traccion') is not None: n['traccion'] = 0.6  # 4x4 con algo más delante: al acelerar empuja recto, no cruza la cola
    recortados = []
    for k2 in list(n):  # último paso: que cada valor quepa en su barra (y que el mejorado no pase del límite)
        hi = tope_serie(k2, v, top); x = min(max(n[k2], lim[k2]['lo']), hi)
        if abs(x - n[k2]) > 1e-9: recortados.append(k2)
        n[k2] = x
        # velocidad punta estimada con lo nuevo (para enseñarla): límite del aire y del corte en la última marcha
    p_max = pot[i_max] * escala
    v_aire = (p_max / (K_AIRE * max(n.get('aire', aire / r('aire')) * r('aire'), 1e-3))) ** (1 / 3)
    fin_top = n.get('marcha_final', v.get('marcha_final') or f['final']) * r('marcha_final')
    v_corte = f['max_rpm'] * 2 * math.pi / 60 * f['radio'] / (f['ultima'] * fin_top)
    return {'nuevo': {k2: round(x, 4) for k2, x in n.items()}, 'kmh': round(min(v_aire, v_corte) * 3.6), 'recortados': recortados}


# ---------- lista de coches ----------
def nombres_juego():
    es = L.textos(str(JUEGO / 'LANGUAGES/Spanish.bin')); en = L.textos(str(JUEGO / 'LANGUAGES/English.bin'))
    etiquetas = [l for l in (JUEGO / 'LANGUAGES/Labels.bin').read_bytes().decode('latin1').split('\0') if l.startswith('CARNAME_')]
    return es, en, etiquetas


def lista_coches():
    b = bd_actual(); es, en, etiquetas = nombres_juego()
    propios = json.loads((DATOS / 'nombres.json').read_text()) if (DATOS / 'nombres.json').exists() else {}
    res, vistos = [], set()
    for c in L.coches(str(GLOBAL / 'GlobalB.lzc')):
        cid = c['nombre'].lower()
        if cid not in b['pvehicle']:  # modelo con otro nombre de datos (FERRARI360 → 360spider): el único coche con ese MODEL propio
            cands = [n for n, x in b['pvehicle'].items() if x['Data'].get('MODEL') == c['nombre'] and not n.startswith('0x') and x['ParentName'] == 'racers']
            cid = cands[0] if len(cands) == 1 else cid
        if cid not in b['pvehicle'] or valores(b, cid) is None: continue  # sin estadísticas legibles no se puede editar
        if cid in vistos: continue  # coche repetido en la lista del juego: una sola vez
        vistos.add(cid)
        policia = hereda(b, cid, 'cops')  # también los de incógnito (copghost → copmidsize → cops)
        h = L.bh('CARNAME_%s_%s' % (c['marca'], c['base']))
        nombre = propios.get(cid) or es.get(h) or en.get(h)
        if not nombre and policia:  # la policía no tiene CARNAME: se usa el texto de «policía destruido»
            t = es.get(L.bh('HUD_COPDESTROYED_' + c['nombre'])) or en.get(L.bh('HUD_COPDESTROYED_' + c['nombre']))
            nombre = 'Policía · ' + (t.split('^')[0] if t else c['nombre'].title())
        if not nombre:  # etiqueta exacta (CARRERA_GT, DB9...), nunca por parecido
            for l in etiquetas:
                if l[8:].replace('_', '').upper().endswith(c['base'].upper()) and l[8:].replace('_', '').upper() in (c['base'].upper(), (c['marca'] + c['base']).replace(' ', '').upper()):
                    nombre = es.get(L.bh(l)) or en.get(L.bh(l)); break
        foto = FOTOS / (c['nombre'] + '.jpg')
        res.append(dict(id=cid, modelo=c['nombre'], marca='Policía' if policia else c['marca'].title(), policia=bool(policia), nombre=nombre or f"{c['marca'].title()} {c['base']}",
                        fe=f"{L.vlt(cid):08x}", foto=int(foto.stat().st_mtime) if foto.exists() else 0,
                        historial=len(list(HIST.glob(c['nombre'] + '-*.jpg')))))
    from collections import Counter
    rep = Counter(x['nombre'] for x in res)
    for x in res:  # dos coches con el mismo nombre (Ford GT y Ford GT 2017…): se distinguen por su modelo
        if rep[x['nombre']] > 1: x['nombre'] += f" ({x['modelo']})"
    res.sort(key=lambda x: x['nombre'].lower())
    return res


# ---------- juego abierto: coche en uso ----------
def leer_enuso():
    try:
        r = wine(str(TRUCOS / 'enuso.exe'), timeout=20)
    except subprocess.TimeoutExpired:
        return dict(estado='cerrado')
    salida = r.stdout.split()
    if 'cerrado' in salida: return dict(estado='cerrado')
    if 'sinpartida' in salida: return dict(estado='sinpartida')
    claves = {c['fe'] for c in lista_rapida()}

    def cual(tipo):  # FEKey o VehicleKey: según el coche, la que coincide con el taller es una u otra
        m = re.search(tipo + r' ([0-9a-f]{8}) ([0-9a-f]{8})', r.stdout)
        if not m: return None
        return m.group(2) if m.group(2) in claves else m.group(1) if m.group(1) in claves else None
    return dict(estado='abierto', fe=cual('enuso'), rapida=cual('rapida'))


_lista = {}
def lista_rapida():
    """lista_coches() guardada mientras no cambien los archivos del juego ni las fotos (se pide cada 4 s)."""
    firma = bd_actual()['firma'] + str(FOTOS.stat().st_mtime_ns)
    if _lista.get('firma') != firma: _lista.update(firma=firma, lista=lista_coches())
    return _lista['lista']


def ventanas():  # solo en Hyprland; en otros escritorios no hay lista (las fotos del juego no funcionan)
    if not shutil.which('hyprctl'): return []
    return json.loads(subprocess.run(['hyprctl', 'clients', '-j'], capture_output=True, text=True).stdout or '[]')


def avisar(texto):
    """Aviso de escritorio al terminar un trabajo largo: `ventana` (PC y teléfono) si existe; si no, notify-send."""
    for orden in (['ventana', 'aviso', texto], ['notify-send', 'Taller NFS', texto]):
        if shutil.which(orden[0]):
            subprocess.Popen(orden, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True); return


def ventana_juego():
    for w in ventanas():
        if 'speed.exe' in (w.get('class', '') + w.get('initialTitle', '') + w.get('title', '')).lower() or 'most wanted' in w.get('title', '').lower():
            return w
    return None


# ---------- fotos ----------
RECORTE = (.21, .265, .80, .705)  # «Selección de coche» del refugio


def hacer_foto():
    """Foto del coche en uso desde Refugio → Selección de coche (necesita Hyprland y grim)."""
    clave = 'fe'
    if not (shutil.which('grim') and shutil.which('hyprctl')):
        return {'error': 'Las fotos del juego solo funcionan en Hyprland con grim instalado.'}
    with cerrojo:
        antes = leer_enuso()
        if antes['estado'] != 'abierto' or not antes.get(clave):
            return {'error': 'Abre el juego, carga tu partida y ve al refugio con el coche a la vista.'}
        coche = next((c for c in lista_coches() if c['fe'] == antes[clave]), None)
        if not coche:
            return {'error': 'El coche que usas no está en la lista del taller.'}
        w = ventana_juego()
        if not w:
            return {'error': 'No encuentro la ventana del juego.'}
        # grim -T captura la ventana del juego aunque esté en otro escritorio o detrás: sin quitarle el foco
        # (con el foco el juego se pone a pantalla completa; sin él, una captura de pantalla saldría descuadrada)
        tmp = Path(tempfile.mktemp(suffix='.png', dir=str(CACHE)))
        r = subprocess.run(['grim', '-T', str(w.get('stableId', '')), str(tmp)], capture_output=True, text=True)
        if r.returncode or not tmp.exists():
            return {'error': 'No pude sacar la foto de la ventana del juego: ' + (r.stderr.strip() or 'sin detalle')}
        despues = leer_enuso()
        if despues.get(clave) != antes[clave]:  # cambió de coche mientras se sacaba: la foto no vale
            tmp.unlink(missing_ok=True)
            return {'error': 'Cambiaste de coche mientras se sacaba la foto. Prueba otra vez.'}
        from PIL import Image
        im = Image.open(tmp).convert('RGB'); tmp.unlink(missing_ok=True)
        W, H = im.size
        from PIL import ImageStat
        if max(ImageStat.Stat(im).mean) < 8:  # casi negra: el juego no estaba dibujando (minimizado, cargando…)
            return {'error': 'La foto salió negra. Espera a que el juego muestre el coche y prueba otra vez.'}
        x0, y0, x1, y1 = RECORTE
        im = im.crop((int(W * x0), int(H * y0), int(W * x1), int(H * y1)))  # solo el coche, sin menús ni marcadores
        im.thumbnail((960, 960))
        destino = FOTOS / (coche['modelo'] + '.jpg')
        if destino.exists():
            os.replace(destino, HIST / f"{coche['modelo']}-{destino.stat().st_mtime_ns}.jpg")  # ns: dos fotos en el mismo segundo no se pisan
        im.save(str(destino) + '.nuevo.jpg', quality=88); os.replace(str(destino) + '.nuevo.jpg', destino)
        return {'ok': True, 'id': coche['id'], 'nombre': coche['nombre']}


def deshacer_foto(cid):
    """La foto actual va a descartadas y vuelve la anterior (si no hay anterior, el coche se queda sin foto)."""
    with cerrojo:
        c = next((x for x in lista_coches() if x['id'] == cid), None)
        if not c: return {'error': 'Ese coche ya no está en el juego.'}
        modelo = c['modelo']
        actual = FOTOS / (modelo + '.jpg')
        if not actual.exists(): return {'error': 'Este coche no tiene foto que deshacer.'}
        os.replace(actual, DESC / f'{modelo}-{time.time_ns()}.jpg')
        anteriores = sorted(HIST.glob(modelo + '-*.jpg'), key=lambda f: f.stat().st_mtime_ns)  # la más reciente al final
        if anteriores:
            os.replace(anteriores[-1], actual)
        return {'ok': True, 'queda': actual.exists()}


# ---------- guardar estadísticas ----------
def fmt(v):
    return ('%.6f' % v).rstrip('0').rstrip('.')


def script_cambios(b, coche, nuevo, exacto=False, estable=False):
    ahora = valores(b, coche)
    if ahora is None: raise RuntimeError('No pude leer las estadísticas actuales de este coche.')
    usos = {}
    for n, x in b['pvehicle'].items():
        for cl in CLASES[1:]:
            f = x['Data'].get(cl)
            if f:
                for r in f['Data']: usos.setdefault((cl, r['CollectionKey']), set()).add(n)
    lineas = []

    def propias(cl):
        """Piezas solo de este coche: si las comparte (o las hereda, como el nitro) se copian con nombre propio."""
        rs = refs(b, coche, cl); _, dueño = campo(b, coche, cl)
        nuevas = []
        for i, r in enumerate(rs):
            if r == 'default' or (dueño == coche and usos.get((cl, r)) == {coche}):
                nuevas.append(r); continue
            nombre = f'{coche}_tl{i}'
            if nombre not in b[cl]:
                lineas.append(f'copy_node {cl} {r} {nodo(b, cl, r)["ParentName"]} {nombre}')
            nuevas.append(nombre)
        if nuevas != rs:
            if dueño != coche:
                lineas.append(f'add_field pvehicle {coche} {cl}')
                lineas.append(f'resize_field pvehicle {coche} {cl} {len(rs)}')
            for i, r in enumerate(nuevas):
                lineas.append(f'update_field pvehicle {coche} {cl}[{i}] Collection {r}')
                lineas.append(f'update_field pvehicle {coche} {cl}[{i}] ClassKey {cl}')  # sin esto queda vacío y el juego se cierra al sacar el coche
        return nuevas

    def cambia(cl, fn):
        orig = refs(b, coche, cl); nuevas = propias(cl)
        for i, (r_orig, r) in enumerate(zip(orig, nuevas)):
            if r_orig in ('default', ''): continue  # '' = pieza vacía en coches de mod (rx8speedt): nada que cambiar
            try: d = nodo(b, cl, r_orig)['Data']
            except KeyError: continue  # pieza que apunta a algo que no existe (rx8speedt, frenos del nivel 2): nada que cambiar
            fn(r, d, i)

    fab = bd_fabrica() if exacto else None
    vf = valores(fab, coche) if fab else None
    exacto = bool(vf)  # «Volver a fábrica» copia los números exactos de fábrica (curva incluida), no proporciones

    def de_fabrica(cl, i):
        rs = refs(fab, coche, cl)
        return nodo(fab, cl, rs[min(i, len(rs) - 1)])['Data']

    if exacto:
        def motor(r, d, i):
            f = de_fabrica('engine', i)
            t = f['TORQUE']['Data']
            if len(t) != len(d['TORQUE']['Data']): lineas.append(f'resize_field engine {r} TORQUE {len(t)}')
            lineas.extend(f'update_field engine {r} TORQUE[{j}] {fmt(num(x))}' for j, x in enumerate(t))
            lineas.extend(f'update_field engine {r} {c} {fmt(num(f[c]))}' for c in ('MAX_RPM', 'RED_LINE'))
        if nuevo['potencia'] != ahora['potencia'] or nuevo['rpm'] != ahora['rpm'] or ahora['curva'] != vf['curva']:
            cambia('engine', motor)
    else:
        k = nuevo['potencia'] / ahora['potencia']
        if abs(k - 1) > 1e-6:
            cambia('engine', lambda r, d, i: lineas.extend(f'update_field engine {r} TORQUE[{j}] {fmt(num(t) * k)}' for j, t in enumerate(d['TORQUE']['Data'])))
        k2 = nuevo['rpm'] / ahora['rpm']
        if abs(k2 - 1) > 1e-6:
            cambia('engine', lambda r, d, i: lineas.extend([f'update_field engine {r} MAX_RPM {fmt(round(num(d["MAX_RPM"]) * k2))}',
                                                               f'update_field engine {r} RED_LINE {fmt(round(num(d["RED_LINE"]) * k2))}']))
    for clave, cl, campos, lados, tipo in AJUSTES:
        if ahora[clave] is None or nuevo.get(clave) is None or abs(nuevo[clave] - ahora[clave]) < 1e-9: continue
        k = nuevo[clave] / ahora[clave] if tipo == 'ratio' and ahora[clave] else None

        def poner(r, d, i, cl=cl, campos=campos, lados=lados, k=k, clave=clave):
            f = de_fabrica(cl, i) if exacto else None
            for c in campos:
                for lado in (lados or (None,)):
                    viejo = leer_campo(d, c, (lado,) if lado else None)
                    v = leer_campo(f, c, (lado,) if lado else None) if f else (viejo * k if k is not None else nuevo[clave])
                    lineas.append(f'update_field {cl} {r} {c}{" " + lado if lado else ""} {fmt(v)}')
        cambia(cl, poner)
    # Antiderrape (que nunca se vayan de lado): atrás agarra más que delante, más control de giro
    # y barra estabilizadora trasera más blanda. Siempre desde fábrica (no se acumula); «Volver a fábrica» lo deshace.
    fb = bd_fabrica()
    if (estable or exacto) and fb and coche in fb['pvehicle']:
        def estab(r, d, i, cl):
            rs = refs(fb, coche, cl)
            if not rs: return
            f = nodo(fb, cl, rs[min(i, len(rs) - 1)])['Data']
            pon = lambda c, lado, x: (abs(num(d[c][lado]) - x) > 1e-6) and lineas.append(f'update_field {cl} {r} {c} {lado} {fmt(x)}')
            if cl == 'tires':
                if 'GRIP_SCALE' in d and 'GRIP_SCALE' in f:
                    # sobre el de delante ACTUAL: el guion de manejo ya puesto lo subió a 2 (fábrica = 1); deshacer = igual que delante
                    delante = num(d['GRIP_SCALE']['Front'])
                    pon('GRIP_SCALE', 'Rear', delante if exacto else delante * ESTABLE['agarre_atras'])
                if 'YAW_CONTROL' in d and 'YAW_CONTROL' in f:
                    fy = f['YAW_CONTROL']['Data']
                    for j, x in enumerate(d['YAW_CONTROL']['Data']):
                        y = num(fy[min(j, len(fy) - 1)]); y = y if exacto else min(y * ESTABLE['control_giro'], ESTABLE['control_tope'])
                        if abs(num(x) - y) > 1e-6: lineas.append(f'update_field tires {r} YAW_CONTROL[{j}] {fmt(y)}')
            elif 'SWAYBAR_STIFFNESS' in d and 'SWAYBAR_STIFFNESS' in f:
                fs = f['SWAYBAR_STIFFNESS']
                # antivuelco: delante más dura (se inclina menos); atrás más blanda que delante (no cruza la cola)
                pon('SWAYBAR_STIFFNESS', 'Front', num(fs['Front']) if exacto else num(fs['Front']) * ESTABLE['barra_delante'])
                pon('SWAYBAR_STIFFNESS', 'Rear', num(fs['Rear']) if exacto else min(num(fs['Rear']), num(fs['Front']) * ESTABLE['barra_atras']))
        for cl in ('tires', 'chassis'):
            cambia(cl, lambda r, d, i, cl=cl: estab(r, d, i, cl))
    if abs(nuevo['peso'] - ahora['peso']) > 1e-6:
        if campo(b, coche, 'MASS')[1] != coche: lineas.append(f'add_field pvehicle {coche} MASS')
        lineas.append(f'update_field pvehicle {coche} MASS {fmt(nuevo["peso"])}')
    # quitar repetidos manteniendo el orden (propias() se llama una vez por cambio)
    vistas = set(); final = []
    for l in lineas:
        if l in vistas: continue
        vistas.add(l); final.append(l)
    return final


def aplicar(lineas, carpeta_global, salida):
    """Aplica el script a una COPIA de GLOBAL y devuelve la carpeta con los archivos nuevos."""
    trabajo = Path(tempfile.mkdtemp(prefix='aplicar-', dir=str(CACHE)))
    shutil.copytree(carpeta_global, trabajo / 'G', ignore=shutil.ignore_patterns('*.BUN', '*.bun', '*.LZC', '*.bak', '*.bacc'))
    (trabajo / 'cambios.nfsms').write_text('\n'.join(lineas) + '\n')
    r = wine(ATTR, 'apply-script-bin', '-i', z(trabajo / 'G'), '-o', z(salida), '-p', 'MOST_WANTED', '-s', z(trabajo / 'cambios.nfsms'))
    shutil.rmtree(trabajo, ignore_errors=True)
    if not (salida / 'main/attributes.bin').exists():
        raise RuntimeError('Attribulator no aceptó los cambios: ' + (r.stdout + r.stderr)[-600:])
    return salida / 'main'


def escribir_juego(lineas, comprobar, etiqueta):
    """Aplica el guion a una copia, lo vuelve a leer y llama comprobar(carpeta_leída) (lanza error si algo no cuadra);
    solo entonces hace copia de seguridad y cambia los archivos del juego. Llamar con el cerrojo puesto."""
    if juego_abierto(): raise RuntimeError('El juego está abierto: ciérralo para guardar esto (con él abierto no se puede).')
    CACHE.mkdir(parents=True, exist_ok=True)
    salida = Path(tempfile.mkdtemp(prefix='salida-', dir=str(CACHE)))
    try:
        nuevos = aplicar(lineas, GLOBAL, salida)
        prueba = salida / 'G'; shutil.copytree(GLOBAL, prueba, ignore=shutil.ignore_patterns('*.BUN', '*.bun', '*.LZC', '*.bak', '*.bacc'))
        for f in ARCHIVOS: shutil.copy2(nuevos / f, prueba / f)
        out = unpack(prueba, 'prueba-' + str(int(time.time() * 1000)))
        try: comprobar(out)
        finally: shutil.rmtree(out, ignore_errors=True)
        copia = COPIAS / sello(); copia.mkdir(parents=True)  # nombre único: nunca pisa una copia anterior
        for f in ARCHIVOS: shutil.copy2(GLOBAL / f, copia / f)
        (copia / 'cambios.nfsms').write_text(f'# {etiqueta}\n' + '\n'.join(lineas) + '\n')
        for f in ARCHIVOS: escribir_atomico(GLOBAL / f, (nuevos / f).read_bytes())
        return {'ok': True, 'copia': str(copia), 'lineas': len(lineas)}
    finally:
        shutil.rmtree(salida, ignore_errors=True)


def sello():
    return time.strftime('%Y%m%d-%H%M%S') + '-%03d' % (time.time_ns() // 1_000_000 % 1000)


def juego_abierto():
    if WINDOWS:
        r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq speed.exe', '/NH'], capture_output=True, text=True, errors='replace')
        return 'speed.exe' in r.stdout.lower()
    return subprocess.run(['pgrep', '-x', 'speed.exe'], capture_output=True).returncode == 0


def guardar(coche, nuevo, exacto=False, estable=False):
    with cerrojo:
        b = bd_actual()
        if coche not in b['pvehicle']: return {'error': 'Ese coche ya no está en el juego.'}
        lineas = script_cambios(b, coche, nuevo, exacto, estable)
        if not lineas: return {'error': 'No hay cambios que guardar.'}

        def comprobar(out):  # los archivos nuevos se leen sin errores y tienen los valores pedidos
            bp = {c: clase(out, c) for c in CLASES}
            for cl in CLASES[1:]:  # cada pieza del coche debe decir de qué tipo es (ClassKey vacío = el juego se cierra)
                f, _ = campo(bp, coche, cl)
                if f and any(r.get('ClassKey') != cl for r in f['Data']):
                    raise RuntimeError(f'La pieza «{cl}» quedó sin tipo. No toqué el juego.')
            for l in lineas:  # los cambios antiderrape (y cualquier update_field de neumáticos/chasis) quedaron escritos
                m = re.fullmatch(r'update_field (tires|chassis) (\S+) (\w+)(?:\[(\d+)\])?(?: (Front|Rear))? (\S+)', l)
                if not m: continue
                cl, r, c, j, lado, x = m.groups(); d = nodo(bp, cl, r)['Data'][c]
                y = num(d['Data'][int(j)] if j else d[lado] if lado else d)
                if abs(y - float(x)) > max(0.011 * abs(float(x)), 1e-3):
                    raise RuntimeError(f'Comprobación fallida en {c}: pedí {x} y quedó {y}. No toqué el juego.')
            leido = valores(bp, coche)
            if leido is None: raise RuntimeError('Tras el cambio no pude leer el coche. No toqué el juego.')
            for k in nuevo:
                if nuevo[k] is None or leido.get(k) is None: continue
                if abs(leido[k] - nuevo[k]) > max(0.011 * abs(nuevo[k]), 1e-3):
                    raise RuntimeError(f'Comprobación fallida en {k}: pedí {nuevo[k]} y quedó {leido[k]}. No toqué el juego.')
        return escribir_juego(lineas, comprobar, coche)


# ---------- herramientas (pestaña «Herramientas») ----------
ESTABLE = dict(agarre_atras=1.15, control_giro=1.5, control_tope=2.0, barra_atras=0.8, barra_delante=1.3)  # antiderrape de «Mejor versión»
TRUCOS = AQUI / 'trucos'  # dinero.exe, mem.exe, enuso.exe: se compilan con ../instalar.sh
INI = JUEGO / 'scripts/NFSMWExtraOptionsSettings.ini'
VELOCIDAD_JUEGO = '0x901B1C'  # float GameSpeed de Extra Options en memoria (1 = normal)
# opciones de Extra Options que se leen al abrir el juego: clave, sección, tipo, mínimo, máximo, de fábrica
OPCIONES = {  # clave: (sección, tipo, mínimo, máximo, de fábrica, grupo, título, qué hace)
    'GameSpeed': ('Gameplay', 'num', 0.2, 3, 1, 'Locuras', 'Velocidad del juego (siempre)', 'Cada vez que abras el juego. 1 = normal; menos = cámara lenta, más = todo acelerado.'),
    'CarScale': ('Gameplay', 'num', 0.3, 5, 1, 'Locuras', 'Tamaño de los coches', '1 = normal; 3 = coches gigantes, 0,5 = de juguete.'),
    'WorldAnimationSpeed': ('Gameplay', 'num', 0, 500, 45, 'Locuras', 'Viento del mundo', 'Lo rápido que se mueven árboles y banderas (45 = normal).'),
    'NosTrailRepeatCount': ('Gameplay', 'int', 0, 64, 8, 'Locuras', 'Estela del nitro', 'Lo larga que queda la estela de luces al usar nitro (8 = normal).'),
    'SBRechargeTime': ('Gameplay', 'num', 1, 60, 25, 'Speedbreaker (tiempo bala)', 'Recarga del tiempo bala', 'Segundos que tarda en recargarse (25 = normal).'),
    'SBRechargeSpeedLimit': ('Gameplay', 'num', 0, 300, 100, 'Speedbreaker (tiempo bala)', 'Velocidad para recargar', 'Por encima de esta velocidad (mph) se recarga (100 = normal).'),
    'SBMassMultiplier': ('Gameplay', 'num', 1, 20, 2, 'Speedbreaker (tiempo bala)', 'Fuerza al chocar en tiempo bala', 'Cuánto más pesa tu coche mientras lo usas (2 = normal).'),
    'High': ('TrafficControllers', 'int', 0, 100, 50, 'Tráfico y rivales', 'Tráfico «Máximo»', 'Cantidad de coches por la calle con el tráfico en Máximo (50 = normal).'),
    'Maximum': ('OpponentControllers', 'int', 0, 6, 6, 'Tráfico y rivales', 'Rivales por carrera', 'Máximo de rivales que puedes elegir.'),
    'MoreCarsForOpponents': ('OpponentControllers', 'si', 0, 1, 0, 'Tráfico y rivales', 'Rivales con coches de policía', 'Los rivales pueden usar coches extra y de policía.'),
    'NoCatchUp': ('Gameplay', 'si', 0, 1, 0, 'Tráfico y rivales', 'Rivales sin ayuda', 'Quita la «goma» que acelera a los rivales cuando van detrás.'),
    'MinimumHeatLevel': ('Pursuit', 'int', 1, 10, 1, 'Policía', 'Nivel de búsqueda mínimo', 'La policía nunca baja de este nivel.'),
    'MaximumHeatLevel': ('Pursuit', 'int', 1, 10, 10, 'Policía', 'Nivel de búsqueda máximo', 'Hasta qué nivel puede subir.'),
    'PursuitActionMode': ('Pursuit', 'si', 0, 1, 0, 'Policía', 'Persecuciones en carrera', 'Bloqueos y refuerzos también durante las carreras.'),
    'SpeedingLimit': ('Pursuit', 'num', 10, 200, 67, 'Policía', 'Límite para multa por velocidad', 'Metros por segundo para la multa por exceso (67 = normal).'),
    'AlwaysRain': ('Weather', 'si', 0, 1, 0, 'Clima', 'Lluvia siempre', 'Llueve en todas las carreras y paseos.'),
    'GeneralRainAmount': ('Weather', 'num', 0, 10, 1, 'Clima', 'Cantidad de lluvia', '1 = normal; 5 = diluvio.'),
    'RainSize': ('Weather', 'num', 0.001, 0.2, 0.01, 'Clima', 'Tamaño de las gotas', '0,01 = normal; 0,1 = gotas enormes.'),
    'RainSpeed': ('Weather', 'num', 0, 0.5, 0.03, 'Clima', 'Velocidad de la lluvia', '0,03 = normal.'),
    'RoadReflectionAmount': ('Weather', 'num', 0, 5, 1, 'Clima', 'Brillo del suelo mojado', '1 = normal.'),
    'Red': ('VisualTreatment', 'num', 0, 2, 0.88, 'Colores de la imagen', 'Rojo', 'Cuánto rojo tiene la imagen.'),
    'Green': ('VisualTreatment', 'num', 0, 2, 0.8, 'Colores de la imagen', 'Verde', 'Cuánto verde tiene la imagen.'),
    'Blue': ('VisualTreatment', 'num', 0, 2, 0.44, 'Colores de la imagen', 'Azul', 'Cuánto azul tiene la imagen.'),
    'Saturation': ('VisualTreatment', 'num', 0, 2, 0.5, 'Colores de la imagen', 'Saturación', '0 = blanco y negro; 2 = colores chillones.'),
    'ColorBloomIntensity': ('VisualTreatment', 'num', 0, 5, 1.75, 'Colores de la imagen', 'Resplandor', 'Brillo alrededor de las luces.'),
    'RemoveNeonBarriers': ('Gameplay', 'si', 0, 1, 0, 'Mapa', 'Quitar barreras de neón', 'Quita las barreras que marcan la ruta o zonas cerradas.'),
    'RemoveOldBridgeBarrier': ('Gameplay', 'si', 0, 1, 0, 'Mapa', 'Abrir el puente viejo', 'Quita la barrera que cierra el puente viejo.'),
    'EnableHiddenCameraModes': ('Gameplay', 'si', 0, 1, 0, 'Mapa', 'Cámaras ocultas', 'Activa cámaras escondidas del juego.'),
}


def leer_ini():
    sec, res = None, {}
    for l in INI.read_text(encoding='latin1').splitlines():
        m = re.match(r'\s*\[(\w+)\]', l)
        if m: sec = m.group(1); continue
        m = re.match(r'\s*(\w+)\s*=\s*([-0-9.]+)', l)
        if m and m.group(1) in OPCIONES and OPCIONES[m.group(1)][0] == sec: res[m.group(1)] = float(m.group(2))
    return res


def poner_ini(cambios):
    """Cambia solo el número de cada opción (los comentarios se quedan), con copia antes."""
    for k, x in cambios.items():
        if k not in OPCIONES: raise ValueError(f'Opción desconocida: {k}')
        _, tipo, lo, hi, *_ = OPCIONES[k]
        if not lo <= x <= hi: raise ValueError(f'{k} debe ir de {lo} a {hi}')
    if juego_abierto(): raise RuntimeError('El juego está abierto: estas opciones solo se leen al abrirlo. Ciérralo primero.')
    sec, fuera = None, []
    texto = INI.read_text(encoding='latin1')
    for l in texto.splitlines(keepends=True):
        m = re.match(r'\s*\[(\w+)\]', l)
        if m: sec = m.group(1)
        m = re.match(r'(\s*)(\w+)(\s*=\s*)([-0-9.]+)(.*)', l, re.S)
        if m and m.group(2) in cambios and OPCIONES[m.group(2)][0] == sec:
            x = cambios[m.group(2)]; v = str(int(round(x))) if OPCIONES[m.group(2)][1] != 'num' else fmt(x)
            l = m.group(1) + m.group(2) + m.group(3) + v + m.group(5)
        fuera.append(l)
    nuevo = ''.join(fuera)
    if nuevo != texto:
        COPIAS.mkdir(parents=True, exist_ok=True)
        shutil.copy2(INI, COPIAS / ('opciones-' + sello() + '.ini'))
        escribir_atomico(INI, nuevo.encode('latin1'))
    leido = leer_ini()
    mal = [k for k, x in cambios.items() if abs(leido.get(k, -1e9) - x) > 1e-3]
    if mal: raise RuntimeError('No quedó bien: ' + ', '.join(mal))
    return {'ok': True}


def en_vivo(accion, valor):
    """Cambios en la memoria del juego abierto (no tocan archivos; se pierden al cerrarlo)."""
    if not juego_abierto(): return {'error': 'El juego no está abierto: esto solo funciona con el juego en marcha.'}
    if not (TRUCOS / 'dinero.exe').exists(): return {'error': 'Faltan los trucos compilados: ejecuta ./instalar.sh una vez.'}
    if accion == 'dinero':
        if not leer_enuso().get('fe'): return {'error': 'Carga tu partida primero: en el menú el dinero aún no existe.'}
        r = wine(str(TRUCOS / 'dinero.exe'), 'poner', str(int(valor)), timeout=30)
    elif accion == 'desbloquear':
        r = wine(str(TRUCOS / 'dinero.exe'), 'desbloquear', '1' if valor else '0', timeout=30)
    elif accion == 'velocidad':
        if not 0.2 <= float(valor) <= 3: return {'error': 'La velocidad del juego va de 0,2 a 3.'}
        r = wine(str(TRUCOS / 'mem.exe'), 'ponerf', VELOCIDAD_JUEGO, fmt(float(valor)), timeout=30)
    else:
        return {'error': 'Herramienta desconocida.'}
    texto = (r.stdout + r.stderr).strip()
    if r.returncode != 0: return {'error': 'No funcionó: ' + texto[-200:]}
    return {'ok': True, 'detalle': texto[-200:]}


def leer_vivo():
    if not juego_abierto(): return {'abierto': False}
    if not (TRUCOS / 'dinero.exe').exists(): return {'abierto': True, 'velocidad': None, 'dinero': None}
    r = wine(str(TRUCOS / 'mem.exe'), 'leerf', VELOCIDAD_JUEGO, '1', timeout=30)
    m = re.search(r'\s([-0-9.e+]+)\s*$', r.stdout)
    d = wine(str(TRUCOS / 'dinero.exe'), 'leer', timeout=30)
    n = re.search(r'(\d{2,})', d.stdout)
    return {'abierto': True, 'velocidad': float(m.group(1)) if m else None, 'dinero': int(n.group(1)) if n else None}


# Persecuciones: modos sobre los valores de fábrica de cada nivel de búsqueda (heat_01..heat_10)
POLICIA = {
    'normal': {},
    'tranquila': {'FullEngagementCopCount': 0.3, 'TimeBetweenCopSpawn': 3, 'roadblockprobability': 0, 'evadetimeout': 0.3,
                  'NumPatrolCars': 0.5, 'CollapseAggression': 0.5},
    'kamikaze': {'FullEngagementCopCount': 1.5, 'TimeBetweenCopSpawn': 0.5, 'roadblockprobability': 'x100', 'CollapseAggression': 'x1',
                 'BoxinTightness': 'x1', 'CollapseSpeed': 1.5, 'MaxCopsCollapsing': 1.5},
    'eterna': {'evadetimeout': 10, 'TimeToHideInZone': 10, 'MeterDeadZoneEvadeDist': 0.3, 'EvadeSuccessHeatAdjust': 'x1'},
}


def _niveles(carpeta):
    return {n: x for n, x in clase(carpeta, 'pursuitlevels').items() if re.fullmatch(r'heat_\d\d', n)}


def policia(modo):
    if modo not in POLICIA: return {'error': 'Modo de persecución desconocido.'}
    bd_fabrica()  # asegura la lectura de fábrica
    fab = _niveles(CACHE / 'fabrica'); lineas, pedido = [], {}
    for n, x in fab.items():
        for k, f in POLICIA[modo].items():
            v0 = x['Data'].get(k)
            if v0 is None: continue
            v = float(f[1:]) if isinstance(f, str) else num(v0) * f
            if re.fullmatch(r'-?\d+', str(v0)): v = max(1 if f != 0 else 0, round(v)) if k != 'roadblockprobability' else round(v)
            pedido[(n, k)] = v
        for k in set().union(*[set(m) for m in POLICIA.values()]):  # lo que no toca este modo vuelve a fábrica
            if (n, k) not in pedido and x['Data'].get(k) is not None: pedido[(n, k)] = num(x['Data'][k])
    lineas = [f'update_field pursuitlevels {n} {k} {fmt(v)}' for (n, k), v in sorted(pedido.items())]

    def comprobar(out):
        leido = _niveles(out)
        for (n, k), v in pedido.items():
            if abs(num(leido[n]['Data'][k]) - v) > max(0.011 * abs(v), 1e-3): raise RuntimeError(f'{n} {k}: pedí {v}, quedó {leido[n]["Data"][k]}')
    with cerrojo:
        r = escribir_juego(lineas, comprobar, 'policía ' + modo)
    (DATOS / 'policia.txt').write_text(modo)
    return r


# Modos para un coche (sobre sus valores de FÁBRICA; se guardan con guardar(), que comprueba y hace copia)
MODOS = {
    'cohete': 'La Mejor versión con el peso al mínimo: acelera como un cohete.',
    'hielo': 'Casi sin agarre ni frenos: como conducir sobre hielo.',
    'choque': 'Muy pesado y con poco agarre: autos de choque que empujan todo.',
    'lunar': 'Ligerísimo, sin carga y con muelles blandos: salta en cada bache.',
    'reversa': 'Marcha atrás tan larga como la última marcha (¡a 300 km/h hacia atrás!). Pulsa otra vez para quitarla.',
}


def dentro(coche, n):
    """Cada valor dentro de la barra de ESTE coche (del límite, o de lo que ya tenga, al otro)."""
    b = bd_actual(); v = valores(b, coche); top = valores(b, coche, top=True) or v; lim = limites()
    for k in list(n):
        a = v.get(k)
        if a is None: n.pop(k); continue
        lo, hi = min(lim[k]['lo'], a), max(tope_serie(k, v, top), a)
        n[k] = min(max(n[k], lo), hi)
    return n


def reversa(coche):
    """La marcha atrás (GEAR_RATIO[0]) pasa a valer como la última marcha; si ya lo estaba, vuelve a la de fábrica."""
    b = bd_actual(); lineas, pedido = [], {}; fab = bd_fabrica() or {}
    usos = [n for n, x in b['pvehicle'].items() if any(r['CollectionKey'] in refs(b, coche, 'transmission')
            for r in (x['Data'].get('transmission') or {}).get('Data', []))]
    if [n for n in usos if n != coche]: return {'error': 'Este coche comparte la caja de cambios con otros; no la toco para no cambiarlos también.'}
    for r in refs(b, coche, 'transmission'):
        if r in ('default', '') or r not in b['transmission']: continue
        g = [num(x) for x in b['transmission'][r]['Data']['GEAR_RATIO']['Data']]
        x = g[-1]
        if abs(g[0] - g[-1]) < 1e-6:  # ya estaba rápida: volver a la de fábrica (o a la de 1.ª si no hay)
            gf = fab.get('transmission', {}).get(r, {}).get('Data', {}).get('GEAR_RATIO', {}).get('Data')
            x = num(gf[0]) if gf else g[2]
        pedido[r] = x; lineas.append(f'update_field transmission {r} GEAR_RATIO[0] {fmt(x)}')
    if not lineas: return {'error': 'No encontré la caja de cambios de este coche.'}

    def comprobar(out):
        t = clase(out, 'transmission')
        for r, x in pedido.items():
            if abs(num(t[r]['Data']['GEAR_RATIO']['Data'][0]) - x) > 1e-3: raise RuntimeError('La marcha atrás no quedó bien.')
    with cerrojo:
        return escribir_juego(lineas, comprobar, coche + ' marcha atrás')


def modo_coche(coche, modo):
    if modo not in MODOS: return {'error': 'Modo desconocido.'}
    if modo == 'reversa': return reversa(coche)
    b = bd_actual(); v = valores(b, coche)
    if not v: return {'error': 'No pude leer este coche.'}
    top = valores(b, coche, top=True) or v; lim = limites(); fab = fabrica(coche) or v
    claves = set(OBLIGATORIOS) | {k for k, *_ in AJUSTES}
    n = {k: fab[k] for k in claves if isinstance(fab.get(k), (int, float)) and isinstance(v.get(k), (int, float))}
    bajo = lambda k: lim[k]['lo']
    alto = lambda k: tope_serie(k, v, top)
    if modo == 'cohete':
        n.update(ideal(coche)['nuevo']); n['peso'] = bajo('peso')
    elif modo == 'hielo':
        n['agarre'] = bajo('agarre'); n['frenos'] = max(bajo('frenos'), fab['frenos'] * 0.3)
    elif modo == 'choque':
        n['peso'] = min(alto('peso'), 5000); n['agarre'] = max(bajo('agarre'), fab['agarre'] * 0.6)
        n['potencia'] = min(alto('potencia'), fab['potencia'] * 4)  # para mover tanto peso
    elif modo == 'lunar':
        n['peso'] = bajo('peso')
        for k, x in (('carga', bajo('carga')), ('muelles', bajo('muelles')), ('altura', alto('altura'))):
            if k in n: n[k] = x
    return guardar(coche, dentro(coche, n))


# Cámara: multiplica ángulo de visión, distancia y altura de las vistas de persecución (sobre los valores de fábrica)
CAMARAS = ('far', 'close', 'drift', 'pursuit')
CAMPOS_CAM = {'fov': 'FOV', 'distancia': 'LAG', 'altura': 'HEIGHT'}


def camara_actual():
    f = DATOS / 'camara.json'
    return json.loads(f.read_text()) if f.exists() else {k: 1.0 for k in CAMPOS_CAM}


def camara(factores):
    for k, x in factores.items():
        if k not in CAMPOS_CAM or not 0.3 <= x <= 3: return {'error': 'Cada ajuste de cámara va de 0,3 a 3.'}
    bd_fabrica(); fab = clase(CACHE / 'fabrica', 'camerainfo'); pedido = {}
    for cam in CAMARAS:
        for k, campo_ in CAMPOS_CAM.items():
            for i, x in enumerate(fab[cam]['Data'][campo_]['Data']):
                pedido[(cam, campo_, i)] = num(x) * factores.get(k, 1.0)
    lineas = [f'update_field camerainfo {c} {f}[{i}] {fmt(v)}' for (c, f, i), v in pedido.items()]

    def comprobar(out):
        t = clase(out, 'camerainfo')
        for (c, f, i), v in pedido.items():
            if abs(num(t[c]['Data'][f]['Data'][i]) - v) > max(1e-3, 0.011 * abs(v)): raise RuntimeError(f'Cámara {c} {f}: no quedó bien.')
    with cerrojo:
        r = escribir_juego(lineas, comprobar, 'cámara')
    (DATOS / 'camara.json').write_text(json.dumps({k: factores.get(k, 1.0) for k in CAMPOS_CAM}))
    return r


# Todos los coches iguales a uno: en segundo plano, coche a coche (cada uno con su comprobación y copia)
igualar_estado = {'corriendo': False}


MEJOR_TODOS = '*mejor*'  # «modelo» especial: cada coche a su propia «Mejor versión» con antiderrape
FABRICA_TODOS = '*fabrica*'  # «modelo» especial: todos los coches como vienen en el juego (deshace todo)
SIN_MEJOR = ('bmw335e92', 'corvettezr1c7', 'huayrabc')  # coches de mod con piezas sin nombre: no se pueden editar


def normalidad_total():
    """«Todos a la normalidad»: TODO el juego como viene (coches, nitro, cámara, policía, manejo, opciones), con copia."""
    if igualar_estado.get('corriendo'): return {'error': 'Ya hay un trabajo en marcha; espera a que termine.'}
    if juego_abierto(): return {'error': 'Cierra el juego primero.'}
    if not FABRICA_SRC.exists(): return {'error': 'No encuentro la copia original del juego.'}
    est = igualar_estado
    est.update(corriendo=True, modelo=FABRICA_TODOS, hechos=0, total=3, fallos=[], motivos={}, inicio=time.time(), fin=None, actual='')

    def trabajo():
        tmp = Path(tempfile.mkdtemp(prefix='normal-', dir=str(CACHE)))
        try:
            with cerrojo:
                est['actual'] = 'preparando los datos originales'
                g = juego_original(tmp); est['hechos'] = 1
                est['actual'] = 'comprobando que se leen bien'
                out = unpack(g, 'prueba-' + str(int(time.time() * 1000)))
                try:
                    bp = {c: clase(out, c) for c in CLASES}
                    if not valores(bp, 'corolla') or len(bp['pvehicle']) < 100: raise RuntimeError('Los datos originales no se leen bien. No toqué el juego.')
                finally: shutil.rmtree(out, ignore_errors=True)
                est['hechos'] = 2
                if juego_abierto(): raise RuntimeError('Se abrió el juego. No toqué nada.')
                est['actual'] = 'escribiendo (con copia de seguridad)'
                copia = COPIAS / sello(); copia.mkdir(parents=True)
                for f in ARCHIVOS: shutil.copy2(GLOBAL / f, copia / f)
                (copia / 'cambios.nfsms').write_text('# todos a la normalidad: datos originales + ' + ', '.join(g2.name for g2 in AÑADIDOS) + '\n')
                for f in ARCHIVOS: escribir_atomico(GLOBAL / f, (g / f).read_bytes())
                (DATOS / 'policia.txt').write_text('normal')
                escribir_atomico(DATOS / 'camara.json', json.dumps({k: 1.0 for k in CAMPOS_CAM}).encode())
                poner_ini({k: x[4] for k, x in OPCIONES.items()})  # opciones de Extra Options como vienen (también con copia)
                est['hechos'] = 3
        except Exception as e:
            est['fallos'].append('todo'); est['motivos']['todo'] = str(e)[:300]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            est.update(corriendo=False, fin=time.time(), actual='')
            avisar('Taller NFS: ' + ('todo el juego está como viene.' if not est['fallos'] else 'no pude volver a la normalidad: ' + est['motivos'].get('todo', '')))
    threading.Thread(target=trabajo, daemon=True).start()
    return {'ok': True, 'total': 3}


def igualar(modelo):
    if modelo == FABRICA_TODOS: return normalidad_total()
    b = bd_actual(); mejor = modelo == MEJOR_TODOS; normal = False
    m = None if mejor or normal else valores(b, modelo)
    if not (mejor or normal) and not m: return {'error': 'No pude leer ese coche.'}
    if normal and not bd_fabrica(): return {'error': 'No tengo los datos de fábrica del juego.'}
    if igualar_estado.get('corriendo'): return {'error': 'Ya estoy igualando los coches; espera a que termine.'}
    if juego_abierto(): return {'error': 'Cierra el juego primero.'}
    ids = [c['id'] for c in lista_rapida() if c['id'] != modelo and not ((mejor or normal) and c['id'] in SIN_MEJOR)]
    igualar_estado.update(corriendo=True, modelo=modelo, hechos=0, total=len(ids), fallos=[], motivos={}, inicio=time.time(), fin=None, actual='')
    claves = set(OBLIGATORIOS) | {k for k, *_ in AJUSTES}

    def uno(c):  # devuelve el motivo del fallo, o None si quedó bien
        try:
            if normal:  # lo mismo que «Volver a fábrica» en cada coche (también quita antiderrape y anti-volteo)
                vf = valores(bd_fabrica(), c)
                r = guardar(c, {k: vf[k] for k in RANGOS}, exacto=True) if vf else {'error': 'sin datos de fábrica'}
            elif mejor:
                v = valores(bd_actual(), c); n = {k: v[k] for k in claves if isinstance(v.get(k), (int, float))}
                n.update(ideal(c)['nuevo']); r = guardar(c, n, estable=True)
            else:
                r = guardar(c, dentro(c, {k: m[k] for k in claves if isinstance(m.get(k), (int, float))}))
            return r['error'] if r.get('error') and r['error'] != 'No hay cambios que guardar.' else None
        except Exception as e: return repr(e)[:200]

    def trabajo():
        est = igualar_estado; malos = []
        try:
            for c in ids:
                est['actual'] = c
                if juego_abierto(): est['fallos'].append('(paré: se abrió el juego)'); break
                if uno(c): malos.append(c)
                est['hechos'] += 1
            for c in malos:  # segundo intento: los fallos sueltos (Attribulator a veces falla una vez) se arreglan solos
                if juego_abierto(): est['fallos'].append('(paré: se abrió el juego)'); break
                est['actual'] = c + ' (2.º intento)'
                motivo = uno(c)
                if motivo: est['fallos'].append(c); est['motivos'][c] = motivo
        finally:
            est.update(corriendo=False, fin=time.time(), actual='')
            mal = len(est['fallos'])
            avisar(f'Taller NFS: terminado. {est["hechos"] - mal} coches bien' + (f', {mal} con fallo.' if mal else '.'))
    threading.Thread(target=trabajo, daemon=True).start()
    return {'ok': True, 'total': len(ids)}


# ---------- servidor ----------
class Web(BaseHTTPRequestHandler):
    def log_message(self, format, *args): pass

    def responder(self, cuerpo, tipo='application/json', codigo=200):
        if isinstance(cuerpo, (dict, list)): cuerpo = json.dumps(cuerpo, ensure_ascii=False).encode()
        self.send_response(codigo); self.send_header('Content-Type', tipo); self.send_header('Cache-Control', 'no-store')
        self.end_headers(); self.wfile.write(cuerpo)

    def do_GET(self):
        try:
            p = self.path.split('?')[0]
            if p == '/': return self.responder((AQUI / 'web/index.html').read_bytes(), 'text/html; charset=utf-8')
            if p == '/api/coches': return self.responder(lista_rapida())
            if p == '/api/enuso': return self.responder(leer_enuso())
            m = re.fullmatch(r'/api/coche/([a-z0-9_]+)', p)
            if m:
                b = bd_actual(); v = valores(b, m.group(1))
                if not v: return self.responder({'error': 'No pude leer las estadísticas de este coche.'}, codigo=404)
                top = valores(b, m.group(1), top=True) or v
                fb = valores(bd_fabrica(), m.group(1), top=True) if bd_fabrica() else None
                lim = limites()
                for k in lim:
                    lim[k]['tope'] = tope_serie(k, v, top)
                    if lim[k]['seguro'] is not None: lim[k]['seguro_serie'] = tope_serie(k, v, top, lim[k]['seguro'])
                return self.responder({'ahora': v, 'fabrica': fabrica(m.group(1)), 'mejorado': fb or top, 'limites': lim})
            m = re.fullmatch(r'/api/ideal/([a-z0-9_]+)', p)
            if m: return self.responder(ideal(m.group(1)))
            if p == '/api/lote': return self.responder(igualar_estado)  # ligero: la página lo mira cada pocos segundos
            if p == '/api/herr':
                return self.responder({'opciones': leer_ini(), 'meta': {k: dict(zip(('sec', 'tipo', 'min', 'max', 'fabrica', 'grupo', 'titulo', 'ayuda'), x)) for k, x in OPCIONES.items()},
                                       'vivo': leer_vivo(), 'policia': (DATOS / 'policia.txt').read_text().strip() if (DATOS / 'policia.txt').exists() else 'normal',
                                       'modos': MODOS, 'camara': camara_actual(), 'igualar': igualar_estado})
            m = re.fullmatch(r'/foto/([A-Z0-9_]+)\.jpg', p)
            if m and (FOTOS / (m.group(1) + '.jpg')).exists():
                return self.responder((FOTOS / (m.group(1) + '.jpg')).read_bytes(), 'image/jpeg')
            self.responder({'error': 'no existe'}, codigo=404)
        except (BrokenPipeError, ConnectionResetError):
            pass  # la página se cerró o recargó antes de la respuesta: lo hecho ya quedó hecho
        except Exception as e:
            self.responder({'error': str(e)}, codigo=500)

    def do_POST(self):
        if self.headers.get('Origin') not in (None, f'http://127.0.0.1:{PUERTO}'):
            return self.responder({'error': 'origen no permitido'}, codigo=403)  # que ninguna web de fuera pueda tocar el juego
        try:
            largo = int(self.headers.get('Content-Length') or 0)
            try:
                datos = json.loads(self.rfile.read(largo) or b'{}')
                assert isinstance(datos, dict)
            except (ValueError, AssertionError):
                return self.responder({'error': 'Los datos enviados no se entienden.'}, codigo=400)
            if self.path == '/api/foto': return self.responder(hacer_foto())
            m = re.fullmatch(r'/api/foto/([a-z0-9_]+)/deshacer', self.path)
            if m: return self.responder(deshacer_foto(m.group(1)))
            m = re.fullmatch(r'/api/guardar/([a-z0-9_]+)', self.path)
            if m:
                try:
                    nuevo = {k: float(datos[k]) for k in OBLIGATORIOS}
                    nuevo.update({k: float(datos[k]) for k, *_ in AJUSTES if datos.get(k) is not None})
                except (KeyError, TypeError, ValueError):
                    return self.responder({'error': 'Faltan valores o no son números.'}, codigo=400)
                b = bd_actual(); v = valores(b, m.group(1)); top = valores(b, m.group(1), top=True) or v
                if not v: return self.responder({'error': 'No pude leer las estadísticas de este coche.'}, codigo=404)
                lim = limites()
                # mismo margen que la barra de la pantalla: del límite (o de lo que el coche ya tenga, si pasa de él) al otro
                def margen(k):
                    lo, hi, a = lim[k]['lo'], tope_serie(k, v, top), v.get(k)
                    return (min(lo, a), max(hi, a)) if a is not None else (lo, hi)
                fuera = [k for k, x in nuevo.items() if not margen(k)[0] * 0.9999 - 1e-9 <= x <= margen(k)[1] * 1.0001 + 1e-9]  # NaN también cae aquí
                if fuera:
                    return self.responder({'error': 'Algún valor pasa del límite que aguanta el juego: ' + ', '.join(fuera)}, codigo=400)
                return self.responder(guardar(m.group(1), nuevo, estable=datos.get('_estable') is True))
            if self.path == '/api/vivo': return self.responder(en_vivo(str(datos.get('accion')), datos.get('valor')))
            if self.path == '/api/opciones':
                try: return self.responder(poner_ini({str(k): float(x) for k, x in datos.items()}))
                except (ValueError, RuntimeError) as e: return self.responder({'error': str(e)}, codigo=400)
            if self.path == '/api/policia': return self.responder(policia(str(datos.get('modo'))))
            if self.path == '/api/camara':
                try: return self.responder(camara({str(k): float(x) for k, x in datos.items()}))
                except (TypeError, ValueError): return self.responder({'error': 'Valores de cámara no válidos.'}, codigo=400)
            if self.path == '/api/igualar': return self.responder(igualar(str(datos.get('modelo'))))
            m = re.fullmatch(r'/api/modo/([a-z0-9_]+)', self.path)
            if m: return self.responder(modo_coche(m.group(1), str(datos.get('modo'))))
            m = re.fullmatch(r'/api/fabrica/([a-z0-9_]+)', self.path)
            if m:
                vf = valores(bd_fabrica(), m.group(1)) if bd_fabrica() else None
                if not vf: return self.responder({'error': 'De este coche no tengo los datos de fábrica exactos.'}, codigo=404)
                return self.responder(guardar(m.group(1), {k: vf[k] for k in RANGOS}, exacto=True))
            self.responder({'error': 'no existe'}, codigo=404)
        except (BrokenPipeError, ConnectionResetError):
            pass  # la página se cerró o recargó antes de la respuesta: lo hecho ya quedó hecho
        except Exception as e:
            self.responder({'error': str(e)}, codigo=500)


def abrir_ventana():
    """Si ya hay una ventana del taller, la trae al frente (Hyprland); si no, abre el navegador (nunca la misma varias veces)."""
    try:
        ya = [c['address'] for c in ventanas() if c.get('title', '').startswith('Taller NFS')]
    except Exception:
        ya = []
    if ya:
        subprocess.run(['hyprctl', 'dispatch', 'hl.dsp.focus({ window = "address:%s" })' % ya[0]], capture_output=True, timeout=5)  # Hyprland con config en Lua
    else:
        webbrowser.open_new(f'http://127.0.0.1:{PUERTO}/')


def preparar():
    """Comprueba lo necesario y, la primera vez, guarda la copia original del juego. Devuelve los problemas (texto)."""
    for d in (FOTOS, HIST, DESC, COPIAS, CACHE): d.mkdir(parents=True, exist_ok=True)
    if not (GLOBAL / 'attributes.bin').exists():
        return [f'No encuentro el juego en «{JUEGO}». Pon la carpeta del juego (la que tiene speed.exe) en config.ini.']
    problemas = []
    if not WINDOWS and not shutil.which('wine'): problemas.append('Falta Wine (instálalo con el gestor de paquetes).')
    if not (FABRICA_SRC / 'attributes.bin').exists():  # primera vez: el juego tal como está ahora es «el original»
        FABRICA_SRC.mkdir(parents=True, exist_ok=True)
        for f in ('attributes.bin', 'gameplay.bin'): shutil.copy2(GLOBAL / f, FABRICA_SRC / f)
        print('Guardé la copia original del juego en', FABRICA_SRC)
    return problemas


def main():
    problemas = preparar()
    for p in problemas: print('AVISO:', p)
    if problemas and not (GLOBAL / 'attributes.bin').exists(): sys.exit(1)
    if '--probar' in sys.argv:  # autocomprobación sin servidor
        cs = lista_coches(); print(len(cs), 'coches;', sum(1 for c in cs if c['foto']), 'con foto')
        print('corolla ahora', valores(bd_actual(), 'corolla')); print('corolla fábrica', fabrica('corolla'))
        return
    try:
        srv = ThreadingHTTPServer(('127.0.0.1', PUERTO), Web)
    except OSError:  # ya está abierto: solo se abre otra ventana del que ya funciona
        abrir_ventana(); print('El taller ya estaba abierto.'); return
    if '--sin-ventana' not in sys.argv: abrir_ventana()
    threading.Thread(target=lambda: (bd_actual(), bd_fabrica()), daemon=True).start()  # leer datos ya: el primer coche abre sin esperar
    print(f'Taller en http://127.0.0.1:{PUERTO}/'); srv.serve_forever()


if __name__ == '__main__':
    main()
