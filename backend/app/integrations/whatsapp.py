"""Official Meta WhatsApp Cloud API client."""

import httpx
from ..config import settings


class MetaAPIError(Exception):
    def __init__(self, detail: str, status: int = 502, code: int | None = None):
        super().__init__(detail)
        self.detail = detail
        self.status = status
        self.code = code


def _base_url() -> str:
    version = (settings.meta_graph_version or "v21.0").strip("/")
    return f"https://graph.facebook.com/{version}"


def _parse_error(response: httpx.Response, fallback: str) -> MetaAPIError:
    code = None
    message = fallback
    try:
        data = response.json()
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            code = err.get("code")
            raw_msg = err.get("message")
            if isinstance(raw_msg, str) and raw_msg.strip():
                message = raw_msg.strip()[:240]
    except ValueError:
        pass
    if response.status_code == 429 or code in (4, 17, 80007, 130429, 131056):
        return MetaAPIError(
            "WhatsApp rate limit reached. Wait before retrying.", 429, code
        )
    if response.status_code in (401, 403) or code == 190:
        return MetaAPIError(
            "Meta rejected the WhatsApp access token or permissions.", 401, code
        )
    if response.status_code == 400:
        return MetaAPIError(f"WhatsApp API rejected the request: {message}", 422, code)
    return MetaAPIError(f"WhatsApp API error: {message}", 502, code)


def _request(method: str, path: str, **kwargs) -> dict:
    url = _base_url() + "/" + path.lstrip("/")
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.request(method, url, **kwargs)
    except httpx.TimeoutException:
        raise MetaAPIError("WhatsApp API timed out. Try again.", 504) from None
    except httpx.RequestError:
        raise MetaAPIError("Unable to reach Meta Graph API.", 502) from None
    if not response.is_success:
        raise _parse_error(response, "WhatsApp request failed.")
    try:
        return response.json()
    except ValueError:
        return {}


def exchange_code(code: str, redirect_uri: str | None = None) -> str:
    if not settings.meta_app_id or not settings.meta_app_secret:
        raise MetaAPIError(
            "META_APP_ID and META_APP_SECRET are required for OAuth code exchange.",
            409,
        )
    params = {
        "client_id": settings.meta_app_id,
        "client_secret": settings.meta_app_secret,
        "code": code,
    }
    if redirect_uri:
        params["redirect_uri"] = redirect_uri
    data = _request("GET", "/oauth/access_token", params=params)
    token = data.get("access_token")
    if not token:
        raise MetaAPIError("Meta OAuth did not return an access token.", 502)
    return token


def verify_phone_number(phone_number_id: str, access_token: str) -> dict:
    data = _request(
        "GET",
        f"/{phone_number_id}",
        params={"fields": "id,display_phone_number,verified_name,quality_rating"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if str(data.get("id", "")) != str(phone_number_id):
        raise MetaAPIError("Verified phone number ID did not match.", 502)
    return {
        "id": str(data["id"]),
        "display_phone_number": data.get("display_phone_number") or str(phone_number_id),
        "verified_name": data.get("verified_name") or "",
        "quality_rating": data.get("quality_rating") or "",
    }


def send_text_message(
    phone_number_id: str, access_token: str, to: str, body: str
) -> str:
    data = _request(
        "POST",
        f"/{phone_number_id}/messages",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        },
    )
    messages = data.get("messages") or []
    if not messages or not messages[0].get("id"):
        raise MetaAPIError("Meta did not return a WhatsApp message ID.", 502)
    return str(messages[0]["id"])


def send_template_message(
    phone_number_id: str,
    access_token: str,
    to: str,
    template_name: str,
    language_code: str = "en_US",
    components: list | None = None,
) -> str:
    template = {
        "name": template_name,
        "language": {"code": language_code},
    }
    if components:
        template["components"] = components
    data = _request(
        "POST",
        f"/{phone_number_id}/messages",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "template",
            "template": template,
        },
    )
    messages = data.get("messages") or []
    if not messages or not messages[0].get("id"):
        raise MetaAPIError("Meta did not return a WhatsApp template message ID.", 502)
    return str(messages[0]["id"])


def mark_read(phone_number_id: str, access_token: str, message_id: str) -> None:
    try:
        _request(
            "POST",
            f"/{phone_number_id}/messages",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": message_id,
            },
        )
    except MetaAPIError:
        pass
