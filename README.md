<h1 align="center">🔎 Monitor de Ofertas do Telegram</h1>

<p align="center">
  <b>Nunca mais perca uma promoção.</b><br>
  Lê dezenas de grupos de ofertas em tempo real e avisa você no Telegram, em segundos, quando aparece o produto que você procura, no preço que você quer pagar.
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="aiohttp" src="https://img.shields.io/badge/aiohttp-async-2C5BB4">
  <img alt="Telethon" src="https://img.shields.io/badge/Telethon-MTProto-26A5E4?logo=telegram&logoColor=white">
  <img alt="Testes" src="https://img.shields.io/badge/testes-100%2B-success">
  <img alt="Licença MIT" src="https://img.shields.io/badge/licen%C3%A7a-MIT-green">
</p>

---

## O problema

Grupos de promoção publicam centenas de ofertas por dia. A boa, aquela placa de vídeo com 30% de desconto, dura minutos. Ninguém consegue ler tudo, e os alertas das lojas chegam tarde.

Buscar por palavra-chave também falha, porque cada grupo escreve de um jeito:

> `RX7600` · `rx-7600` · `Radeon RX 7600` · `Placa AMD RX Radeon 7600 8GB` · `PlayStation` × `Play Station` · `Cupom` × `CUPONS` · `Mecânico` × `mecanico` × `Mecanicoo`

Uma busca exata (ou um regex) perde a maioria dessas variações. Uma busca "solta" demais faz pior: avisa de `RX 7700` quando você queria `RX 7600`.

## A solução

Você cadastra o que quer (`rx 7600`, até R$ 1.300, ignorando `xt` e `usado`) e o monitor faz o resto:

- **Lê tudo em tempo real.** Uma conta do Telegram participa dos grupos e recebe cada mensagem nova pelo protocolo MTProto, sem raspar páginas.
- **Entende como as pessoas escrevem.** A busca aproximada tolera erro de digitação, plural, acento, hífen e palavras quebradas.
- **Não erra o modelo.** Números são sempre exatos: `7600` nunca casa com `7700`, e `1TB` nunca casa com `2TB`.
- **Filtra pelo seu preço.** Extrai os valores em R$ da mensagem e só avisa se estiver dentro do seu limite.
- **Não repete.** A mesma oferta repostada em 10 grupos gera um aviso só.
- **Atende várias pessoas.** Cada uma entra com o Telegram no painel web (sem senha, sem telefone) ou fala direto com o bot.

## 🧠 O algoritmo de busca

O coração do projeto é o [`ofertas/matcher.py`](ofertas/matcher.py): uma busca aproximada feita sob medida para anúncios de produtos, em quatro etapas.

### 1. Normalização ([`text.py`](ofertas/text.py))

Mensagem e busca passam pela mesma normalização. Assim, comparar uma com a outra fica justo:

| Etapa | Exemplo |
|---|---|
| minúsculas e sem acento (Unicode NFKD) | `Mecânico` → `mecanico` |
| letras e números viram tokens separados | `RX7600` → `rx` `7600` · `1TB` → `1` `tb` |
| pontuação e emoji são descartados | `🔥RX-7600!` → `rx` `7600` |
| plural do português vira singular | `cupons` → `cupom` · `promoções` → `promocao` · `notebooks` → `notebook` |
| vírgula decimal vira ponto | `USB 3,0` → `usb` `3.0` |

### 2. Comparação token a token, com regras diferentes por tipo

Nem todo token pode ser "aproximado". Essa é a decisão que separa um alerta útil de um alerta irritante:

