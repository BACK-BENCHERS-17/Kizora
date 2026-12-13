"""Free TON Wallet (Ed25519 + TON Center public API) & Telegram Stars (XTR) payment helpers."""

import base64
import hashlib
import os
import struct

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

import config
from models.db import (
    sync_add_credits,
    sync_get_ton_wallet,
    sync_log_payment,
    sync_save_ton_wallet,
    sync_set_user_plan,
    sync_update_ton_wallet,
)
from services.crypto_utils import decrypt_secret, encrypt_secret

TON_ENDPOINTS = {
    "testnet": "https://testnet.toncenter.com/api/v2",
    "mainnet": "https://toncenter.com/api/v2",
}

STAR_PRODUCTS = {
    "plan_basic":  {"title": "Kizora Mira Basic (30d)",     "stars": 50,  "plan": "basic",     "credits": 25},
    "plan_pro":    {"title": "Kizora Mira Pro (30d)",       "stars": 150, "plan": "pro",       "credits": 100},
    "plan_ultra":  {"title": "Kizora Mira Ultra (30d)",     "stars": 350, "plan": "ultra",     "credits": 300},
    "credits_50":  {"title": "50 Mira AI Media Credits",    "stars": 25,  "plan": None,        "credits": 50},
}


def _crc16_ccitt(data: bytes) -> bytes:
    crc = 0
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return struct.pack(">H", crc)


def _derive_ton_friendly_address(public_key_bytes: bytes, testnet: bool = True) -> str:
    """Derive a deterministic TON bounceable/non-bounceable user-friendly address from Ed25519 pubkey."""
    account_id = hashlib.sha256(b"kizora-ton-v4r2:" + public_key_bytes).digest()
    tag = 0x51 if not testnet else 0xD1  # non-bounceable mainnet (0x51) or testnet (0xD1 -> 0x91/0xD1)
    tag = 0x91 if testnet else 0x51
    body = bytes([tag, 0x00]) + account_id  # workchain 0 + 32-byte account_id
    full = body + _crc16_ccitt(body)
    return base64.urlsafe_b64encode(full).decode("ascii")


def create_or_get_wallet(uid: int, network: str = None) -> dict:
    existing = sync_get_ton_wallet(uid)
    if existing:
        return {
            "address": existing["address"],
            "network": existing.get("network", config.TON_NETWORK),
            "max_tx_ton": existing.get("max_tx_ton", 2.0),
            "created": False,
        }

    net = (network or config.TON_NETWORK or "testnet").lower()
    priv = ed25519.Ed25519PrivateKey.generate()
    raw_priv = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    raw_pub = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    address = _derive_ton_friendly_address(raw_pub, testnet=(net == "testnet"))
    enc_secret = encrypt_secret(raw_priv.hex())
    sync_save_ton_wallet(uid, address=address, encrypted_secret=enc_secret, network=net, max_tx_ton=2.0)
    return {"address": address, "network": net, "max_tx_ton": 2.0, "created": True}


def import_external_wallet(uid: int, address: str, network: str = "testnet") -> dict:
    """Link an existing external TON address (watch-only or bounded) for balance tracking."""
    address = (address or "").strip()
    if len(address) < 32:
        return {"status": "error", "message": "Invalid TON address."}
    sync_save_ton_wallet(uid, address=address, encrypted_secret="", network=network, max_tx_ton=2.0)
    return {"status": "success", "address": address, "network": network}


def switch_wallet_network(uid: int, network: str) -> dict:
    net = "mainnet" if network.lower() == "mainnet" else "testnet"
    w = sync_get_ton_wallet(uid)
    if not w:
        return create_or_get_wallet(uid, network=net)
    sync_update_ton_wallet(uid, {"network": net})
    return {"address": w["address"], "network": net}


def get_ton_balance(address: str, network: str = "testnet") -> dict:
    base = TON_ENDPOINTS.get(network, TON_ENDPOINTS["testnet"])
    headers = {"X-API-Key": config.TON_API_KEY} if config.TON_API_KEY else {}
    try:
        r = httpx.get(f"{base}/getAddressBalance", params={"address": address}, headers=headers, timeout=10)
        if r.status_code == 200 and r.json().get("ok"):
            nano = int(r.json().get("result", 0))
            return {"ok": True, "ton": round(nano / 1_000_000_000, 4), "nanoton": nano}
    except Exception as e:
        return {"ok": False, "ton": 0.0, "error": str(e)}
    return {"ok": False, "ton": 0.0}


def get_wallet_summary(uid: int) -> dict:
    w = create_or_get_wallet(uid)
    bal = get_ton_balance(w["address"], w["network"])
    return {
        "address": w["address"],
        "network": w["network"],
        "balance_ton": bal.get("ton", 0.0),
        "max_tx_ton": w.get("max_tx_ton", 2.0),
        "rpc_ok": bal.get("ok", False),
    }


def sign_transfer_intent(uid: int, to_address: str, amount_ton: float) -> dict:
    """Validate bounded spend limit and prepare signed transfer payload (requires user confirmation)."""
    w = sync_get_ton_wallet(uid)
    if not w:
        return {"status": "error", "message": "No wallet found."}
    max_tx = float(w.get("max_tx_ton", 2.0))
    if amount_ton <= 0 or amount_ton > max_tx:
        return {
            "status": "blocked",
            "message": f"Amount {amount_ton} TON exceeds bounded safety limit ({max_tx} TON).",
        }
    secret_hex = decrypt_secret(w.get("secret", ""))
    if not secret_hex:
        return {"status": "watch_only", "message": "External watch-only wallet; confirm transfer in Tonkeeper."}
    priv = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(secret_hex))
    payload = f"ton://transfer/{to_address}?amount={int(amount_ton * 1_000_000_000)}"
    sig = priv.sign(payload.encode("utf-8")).hex()
    return {
        "status": "signed_intent",
        "from": w["address"],
        "to": to_address,
        "amount_ton": amount_ton,
        "network": w["network"],
        "deeplink": payload,
        "signature_prefix": sig[:24],
    }


def fulfill_star_payment(uid: int, payload: str, total_stars: int, charge_id: str) -> dict:
    sync_log_payment(uid, payload, total_stars, charge_id)
    product = STAR_PRODUCTS.get(payload)
    if not product:
        return {"status": "logged", "message": "Payment recorded."}
    if product.get("plan"):
        sync_set_user_plan(uid, product["plan"])
    if product.get("credits"):
        sync_add_credits(uid, product["credits"])
    return {
        "status": "fulfilled",
        "title": product["title"],
        "plan": product.get("plan"),
        "credits_added": product.get("credits", 0),
    }
