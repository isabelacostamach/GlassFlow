import io
import contextvars
import json
import os
from decimal import Decimal

from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

import empresa

BASE = os.path.dirname(os.path.abspath(__file__))
W, H = 595.5, 842.25
AZUL = (0.0902, 0.0, 0.6784)
AZUL_VIVO = (0.0627, 0.1882, 0.8471)
AMARELO = (0.9686, 0.7765, 0.0745)
CINZA = (0.949, 0.949, 0.949)
GRADE = (0.65, 0.65, 0.65)
TEXTO = (0.098, 0.098, 0.098)
BRANCO = (1, 1, 1)
REG, NEG = "Mont", "Mont-B"
MAX_ITENS = 10

_pronto = False
_formas = None
_emp = contextvars.ContextVar("emp")


def _E():
    return _emp.get()


def _larg(s, ref, alvo, fonte=None, tam=15.1):
    fonte = fonte or NEG
    cs = (alvo - pdfmetrics.stringWidth(ref, fonte, tam)) / (len(ref) - 1)
    return min(pdfmetrics.stringWidth(s, fonte, tam) + cs * (len(s) - 1), 400)


def _preparar():
    global _pronto, _formas
    if _pronto:
        return
    pdfmetrics.registerFont(TTFont(REG, os.path.join(BASE, "fonts", "Montserrat-Regular.ttf")))
    pdfmetrics.registerFont(TTFont(NEG, os.path.join(BASE, "fonts", "Montserrat-Bold.ttf")))
    with open(os.path.join(BASE, "assets", "formas.json")) as f:
        _formas = json.load(f)
    _pronto = True


def Y(y):
    return H - y


def brl(v):
    n = Decimal(str(v))
    return "R$ " + f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def texto(c, s, x, y_centro, fonte, tam, cor, alinh="l", largura=None):
    nat = pdfmetrics.stringWidth(s, fonte, tam)
    cs = (largura - nat) / (len(s) - 1) if largura and len(s) > 1 else 0
    w = nat + cs * (len(s) - 1)
    if alinh == "c":
        x -= w / 2
    elif alinh == "r":
        x -= w
    base = Y(y_centro + (0.35 if s.isupper() else 0.30) * tam)
    t = c.beginText(x, base)
    t.setFont(fonte, tam)
    t.setFillColorRGB(*cor)
    t.setCharSpace(cs)
    t.textOut(s)
    c.drawText(t)
    return w


def titulo(c, s, x, base_top, tam, largura):
    nat = pdfmetrics.stringWidth(s, NEG, tam)
    t = c.beginText(x, Y(base_top))
    t.setFont(NEG, tam)
    t.setFillColorRGB(*BRANCO)
    t.setCharSpace((largura - nat) / (len(s) - 1))
    t.textOut(s)
    c.drawText(t)


def ajustar(s, fonte, tam, max_w, minimo=6.0):
    while tam > minimo and pdfmetrics.stringWidth(s, fonte, tam) > max_w:
        tam -= 0.25
    return tam


def _palavras(texto_md):
    out = []
    for i, trecho in enumerate(texto_md.split("**")):
        for p in trecho.split():
            out.append((p, i % 2 == 1))
    return out


def _quebrar(texto_md, tam, largura):
    linhas, atual, w = [], [], 0.0
    esp = pdfmetrics.stringWidth(" ", REG, tam)
    for p, neg in _palavras(texto_md):
        pw = pdfmetrics.stringWidth(p, NEG if neg else REG, tam)
        if atual and w + esp + pw > largura:
            linhas.append(atual)
            atual, w = [], 0.0
        w += (esp if atual else 0) + pw
        atual.append((p, neg))
    if atual:
        linhas.append(atual)
    return linhas


def _linha_mista(c, linha, x, y_centro, tam, cor):
    esp = pdfmetrics.stringWidth(" ", REG, tam)
    for k, (p, neg) in enumerate(linha):
        f = NEG if neg else REG
        t = c.beginText(x, Y(y_centro + 0.30 * tam))
        t.setFont(f, tam)
        t.setFillColorRGB(*cor)
        t.textOut(p)
        c.drawText(t)
        x += pdfmetrics.stringWidth(p, f, tam) + esp


def _forma(c, forma, dx=0.0, dy=0.0):
    p = c.beginPath()
    inicio = True
    for it in forma["path"]:
        if it[0] == "l":
            if inicio:
                p.moveTo(it[1] + dx, Y(it[2] + dy))
                inicio = False
            p.lineTo(it[3] + dx, Y(it[4] + dy))
        else:
            _, x1, y1, x2, y2, x3, y3, x4, y4 = it
            if inicio:
                p.moveTo(x1 + dx, Y(y1 + dy))
                inicio = False
            p.curveTo(x2 + dx, Y(y2 + dy), x3 + dx, Y(y3 + dy), x4 + dx, Y(y4 + dy))
    p.close()
    c.setFillColorRGB(*forma["fill"][:3])
    c.drawPath(p, fill=1, stroke=0)


