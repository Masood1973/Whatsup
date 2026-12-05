var socket = (typeof io !== 'undefined') ? io() : null;
var currentUser = null;
var activeContact = null;
var mediaRecorder = null;
var audioChunks = new Array();
var isRecording = false;
var incomingCallData = null;

function switchAuthTab(mode) {
    var btnIn = document.getElementById('btn-tab-in');
    var btnUp = document.getElementById('btn-tab-up');
    var boxIn = document.getElementById('box-signin');
    var boxUp = document.getElementById('box-signup');

    if (mode === 'in') {
        btnIn.classList.add('active');
        btnUp.classList.remove('active');
        boxIn.style.display = 'block';
        boxUp.style.display = 'none';
    } else {
        btnUp.classList.add('active');
        btnIn.classList.remove('active');
        boxUp.style.display = 'block';
        boxIn.style.display = 'none';
    }
}

async function doSignUp() {
    var name = document.getElementById('up-name').value.trim();
    var phone = document.getElementById('up-phone').value.trim();
    var password = document.getElementById('up-pass').value.trim();
    if (!name || !phone || !password) {
        alert("Naam, Number aur Password teeno likhein!");
        return;
    }
    var btn = document.getElementById('btn-signup');
    btn.innerText = "Creating...";
    btn.disabled = true;

    try {
        var res = await fetch('/api/signup', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({name: name, phone: phone, password: password})
        });
        var data = await res.json();
        btn.innerText = "Create Account";
        btn.disabled = false;
        if (!res.ok || data.error) {
            alert(data.error || "Sign Up failed");
            return;
        }
        alert(data.message);
        document.getElementById('in-phone').value = phone;
        switchAuthTab('in');
    } catch (err) {
        alert("Error: " + err.message);
        btn.innerText = "Create Account";
        btn.disabled = false;
    }
}

async function doSignIn() {
    var phone = document.getElementById('in-phone').value.trim();
    var password = document.getElementById('in-pass').value.trim();
    if (!phone || !password) {
        alert("Mobile Number aur Password likhein!");
        return;
    }
    var btn = document.getElementById('btn-signin');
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
            alert(data.error || "Sign In failed");
            btn.innerText = "Sign In";
            btn.disabled = false;
            return;
        }
        currentUser = data.user;
        document.getElementById('my-display-name').innerText = currentUser.name;
        document.getElementById('auth-screen').style.display = 'none';
        document.getElementById('app-screen').style.display = 'flex';
        if (socket) socket.emit('join', {phone: currentUser.phone});
        renderContactList(data.contacts);
    } catch (err) {
        alert("Error: " + err.message);
        btn.innerText = "Sign In";
        btn.disabled = false;
    }
}

async function loadContacts() {
    if (!currentUser) return;
    var res = await fetch('/api/contacts/' + currentUser.phone);
    var list = await res.json();
    renderContactList(list);
}

function renderContactList(contacts) {
    var container = document.getElementById('contact-list');
    container.innerHTML = '';
    if (!contacts || contacts.length === 0) {
        container.innerHTML = '<p style="padding:20px;color:#8696a0;">Koi aur user nahi mila. Doosre mobile se Sign Up karein!</p>';
        return;
    }
    contacts.forEach(function(c) {
        var row = document.createElement('div');
        row.className = 'contact-item';
        var av = document.createElement('div');
        av.className = 'avatar';
        av.innerText = c.name.charAt(0).toUpperCase();
        var txt = document.createElement('div');
        txt.innerText = c.name + ' (' + c.phone + ')';
        row.appendChild(av);
        row.appendChild(txt);
        row.onclick = function() { openChatRoom(c); };
        container.appendChild(row);
    });
}

async function openChatRoom(contact) {
    activeContact = contact;
    document.getElementById('chat-partner-name').innerText = contact.name;
    document.getElementById('call-controls').style.display = 'flex';
    document.getElementById('input-bar').style.display = 'flex';
    document.getElementById('sidebar').classList.add('mobile-hidden');
    document.getElementById('chat-area').classList.add('mobile-active');

    var res = await fetch('/api/messages/' + currentUser.phone + '/' + contact.phone);
    var msgs = await res.json();
    var box = document.getElementById('messages-box');
    box.innerHTML = '';
    msgs.forEach(renderSingleMessage);
}

function renderSingleMessage(msg) {
    if (!activeContact || (msg.sender !== activeContact.phone && msg.receiver !== activeContact.phone)) return;
    var box = document.getElementById('messages-box');
    var bubble = document.createElement('div');
    bubble.className = 'msg ' + (msg.sender === currentUser.phone ? 'sent' : 'received');

    if (msg.msg_type === 'text') {
        var p = document.createElement('div');
        p.innerText = msg.content;
        bubble.appendChild(p);
    } else if (msg.msg_type === 'image') {
        var img = document.createElement('img');
        img.src = msg.content;
        var a = document.createElement('a');
        a.href = msg.content.replace('/upload/', '/upload/fl_attachment/');
        a.target = '_blank';
        a.className = 'download-link';
        a.innerText = '⬇️ Download Photo';
        bubble.appendChild(img);
        bubble.appendChild(a);
    } else if (msg.msg_type === 'audio') {
        var aud = document.createElement('audio');
        aud.controls = true;
        aud.src = msg.content;
        aud.style.maxWidth = '220px';
        bubble.appendChild(aud);
    }

    var tm = document.createElement('div');
    tm.className = 'msg-time';
    tm.innerText = msg.time || 'Now';
    bubble.appendChild(tm);
    box.appendChild(bubble);
    box.scrollTop = box.scrollHeight;
}

