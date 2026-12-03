"""Roda o GlassFlow sem Docker e sem instalar PostgreSQL, usando o pgserver (PostgreSQL embutido).

    pip install -r requirements-dev.txt
    python run_local.py

Os dados ficam em ~/.glassflow/dados (fora do projeto). Para recomeçar do zero, apague essa pasta.
Atenção: use Ctrl+C só uma vez e espere o terminal voltar; interromper de novo deixa o banco em recuperação.
Se você já tem um PostgreSQL, ignore este arquivo: defina o DATABASE_URL no .env e rode `python app.py`.
"""
import os
import sys
from pathlib import Path

PASTA = Path.home() / ".glassflow" / "dados"


def main():
    try:
        import pgserver
    except ImportError:
        sys.exit("O pgserver não está instalado. Rode: pip install -r requirements-dev.txt\n"
                 "Ou use um PostgreSQL seu e defina o DATABASE_URL no .env (veja o README).")

    servidor = pgserver.get_server(str(PASTA))
    os.environ["DATABASE_URL"] = servidor.get_uri()

    import init_db
    codigo = init_db.inicializar()
    if codigo:
        init_db.mostrar_codigo(codigo)

    from app import app
    app.run(debug=False)


if __name__ == "__main__":
    main()
