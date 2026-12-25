"""Official Meta Instagram Messaging API client for Professional accounts."""

import httpx
from .whatsapp import MetaAPIError
from ..config import settings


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
    if response.status_code == 429 or code in (4, 17, 32, 613):
        return MetaAPIError(
            "Instagram messaging rate limit reached. Wait before retrying.", 429, code
        )
    if response.status_code in (401, 403) or code == 190:
        return MetaAPIError(
            "Meta rejected the Instagram access token or permissions.", 401, code
        )
    if response.status_code == 400:
        return MetaAPIError(f"Instagram API rejected the request: {message}", 422, code)
    return MetaAPIError(f"Instagram API error: {message}", 502, code)


def _request(method: str, path: str, **kwargs) -> dict:
    url = _base_url() + "/" + path.lstrip("/")
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.request(method, url, **kwargs)
    except httpx.TimeoutException:
        raise MetaAPIError("Instagram API timed out. Try again.", 504) from None
    except httpx.RequestError:
        raise MetaAPIError("Unable to reach Meta Graph API.", 502) from None
    if not response.is_success:
        raise _parse_error(response, "Instagram request failed.")
    try:
        return response.json()
    except ValueError:
        return {}


def verify_account(ig_account_id: str, access_token: str) -> dict:
    data = _request(
        "GET",
        f"/{ig_account_id}",
        params={"fields": "id,username,name"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if str(data.get("id", "")) != str(ig_account_id):
        raise MetaAPIError("Verified Instagram Professional account ID did not match.", 502)
    account_type = str(data.get("account_type") or "").upper()
    if account_type == "PERSONAL":
        raise MetaAPIError(
            "Personal Instagram accounts are not supported. Switch to an Instagram Professional (Business or Creator) account.",
            422,
        )
    username = (data.get("username") or "").lstrip("@")
    return {
        "id": str(data["id"]),
        "username": username,
        "name": data.get("name") or username or str(data["id"]),
    }


def send_dm(
    page_or_ig_id: str, access_token: str, recipient_id: str, text: str
) -> str:
    data = _request(
        "POST",
        f"/{page_or_ig_id}/messages",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "recipient": {"id": recipient_id},
            "message": {"text": text},
            "messaging_type": "RESPONSE",
        },
    )
    msg_id = data.get("message_id")
    if not msg_id:
        raise MetaAPIError("Meta did not return an Instagram message ID.", 502)
    return str(msg_id)
