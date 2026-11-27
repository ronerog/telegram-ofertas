# Monitor de Ofertas do Telegram

Lê dezenas de grupos de promoção do Telegram em tempo real e avisa você, em segundos, quando aparece o produto que você procura no preço que você quer pagar. O coração do projeto é uma **busca aproximada feita sob medida para anúncios**: entende `RX7600`, `rx-7600` e `AMD RX Radeon 7600` como a mesma coisa, mas nunca confunde `7600` com `7700`.

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <a href="https://github.com/ronerog/telegram-ofertas/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/ronerog/telegram-ofertas/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Lint: ruff" src="https://img.shields.io/badge/lint-ruff-D7FF64">
  <img alt="Licença MIT" src="https://img.shields.io/badge/licen%C3%A7a-MIT-green">
</p>

[![Painel web do Monitor de Ofertas](docs/assets/painel.png)](docs/assets/painel.png)

_Painel web: cada pessoa entra com a conta do Telegram (sem senha, sem telefone), cadastra o que quer monitorar, define preço máximo e palavras a ignorar, e acompanha os alertas. Dados de demonstração._

## Por que existe

Grupos de ofertas publicam centenas de mensagens por dia, e a promoção boa dura minutos. Alerta por palavra-chave não resolve, porque cada grupo escreve de um jeito:

> `RX7600` · `rx-7600` · `Placa AMD RX Radeon 7600` · `PlayStation` × `Play Station` · `Cupom` × `CUPONS` · `Mecânico` × `Mecanicoo`

Uma busca exata perde a maioria dessas variações. Uma busca "solta" demais avisa de `RX 7700` quando você queria `RX 7600`. Este projeto resolve o meio-termo.

## Arquitetura

```mermaid
flowchart LR
    G[Grupos e canais<br/>de ofertas] -->|MTProto| R[Leitor<br/>Telethon]
    R --> M[Busca aproximada<br/>preço · dedupe]
    M -->|match| B[Bot API<br/>aiohttp]
    B --> U((Usuário))
    U -->|/add · /lista| B
    U -->|login Telegram| W[Painel web<br/>aiohttp · Jinja2]
    W --- DB[(SQLite)]
    M --- DB
```

