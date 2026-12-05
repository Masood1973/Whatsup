import eventlet
eventlet.monkey_patch()

import os
import psycopg2
from psycopg2.extras import RealDictCursor
from flask import Flask, request, jsonify, render_template
from flask_socketio import SocketIO, emit, join_room
import cloudinary
import cloudinary.uploader

app = Flask(__name__, template_folder='.', static_folder='static', static_url_path='/static')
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

@app.route('/')
def index():
    z_id = os.environ.get('ZEGO_APP_ID', '0')
    z_sec = os.environ.get('ZEGO_SERVER_SECRET', '')
    return render_template('index.html', zego_id=z_id, zego_sec=z_sec)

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
