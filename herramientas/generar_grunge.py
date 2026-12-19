"""Genera la biblioteca de grunge de la pestaña Capas (texturas en gris, repetibles, CC0).

Cada textura es un PNG de 8 bits en gris, 1024 px, que se repite sin costuras (todo se
dibuja en un toro: ruidos por FFT y trazos con coordenadas módulo N). 1 = donde hay
«aquello» (arañazo, mancha, saltado...). Junto a las imágenes se escribe grunge.json con
el nombre visible, el tamaño recomendado en cm y los 101 percentiles de cada textura: así
la máscara «Textura» usa «cantidad» como fracción de superficie sin hornear nada.

Uso (en el contenedor o en cualquier Python con numpy y Pillow):
    python herramientas/generar_grunge.py [--hoja ruta.png]
"""

import argparse
import json
import math
import os
import sys

import numpy as np

N = 1024
AQUI = os.path.dirname(os.path.abspath(__file__))
DESTINO = os.path.join(os.path.dirname(AQUI), "scripts", "materials", "grunge")


# ---------------------------------------------------------------- utilidades

def _frecuencias(n=N):
    f = np.fft.fftfreq(n) * n
    return f[:, None], f[None, :]


def ruido(rng, tam_max, tam_min=1.0, pendiente=1.0, estirar=(1.0, 1.0), n=N):
    """Ruido fractal periódico (media 0, desviación 1). ``tam_*`` en píxeles: tamaño de
    la mancha más grande y de la más pequeña. ``estirar`` (y, x) > 1 alarga en ese eje."""
    fy, fx = _frecuencias(n)
    r = np.sqrt((fy * estirar[0]) ** 2 + (fx * estirar[1]) ** 2)
    f_baja = n / float(tam_max)
    f_alta = n / float(max(tam_min, 0.5))
    filtro = (np.maximum(r, f_baja * 0.5)) ** (-pendiente)
    filtro *= 1.0 - np.exp(-(r / f_baja) ** 2)
    filtro *= np.exp(-(r / f_alta) ** 2)
    filtro[0, 0] = 0.0
    a = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((n, n))) * filtro))
    return (a - a.mean()) / (a.std() + 1e-12)


def desenfocar(img, sigma):
    if sigma <= 0:
        return img
    fy, fx = _frecuencias(img.shape[0])
    g = np.exp(-2.0 * (math.pi * sigma / img.shape[0]) ** 2 * (fx ** 2 + fy ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(img) * g))


def suave(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def a01(a):
    a = a - a.min()
    return a / (a.max() + 1e-12)


def muestrear(img, y, x):
    """Bilineal con vuelta (la imagen es un toro)."""
    n = img.shape[0]
    y0 = np.floor(y).astype(np.int64)
    x0 = np.floor(x).astype(np.int64)
    fy = y - y0
    fx = x - x0
    y0 %= n
    x0 %= n
    y1 = (y0 + 1) % n
    x1 = (x0 + 1) % n
    return (img[y0, x0] * (1 - fy) * (1 - fx) + img[y0, x1] * (1 - fy) * fx +
            img[y1, x0] * fy * (1 - fx) + img[y1, x1] * fy * fx)


def deformar(img, rng, fuerza, tam):
    """Deforma el dominio con ruido: bordes irregulares en vez de geométricos."""
    n = img.shape[0]
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float64)
    # ruido suave: con detalle de 1-2 px el dominio se desordena píxel a píxel (moteado)
    fino = max(tam / 6.0, 3.0)
    dy = ruido(rng, tam, fino, 1.2) * fuerza
    dx = ruido(rng, tam, fino, 1.2) * fuerza
    return muestrear(img, yy + dy, xx + dx)


def trazar(lienzo, ys, xs, valores):
    """Deposita puntos (máximo, bilineal) con vuelta."""
    n = lienzo.shape[0]
    y0 = np.floor(ys).astype(np.int64)
    x0 = np.floor(xs).astype(np.int64)
    fy = ys - y0
    fx = xs - x0
    for dy, dx, w in ((0, 0, (1 - fy) * (1 - fx)), (0, 1, (1 - fy) * fx), (1, 0, fy * (1 - fx)), (1, 1, fy * fx)):
        np.maximum.at(lienzo, ((y0 + dy) % n, (x0 + dx) % n), valores * w)


