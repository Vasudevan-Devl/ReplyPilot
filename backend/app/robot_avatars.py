"""Approved server-side registry of 3D AI robot avatars for ReplyPilot widgets."""

from typing import Any

DEFAULT_AVATAR_ID = "nova"
DEFAULT_AVATAR_SETTINGS: dict[str, Any] = {
    "size": "medium",
    "idle_animation": True,
    "background": "gradient",
}

# Adding a new robot avatar requires only adding an entry here and placing
# matching <id>.glb and <id>.png files in frontend/assets/robots/.
ROBOT_AVATARS: tuple[dict[str, str], ...] = (
    {
        "id": "nova",
        "name": "Nova",
        "personality": "Friendly white and cyan robot with expressive glowing eyes and futuristic halo.",
        "badge": "Friendly & Helpful",
        "accent": "#06b6d4",
        "preview_bg": "linear-gradient(135deg, #eef2ff 0%, #cffafe 100%)",
        "model_url": "/assets/robots/nova.glb",
        "poster_url": "/assets/robots/nova.png",
        "format": "glb",
        "asset_status": "starter_procedural_glb",
    },
    {
        "id": "pixel",
        "name": "Pixel",
        "personality": "Futuristic blue and purple droid built for modern tech and SaaS support.",
        "badge": "Futuristic Tech",
        "accent": "#7c3aed",
        "preview_bg": "linear-gradient(135deg, #dbeafe 0%, #ede9fe 100%)",
        "model_url": "/assets/robots/pixel.glb",
        "poster_url": "/assets/robots/pixel.png",
        "format": "glb",
        "asset_status": "starter_procedural_glb",
    },
    {
        "id": "buddy",
        "name": "Buddy",
        "personality": "Cute, approachable assistant with warm rounded curves and welcoming charm.",
        "badge": "Warm & Cute",
        "accent": "#f97316",
        "preview_bg": "linear-gradient(135deg, #ffedd5 0%, #fef3c7 100%)",
        "model_url": "/assets/robots/buddy.glb",
        "poster_url": "/assets/robots/buddy.png",
        "format": "glb",
        "asset_status": "starter_procedural_glb",
    },
    {
        "id": "atlas",
        "name": "Atlas",
        "personality": "Premium obsidian and gold executive robot designed for concierge experiences.",
        "badge": "Executive Pro",
        "accent": "#f59e0b",
        "preview_bg": "linear-gradient(135deg, #e2e8f0 0%, #cbd5e1 100%)",
        "model_url": "/assets/robots/atlas.glb",
        "poster_url": "/assets/robots/atlas.png",
        "format": "glb",
        "asset_status": "starter_procedural_glb",
    },
)

_AVATAR_BY_ID: dict[str, dict[str, str]] = {item["id"]: item for item in ROBOT_AVATARS}


def is_valid_avatar(avatar_id: str | None) -> bool:
    return isinstance(avatar_id, str) and avatar_id in _AVATAR_BY_ID


def list_avatars() -> list[dict[str, str]]:
    return [dict(item) for item in ROBOT_AVATARS]


def get_avatar(avatar_id: str | None) -> dict[str, str]:
    if is_valid_avatar(avatar_id):
        return dict(_AVATAR_BY_ID[avatar_id])  # type: ignore[index]
    return dict(_AVATAR_BY_ID[DEFAULT_AVATAR_ID])


def public_avatar_config(widget) -> dict[str, Any]:
    cfg = widget.config or {}
    aset = widget.avatar_settings or {}
    raw_id = getattr(widget, "avatar_id", None) or cfg.get("avatar_id")
    avatar = get_avatar(raw_id)
    size = aset.get("size") or cfg.get("avatar_size") or DEFAULT_AVATAR_SETTINGS["size"]
    if size not in ("small", "medium", "large"):
        size = "medium"
    idle = (
        aset["idle_animation"]
        if "idle_animation" in aset
        else cfg.get("avatar_idle_animation", DEFAULT_AVATAR_SETTINGS["idle_animation"])
    )
    bg = (
        aset.get("background")
        or cfg.get("avatar_background")
        or DEFAULT_AVATAR_SETTINGS["background"]
    )
    if bg not in ("gradient", "solid", "transparent"):
        bg = "gradient"
    return {
        "id": avatar["id"],
        "name": avatar["name"],
        "model_url": avatar["model_url"],
        "poster_url": avatar["poster_url"],
        "accent": avatar["accent"],
        "size": size,
        "idle_animation": bool(idle),
        "background": bg,
    }
