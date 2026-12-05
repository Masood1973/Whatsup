import eventlet
eventlet.monkey_patch()

import os
import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, request, jsonify
from flask_socketio import SocketIO, emit, join_room
import cloudinary
import cloudinary.uploader

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'secret_2026')
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

cloudinary.config(
    cloud_name=os.environ.get('CLOUDINARY_CLOUD_NAME'),
    api_key=os.environ.get('CLOUDINARY_API_KEY'),
    api_secret=os.environ.get('CLOUDINARY_API_SECRET'),
    secure=True
)

DATABASE_URL = os.environ.get('DATABASE_URL')

def get_db():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS users_auth (phone VARCHAR(30) PRIMARY KEY, name VARCHAR(100) NOT NULL, password VARCHAR(100) NOT NULL);")
    cur.execute("CREATE TABLE IF NOT EXISTS messages (id SERIAL PRIMARY KEY, sender VARCHAR(30) NOT NULL, receiver VARCHAR(30) NOT NULL, msg_type VARCHAR(20) NOT NULL, content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);")
    conn.commit()
    cur.close()
    conn.close()

try:
    if DATABASE_URL:
        init_db()
except Exception as e:
    print("DB Error:", e)

@app.route('/api/signup', methods=['POST'])
def signup():
    try:
        data = request.json
        phone = data.get('phone', '').strip()
        name = data.get('name', '').strip()
        password = data.get('password', '').strip()
        if not phone or not name or not password:
            return jsonify({'error': 'Naam, Number aur Password teeno likhein!'}), 400
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT phone FROM users_auth WHERE phone = %s;", (phone,))
        if cur.fetchone():
            cur.close()
            conn.close()
            return jsonify({'error': 'Yeh number pehle se registered hai! Sign In karein.'}), 400
        cur.execute("INSERT INTO users_auth (phone, name, password) VALUES (%s, %s, %s);", (phone, name, password))
        conn.commit()
        cur.close()
        conn.close()
        return jsonify({'success': True, 'message': 'Account ban gaya! Ab Sign In karein.'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/signin', methods=['POST'])
def signin():
    try:
        data = request.json
        phone = data.get('phone', '').strip()
        password = data.get('password', '').strip()
        if not phone or not password:
            return jsonify({'error': 'Mobile Number aur Password likhein!'}), 400
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT phone, name, password FROM users_auth WHERE phone = %s;", (phone,))
        user = cur.fetchone()
        if not user or user['password'] != password:
            cur.close()
            conn.close()
            return jsonify({'error': 'Mobile Number ya Password ghalat hai!'}), 401
        cur.execute("SELECT phone, name FROM users_auth WHERE phone != %s;", (phone,))
        users = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify({'user': {'phone': user['phone'], 'name': user['name']}, 'contacts': users})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/contacts/<phone>')
def get_contacts(phone):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT phone, name FROM users_auth WHERE phone != %s;", (phone,))
    users = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify(users)

@app.route('/api/messages/<user1>/<user2>')
def get_messages(user1, user2):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, sender, receiver, msg_type, content, TO_CHAR(created_at, 'HH24:MI') as time FROM messages WHERE (sender = %s AND receiver = %s) OR (sender = %s AND receiver = %s) ORDER BY id ASC;", (user1, user2, user2, user1))
    msgs = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify(msgs)

@app.route('/api/upload', methods=['POST'])
def upload_media():
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    resource_type = request.form.get('type', 'auto')
    try:
        res = cloudinary.uploader.upload(file, resource_type=resource_type)
        return jsonify({'url': res['secure_url']})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@socketio.on('join')
def on_join(data):
    join_room(data['phone'])

@socketio.on('send_message')
def handle_message(data):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("INSERT INTO messages (sender, receiver, msg_type, content) VALUES (%s, %s, %s, %s) RETURNING TO_CHAR(created_at, 'HH24:MI') as time;", (data['sender'], data['receiver'], data['msg_type'], data['content']))
    time_str = cur.fetchone()['time']
    conn.commit()
    cur.close()
    conn.close()
    payload = {'sender': data['sender'], 'receiver': data['receiver'], 'msg_type': data['msg_type'], 'content': data['content'], 'time': time_str}
    emit('receive_message', payload, room=data['receiver'])
    emit('receive_message', payload, room=data['sender'])

@socketio.on('call_invite')
def handle_call(data):
    emit('incoming_call', data, room=data['receiver'])


HTML_CODE = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>My WhatsApp</title>
<script src="https://cloudflare.com"></script>
<script src="https://unpkg.com"></script>
<style>
*{box-sizing:border-box;margin:0;padding:0;font-family:sans-serif}
body{background:#111b21;color:#e9edef;height:100vh;display:flex;justify-content:center;align-items:center}
#auth-screen{background:#202c33;padding:30px;border-radius:12px;width:90%;max-width:400px;text-align:center}
#auth-screen h2{color:#00a884;margin-bottom:15px}
.tabs{display:flex;margin-bottom:15px;border-radius:8px;overflow:hidden;background:#111b21}
.tab{flex:1;padding:12px;cursor:pointer;font-weight:bold;color:#8696a0;border:none;background:#111b21}
.tab.active{background:#00a884;color:#111b21}
input{width:100%;padding:12px;margin:8px 0;border-radius:8px;border:none;background:#2a3942;color:#fff;font-size:16px}
.main-btn{width:100%;padding:12px;background:#00a884;color:#111b21;font-weight:bold;border:none;border-radius:8px;cursor:pointer;font-size:16px;margin-top:10px}
#app-screen{display:none;width:100%;height:100vh;max-width:1200px;background:#0b141a;overflow:hidden}
.sidebar{width:35%;max-width:350px;background:#111b21;border-right:1px solid #2a3942;display:flex;flex-direction:column}
.sidebar-header{background:#202c33;padding:15px;display:flex;justify-content:space-between;align-items:center}
.contact-list{flex:1;overflow-y:auto}
.contact-item{padding:15px;border-bottom:1px solid #202c33;cursor:pointer;display:flex;align-items:center;gap:12px}
.contact-item:hover{background:#2a3942}
.avatar{width:45px;height:45px;border-radius:50%;background:#00a884;color:#111b21;display:flex;justify-content:center;align-items:center;font-weight:bold}
.chat-area{flex:1;display:flex;flex-direction:column;background:#0b141a}
.chat-header{background:#202c33;padding:12px 20px;display:flex;justify-content:space-between;align-items:center}
.icon-btn{background:#2a3942;color:#e9edef;border:none;padding:8px 12px;border-radius:8px;cursor:pointer;width:auto;margin:0}
.messages-box{flex:1;padding:20px;overflow-y:auto;display:flex;flex-direction:column;gap:10px}
.msg{max-width:70%;padding:10px 14px;border-radius:10px;font-size:15px;word-wrap:break-word}
.msg.sent{align-self:flex-end;background:#005c4b}
.msg.received{align-self:flex-start;background:#202c33}
.msg-time{font-size:11px;color:#8696a0;text-align:right;margin-top:4px}
.msg img{max-width:250px;border-radius:8px;display:block;margin-bottom:5px}
.download-link{display:inline-block;background:rgba(0,0,0,0.3);color:#53bdeb;padding:4px 8px;border-radius:5px;text-decoration:none;font-size:12px}
.input-bar{background:#202c33;padding:10px 15px;display:flex;gap:10px;align-items:center}
.input-bar input[type="text"]{margin:0;flex:1}
#zego-container{display:none;position:fixed;top:0;left:0;width:100vw;height:100vh;background:#000;z-index:1000}
#incoming-call-banner{display:none;position:fixed;top:20px;right:20px;background:#202c33;border:2px solid #00a884;padding:20px;border-radius:12px;z-index:999}
@media(max-width:768px){.sidebar{width:100%;max-width:none}.chat-area{display:none;width:100%}.chat-area.mobile-active{display:flex}.sidebar.mobile-hidden{display:none}}
</style>
</head>
<body>
<div id="auth-screen">
<h2>💬 My WhatsApp</h2>
<div class="tabs">
<button type="button" class="tab active" id="tab-signin" onclick="showTab('in')">Sign In</button>
<button type="button" class="tab" id="tab-signup" onclick="showTab('up')">Sign Up</button>
</div>
<div id="signin-form">
<input type="text" id="in-phone" placeholder="Mobile Number">
<input type="password" id="in-pass" placeholder="Password">
<button type="button" class="main-btn" id="signin-btn" onclick="handleSignIn()">Sign In</button>
</div>
<div id="signup-form" style="display:none">
<input type="text" id="up-name" placeholder="Apna Poora Naam">
<input type="text" id="up-phone" placeholder="Mobile Number">
<input type="password" id="up-pass" placeholder="Naya Password Banayein">
<button type="button" class="main-btn" id="signup-btn" onclick="handleSignUp()">Create Account (Sign Up)</button>
</div>
</div>
<div id="app-screen">
<div class="sidebar" id="sidebar">
<div class="sidebar-header"><h3 id="display-my-name">Chats</h3><button type="button" class="icon-btn" onclick="refreshContacts()">🔄</button></div>
<div class="contact-list" id="contact-list"></div>
</div>
<div class="chat-area" id="chat-area">
<div class="chat-header">
<div style="display:flex;align-items:center;gap:10px"><button type="button" class="icon-btn" onclick="backToContacts()">⬅️</button><h3 id="chat-with-name">Select Contact</h3></div>
<div id="call-controls" style="display:none;gap:10px"><button type="button" class="icon-btn" onclick="startCall(false)">📞 Audio</button><button type="button" class="icon-btn" onclick="startCall(true)">📹 Video</button></div>
</div>
<div class="messages-box" id="messages-box"></div>
<div class="input-bar" id="input-bar" style="display:none">
<input type="file" id="photo-input" accept="image/*" style="display:none" onchange="uploadPhoto()">
<button type="button" class="icon-btn" onclick="document.getElementById('photo-input').click()">📷</button>
<button type="button" class="icon-btn" id="mic-btn" onclick="toggleRecording()">🎤</button>
<span id="recording-status" style="color:#ff5252;display:none">🔴 Rec...</span>
<input type="text" id="msg-input" placeholder="Type a message..." onkeypress="if(event.key==='Enter') sendText()">
<button type="button" class="icon-btn" onclick="sendText()">➤</button>
</div>
</div>
</div>
<div id="incoming-call-banner">
<h4 id="caller-text" style="margin-bottom:10px">Incoming Call...</h4>
<div style="display:flex;gap:10px"><button type="button" class="main-btn" onclick="acceptCall()">Accept</button><button type="button" class="main-btn" style="background:#ff5252;color:#fff" onclick="declineCall()">Decline</button></div>
</div>
<div id="zego-container"></div>
<script>
var socket = (typeof io !== 'undefined') ? io() : null;
var currentUser = null;
var activeContact = null;
var mediaRecorder = null;
var audioChunks = new Array();
var isRecording = false;
var incomingCallData = null;
var ZEGO_APP_ID = Number("ZEGO_ID_PLACEHOLDER") || 0;
var ZEGO_SERVER_SECRET = "ZEGO_SEC_PLACEHOLDER";

function showTab(mode) {
    if (mode === 'in') {
        document.getElementById('tab-signin').classList.add('active');
        document.getElementById('tab-signup').classList.remove('active');
        document.getElementById('signin-form').style.display = 'block';
        document.getElementById('signup-form').style.display = 'none';
    } else {
        document.getElementById('tab-signup').classList.add('active');
        document.getElementById('tab-signin').classList.remove('active');
        document.getElementById('signup-form').style.display = 'block';
        document.getElementById('signin-form').style.display = 'none';
    }
}

async function handleSignUp() {
    var name = document.getElementById('up-name').value.trim();
    var phone = document.getElementById('up-phone').value.trim();
    var password = document.getElementById('up-pass').value.trim();
    if (!name || !phone || !password) return alert("Naam, Number aur Password teeno likhein!");
    var btn = document.getElementById('signup-btn');
    btn.innerText = "Creating...";
    btn.disabled = true;
    try {
        var res = await fetch('/api/signup', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({name:name, phone:phone, password:password})});
        var data = await res.json();
        btn.innerText = "Create Account (Sign Up)";
        btn.disabled = false;
        if (!res.ok || data.error) return alert(data.error || "Sign Up Error");
        alert(data.message);
        document.getElementById('in-phone').value = phone;
        showTab('in');
    } catch (e) {
        alert("Error: " + e.message);
        btn.innerText = "Create Account (Sign Up)";
        btn.disabled = false;
    }
}

async function handleSignIn() {
    var phone = document.getElementById('in-phone').value.trim();
    var password = document.getElementById('in-pass').value.trim();
    if (!phone || !password) return alert("Mobile Number aur Password likhein!");
    var btn = document.getElementById('signin-btn');
    btn.innerText = "Signing In...";
    btn.disabled = true;
    try {
        var res = await fetch('/api/signin', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({phone:phone, password:password})});
        var data = await res.json();
        if (!res.ok || data.error) {
            alert(data.error || "Sign In Error");
            btn.innerText = "Sign In";
            btn.disabled = false;
            return;
        }
        currentUser = data.user;
        document.getElementById('display-my-name').innerText = currentUser.name;
        document.getElementById('auth-screen').style.display = 'none';
        document.getElementById('app-screen').style.display = 'flex';
        if (socket) socket.emit('join', {phone: currentUser.phone});
        renderContacts(data.contacts);
    } catch (e) {
        alert("Error: " + e.message);
        btn.innerText = "Sign In";
        btn.disabled = false;
    }
}

async function refreshContacts() {
    if (!currentUser) return;
    var res = await fetch('/api/contacts/' + currentUser.phone);
    renderContacts(await res.json());
}

function renderContacts(contacts) {
    var list = document.getElementById('contact-list');
    list.innerHTML = '';
    if (!contacts || contacts.length === 0) {
        list.innerHTML = '<p style="padding:20px;color:#8696a0">Koi aur user nahi mila. Doosre mobile se Sign Up karein!</p>';
        return;
    }
    contacts.forEach(function(c) {
        var div = document.createElement('div');
        div.className = 'contact-item';
        div.innerHTML = '<div class="avatar">' + c.name.charAt(0).toUpperCase() + '</div><div><strong>' + c.name + '</strong><br><small style="color:#8696a0">' + c.phone + '</small></div>';
        div.onclick = function() { openChat(c); };
        list.appendChild(div);
    });
}

async function openChat(contact) {
    activeContact = contact;
    document.getElementById('chat-with-name').innerText = contact.name;
    document.getElementById('call-controls').style.display = 'flex';
    document.getElementById('input-bar').style.display = 'flex';
    document.getElementById('sidebar').classList.add('mobile-hidden');
    document.getElementById('chat-area').classList.add('mobile-active');
    var res = await fetch('/api/messages/' + currentUser.phone + '/' + contact.phone);
    var msgs = await res.json();
    var box = document.getElementById('messages-box');
    box.innerHTML = '';
    msgs.forEach(appendMessage);
}

function backToContacts() {
    document.getElementById('sidebar').classList.remove('mobile-hidden');
    document.getElementById('chat-area').classList.remove('mobile-active');
}

function appendMessage(msg) {
    if (!activeContact || (msg.sender !== activeContact.phone && msg.receiver !== activeContact.phone)) return;
    var box = document.getElementById('messages-box');
    var div = document.createElement('div');
    div.className = 'msg ' + (msg.sender === currentUser.phone ? 'sent' : 'received');
    var bodyHtml = '';
    if (msg.msg_type === 'text') bodyHtml = '<div>' + msg.content + '</div>';
    else if (msg.msg_type === 'image') bodyHtml = '<img src="' + msg.content + '"><a href="' + msg.content.replace('/upload/','/upload/fl_attachment/') + '" target="_blank" class="download-link">⬇️ Download Photo</a>';
    else if (msg.msg_type === 'audio') bodyHtml = '<audio controls src="' + msg.content + '" style="max-width:220px"></audio>';
    div.innerHTML = bodyHtml + '<div class="msg-time">' + (msg.time || 'Now') + '</div>';
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
}

if (socket) {
    socket.on('receive_message', appendMessage);
    socket.on('incoming_call', function(data) {
        incomingCallData = data;
        document.getElementById('caller-text').innerText = '📞 ' + data.sender_name + ' (' + (data.isVideo ? 'Video' : 'Audio') + ' Call)';
        document.getElementById('incoming-call-banner').style.display = 'block';
    });
}

function sendText() {
    var input = document.getElementById('msg-input');
    if (!input.value.trim() || !activeContact || !socket) return;
    socket.emit('send_message', {sender:currentUser.phone, receiver:activeContact.phone, msg_type:'text', content:input.value.trim()});
    input.value = '';
}

async function uploadPhoto() {
    var fi = document.getElementById('photo-input');
    if (!fi.files.length || !activeContact) return;
    var fd = new FormData();
    fd.append('file', fi.files.item(0));
    fd.append('type', 'image');
    var res = await fetch('/api/upload', {method:'POST', body:fd});
    var data = await res.json();
    if (data.url && socket) socket.emit('send_message', {sender:currentUser.phone, receiver:activeContact.phone, msg_type:'image', content:data.url});
    else alert("Upload fail: " + (data.error || "Check Cloudinary"));
    fi.value = '';
}

async function toggleRecording() {
    var btn = document.getElementById('mic-btn');
    var st = document.getElementById('recording-status');
    if (!isRecording) {
        try {
            var stream = await navigator.mediaDevices.getUserMedia({audio:true});
            mediaRecorder = new MediaRecorder(stream);
            audioChunks = new Array();
            mediaRecorder.ondataavailable = function(e) { audioChunks.push(e.data); };
            mediaRecorder.onstop = async function() {
                var fd = new FormData();
                fd.append('file', new Blob(audioChunks, {type:'audio/webm'}), 'voice.webm');
                fd.append('type', 'video');
                var res = await fetch('/api/upload', {method:'POST', body:fd});
                var data = await res.json();
                if (data.url && socket) socket.emit('send_message', {sender:currentUser.phone, receiver:activeContact.phone, msg_type:'audio', content:data.url});
            };
            mediaRecorder.start();
            isRecording = true;
            btn.innerText = '⏹️';
            st.style.display = 'inline';
        } catch (e) { alert("Mic permission allow karein!"); }
    } else {
        mediaRecorder.stop();
        isRecording = false;
        btn.innerText = '🎤';
        st.style.display = 'none';
    }
}

function startCall(isVideo) {
    if (!activeContact || !socket) return;
    var roomID = (currentUser.phone < activeContact.phone) ? (currentUser.phone + '_' + activeContact.phone) : (activeContact.phone + '_' + currentUser.phone);
    socket.emit('call_invite', {sender:currentUser.phone, sender_name:currentUser.name, receiver:activeContact.phone, roomID:roomID, isVideo:isVideo});
    joinZegoRoom(roomID, isVideo);
}

function acceptCall() {
    document.getElementById('incoming-call-banner').style.display = 'none';
    if (incomingCallData) joinZegoRoom(incomingCallData.roomID, incomingCallData.isVideo);
}

function declineCall() {
    document.getElementById('incoming-call-banner').style.display = 'none';
    incomingCallData = null;
}

function joinZegoRoom(roomID, isVideo) {
    if (typeof ZegoUIKitPrebuilt === 'undefined') return alert("ZegoCloud SDK load nahi hua!");
    var c = document.getElementById('zego-container');
    c.style.display = 'block';
    var token = ZegoUIKitPrebuilt.generateKitTokenForTest(ZEGO_APP_ID, ZEGO_SERVER_SECRET, roomID, currentUser.phone, currentUser.name);
    var zp = ZegoUIKitPrebuilt.create(token);
    zp.joinRoom({container:c, scenario:{mode:ZegoUIKitPrebuilt.OneONoneCall}, turnOnCameraWhenJoining:isVideo, turnOnMicrophoneWhenJoining:true, showMyCameraToggleButton:isVideo, onLeaveRoom:function(){c.style.display='none';c.innerHTML='';}});
}
</script>
</body>
</html>"""
@app.route('/')
def index():
    z_id = os.environ.get('ZEGO_APP_ID', '0')
    z_sec = os.environ.get('ZEGO_SERVER_SECRET', '')
    return HTML_CODE.replace('ZEGO_ID_PLACEHOLDER', str(z_id)).replace('ZEGO_SEC_PLACEHOLDER', str(z_sec))
