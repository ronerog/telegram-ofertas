# Contribuindo

Obrigado pelo interesse! Issues e pull requests são bem-vindos.

## Ambiente

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt pytest pytest-aiohttp ruff
# ou: poetry install --with dev
```

## Antes de abrir o PR

```bash
ruff format .
ruff check .
pytest
```

O CI roda esses três passos em Python 3.10 e 3.12.

## Organização do código

```
main.py              ponto de entrada (Square Cloud usa MAIN=main.py)
ofertas/
  app.py             monta tudo e inicia leitor, bot e painel
  config.py          variaveis de ambiente -> Settings (imutavel, validado)
  text.py, matcher.py  normalizacao e busca aproximada (funcoes puras)
  prices.py, dedupe.py  precos e deduplicacao (funcoes puras)
  db.py, repository.py  schema SQLite e todo o SQL
  services.py        regras de negocio (cadastro, buscas, matches)
  bot/               comandos e long polling da Bot API
  reader.py          leitor dos grupos (Telethon)
  web/               painel: app aiohttp, seguranca, templates Jinja2 e estaticos
scripts/             gerar_sessao.py e build_zip.py
tests/               pytest
```

## Convenções

- Identificadores em inglês; textos mostrados ao usuário em português.
- Módulos puros (`text`, `matcher`, `prices`, `dedupe`, `web/security`) não fazem I/O nem leem configuração global.
- SQL só em `repository.py`, sempre parametrizado.
- HTML só nos templates (autoescape ligado). Nada de `<script>` ou `style=` inline, porque a CSP bloqueia.
- Bug corrigido vem com teste.
- Nunca commite `.env`, bancos `.db` ou arquivos `.session`.