Uma conta do Telegram participa dos grupos e recebe cada mensagem nova pelo protocolo MTProto ([Telethon](https://github.com/LonamiWebs/Telethon)), sem raspar páginas. Cada mensagem é indexada uma vez e comparada com as buscas de todos os usuários. Quando casa, o bot envia o aviso. Leitor, bot e painel rodam no mesmo processo `asyncio`.

## Features

- **Busca tolerante:** erro de digitação, plural, acento, hífen e palavras quebradas.
- **Números exatos:** modelo e capacidade nunca são aproximados (`1TB` ≠ `2TB`).
- **Filtro de preço:** extrai os valores em R$ da mensagem e compara com o seu limite.
- **Palavras a ignorar:** `rx 7600 | ignorar: xt, usado`.
- **Sem repetição:** a mesma oferta repostada em 10 grupos gera um aviso só.
- **Vários usuários:** painel web com login pelo Telegram, ou comandos direto no bot.
- **Backup automático:** o banco é enviado ao admin pelo próprio bot todo dia.

## O algoritmo de busca

Implementado em [`ofertas/text.py`](ofertas/text.py) e [`ofertas/matcher.py`](ofertas/matcher.py), em quatro etapas.

**1. Normalização.** Mensagem e busca passam pelo mesmo tratamento:

| Etapa | Exemplo |
|---|---|
| minúsculas e sem acento (Unicode NFKD) | `Mecânico` → `mecanico` |
| letras e números viram tokens separados | `RX7600` → `rx` `7600` · `1TB` → `1` `tb` |
| pontuação e emoji descartados | `🔥RX-7600!` → `rx` `7600` |
| plural do português vira singular | `cupons` → `cupom` · `promoções` → `promocao` |

**2. Uma regra para cada tipo de token.** Essa é a decisão que separa um alerta útil de um alerta irritante:

| Token | Regra | Por quê |
|---|---|---|
| números (`7600`, `16`, `3.0`) | igualdade exata | modelo e capacidade definem o produto |
| palavras de até 3 letras (`rx`, `xt`, `ssd`) | igualdade exata | em palavra curta, uma letra muda tudo |
| palavras maiores | similaridade de Levenshtein ≥ 85% ([RapidFuzz](https://github.com/rapidfuzz/RapidFuzz), C++) | tolera `Notbook`, `Mecanicoo`, `Gamers` |

**3. Palavras quebradas.** Pares de palavras vizinhas também viram candidatos concatenados, dos dois lados. `play station` encontra `PlayStation`, e o contrário também.

**4. Proximidade.** Os tokens precisam aparecer perto um do outro, numa janela de `len(busca) + 3` palavras. `rx 7600` casa com `AMD RX Radeon 7600`, mas não com um texto que cita "RX" no começo e tem um "7600" perdido no rodapé. As palavras de **ignorar** usam o mesmo algoritmo.

| Busca | Mensagem | |
|---|---|---|
| `rx 7600` | Placa de Vídeo **RX7600** 8GB por R$ 1.299 | ✅ |
| `rx 7600` | AMD **RX** Radeon **7600** | ✅ |
| `rx 7600` | Placa RX **7700** XT | ❌ número diferente |
| `ssd nvme 1tb` | **SSD** Kingston NV2 **1TB NVMe** | ✅ ordem não importa |
| `monitor gamer` | **Monitores Gamers** LG 144hz | ✅ plural |
| `notebook` | **Notbook** Lenovo | ✅ erro de digitação |
| `playstation 5` | Console **Play Station 5** | ✅ palavra quebrada |
| `mouse` | House of the Dragon | ❌ similaridade baixa |

## Performance

Cada mensagem vira um `TextIndex` uma única vez. O resultado de cada token fica em cache durante aquela mensagem, então buscas que compartilham palavras (`rx 7600`, `rx 7600 xt`) reaproveitam o trabalho. A comparação aproximada usa `rapidfuzz.process.extract`, que compara um token contra todas as palavras da mensagem de uma vez, em código nativo.

Tempo para comparar **uma mensagem** contra N buscas cadastradas, medido com [`scripts/benchmark.py`](scripts/benchmark.py) em um notebook comum (30 execuções):

| Buscas cadastradas | Mediana | p95 |
|---:|---:|---:|
| 100 | 0,23 ms | 0,33 ms |
| 1.000 | 1,12 ms | 1,58 ms |
| 3.000 | 2,98 ms | 3,09 ms |
| 10.000 | 10,11 ms | 10,86 ms |

Com 200 usuários e 15 buscas cada (3.000 buscas), cada mensagem custa cerca de 3 ms. O gargalo passa a ser a entrega do Telegram, não a busca.

## Desafios técnicos

- **O regex perdia promoções.** A primeira versão casava o termo literalmente, com um regex que tolerava espaço e hífen. Na prática, perdia boa parte das ofertas: plural, acento e erro de digitação. Trocar por similaridade pura resolveu isso, mas criou o problema oposto: `7600` passou a casar com `7700`. A solução foi separar os tokens por tipo. Números e palavras curtas exigem igualdade exata, e só as palavras longas são aproximadas.
- **`cupom` não encontrava `cupons`.** A similaridade entre as duas palavras é de 73%, abaixo do limite de 85%. Baixar o limite traria ruído em todas as outras buscas. Em vez disso, entrou uma etapa de singularização do português antes da comparação.
- **"O bot parou de avisar."** Do lado de fora, "não está lendo o grupo" e "está lendo, mas a busca não casa" parecem iguais. Para diferenciar, o leitor passou a registrar no log, a cada 15 minutos, quantas mensagens leu de cada grupo. Foi assim que apareceu outra coisa: em canais grandes, o Telegram entrega as mensagens em lotes (`getDifference`), não uma a uma.
- **O log de acesso guardava logins reutilizáveis.** O widget de login do Telegram devolve os dados assinados na query string, e o log padrão do aiohttp grava a URL completa. Quem tivesse acesso aos logs conseguiria entrar como outro usuário. O app passou a usar um logger de acesso próprio, que grava só o caminho, e a validade do login caiu de 24 h para 1 h.
- **De um arquivo de 800 linhas para camadas testáveis.** O HTML era montado em strings Python, e a configuração estava em variáveis globais. A refatoração separou domínio puro (busca, preços, dedupe), repositório SQL, serviços, bot, leitor e web, mantendo o mesmo banco e o mesmo formato de cookie. Há testes que garantem as duas coisas: a migração de um banco antigo e a validade dos cookies emitidos pela versão anterior.

## Segurança

O painel é público, então foi tratado como tal. A revisão de segurança da refatoração não encontrou vulnerabilidades de severidade média ou alta.

- Login pelo [Telegram Login Widget](https://core.telegram.org/widgets/login): HMAC-SHA256 verificado em tempo constante, com validade curta.
- Cookie de sessão assinado (`HttpOnly`, `Secure`, `SameSite=Lax`) e token CSRF em todo formulário.
- Content Security Policy estrita, sem script inline, mais `X-Frame-Options`, HSTS e `nosniff`.
- Autorização no servidor: cada usuário só vê e altera as próprias buscas.
- Templates com autoescape e 100% de SQL parametrizado.
- Limite de requisições no login, no painel e no bot.

Para relatar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Tema escuro e celular

<p align="center">
  <a href="docs/assets/painel-escuro.png"><img src="docs/assets/painel-escuro.png" alt="Painel no tema escuro" width="62%"></a>
  &nbsp;
  <a href="docs/assets/painel-celular.png"><img src="docs/assets/painel-celular.png" alt="Painel no celular" width="22%"></a>
</p>

_O tema acompanha a preferência do sistema. No celular, as tabelas viram cartões com rótulos. Tudo com CSS próprio, sem framework._

## Como rodar

Requisitos: credenciais em [my.telegram.org](https://my.telegram.org) e um bot criado no [@BotFather](https://t.me/BotFather).

### Com Docker

```bash
git clone https://github.com/ronerog/telegram-ofertas.git && cd telegram-ofertas
cp .env.example .env
docker compose run --rm ofertas python scripts/gerar_sessao.py   # gera a SESSION_STRING
# preencha o .env com as credenciais e a SESSION_STRING
docker compose up -d --build
docker compose logs -f
```

A imagem é `python:3.12-slim` em dois estágios, com cerca de 250 MB. O processo roda como usuário sem privilégios, com sistema de arquivos somente leitura e sem capabilities. Segredos entram só pelo `.env`, em tempo de execução, e o `.dockerignore` impede que `.env`, banco e sessões entrem na imagem. O banco fica no volume `ofertas-data`, então atualizar o container não apaga nada. O painel escuta em `127.0.0.1:8080`: para expor na internet, coloque um proxy reverso com HTTPS na frente (Caddy, Nginx ou Traefik).

### Sem Docker

Requer Python 3.10+.

```bash
git clone https://github.com/ronerog/telegram-ofertas.git && cd telegram-ofertas
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/gerar_sessao.py   # gera a SESSION_STRING da conta leitora
cp .env.example .env             # preencha as variaveis obrigatorias
python main.py
```

Todas as variáveis estão documentadas no [`.env.example`](.env.example). O cookie de sessão é `Secure`, então o login no painel exige HTTPS. Para testar localmente, use um túnel HTTPS e configure o domínio no @BotFather com `/setdomain`.

Comandos do bot:

```
/start                                          cadastra voce
/add rx 7600 | ignorar: xt, usado | ate: 1300   nova busca (so o item e obrigatorio)
/lista                                          suas buscas
/pausar ID   /ativar ID   /remover ID
```

Testes, lint e benchmark:

```bash
pip install pytest pytest-aiohttp ruff
pytest                            # 100+ testes
ruff check . && ruff format --check .
python scripts/benchmark.py
```

Para o [Square Cloud](https://squarecloud.app), `python scripts/build_zip.py` gera o pacote de deploy. O banco (`data/`) não vai no pacote.

## Stack

- **Leitura:** Telethon (MTProto, conta de usuário)
- **Busca:** RapidFuzz, mais normalização própria para o português
- **Web e bot:** aiohttp (servidor e cliente, 100% assíncrono) e Jinja2
- **Dados:** SQLite, com migração automática de schema
- **Qualidade:** pytest, pytest-aiohttp, ruff e GitHub Actions (Python 3.10 e 3.12)
- **Infra:** Docker multi-stage (não-root, somente leitura) e Docker Compose

## Aviso

A leitura dos grupos usa uma conta de usuário pela API oficial do Telegram. Use com moderação e respeite os [Termos de Serviço do Telegram](https://telegram.org/tos) e as regras de cada grupo.

Contribuições são bem-vindas, veja o [CONTRIBUTING.md](CONTRIBUTING.md). Licença [MIT](LICENSE).
