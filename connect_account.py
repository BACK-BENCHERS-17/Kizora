"""Standalone local CLI to connect your Telegram account (MTProto StringSession) securely."""

import getpass
import config
from services.userbot_bridge import start_phone_login, complete_code_login


def main():
    print("\n=== Kizora x Mira — Official Telegram Account Connect ===")
    print("Your OTP and 2FA password stay strictly on your local machine.\n")

    uid_str = input("Your Telegram numeric User ID (e.g. from @userinfobot): ").strip()
    if not uid_str.isdigit():
        print("Invalid numeric User ID.")
        return
    uid = int(uid_str)

    api_id = config.TG_API_ID
    api_hash = config.TG_API_HASH
    if not api_id or not api_hash:
        print("\nGet free API_ID & API_HASH at https://my.telegram.org -> API development tools")
        api_id = int(input("TG_API_ID: ").strip())
        api_hash = input("TG_API_HASH: ").strip()

    phone = input("Phone number with country code (e.g. +919876543210): ").strip()
    res = start_phone_login(uid, phone, api_id=api_id, api_hash=api_hash)
    if res.get("status") != "code_sent":
        print(f"Error: {res.get('message')}")
        return

    code = input("Enter the Telegram OTP code you received: ").strip()
    res2 = complete_code_login(uid, code=code)
    if res2.get("status") == "2fa_required":
        pw = getpass.getpass("Enter your Telegram 2FA password: ")
        res2 = complete_code_login(uid, password=pw)

    if res2.get("status") == "connected":
        print(f"\nConnected! Account @{res2.get('username') or uid} encrypted and saved to database.")
    else:
        print(f"\nFailed: {res2.get('message')}")


if __name__ == "__main__":
    main()