def trazo(rng, y, x, angulo, largo, curva=0.0, temblor=0.0, paso=0.5):
    """Puntos de un trazo (arañazo): arco con temblor."""
    k = max(int(largo / paso), 2)
    t = np.linspace(0.0, 1.0, k)
    ang = angulo + curva * (t - 0.5) + temblor * np.cumsum(rng.standard_normal(k)) / math.sqrt(k)
    ys = y + np.cumsum(np.sin(ang)) * paso
    xs = x + np.cumsum(np.cos(ang)) * paso
    return ys, xs, t


def manchas_redondas(rng, centros, radios, n=N):
    """Campo 0..1 con discos suaves (1 en el centro) dibujados con vuelta."""
    campo = np.zeros((n, n))
    for (cy, cx), r in zip(centros, radios):
        m = int(math.ceil(r + 2))
        iy = np.arange(int(cy) - m, int(cy) + m + 1)
        ix = np.arange(int(cx) - m, int(cx) + m + 1)
        d = np.sqrt((iy[:, None] - cy) ** 2 + (ix[None, :] - cx) ** 2)
        v = np.clip(1.0 - d / max(r, 0.5), 0.0, 1.0)
        sub = np.ix_(iy % n, ix % n)
        campo[sub] = np.maximum(campo[sub], v)
    return campo


def potencia(rng, k, minimo, maximo, exponente=2.2):
    """Tamaños con ley de potencias: muchos pequeños y pocos grandes."""
    u = rng.random(k)
    a = minimo ** (1 - exponente)
    b = maximo ** (1 - exponente)
    return (a + u * (b - a)) ** (1.0 / (1 - exponente))


# ---------------------------------------------------------------- texturas

def aranazos_finos(rng):
    """Arañazos finos en todas direcciones, de largos y fuerzas distintos (uso diario)."""
    lienzo = np.zeros((N, N))
    ancho = np.zeros((N, N))
    for i in range(2600):
        largo = potencia(rng, 1, 8, 420, 1.8)[0]
        ys, xs, t = trazo(rng, rng.random() * N, rng.random() * N, rng.random() * math.tau, largo,
                          curva=rng.normal(0, 0.25), temblor=0.04)
        fuerza = rng.uniform(0.15, 1.0) ** 1.6
        perfil = np.sin(np.pi * t) ** 0.6 * fuerza * (0.75 + 0.25 * rng.random(len(t)))
        trazar(ancho if (i % 9 == 0 and largo > 60) else lienzo, ys, xs, perfil)
    ancho = desenfocar(ancho, 1.1)
    ancho /= max(ancho.max(), 1e-6)
    v = np.maximum(lienzo, ancho * 0.9)
    return np.clip(v, 0, 1)


def aranazos_direccionales(rng):
    """Roces en una dirección (±15°): manipulación, rozaduras de uso, metal cepillado gastado."""
    lienzo = np.zeros((N, N))
    base = rng.random() * math.pi
    for _ in range(3200):
        largo = potencia(rng, 1, 20, 700, 1.6)[0]
        ys, xs, t = trazo(rng, rng.random() * N, rng.random() * N, base + rng.normal(0, 0.13), largo,
                          curva=rng.normal(0, 0.08), temblor=0.015)
        fuerza = rng.uniform(0.1, 1.0) ** 2.0
        trazar(lienzo, ys, xs, np.sin(np.pi * t) ** 0.8 * fuerza)
    lienzo = np.maximum(lienzo, desenfocar(lienzo, 0.7) * 1.4)
    # zonas de más y menos uso
    zonas = suave(-1.2, 1.0, ruido(rng, 400, 60, 1.0))
    return np.clip(lienzo * (0.35 + 0.65 * zonas), 0, 1)