def _faixas(c, logo_x):
    for f in _formas[:4]:
        _forma(c, f)
    c.drawImage(ImageReader(os.path.join(BASE, "assets", "logo_pdf.png")),
                logo_x, Y(210.5), 210.8, 210.9, mask="auto")


def _retangulo(c, x, y, w, h, cor, raio=0):
    c.setFillColorRGB(*cor)
    if raio:
        c.roundRect(x, Y(y + h), w, h, raio, stroke=0, fill=1)
    else:
        c.rect(x, Y(y + h), w, h, stroke=0, fill=1)


def _rodape(c, tel_x, tel_y, dx, dy):
    texto(c, _E()["nome"], 18.9, 806.0, NEG, 15.1, BRANCO, largura=_larg(_E()["nome"], "VIDRAÇARIA HORIZONTE", 220.6))
    cnpj = f"CNPJ Nº {_E()['cnpj']}"
    texto(c, cnpj, 18.9, 822.1, NEG, 15.1, BRANCO, largura=_larg(cnpj, "CNPJ Nº 12.345.678/0001-90", 255.3))
    _forma(c, _formas[4], dx, dy)
    _forma(c, _formas[5], dx, dy)
    texto(c, _E()["telefone"], tel_x + 5, tel_y, NEG, 14, BRANCO, largura=_larg(_E()["telefone"], "(11) 91234-5678", 124.5, NEG, 14))


def _pagina_1(c, cliente, itens, total, data_txt):
    _retangulo(c, 0, 0, W, 288, AZUL)
    _retangulo(c, 0, 777, W, H - 777, AZUL)
    _faixas(c, 371.4)

    _retangulo(c, 13, 233, 568, 469, CINZA, raio=20)

    c.setStrokeColorRGB(0.91, 0.91, 0.91)
    c.setLineWidth(1.5)
    c.roundRect(33, Y(86), 246, 34, 17, stroke=1, fill=0)
    nome = cliente
    tam = ajustar(nome, REG, 16.5, 150)
    w1 = texto(c, "Cliente:", 54.9, 67.5, NEG, 16.5, BRANCO)
    texto(c, nome, 54.9 + w1 + 4, 67.5, REG, tam, BRANCO)

    titulo(c, "Confira o seu", 33.2, 140.3, 37.5, 236.5)
    titulo(c, "Orçamento!", 33.2, 192.0, 37.5, 211.3)

    texto(c, "SEGUE O SEU ORÇAMENTO:", 33.2, 287.5, NEG, 16, AZUL_VIVO, largura=254.8)
    texto(c, f"DATA: {data_txt}", 556.9, 287.5, NEG, 16, AZUL_VIVO, alinh="r", largura=165.9)

    x0, x1, x2, x3 = 26, 315.5, 400.5, 573
    topo, alt_cab, alt_corpo = 325, 41, 194
    n = len(itens)
    nlin = max(4, n)
    alt_l = alt_corpo / nlin
    for (a, b) in ((x0, x1), (x1, x2), (x2, x3)):
        _retangulo(c, a, topo, b - a, alt_cab, AZUL)
    _retangulo(c, x0, topo + alt_cab, x3 - x0, alt_corpo, CINZA)
    texto(c, "SERVIÇO", (x0 + x1) / 2, topo + alt_cab / 2, NEG, 16, BRANCO, "c", largura=81.6)
    texto(c, "QNTD", (x1 + x2) / 2, topo + alt_cab / 2, NEG, 16, BRANCO, "c", largura=52.2)
    texto(c, "VALOR", (x2 + x3) / 2, topo + alt_cab / 2, NEG, 16, BRANCO, "c", largura=63.8)

    tam_base = 12 if n <= 4 else 10.5 if n <= 6 else 9 if n <= 8 else 8
    larg_desc = x1 - x0 - 20
    for k, it in enumerate(itens):
        y_ini = topo + alt_cab + k * alt_l
        tam = tam_base
        while True:
            linhas = simpleSplit(it["servico"], REG, tam, larg_desc)
            if (len(linhas) * tam * 1.25 <= alt_l - 6) or tam <= 6.5:
                break
            tam -= 0.5
        altura_txt = len(linhas) * tam * 1.25
        yc = y_ini + (alt_l - altura_txt) / 2 + tam * 0.625
        for j, ln in enumerate(linhas):
            texto(c, ln, x0 + 10, yc + j * tam * 1.25, REG, tam, TEXTO)
        ym = y_ini + alt_l / 2
        texto(c, str(it["qtd"]), (x1 + x2) / 2, ym, REG, tam_base, TEXTO, "c")
        texto(c, brl(it["valor"]), (x2 + x3) / 2, ym, NEG, ajustar(brl(it["valor"]), NEG, tam_base, 160), TEXTO, "c")

    c.setStrokeColorRGB(*GRADE)
    c.setLineWidth(0.75)
    c.rect(x0, Y(topo + alt_cab + alt_corpo), x3 - x0, alt_cab + alt_corpo, stroke=1, fill=0)
    for xv in (x1, x2):
        c.line(xv, Y(topo), xv, Y(topo + alt_cab + alt_corpo))
    for k in range(1, nlin):
        yl = topo + alt_cab + k * alt_l
        c.line(x0, Y(yl), x3, Y(yl))
    c.line(x0, Y(topo + alt_cab), x3, Y(topo + alt_cab))

    _retangulo(c, 63, 582, 479, 52, AMARELO, raio=26)
    texto(c, "Total:", 73.9, 609.3, NEG, 16.5, (0, 0, 0))
    texto(c, brl(total), 509.2, 609.3, NEG, 17, (0, 0, 0), "r")

    msg = f"Validade do orçamento: {_E()['validade_dias']} dias a partir da data de emissão."
    texto(c, msg, W / 2, 660.5, REG, ajustar(msg, REG, 12, 380), TEXTO, "c")
    texto(c, "Confira os detalhes na próxima página →", W / 2, 736, REG, 11, TEXTO, "c")
    _rodape(c, 444.7, 816.4, 0, 0)


