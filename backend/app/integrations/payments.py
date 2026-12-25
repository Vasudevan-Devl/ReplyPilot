"""Official Razorpay and Cashfree payment gateway clients and webhook signature verification."""

import re
import base64
import hashlib
import hmac
import httpx
from ..config import settings


class PaymentError(Exception):
    def __init__(self, detail: str, status: int = 502):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def configured_provider() -> str:
    if settings.razorpay_key_id and settings.razorpay_key_secret:
        return "razorpay"
    if settings.cashfree_app_id and settings.cashfree_secret_key:
        return "cashfree"
    return ""


def create_order(
    provider: str,
    amount_paise: int,
    currency: str,
    receipt: str,
    notes: dict,
    customer_id: str = "",
    customer_email: str = "",
    customer_phone: str = "",
) -> dict:
    if provider == "razorpay":
        if amount_paise < 100:
            raise PaymentError("Minimum order amount is 100 paise.", 422)
        if not settings.razorpay_key_id or not settings.razorpay_key_secret:
            raise PaymentError(
                "Razorpay credentials (RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET) are not configured.",
                409,
            )
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    "https://api.razorpay.com/v1/orders",
                    auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
                    json={
                        "amount": amount_paise,
                        "currency": currency,
                        "receipt": receipt[:40],
                        "notes": notes,
                    },
                )
        except httpx.TimeoutException:
            raise PaymentError("Razorpay timed out. Try again.", 504) from None
        except httpx.RequestError:
            raise PaymentError("Unable to reach Razorpay API.", 502) from None
        if not res.is_success:
            raise PaymentError("Razorpay rejected the order request.", 502)
        data = res.json()
        return {
            "provider": "razorpay",
            "order_id": data["id"],
            "amount_paise": int(data["amount"]),
            "currency": data["currency"],
            "key_id": settings.razorpay_key_id,
        }

    if provider == "cashfree":
        if not settings.cashfree_app_id or not settings.cashfree_secret_key:
            raise PaymentError(
                "Cashfree credentials (CASHFREE_APP_ID, CASHFREE_SECRET_KEY) are not configured.",
                409,
            )
        if not re.fullmatch(r"[0-9]{10}", customer_phone):
            raise PaymentError(
                "Enter a 10-digit billing phone number for Cashfree.", 422
            )
        base = (
            "https://api.cashfree.com/pg/orders"
            if settings.cashfree_env == "production"
            else "https://sandbox.cashfree.com/pg/orders"
        )
        try:
            with httpx.Client(timeout=15.0) as client:
                res = client.post(
                    base,
                    headers={
                        "x-client-id": settings.cashfree_app_id,
                        "x-client-secret": settings.cashfree_secret_key,
                        "x-api-version": "2023-08-01",
                    },
                    json={
                        "order_id": receipt[:45],
                        "order_amount": round(amount_paise / 100, 2),
                        "order_currency": currency,
                        "customer_details": {
                            "customer_id": (customer_id or "rp_customer")[:45],
                            "customer_email": customer_email or "billing@example.com",
                            "customer_phone": customer_phone,
                        },
                        "order_meta": {
                            "return_url": settings.origin.rstrip("/") + "/#billing"
                        },
                    },
                )
        except httpx.TimeoutException:
            raise PaymentError("Cashfree timed out. Try again.", 504) from None
        except httpx.RequestError:
            raise PaymentError("Unable to reach Cashfree API.", 502) from None
        if not res.is_success:
            raise PaymentError("Cashfree rejected the order request.", 502)
        data = res.json()
        if not data.get("payment_session_id") or data.get("order_id") != receipt[:45]:
            raise PaymentError("Cashfree returned an incomplete payment session.")
        return {
            "mode": (
                "production" if settings.cashfree_env == "production" else "sandbox"
            ),
            "provider": "cashfree",
            "order_id": data["order_id"],
            "payment_session_id": data.get("payment_session_id", ""),
            "amount_paise": amount_paise,
            "currency": currency,
        }

    raise PaymentError(
        "No payment gateway is configured on the server. Set RAZORPAY_KEY_ID/RAZORPAY_KEY_SECRET or CASHFREE_APP_ID/CASHFREE_SECRET_KEY.",
        409,
    )


def verify_razorpay_checkout(order_id: str, payment_id: str, signature: str) -> bool:
    if not settings.razorpay_key_secret or not signature:
        return False
    expected = hmac.new(
        settings.razorpay_key_secret.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_razorpay_webhook(raw_body: bytes, signature: str | None) -> bool:
    secret = settings.razorpay_webhook_secret
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_cashfree_webhook(
    raw_body: bytes, timestamp: str | None, signature: str | None
) -> bool:
    if not settings.cashfree_secret_key or not timestamp or not signature:
        return False
    payload = timestamp.encode("utf-8") + raw_body
    digest = hmac.new(
        settings.cashfree_secret_key.encode("utf-8"), payload, hashlib.sha256
    ).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature.strip())