def salpicaduras(rng):
    """Gotas y salpicaduras: gotas grandes con gotitas satélite y bordes irregulares."""
    centros, radios = [], []
    for _ in range(70):
        cy, cx = rng.random() * N, rng.random() * N
        r = potencia(rng, 1, 5, 30, 2.0)[0]
        centros.append((cy, cx))
        radios.append(r)
        for _ in range(int(rng.integers(4, 26))):
            ang = rng.random() * math.tau
            dist = r * (1.0 + rng.exponential(1.4))
            centros.append((cy + math.sin(ang) * dist, cx + math.cos(ang) * dist))
            radios.append(max(0.6, r * rng.uniform(0.04, 0.22)))
    for _ in range(900):   # niebla de gotitas finas
        centros.append((rng.random() * N, rng.random() * N))
        radios.append(potencia(rng, 1, 0.6, 4, 2.4)[0])
    campo = manchas_redondas(rng, centros, radios)
    campo = deformar(campo, rng, 3.0, 40)
    v = suave(0.05, 0.22, campo)
    # dentro de la gota, algo de grosor (más pigmento en el centro y en el borde)
    return np.clip(v, 0, 1)


def manchas(rng):
    """Manchas de agua y suciedad: zonas con un cerco más marcado en el borde."""
    v = np.zeros((N, N))
    for tam, umbral, fuerza in ((520, 0.55, 1.0), (260, 0.75, 0.8), (140, 1.0, 0.6)):
        r = ruido(rng, tam, 4, 1.4)
        r = deformar(r, rng, 6.0, 60)
        relleno = suave(umbral, umbral + 0.4, r)
        cerco = np.exp(-((r - umbral) / 0.045) ** 2)
        v = np.maximum(v, (0.3 * relleno + 0.7 * cerco) * fuerza)
    grano = 0.85 + 0.15 * a01(ruido(rng, 16, 1, 0.8))
    return np.clip(v * grano, 0, 1)


def saltados(rng):
    """Saltados de pintura: piezas pequeñas de borde quebrado, agrupadas por zonas."""
    forma = ruido(rng, 90, 3.0, 0.95)
    forma = deformar(forma, rng, 3.0, 20)
    grupos = ruido(rng, 360, 40, 1.0)
    campo = forma + 0.9 * grupos
    v = suave(1.75, 1.85, campo)
    sueltos = suave(2.6, 2.7, ruido(rng, 30, 2.5, 0.6))
    return np.clip(np.maximum(v, sueltos), 0, 1)


def polvo(rng):
    """Motas de polvo y fibras sueltas sobre un velo suave."""
    k = 5000
    radios = potencia(rng, k, 0.5, 5.0, 2.6)
    centros = rng.random((k, 2)) * N
    motas = manchas_redondas(rng, centros, radios)
    motas = suave(0.0, 0.6, motas) * rng.uniform(0.3, 1.0)
    fibras = np.zeros((N, N))
    for _ in range(160):
        ys, xs, t = trazo(rng, rng.random() * N, rng.random() * N, rng.random() * math.tau,
                          rng.uniform(10, 70), curva=rng.normal(0, 2.0), temblor=0.2)
        trazar(fibras, ys, xs, np.full(len(t), rng.uniform(0.4, 0.9)))
    velo = suave(-0.5, 2.0, ruido(rng, 300, 8, 1.2)) * 0.18
    return np.clip(np.maximum(np.maximum(motas, fibras), velo), 0, 1)


def chorretones(rng):
    """Chorretones verticales (lluvia, óxido que escurre, suciedad que baja)."""
    vetas = ruido(rng, 500, 1.5, 1.1, estirar=(14.0, 1.0))
    vetas = suave(0.2, 2.2, vetas) * 0.7
    gotas = np.zeros((N, N))
    for _ in range(140):
        x = rng.random() * N
        y = rng.random() * N
        largo = potencia(rng, 1, 30, 600, 1.5)[0]
        ys, xs, t = trazo(rng, y, x, math.pi / 2 + rng.normal(0, 0.02), largo, temblor=0.05)
        fuerza = rng.uniform(0.4, 1.0)
        trazar(gotas, ys, xs, fuerza * (1.0 - t) ** 0.7)
    gotas = np.maximum(gotas, desenfocar(gotas, 1.3) * 2.0)
    return np.clip(np.maximum(vetas, gotas), 0, 1)


