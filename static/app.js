var socket = (typeof io !== 'undefined') ? io() : null;
var currentUser = null;
var activeContact = null;
var mediaRecorder = null;
var audioChunks = new Array();
var isRecording = false;
var incomingCallData = null;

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
        var res = await fetch('/api/signup', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name: name, phone: phone, password: password})
        });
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
        var res = await fetch('/api/signin', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({phone: phone, password: password})
        });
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
        var av = document.createElement('div');
        av.className = 'avatar';
        av.innerText = c.name.charAt(0).toUpperCase();
        var info = document.createElement('div');
        info.innerText = c.name + ' (' + c.phone + ')';
        div.appendChild(av);
        div.appendChild(info);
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

function appendMessage(msg) {
    if (!activeContact || (msg.sender !== activeContact.phone && msg.receiver !== activeContact.phone)) return;
    var box = document.getElementById('messages-box');
    var div = document.createElement('div');
    div.className = 'msg ' + (msg.sender === currentUser.phone ? 'sent' : 'received');
    if (msg.msg_type === 'text') {
        var txt = document.createElement('div');
        txt.innerText = msg.content;
        div.appendChild(txt);
    } else if (msg.msg_type === 'image') {
        var img = document.createElement('img');
        img.src = msg.content;
        var dl = document.createElement('a');
        dl.href = msg.content.replace('/upload/', '/upload/fl_attachment/');
        dl.target = '_blank';
        dl.className = 'download-link';
        dl.innerText = '⬇️ Download Photo';
        div.appendChild(img);
        div.appendChild(dl);
    } else if (msg.msg_type === 'audio') {
        var aud = document.createElement('audio');
        aud.controls = true;
        aud.src = msg.content;
        aud.style.maxWidth = '220px';
        div.appendChild(aud);
    }
    var tm = document.createElement('div');
    tm.className = 'msg-time';
    tm.innerText = msg.time || 'Now';
    div.appendChild(tm);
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
    socket.emit('send_message', {sender: currentUser.phone, receiver: activeContact.phone, msg_type: 'text', content: input.value.trim()});
    input.value = '';
}

async function uploadPhoto() {
    var fi = document.getElementById('photo-input');
    if (!fi.files.length || !activeContact) return;
    var fd = new FormData();
    fd.append('file', fi.files.item(0));
    fd.append('type', 'image');
    var res = await fetch('/api/upload', {method: 'POST', body: fd});
    var data = await res.json();
    if (data.url && socket) socket.emit('send_message', {sender: currentUser.phone, receiver: activeContact.phone, msg_type: 'image', content: data.url});
    else alert("Upload fail: " + (data.error || "Check Cloudinary"));
    fi.value = '';
}

async function toggleRecording() {
    var btn = document.getElementById('mic-btn');
    var st = document.getElementById('recording-status');
    if (!isRecording) {
        try {
            var stream = await navigator.mediaDevices.getUserMedia({audio: true});
            mediaRecorder = new MediaRecorder(stream);
            audioChunks = new Array();
            mediaRecorder.ondataavailable = function(e) { audioChunks.push(e.data); };
            mediaRecorder.onstop = async function() {
                var fd = new FormData();
                fd.append('file', new Blob(audioChunks, {type: 'audio/webm'}), 'voice.webm');
                fd.append('type', 'video');
                var res = await fetch('/api/upload', {method: 'POST', body: fd});
                var data = await res.json();
                if (data.url && socket) socket.emit('send_message', {sender: currentUser.phone, receiver: activeContact.phone, msg_type: 'audio', content: data.url});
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
    var roomID = (currentUser.phone < activeContact.phone) ? (currentUser.phone + "_" + activeContact.phone) : (activeContact.phone + "_" + currentUser.phone);
    socket.emit('call_invite', {sender: currentUser.phone, sender_name: currentUser.name, receiver: activeContact.phone, roomID: roomID, isVideo: isVideo});
    joinZegoRoom(roomID, isVideo);
}

function joinZegoRoom(roomID, isVideo) {
    if (typeof ZegoUIKitPrebuilt === 'undefined') return alert("ZegoCloud SDK load nahi hua!");
    var c = document.getElementById('zego-container');
    c.style.display = 'block';
    var token = ZegoUIKitPrebuilt.generateKitTokenForTest(window.ZEGO_APP_ID, window.ZEGO_SERVER_SECRET, roomID, currentUser.phone, currentUser.name);
    var zp = ZegoUIKitPrebuilt.create(token);
    zp.joinRoom({
        container: c,
        scenario: {mode: ZegoUIKitPrebuilt.OneONoneCall},
        turnOnCameraWhenJoining: isVideo,
        turnOnMicrophoneWhenJoining: true,
        showMyCameraToggleButton: isVideo,
onLeaveRoom: function() { c.style.display = 'none'; c.innerHTML = ''; }
});
}
document.getElementById('tab-signin').onclick = function() { showTab('in'); };
document.getElementById('tab-signup').onclick = function() { showTab('up'); };
document.getElementById('signin-btn').onclick = handleSignIn;
document.getElementById('signup-btn').onclick = handleSignUp;
document.getElementById('refresh-btn').onclick = refreshContacts;
document.getElementById('back-btn').onclick = function() {
document.getElementById('sidebar').classList.remove('mobile-hidden');
document.getElementById('chat-area').classList.remove('mobile-active');
};
document.getElementById('photo-btn').onclick = function() { document.getElementById('photo-input').click(); };
document.getElementById('photo-input').onchange = uploadPhoto;
document.getElementById('mic-btn').onclick = toggleRecording;
document.getElementById('send-btn').onclick = sendText;
document.getElementById('msg-input').onkeypress = function(e) { if (e.key === 'Enter') sendText(); };
document.getElementById('audio-call-btn').onclick = function() { startCall(false); };
document.getElementById('video-call-btn').onclick = function() { startCall(true); };
document.getElementById('accept-call-btn').onclick = function() {
document.getElementById('incoming-call-banner').style.display = 'none';
if (incomingCallData) joinZegoRoom(incomingCallData.roomID, incomingCallData.isVideo);
};
document.getElementById('decline-call-btn').onclick = function() {
document.getElementById('incoming-call-banner').style.display = 'none';
incomingCallData = null;
};
