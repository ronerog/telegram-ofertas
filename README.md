# Monitor de Ofertas do Telegram

Lê grupos e canais de promoções do Telegram e avisa você (e quem mais se cadastrar) quando aparece o item que você procura, abaixo do preço que você definiu.

- **Busca tolerante:** encontra "RX7600", "rx-7600" e "RX Radeon 7600", e aceita plural, acento e erro de digitação ("Notbook" encontra "notebook"). Números como modelo e capacidade precisam bater exatamente: "7600" nunca casa com "7700".
- **Filtros:** preço máximo e palavras a ignorar (ex.: `xt, usado`).
- **Sem repetição:** a mesma oferta repostada em vários grupos gera só um aviso.
- **Vários usuários:** cada pessoa entra com o Telegram no painel web e gerencia as próprias buscas, ou usa os comandos do bot.

## Como funciona

```
 Grupos de ofertas ──▶ Conta leitora (Telethon) ──▶ Busca aproximada ──▶ Bot ──▶ Aviso no Telegram
                                                          ▲
                              Painel web / comandos ──────┘  (cadastro das buscas, SQLite)
```

| Peça | O que faz |
|---|---|
| **Conta leitora** | Uma conta de usuário do Telegram (a sua) que participa dos grupos. O app lê as mensagens novas por ela. |
| **Bot** | Criado no @BotFather. Recebe os comandos e envia os avisos. |
| **Painel web** | Login com o Telegram Login Widget. Não pede telefone nem senha. |

## Rodando localmente

Requisitos: Python 3.10 ou superior, uma conta em [my.telegram.org](https://my.telegram.org) e um bot criado no [@BotFather](https://t.me/BotFather).

```bash
git clone https://github.com/<seu-usuario>/telegram-ofertas.git
cd telegram-ofertas
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python scripts/gerar_sessao.py   # gera a SESSION_STRING da conta leitora
cp .env.example .env             # preencha as variaveis obrigatorias
python main.py
```

O painel abre em `http://localhost:80`. Troque com `PORT=8080` se precisar. O cookie de sessão é `Secure`, então o login no painel só funciona por HTTPS. Para testar o login localmente, use um túnel HTTPS (ex.: `cloudflared`) e configure o domínio no @BotFather com `/setdomain`.

## Variáveis de ambiente

Todas estão documentadas em [`.env.example`](.env.example). As principais:

| Variável | Obrigatória | Descrição |
|---|---|---|
| `API_ID`, `API_HASH` | sim | Credenciais da conta leitora (my.telegram.org) |
| `SESSION_STRING` | sim | Sessão da conta leitora, gerada por `scripts/gerar_sessao.py` |
| `BOT_TOKEN`, `BOT_USERNAME` | sim | Bot que envia os avisos |
| `ADMIN_CHAT_ID` | sim | Seu chat id. O admin vê e gerencia todas as buscas |
| `SESSION_SECRET` | recomendada | Segredo dos cookies do painel (32+ caracteres) |
| `PUBLIC_URL` | recomendada | URL do painel, usada no comando `/painel` |
| `GROUPS` | não | Limita a leitura a alguns grupos. Vazio = todos |
| `FUZZY_THRESHOLD`, `FUZZY_MAX_GAP` | não | Ajuste fino da busca aproximada |

## Comandos do bot

```
/start                                   cadastra você
/add rx 7600 | ignorar: xt, usado | ate: 1300
/lista                                   mostra suas buscas
/pausar ID   /ativar ID   /remover ID
/painel                                  link do painel web
```

Comandos só do admin: `/usuarios` e `/revogar CHAT_ID`.

## Deploy no Square Cloud

1. Gere o zip: `python scripts/build_zip.py`. No primeiro deploy, use `--com-config` para incluir o `squarecloud.app` (troque o `SUBDOMAIN` antes).
2. Configure as variáveis de ambiente no painel do Square Cloud.
3. Nas atualizações, envie o zip em **Envio de alterações**, com destino `/` e **Reiniciar a aplicação** marcado.

O banco fica em `data/ofertas.db` e não vai no zip, então as atualizações não apagam usuários e buscas. O bot também envia uma cópia do banco ao admin a cada 24 h (`BACKUP_HOURS`).

## Segurança

- A `SESSION_STRING` dá **acesso total** à conta leitora. Nunca a commite nem a compartilhe. Se vazar, encerre a sessão em *Configurações > Dispositivos* no Telegram.
- O painel usa cookie assinado (HttpOnly, Secure, SameSite), token CSRF em todos os formulários, CSP estrita sem scripts inline, limite de requisições e login validado por HMAC com validade curta.
- O log de acesso não grava query strings, porque a URL de login do Telegram traz dados assinados.

Para relatar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Aviso

A leitura dos grupos usa uma conta de usuário via API do Telegram. Use com moderação e respeite os [Termos de Serviço do Telegram](https://telegram.org/tos) e as regras de cada grupo.

## Contribuindo

Veja [CONTRIBUTING.md](CONTRIBUTING.md). Licença [MIT](LICENSE).