def desconchado(rng):
    """Pintura desconchada: placas grandes levantadas, con borde quebrado y grietas."""
    r = ruido(rng, 480, 4.0, 1.9) + 0.2 * ruido(rng, 24, 2.5, 0.5)
    r = deformar(r, rng, 5.0, 40)
    placas = suave(0.8, 0.86, r)
    grietas = np.exp(-(ruido(rng, 70, 2.0, 1.0) / 0.06) ** 2) * suave(0.2, 0.7, r)
    islas = suave(2.3, 2.4, ruido(rng, 40, 3.0, 0.7))
    return np.clip(np.maximum(np.maximum(placas, grietas * 0.8), islas), 0, 1)


def grano(rng):
    """Grano fino de superficie: para romper la rugosidad o dar poro a la altura."""
    v = ruido(rng, 140, 1.0, 0.75) + 0.5 * ruido(rng, 12, 1.0, 0.5)
    return np.clip(0.5 + v / 6.0, 0, 1)


def poros(rng):
    """Picado (óxido, fundición, piedra): hoyitos agrupados de tamaños distintos."""
    k = 14000
    radios = potencia(rng, k, 0.6, 6.0, 2.4)
    centros = rng.random((k, 2)) * N
    hoyos = manchas_redondas(rng, centros, radios)
    hoyos = suave(0.0, 0.5, hoyos)
    zonas = suave(-0.8, 1.2, ruido(rng, 300, 30, 1.0))
    return np.clip(hoyos * (0.2 + 0.8 * zonas), 0, 1)


def veta_madera(rng):
    """Veta de madera a lo largo (eje vertical de la textura): anillos deformados por ruido
    largo, más fibras finas. 0,5 de media: sirve de variación (color y altura)."""
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float64)
    deforma = ruido(rng, 900, 60, 1.6, estirar=(8.0, 1.0)) * 1.2 + ruido(rng, 200, 10, 1.2, estirar=(6.0, 1.0)) * 0.08
    anillos = 12   # número entero de anillos en el ancho: se repite sin costura
    fase = xx / N * anillos + deforma
    t = fase - np.floor(fase)
    # madera temprana clara y ancha, tardía oscura y estrecha
    anillo = suave(0.55, 0.8, t) * (1.0 - suave(0.88, 1.0, t))
    fibras = ruido(rng, 400, 1.0, 0.7, estirar=(40.0, 1.0))
    tono = ruido(rng, 800, 100, 1.5) * 0.04          # zonas algo más claras y oscuras
    v = 0.62 - 0.32 * anillo + 0.035 * fibras + tono
    return np.clip(v, 0, 1)