def _pagina_2(c):
    _retangulo(c, 0, 0, W, H, AZUL)
    _faixas(c, 378.1)
    _retangulo(c, 20, 134, 557, 650, CINZA, raio=20)
    titulo(c, "Confira as condições", 20.3, 119.0, 37.5, 360.3)

    tam, pitch = 14.5, 17.3
    larg = 498
    blocos = [(tit, [_quebrar(b, tam, larg) for b in bullets]) for tit, bullets in _E()["condicoes"]]
    n_linhas = sum(len(b) for _, bl in blocos for b in bl)
    n_bullets = sum(len(bl) for _, bl in blocos)
    n_tit = len(blocos)
    espaco = 775 - 150
    fixo = n_linhas * pitch
    folga = max(espaco - fixo, 0)
    unidade = folga / (n_tit * 2.9 + n_bullets * 1.0 + 0.001)
    gap_tit_bullet, gap_bullet, gap_fim = unidade * 1.5, unidade * 1.0, unidade * 1.4
    gap_tit_bullet = min(gap_tit_bullet, 16.5)
    gap_bullet = min(gap_bullet, 17.2)
    gap_fim = min(gap_fim, 20.5)

    y = 160.2
    for tit, bullets in blocos:
        texto(c, tit, 35.7, y, NEG, 16, AZUL_VIVO, largura=None)
        y += 16 + gap_tit_bullet
        for linhas in bullets:
            c.setFillColorRGB(*TEXTO)
            c.circle(44.5, Y(y), 2.6, stroke=0, fill=1)
            for ln in linhas:
                _linha_mista(c, ln, 56.5, y, tam, TEXTO)
                y += pitch
            y += gap_bullet
        y += gap_fim - gap_bullet
    _rodape(c, 439.5, 818.0, 0.6, 1.7)


def itens_para_pdf(itens_calc, total):
    saida = []
    for it in itens_calc:
        if it.get("erro"):
            continue
        if it.get("titulo"):
            nome = (it.get("nome_exibido") or "").strip() or it["titulo"]
            desc = f"{nome} — {it['medidas']}"
            if it.get("extras"):
                desc += f" ({', '.join(it['extras'])})"
        else:
            desc = (it.get("nome_exibido") or "").strip() or it.get("descricao", "Item")
        saida.append({"servico": desc, "qtd": it.get("qtd", 1), "valor": it.get("valor_cliente") or it["valor"]})
    if saida and not all(it.get("valor_cliente") for it in itens_calc if not it.get("erro")):
        soma = sum(Decimal(str(s["valor"])) for s in saida)
        if soma > 0:
            novos = [(Decimal(str(s["valor"])) / soma * Decimal(str(total))).quantize(Decimal("0.01")) for s in saida]
            novos[-1] += Decimal(str(total)) - sum(novos)
            for s, v in zip(saida, novos):
                s["valor"] = str(v)
    return saida


def cabe_condicoes(secoes):
    _preparar()
    linhas = sum(len(_quebrar(b, 14.5, 498)) for _, bl in secoes for b in bl)
    return linhas * 17.3 + len(secoes) * 24 + sum(len(bl) for _, bl in secoes) * 6 <= 625


def gerar_pdf(cliente, itens, total, data_txt, emp=None):
    _preparar()
    _emp.set(emp or {"nome": empresa.NOME, "cnpj": empresa.CNPJ, "telefone": empresa.TELEFONE,
                     "validade_dias": empresa.VALIDADE_DIAS, "condicoes": empresa.CONDICOES})
    if not itens:
        raise ValueError("Adicione ao menos um item válido.")
    if len(itens) > MAX_ITENS:
        raise ValueError(f"O PDF comporta até {MAX_ITENS} itens. Divida em dois orçamentos.")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"Orçamento - {cliente}")
    c.setAuthor(_E()["nome"])
    _pagina_1(c, cliente.strip() or "—", itens, total, data_txt)
    c.showPage()
    _pagina_2(c)
    c.showPage()
    c.save()
    return buf.getvalue()
