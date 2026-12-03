<p align="center">
  <img src="docs/img/banner.svg" alt="GlassFlow" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-0084FF?style=flat-square&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Flask-3.0-002481?style=flat-square&logo=flask&logoColor=white" alt="Flask">
  <img src="https://img.shields.io/badge/PostgreSQL-16-0084FF?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/testes-160%20%2B%205%20e2e-00BFB3?style=flat-square" alt="Testes">
</p>

<p align="center">
  Orçamento com PDF, pedidos, financeiro, agenda e relatórios, pensado para o celular.<br>
  <sub>Projeto de portfólio. A empresa, o CNPJ, o telefone e os preços de exemplo são fictícios.</sub>
</p>

<p align="center">
  <img src="docs/img/login.png" width="230" alt="Login por código de acesso">
  &nbsp;
  <img src="docs/img/dashboard.png" width="230" alt="Dashboard">
  &nbsp;
  <img src="docs/img/orcamento.png" width="230" alt="Calculadora de orçamentos">
</p>

## O que ele faz

| Área | O que entrega |
| --- | --- |
| **Orçamentos** | Calculadora por m² com acréscimos e mínimos configuráveis na tela, e [PDF de 2 páginas](docs/exemplo-orcamento.pdf) gerado no servidor |
| **Pedidos** | Parcelas, recebimentos, estornos, renegociação e histórico de cada alteração |
| **Financeiro** | Contas a receber, despesas recorrentes e fluxo de caixa com saldo acumulado |
| **Relatórios** | Resultado mês a mês, maiores devedores e alertas automáticos (atrasos, serviço entregue sem pagamento, previsão de caixa) |
| **Agenda** | Medições, instalações e manutenções ligadas aos pedidos |

## O que tem por baixo

O banco é a parte mais cuidadosa do projeto: as regras que não podem falhar ficam no PostgreSQL, não só no Python.

- **Dinheiro nunca é apagado.** Gatilhos bloqueiam o `DELETE` em pedidos, parcelas, recebimentos e despesas. Correção vira estorno ou cancelamento, com histórico.
- **Fechamento de pedido em uma única transação**, com função SQL: o pedido, as parcelas e o sinal entram juntos ou não entram.
- **Relatórios em views e funções SQL**, e valores em `numeric` com `Decimal` no Python, sem ponto flutuante.
- **Login por código de acesso**, com hash com salt, bloqueio por tentativas, cookie assinado e rotas protegidas por padrão.
- **Regras de preço, parcelas e alertas em módulos puros**, testáveis sem banco.

## Rodar

Precisa de Python 3.12 e de um [PostgreSQL](https://www.postgresql.org/download/) instalado.

```bash
pip install -r requirements.txt
cp .env.example .env        # no Windows: copy .env.example .env
```

No `.env`, coloque o seu usuário e senha do PostgreSQL:

```
DATABASE_URL=postgresql://postgres:SUA_SENHA@localhost:5432/glassflow
```

```bash
python app.py
```

Na primeira vez o app cria o banco, as tabelas e mostra um **código de acesso de 8 dígitos** (aparece uma única vez). Abra `http://localhost:5000` e entre com ele. Para ver o dashboard com dados de exemplo: `/dashboard?demo=1`.

<details>
<summary><b>Sem instalar PostgreSQL</b></summary>
<br>

- **Docker:** `docker compose up -d` sobe um PostgreSQL; no `.env`, use `DATABASE_URL=postgresql://glassflow:glassflow@localhost:5432/glassflow`.
- **Embutido (experimental):** `pip install -r requirements-dev.txt` e `python run_local.py`. Funcionou em Linux; no Windows pode demorar a iniciar e estourar o tempo limite.

</details>

<details>
<summary><b>Variáveis de ambiente e comandos do banco</b></summary>
<br>

| Variável | Para que serve |
| --- | --- |
| `DATABASE_URL` | Conexão com o PostgreSQL |
| `SESSION_SECRET` | Texto aleatório para assinar a sessão (se vazio, é gerado em `instance/`) |
| `GOOGLE_CALENDAR_ID` | Opcional: agenda do Google exibida na tela de Agenda |

```bash
python init_db.py                 # cria o banco, se ainda não existir
python init_db.py --novo-codigo   # gera outro código de acesso
python init_db.py --resetar       # apaga tudo e recria
```

Os scripts de `sql/` (`00` a `09`) rodam em ordem na primeira execução.

</details>

<details>
<summary><b>Testes</b></summary>
<br>

```bash
pip install -r requirements-dev.txt
python -m pytest
python tests/e2e_pedidos.py      # e2e_financeiro, e2e_config, e2e_relatorios, e2e_agenda
```

Os testes de banco usam um PostgreSQL temporário (`pgserver`).

</details>

<details>
<summary><b>Estrutura do projeto</b></summary>
<br>

```
app.py, auth.py          aplicação Flask, login e sessão
*_logic.py               regras puras, sem banco
*_rotas.py               rotas de cada área
calculadora.py           regras de preço dos orçamentos
pdf_orcamento.py         geração do PDF
db.py, init_db.py        acesso ao PostgreSQL e criação do banco
sql/                     scripts do banco, em ordem
templates/, public/      telas e estilos (Jinja2, CSS e JS puros)
tests/                   unitários e ponta a ponta
```

</details>
