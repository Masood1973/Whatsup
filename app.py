import os
import json
import math
import wave
import zlib
import time
import struct
import random
import asyncio
import hashlib
import sqlite3
from datetime import datetime
import flet as ft
import flet_audio as fta

os.environ["FLET_SECRET_KEY"] = "whatsup_secret_key_123"
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

ONLINE_USERS = set()


def ensure_sound_file(filepath=os.path.join(UPLOAD_DIR, "notify.wav")):
    if os.path.exists(filepath):
        return
    sample_rate = 44100
    duration = 0.25
    freq = 880.0
    with wave.open(filepath, "w") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        for i in range(int(sample_rate * duration)):
            fade = 1.0 - (i / (sample_rate * duration))
            sample = int(32767.0 * 0.5 * fade * math.sin(2.0 * math.pi * freq * i / sample_rate))
            wav_file.writeframes(struct.pack("<h", sample))


def ensure_pwa_assets():
    icons_dir = os.path.join(UPLOAD_DIR, "icons")
    os.makedirs(icons_dir, exist_ok=True)
    manifest_path = os.path.join(UPLOAD_DIR, "manifest.json")
    manifest_data = {
        "name": "Whatsup",
        "short_name": "Whatsup",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#FFFFFF",
        "theme_color": "#25D366",
        "description": "Whatsup Chat App",
        "icons": [
            {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest_data, f, indent=2)

    def create_png(filename, size):
        if os.path.exists(filename):
            return
        raw_rows = []
        cx, cy = size / 2.0, size / 2.0
        r_outer = size * 0.34
        r_inner = size * 0.24
        for y in range(size):
            row = bytearray([0])
            for x in range(size):
                dx, dy = x - cx, y - cy
                dist = (dx * dx + dy * dy) ** 0.5
                is_ring = r_inner <= dist <= r_outer
                is_tail = (
                    (cx - r_outer * 0.95 <= x <= cx - r_outer * 0.35)
                    and (cy + r_outer * 0.35 <= y <= cy + r_outer * 0.95)
                    and (abs((x - (cx - r_outer * 0.95)) - ((cy + r_outer * 0.95) - y)) < size * 0.08)
                )
                is_dot = any(
                    ((x - (cx + off)) ** 2 + (y - cy) ** 2) ** 0.5 <= size * 0.032
                    for off in (-size * 0.11, 0, size * 0.11)
                )
                if is_ring or is_tail or is_dot:
                    row.extend([255, 255, 255, 255])
                else:
                    row.extend([37, 211, 102, 255])
            raw_rows.append(bytes(row))
        raw_data = b"".join(raw_rows)

        def png_chunk(chunk_type, data):
            chunk = chunk_type + data
            return struct.pack(">I", len(data)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
        png_bytes = (
            b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", ihdr)
            + png_chunk(b"IDAT", zlib.compress(raw_data, level=6))
            + png_chunk(b"IEND", b"")
        )
        with open(filename, "wb") as f:
            f.write(png_bytes)

    create_png(os.path.join(UPLOAD_DIR, "favicon.png"), 64)
    create_png(os.path.join(icons_dir, "icon-192.png"), 192)
    create_png(os.path.join(icons_dir, "icon-512.png"), 512)


ensure_sound_file()
ensure_pwa_assets()


def hash_password(password: str) -> str:
    return hashlib.sha256(("whatsup_salt_2026" + password).encode()).hexdigest()


conn = sqlite3.connect("whatsup_v11.db", check_same_thread=False)
conn.execute(
    "CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, reset_code TEXT)"
)
conn.execute(
    "CREATE TABLE IF NOT EXISTS contacts (owner_id TEXT, contact_id TEXT, is_fav INTEGER DEFAULT 0, is_pinned INTEGER DEFAULT 0, PRIMARY KEY (owner_id, contact_id))"
)
conn.execute(
    "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id TEXT, sender_name TEXT, receiver TEXT, text TEXT, file_name TEXT, msg_type TEXT DEFAULT 'text', duration TEXT DEFAULT '', timestamp TEXT, is_read INTEGER DEFAULT 0)"
)
conn.execute(
    "CREATE TABLE IF NOT EXISTS updates (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, user_name TEXT, content TEXT, image_name TEXT, timestamp TEXT)"
)
conn.execute(
    "CREATE TABLE IF NOT EXISTS communities (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT, creator_id TEXT)"
)
conn.execute(
    "CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY AUTOINCREMENT, caller_id TEXT, caller_name TEXT, receiver_id TEXT, receiver_name TEXT, call_type TEXT, status TEXT, timestamp TEXT)"
)
conn.commit()


async def main(page: ft.Page):
    page.title = "Whatsup"
    page.bgcolor = "#FFFFFF"
    page.padding = 0

    prefs = ft.SharedPreferences()
    saved_id = (await prefs.get("user_id") or "").strip()
    saved_name = (await prefs.get("username") or "").strip()

    state = {
        "me_id": saved_id,
        "me_name": saved_name,
        "bottom_tab": 0,
        "chat_filter": "ALL",
        "search_query": "",
        "chat_with_id": None,
        "chat_with_name": None,
        "reload": None,
        "refresh_main": None,
        "set_typing": None,
        "update_chat_status": None,
        "last_typing_sent": 0.0,
        "in_call": False,
        "call_active": False,
        "is_recording": False,
        "record_start": 0.0,
    }

    if state["me_id"]:
        exists = conn.execute("SELECT name FROM users WHERE user_id=?", (state["me_id"],)).fetchone()
        if not exists:
            state["me_id"] = ""
            state["me_name"] = ""
        else:
            state["me_name"] = exists[0]

    def set_online(uid):
        if uid:
            ONLINE_USERS.add(uid)
            page.pubsub.send_all({"type": "presence", "user_id": uid, "online": True})

    def set_offline(uid):
        if uid and uid in ONLINE_USERS:
            ONLINE_USERS.discard(uid)
            page.pubsub.send_all({"type": "presence", "user_id": uid, "online": False})

    page.on_disconnect = lambda e: set_offline(state["me_id"])

    if state["me_id"]:
        set_online(state["me_id"])

    custom_tone_path = os.path.join(UPLOAD_DIR, "custom_tone.mp3")
    initial_tone = "/custom_tone.mp3" if os.path.exists(custom_tone_path) else "/notify.wav"
    notify_sound = fta.Audio(src=initial_tone, autoplay=False, volume=1.0)
    voice_player = fta.Audio(src="/notify.wav", autoplay=False, volume=1.0)
    page.services.extend([notify_sound, voice_player])

    async def play_notify_sound():
        try:
            await notify_sound.play()
        except Exception as err:
            print("Audio error:", err)

    async def play_voice_clip(filename):
        try:
            voice_player.src = f"/{filename}"
            page.update()
            await voice_player.play()
        except Exception as err:
            print("Voice playback error:", err)

    def show_auth(mode="login"):
        page.bgcolor = "#F0F2F5"
        page.floating_action_button = None
        page.navigation_bar = None
        page.appbar = ft.AppBar(
            title=ft.Text("Whatsup", color="#25D366", weight="bold", size=22),
            bgcolor="white",
        )
        status_msg = ft.Text("", color="red", size=12)
        card_content = ft.Column(spacing=12)
        if mode == "login":
           email_in = ft.TextField(
    label="Email Address",
    fill_color=ft.Colors.WHITE,
    filled=True,
    autofocus=True,
)

            pass_in = ft.TextField(label="Password", password=True, can_reveal_password=True, bgcolor="white")

            async def handle_login(e):
                em = email_in.value.strip().lower()
                pw = pass_in.value
                if not em or not pw:
                    status_msg.value = "Please enter both email and password."
                    page.update()
                    return
                row = conn.execute("SELECT user_id, name, password_hash FROM users WHERE email=?", (em,)).fetchone()
                if not row or row[2] != hash_password(pw):
                    status_msg.value = "Invalid email or password."
                    page.update()
                    return
                state["me_id"] = row[0]
                state["me_name"] = row[1]
                await prefs.set("user_id", row[0])
                await prefs.set("username", row[1])
                set_online(row[0])
                show_home()

            pass_in.on_submit = handle_login
            card_content.controls = [
                ft.Text("Welcome to Whatsup", size=20, weight="bold", color="#111B21"),
                email_in,
                pass_in,
                status_msg,
                ft.Button("Login", on_click=handle_login, bgcolor="#25D366", color="white"),
                ft.Row(
                    [
                        ft.TextButton("Forgot Password?", on_click=lambda e: show_auth("forgot")),
                        ft.TextButton("Sign Up", on_click=lambda e: show_auth("signup")),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
            ]

        elif mode == "signup":
            name_in = ft.TextField(label="Display Name", bgcolor="white", autofocus=True)
            id_in = ft.TextField(label="Choose Unique User ID (e.g. tmk101)", bgcolor="white")
            email_in = ft.TextField(label="Email Address", bgcolor="white")
            pass_in = ft.TextField(label="Create Password", password=True, can_reveal_password=True, bgcolor="white")
            confirm_in = ft.TextField(label="Confirm Password", password=True, can_reveal_password=True, bgcolor="white")

            async def handle_signup(e):
                name = name_in.value.strip()
                uid = id_in.value.strip().lower().replace(" ", "")
                em = email_in.value.strip().lower()
                pw = pass_in.value
                cpw = confirm_in.value
                if not all([name, uid, em, pw, cpw]):
                    status_msg.value = "All fields are required."
                    page.update()
                    return
                if "@" not in em or "." not in em:
                    status_msg.value = "Please enter a valid email address."
                    page.update()
                    return
                if len(pw) < 4:
                    status_msg.value = "Password must be at least 4 characters."
                    page.update()
                    return
                if pw != cpw:
                    status_msg.value = "Passwords do not match."
                    page.update()
                    return
                if conn.execute("SELECT 1 FROM users WHERE user_id=?", (uid,)).fetchone():
                    status_msg.value = f"User ID '{uid}' is already taken."
                    page.update()
                    return
                if conn.execute("SELECT 1 FROM users WHERE email=?", (em,)).fetchone():
                    status_msg.value = "This email is already registered."
                    page.update()
                    return
                conn.execute(
                    "INSERT INTO users (user_id, name, email, password_hash) VALUES (?, ?, ?, ?)",
                    (uid, name, em, hash_password(pw)),
                )
                conn.commit()
                state["me_id"] = uid
                state["me_name"] = name
                await prefs.set("user_id", uid)
                await prefs.set("username", name)
                set_online(uid)
                show_home()

            card_content.controls = [
                ft.Text("Create Whatsup Account", size=20, weight="bold", color="#111B21"),
                name_in,
                id_in,
                email_in,
                pass_in,
                confirm_in,
                status_msg,
                ft.Button("Sign Up", on_click=handle_signup, bgcolor="#25D366", color="white"),
                ft.TextButton("Already have an account? Login", on_click=lambda e: show_auth("login")),
            ]

        elif mode == "forgot":
            email_in = ft.TextField(label="Enter Registered Email", bgcolor="white", autofocus=True)

            def handle_forgot(e):
                em = email_in.value.strip().lower()
                row = conn.execute("SELECT user_id FROM users WHERE email=?", (em,)).fetchone()
                if not row:
                    status_msg.color = "red"
                    status_msg.value = "No account found with that email."
                    page.update()
                    return
                code = str(random.randint(100000, 999999))
                conn.execute("UPDATE users SET reset_code=? WHERE email=?", (code, em))
                conn.commit()
                show_auth_reset(em, code)

            card_content.controls = [
                ft.Text("Forgot Password", size=20, weight="bold", color="#111B21"),
                ft.Text("Enter your email to generate a password reset code.", size=13, color="grey"),
                email_in,
                status_msg,
                ft.Button("Get Reset Code", on_click=handle_forgot, bgcolor="#25D366", color="white"),
                ft.TextButton("Back to Login", on_click=lambda e: show_auth("login")),
            ]

        page.controls.clear()
        page.add(ft.Container(content=card_content, padding=20, bgcolor="white", border_radius=12, margin=20))
        page.update()

    def show_auth_reset(email_addr="", demo_code=""):
        page.floating_action_button = None
        page.navigation_bar = None
        page.appbar = ft.AppBar(title=ft.Text("Reset Password", color="#111B21", weight="bold"), bgcolor="white")
        email_in = ft.TextField(label="Email Address", value=email_addr, bgcolor="white")
        code_in = ft.TextField(label="6-Digit Reset Code", bgcolor="white", autofocus=True)
        new_pass_in = ft.TextField(label="New Password", password=True, can_reveal_password=True, bgcolor="white")
        confirm_pass_in = ft.TextField(label="Confirm New Password", password=True, can_reveal_password=True, bgcolor="white")
        status_msg = ft.Text(f"Your Reset Code is: {demo_code}" if demo_code else "", color="#25D366", weight="bold", size=13)

        def handle_reset(e):
            em = email_in.value.strip().lower()
            code = code_in.value.strip()
            npw = new_pass_in.value
            cpw = confirm_pass_in.value
            if not all([em, code, npw, cpw]):
                status_msg.color = "red"
                status_msg.value = "Please fill in all fields."
                page.update()
                return
            if npw != cpw:
                status_msg.color = "red"
                status_msg.value = "New passwords do not match."
                page.update()
                return
            row = conn.execute("SELECT reset_code FROM users WHERE email=?", (em,)).fetchone()
            if not row or not row[0] or row[0] != code:
                status_msg.color = "red"
                status_msg.value = "Invalid reset code or email."
                page.update()
                return
            conn.execute("UPDATE users SET password_hash=?, reset_code=NULL WHERE email=?", (hash_password(npw), em))
            conn.commit()
            show_auth("login")

        page.controls.clear()
        page.add(
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text("Reset Your Password", size=20, weight="bold", color="#111B21"),
                        status_msg,
                        email_in,
                        code_in,
                        new_pass_in,
                        confirm_pass_in,
                        ft.Button("Update Password", on_click=handle_reset, bgcolor="#25D366", color="white"),
                        ft.TextButton("Back to Login", on_click=lambda e: show_auth("login")),
                    ],
                    spacing=12,
                ),
                padding=20,
                bgcolor="white",
                border_radius=12,
                margin=20,
            )
        )
        page.update()

    def start_call(target_id, target_name, call_type="audio", is_caller=True):
        if target_id == "Everyone (Group)":
            return
        state["in_call"] = True
        state["call_active"] = not is_caller
        page.floating_action_button = None
        page.navigation_bar = None
        page.appbar = None

        ts = datetime.now().strftime("%I:%M %p")
        if is_caller:
            conn.execute(
                "INSERT INTO calls (caller_id, caller_name, receiver_id, receiver_name, call_type, status, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (state["me_id"], state["me_name"], target_id, target_name, call_type, "Outgoing", ts),
            )
            conn.commit()
            page.pubsub.send_all(
                {
                    "type": "call_invite",
                    "caller_id": state["me_id"],
                    "caller_name": state["me_name"],
                    "receiver_id": target_id,
                    "call_type": call_type,
                }
            )

        call_status_lbl = ft.Text(
            "Connected • 00:00" if not is_caller else f"Ringing {target_name}...", color="#DCF8C6", size=15
        )
        is_muted = {"val": False}
        cam_on = {"val": (call_type == "video")}

        async def call_timer():
            secs = 0
            while state["in_call"]:
                await asyncio.sleep(1)
                if not state["in_call"]:
                    break
                if state["call_active"]:
                    secs += 1
                    mins, rem = divmod(secs, 60)
                    call_status_lbl.value = f"Connected • {mins:02d}:{rem:02d}"
                    page.update()

        page.run_task(call_timer)

        def end_call(e=None, notify_peer=True):
            state["in_call"] = False
            state["call_active"] = False
            if notify_peer:
                page.pubsub.send_all({"type": "call_end", "from_id": state["me_id"], "to_id": target_id})
            if state["chat_with_id"]:
                show_chat(state["chat_with_id"], state["chat_with_name"])
            else:
                show_home()

        state["end_active_call"] = lambda: end_call(None, False)

        def on_call_accepted():
            state["call_active"] = True
            call_status_lbl.value = "Connected • 00:00"
            page.update()

        state["on_call_accepted"] = on_call_accepted

        mute_btn = ft.IconButton(
            icon=ft.Icons.MIC, icon_color="white", bgcolor="#1F2C34", icon_size=28, tooltip="Mute/Unmute"
        )

        def toggle_mute(e):
            is_muted["val"] = not is_muted["val"]
            mute_btn.icon = ft.Icons.MIC_OFF if is_muted["val"] else ft.Icons.MIC
            mute_btn.bgcolor = "orange" if is_muted["val"] else "#1F2C34"
            page.update()

        mute_btn.on_click = toggle_mute

        cam_btn = ft.IconButton(
            icon=ft.Icons.VIDEOCAM if cam_on["val"] else ft.Icons.VIDEOCAM_OFF,
            icon_color="white",
            bgcolor="#1F2C34",
            icon_size=28,
            visible=(call_type == "video"),
            tooltip="Toggle Camera",
        )

        def toggle_cam(e):
            cam_on["val"] = not cam_on["val"]
            cam_btn.icon = ft.Icons.VIDEOCAM if cam_on["val"] else ft.Icons.VIDEOCAM_OFF
            cam_btn.bgcolor = "#1F2C34" if cam_on["val"] else "grey"
            page.update()

        cam_btn.on_click = toggle_cam

        video_preview = ft.Container(
            content=ft.Column(
                [
                    ft.Icon(ft.Icons.VIDEOCAM if call_type == "video" else ft.Icons.CALL, color="white", size=48),
                    ft.Text(
                        "Camera Feed Active" if call_type == "video" else "End-to-End Encrypted Voice Call",
                        color="white",
                        size=14,
                    ),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor="#1F2C34",
            border_radius=16,
            padding=24,
            width=280,
            height=180,
        )

        page.controls.clear()
        page.add(
            ft.Container(
                content=ft.Column(
                    [
                        ft.Text(f"Whatsup {'Video' if call_type == 'video' else 'Voice'} Call", color="#8696A0", size=14),
                        ft.CircleAvatar(
                            content=ft.Text(target_name[0].upper(), size=34, color="white", weight="bold"),
                            bgcolor="#25D366",
                            radius=42,
                        ),
                        ft.Text(target_name, color="white", size=24, weight="bold"),
                        call_status_lbl,
                        video_preview,
                        ft.Row(
                            [
                                mute_btn,
                                cam_btn,
                                ft.IconButton(
                                    icon=ft.Icons.CALL_END,
                                    icon_color="white",
                                    bgcolor="#EA0038",
                                    icon_size=32,
                                    tooltip="End Call",
                                    on_click=lambda e: end_call(e, True),
                                ),
                            ],
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=24,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_EVENLY,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                ),
                bgcolor="#0B141A",
                expand=True,
                padding=20,
            )
        )
        page.update()

    def show_home():
        page.bgcolor = "#FFFFFF"
        state["chat_with_id"] = None
        state["chat_with_name"] = None
        state["reload"] = None
        state["set_typing"] = None
        state["update_chat_status"] = None
        set_online(state["me_id"])

        async def logout(e):
            set_offline(state["me_id"])
            state["me_id"] = ""
            state["me_name"] = ""
            await prefs.set("user_id", "")
            await prefs.set("username", "")
            show_auth("login")

        def on_tone_uploaded(e):
            if e.progress == 1.0 and e.file_name:
                src_path = os.path.join(UPLOAD_DIR, e.file_name)
                if os.path.exists(src_path):
                    os.replace(src_path, custom_tone_path)
                notify_sound.src = f"/custom_tone.mp3?v={random.randint(1, 999999)}"
                page.update()
                page.run_task(play_notify_sound)

        tone_picker = ft.FilePicker(on_upload=on_tone_uploaded)
        page.services.append(tone_picker)

        async def pick_custom_tone(e):
            files = await tone_picker.pick_files(allow_multiple=False, allowed_extensions=["mp3", "wav", "ogg"])
            if files:
                await tone_picker.upload(
                    [ft.FilePickerUploadFile(name=files[0].name, upload_url=page.get_upload_url(files[0].name, 600))]
                )

        # Quick Camera Snap from top bar
        def on_quick_camera_upload(e):
            if e.progress == 1.0 and e.file_name:
                ts = datetime.now().strftime("%I:%M %p")
                conn.execute(
                    "INSERT INTO updates (user_id, user_name, content, image_name, timestamp) VALUES (?, ?, ?, ?, ?)",
                    (state["me_id"], state["me_name"], "Shared via Camera", e.file_name, ts),
                )
                conn.commit()
                state["bottom_tab"] = 1
                page.navigation_bar.selected_index = 1
                render_active_tab()

        home_cam_picker = ft.FilePicker(on_upload=on_quick_camera_upload)
        page.services.append(home_cam_picker)

        async def open_home_camera(e):
            files = await home_cam_picker.pick_files(
                allow_multiple=False, allowed_extensions=["png", "jpg", "jpeg", "webp"]
            )
            if files:
                await home_cam_picker.upload(
                    [ft.FilePickerUploadFile(name=files[0].name, upload_url=page.get_upload_url(files[0].name, 600))]
                )

        def open_change_password_dialog(e):
            old_pw = ft.TextField(label="Current Password", password=True, can_reveal_password=True)
            new_pw = ft.TextField(label="New Password", password=True, can_reveal_password=True)
            msg_lbl = ft.Text("", color="red", size=12)

            def save_new_pw(ev):
                row = conn.execute("SELECT password_hash FROM users WHERE user_id=?", (state["me_id"],)).fetchone()
                if not row or row[0] != hash_password(old_pw.value):
                    msg_lbl.value = "Current password is incorrect."
                    page.update()
                    return
                if len(new_pw.value) < 4:
                    msg_lbl.value = "New password must be at least 4 characters."
                    page.update()
                    return
                conn.execute("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(new_pw.value), state["me_id"]))
                conn.commit()
                page.pop_dialog()

            pw_dlg = ft.AlertDialog(
                title=ft.Text("Reset Password"),
                content=ft.Column([old_pw, new_pw, msg_lbl], tight=True, spacing=10),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda ev: page.pop_dialog()),
                    ft.Button("Save", on_click=save_new_pw, bgcolor="#25D366", color="white"),
                ],
            )
            page.show_dialog(pw_dlg)

        def open_search_dialog(e=None):
            search_field = ft.TextField(label="Enter User ID to add", autofocus=True)
            status_label = ft.Text("", size=13)
            found_user = {"id": None, "name": None}

            def do_search(ev):
                query_id = search_field.value.strip().lower()
                if not query_id:
                    status_label.value = "Enter an ID first."
                    status_label.color = "red"
                    add_btn.visible = False
                elif query_id == state["me_id"]:
                    status_label.value = "That's your own ID!"
                    status_label.color = "red"
                    add_btn.visible = False
                else:
                    row = conn.execute("SELECT user_id, name FROM users WHERE user_id=?", (query_id,)).fetchone()
                    if row:
                        found_user["id"], found_user["name"] = row[0], row[1]
                        status_label.value = f"Found: {row[1]} (ID: {row[0]})"
                        status_label.color = "green"
                        add_btn.visible = True
                    else:
                        found_user["id"] = None
                        status_label.value = "No user found with that ID."
                        status_label.color = "red"
                        add_btn.visible = False
                page.update()

            def do_add(ev):
                if found_user["id"]:
                    conn.execute(
                        "INSERT OR IGNORE INTO contacts (owner_id, contact_id, is_fav, is_pinned) VALUES (?, ?, 0, 0)",
                        (state["me_id"], found_user["id"]),
                    )
                    conn.commit()
                    page.pop_dialog()
                    render_active_tab()

            add_btn = ft.Button("Start Chat", visible=False, bgcolor="#25D366", color="white", on_click=do_add)
            dlg = ft.AlertDialog(
                title=ft.Text("New Chat by User ID"),
                content=ft.Column([search_field, status_label, add_btn], tight=True, spacing=10),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda ev: page.pop_dialog()),
                    ft.Button("Search", on_click=do_search, bgcolor="#25D366", color="white"),
                ],
            )
            page.show_dialog(dlg)

        def open_new_update_dialog(e=None):
            status_in = ft.TextField(label="Share a status update...", multiline=True, min_lines=2, autofocus=True)

            def post_status(ev):
                txt = status_in.value.strip()
                if txt:
                    ts = datetime.now().strftime("%I:%M %p")
                    conn.execute(
                        "INSERT INTO updates (user_id, user_name, content, image_name, timestamp) VALUES (?, ?, ?, '', ?)",
                        (state["me_id"], state["me_name"], txt, ts),
                    )
                    conn.commit()
                    page.pop_dialog()
                    page.pubsub.send_all({"type": "refresh"})
                    render_active_tab()

            up_dlg = ft.AlertDialog(
                title=ft.Text("New Status Update"),
                content=status_in,
                actions=[
                    ft.TextButton("Cancel", on_click=lambda ev: page.pop_dialog()),
                    ft.Button("Post", on_click=post_status, bgcolor="#25D366", color="white"),
                ],
            )
            page.show_dialog(up_dlg)

        def open_new_community_dialog(e=None):
            cname_in = ft.TextField(label="Community Name", autofocus=True)
            cdesc_in = ft.TextField(label="Description")

            def create_comm(ev):
                cname = cname_in.value.strip()
                cdesc = cdesc_in.value.strip() or "Community Group"
                if cname:
                    conn.execute(
                        "INSERT INTO communities (name, description, creator_id) VALUES (?, ?, ?)",
                        (cname, cdesc, state["me_id"]),
                    )
                    conn.commit()
                    page.pop_dialog()
                    page.pubsub.send_all({"type": "refresh"})
                    render_active_tab()

            cm_dlg = ft.AlertDialog(
                title=ft.Text("New Community"),
                content=ft.Column([cname_in, cdesc_in], tight=True, spacing=10),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda ev: page.pop_dialog()),
                    ft.Button("Create", on_click=create_comm, bgcolor="#25D366", color="white"),
                ],
            )
            page.show_dialog(cm_dlg)

        # WhatsApp-style clean white AppBar with bold green title, Camera, and 3-dot menu
        page.appbar = ft.AppBar(
            title=ft.Text("Whatsup", color="#25D366", weight="bold", size=24),
            bgcolor="white",
            elevation=0,
            actions=[
                ft.IconButton(
                    ft.Icons.CAMERA_ALT_OUTLINED,
                    icon_color="#111B21",
                    tooltip="Camera",
                    on_click=open_home_camera,
                ),
                ft.PopupMenuButton(
                    icon=ft.Icons.MORE_VERT,
                    icon_color="#111B21",
                    items=[
                        ft.PopupMenuItem(text=f"My ID: {state['me_id']} ({state['me_name']})"),
                        ft.PopupMenuItem(text="New group / contact", on_click=open_search_dialog),
                        ft.PopupMenuItem(text="Upload Custom Tone", on_click=pick_custom_tone),
                        ft.PopupMenuItem(
                            text="Test Notification Sound", on_click=lambda e: page.run_task(play_notify_sound)
                        ),
                        ft.PopupMenuItem(text="Reset Password", on_click=open_change_password_dialog),
                        ft.PopupMenuItem(text="Logout", on_click=logout),
                    ],
                ),
            ],
        )

        body_col = ft.Column(expand=True, scroll="auto", spacing=0)

        def on_nav_change(e):
            state["bottom_tab"] = e.control.selected_index
            render_active_tab()

        page.navigation_bar = ft.NavigationBar(
            selected_index=state["bottom_tab"],
            bgcolor="white",
            indicator_color="#D9FDD3",
            on_change=on_nav_change,
            destinations=[
                ft.NavigationBarDestination(icon=ft.Icons.CHAT_OUTLINED, selected_icon=ft.Icons.CHAT, label="Chats"),
                ft.NavigationBarDestination(
                    icon=ft.Icons.UPDATE, selected_icon=ft.Icons.CIRCLE_NOTIFICATIONS, label="Updates"
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.GROUPS_OUTLINED, selected_icon=ft.Icons.GROUPS, label="Communities"
                ),
                ft.NavigationBarDestination(icon=ft.Icons.CALL_OUTLINED, selected_icon=ft.Icons.CALL, label="Calls"),
            ],
        )

        def open_chat(target_id, target_name):
            state["chat_with_id"] = target_id
            state["chat_with_name"] = target_name
            show_chat(target_id, target_name)

        def toggle_pin(contact_id, current_pin):
            new_pin = 0 if current_pin else 1
            conn.execute(
                "UPDATE contacts SET is_pinned=? WHERE owner_id=? AND contact_id=?",
                (new_pin, state["me_id"], contact_id),
            )
            conn.commit()
            render_active_tab()

        def delete_contact(contact_id, contact_name):
            def confirm_del(ev):
                conn.execute("DELETE FROM contacts WHERE owner_id=? AND contact_id=?", (state["me_id"], contact_id))
                conn.commit()
                page.pop_dialog()
                render_active_tab()

            del_dlg = ft.AlertDialog(
                title=ft.Text("Delete Chat"),
                content=ft.Text(f"Remove {contact_name} from your chat list?"),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda ev: page.pop_dialog()),
                    ft.TextButton("Delete", on_click=confirm_del, style=ft.ButtonStyle(color="red")),
                ],
            )
            page.show_dialog(del_dlg)

        def render_active_tab():
            body_col.controls.clear()
            tab = state["bottom_tab"]

            if tab == 0:
                # WhatsApp-style floating green square-rounded button with "+"
                page.floating_action_button = ft.FloatingActionButton(
                    icon=ft.Icons.ADD_COMMENT,
                    bgcolor="#25D366",
                    foreground_color="white",
                    tooltip="New Chat",
                    on_click=open_search_dialog,
                )

                # Rounded Search Bar ("Search or start new chat")
                def on_search_change(e):
                    state["search_query"] = e.control.value.strip().lower()
                    render_active_tab()

                search_bar = ft.Container(
                    content=ft.Row(
                        [
                            ft.Icon(ft.Icons.SEARCH, color="#54656F", size=20),
                            ft.TextField(
                                value=state["search_query"],
                                hint_text="Search or start new chat",
                                border=ft.InputBorder.NONE,
                                text_size=14,
                                expand=True,
                                content_padding=ft.Padding.only(bottom=10),
                                on_change=on_search_change,
                            ),
                        ],
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    bgcolor="#F0F2F5",
                    border_radius=24,
                    padding=ft.Padding.symmetric(horizontal=16, vertical=2),
                    margin=ft.Margin.symmetric(horizontal=14, vertical=6),
                    height=44,
                )
                body_col.controls.append(search_bar)

                # Filter Pills matching WhatsApp screenshot: All | Communities | Unread | People | +
                def set_filter(flt):
                    state["chat_filter"] = flt
                    render_active_tab()

                def filter_chip(label, key):
                    active = state["chat_filter"] == key
                    return ft.Container(
                        content=ft.Text(
                            label,
                            size=13,
                            weight="w500",
                            color="#0A332C" if active else "#54656F",
                        ),
                        bgcolor="#D9FDD3" if active else "#F0F2F5",
                        padding=ft.Padding.symmetric(horizontal=14, vertical=6),
                        border_radius=18,
                        on_click=lambda e, k=key: set_filter(k),
                    )

                plus_chip = ft.Container(
                    content=ft.Text("+", size=15, weight="bold", color="#54656F"),
                    bgcolor="#F0F2F5",
                    padding=ft.Padding.symmetric(horizontal=12, vertical=5),
                    border_radius=18,
                    tooltip="Add Contact by ID",
                    on_click=open_search_dialog,
                )

                body_col.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                filter_chip("All", "ALL"),
                                filter_chip("Communities", "COMMUNITIES"),
                                filter_chip("Unread", "UNREAD"),
                                filter_chip("People", "PEOPLE"),
                                plus_chip,
                            ],
                            scroll="auto",
                            spacing=8,
                        ),
                        padding=ft.Padding.symmetric(horizontal=14, vertical=6),
                    )
                )

                def get_last_message_info(peer_id, is_grp=False):
                    if is_grp:
                        row = conn.execute(
                            "SELECT sender_name, text, file_name, msg_type, duration, timestamp, sender_id, is_read FROM messages WHERE receiver=? ORDER BY id DESC LIMIT 1",
                            (peer_id,),
                        ).fetchone()
                    else:
                        row = conn.execute(
                            "SELECT sender_name, text, file_name, msg_type, duration, timestamp, sender_id, is_read FROM messages WHERE (sender_id=? AND receiver=?) OR (sender_id=? AND receiver=?) ORDER BY id DESC LIMIT 1",
                            (state["me_id"], peer_id, peer_id, state["me_id"]),
                        ).fetchone()
                    if not row:
                        return ("Tap to start chatting", "", False, False, 0)
                    sname, txt, fname, mtype, dur, ts, sid, iread = row
                    is_mine = sid == state["me_id"]
                    if mtype == "voice":
                        preview = f"🎤 Voice message ({dur or '0:05'})"
                    elif mtype == "camera" or fname:
                        ext = os.path.splitext(fname or "")[1].lower()
                        preview = "📷 Photo" if ext in [".png", ".jpg", ".jpeg", ".gif", ".webp"] else f"📎 {fname}"
                    else:
                        preview = txt or ""
                    if is_grp and not is_mine:
                        preview = f"{sname}: {preview}"
                    return (preview, ts, is_mine, iread == 1, 1)

                def whatsapp_chat_row(uid, name, is_grp=False, unread=0, is_online=False, is_pinned=0):
                    preview_txt, last_ts, is_mine, is_read_flag, has_msg = get_last_message_info(uid, is_grp)
                    if not has_msg and is_grp:
                        preview_txt = f"{len(ONLINE_USERS)} online • Tap to message everyone"

                    avatar = ft.CircleAvatar(
                        content=ft.Icon(ft.Icons.GROUPS, color="white", size=24)
                        if is_grp
                        else ft.Text(name[0].upper(), color="white", weight="bold", size=18),
                        bgcolor="#25D366" if is_grp else "#DFE5E7",
                        radius=24,
                    )
                    if not is_grp and is_online:
                        avatar_box = ft.Stack(
                            [
                                avatar,
                                ft.Container(
                                    width=12,
                                    height=12,
                                    bgcolor="#25D366",
                                    border_radius=6,
                                    border=ft.Border.all(2, "white"),
                                    right=0,
                                    bottom=0,
                                ),
                            ],
                            width=48,
                            height=48,
                        )
                    else:
                        avatar_box = avatar

                    sub_controls = []
                    if has_msg and is_mine:
                        tick_str = "✓✓" if (is_read_flag or is_grp) else "✓"
                        tick_col = "#53BDEB" if (is_read_flag and not is_grp) else "#8696A0"
                        sub_controls.append(ft.Text(tick_str, size=12, weight="bold", color=tick_col))
                    sub_controls.append(
                        ft.Text(
                            preview_txt,
                            size=13,
                            color="#111B21" if unread > 0 else "#667781",
                            weight="w600" if unread > 0 else "normal",
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            expand=True,
                        )
                    )

                    right_col_items = [
                        ft.Text(
                            last_ts,
                            size=11,
                            color="#25D366" if unread > 0 else "#667781",
                            weight="bold" if unread > 0 else "normal",
                        )
                    ]
                    bottom_badges = []
                    if is_pinned:
                        bottom_badges.append(ft.Icon(ft.Icons.PUSH_PIN, size=14, color="#8696A0"))
                    if unread > 0:
                        bottom_badges.append(
                            ft.Container(
                                content=ft.Text(str(unread), color="white", size=11, weight="bold"),
                                bgcolor="#25D366",
                                padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                                border_radius=12,
                            )
                        )
                    if bottom_badges:
                        right_col_items.append(ft.Row(bottom_badges, spacing=4, tight=True))

                    row_content = ft.Row(
                        [
                            avatar_box,
                            ft.Column(
                                [
                                    ft.Text(name, size=16, weight="w600", color="#111B21", max_lines=1),
                                    ft.Row(sub_controls, spacing=4),
                                ],
                                spacing=3,
                                expand=True,
                            ),
                            ft.Column(
                                right_col_items,
                                horizontal_alignment=ft.CrossAxisAlignment.END,
                                spacing=4,
                            ),
                        ],
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    )

                    return ft.Container(
                        content=row_content,
                        bgcolor="white",
                        padding=ft.Padding.symmetric(horizontal=16, vertical=10),
                        on_click=lambda e, cid=uid, cname=name: open_chat(cid, cname),
                        on_long_press=(
                            None
                            if is_grp
                            else lambda e, cid=uid, cname=name, pn=is_pinned: show_contact_options(cid, cname, pn)
                        ),
                    )

                def show_contact_options(cid, cname, is_pin):
                    opt_dlg = ft.AlertDialog(
                        title=ft.Text(cname),
                        content=ft.Column(
                            [
                                ft.TextButton(
                                    "Unpin Chat" if is_pin else "Pin Chat",
                                    on_click=lambda e: (page.pop_dialog(), toggle_pin(cid, is_pin)),
                                ),
                                ft.TextButton(
                                    "Audio Call",
                                    on_click=lambda e: (page.pop_dialog(), start_call(cid, cname, "audio", True)),
                                ),
                                ft.TextButton(
                                    "Video Call",
                                    on_click=lambda e: (page.pop_dialog(), start_call(cid, cname, "video", True)),
                                ),
                                ft.TextButton(
                                    "Delete Chat",
                                    style=ft.ButtonStyle(color="red"),
                                    on_click=lambda e: (page.pop_dialog(), delete_contact(cid, cname)),
                                ),
                            ],
                            tight=True,
                        ),
                    )
                    page.show_dialog(opt_dlg)

                flt = state["chat_filter"]
                q = state["search_query"]
                shown_any = False

                if flt in ("ALL", "COMMUNITIES"):
                    if not q or "everyone" in q or "group" in q:
                        body_col.controls.append(
                            whatsapp_chat_row("Everyone (Group)", "Everyone (Group)", True, 0, False, 1)
                        )
                        shown_any = True

                if flt != "COMMUNITIES":
                    rows = conn.execute(
                        "SELECT u.user_id, u.name, c.is_fav, c.is_pinned FROM contacts c JOIN users u ON c.contact_id = u.user_id WHERE c.owner_id = ? ORDER BY c.is_pinned DESC, u.name ASC",
                        (state["me_id"],),
                    ).fetchall()

                    for r in rows:
                        if q and q not in r[1].lower() and q not in r[0].lower():
                            continue
                        unread_cnt = conn.execute(
                            "SELECT COUNT(*) FROM messages WHERE sender_id=? AND receiver=? AND is_read=0",
                            (r[0], state["me_id"]),
                        ).fetchone()[0]
                        if flt == "UNREAD" and unread_cnt == 0:
                            continue
                        is_on = r[0] in ONLINE_USERS
                        body_col.controls.append(whatsapp_chat_row(r[0], r[1], False, unread_cnt, is_on, r[3]))
                        shown_any = True

                if not shown_any:
                    body_col.controls.append(
                        ft.Container(
                            content=ft.Row(
                                [ft.Text("No matching chats found.", color="#667781", size=14)],
                                alignment=ft.MainAxisAlignment.CENTER,
                            ),
                            padding=30,
                        )
                    )

            elif tab == 1:
                page.floating_action_button = ft.FloatingActionButton(
                    icon=ft.Icons.EDIT,
                    bgcolor="#25D366",
                    foreground_color="white",
                    tooltip="Post Status Update",
                    on_click=open_new_update_dialog,
                )
                body_col.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.Stack(
                                    [
                                        ft.CircleAvatar(
                                            content=ft.Text(state["me_name"][0].upper(), color="white", weight="bold"),
                                            bgcolor="#DFE5E7",
                                            radius=24,
                                        ),
                                        ft.Container(
                                            content=ft.Icon(ft.Icons.ADD, color="white", size=14),
                                            bgcolor="#25D366",
                                            border_radius=10,
                                            width=20,
                                            height=20,
                                            right=0,
                                            bottom=0,
                                        ),
                                    ],
                                    width=48,
                                    height=48,
                                ),
                                ft.Column(
                                    [
                                        ft.Text("My status", weight="w600", size=16, color="#111B21"),
                                        ft.Text("Tap to add status update", size=13, color="#667781"),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                                ft.IconButton(
                                    ft.Icons.CAMERA_ALT,
                                    icon_color="#25D366",
                                    tooltip="Camera Status",
                                    on_click=open_home_camera,
                                ),
                            ],
                            spacing=12,
                        ),
                        bgcolor="white",
                        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                        on_click=open_new_update_dialog,
                    )
                )
                updates = conn.execute(
                    "SELECT user_name, content, image_name, timestamp FROM updates ORDER BY id DESC LIMIT 30"
                ).fetchall()
                if not updates:
                    body_col.controls.append(
                        ft.Container(
                            content=ft.Row(
                                [ft.Text("No status updates yet.", color="#667781", size=13)],
                                alignment=ft.MainAxisAlignment.CENTER,
                            ),
                            padding=24,
                        )
                    )
                else:
                    for u in updates:
                        card_items = [
                            ft.Row(
                                [
                                    ft.Text(u[0], weight="w600", size=15, color="#111B21"),
                                    ft.Text(u[3], size=12, color="#667781"),
                                ],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            ),
                            ft.Text(u[1], size=14, color="#111B21"),
                        ]
                        if u[2]:
                            card_items.append(ft.Image(src=f"/{u[2]}", width=240, border_radius=10))
                        body_col.controls.append(
                            ft.Container(
                                content=ft.Column(card_items, spacing=6),
                                bgcolor="#F7F8FA",
                                padding=14,
                                margin=ft.Margin.symmetric(horizontal=14, vertical=6),
                                border_radius=12,
                            )
                        )

            elif tab == 2:
                page.floating_action_button = ft.FloatingActionButton(
                    icon=ft.Icons.GROUP_ADD,
                    bgcolor="#25D366",
                    foreground_color="white",
                    tooltip="New Community",
                    on_click=open_new_community_dialog,
                )
                body_col.controls.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.CircleAvatar(content=ft.Icon(ft.Icons.GROUPS, color="white"), bgcolor="#25D366", radius=24),
                                ft.Column(
                                    [
                                        ft.Text("Everyone (Global Community)", weight="w600", size=16, color="#111B21"),
                                        ft.Text("Open community chat for all members", size=13, color="#667781"),
                                    ],
                                    spacing=2,
                                    expand=True,
                                ),
                            ],
                            spacing=12,
                        ),
                        bgcolor="white",
                        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                        on_click=lambda e: open_chat("Everyone (Group)", "Everyone (Group)"),
                    )
                )
                comms = conn.execute("SELECT id, name, description FROM communities ORDER BY id DESC").fetchall()
                for cm in comms:
                    comm_room_id = f"community_{cm[0]}"
                    body_col.controls.append(
                        ft.Container(
                            content=ft.Row(
                                [
                                    ft.CircleAvatar(
                                        content=ft.Text(cm[1][0].upper(), color="white", weight="bold"),
                                        bgcolor="#00A884",
                                        radius=24,
                                    ),
                                    ft.Column(
                                        [
                                            ft.Text(cm[1], weight="w600", size=16, color="#111B21"),
                                            ft.Text(cm[2], size=13, color="#667781"),
                                        ],
                                        spacing=2,
                                        expand=True,
                                    ),
                                ],
                                spacing=12,
                            ),
                            bgcolor="white",
                            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
                            on_click=lambda e, rid=comm_room_id, rname=cm[1]: open_chat(rid, rname),
                        )
                    )

            elif tab == 3:
                page.floating_action_button = None
                call_rows = conn.execute(
                    "SELECT caller_id, caller_name, receiver_id, receiver_name, call_type, status, timestamp FROM calls WHERE caller_id=? OR receiver_id=? ORDER BY id DESC LIMIT 30",
                    (state["me_id"], state["me_id"]),
                ).fetchall()
                if not call_rows:
                    body_col.controls.append(
                        ft.Container(
                            content=ft.Row(
                                [ft.Text("No recent calls.", color="#667781", size=14)],
                                alignment=ft.MainAxisAlignment.CENTER,
                            ),
                            padding=24,
                        )
                    )
                else:
                    for cr in call_rows:
                        is_out = cr[0] == state["me_id"]
                        peer_id = cr[2] if is_out else cr[0]
                        peer_name = cr[3] if is_out else cr[1]
                        ctype = cr[4]
                        direction = "Outgoing" if is_out else "Incoming"
                        body_col.controls.append(
                            ft.Container(
                                content=ft.Row(
                                    [
                                        ft.CircleAvatar(
                                            content=ft.Text(peer_name[0].upper(), color="white", weight="bold"),
                                            bgcolor="#25D366",
                                            radius=22,
                                        ),
                                        ft.Column(
                                            [
                                                ft.Text(peer_name, weight="w600", size=16, color="#111B21"),
                                                ft.Text(f"{direction} {ctype} • {cr[6]}", size=13, color="#667781"),
                                            ],
                                            spacing=2,
                                            expand=True,
                                        ),
                                        ft.IconButton(
                                            icon=ft.Icons.VIDEOCAM if ctype == "video" else ft.Icons.CALL,
                                            icon_color="#25D366",
                                            tooltip="Call Again",
                                            on_click=lambda e, pid=peer_id, pname=peer_name, ct=ctype: start_call(
                                                pid, pname, ct, True
                                            ),
                                        ),
                                    ],
                                    spacing=12,
                                ),
                                bgcolor="white",
                                padding=ft.Padding.symmetric(horizontal=16, vertical=10),
                            )
                        )

            page.update()

        state["refresh_main"] = render_active_tab
        page.controls.clear()
        page.add(body_col)
        render_active_tab()

    def show_chat(target_id, target_name):
        page.bgcolor = "#EFEAE2"
        page.floating_action_button = None
        page.navigation_bar = None
        state["refresh_main"] = None
        chat_history = ft.Column(expand=True, scroll="auto", spacing=6)
        is_group = target_id == "Everyone (Group)" or target_id.startswith("community_")

        def mark_read_and_notify():
            if not is_group:
                cur = conn.execute(
                    "UPDATE messages SET is_read=1 WHERE sender_id=? AND receiver=? AND is_read=0",
                    (target_id, state["me_id"]),
                )
                conn.commit()
                if cur.rowcount > 0:
                    page.pubsub.send_all({"type": "read_receipt", "reader_id": state["me_id"], "sender_id": target_id})

        mark_read_and_notify()

        def clear_chat(e):
            if is_group:
                conn.execute("DELETE FROM messages WHERE receiver=?", (target_id,))
            else:
                conn.execute(
                    "DELETE FROM messages WHERE (sender_id=? AND receiver=?) OR (sender_id=? AND receiver=?)",
                    (state["me_id"], target_id, target_id, state["me_id"]),
                )
            conn.commit()
            page.pubsub.send_all({"type": "refresh"})

        def get_base_status():
            if is_group:
                return f"{len(ONLINE_USERS)} online"
            return "online" if target_id in ONLINE_USERS else "tap here for contact info"

        status_text = ft.Text(get_base_status(), color="#667781", size=12)

        def update_chat_status():
            if not status_text.value.endswith("typing..."):
                status_text.value = get_base_status()
                status_text.color = "#25D366" if target_id in ONLINE_USERS else "#667781"
                page.update()

        state["update_chat_status"] = update_chat_status
        typing_state = {"expires": 0.0}

        async def show_typing_indicator(typer_name):
            typing_state["expires"] = time.time() + 2.5
            status_text.value = f"{typer_name} is typing..." if is_group else "typing..."
            status_text.color = "#25D366"
            page.update()
            await asyncio.sleep(2.6)
            if time.time() >= typing_state["expires"]:
                status_text.value = get_base_status()
                status_text.color = "#667781"
                page.update()

        state["set_typing"] = show_typing_indicator

        appbar_actions = []
        if not is_group:
            appbar_actions.extend(
                [
                    ft.IconButton(
                        ft.Icons.VIDEOCAM_OUTLINED,
                        icon_color="#111B21",
                        tooltip="Video Call",
                        on_click=lambda e: start_call(target_id, target_name, "video", True),
                    ),
                    ft.IconButton(
                        ft.Icons.CALL_OUTLINED,
                        icon_color="#111B21",
                        tooltip="Audio Call",
                        on_click=lambda e: start_call(target_id, target_name, "audio", True),
                    ),
                ]
            )
        appbar_actions.append(
            ft.PopupMenuButton(
                icon=ft.Icons.MORE_VERT,
                icon_color="#111B21",
                items=[ft.PopupMenuItem(text="Clear chat", on_click=clear_chat)],
            )
        )

        page.appbar = ft.AppBar(
            leading=ft.IconButton(ft.Icons.ARROW_BACK, icon_color="#111B21", on_click=lambda e: show_home()),
            title=ft.Row(
                [
                    ft.CircleAvatar(
                        content=ft.Text(target_name[0].upper(), color="white", weight="bold"),
                        bgcolor="#25D366",
                        radius=18,
                    ),
                    ft.Column(
                        [
                            ft.Text(target_name, color="#111B21", weight="w600", size=16),
                            status_text,
                        ],
                        spacing=0,
                    ),
                ],
                spacing=10,
            ),
            bgcolor="white",
            actions=appbar_actions,
        )

        send_or_mic_btn = ft.IconButton(
            icon=ft.Icons.MIC,
            icon_color="white",
            bgcolor="#25D366",
            tooltip="Send Voice Message",
        )

        def on_msg_typing(e):
            has_text = bool(new_msg.value.strip())
            send_or_mic_btn.icon = ft.Icons.SEND if has_text else ft.Icons.MIC
            now = time.time()
            if now - state["last_typing_sent"] > 1.5 and has_text:
                state["last_typing_sent"] = now
                page.pubsub.send_all(
                    {
                        "type": "typing",
                        "sender_id": state["me_id"],
                        "sender_name": state["me_name"],
                        "receiver": target_id,
                    }
                )
            page.update()

        new_msg = ft.TextField(
            hint_text="Message",
            expand=True,
            border=ft.InputBorder.NONE,
            text_size=15,
            on_change=on_msg_typing,
        )

        def bubble(sender_id, sender_name, text, fname, msg_type, duration, ts, is_read):
            is_me = sender_id == state["me_id"]
            items = (
                [ft.Text(f"{sender_name}", size=12, weight="bold", color="#00A884")]
                if (is_group and not is_me)
                else []
            )

            if msg_type == "voice" and fname:
                dur_label = duration or "0:06"
                items.append(
                    ft.Container(
                        content=ft.Row(
                            [
                                ft.IconButton(
                                    icon=ft.Icons.PLAY_ARROW_ROUNDED,
                                    icon_color="white",
                                    bgcolor="#25D366",
                                    icon_size=22,
                                    on_click=lambda e, f=fname: page.run_task(play_voice_clip, f),
                                ),
                                ft.Column(
                                    [
                                        ft.Container(height=4, width=130, bgcolor="#8696A0", border_radius=2),
                                        ft.Text(f"Voice message ({dur_label})", size=11, color="#54656F"),
                                    ],
                                    spacing=4,
                                ),
                                ft.Icon(ft.Icons.MIC, color="#25D366", size=18),
                            ],
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        padding=4,
                    )
                )
            elif fname:
                ext = os.path.splitext(fname)[1].lower()
                if ext in [".png", ".jpg", ".jpeg", ".gif", ".webp"]:
                    items.append(ft.Image(src=f"/{fname}", width=220, border_radius=8))
                else:
                    items.append(ft.Button(f"Download {fname}", on_click=lambda e, f=fname: page.launch_url(f"/{f}")))

            if text:
                items.append(ft.Text(text, color="#111B21", size=14))

            footer_controls = [ft.Text(ts, size=10, color="#667781")]
            if is_me:
                tick_str = "✓✓" if (is_read == 1 or is_group) else "✓"
                tick_color = "#53BDEB" if (is_read == 1 and not is_group) else "#667781"
                footer_controls.append(ft.Text(tick_str, size=11, weight="bold", color=tick_color))

            items.append(ft.Row(footer_controls, alignment=ft.MainAxisAlignment.END, spacing=4, tight=True))
            return ft.Container(
                content=ft.Row(
                    [
                        ft.Container(
                            content=ft.Column(items, spacing=4, tight=True),
                            bgcolor="#D9FDD3" if is_me else "white",
                            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                            border_radius=12,
                            width=265,
                        )
                    ],
                    alignment=ft.MainAxisAlignment.END if is_me else ft.MainAxisAlignment.START,
                ),
                padding=ft.Padding.symmetric(horizontal=10),
            )

        def load_msgs():
            mark_read_and_notify()
            chat_history.controls.clear()
            if is_group:
                rows = conn.execute(
                    "SELECT sender_id, sender_name, text, file_name, msg_type, duration, timestamp, is_read FROM messages WHERE receiver=? ORDER BY id ASC",
                    (target_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT sender_id, sender_name, text, file_name, msg_type, duration, timestamp, is_read FROM messages WHERE (sender_id=? AND receiver=?) OR (sender_id=? AND receiver=?) ORDER BY id ASC",
                    (state["me_id"], target_id, target_id, state["me_id"]),
                ).fetchall()
            for r in rows:
                chat_history.controls.append(bubble(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]))
            page.update()

        def send_data(text, fname="", msg_type="text", duration=""):
            ts = datetime.now().strftime("%I:%M %p")
            conn.execute(
                "INSERT INTO messages (sender_id, sender_name, receiver, text, file_name, msg_type, duration, timestamp, is_read) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (state["me_id"], state["me_name"], target_id, text, fname, msg_type, duration, ts),
            )
            conn.commit()
            page.pubsub.send_all({"type": "new_msg", "sender_id": state["me_id"], "receiver": target_id})

        # File Attachment Picker
        fp = ft.FilePicker(on_upload=lambda e: send_data("", e.file_name, "file") if e.progress == 1.0 else None)
        # Camera Photo Picker
        cam_fp = ft.FilePicker(on_upload=lambda e: send_data("", e.file_name, "camera") if e.progress == 1.0 else None)
        # Voice Audio File Picker (fallback when uploading recorded voice clip)
        voice_fp = ft.FilePicker(
            on_upload=lambda e: send_data("", e.file_name, "voice", "0:10") if e.progress == 1.0 else None
        )
        page.services.extend([fp, cam_fp, voice_fp])

        async def pick_file(e):
            files = await fp.pick_files(allow_multiple=False)
            if files:
                await fp.upload([ft.FilePickerUploadFile(name=files[0].name, upload_url=page.get_upload_url(files[0].name, 600))])

        async def open_chat_camera(e):
            files = await cam_fp.pick_files(
                allow_multiple=False, allowed_extensions=["png", "jpg", "jpeg", "webp"]
            )
            if files:
                await cam_fp.upload(
                    [ft.FilePickerUploadFile(name=files[0].name, upload_url=page.get_upload_url(files[0].name, 600))]
                )

        # Voice Message Dialog (Record simulation or upload audio clip)
        def open_voice_dialog():
            rec_seconds = {"val": 0, "running": True}
            timer_lbl = ft.Text("0:00", size=28, weight="bold", color="#EA0038")
            status_lbl = ft.Text("Recording voice note...", size=13, color="#54656F")

            async def tick_rec():
                while rec_seconds["running"]:
                    await asyncio.sleep(1)
                    if not rec_seconds["running"]:
                        break
                    rec_seconds["val"] += 1
                    m, s = divmod(rec_seconds["val"], 60)
                    timer_lbl.value = f"{m}:{s:02d}"
                    page.update()

            page.run_task(tick_rec)

            def cancel_voice(ev):
                rec_seconds["running"] = False
                page.pop_dialog()

            def send_recorded_voice(ev):
                rec_seconds["running"] = False
                dur_str = timer_lbl.value if rec_seconds["val"] > 0 else "0:03"
                clip_name = f"voice_{int(time.time())}.wav"
                clip_path = os.path.join(UPLOAD_DIR, clip_name)
                ensure_sound_file(clip_path)
                page.pop_dialog()
                send_data("", clip_name, "voice", dur_str)

            async def upload_audio_clip(ev):
                rec_seconds["running"] = False
                page.pop_dialog()
                files = await voice_fp.pick_files(
                    allow_multiple=False, allowed_extensions=["mp3", "wav", "ogg", "m4a"]
                )
                if files:
                    await voice_fp.upload(
                        [ft.FilePickerUploadFile(name=files[0].name, upload_url=page.get_upload_url(files[0].name, 600))]
                    )

            v_dlg = ft.AlertDialog(
                title=ft.Row([ft.Icon(ft.Icons.MIC, color="#EA0038"), ft.Text("Voice Message")]),
                content=ft.Column(
                    [
                        status_lbl,
                        timer_lbl,
                        ft.TextButton("Or upload an audio file...", on_click=upload_audio_clip),
                    ],
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=10,
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=cancel_voice, style=ft.ButtonStyle(color="red")),
                    ft.Button("Send Voice", on_click=send_recorded_voice, bgcolor="#25D366", color="white"),
                ],
            )
            page.show_dialog(v_dlg)

        def send_or_voice_click(e):
            if new_msg.value.strip():
                send_data(new_msg.value.strip(), "", "text")
                new_msg.value = ""
                send_or_mic_btn.icon = ft.Icons.MIC
                page.update()
            else:
                open_voice_dialog()

        new_msg.on_submit = send_or_voice_click
        send_or_mic_btn.on_click = send_or_voice_click

        # WhatsApp bottom input bar: [ Attach | Message | Camera ] + [ Mic/Send ]
        input_pill = ft.Container(
            content=ft.Row(
                [
                    ft.IconButton(ft.Icons.ATTACH_FILE, icon_color="#54656F", tooltip="Attach File", on_click=pick_file),
                    new_msg,
                    ft.IconButton(
                        ft.Icons.CAMERA_ALT, icon_color="#54656F", tooltip="Camera", on_click=open_chat_camera
                    ),
                ],
                spacing=2,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            bgcolor="white",
            border_radius=24,
            padding=ft.Padding.symmetric(horizontal=6),
            expand=True,
        )

        bottom_bar = ft.Container(
            content=ft.Row([input_pill, send_or_mic_btn], spacing=8),
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
        )

        state["reload"] = load_msgs
        load_msgs()
        page.controls.clear()
        page.add(chat_history, bottom_bar)
        page.update()

    def on_pub(msg):
        if not state["me_id"]:
            return
        mtype = msg.get("type")

        if mtype == "new_msg":
            sender = msg.get("sender_id")
            receiver = msg.get("receiver")
            if sender != state["me_id"] and (
                receiver == state["me_id"] or receiver == "Everyone (Group)" or receiver.startswith("community_")
            ):
                page.run_task(play_notify_sound)
            if state["chat_with_id"] and state["reload"]:
                state["reload"]()
            elif state["refresh_main"]:
                state["refresh_main"]()

        elif mtype == "typing":
            sender = msg.get("sender_id")
            receiver = msg.get("receiver")
            if sender != state["me_id"] and state["set_typing"]:
                if (receiver == state["me_id"] and state["chat_with_id"] == sender) or (
                    receiver == state["chat_with_id"]
                    and (receiver == "Everyone (Group)" or receiver.startswith("community_"))
                ):
                    page.run_task(state["set_typing"], msg.get("sender_name", "Someone"))

        elif mtype == "read_receipt":
            if msg.get("sender_id") == state["me_id"] and state["chat_with_id"] == msg.get("reader_id") and state["reload"]:
                state["reload"]()

        elif mtype == "presence":
            if state["refresh_main"]:
                state["refresh_main"]()
            elif state["update_chat_status"]:
                state["update_chat_status"]()

        elif mtype == "call_invite":
            if msg.get("receiver_id") == state["me_id"] and not state["in_call"]:
                caller_id = msg.get("caller_id")
                caller_name = msg.get("caller_name")
                ctype = msg.get("call_type", "audio")
                page.run_task(play_notify_sound)

                def accept_call(ev):
                    page.pop_dialog()
                    page.pubsub.send_all({"type": "call_accept", "from_id": state["me_id"], "to_id": caller_id})
                    start_call(caller_id, caller_name, ctype, False)

                def decline_call(ev):
                    page.pop_dialog()
                    page.pubsub.send_all({"type": "call_end", "from_id": state["me_id"], "to_id": caller_id})

                inc_dlg = ft.AlertDialog(
                    title=ft.Text(f"Incoming {'Video' if ctype == 'video' else 'Audio'} Call"),
                    content=ft.Text(f"{caller_name} ({caller_id}) is calling you..."),
                    actions=[
                        ft.TextButton("Decline", on_click=decline_call, style=ft.ButtonStyle(color="red")),
                        ft.Button("Accept", on_click=accept_call, bgcolor="#25D366", color="white"),
                    ],
                )
                page.show_dialog(inc_dlg)

        elif mtype == "call_accept":
            if msg.get("to_id") == state["me_id"] and state["in_call"] and state.get("on_call_accepted"):
                state["on_call_accepted"]()

        elif mtype == "call_end":
            if msg.get("to_id") == state["me_id"] and state["in_call"] and state.get("end_active_call"):
                state["end_active_call"]()

        elif mtype == "refresh":
            if state["chat_with_id"] and state["reload"]:
                state["reload"]()
            elif state["refresh_main"]:
                state["refresh_main"]()

    page.pubsub.subscribe(on_pub)
    show_home() if (state["me_id"] and state["me_name"]) else show_auth("login")


port = int(os.environ.get("PORT", 8550))
ft.run(
    main,
    view=None if "PORT" in os.environ else ft.AppView.WEB_BROWSER,
    host="0.0.0.0",
    port=port,
    upload_dir=UPLOAD_DIR,
    assets_dir=UPLOAD_DIR,
)