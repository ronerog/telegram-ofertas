"""Gera a SESSION_STRING da conta leitora. Rode UMA vez no seu computador:

    pip install telethon
    python scripts/gerar_sessao.py

A string da acesso total a conta do Telegram: guarde como senha e nunca a publique.
"""

from getpass import getpass

from telethon.sessions import StringSession
from telethon.sync import TelegramClient

api_id = int(input("API_ID: ").strip())
api_hash = getpass("API_HASH (nao aparece ao digitar): ").strip()

with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("\nSESSION_STRING (trate como senha, nao compartilhe):\n")
    print(client.session.save())