def piel(rng):
    """Piel y cuero: celdas irregulares (granulado) separadas por surcos, con arrugas."""
    celdas = 64
    lado = N / float(celdas)
    # un punto por celda, en coordenadas absolutas
    py = (np.arange(celdas)[:, None] + rng.random((celdas, celdas))) * lado
    px = (np.arange(celdas)[None, :] + rng.random((celdas, celdas))) * lado
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float64)
    ci = (yy // lado).astype(int)
    cj = (xx // lado).astype(int)
    d1 = np.full((N, N), 1e9)
    d2 = np.full((N, N), 1e9)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            ni, nj = ci + di, cj + dj
            i, j = ni % celdas, nj % celdas
            oy = py[i, j] + np.where(ni < 0, -N, np.where(ni >= celdas, N, 0))
            ox = px[i, j] + np.where(nj < 0, -N, np.where(nj >= celdas, N, 0))
            d = np.hypot(yy - oy, xx - ox)
            menor = d < d1
            d2 = np.where(menor, d1, np.minimum(d2, d))
            d1 = np.where(menor, d, d1)
    surco = 1.0 - suave(0.0, 0.3 * lado, d2 - d1)
    abombado = 1.0 - suave(0.0, 0.7 * lado, d1)          # cada celda algo abombada
    arrugas = np.exp(-(ruido(rng, 300, 3, 1.1) / 0.08) ** 2)
    v = 0.5 + 0.12 * abombado - 0.16 * surco - 0.12 * arrugas + 0.03 * ruido(rng, 8, 1, 0.5)
    return np.clip(v, 0, 1)


# id, nombre visible, cm recomendados para el tamaño de la textura, función, semilla
CATALOGO = (
    ("aranazos_finos", "Arañazos finos", 30.0, aranazos_finos, 11),
    ("aranazos_direccionales", "Roces en una dirección", 40.0, aranazos_direccionales, 12),
    ("salpicaduras", "Salpicaduras", 60.0, salpicaduras, 13),
    ("manchas", "Manchas de agua", 90.0, manchas, 14),
    ("saltados", "Saltados", 40.0, saltados, 15),
    ("polvo", "Polvo y motas", 30.0, polvo, 16),
    ("chorretones", "Chorretones", 80.0, chorretones, 17),
    ("desconchado", "Desconchado", 90.0, desconchado, 18),
    ("grano", "Grano fino", 15.0, grano, 19),
    ("poros", "Picado", 25.0, poros, 20),
    ("veta_madera", "Veta de madera", 40.0, veta_madera, 21),
    ("piel", "Poro de cuero", 12.0, piel, 22),
)
# Texturas con dirección (chorretones que bajan, roces en una dirección, veta): el triplanar
# no debe girarlas por celdas (los chorretones salían en diagonal en el bronce, 19-dic).
CON_DIRECCION = ("aranazos_direccionales", "chorretones", "veta_madera")


def costura(img):
    """Salto entre bordes opuestos frente al salto entre filas vecinas (≈1 si no se nota)."""
    borde = np.abs(img[0] - img[-1]).mean() + np.abs(img[:, 0] - img[:, -1]).mean()
    dentro = np.abs(img[1] - img[0]).mean() + np.abs(img[:, 1] - img[:, 0]).mean()
    return borde / max(dentro, 1e-9)


def generar(destino=DESTINO, solo=None):
    from PIL import Image
    os.makedirs(destino, exist_ok=True)
    datos = []
    imagenes = []
    for clave, nombre, cm, funcion, semilla in CATALOGO:
        if solo and clave not in solo:
            continue
        img = funcion(np.random.default_rng(semilla))
        ocho = np.round(np.clip(img, 0, 1) * 255).astype(np.uint8)
        Image.fromarray(ocho, "L").save(os.path.join(destino, clave + ".png"), optimize=True)
        valores = np.sort(ocho.ravel().astype(np.float64) / 255.0)
        p = [round(float(np.percentile(valores, k)), 5) for k in range(101)]
        c = costura(ocho.astype(np.float64))
        datos.append({"id": clave, "nombre": nombre, "cm": cm, "p": p, "girar": clave not in CON_DIRECCION})
        imagenes.append((nombre, ocho))
        print("{:24s} media {:.3f}  p50 {:.3f}  p90 {:.3f}  costura {:.2f}".format(
            clave, valores.mean(), p[50], p[90], c))
    if not solo:
        with open(os.path.join(destino, "grunge.json"), "w", encoding="utf-8") as f:
            json.dump({"formato": 1, "licencia": "CC0 (generado con herramientas/generar_grunge.py)",
                       "texturas": datos}, f, ensure_ascii=False, indent=1)
            f.write("\n")
    return imagenes


def hoja(imagenes, ruta, lado=320):
    """Hoja de contacto: cada textura repetida 2×2 (para ver costuras) a ``lado`` px."""
    from PIL import Image, ImageDraw
    cols = 5
    filas = int(math.ceil(len(imagenes) / float(cols)))
    lienzo = Image.new("L", (cols * (lado + 10) + 10, filas * (lado + 34) + 10), 40)
    dibujo = ImageDraw.Draw(lienzo)
    for i, (nombre, ocho) in enumerate(imagenes):
        mosaico = Image.fromarray(np.tile(ocho, (2, 2)), "L").resize((lado, lado), Image.LANCZOS)
        x = 10 + (i % cols) * (lado + 10)
        y = 10 + (i // cols) * (lado + 34)
        lienzo.paste(mosaico, (x, y))
        dibujo.text((x, y + lado + 6), nombre, fill=230)
    lienzo.save(ruta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hoja", help="ruta de una hoja de contacto PNG")
    parser.add_argument("--solo", nargs="*", help="solo estas texturas (no reescribe grunge.json)")
    parser.add_argument("--destino", default=DESTINO)
    args = parser.parse_args()
    hechas = generar(args.destino, args.solo)
    if args.hoja:
        hoja(hechas, args.hoja)
    sys.exit(0)
