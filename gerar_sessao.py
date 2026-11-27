"""Rode UMA vez no seu PC para gerar a SESSION_STRING.

    pip install telethon
    python gerar_sessao.py
"""
from telethon.sessions import StringSession
from telethon.sync import TelegramClient

api_id = int(input("API_ID: ").strip())
api_hash = input("API_HASH: ").strip()

with TelegramClient(StringSession(), api_id, api_hash) as client:
    print("\nSESSION_STRING (trate como senha, nao compartilhe):\n")
    print(client.session.save())
