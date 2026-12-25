from sqlalchemy.orm import Session
from backend.app.models import Member, User
from backend.app.widget_models import Widget
from backend.app.billing import Subscription, Plan
from backend.app.robot_avatars import ROBOT_AVATARS
from .test_api import client, signup, a, b, creds

site = "http://localhost:8126"
root = "/api/v1/channels/website"
public = "/api/v1/chat/"


def test_robot_avatar_selection_validation_persistence_and_isolation(client):
    signup(client)
    bid_a = client.post(b, json={"name": "Business A"}).json()["id"]
    params_a = {"business_id": bid_a}

    # Unauthenticated request rejected
    saved_cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get(root + "/avatars", params=params_a).status_code == 401
    assert client.put(root, params=params_a, json={"avatar_id": "pixel"}).status_code == 401
    client.cookies.update(saved_cookies)

    # Registry endpoint lists all avatars cleanly
    reg = client.get(root + "/avatars", params=params_a)
    assert reg.status_code == 200
    assert [x["id"] for x in reg.json()["avatars"]] == [x["id"] for x in ROBOT_AVATARS]

    # Default avatar on initial widget read
    initial = client.get(root, params=params_a).json()
    assert initial["options"]["avatar_id"] == "nova"
    assert initial["robot_avatar"]["id"] == "nova"

    # Reject unknown / arbitrary external model identifiers
    bad_custom = client.put(
        root,
        params=params_a,
        json={"enabled": True, "origins": [site], "avatar_id": "https://evil.example/bot.glb"},
    )
    assert bad_custom.status_code == 422

    bad_unknown = client.put(
        root,
        params=params_a,
        json={"enabled": True, "origins": [site], "avatar_id": "unknown-bot"},
    )
    assert bad_unknown.status_code == 422

    # Save and verify each approved avatar + appearance combination
    for av_id, sz, bg, pos, idle in [
        ("nova", "small", "gradient", "right", True),
        ("pixel", "medium", "solid", "left", False),
        ("buddy", "large", "transparent", "right", True),
        ("atlas", "large", "solid", "left", False),
    ]:
        up = client.put(
            root,
            params=params_a,
            json={
                "enabled": True,
                "origins": [site],
                "title": f"{av_id.title()} Desk",
                "avatar_id": av_id,
                "avatar_size": sz,
                "avatar_idle_animation": idle,
                "avatar_background": bg,
                "position": pos,
                "show_welcome_bubble": True,
                "welcome_bubble_text": f"Hello from {av_id}!",
            },
        )
        assert up.status_code == 200, up.text
        data = up.json()
        assert data["options"]["avatar_id"] == av_id
        assert data["options"]["avatar_size"] == sz
        assert data["options"]["avatar_idle_animation"] is idle
        assert data["options"]["avatar_background"] == bg
        assert data["robot_avatar"]["model_url"] == f"/assets/robots/{av_id}.glb"
        assert data["robot_avatar"]["poster_url"] == f"/assets/robots/{av_id}.png"

        # Verify persisted DB columns directly
        with Session(client.db) as db:
            w = db.query(Widget).filter_by(business_id=bid_a).one()
            assert w.avatar_id == av_id
            assert w.avatar_settings == {
                "size": sz,
                "idle_animation": idle,
                "background": bg,
            }

        # Verify public widget config returns only safe approved fields
        pub = client.post(
            public + "config",
            params={"bot_id": data["bot_id"]},
            json={},
            headers={"Origin": site},
        )
        assert pub.status_code == 200
        ra = pub.json()["robot_avatar"]
        assert ra["id"] == av_id
        assert ra["size"] == sz
        assert ra["idle_animation"] is idle
        assert ra["background"] == bg
        assert ra["model_url"] == f"/assets/robots/{av_id}.glb"
        assert pub.json()["position"] == pos
        assert pub.json()["welcome_bubble_text"] == f"Hello from {av_id}!"

    # Tenant B remains isolated and maintains its own avatar ("pixel")
    client.post(a + "register", json={**creds, "email": "tenantb_avatar@example.org"})
    bid_b = client.post(b, json={"name": "Business B"}).json()["id"]
    assert client.put(root, params=params_a, json={"enabled": True, "origins": [site], "avatar_id": "nova"}).status_code == 404

    res_b = client.put(
        root,
        params={"business_id": bid_b},
        json={"enabled": True, "origins": [site], "avatar_id": "pixel", "avatar_size": "small"},
    )
    assert res_b.status_code == 200
    pub_b = client.post(
        public + "config",
        params={"bot_id": res_b.json()["bot_id"]},
        json={},
        headers={"Origin": site},
    ).json()
    assert pub_b["robot_avatar"]["id"] == "pixel" and pub_b["robot_avatar"]["size"] == "small"

    # Support agent inside Business B cannot modify widget settings (owner/admin only via ai.scope -> check ai.scope role)
    client.post(a + "register", json={**creds, "email": "agent_avatar@example.org"})
    agent_id = client.get(a + "me").json()["id"]
    with Session(client.db) as db:
        db.add(Member(user_id=agent_id, business_id=bid_b, role="agent"))
        db.commit()
    assert (
        client.put(
            root,
            params={"business_id": bid_b},
            json={"enabled": True, "origins": [site], "avatar_id": "nova"},
        ).status_code
        == 403
    )
