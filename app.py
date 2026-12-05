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
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'my_whatsapp_secret_key_2026')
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
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            phone VARCHAR(30) PRIMARY KEY,
            name VARCHAR(100) NOT NULL
        );
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id SERIAL PRIMARY KEY,
            sender VARCHAR(30) NOT NULL,
            receiver VARCHAR(30) NOT NULL,
            msg_type VARCHAR(20) NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    ''')
    conn.commit()
    cur.close()
    conn.close()

try:
    if DATABASE_URL:
        init_db()
except Exception as e:
    print("DB Init Error:", e)

@app.route('/')
def index():
    zego_app_id = os.environ.get('ZEGO_APP_ID', '0')
    zego_server_secret = os.environ.get('ZEGO_SERVER_SECRET', '')
    for fname in ['index.html', 'index1.html', 'templates/index.html', 'templates/index1.html']:
        if os.path.exists(fname):
            with open(fname, 'r', encoding='utf-8') as f:
                html = f.read()
            html = html.replace('{{ zego_app_id }}', str(zego_app_id)).replace('{{ zego_server_secret }}', str(zego_server_secret))
            return html
    return "HTML file nahi mili! GitHub par index.html upload karein.", 404

@app.route('/api/login', methods=['POST'])
def login():
    try:
        data = request.json
        phone = data.get('phone', '').strip()
        name = data.get('name', '').strip()
        if not phone or not name:
            return jsonify({'error': 'Phone aur Naam zaroori hain'}), 400
        
        conn = get_db()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO users (phone, name) VALUES (%s, %s)
            ON CONFLICT (phone) DO UPDATE SET name = EXCLUDED.name;
        ''', (phone, name))
        conn.commit()
        
        cur.execute('SELECT phone, name FROM users WHERE phone != %s;', (phone,))
        users = cur.fetchall()
        cur.close()
        conn.close()
        return jsonify({'user': {'phone': phone, 'name': name}, 'contacts': users})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/contacts/<phone>')
def get_contacts(phone):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('SELECT phone, name FROM users WHERE phone != %s;', (phone,))
    users = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify(users)

@app.route('/api/messages/<user1>/<user2>')
def get_messages(user1, user2):
    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        SELECT id, sender, receiver, msg_type, content, TO_CHAR(created_at, 'HH24:MI') as time
        FROM messages
        WHERE (sender = %s AND receiver = %s) OR (sender = %s AND receiver = %s)
        ORDER BY id ASC;
    ''', (user1, user2, user2, user1))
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
        upload_result = cloudinary.uploader.upload(file, resource_type=resource_type)
        return jsonify({'url': upload_result['secure_url']})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@socketio.on('join')
def on_join(data):
    join_room(data['phone'])

@socketio.on('send_message')
def handle_message(data):
    sender = data['sender']
    receiver = data['receiver']
    msg_type = data['msg_type']
    content = data['content']

    conn = get_db()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO messages (sender, receiver, msg_type, content)
        VALUES (%s, %s, %s, %s) RETURNING TO_CHAR(created_at, 'HH24:MI') as time;
    ''', (sender, receiver, msg_type, content))
    time_str = cur.fetchone()['time']
    conn.commit()
    cur.close()
    conn.close()

    payload = {
        'sender': sender,
        'receiver': receiver,
        'msg_type': msg_type,
        'content': content,
        'time': time_str
    }
    emit('receive_message', payload, room=receiver)
    emit('receive_message', payload, room=sender)

@socketio.on('call_invite')
def handle_call(data):
    emit('incoming_call', data, room=data['receiver'])

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    socketio.run(app, host='0.0.0.0', port=port)
