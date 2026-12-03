import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlparse

from flask import g, jsonify, make_response, redirect, render_template, request, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer

import db

COOKIE = "ev_sessao"
DIAS_SESSAO = 365
REVALIDAR_APOS = 24 * 60 * 60
TIMEOUT = 10
_segredo_local = None
LIVRES = {"login", "sair", "static"}


class ErroLogin(Exception):
    pass


def _segredo():
    """SESSION_SECRET do .env; se não houver, gera um e guarda em instance/ (fora do Git)."""
    s = (os.environ.get("SESSION_SECRET") or "").strip()
    if s:
        return s
    global _segredo_local
    if _segredo_local is None:
        arq = Path(__file__).resolve().parent / "instance" / "session_secret"
        try:
            _segredo_local = arq.read_text().strip()
        except OSError:
            _segredo_local = ""
        if not _segredo_local:
            _segredo_local = secrets.token_hex(32)
            try:
                arq.parent.mkdir(exist_ok=True)
                arq.write_text(_segredo_local)
            except OSError:
                pass
    return _segredo_local


def _serializer():
    return URLSafeTimedSerializer(_segredo(), salt="glassflow-sessao")


def _https():
    return request.is_secure or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() == "https"


def _ler_cookie():
    bruto = request.cookies.get(COOKIE)
    if not bruto:
        return None
    try:
        d = _serializer().loads(bruto, max_age=DIAS_SESSAO * 86400)
    except BadSignature:
        return None
    return d if isinstance(d, dict) and d.get("u") else None


def _gravar(resp, d):
    resp.set_cookie(COOKIE, _serializer().dumps(d),
                    max_age=DIAS_SESSAO * 86400 if d.get("p") else None,
                    httponly=True, secure=_https(), samesite="Lax", path="/")


def _ip():
    return request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr or "?"


def _conferir(codigo):
    r = db.rpc("verificar_codigo_acesso", {"p_codigo": codigo, "p_ip": _ip()}) or {}
    status = r.get("status")
    if status == "ok" and r.get("id"):
        return r["id"], r.get("nome") or ""
    if status == "bloqueado":
        raise ErroLogin("Muitas tentativas erradas. Aguarde 15 minutos e tente de novo.")
    raise ErroLogin("Código incorreto.")


def _revalidar(d):
    try:
        linha = db.select("codigos_acesso", {"select": "nome,ativo", "id": f"eq.{d['u']}"})
    except RuntimeError:
        return d
    if not linha or not linha[0].get("ativo", True):
        return None
    return {**d, "n": linha[0].get("nome") or d.get("n", ""), "v": int(time.time())}


def _destino_seguro(destino):
    if destino and destino.startswith("/") and not destino.startswith(("//", "/login")) and "\\" not in destino:
        p = urlparse(destino)
        if not p.scheme and not p.netloc:
            return destino
    return url_for("dashboard")


def registrar(app):
    @app.before_request
    def proteger():
        g.usuario = None
        if not app.config.get("LOGIN_OBRIGATORIO", True) or request.endpoint in LIVRES:
            return None
        d = _ler_cookie()
        if d and int(time.time()) - int(d.get("v", 0)) > REVALIDAR_APOS:
            d = _revalidar(d)
            if d:
                g.renovar = d
        if d:
            g.usuario = {"id": d["u"], "nome": d.get("n", "")}
            return None
        if request.path.startswith("/api/"):
            return jsonify({"erro": "Sua sessão acabou. Atualize a página e entre de novo."}), 401
        if request.method == "GET":
            destino = request.full_path.rstrip("?")
            return redirect(url_for("login", next=destino) if destino != "/" else url_for("login"))
        return redirect(url_for("login"))

    @app.after_request
    def renovar(resp):
        d = g.get("renovar")
        if d:
            _gravar(resp, d)
        return resp

    @app.route("/login", methods=["GET", "POST"])
    def login():
        destino = _destino_seguro(request.values.get("next"))
        if request.method == "GET":
            if _ler_cookie():
                return redirect(destino)
            return render_template("login.html", erro=None, manter=True, destino=request.args.get("next", ""))
        codigo = "".join(c for c in (request.form.get("codigo") or "") if c.isdigit())
        manter = request.form.get("manter") == "1"
        erro = None
        if len(codigo) < 6:
            erro = "Digite o código de acesso completo."
        else:
            try:
                uid, nome = _conferir(codigo)
            except ErroLogin as e:
                erro = str(e)
            except RuntimeError as e:
                erro = str(e)
            else:
                resp = make_response(redirect(destino))
                _gravar(resp, {"u": uid, "n": nome, "p": 1 if manter else 0, "v": int(time.time())})
                return resp
        return render_template("login.html", erro=erro, manter=manter, destino=request.form.get("next", ""))

    @app.route("/sair", methods=["POST"])
    def sair():
        resp = make_response(redirect(url_for("login")))
        resp.delete_cookie(COOKIE, path="/")
        return resp