if (socket) {
    socket.on('receive_message', renderSingleMessage);
    socket.on('incoming_call', function(data) {
        incomingCallData = data;
        document.getElementById('caller-info').innerText = '📞 ' + data.sender_name + ' (' + (data.isVideo ? 'Video' : 'Audio') + ' Call)';
        document.getElementById('incoming-call-banner').style.display = 'block';
    });
}

function sendTextMsg() {
    var input = document.getElementById('msg-input');
    var val = input.value.trim();
    if (!val || !activeContact || !socket) return;
    socket.emit('send_message', {sender: currentUser.phone, receiver: activeContact.phone, msg_type: 'text', content: val});
    input.value = '';
}

async function sendPhotoMsg() {
    var fi = document.getElementById('photo-input');
    if (!fi.files.length || !activeContact) return;
    var fd = new FormData();
    fd.append('file', fi.files.item(0));
    fd.append('type', 'image');
    var res = await fetch('/api/upload', {method: 'POST', body: fd});
    var data = await res.json();
    if (data.url && socket) {
        socket.emit('send_message', {sender: currentUser.phone, receiver: activeContact.phone, msg_type: 'image', content: data.url});
    } else {
        alert("Upload error: " + (data.error || "Check Cloudinary"));
    }
    fi.value = '';
}

async function toggleVoiceRec() {
    var btn = document.getElementById('btn-mic');
    var lbl = document.getElementById('rec-label');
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
                if (data.url && socket) {
                    socket.emit('send_message', {sender: currentUser.phone, receiver: activeContact.phone, msg_type: 'audio', content: data.url});
                }
            };
            mediaRecorder.start();
            isRecording = true;
            btn.innerText = '⏹️';
            lbl.style.display = 'inline';
        } catch (err) {
            alert("Mic permission allow karein!");
        }
    } else {
        mediaRecorder.stop();
        isRecording = false;
        btn.innerText = '🎤';
        lbl.style.display = 'none';
    }
}

function initiateCall(isVideo) {
    if (!activeContact || !socket) return;
    var roomID = (currentUser.phone < activeContact.phone) ? (currentUser.phone + "_" + activeContact.phone) : (activeContact.phone + "_" + currentUser.phone);
    socket.emit('call_invite', {sender: currentUser.phone, sender_name: currentUser.name, receiver: activeContact.phone, roomID: roomID, isVideo: isVideo});
    launchZegoCall(roomID, isVideo);
}

function launchZegoCall(roomID, isVideo) {
    if (typeof ZegoUIKitPrebuilt === 'undefined') {
        alert("Call SDK load nahi hua!");
        return;
    }
    var box = document.getElementById('zego-container');
    box.style.display = 'block';
    var token = ZegoUIKitPrebuilt.generateKitTokenForTest(window.APP_ZEGO_ID, window.APP_ZEGO_SEC, roomID, currentUser.phone, currentUser.name);
var zp = ZegoUIKitPrebuilt.create(token);
zp.joinRoom({
container: box,
scenario: {mode: ZegoUIKitPrebuilt.OneONoneCall},
turnOnCameraWhenJoining: isVideo,
turnOnMicrophoneWhenJoining: true,
showMyCameraToggleButton: isVideo,
onLeaveRoom: function() { box.style.display = 'none'; box.innerHTML = ''; }
});
}
document.getElementById('btn-tab-in').onclick = function() { switchAuthTab('in'); };
document.getElementById('btn-tab-up').onclick = function() { switchAuthTab('up'); };
document.getElementById('btn-signin').onclick = doSignIn;
document.getElementById('btn-signup').onclick = doSignUp;
document.getElementById('btn-refresh').onclick = loadContacts;
document.getElementById('btn-back').onclick = function() {
    document.getElementById('sidebar').classList.remove('mobile-hidden');
    document.getElementById('chat-area').classList.remove('mobile-active');
};
document.getElementById('btn-photo').onclick = function() { document.getElementById('photo-input').click(); };
document.getElementById('photo-input').onchange = sendPhotoMsg;
document.getElementById('btn-mic').onclick = toggleVoiceRec;
document.getElementById('btn-send').onclick = sendTextMsg;
document.getElementById('msg-input').onkeypress = function(e) { if (e.key === 'Enter') sendTextMsg(); };
document.getElementById('btn-audio').onclick = function() { initiateCall(false); };
document.getElementById('btn-video').onclick = function() { initiateCall(true); };
document.getElementById('btn-accept').onclick = function() {
    document.getElementById('incoming-call-banner').style.display = 'none';
    if (incomingCallData) launchZegoCall(incomingCallData.roomID, incomingCallData.isVideo);
};
document.getElementById('btn-decline').onclick = function() {
document.getElementById('incoming-call-banner').style.display = 'none';
incomingCallData = null;
};