| Token | Regra | Por quê |
|---|---|---|
| **Números** (`7600`, `16`, `3.0`) | igualdade exata | o modelo e a capacidade definem o produto |
| **Palavras de até 3 letras** (`rx`, `xt`, `ssd`) | igualdade exata | em palavra curta, uma letra muda tudo (`xt` ≠ `x`) |
| **Palavras maiores** | similaridade de Levenshtein normalizada ≥ 85% ([RapidFuzz](https://github.com/rapidfuzz/RapidFuzz), em C++) | tolera `Notbook`, `Mecanicoo`, `Gamers` |

A comparação aproximada usa `rapidfuzz.process.extract`, que compara um token contra todas as palavras da mensagem de uma vez, em código nativo.

### 3. Palavras quebradas e juntas

Cada par de palavras vizinhas também vira um candidato concatenado, tanto na mensagem quanto na busca. Por isso `play station` encontra `PlayStation`, e `playstation` encontra `Play Station`.

### 4. Proximidade

Encontrar os tokens soltos pela mensagem não basta. Eles precisam estar perto um do outro: dentro de uma janela de `len(busca) + 3` palavras. Assim, `rx 7600` encontra `AMD RX Radeon 7600`, mas não um texto que fala de "RX" no começo e tem "7600" perdido no rodapé. As palavras de **ignorar** usam o mesmo algoritmo: se qualquer uma aparecer, a oferta é descartada.

### Na prática

| Busca | Mensagem | Resultado |
|---|---|---|
| `rx 7600` | 🔥 Placa de Vídeo **RX7600** 8GB por R$ 1.299 | ✅ |
| `rx 7600` | AMD **RX** Radeon **7600** | ✅ |
| `rx 7600` | Placa RX **7700** XT | ❌ número diferente |
| `ssd nvme 1tb` | **SSD** Kingston NV2 **1TB NVMe** | ✅ ordem não importa |
| `monitor gamer` | **Monitores Gamers** LG 144hz | ✅ plural |
| `notebook` | **Notbook** Lenovo | ✅ erro de digitação |
| `playstation 5` | Console **Play Station 5** | ✅ palavra quebrada |
| `cupons` | 🎟️ **CUPOM**: BLACK50 | ✅ singular/plural |
| `mouse` | House of the Dragon | ❌ palavra curta, similaridade baixa |

### Desempenho

Cada mensagem é indexada uma única vez (`TextIndex`), e o resultado de cada token fica em cache durante aquela mensagem. Buscas diferentes que compartilham palavras, como `rx 7600` e `rx 7600 xt`, reaproveitam o trabalho. **Comparar uma mensagem contra 3.000 buscas cadastradas leva cerca de 3 ms.**

### Preço e repetição

- [`prices.py`](ofertas/prices.py) extrai todos os valores `R$ 1.299,90` / `R$1299` da mensagem e usa o menor para comparar com o seu limite.
- [`dedupe.py`](ofertas/dedupe.py) identifica a oferta pelos links (ou pelo texto normalizado, se não houver link) e guarda o hash SHA-256 por 6 horas. O mesmo produto repostado em vários grupos avisa uma vez só.

## Arquitetura

```mermaid
flowchart LR
    G[Grupos de ofertas] -->|MTProto| R[Leitor<br/>Telethon]
    R --> M[Busca aproximada<br/>+ preço + dedupe]
    M -->|match| B[Bot API]
    B --> U((Usuário))
    U -->|comandos| B
    U -->|login Telegram| W[Painel web<br/>aiohttp + Jinja2]
    W --- DB[(SQLite)]
    M --- DB
```

```
ofertas/
├── text.py · matcher.py      normalizacao e busca aproximada (puras, sem I/O)
├── prices.py · dedupe.py     precos em R$ e deduplicacao (puras)
├── config.py                 Settings imutavel, validado a partir do ambiente
├── db.py · repository.py     schema SQLite com migracao e todo o SQL (parametrizado)
├── services.py               regras de negocio
├── reader.py                 leitor dos grupos (Telethon)
├── bot/                      comandos e long polling da Bot API
└── web/                      painel: rotas, seguranca, templates e estaticos
```

Os módulos de domínio são funções puras, sem rede nem banco, então dá para testar tudo sem o Telegram. A configuração é lida uma vez, validada, e injetada nas camadas. Não há estado global espalhado.

## 🔒 Segurança

O painel é público, então foi tratado como tal:

- **Login sem senha** pelo [Telegram Login Widget](https://core.telegram.org/widgets/login), com assinatura HMAC-SHA256 verificada em tempo constante e validade curta.
- **Sessão** em cookie assinado (`HttpOnly`, `Secure`, `SameSite=Lax`).
- **CSRF**: token por sessão em todo formulário, além da checagem de `Origin`/`Referer`.
- **Content Security Policy** estrita, sem script inline, mais `X-Frame-Options`, HSTS e `nosniff`.
- **Autorização** no servidor: cada usuário só vê e altera as próprias buscas.
- **XSS**: templates Jinja2 com autoescape. **SQL injection**: 100% de consultas parametrizadas.
- **Limite de requisições** no login, no painel e no bot.
- **Logs sem segredos**: a query string do login, que carrega dados assinados, nunca é gravada.

Tudo isso é coberto por testes. Para relatar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Qualidade

- **Mais de 100 testes automatizados** (pytest): busca, preços, login, sessão, CSRF, controle de acesso, escape de HTML, comandos do bot e migração do banco.
- **Lint e formatação** com [ruff](https://github.com/astral-sh/ruff), e **CI** no GitHub Actions em Python 3.10 e 3.12.

## Rodando

Requisitos: Python 3.10+, credenciais em [my.telegram.org](https://my.telegram.org) e um bot do [@BotFather](https://t.me/BotFather).

```bash
git clone <url-deste-repositorio> telegram-ofertas && cd telegram-ofertas
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/gerar_sessao.py   # gera a SESSION_STRING da conta leitora
cp .env.example .env             # preencha as variaveis obrigatorias
python main.py
```

Todas as variáveis estão documentadas no [`.env.example`](.env.example). O login no painel exige HTTPS, porque o cookie é `Secure`. Para testar localmente, use um túnel HTTPS e configure o domínio no @BotFather com `/setdomain`.

### Comandos do bot

```
/start                                          cadastra voce
/add rx 7600 | ignorar: xt, usado | ate: 1300   nova busca (so o item e obrigatorio)
/lista                                          suas buscas
/pausar ID   /ativar ID   /remover ID
/painel                                         link do painel web
```

### Deploy

O projeto roda em qualquer lugar com Python. Para o [Square Cloud](https://squarecloud.app), `python scripts/build_zip.py` gera o pacote de deploy. O banco (`data/`) não entra no pacote, e o bot envia um backup diário ao admin.

## Stack

**Python 3.10+** · **Telethon** (MTProto) · **aiohttp** (servidor web e cliente da Bot API, tudo assíncrono) · **RapidFuzz** · **Jinja2** · **SQLite** · **pytest** · **ruff** · **GitHub Actions**

## Aviso

A leitura dos grupos usa uma conta de usuário pela API oficial do Telegram. Use com moderação e respeite os [Termos de Serviço do Telegram](https://telegram.org/tos) e as regras de cada grupo.

## Contribuindo

Issues e PRs são bem-vindos. Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Licença [MIT](LICENSE).