def fetch_razorpay_payment(payment_id: str) -> dict:
    if not re.fullmatch(r"pay_[A-Za-z0-9_]+", payment_id):
        raise PaymentError("Invalid payment ID.", 422)
    try:
        response = httpx.get(
            f"https://api.razorpay.com/v1/payments/{payment_id}",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            timeout=10.0,
        )
        response.raise_for_status()
        entity = response.json()
        if not isinstance(entity, dict):
            raise ValueError()
        return entity
    except (httpx.HTTPError, ValueError):
        raise PaymentError(
            "Payment confirmation unavailable. Check billing again shortly."
        ) from None


def refund_razorpay_payment(
    payment_id: str, amount_paise: int | None = None, note: str = ""
) -> dict:
    if not (settings.razorpay_key_id and settings.razorpay_key_secret):
        raise PaymentError("Razorpay is not configured on the server.", 409)
    if not payment_id or not re.fullmatch(r"pay_[A-Za-z0-9_]+", payment_id):
        raise PaymentError("Valid Razorpay payment ID is required for refund.", 422)
    payload: dict = {}
    if amount_paise is not None:
        if amount_paise <= 0:
            raise PaymentError("Refund amount must be positive.", 422)
        payload["amount"] = int(amount_paise)
    if note:
        payload["notes"] = {"reason": note[:250]}
    try:
        response = httpx.post(
            f"https://api.razorpay.com/v1/payments/{payment_id}/refund",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            json=payload,
            timeout=15.0,
        )
        data = response.json()
        if response.status_code >= 400 or not data.get("id"):
            msg = (
                (data.get("error") or {}).get("description")
                if isinstance(data, dict)
                else None
            ) or "Razorpay rejected refund request."
            raise PaymentError(msg, 502)
        return {
            "refund_id": str(data["id"]),
            "status": str(data.get("status", "processed")),
            "amount_paise": int(data.get("amount") or amount_paise or 0),
            "raw": data,
        }
    except PaymentError:
        raise
    except (httpx.HTTPError, ValueError):
        raise PaymentError("Razorpay refund gateway unavailable.", 502) from None


def refund_cashfree_order(
    order_id: str, amount_paise: int, refund_id: str, note: str = ""
) -> dict:
    if not (settings.cashfree_app_id and settings.cashfree_secret_key):
        raise PaymentError("Cashfree is not configured on the server.", 409)
    if not order_id:
        raise PaymentError("Cashfree order ID is required for refund.", 422)
    if amount_paise <= 0:
        raise PaymentError("Refund amount must be positive.", 422)
    base = (
        "https://api.cashfree.com/pg"
        if settings.cashfree_env == "production"
        else "https://sandbox.cashfree.com/pg"
    )
    payload = {
        "refund_amount": round(amount_paise / 100, 2),
        "refund_id": refund_id[:40],
        "refund_note": (note or "Platform admin refund")[:250],
    }
    try:
        response = httpx.post(
            f"{base}/orders/{order_id}/refunds",
            headers={
                "x-client-id": settings.cashfree_app_id,
                "x-client-secret": settings.cashfree_secret_key,
                "x-api-version": "2023-08-01",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=15.0,
        )
        data = response.json()
        if response.status_code >= 400 or not isinstance(data, dict) or not (data.get("cf_refund_id") or data.get("refund_id")):
            msg = (data.get("message") if isinstance(data, dict) else None) or "Cashfree rejected refund request."
            raise PaymentError(msg, 502)
        return {
            "refund_id": str(data.get("cf_refund_id") or data.get("refund_id") or refund_id),
            "status": str(data.get("refund_status") or "PENDING"),
            "amount_paise": int(amount_paise),
            "raw": data,
        }
    except PaymentError:
        raise
    except (httpx.HTTPError, ValueError):
        raise PaymentError("Cashfree refund gateway unavailable.", 502) from None


def issue_provider_refund(
    provider: str,
    order_id: str,
    payment_id: str | None,
    amount_paise: int,
    refund_ref: str,
    note: str = "",
) -> dict:
    prov = (provider or "").lower()
    if prov == "razorpay":
        return refund_razorpay_payment(payment_id or "", amount_paise, note)
    if prov == "cashfree":
        return refund_cashfree_order(order_id, amount_paise, refund_ref, note)
    raise PaymentError(f"Provider '{provider}' does not support gateway refunds.", 409)
